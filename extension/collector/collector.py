"""Coleta de dados do Process Watcher.

Lê CPU, memória, temperatura, processos, portas em escuta e contêineres Docker.
Cada fonte tem o próprio intervalo, para gastar o mínimo de CPU.

O Docker é acessado direto pela API no socket Unix, sem chamar o comando
`docker` (que custaria muito mais por ciclo). Leituras usam GET; as ações
(start/stop/restart) usam POST e só acontecem quando o usuário pede.
"""

from __future__ import annotations

import glob
import http.client
import json
import os
import socket
import threading
import time

import psutil
from agents import AgentsProbe
from updates import UpdateWatcher

DEFAULT_SOCK = "/var/run/docker.sock"
DEFAULT_INTERVALS = {"sys": 2.0, "ports": 5.0, "docker": 5.0, "dstats": 10.0, "agents": 10.0}
TOP_PROCS = 30  # os 30 que mais usam CPU e os 30 que mais usam memória
MAX_CONTAINERS = 10
DOCKER_ACTIONS = ("start", "stop", "restart")


def _unix_path(host) -> str | None:
    if isinstance(host, str) and host.startswith("unix://"):
        return host[len("unix://") :]
    return None


def _context_sock(home: str) -> str | None:
    """Socket do contexto atual do Docker (`docker context use`), como o Docker Desktop."""
    try:
        with open(os.path.join(home, ".docker", "config.json"), encoding="utf-8") as f:
            name = json.load(f).get("currentContext")
    except (OSError, ValueError, AttributeError):
        return None
    if not name or name == "default":
        return None
    for meta in glob.glob(os.path.join(home, ".docker", "contexts", "meta", "*", "meta.json")):
        try:
            with open(meta, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("Name") == name:
            return _unix_path(((data.get("Endpoints") or {}).get("docker") or {}).get("Host"))
    return None


def docker_sock() -> str:
    """Onde está a API do Docker. A ordem é a do próprio comando `docker`:
    PW_DOCKER_SOCK (testes), DOCKER_HOST, o contexto atual (Docker Desktop) e,
    por fim, os sockets conhecidos (sistema, rootless, Docker Desktop, Podman)."""
    env = os.environ.get("PW_DOCKER_SOCK")
    if env:
        return env
    home = os.path.expanduser("~")
    explicit = _unix_path(os.environ.get("DOCKER_HOST")) or _context_sock(home)
    if explicit:
        return explicit
    run = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    for path in (
        DEFAULT_SOCK,
        os.path.join(run, "docker.sock"),
        os.path.join(home, ".docker", "desktop", "docker.sock"),
        os.path.join(run, "podman", "podman.sock"),
    ):
        if os.path.exists(path):
            return path
    return DEFAULT_SOCK


# ---------------------------------------------------------------- Docker ---
class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float = 2.0):
        super().__init__("localhost", timeout=timeout)
        self._unix_path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._unix_path)
        self.sock = s


def docker_request(method: str, path: str, timeout: float = 2.0):
    """Faz uma requisição à API do Docker. Devolve (status, corpo decodificado)."""
    conn = _UnixHTTPConnection(docker_sock(), timeout)
    try:
        conn.request(method, path, headers={"Content-Length": "0"} if method == "POST" else {})
        resp = conn.getresponse()
        body = resp.read()
        data = None
        if body:
            try:
                data = json.loads(body)
            except ValueError:
                data = body.decode(errors="replace")
        return resp.status, data
    finally:
        conn.close()


def _docker_get(path: str, timeout: float = 2.0):
    status, data = docker_request("GET", path, timeout)
    if status != 200:
        raise RuntimeError(f"HTTP {status}")
    return data


class DockerProbe:
    """Lista contêineres e calcula CPU/memória com amostras próprias."""

    def __init__(self):
        self.prev: dict[str, tuple[int, int]] = {}  # id -> (cpu_total, system_total)
        self.usage: dict[str, dict] = {}
        self.known_ids: set[str] = set()

    def containers(self) -> dict:
        if not os.path.exists(docker_sock()):
            return {"status": "ausente", "items": []}
        try:
            raw = _docker_get("/containers/json?all=1")
        except PermissionError:
            return {"status": "sem permissão", "items": []}
        except (OSError, RuntimeError, ValueError) as e:
            return {"status": f"erro: {e}", "items": []}
        items = []
        for c in raw:
            name = (c.get("Names") or ["?"])[0].lstrip("/")
            ports = sorted({p["PublicPort"] for p in c.get("Ports", []) if p.get("PublicPort")})
            items.append(
                {
                    "id": c["Id"],
                    "name": name,
                    "image": c.get("Image", "").split("@")[0],
                    "state": c.get("State", "?"),
                    "status": c.get("Status", ""),
                    "ports": ports,
                }
            )
        items.sort(key=lambda x: (x["state"] != "running", x["name"]))
        live = {c["id"] for c in items}
        self.known_ids = live
        for gone in set(self.usage) - live:
            self.usage.pop(gone, None)
            self.prev.pop(gone, None)
        return {
            "status": "ok",
            "items": items[:MAX_CONTAINERS],
            "total": len(items),
            # conta todos, não só os 10 da lista (a barra mostrava no máximo 10)
            "running": sum(1 for c in items if c["state"] == "running"),
        }

    def stats(self, items: list[dict]) -> None:
        for c in items:
            if c["state"] != "running":
                continue
            try:
                s = _docker_get(f"/containers/{c['id']}/stats?stream=false&one-shot=true", timeout=3)
            except (OSError, RuntimeError, ValueError):
                continue
            cpu = s.get("cpu_stats", {})
            total = cpu.get("cpu_usage", {}).get("total_usage", 0)
            system = cpu.get("system_cpu_usage", 0)
            pct = None
            if c["id"] in self.prev:
                pt, ps = self.prev[c["id"]]
                dt, ds = total - pt, system - ps
                # system_cpu_usage soma todos os núcleos: dt/ds já é a fração da
                # máquina inteira (o `docker stats` multiplica pelos núcleos e passa de 100%)
                if ds > 0 and dt >= 0:
                    pct = dt / ds * 100
            self.prev[c["id"]] = (total, system)
            mem = s.get("memory_stats", {})
            extra = mem.get("stats", {})
            used = mem.get("usage", 0) - extra.get("inactive_file", extra.get("cache", 0))
            self.usage[c["id"]] = {"cpu": pct, "mem": max(used, 0)}

    def action(self, action: str, cid: str) -> tuple[bool, str]:
        if action not in DOCKER_ACTIONS:
            return False, f"ação desconhecida: {action}"
        if cid not in self.known_ids:
            return False, "contêiner não encontrado"
        try:
            status, data = docker_request("POST", f"/containers/{cid}/{action}", timeout=30)
        except PermissionError:
            return False, "sem permissão no socket do Docker"
        except OSError as e:
            return False, f"Docker indisponível: {e}"
        if status in (204, 304):
            return True, "ok" if status == 204 else "já estava nesse estado"
        msg = data.get("message") if isinstance(data, dict) else data
        return False, f"Docker respondeu {status}: {msg}"


# ------------------------------------------------------------- Sistema ---
def read_system() -> dict:
    vm = psutil.virtual_memory()
    temp, temp_label = None, None
    try:
        sensors = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        sensors = {}
    for chip in ("coretemp", "k10temp", "zenpower", "acpitz", "thinkpad"):
        for entry in sensors.get(chip, []):
            if entry.current:
                temp, temp_label = entry.current, chip
                break
        if temp:
            break
    load1 = os.getloadavg()[0]
    ncpu = psutil.cpu_count() or 1
    return {
        "cpu": psutil.cpu_percent(None),
        # "Usada" = total - disponível, a mesma conta do percentual (e do Monitor
        # do Sistema). vm.used do psutil deixa de fora buffers e cache e não
        # batia com o percentual mostrado ao lado.
        "mem": vm.percent,
        "mem_used": vm.total - vm.available,
        "mem_total": vm.total,
        "temp": temp,
        "temp_label": temp_label,
        "load_pct": min(load1 / ncpu * 100, 100),
        "load1": load1,
        "ncpu": ncpu,
        "uptime": time.time() - psutil.boot_time(),
        "nprocs": len(psutil.pids()),
        "t": time.time(),
    }


def read_procs(limit: int = TOP_PROCS, query: str = "") -> list[dict]:
    """Os processos que mais usam CPU e memória. Com query, também todos
    cujo nome contém o texto (ou cujo PID é o número buscado), até 50."""
    uid = os.getuid()
    ncpu = psutil.cpu_count() or 1
    query = query.strip().lower()
    out = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "uids"]):
        info = p.info
        mi = info.get("memory_info")
        uids = info.get("uids")
        out.append(
            {
                "pid": info["pid"],
                "name": info.get("name") or "?",
                # percentual da máquina toda (0-100), como o Monitor do Sistema e a barra;
                # o psutil devolve por núcleo (um processo pode passar de 100%)
                "cpu": (info.get("cpu_percent") or 0.0) / ncpu,
                "mem": mi.rss if mi else 0,
                "own": bool(uids) and uids.real == uid,
            }
        )
    by_cpu = sorted(out, key=lambda x: (x["cpu"], x["mem"]), reverse=True)[:limit]
    by_mem = sorted(out, key=lambda x: x["mem"], reverse=True)[:limit]
    found = []
    if query:
        found = [p for p in out if query in p["name"].lower() or str(p["pid"]) == query][:50]
    result, pids = [], set()
    for p in by_cpu + by_mem + found:
        if p["pid"] not in pids:
            pids.add(p["pid"])
            result.append(p)
    return result


def kill_process(pid: int, name: str, force: bool = False) -> tuple[bool, str]:
    """Envia SIGTERM (ou SIGKILL, com force) a um processo do próprio usuário,
    conferindo o nome (protege contra o PID ter sido reaproveitado)."""
    if pid == os.getpid() or pid == os.getppid():
        return False, "não posso encerrar o próprio monitor"
    try:
        p = psutil.Process(pid)
        if p.name() != name:
            return False, "o processo mudou desde a última leitura"
        if p.uids().real != os.getuid():
            return False, "processo de outro usuário"
        if force:
            p.kill()
            return True, "ok"
        p.terminate()
        if _wait_gone(p, 3.0):
            return True, "ok"
        return False, "o processo ignorou o pedido e continua rodando: use Forçar (ou Shift+clique no X)"
    except psutil.NoSuchProcess:
        return False, "o processo já terminou"
    except psutil.AccessDenied:
        return False, "sem permissão"


def _wait_gone(p: psutil.Process, timeout: float) -> bool:
    """Espera o processo sair. Um zumbi (já terminou, falta o pai recolher) conta como saído."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if p.status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            return True
        time.sleep(0.1)
    return False


_name_cache: dict[int, str] = {}


def _pname(pid):
    if pid is None:
        return None
    if pid not in _name_cache:
        try:
            _name_cache[pid] = psutil.Process(pid).name()
        except psutil.Error:
            return None
    return _name_cache[pid]


def read_ports() -> list[dict]:
    seen: dict[tuple, dict] = {}
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        return []
    for c in conns:
        if not c.laddr:
            continue
        tcp = c.type == socket.SOCK_STREAM
        if tcp and c.status != psutil.CONN_LISTEN:
            continue
        if not tcp and c.raddr:
            continue
        ip, port = c.laddr.ip, c.laddr.port
        proto = "tcp" if tcp else "udp"
        key = (proto, port)
        local = ip.startswith("127.") or ip == "::1"
        entry = seen.get(key)
        # Se a mesma porta escuta em vários endereços, mostra o mais exposto.
        if entry is None or (entry["local"] and not local):
            seen[key] = {
                "proto": proto,
                "ip": ip,
                "port": port,
                "local": local,
                "proc": _pname(c.pid) or (entry or {}).get("proc"),
            }
        elif entry["proc"] is None:
            entry["proc"] = _pname(c.pid)
    if len(_name_cache) > 2000:
        _name_cache.clear()
    return sorted(seen.values(), key=lambda x: (x["proto"], x["port"]))


# -------------------------------------------------------------- Thread ---
class Collector(threading.Thread):
    """Lê as fontes em segundo plano e chama on_update a cada leitura do sistema."""

    def __init__(self, on_update, intervals: dict | None = None):
        super().__init__(daemon=True, name="coletor")
        self.on_update = on_update
        self.intervals = dict(DEFAULT_INTERVALS)
        if intervals:
            self.set_intervals(intervals)
        self.stop_event = threading.Event()
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.docker = DockerProbe()
        self.agents = AgentsProbe()
        self.agents_on = False
        ext_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.updates = UpdateWatcher(ext_dir, on_change=lambda: self.refresh("sys"))
        self.proc_query = ""
        self._agents_busy = threading.Lock()
        self.me = psutil.Process()
        self.me.cpu_percent(None)
        psutil.cpu_percent(None)
        self.snap = {"sys": None, "procs": [], "ports": [], "docker": {"status": "…", "items": []}}
        self.due = {k: 0.0 for k in DEFAULT_INTERVALS}

    def set_intervals(self, intervals: dict) -> None:
        for k, v in intervals.items():
            if k in DEFAULT_INTERVALS:
                self.intervals[k] = max(0.5, float(v))
        self.intervals["dstats"] = max(self.intervals["dstats"], self.intervals["docker"])

    def set_agents(self, on: bool) -> None:
        self.agents_on = bool(on)
        if not self.agents_on:
            with self.lock:
                self.snap.pop("agents", None)
        self.refresh("agents")

    def _read_agents(self) -> None:
        # Roda numa thread à parte: ler logs e chamar o `orca` pode levar segundos
        # e não deve atrasar a leitura de CPU e memória.
        if not self._agents_busy.acquire(blocking=False):
            return
        try:
            data = self.agents.read()
            with self.lock:
                if self.agents_on:
                    self.snap["agents"] = data
        finally:
            self._agents_busy.release()

    def refresh(self, *sources: str) -> None:
        """Força a leitura imediata das fontes pedidas (ex.: depois de uma ação)."""
        for s in sources:
            self.due[s] = 0.0
        self.wake.set()

    def run(self):
        while not self.stop_event.is_set():
            now = time.monotonic()
            changed = False
            with self.lock:
                if now >= self.due["sys"]:
                    self.snap["sys"] = read_system()
                    self.snap["procs"] = read_procs(query=self.proc_query)
                    self.due["sys"] = now + self.intervals["sys"]
                    changed = True
                if now >= self.due["ports"]:
                    self.snap["ports"] = read_ports()
                    self.due["ports"] = now + self.intervals["ports"]
                if now >= self.due["docker"]:
                    self.snap["docker"] = self.docker.containers()
                    self.due["docker"] = now + self.intervals["docker"]
                    changed = True
                if now >= self.due["agents"]:
                    self.due["agents"] = now + self.intervals["agents"]
                    if self.agents_on:
                        threading.Thread(target=self._read_agents, daemon=True, name="agentes").start()
                if now >= self.due["dstats"] and self.snap["docker"].get("status") == "ok":
                    self.docker.stats(self.snap["docker"]["items"])
                    self.due["dstats"] = now + self.intervals["dstats"]
                if changed:
                    self.snap["docker_usage"] = dict(self.docker.usage)
                    self.snap["self"] = {"cpu": self.me.cpu_percent(None), "rss": self.me.memory_info().rss}
                    upd = self.updates.snapshot()
                    if upd:
                        self.snap["update"] = upd
                    else:
                        self.snap.pop("update", None)
                    snap = dict(self.snap)
            if changed:
                self.on_update(snap)
            self.wake.wait(max(0.05, min(self.due.values()) - time.monotonic()))
            self.wake.clear()

    def stop(self):
        self.stop_event.set()
        self.wake.set()
