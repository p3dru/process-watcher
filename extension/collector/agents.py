"""Agentes de IA: uso do Claude Code, do Codex e do Antigravity, sessões rodando e Orca.

Quase tudo aqui é leitura local, sem rede e sem chave de API:

- Claude Code grava cada resposta, com o uso de tokens, em
  ~/.claude/projects/<projeto>/<sessão>.jsonl. Lemos esses arquivos de forma
  incremental (só o que foi acrescentado desde a última leitura).
- Codex grava as sessões em ~/.codex/sessions/AAAA/MM/DD/rollout-*.jsonl. Os
  eventos "token_count" trazem os tokens e, quando o plano tem limite, o
  percentual usado da janela de 5 horas e da semana.
- Antigravity CLI (agy) responde `agy usage --json` com a cota de cada grupo
  de modelos (Gemini; Claude e GPT), na janela de 5 horas e na semana. É a
  única leitura que vai à rede: o agy pergunta aos servidores do Google com o
  login que ele já tem. Por isso o resultado fica guardado por alguns minutos.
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
    "agy": "Antigravity",
}
AGY_TTL = 180  # segundos entre duas consultas ao `agy usage`
AGY_WINDOWS = {"5h": "Janela de 5 h", "weekly": "Semana"}


def _ts(value) -> float | None:
    """Converte o timestamp ISO 8601 dos logs em segundos desde a época."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _midnight(now: float) -> float:
    lt = time.localtime(now)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


class _JsonlTail:
    """Lê só as linhas novas de vários arquivos .jsonl, lembrando onde parou."""

    def __init__(self):
        self.offsets: dict[str, int] = {}
        self.path = ""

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
            self.path = path  # arquivo das linhas que vão para on_record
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
        # Uma resposta vira várias linhas no .jsonl (uma por bloco: raciocínio,
        # texto, ferramenta), todas com o mesmo id. As primeiras trazem o uso
        # parcial do streaming; fica o maior valor visto para cada resposta.
        self.by_key: dict[str, list] = {}
        self.entries: list[list] = []  # [ts, entrada+saída, cache, modelo]

    def _on_record(self, rec: dict) -> None:
        msg = rec.get("message")
        if rec.get("type") != "assistant" or not isinstance(msg, dict):
            return
        usage = msg.get("usage")
        ts = _ts(rec.get("timestamp"))
        if not isinstance(usage, dict) or ts is None:
            return
        model = str(msg.get("model") or "")
        if model == "<synthetic>":  # mensagens geradas pelo próprio Claude Code, sem API
            return
        io = _int(usage.get("input_tokens")) + _int(usage.get("output_tokens"))
        cache = _int(usage.get("cache_creation_input_tokens")) + _int(usage.get("cache_read_input_tokens"))
        entry = [ts, io, cache, model]
        if not msg.get("id"):
            self.entries.append(entry)
            return
        # A mesma resposta aparece em várias linhas e, em sessões retomadas, em
        # mais de um arquivo: conta uma vez só, com o uso final.
        key = f"{msg.get('id')}:{rec.get('requestId')}"
        prev = self.by_key.get(key)
        if prev is None:
            self.by_key[key] = entry
            self.entries.append(entry)
        else:
            prev[1] = max(prev[1], io)
            prev[2] = max(prev[2], cache)

    def read(self, now: float | None = None) -> dict | None:
        now = now or time.time()
        paths = []
        for root in self.roots:
            paths += _recent(os.path.join(root, "projects", "**", "*.jsonl"), now)
        if not paths and not self.entries:
            return None
        self.tail.read(sorted(set(paths)), self._on_record)
        self.entries = [e for e in self.entries if now - e[0] < WEEK]
        self.entries.sort(key=lambda e: e[0])
        if len(self.by_key) > 2 * len(self.entries) + 1000:
            alive = {id(e) for e in self.entries}
            self.by_key = {k: e for k, e in self.by_key.items() if id(e) in alive}

        today = _midnight(now)
        day = [e for e in self.entries if e[0] >= today]
        # "today" e "week" somam tudo que a API cobrou, cache incluído, como o
        # /cost do Claude Code e o ccusage; "*_io" é só entrada + saída.
        out = {
            "today": sum(e[1] + e[2] for e in day),
            "today_io": sum(e[1] for e in day),
            "today_cache": sum(e[2] for e in day),
            "week": sum(e[1] + e[2] for e in self.entries),
            "week_io": sum(e[1] for e in self.entries),
            "msgs_today": len(day),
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
                "tokens": sum(e[1] + e[2] for e in inside),
                "tokens_io": sum(e[1] for e in inside),
                "msgs": len(inside),
            }
        models = {}
        for e in day:
            if e[3]:
                models[e[3]] = models.get(e[3], 0) + e[1] + e[2]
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


# -------------------------------------------------------- Antigravity ---
def agy_binary() -> str | None:
    return os.environ.get("PW_AGY_BIN") or shutil.which("agy")


def _fraction(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return min(1.0, max(0.0, f)) if f == f else None


def parse_agy_usage(text: str, now: float) -> list[dict] | None:
    """Os grupos de cota de `agy usage --json`. None quando não é uma lista de cotas."""
    try:
        data = json.loads(text or "null")
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("status") not in (None, "SUCCESS"):
        return None
    body = data.get("command", {}).get("data") if isinstance(data.get("command"), dict) else data
    groups = body.get("groups") if isinstance(body, dict) else None
    if not isinstance(groups, list):
        return None
    out = []
    for g in groups:
        if not isinstance(g, dict) or not isinstance(g.get("buckets"), list):
            continue
        name = str(g.get("name") or g.get("displayName") or "Modelos").strip()
        if name.lower().endswith(" models"):
            name = name[: -len(" models")]
        windows = []
        for b in g["buckets"]:
            if not isinstance(b, dict):
                continue
            bid = str(b.get("id") or b.get("bucketId") or "")
            win = b.get("window")
            if win not in AGY_WINDOWS:
                win = "weekly" if bid.endswith(("-weekly", "-7d")) else "5h" if bid.endswith("-5h") else None
            disabled = b.get("disabled") is True
            frac = _fraction(b.get("remaining_fraction", b.get("remainingFraction")))
            if frac is None and not disabled:
                continue
            reset = _ts(b.get("reset_time", b.get("resetTime")))
            if reset is not None and reset <= now:
                reset = None
            windows.append(
                {
                    "window": win,
                    "label": AGY_WINDOWS.get(win, bid or "Cota"),
                    "used": None if disabled else round((1 - frac) * 100, 1),
                    "resets_at": reset,
                    "disabled": disabled,
                }
            )
        if windows:
            order = {"5h": 0, "weekly": 1}
            windows.sort(key=lambda w: order.get(w["window"], 2))
            out.append({"name": name, "windows": windows})
    return out


class AgyUsage:
    """Cota do Antigravity por grupo de modelos, de `agy usage --json` (agy 1.5.22+).

    A consulta vai aos servidores do Google e leva uns segundos, então só roda
    a cada AGY_TTL segundos; nesse meio tempo devolve a última resposta.
    """

    def __init__(self, ttl: float = AGY_TTL, timeout: float = 15.0):
        self.ttl = ttl
        self.timeout = timeout
        self.last: dict | None = None
        self.checked = 0.0

    def _run(self, exe: str, now: float) -> dict:
        try:
            res = subprocess.run(
                [exe, "usage", "--json"],
                capture_output=True,
                text=True,
                timeout=self.timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            return {"status": "sem resposta"}
        except OSError as e:
            return {"status": f"erro: {e.strerror or e}"}
        groups = parse_agy_usage(res.stdout, now)
        if groups is None:
            err = f"{res.stderr}\n{res.stdout}".lower()
            if "unknown command" in err or "unknown flag" in err or "not defined" in err:
                return {"status": "agy antigo: atualize com `agy update`"}
            if "login" in err or "sign in" in err or "not signed" in err:
                return {"status": "faça login com `agy login`"}
            return {"status": "resposta inesperada"}
        return {"status": "ok", "t": now, "groups": groups}

    def read(self, now: float | None = None) -> dict | None:
        now = now or time.time()
        exe = agy_binary()
        if not exe:
            return None
        if self.last is not None and now - self.checked < self.ttl:
            return self.last
        self.checked = now
        fresh = self._run(exe, now)
        if fresh["status"] != "ok" and self.last and self.last.get("status") == "ok":
            # Falhou agora: mostra a última leitura boa, avisando a idade dela.
            fresh = {**self.last, "stale": fresh["status"]}
        self.last = fresh
        return fresh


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
        self.agy = AgyUsage()
        from limits import ClaudeLimits, CodexLimits

        self.claude_limits = ClaudeLimits()
        self.codex_limits = CodexLimits()
        from chats import ChatsProbe  # depois daqui: chats.py usa as funções deste módulo

        self.chats = ChatsProbe()

    def _claude(self) -> dict | None:
        """Tokens dos logs + percentual de cada limite do plano (o mesmo do /usage)."""
        usage = self.claude.read()
        lim = self.claude_limits.read()
        if usage is None and lim is None:
            return None
        usage = usage or {"today": 0, "today_io": 0, "today_cache": 0, "week": 0, "week_io": 0,
                          "msgs_today": 0, "block": None, "models": []}  # fmt: skip
        usage["plan_limits"] = lim
        return usage

    def _codex(self) -> dict | None:
        """Tokens dos logs; os limites vêm do `codex app-server` (como o /status) e,
        se ele falhar, do último evento gravado nos logs."""
        usage = self.codex.read()
        lim = self.codex_limits.read()
        if usage is None and lim is None:
            return None
        usage = usage or {"today": 0, "week": 0, "limits": None}
        if lim and lim.get("status") == "ok":
            usage["limits"] = {k: v for k, v in lim.items() if k != "status"}
        elif lim:
            usage["limits_error"] = lim["status"]
            if usage.get("limits"):
                usage["limits"]["source"] = "logs"
        return usage

    def read(self) -> dict:
        out: dict = {"t": time.time()}
        for key, fn in (
            ("claude", self._claude),
            ("codex", self._codex),
            ("agy", self.agy.read),
            ("sessions", read_sessions),
            ("orca", read_orca),
            ("chats", lambda: self.chats.read(out.get("sessions") or [])),
        ):
            try:
                out[key] = fn()
            except Exception as e:  # uma fonte com problema não derruba as outras
                out[key] = {"status": f"erro: {e}"} if key in ("orca", "agy") else None
        return out
