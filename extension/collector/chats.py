"""Conversas ativas de cada IA: Claude Code, Codex e Gemini (Gemini CLI e Antigravity).

"Ativa" é uma conversa que mudou nas últimas ACTIVE segundos. Para cada uma
o painel mostra o título (ou o primeiro pedido), o último pedido, a pasta, o
modelo e se o programa ainda está aberto naquela pasta.

Fontes, todas locais:

- Claude Code: ~/.claude/projects/<projeto>/<sessão>.jsonl (lidos de forma
  incremental). O título vem do resumo que o Claude Code grava ou do
  primeiro pedido.
- Codex: ~/.codex/sessions/AAAA/MM/DD/rollout-*.jsonl. O "session_meta" traz a
  pasta; os "user_message" trazem os pedidos.
- Gemini CLI: ~/.gemini/tmp/<projeto>/chats/session-*.json (um JSON por conversa).
- Antigravity (agy): ~/.gemini/antigravity-cli/conversations/<id>.db. O banco
  é protobuf sem schema público, então a data vem do arquivo e o título e o
  estado (active/idle) vêm de `agy conversations list`.
"""

from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import time

from agents import _JsonlTail, _ts, agy_binary

ACTIVE = 2 * 3600  # conversa que mudou nas últimas 2 horas
MAX_PER_AGENT = 8
AGY_LIST_TTL = 60
_AGY_ROW = re.compile(r"^\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b(.*)$", re.I)
_AGY_STATUS = re.compile(r"\s(active|idle)\s+(.*)$", re.I)


def _clean(text, limit: int = 140) -> str:
    if not isinstance(text, str):
        return ""
    return " ".join(text.split())[:limit]


def _text_of(content) -> str:
    """Texto de um conteúdo de mensagem: string ou lista de partes."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict) and p.get("type") in (None, "text", "input_text") and isinstance(p.get("text"), str):
                parts.append(p["text"])
            elif isinstance(p, str):
                parts.append(p)
        return " ".join(parts)
    return ""


def _is_prompt(text: str) -> bool:
    """Pedido escrito por alguém, e não texto que o próprio agente injeta."""
    t = text.lstrip()
    return bool(t) and not t.startswith(("<", "Caveat:", "[Request interrupted"))


def _recent_files(pattern: str, now: float, window: float) -> dict[str, float]:
    out = {}
    for p in glob.glob(pattern, recursive=True):
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        if now - m < window:
            out[p] = m
    return out


def _new(cid: str) -> dict:
    return {"id": cid, "title": "", "first": "", "last": "", "cwd": None, "model": "", "prompts": 0, "updated": None}


def _prompt(conv: dict, text: str) -> None:
    text = _clean(text)
    if not text:
        return
    conv["prompts"] += 1
    conv["last"] = text
    if not conv["first"]:
        conv["first"] = text


def _touch(conv: dict, ts: float | None) -> None:
    if ts is not None and (conv["updated"] is None or ts > conv["updated"]):
        conv["updated"] = ts


class _TailedChats:
    """Conversas em .jsonl lidas aos poucos; uma entrada por arquivo."""

    def __init__(self):
        self.tail = _JsonlTail()
        self.convs: dict[str, dict] = {}

    def _on_record(self, rec: dict) -> None:
        path = self.tail.path
        conv = self.convs.get(path)
        if conv is None:
            conv = self.convs[path] = _new(os.path.basename(path).rsplit(".", 1)[0])
        self.handle(conv, rec)

    def handle(self, conv: dict, rec: dict) -> None:  # pragma: no cover - sobrescrito
        raise NotImplementedError

    def collect(self, files: dict[str, float]) -> list[dict]:
        self.tail.read(sorted(files), self._on_record)
        for gone in set(self.convs) - set(files):
            del self.convs[gone]
        out = []
        for path, mtime in files.items():
            conv = self.convs.get(path)
            if conv is None:
                continue
            if conv["updated"] is None:
                conv["updated"] = mtime
            out.append(conv)
        return out


class ClaudeChats(_TailedChats):
    def __init__(self, roots: list[str]):
        super().__init__()
        self.roots = roots

    def handle(self, conv: dict, rec: dict) -> None:
        kind = rec.get("type")
        if kind == "summary" and isinstance(rec.get("summary"), str):
            conv["title"] = _clean(rec["summary"], 90)
            return
        for key in ("customTitle", "aiTitle"):
            if isinstance(rec.get(key), str):
                conv["title"] = _clean(rec[key], 90)
                return
        if isinstance(rec.get("cwd"), str):
            conv["cwd"] = rec["cwd"]
        if isinstance(rec.get("sessionId"), str):
            conv["id"] = rec["sessionId"]
        _touch(conv, _ts(rec.get("timestamp")))
        msg = rec.get("message")
        if not isinstance(msg, dict) or rec.get("isSidechain"):
            return
        if kind == "user" and not rec.get("isMeta"):
            text = _text_of(msg.get("content"))
            if _is_prompt(text):
                _prompt(conv, text)
        elif kind == "assistant" and msg.get("model") and msg["model"] != "<synthetic>":
            conv["model"] = str(msg["model"])

    def read(self, now: float) -> list[dict]:
        files = {}
        for root in self.roots:
            # só o nível da sessão: as subpastas guardam subagentes da mesma conversa
            files.update(_recent_files(os.path.join(root, "projects", "*", "*.jsonl"), now, ACTIVE))
        return self.collect(files)


class CodexChats(_TailedChats):
    def __init__(self, root: str):
        super().__init__()
        self.root = root

    def handle(self, conv: dict, rec: dict) -> None:
        payload = rec.get("payload")
        if not isinstance(payload, dict):
            return
        _touch(conv, _ts(rec.get("timestamp")))
        kind = rec.get("type")
        if kind == "session_meta":
            if isinstance(payload.get("id"), str):
                conv["id"] = payload["id"]
            if isinstance(payload.get("cwd"), str):
                conv["cwd"] = payload["cwd"]
        elif kind == "turn_context":
            if isinstance(payload.get("model"), str):
                conv["model"] = payload["model"]
            if isinstance(payload.get("cwd"), str):
                conv["cwd"] = payload["cwd"]
        elif kind == "event_msg" and payload.get("type") == "user_message":
            text = _text_of(payload.get("message"))
            if _is_prompt(text):
                _prompt(conv, text)

    def read(self, now: float) -> list[dict]:
        return self.collect(_recent_files(os.path.join(self.root, "sessions", "**", "rollout-*.jsonl"), now, ACTIVE))


class GeminiChats:
    """Gemini CLI (um JSON por conversa) e Antigravity (um banco por conversa)."""

    def __init__(self, root: str):
        self.root = root
        self.cache: dict[str, tuple[float, dict]] = {}
        self.agy_rows: dict[str, tuple[str, str]] = {}
        self.agy_checked = 0.0

    # ---- Gemini CLI
    def _parse_cli(self, path: str, mtime: float) -> dict | None:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        conv = _new(str(data.get("sessionId") or os.path.basename(path)))
        conv["source"] = "Gemini CLI"
        for m in data.get("messages") or []:
            if not isinstance(m, dict):
                continue
            if m.get("type") == "user":
                text = _text_of(m.get("content"))
                if _is_prompt(text):
                    _prompt(conv, text)
            elif m.get("type") == "gemini" and isinstance(m.get("model"), str):
                conv["model"] = m["model"]
        conv["updated"] = _ts(data.get("lastUpdated")) or mtime
        if isinstance(data.get("summary"), str):
            conv["title"] = _clean(data["summary"], 90)
        # pasta do projeto: o Gemini CLI grava .project_root ao lado de chats/
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(path)), ".project_root"), encoding="utf-8") as f:
                conv["cwd"] = f.read().strip() or None
        except OSError:
            pass
        return conv

    def _cli(self, now: float) -> list[dict]:
        files = _recent_files(os.path.join(self.root, "tmp", "*", "chats", "session-*.json"), now, ACTIVE)
        out = []
        for path, mtime in files.items():
            hit = self.cache.get(path)
            if hit is None or hit[0] != mtime:
                conv = self._parse_cli(path, mtime)
                if conv is None:
                    continue
                hit = self.cache[path] = (mtime, conv)
            out.append(hit[1])
        for gone in set(self.cache) - set(files):
            del self.cache[gone]
        return out

    # ---- Antigravity
    def _agy_list(self, now: float) -> None:
        if now - self.agy_checked < AGY_LIST_TTL:
            return
        self.agy_checked = now
        exe = agy_binary()
        if not exe:
            return
        try:
            res = subprocess.run(
                [exe, "conversations", "list", "--limit", "0"],
                capture_output=True,
                text=True,
                timeout=8,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            return
        rows = {}
        for line in (res.stdout or "").splitlines():
            m = _AGY_ROW.match(line)
            if not m:
                continue
            st = _AGY_STATUS.search(m.group(2))
            if st:
                title = st.group(2).strip()
                rows[m.group(1).lower()] = (st.group(1).lower(), "" if title == "(untitled)" else title)
        if rows or res.returncode == 0:
            self.agy_rows = rows

    def _agy(self, now: float) -> list[dict]:
        out = []
        for db in glob.glob(os.path.join(self.root, "antigravity-cli", "conversations", "*.db")):
            try:
                if os.path.getsize(db) == 0:
                    continue  # criada e ainda vazia
                mtime = max(os.path.getmtime(p) for p in (db, db + "-wal") if os.path.exists(p))
            except (OSError, ValueError):
                continue
            if now - mtime >= ACTIVE:
                continue
            conv = _new(os.path.basename(db)[:-3])
            conv["source"] = "Antigravity"
            conv["updated"] = mtime
            out.append(conv)
        if out:
            self._agy_list(now)
            for conv in out:
                status, title = self.agy_rows.get(conv["id"].lower(), ("", ""))
                conv["title"] = _clean(title, 90)
                if status == "active":
                    conv["open"] = True
        return out

    def read(self, now: float) -> list[dict]:
        return self._cli(now) + self._agy(now)


def _finish(convs: list[dict], open_cwds: set[str]) -> dict:
    rows = []
    for c in convs:
        row = dict(c)
        row["title"] = row["title"] or row["first"] or "(sem título)"
        row.pop("first", None)
        row["open"] = bool(row.get("open")) or (row["cwd"] in open_cwds if row["cwd"] else False)
        rows.append(row)
    rows.sort(key=lambda r: (not r["open"], -(r["updated"] or 0)))
    return {
        "total": len(rows),
        "open": sum(1 for r in rows if r["open"]),
        "items": rows[:MAX_PER_AGENT],
    }


class ChatsProbe:
    def __init__(
        self, claude_roots: list[str] | None = None, codex_root: str | None = None, gemini_root: str | None = None
    ):
        if claude_roots is None:
            env = os.environ.get("CLAUDE_CONFIG_DIR")
            home = os.path.expanduser("~")
            claude_roots = [
                p for p in (env, os.path.join(home, ".claude"), os.path.join(home, ".config", "claude")) if p
            ]
        self.claude = ClaudeChats(claude_roots)
        self.codex = CodexChats(codex_root or os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"))
        self.gemini = GeminiChats(gemini_root or os.path.expanduser("~/.gemini"))

    def read(self, sessions: list[dict], now: float | None = None) -> dict:
        now = now or time.time()
        cwds: dict[str, set[str]] = {}
        for s in sessions:
            if s.get("cwd"):
                cwds.setdefault((s.get("name") or "").lower(), set()).add(s["cwd"])
        out: dict = {"window": ACTIVE}
        for key, src, names in (
            ("claude", self.claude, ("claude",)),
            ("codex", self.codex, ("codex",)),
            ("gemini", self.gemini, ("gemini", "agy")),
        ):
            try:
                convs = src.read(now)
            except Exception:  # uma fonte com problema não derruba as outras
                convs = []
            open_cwds = set().union(*(cwds.get(n, set()) for n in names))
            out[key] = _finish(convs, open_cwds)
        return out
