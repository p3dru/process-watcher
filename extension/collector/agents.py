"""Agentes de IA: uso do Claude Code e do Codex, sessões rodando e agentes do Orca.

Tudo aqui é leitura local, sem rede e sem chave de API:

- Claude Code grava cada resposta, com o uso de tokens, em
  ~/.claude/projects/<projeto>/<sessão>.jsonl. Lemos esses arquivos de forma
  incremental (só o que foi acrescentado desde a última leitura).
- Codex grava as sessões em ~/.codex/sessions/AAAA/MM/DD/rollout-*.jsonl. Os
  eventos "token_count" trazem os tokens e, quando o plano tem limite, o
  percentual usado da janela de 5 horas e da semana.
- Orca (https://orca.dev) responde `orca agent list --json` com os agentes
  abertos, o estado de cada um e a última resposta.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import time
from datetime import datetime

import psutil

WEEK = 7 * 86400
BLOCK = 5 * 3600  # janela de uso do Claude (5 horas)
MAX_ORCA = 12
MAX_SESSIONS = 10
AGENT_NAMES = {
    "claude": "Claude Code",
    "codex": "Codex",
    "gemini": "Gemini CLI",
    "cursor-agent": "Cursor",
    "aider": "Aider",
    "opencode": "opencode",
    "goose": "Goose",
    "amp": "Amp",
}


def _ts(value) -> float | None:
    """Converte o timestamp ISO 8601 dos logs em segundos desde a época."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _midnight(now: float) -> float:
    lt = time.localtime(now)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


class _JsonlTail:
    """Lê só as linhas novas de vários arquivos .jsonl, lembrando onde parou."""

    def __init__(self):
        self.offsets: dict[str, int] = {}

    def read(self, paths, on_record) -> None:
        live = set()
        for path in paths:
            live.add(path)
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            start = self.offsets.get(path, 0)
            if size < start:  # arquivo truncado ou recriado
                start = 0
            if size == start:
                continue
            try:
                with open(path, "rb") as f:
                    f.seek(start)
                    data = f.read()
            except OSError:
                continue
            end = data.rfind(b"\n")
            if end < 0:  # linha ainda sendo escrita
                continue
            self.offsets[path] = start + end + 1
            for line in data[: end + 1].splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    on_record(rec)
        for gone in set(self.offsets) - live:
            del self.offsets[gone]


def _recent(pattern: str, now: float) -> list[str]:
    out = []
    for p in glob.glob(pattern, recursive=True):
        try:
            if now - os.path.getmtime(p) < WEEK:
                out.append(p)
        except OSError:
            pass
    return out


# ------------------------------------------------------------ Claude ---
class ClaudeUsage:
    """Soma os tokens do Claude Code: hoje, janela atual de 5 h e últimos 7 dias."""

    def __init__(self, roots: list[str] | None = None):
        if roots is None:
            env = os.environ.get("CLAUDE_CONFIG_DIR")
            home = os.path.expanduser("~")
            roots = [p for p in (env, os.path.join(home, ".claude"), os.path.join(home, ".config", "claude")) if p]
        self.roots = roots
        self.tail = _JsonlTail()
        self.seen: set[str] = set()
        self.entries: list[tuple[float, int, int, str]] = []  # (ts, entrada+saída, cache, modelo)

    def _on_record(self, rec: dict) -> None:
        msg = rec.get("message")
        if rec.get("type") != "assistant" or not isinstance(msg, dict):
            return
        usage = msg.get("usage")
        ts = _ts(rec.get("timestamp"))
        if not isinstance(usage, dict) or ts is None:
            return
        # A mesma resposta pode aparecer em mais de um arquivo (sessões retomadas).
        key = f"{msg.get('id')}:{rec.get('requestId')}"
        if msg.get("id") and key in self.seen:
            return
        self.seen.add(key)
        io = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
        cache = int(usage.get("cache_creation_input_tokens") or 0) + int(usage.get("cache_read_input_tokens") or 0)
        self.entries.append((ts, io, cache, str(msg.get("model") or "")))

    def read(self, now: float | None = None) -> dict | None:
        now = now or time.time()
        paths = []
        for root in self.roots:
            paths += _recent(os.path.join(root, "projects", "**", "*.jsonl"), now)
        if not paths and not self.entries:
            return None
        self.tail.read(sorted(set(paths)), self._on_record)
        self.entries = [e for e in self.entries if now - e[0] < WEEK]
        self.entries.sort()
        if len(self.seen) > 200_000:
            self.seen.clear()

        today = _midnight(now)
        out = {
            "today": sum(e[1] for e in self.entries if e[0] >= today),
            "today_cache": sum(e[2] for e in self.entries if e[0] >= today),
            "week": sum(e[1] for e in self.entries),
            "msgs_today": sum(1 for e in self.entries if e[0] >= today),
            "block": None,
        }
        # Janela de 5 h no estilo do Claude: começa na hora cheia da primeira
        # mensagem depois de um intervalo e dura 5 horas.
        start = None
        for ts, *_ in self.entries:
            if start is None or ts >= start + BLOCK:
                start = ts - ts % 3600
        if start is not None and now < start + BLOCK:
            inside = [e for e in self.entries if e[0] >= start]
            out["block"] = {
                "start": start,
                "end": start + BLOCK,
                "tokens": sum(e[1] for e in inside),
                "msgs": len(inside),
            }
        models = {}
        for e in self.entries:
            if e[0] >= today and e[3]:
                models[e[3]] = models.get(e[3], 0) + e[1]
        out["models"] = sorted(models, key=models.get, reverse=True)[:3]
        return out


# ------------------------------------------------------------- Codex ---
class CodexUsage:
    """Tokens do Codex hoje e o percentual dos limites do plano (5 h e semana)."""

    def __init__(self, root: str | None = None):
        self.root = root or os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
        self.tail = _JsonlTail()
        self.entries: list[tuple[float, int]] = []
        self.limits: tuple[float, dict] | None = None

    def _on_record(self, rec: dict) -> None:
        payload = rec.get("payload")
        if rec.get("type") != "event_msg" or not isinstance(payload, dict) or payload.get("type") != "token_count":
            return
        ts = _ts(rec.get("timestamp")) or time.time()
        info = payload.get("info") or {}
        last = info.get("last_token_usage") or {}
        total = last.get("total_tokens")
        if total is None:
            total = int(last.get("input_tokens") or 0) + int(last.get("output_tokens") or 0)
        if total:
            self.entries.append((ts, int(total)))
        rl = payload.get("rate_limits")
        if isinstance(rl, dict) and (self.limits is None or ts >= self.limits[0]):
            self.limits = (ts, rl)

    def read(self, now: float | None = None) -> dict | None:
        now = now or time.time()
        paths = _recent(os.path.join(self.root, "sessions", "**", "*.jsonl"), now)
        if not paths and not self.entries:
            return None
        self.tail.read(sorted(paths), self._on_record)
        self.entries = [e for e in self.entries if now - e[0] < WEEK]
        today = _midnight(now)
        out = {
            "today": sum(t for ts, t in self.entries if ts >= today),
            "week": sum(t for _, t in self.entries),
            "limits": None,
        }
        if self.limits:
            ts, rl = self.limits
            windows = {}
            for name in ("primary", "secondary"):
                w = rl.get(name)
                if not isinstance(w, dict) or w.get("used_percent") is None:
                    continue
                resets = w.get("resets_at")
                if resets is not None and resets < now:
                    continue  # a janela já renovou desde a última leitura
                windows[name] = {
                    "used": float(w["used_percent"]),
                    "minutes": w.get("window_minutes"),
                    "resets_at": resets,
                }
            if windows:
                out["limits"] = {"t": ts, "plan": rl.get("plan_type"), **windows}
        return out


# ------------------------------------------------------------ sessões ---
def read_sessions() -> list[dict]:
    """Processos de agentes de IA do próprio usuário (claude, codex, ...)."""
    uid = os.getuid()
    out = []
    for p in psutil.process_iter(["pid", "name", "uids", "create_time", "cpu_percent", "memory_info"]):
        info = p.info
        name = (info.get("name") or "").lower()
        if name not in AGENT_NAMES:
            continue
        uids = info.get("uids")
        if not uids or uids.real != uid:
            continue
        try:
            cwd = p.cwd()
        except psutil.Error:
            cwd = None
        mi = info.get("memory_info")
        out.append(
            {
                "pid": info["pid"],
                "name": info.get("name"),
                "agent": AGENT_NAMES[name],
                "cwd": cwd,
                "started": info.get("create_time"),
                "cpu": info.get("cpu_percent") or 0.0,
                "mem": mi.rss if mi else 0,
            }
        )
    # Um mesmo agente costuma ter subprocessos com o mesmo nome: fica o mais antigo por pasta.
    out.sort(key=lambda s: s["started"] or 0)
    uniq, seen = [], set()
    for s in out:
        key = (s["name"], s["cwd"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(s)
    return uniq[:MAX_SESSIONS]


# -------------------------------------------------------------- Orca ---
def orca_binary() -> str | None:
    return os.environ.get("PW_ORCA_BIN") or shutil.which("orca")


def read_orca(timeout: float = 4.0) -> dict | None:
    """Agentes abertos no Orca. None quando o Orca não está instalado."""
    exe = orca_binary()
    if not exe:
        return None
    try:
        res = subprocess.run(
            [exe, "agent", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return {"status": "sem resposta", "agents": []}
    except OSError as e:
        return {"status": f"erro: {e.strerror or e}", "agents": []}
    try:
        data = json.loads(res.stdout or "null")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        # O Orca fechado não tem quem responda: a CLI sai com erro.
        return {"status": "fechado" if res.returncode else "resposta inesperada", "agents": []}
    result = data.get("result", data)
    rows = result.get("agents") if isinstance(result, dict) else None
    if not isinstance(rows, list):
        err = data.get("error")
        msg = err.get("message") if isinstance(err, dict) else None
        return {"status": msg or "fechado", "agents": []}
    order = {"working": 0, "blocked": 1, "waiting": 2, "done": 3}
    agents = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        last = (r.get("lastAssistantMessage") or "").split()
        agents.append(
            {
                "id": r.get("orcaSessionId"),
                "agent": r.get("agent") or "agente",
                "kind": r.get("kind"),
                "state": r.get("state") or "?",
                "workspace": r.get("workspace") or "",
                "repo": r.get("repo"),
                "title": r.get("title"),
                "last": " ".join(last)[:160],
                "updated": (r.get("updatedAt") or 0) / 1000 or None,
            }
        )
    agents.sort(key=lambda a: (order.get(a["state"], 9), -(a["updated"] or 0)))
    return {
        "status": "ok",
        "agents": agents[:MAX_ORCA],
        "total": len(agents),
        "working": sum(1 for a in agents if a["state"] == "working"),
    }


class AgentsProbe:
    """Junta tudo numa leitura só, para o painel."""

    def __init__(self):
        self.claude = ClaudeUsage()
        self.codex = CodexUsage()

    def read(self) -> dict:
        out: dict = {"t": time.time()}
        for key, fn in (
            ("claude", self.claude.read),
            ("codex", self.codex.read),
            ("sessions", read_sessions),
            ("orca", read_orca),
        ):
            try:
                out[key] = fn()
            except Exception as e:  # uma fonte com problema não derruba as outras
                out[key] = {"status": f"erro: {e}"} if key == "orca" else None
        return out
