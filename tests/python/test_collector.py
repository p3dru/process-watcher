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


def test_memory_used_matches_percent():
    s = collector.read_system()
    assert abs(s["mem_used"] / s["mem_total"] * 100 - s["mem"]) < 1.5


def test_proc_cpu_is_share_of_whole_machine(monkeypatch):
    calls = {"n": 0}

    def busy():
        while calls["n"] < 3_000_000:
            calls["n"] += 1

    collector.read_procs(limit=500)
    busy()
    me = [p for p in collector.read_procs(limit=500) if p["pid"] == os.getpid()][0]
    assert 0 <= me["cpu"] <= 100


def test_docker_sock_discovery(tmp_path, monkeypatch):
    monkeypatch.delenv("PW_DOCKER_SOCK", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("DOCKER_HOST", "unix:///tmp/outro.sock")
    assert collector.docker_sock() == "/tmp/outro.sock"
    monkeypatch.delenv("DOCKER_HOST")
    # contexto atual do Docker Desktop
    (tmp_path / ".docker" / "contexts" / "meta" / "abc").mkdir(parents=True)
    (tmp_path / ".docker" / "config.json").write_text('{"currentContext": "desktop-linux"}')
    (tmp_path / ".docker" / "contexts" / "meta" / "abc" / "meta.json").write_text(
        '{"Name": "desktop-linux", "Endpoints": {"docker": {"Host": "unix:///home/x/.docker/desktop/docker.sock"}}}'
    )
    assert collector.docker_sock() == "/home/x/.docker/desktop/docker.sock"
    (tmp_path / ".docker" / "config.json").write_text("{}")
    run = tmp_path / "run"
    run.mkdir()
    (run / "docker.sock").write_text("")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(run))
    monkeypatch.setattr(collector, "DEFAULT_SOCK", str(tmp_path / "nao-existe.sock"))
    assert collector.docker_sock() == str(run / "docker.sock")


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
    assert d["status"] == "ok" and d["total"] == 5 and d["running"] == 3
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


def test_kill_reports_process_that_ignores_sigterm_and_force_kills_it():
    stubborn = subprocess.Popen(["sh", "-c", "trap '' TERM; sleep 30"])
    try:
        time.sleep(0.2)
        ok, msg = collector.kill_process(stubborn.pid, "sh")
        assert not ok and "Forçar" in msg
        assert stubborn.poll() is None
        assert collector.kill_process(stubborn.pid, "sh", force=True) == (True, "ok")
        assert stubborn.wait(timeout=3) == -9
    finally:
        stubborn.kill()


def test_read_procs_includes_top_memory():
    procs = collector.read_procs(limit=3)
    top_mem = max(p.memory_info().rss for p in psutil.process_iter() if p.is_running())
    assert len({p["pid"] for p in procs}) == len(procs)
    assert max(p["mem"] for p in procs) >= top_mem * 0.9


def test_read_procs_query_finds_quiet_processes(sleeper):
    procs = collector.read_procs(limit=1, query="slee")
    assert any(p["pid"] == sleeper.pid for p in procs)
    assert any(p["pid"] == sleeper.pid for p in collector.read_procs(limit=1, query=str(sleeper.pid)))
