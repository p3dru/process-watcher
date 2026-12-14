"""Leitura do uso do Claude Code e do Codex, das sessões rodando e do Orca."""

import json
import os
import stat
import time
from datetime import datetime, timezone

import agents


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def claude_line(ts, mid, req, inp=100, out=50, cache=1000, model="claude-opus-5-5"):
    return json.dumps(
        {
            "type": "assistant",
            "timestamp": iso(ts),
            "requestId": req,
            "message": {
                "id": mid,
                "model": model,
                "usage": {
                    "input_tokens": inp,
                    "output_tokens": out,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": cache,
                },
            },
        }
    )


def write(path, lines, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode) as f:
        for line in lines:
            f.write(line + "\n")


# ------------------------------------------------------------ Claude ---
def test_claude_usage_sums_today_and_block(tmp_path):
    now = time.time()
    f = tmp_path / "projects" / "-home-me-app" / "s1.jsonl"
    write(
        str(f),
        [
            claude_line(now - 600, "m1", "r1"),
            claude_line(now - 300, "m2", "r2", inp=10, out=5),
            json.dumps({"type": "user", "timestamp": iso(now - 200), "message": {"content": "oi"}}),
            "linha quebrada {",
            claude_line(now - 9 * 86400, "velho", "r0"),  # fora da semana
        ],
    )
    u = agents.ClaudeUsage([str(tmp_path)])
    r = u.read(now)
    assert r["week"] == 165
    assert r["block"]["tokens"] == 165 and r["block"]["msgs"] == 2
    assert r["block"]["end"] > now
    assert r["models"] == ["claude-opus-5-5"]


def test_claude_usage_is_incremental_and_dedupes(tmp_path):
    now = time.time()
    f = str(tmp_path / "projects" / "p" / "s.jsonl")
    write(f, [claude_line(now - 60, "m1", "r1")])
    u = agents.ClaudeUsage([str(tmp_path)])
    assert u.read(now)["week"] == 150
    # resposta repetida (sessão retomada em outro arquivo) não conta duas vezes
    write(str(tmp_path / "projects" / "p" / "s2.jsonl"), [claude_line(now - 60, "m1", "r1")])
    write(f, [claude_line(now - 30, "m2", "r2")], mode="a")
    assert u.read(now)["week"] == 300


def test_claude_block_closed_after_five_hours(tmp_path):
    now = time.time()
    write(str(tmp_path / "projects" / "p" / "s.jsonl"), [claude_line(now - 6 * 3600, "m1", "r1")])
    r = agents.ClaudeUsage([str(tmp_path)]).read(now)
    assert r["block"] is None
    assert r["week"] == 150


def test_claude_absent_returns_none(tmp_path):
    assert agents.ClaudeUsage([str(tmp_path / "nada")]).read() is None


# ------------------------------------------------------------- Codex ---
def codex_line(ts, total, primary=None, secondary=None):
    payload = {"type": "token_count", "info": {"last_token_usage": {"total_tokens": total}}}
    if primary is not None:
        payload["rate_limits"] = {
            "plan_type": "plus",
            "primary": {"used_percent": primary, "window_minutes": 300, "resets_at": int(ts + 3600)},
            "secondary": {"used_percent": secondary, "window_minutes": 10080, "resets_at": int(ts + 86400)},
        }
    return json.dumps({"timestamp": iso(ts), "type": "event_msg", "payload": payload})


def test_codex_usage_and_limits(tmp_path):
    now = time.time()
    write(
        str(tmp_path / "sessions" / "2026" / "12" / "14" / "rollout-a.jsonl"),
        [
            json.dumps({"timestamp": iso(now - 100), "type": "response_item", "payload": {}}),
            codex_line(now - 90, 1000, primary=20.0, secondary=5.0),
            codex_line(now - 30, 500, primary=42.5, secondary=7.0),
        ],
    )
    r = agents.CodexUsage(str(tmp_path)).read(now)
    assert r["week"] == 1500
    assert r["limits"]["primary"]["used"] == 42.5
    assert r["limits"]["secondary"]["minutes"] == 10080
    assert r["limits"]["plan"] == "plus"


def test_codex_expired_window_is_hidden(tmp_path):
    now = time.time()
    write(str(tmp_path / "sessions" / "r.jsonl"), [codex_line(now - 2 * 86400, 10, primary=90.0, secondary=50.0)])
    r = agents.CodexUsage(str(tmp_path)).read(now)
    assert r["limits"] is None


# -------------------------------------------------------------- Orca ---
def fake_orca(tmp_path, body: str, code: int = 0) -> str:
    exe = tmp_path / "orca"
    exe.write_text(f"#!/bin/sh\ncat <<'EOF'\n{body}\nEOF\nexit {code}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def test_orca_lists_agents(tmp_path, monkeypatch):
    rows = [
        {"orcaSessionId": "a", "agent": "claude", "kind": "chat", "state": "done", "workspace": "fix-login",
         "title": "Login", "lastAssistantMessage": "Pronto.\n\nCorrigido.", "updatedAt": 1000},
        {"orcaSessionId": "b", "agent": "codex", "kind": "terminal", "state": "working", "workspace": "promo",
         "title": None, "lastAssistantMessage": None, "updatedAt": 2000},
    ]  # fmt: skip
    body = json.dumps({"id": "1", "ok": True, "result": {"agents": rows, "truncated": False}})
    monkeypatch.setenv("PW_ORCA_BIN", fake_orca(tmp_path, body))
    r = agents.read_orca()
    assert r["status"] == "ok" and r["total"] == 2 and r["working"] == 1
    assert [a["id"] for a in r["agents"]] == ["b", "a"]  # trabalhando primeiro
    assert r["agents"][1]["last"] == "Pronto. Corrigido."


def test_orca_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("PW_ORCA_BIN", fake_orca(tmp_path, "Orca is not running", code=1))
    assert agents.read_orca() == {"status": "fechado", "agents": []}


def test_orca_missing(monkeypatch):
    monkeypatch.delenv("PW_ORCA_BIN", raising=False)
    monkeypatch.setattr(agents.shutil, "which", lambda _name: None)
    assert agents.read_orca() is None


# ------------------------------------------------------------ sessões ---
def test_sessions_finds_agent_processes(tmp_path):
    import subprocess

    exe = tmp_path / "codex"
    os.symlink("/bin/sleep", exe)
    p = subprocess.Popen([str(exe), "30"], cwd=tmp_path)
    try:
        time.sleep(0.2)
        found = [s for s in agents.read_sessions() if s["pid"] == p.pid]
        assert found and found[0]["agent"] == "Codex" and found[0]["cwd"] == str(tmp_path)
    finally:
        p.kill()
        p.wait()
