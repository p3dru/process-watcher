"""Conversas ativas do Claude Code, do Codex, do Gemini CLI e do Antigravity."""

import json
import os
import stat
import time

import chats
from test_agents import claude_line, iso, write


def user_line(ts, text, **extra):
    return json.dumps({"type": "user", "timestamp": iso(ts), "cwd": "/home/me/app", "sessionId": "abc",
                       "message": {"role": "user", "content": text}, **extra})  # fmt: skip


def test_claude_conversation(tmp_path):
    now = time.time()
    write(
        str(tmp_path / "claude" / "projects" / "-home-me-app" / "abc.jsonl"),
        [
            user_line(now - 300, "<command-name>/clear</command-name>"),
            user_line(now - 200, "corrige o login"),
            claude_line(now - 190, "m1", "r1"),
            user_line(now - 100, [{"type": "tool_result", "content": "ok"}]),
            user_line(now - 60, [{"type": "text", "text": "agora   roda os testes"}]),
            user_line(now - 50, "contexto interno", isMeta=True),
        ],
    )
    # subagente na subpasta da sessão: não vira outra conversa
    write(str(tmp_path / "claude" / "projects" / "-home-me-app" / "abc" / "subagents" / "a.jsonl"),
          [user_line(now - 40, "tarefa do subagente")])  # fmt: skip
    p = chats.ChatsProbe([str(tmp_path / "claude")], str(tmp_path / "codex"), str(tmp_path / "gemini"))
    r = p.read([{"name": "claude", "cwd": "/home/me/app"}], now)
    c = r["claude"]
    assert c["total"] == 1 and c["open"] == 1
    item = c["items"][0]
    assert item["id"] == "abc" and item["cwd"] == "/home/me/app"
    assert item["title"] == "corrige o login" and item["last"] == "agora roda os testes"
    assert item["prompts"] == 2 and item["model"] == "claude-opus-5-5"
    assert r["codex"] == {"total": 0, "open": 0, "items": []}


def test_claude_summary_is_title_and_old_files_ignored(tmp_path):
    now = time.time()
    base = tmp_path / "projects" / "p"
    write(str(base / "a.jsonl"), [json.dumps({"type": "summary", "summary": "Login com Google"}),
                                  user_line(now - 30, "oi")])  # fmt: skip
    old = base / "velho.jsonl"
    write(str(old), [user_line(now - 5 * 3600, "antigo")])
    os.utime(old, (now - 5 * 3600, now - 5 * 3600))
    r = chats.ChatsProbe([str(tmp_path)], str(tmp_path / "x"), str(tmp_path / "y")).read([], now)
    assert [i["title"] for i in r["claude"]["items"]] == ["Login com Google"]
    assert r["claude"]["items"][0]["open"] is False


def test_codex_conversation(tmp_path):
    now = time.time()
    write(
        str(tmp_path / "sessions" / "2026" / "12" / "18" / "rollout-x.jsonl"),
        [
            json.dumps({"timestamp": iso(now - 100), "type": "session_meta", "payload": {"id": "cx1", "cwd": "/w"}}),
            json.dumps({"timestamp": iso(now - 90), "type": "turn_context", "payload": {"model": "gpt-6-codex"}}),
            json.dumps({"timestamp": iso(now - 80), "type": "event_msg",
                        "payload": {"type": "user_message", "message": "<environment_context>…"}}),
            json.dumps({"timestamp": iso(now - 70), "type": "event_msg",
                        "payload": {"type": "user_message", "message": "migra o banco"}}),
        ],
    )  # fmt: skip
    r = chats.ChatsProbe([], str(tmp_path), str(tmp_path / "g")).read([{"name": "codex", "cwd": "/w"}], now)
    item = r["codex"]["items"][0]
    assert item["id"] == "cx1" and item["model"] == "gpt-6-codex" and item["open"]
    assert item["title"] == "migra o banco" and item["prompts"] == 1
    assert abs(item["updated"] - (now - 70)) < 1


def test_gemini_cli_and_antigravity(tmp_path, monkeypatch):
    now = time.time()
    proj = tmp_path / "tmp" / "meu-app"
    (proj / "chats").mkdir(parents=True)
    (proj / ".project_root").write_text("/home/me/meu-app\n")
    (proj / "chats" / "session-2026-12-18T10-00-aaaa.json").write_text(json.dumps({
        "sessionId": "g1", "lastUpdated": iso(now - 30),
        "messages": [{"type": "user", "content": "explica o código"},
                     {"type": "gemini", "content": "…", "model": "gemini-4-pro"},
                     {"type": "user", "content": [{"text": "e os testes?"}]}],
    }))  # fmt: skip
    conv = tmp_path / "antigravity-cli" / "conversations"
    conv.mkdir(parents=True)
    agy_id = "0b4c2f9e-1111-2222-3333-444455556666"
    (conv / f"{agy_id}.db").write_bytes(b"x")
    (conv / "11111111-1111-1111-1111-111111111111.db").write_bytes(b"")  # vazia: ignorada
    exe = tmp_path / "agy"
    exe.write_text(
        "#!/bin/sh\ncat <<'EOF'\nID  SIZE  MODIFIED  STATUS  TITLE\n"
        f"{agy_id}  1.2 MB  2026-12-18 10:00  active  Refatorar o parser\nEOF\n"
    )
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PW_AGY_BIN", str(exe))
    r = chats.ChatsProbe([], str(tmp_path / "c"), str(tmp_path)).read([], now)
    g = r["gemini"]
    assert g["total"] == 2 and g["open"] == 1
    assert g["items"][0]["source"] == "Antigravity" and g["items"][0]["title"] == "Refatorar o parser"
    cli = g["items"][1]
    assert cli["source"] == "Gemini CLI" and cli["cwd"] == "/home/me/meu-app"
    assert cli["title"] == "explica o código" and cli["last"] == "e os testes?" and cli["model"] == "gemini-4-pro"


def test_probe_includes_chats(tmp_path, monkeypatch):
    import agents

    monkeypatch.setattr(agents, "read_orca", lambda: None)
    out = agents.AgentsProbe().read()
    assert set(out["chats"]) >= {"claude", "codex", "gemini", "window"}
