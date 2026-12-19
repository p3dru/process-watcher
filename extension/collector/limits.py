"""Limites do plano do Claude e do Codex, lidos da mesma fonte que o /usage e o /status.

Os logs locais só têm tokens; o percentual de cada limite do plano só existe
no servidor. Aqui ele é lido como os próprios programas fazem:

- Claude Code: o /usage pede `GET https://api.anthropic.com/api/oauth/usage`
  com o login do Claude Code (~/.claude/.credentials.json). A resposta traz a
  janela de 5 horas (`five_hour`), a semana (`seven_day`) e as semanas por
  modelo (`limits[]` com `kind: weekly_scoped`), em percentual usado.
  O endpoint não é documentado; se mudar, o card volta para os tokens dos logs.
- Codex: `codex app-server` responde `account/rateLimits/read` (JSON-RPC por
  stdin/stdout) com `primary` (5 h) e `secondary` (semana), como o /status.

Os dois vão à rede, então cada leitura vale LIMITS_TTL segundos. Um 429 (muitas
consultas) dobra a espera, até 15 minutos. O token do Claude é lido do arquivo
a cada consulta, nunca guardado nem gravado.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

LIMITS_TTL = 180
MAX_BACKOFF = 900
CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"


def _ts(value) -> float | None:
    if isinstance(value, (int, float)):
        return float(value) / (1000 if value > 1e12 else 1)
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _pct(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, f)) if f == f else None


class _Cached:
    """Uma consulta à rede com intervalo mínimo, recuo em 429 e última leitura boa."""

    def __init__(self, ttl: float = LIMITS_TTL):
        self.ttl = ttl
        self.wait = ttl
        self.last: dict | None = None
        self.checked = 0.0

    def fetch(self, now: float) -> dict | None:  # pragma: no cover - sobrescrito
        raise NotImplementedError

    def read(self, now: float | None = None) -> dict | None:
        now = now or time.time()
        if self.checked and now - self.checked < self.wait:
            return self.last
        self.checked = now
        fresh = self.fetch(now)
        if fresh is None:
            self.last = None
            return None
        if fresh.get("status") == "ok":
            self.wait = self.ttl
        else:
            if fresh.get("retry"):
                self.wait = min(self.wait * 2, MAX_BACKOFF)
            fresh.pop("retry", None)
            if self.last and self.last.get("status") == "ok":
                fresh = {**self.last, "stale": fresh["status"]}
        self.last = fresh
        return fresh


# ------------------------------------------------------------ Claude ---
def claude_credentials_paths() -> list[str]:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    home = os.path.expanduser("~")
    roots = [p for p in (env, os.path.join(home, ".claude"), os.path.join(home, ".config", "claude")) if p]
    return [os.path.join(r, ".credentials.json") for r in roots]


def parse_claude_usage(data, now: float) -> list[dict] | None:
    """Janelas da resposta do /api/oauth/usage. None quando não é essa resposta."""
    if not isinstance(data, dict) or not isinstance(data.get("five_hour"), dict):
        return None
    out = []

    def add(key, label, used, resets):
        used = _pct(used)
        if used is None:
            return
        reset = _ts(resets)
        out.append({"key": key, "label": label, "used": used, "resets_at": reset if reset and reset > now else None})

    for key, label in (("five_hour", "Janela de 5 h"), ("seven_day", "Semana")):
        w = data.get(key)
        if isinstance(w, dict):
            add(key, label, w.get("utilization"), w.get("resets_at"))
    scoped = False
    for lim in data.get("limits") or []:
        if not isinstance(lim, dict) or lim.get("kind") != "weekly_scoped":
            continue
        model = ((lim.get("scope") or {}).get("model") or {}).get("display_name") or "modelo"
        add(f"week:{model}", f"Semana · {model}", lim.get("percent"), lim.get("resets_at"))
        scoped = True
    if not scoped:  # contas antigas: semana por modelo em campos próprios
        for key, model in (("seven_day_opus", "Opus"), ("seven_day_sonnet", "Sonnet")):
            w = data.get(key)
            if isinstance(w, dict):
                add(key, f"Semana · {model}", w.get("utilization"), w.get("resets_at"))
    return out


class ClaudeLimits(_Cached):
    def __init__(self, paths: list[str] | None = None, url: str | None = None, ttl: float = LIMITS_TTL):
        super().__init__(ttl)
        self.paths = paths
        self.url = url or os.environ.get("PW_CLAUDE_USAGE_URL") or CLAUDE_USAGE_URL

    def _login(self) -> dict | None:
        for path in self.paths or claude_credentials_paths():
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            oauth = data.get("claudeAiOauth") if isinstance(data, dict) else None
            if isinstance(oauth, dict) and oauth.get("accessToken"):
                return oauth
        return None

    def fetch(self, now: float) -> dict | None:
        login = self._login()
        if login is None:
            return None  # sem login de assinatura (ou Claude Code não instalado)
        plan = login.get("subscriptionType")
        expires = _ts(login.get("expiresAt"))
        if expires is not None and expires < now:
            return {"status": "login vencido: abra o Claude Code para renovar", "plan": plan}
        req = urllib.request.Request(
            self.url,
            headers={
                "Authorization": f"Bearer {login['accessToken']}",
                "anthropic-beta": "oauth-2025-04-20",
                "Content-Type": "application/json",
                "User-Agent": "process-watcher",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 429:
                return {"status": "muitas consultas, tentando mais tarde", "retry": True}
            if e.code in (401, 403):
                return {"status": "login recusado: abra o Claude Code para renovar", "plan": plan}
            return {"status": f"erro HTTP {e.code}", "retry": True}
        except (OSError, ValueError) as e:
            return {"status": f"sem resposta ({getattr(e, 'reason', e)})", "retry": True}
        windows = parse_claude_usage(data, now)
        if windows is None:
            return {"status": "resposta inesperada", "retry": True}
        return {"status": "ok", "t": now, "plan": plan, "windows": windows}


# ------------------------------------------------------------- Codex ---
def codex_binary() -> str | None:
    return os.environ.get("PW_CODEX_BIN") or shutil.which("codex")


def _codex_window(w) -> dict | None:
    if not isinstance(w, dict):
        return None
    used = _pct(w.get("usedPercent"))
    if used is None:
        return None
    return {"used": used, "minutes": w.get("windowDurationMins"), "resets_at": _ts(w.get("resetsAt"))}


def parse_codex_limits(result, now: float) -> dict | None:
    """Limites do `account/rateLimits/read`, no formato do card (primary/secondary)."""
    if not isinstance(result, dict) or not isinstance(result.get("rateLimits"), dict):
        return None
    main = result["rateLimits"]
    out = {"t": now, "plan": main.get("planType"), "source": "app-server", "extra": []}
    for name in ("primary", "secondary"):
        w = _codex_window(main.get(name))
        if w and (w["resets_at"] is None or w["resets_at"] > now):
            out[name] = w
    main_id = main.get("limitId")
    for lid, snap in (result.get("rateLimitsByLimitId") or {}).items():
        if not isinstance(snap, dict) or lid == main_id or lid == "codex":
            continue
        windows = {n: _codex_window(snap.get(n)) for n in ("primary", "secondary")}
        windows = {n: w for n, w in windows.items() if w}
        if windows:
            out["extra"].append({"name": snap.get("limitName") or lid, **windows})
    return out


def codex_rate_limits(exe: str, timeout: float = 15.0) -> tuple[dict | None, str]:
    """Conversa com `codex app-server`: initialize, initialized e account/rateLimits/read."""
    try:
        proc = subprocess.Popen(
            [exe, "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except OSError as e:
        return None, f"erro: {e.strerror or e}"
    lines: queue.Queue = queue.Queue()

    def pump():
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=pump, daemon=True, name="codex-app-server").start()
    end = time.monotonic() + timeout

    def send(msg):
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()

    def wait_for(req_id):
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            try:
                line = lines.get(timeout=left)
            except queue.Empty:
                return None
            if line is None:
                return None
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("id") == req_id:
                return msg

    resp = None
    try:
        client = {"name": "process-watcher", "title": "Process Watcher", "version": "0.4"}
        send({"id": 0, "method": "initialize", "params": {"clientInfo": client}})
        if wait_for(0) is not None:
            send({"method": "initialized"})
            send({"id": 1, "method": "account/rateLimits/read", "params": {}})
            resp = wait_for(1)
    except (OSError, ValueError):
        resp = None
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    if resp is None:
        return None, "sem resposta"
    if "error" in resp:
        err = resp["error"] if isinstance(resp["error"], dict) else {}
        msg = str(err.get("message") or "erro")
        if "auth" in msg.lower():
            return None, "faça login com `codex login`"
        return None, msg[:80]
    return resp.get("result"), ""


class CodexLimits(_Cached):
    def fetch(self, now: float) -> dict | None:
        exe = codex_binary()
        if not exe:
            return None
        result, err = codex_rate_limits(exe)
        if result is None:
            return {"status": err or "sem resposta", "retry": True}
        limits = parse_codex_limits(result, now)
        if limits is None:
            return {"status": "resposta inesperada", "retry": True}
        return {"status": "ok", **limits}
