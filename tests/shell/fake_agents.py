#!/usr/bin/env python3
"""Cria dados de mentira para o card "Agentes de IA" no teste de fumaça.

Uso: fake_agents.py HOME WORK
  HOME/.claude/projects/...   log do Claude Code com algumas respostas recentes
  HOME/.codex/sessions/...    log do Codex com limites de 5 h e da semana
  WORK/orca                   script que imita `orca agent list --json`
  WORK/agy                    script que imita `agy usage --json`
  WORK/bin/claude             link para o sleep (aparece como sessão "claude")
"""

import json
import os
import sys
import time
from datetime import datetime, timezone

home, work = sys.argv[1:3]
now = time.time()


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def write(path, records):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


write(
    f"{home}/.claude/projects/-home-dev-process-watcher/sessao.jsonl",
    [
        {
            "type": "assistant",
            "timestamp": iso(now - 60 * i),
            "requestId": f"req{i}",
            "message": {
                "id": f"msg{i}",
                "model": "claude-opus-5-5",
                "usage": {"input_tokens": 1200 * i, "output_tokens": 800, "cache_read_input_tokens": 30000},
            },
        }
        for i in range(1, 40)
    ]
    + [
        {"type": "user", "timestamp": iso(now - 30), "cwd": "/home/dev/process-watcher", "sessionId": "sessao",
         "message": {"role": "user", "content": "Cria a aba de conversas ativas"}},
    ],
)  # fmt: skip

limits = {
    "plan_type": "plus",
    "primary": {"used_percent": 42.0, "window_minutes": 300, "resets_at": int(now + 2 * 3600)},
    "secondary": {"used_percent": 13.0, "window_minutes": 10080, "resets_at": int(now + 3 * 86400)},
}
write(
    f"{home}/.codex/sessions/2026/12/14/rollout-teste.jsonl",
    [
        {
            "timestamp": iso(now - 120),
            "type": "event_msg",
            "payload": {
                "type": "token_count",
                "info": {"last_token_usage": {"total_tokens": 250000}},
                "rate_limits": limits,
            },
        }
    ],
)

agents = [
    {"orcaSessionId": "s1", "kind": "chat", "agent": "claude", "state": "working", "workspace": "card-agentes",
     "repo": "process-watcher", "title": "Card de agentes de IA",
     "lastAssistantMessage": "Lendo os logs do Codex e somando os tokens do dia.", "updatedAt": int(now * 1000)},
    {"orcaSessionId": "s2", "kind": "terminal", "agent": "codex", "state": "waiting", "workspace": "tema-claro",
     "repo": "process-watcher", "title": "Tema claro", "lastAssistantMessage": "Posso aplicar a mudança?",
     "updatedAt": int(now * 1000) - 60000},
    {"orcaSessionId": "s3", "kind": "chat", "agent": "claude", "state": "done", "workspace": "docs",
     "repo": "process-watcher", "title": "Documentação", "lastAssistantMessage": "Pronto.",
     "updatedAt": int(now * 1000) - 600000},
]  # fmt: skip
body = json.dumps({"id": "1", "ok": True, "result": {"agents": agents, "truncated": False}})
orca = os.path.join(work, "orca")
with open(orca, "w") as f:
    f.write(f"#!/bin/sh\ncat <<'EOF'\n{body}\nEOF\n")
os.chmod(orca, 0o755)

bucket = {"remaining_fraction": 0.6, "reset_time": iso(now + 3 * 3600)}
usage = {
    "status": "SUCCESS",
    "command": {"data": {"groups": [
        {"name": "Gemini models", "buckets": [{"id": "gemini-5h", "window": "5h", **bucket},
                                              {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.9}]},
        {"name": "Claude and GPT models", "buckets": [{"id": "3p-5h", "window": "5h", "remaining_fraction": 1}]},
    ]}},
}  # fmt: skip
agy = os.path.join(work, "agy")
with open(agy, "w") as f:
    f.write(f"#!/bin/sh\ncat <<'EOF'\n{json.dumps(usage)}\nEOF\n")
os.chmod(agy, 0o755)

os.makedirs(os.path.join(work, "bin"), exist_ok=True)
link = os.path.join(work, "bin", "claude")
if not os.path.exists(link):
    os.symlink("/bin/sleep", link)
