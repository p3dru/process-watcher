"""Testa o processo coletor de ponta a ponta, pelo mesmo protocolo da extensão."""

import json
import os
import select
import subprocess
import sys
import time

from conftest import COLLECTOR_DIR

DAEMON = os.path.join(COLLECTOR_DIR, "daemon.py")


def read_until(proc, pred, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r, _, _ = select.select([proc.stdout], [], [], 0.2)
        if not r:
            continue
        line = proc.stdout.readline()
        if not line:
            raise AssertionError("o coletor fechou a saída")
        msg = json.loads(line)
        if pred(msg):
            return msg
    raise AssertionError("tempo esgotado esperando mensagem")


def send(proc, obj):
    proc.stdin.write(json.dumps(obj) + "\n")
    proc.stdin.flush()


def start_daemon(env_sock):
    env = dict(os.environ, PW_DOCKER_SOCK=env_sock)
    return subprocess.Popen(
        [sys.executable, DAEMON], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env, bufsize=1
    )


def test_daemon_end_to_end(docker, monkeypatch):
    proc = start_daemon(os.environ["PW_DOCKER_SOCK"])
    try:
        snap = read_until(proc, lambda m: m["type"] == "snapshot" and m["docker"]["status"] == "ok")
        assert snap["sys"]["cpu"] >= 0
        assert {"procs", "ports", "self"} <= snap.keys()

        send(proc, {"cmd": "config", "intervals": {"sys": 1, "docker": 1}})
        send(proc, {"cmd": "docker", "req": 7, "action": "stop", "id": "b2"})
        res = read_until(proc, lambda m: m["type"] == "result" and m["req"] == 7)
        assert res["ok"] is True
        # a ação força uma nova leitura do Docker logo em seguida
        read_until(
            proc,
            lambda m: (
                m["type"] == "snapshot"
                and any(c["id"] == "b2" and c["state"] == "exited" for c in m["docker"]["items"])
            ),
            timeout=5,
        )

        send(proc, {"cmd": "nada", "req": 8})
        res = read_until(proc, lambda m: m["type"] == "result" and m["req"] == 8)
        assert res["ok"] is False
    finally:
        proc.stdin.close()  # a extensão saiu: o coletor deve terminar sozinho
        assert proc.wait(timeout=5) == 0
        proc.stdout.close()


def test_daemon_kill_command(docker, tmp_path):
    victim = subprocess.Popen(["sleep", "30"])
    proc = start_daemon(os.environ["PW_DOCKER_SOCK"])
    try:
        read_until(proc, lambda m: m["type"] == "snapshot")
        send(proc, {"cmd": "kill", "req": 1, "pid": victim.pid, "name": "sleep"})
        res = read_until(proc, lambda m: m["type"] == "result" and m["req"] == 1)
        assert res == {"type": "result", "req": 1, "ok": True, "message": "ok"}
        assert victim.wait(timeout=3) is not None
    finally:
        victim.kill()
        proc.stdin.close()
        proc.wait(timeout=5)
        proc.stdout.close()
