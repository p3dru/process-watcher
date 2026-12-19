"""Limites do plano: /api/oauth/usage do Claude e `codex app-server` do Codex."""

import json
import stat
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import limits
import pytest


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    for k in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(k, raising=False)


CLAUDE_BODY = {
    "five_hour": {"utilization": 37.0, "resets_at": "2099-01-01T05:00:00+00:00"},
    "seven_day": {"utilization": 12.5, "resets_at": "2099-01-07T00:00:00+00:00"},
    "seven_day_opus": None,
    "limits": [
        {"kind": "weekly_scoped", "percent": 40, "resets_at": "2099-01-07T00:00:00Z",
         "scope": {"model": {"display_name": "Opus"}}},
        {"kind": "other", "percent": 99},
    ],
}  # fmt: skip


def serve(status=200, body=CLAUDE_BODY):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen.append({k.lower(): v for k, v in self.headers.items()})
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *_):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/api/oauth/usage", seen


def creds(tmp_path, expires=None):
    p = tmp_path / ".credentials.json"
    oauth = {"accessToken": "tok-123", "subscriptionType": "max"}
    if expires is not None:
        oauth["expiresAt"] = int(expires * 1000)
    p.write_text(json.dumps({"claudeAiOauth": oauth}))
    return [str(p)]


def test_claude_limits_reads_usage_endpoint(tmp_path):
    srv, url, seen = serve()
    try:
        lim = limits.ClaudeLimits(creds(tmp_path, time.time() + 3600), url).read()
    finally:
        srv.shutdown()
    assert lim["status"] == "ok" and lim["plan"] == "max"
    assert [(w["label"], w["used"]) for w in lim["windows"]] == [
        ("Janela de 5 h", 37.0),
        ("Semana", 12.5),
        ("Semana · Opus", 40.0),
    ]
    assert seen[0]["authorization"] == "Bearer tok-123"
    assert seen[0]["anthropic-beta"] == "oauth-2025-04-20"


def test_claude_limits_backs_off_and_keeps_last_good(tmp_path):
    srv, url, _ = serve()
    lim = limits.ClaudeLimits(creds(tmp_path), url, ttl=10)
    now = time.time()
    try:
        assert lim.read(now)["status"] == "ok"
    finally:
        srv.shutdown()
    srv, url, _ = serve(status=429, body={})
    lim.url = url
    try:
        r = lim.read(now + 11)
    finally:
        srv.shutdown()
    assert r["status"] == "ok" and r["stale"].startswith("muitas consultas")
    assert lim.wait == 20  # dobrou a espera


def test_claude_limits_expired_login_and_missing(tmp_path):
    r = limits.ClaudeLimits(creds(tmp_path, time.time() - 60), "http://127.0.0.1:9/").read()
    assert r["status"].startswith("login vencido")
    assert limits.ClaudeLimits([str(tmp_path / "nada.json")]).read() is None


FAKE_APP_SERVER = r"""
import json, sys
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("method") == "initialize":
        print(json.dumps({"id": msg["id"], "result": {"userAgent": "fake"}}), flush=True)
    elif msg.get("method") == "account/rateLimits/read":
        print(json.dumps({"method": "account/updated", "params": {}}), flush=True)
        print(json.dumps({"id": msg["id"], "result": RESULT}), flush=True)
"""


def fake_codex(tmp_path, result):
    script = tmp_path / "app_server.py"
    script.write_text(FAKE_APP_SERVER.replace("RESULT", repr(result).replace("None", "None")))
    exe = tmp_path / "codex"
    exe.write_text(f"#!/bin/sh\nexec {sys.executable} {script}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


def test_codex_limits_from_app_server(tmp_path, monkeypatch):
    reset = int(time.time()) + 3600
    result = {
        "rateLimits": {"limitId": "codex", "planType": "plus",
                       "primary": {"usedPercent": 63, "windowDurationMins": 300, "resetsAt": reset},
                       "secondary": {"usedPercent": 21, "windowDurationMins": 10080, "resetsAt": reset + 86400}},
        "rateLimitsByLimitId": {
            "codex": {"limitId": "codex"},
            "codex_other": {"limitName": "GPT-6 Spark",
                            "primary": {"usedPercent": 5, "windowDurationMins": 300, "resetsAt": reset}},
        },
    }  # fmt: skip
    monkeypatch.setenv("PW_CODEX_BIN", fake_codex(tmp_path, result))
    r = limits.CodexLimits().read()
    assert r["status"] == "ok" and r["plan"] == "plus"
    assert r["primary"] == {"used": 63.0, "minutes": 300, "resets_at": float(reset)}
    assert r["secondary"]["minutes"] == 10080
    assert r["extra"] == [{"name": "GPT-6 Spark", "primary": {"used": 5.0, "minutes": 300, "resets_at": float(reset)}}]


def test_codex_limits_not_logged_in(tmp_path, monkeypatch):
    script = tmp_path / "s.py"
    script.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    m = json.loads(line)\n"
        "    if 'id' in m and m['method'] == 'initialize':\n"
        "        print(json.dumps({'id': m['id'], 'result': {}}), flush=True)\n"
        "    elif 'id' in m:\n"
        "        print(json.dumps({'id': m['id'], 'error': {'code': -32600,"
        " 'message': 'codex account authentication required to read rate limits'}}), flush=True)\n"
    )
    exe = tmp_path / "codex"
    exe.write_text(f"#!/bin/sh\nexec {sys.executable} {script}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PW_CODEX_BIN", str(exe))
    assert limits.CodexLimits().read()["status"] == "faça login com `codex login`"


def test_probe_prefers_app_server_limits(tmp_path, monkeypatch):
    import agents

    p = agents.AgentsProbe()
    p.codex = agents.CodexUsage(str(tmp_path))
    p.claude = agents.ClaudeUsage([str(tmp_path)])
    monkeypatch.setattr(p.codex_limits, "read", lambda: {"status": "ok", "t": 1, "plan": "pro", "primary": {"used": 9}})
    monkeypatch.setattr(p.claude_limits, "read", lambda: {"status": "ok", "windows": []})
    c = p._codex()
    assert c["limits"]["primary"]["used"] == 9 and c["limits"]["plan"] == "pro"
    assert p._claude()["plan_limits"]["status"] == "ok"
