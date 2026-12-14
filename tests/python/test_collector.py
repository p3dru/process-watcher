import os
import socket
import subprocess
import time
from collections import namedtuple

import collector
import psutil
import pytest

Addr = namedtuple("Addr", "ip port")
Conn = namedtuple("Conn", "fd family type laddr raddr status pid")


def conn(ip, port, *, tcp=True, status="LISTEN", raddr=(), pid=None):
    return Conn(
        -1,
        socket.AF_INET,
        socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM,
        Addr(ip, port),
        raddr,
        status if tcp else "NONE",
        pid,
    )


# ------------------------------------------------------------- sistema ---
def test_read_system_has_expected_fields():
    s = collector.read_system()
    for key in ("cpu", "mem", "mem_used", "mem_total", "load1", "load_pct", "uptime", "nprocs", "t"):
        assert key in s
    assert 0 <= s["mem"] <= 100
    assert s["nprocs"] > 0


def test_read_procs_marks_own_processes():
    procs = collector.read_procs(limit=500)
    me = [p for p in procs if p["pid"] == os.getpid()]
    assert me and me[0]["own"] is True


# -------------------------------------------------------------- portas ---
def test_ports_keep_most_exposed_address_and_skip_clients(monkeypatch):
    fake = [
        conn("127.0.0.1", 8080, pid=None),
        conn("0.0.0.0", 8080, pid=os.getpid()),  # mesma porta, exposta
        conn("127.0.0.1", 5432),  # só local
        conn("10.0.0.5", 443, status="ESTABLISHED"),  # conexão de cliente: ignora
        conn("0.0.0.0", 5353, tcp=False),  # udp em escuta
        conn("0.0.0.0", 40000, tcp=False, raddr=Addr("8.8.8.8", 53)),  # udp conectado: ignora
    ]
    monkeypatch.setattr(psutil, "net_connections", lambda kind: fake)
    ports = collector.read_ports()
    assert [(p["proto"], p["port"], p["local"]) for p in ports] == [
        ("tcp", 5432, True),
        ("tcp", 8080, False),
        ("udp", 5353, False),
    ]
    assert ports[1]["proc"] == psutil.Process().name()


def test_ports_access_denied_returns_empty(monkeypatch):
    def deny(kind):
        raise psutil.AccessDenied()

    monkeypatch.setattr(psutil, "net_connections", deny)
    assert collector.read_ports() == []


# -------------------------------------------------------------- docker ---
def test_docker_missing_socket(monkeypatch, tmp_path):
    monkeypatch.setenv("PW_DOCKER_SOCK", str(tmp_path / "nao-existe.sock"))
    assert collector.DockerProbe().containers()["status"] == "ausente"


def test_docker_lists_running_first(docker):
    d = collector.DockerProbe().containers()
    assert d["status"] == "ok" and d["total"] == 5
    states = [c["state"] for c in d["items"]]
    assert states[:3] == ["running"] * 3
    assert d["items"][0]["ports"]


def test_docker_stats_needs_two_samples(docker):
    probe = collector.DockerProbe()
    items = probe.containers()["items"]
    probe.stats(items)
    first = probe.usage[items[0]["id"]]
    assert first["cpu"] is None and first["mem"] > 0
    time.sleep(0.3)
    probe.stats(items)
    assert probe.usage[items[0]["id"]]["cpu"] is not None


def test_docker_actions(docker):
    probe = collector.DockerProbe()
    probe.containers()
    assert probe.action("stop", "a1") == (True, "ok")
    assert docker.containers["a1"]["state"] == "exited"
    assert probe.action("stop", "a1") == (True, "já estava nesse estado")
    assert probe.action("start", "a1") == (True, "ok")
    assert probe.action("restart", "a1")[0]
    assert ("POST", "/containers/a1/restart") in docker.calls


def test_docker_action_rejects_unknown(docker):
    probe = collector.DockerProbe()
    probe.containers()
    assert probe.action("rm", "a1") == (False, "ação desconhecida: rm")
    assert probe.action("stop", "zz") == (False, "contêiner não encontrado")
    assert not [c for c in docker.calls if c[0] == "POST"]


# ------------------------------------------------------------ processos ---
@pytest.fixture
def sleeper():
    p = subprocess.Popen(["sleep", "30"])
    yield p
    p.kill()
    p.wait()


def test_kill_checks_name(sleeper):
    ok, msg = collector.kill_process(sleeper.pid, "outro-nome")
    assert not ok and "mudou" in msg
    assert sleeper.poll() is None


def test_kill_terminates_own_process(sleeper):
    assert collector.kill_process(sleeper.pid, "sleep") == (True, "ok")
    assert sleeper.wait(timeout=3) is not None


def test_kill_refuses_monitor_itself():
    ok, _ = collector.kill_process(os.getpid(), psutil.Process().name())
    assert not ok


def test_kill_missing_process():
    assert collector.kill_process(2**22 + 7, "x") == (False, "o processo já terminou")
