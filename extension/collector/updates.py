"""Aviso de versão nova no GitHub e atualização pelo painel.

Usa o git da pasta de desenvolvimento (a que rodou o install.sh), e não a API
do GitHub: assim funciona com repositório privado, com as credenciais que o
usuário já usa no `git pull`, e não esbarra no limite de chamadas da API.

  check(repo)  -> faz `git fetch` do branch de origem e diz se há commits novos
  apply(repo)  -> `git pull --ff-only` e reinstala a extensão

O git roda sem pedir nada (sem senha, sem pergunta de chave SSH): se precisar
de interação, a checagem só falha e tenta de novo mais tarde.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time

FIRST_CHECK_S = float(os.environ.get("PW_UPDATE_FIRST_CHECK", 60))  # espera depois do login
FETCH_TIMEOUT_S = 30
INSTALL_TIMEOUT_S = 120
ORIGIN_FILE = ".origem"  # gravado pelo install.sh: pasta de onde a extensão foi instalada


def _env() -> dict:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "true"
    env["SSH_ASKPASS"] = "true"
    env["GIT_SSH_COMMAND"] = env.get("GIT_SSH_COMMAND", "ssh") + " -o BatchMode=yes"
    env["LC_ALL"] = "C"
    env["PW_QUIET"] = "1"  # o .githooks/auto-install não manda notificação: a extensão manda
    return env


def _git(repo: str, *args: str, timeout: float = 10) -> str:
    out = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_env(),
        stdin=subprocess.DEVNULL,
    )
    if out.returncode != 0:
        msg = (out.stderr or out.stdout).strip().splitlines()
        raise RuntimeError(msg[-1] if msg else f"git {args[0]} falhou")
    return out.stdout.strip()


def default_repo(extension_dir: str) -> str:
    """Pasta de desenvolvimento gravada pelo install.sh, ou "" se não houver."""
    try:
        with open(os.path.join(extension_dir, ORIGIN_FILE)) as f:
            return f.read().strip()
    except OSError:
        return ""


def _upstream(repo: str) -> tuple[str, str]:
    """(remoto, branch) que o branch atual acompanha; origin/<branch atual> se não houver."""
    try:
        ref = _git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
        remote, _, branch = ref.partition("/")
        if remote and branch:
            return remote, branch
    except RuntimeError:
        pass
    return "origin", _git(repo, "rev-parse", "--abbrev-ref", "HEAD")


def check(repo: str) -> dict:
    """Busca o branch remoto e compara com o HEAD local."""
    now = time.time()
    if not repo:
        return {"status": "error", "message": "pasta do repositório não configurada", "checked": now}
    if not os.path.isdir(os.path.join(repo, ".git")):
        return {"status": "error", "message": f"{repo} não é um repositório git", "checked": now}
    try:
        remote, branch = _upstream(repo)
        _git(repo, "fetch", "--quiet", "--no-tags", remote, branch, timeout=FETCH_TIMEOUT_S)
        head = _git(repo, "rev-parse", "HEAD")
        theirs = _git(repo, "rev-parse", "FETCH_HEAD")
        behind = int(_git(repo, "rev-list", "--count", f"HEAD..{theirs}"))
        ahead = int(_git(repo, "rev-list", "--count", f"{theirs}..HEAD"))
        info = {
            "status": "ok",
            "repo": repo,
            "branch": f"{remote}/{branch}",
            "local": head[:7],
            "remote": theirs,
            "behind": behind,
            "ahead": ahead,
            "available": behind > 0,
            "checked": now,
        }
        if behind:
            info["subject"] = _git(repo, "log", "-1", "--format=%s", theirs)[:80]
            info["version"] = _remote_version(repo, theirs)
        return info
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": "o GitHub não respondeu a tempo", "checked": now}
    except (RuntimeError, OSError, ValueError) as e:
        return {"status": "error", "message": str(e)[:160], "checked": now}


def _remote_version(repo: str, rev: str) -> str:
    try:
        meta = json.loads(_git(repo, "show", f"{rev}:extension/metadata.json"))
        return str(meta.get("version-name") or "")
    except (RuntimeError, ValueError):
        return ""


def apply(repo: str) -> tuple[bool, str]:
    """Baixa os commits novos (só avanço rápido) e reinstala a extensão."""
    if not repo or not os.path.isdir(os.path.join(repo, ".git")):
        return False, "pasta do repositório não configurada"
    try:
        _git(repo, "pull", "--ff-only", "--quiet", timeout=FETCH_TIMEOUT_S * 2)
    except subprocess.TimeoutExpired:
        return False, "o git pull demorou demais"
    except RuntimeError as e:
        msg = str(e)
        if "Not possible to fast-forward" in msg or "diverge" in msg:
            msg = "seu branch tem commits que não estão no GitHub; faça o git pull à mão"
        elif "would be overwritten" in msg:
            msg = "há mudanças não salvas em arquivos que a atualização altera; faça commit ou stash antes"
        return False, msg
    # O hook post-merge (se ligado) já reinstalou; o auto-install percebe e não repete.
    hook = os.path.join(repo, ".githooks", "auto-install")
    cmd = ["bash", hook] if os.path.isfile(hook) else ["bash", os.path.join(repo, "install.sh")]
    try:
        out = subprocess.run(
            cmd,
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=INSTALL_TIMEOUT_S,
            env=_env(),
            stdin=subprocess.DEVNULL,
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, f"baixei, mas a instalação falhou: {e}"
    if out.returncode != 0:
        return False, "baixei, mas a instalação falhou; veja /tmp/process-watcher-auto-install.log"
    return True, "atualizado"


class UpdateWatcher:
    """Checa de tempos em tempos numa thread própria e guarda o último resultado."""

    def __init__(self, extension_dir: str, on_change=None):
        self.extension_dir = extension_dir
        self.on_change = on_change or (lambda: None)
        self.on = False
        self.repo = ""
        self.hours = 6.0
        self.state: dict | None = None
        self.installed = False  # já atualizou nesta sessão: falta só sair e entrar
        self._wake = threading.Event()
        self._busy = threading.Lock()
        self._thread: threading.Thread | None = None
        self._next = 0.0

    @property
    def path(self) -> str:
        return self.repo or default_repo(self.extension_dir)

    def configure(self, on: bool, repo: str = "", hours: float = 6) -> None:
        changed = (bool(on), str(repo or ""), float(hours)) != (self.on, self.repo, self.hours)
        self.on, self.repo, self.hours = bool(on), str(repo or ""), max(1.0, float(hours))
        if not self.on:
            self.state = None
            return
        if self._thread is None:
            self._next = time.monotonic() + FIRST_CHECK_S
            self._thread = threading.Thread(target=self._loop, daemon=True, name="atualizacoes")
            self._thread.start()
        elif changed:
            self.check_now()

    def check_now(self) -> None:
        self._next = 0.0
        self._wake.set()

    def snapshot(self) -> dict | None:
        if not self.on:
            return None
        if self.installed:
            return {"status": "installed"}
        return self.state

    def run_check(self) -> None:
        with self._busy:
            self.state = check(self.path)
        self.on_change()

    def run_apply(self) -> tuple[bool, str]:
        with self._busy:
            ok, msg = apply(self.path)
            if ok:
                self.installed = True
        self.on_change()
        return ok, msg

    def _loop(self) -> None:
        while True:
            self._wake.wait(max(0.0, self._next - time.monotonic()))
            self._wake.clear()
            if time.monotonic() < self._next:
                continue
            self._next = time.monotonic() + self.hours * 3600
            if self.on and not self.installed:
                self.run_check()
