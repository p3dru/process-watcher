"""API Docker simulada num socket Unix, para testar sem o daemon do Docker.

Uso direto:  python3 tests/python/fake_docker.py /tmp/fake.sock
Nos testes:  server = start(path) ... server.shutdown()
"""

from __future__ import annotations

import json
import os
import re
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler

T0 = time.time()


def default_containers():
    return {
        "a1": {
            "name": "postgres-cajus",
            "image": "postgres:16-alpine",
            "state": "running",
            "ports": [5432],
            "load": 0.04,
            "mem": 180e6,
        },
        "b2": {
            "name": "api-disasterscan",
            "image": "ghcr.io/gruna/disasterscan-api:latest",
            "state": "running",
            "ports": [8000],
            "load": 0.12,
            "mem": 240e6,
        },
        "c3": {"name": "redis", "image": "redis:7", "state": "running", "ports": [6379], "load": 0.01, "mem": 12e6},
        "d4": {"name": "minio-lakehouse", "image": "minio/minio", "state": "exited", "ports": [], "load": 0, "mem": 0},
        "e5": {
            "name": "thezla-worker",
            "image": "thezla/worker:dev",
            "state": "restarting",
            "ports": [],
            "load": 0,
            "mem": 0,
        },
    }


class FakeDocker(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path):
        self.containers = default_containers()
        self.calls: list[tuple[str, str]] = []
        if os.path.exists(path):
            os.unlink(path)
        super().__init__(path, _Handler)


class _Handler(BaseHTTPRequestHandler):
    server: FakeDocker

    def log_message(self, *a):
        pass

    def address_string(self):
        return "unix"

    def _send(self, status, obj=None):
        self.send_response(status)
        if obj is None:  # 204/304 não têm corpo
            self.end_headers()
            return
        body = json.dumps(obj).encode()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.calls.append(("GET", self.path))
        cs = self.server.containers
        if self.path.startswith("/containers/json"):
            self._send(
                200,
                [
                    {
                        "Id": cid,
                        "Names": ["/" + c["name"]],
                        "Image": c["image"],
                        "State": c["state"],
                        "Status": "Up 2 hours" if c["state"] == "running" else "Exited (0)",
                        "Ports": [{"PublicPort": p, "PrivatePort": p} for p in c["ports"]],
                    }
                    for cid, c in cs.items()
                ],
            )
            return
        m = re.match(r"/containers/(\w+)/stats", self.path)
        if m and m.group(1) in cs:
            c, el = cs[m.group(1)], time.time() - T0
            self._send(
                200,
                {
                    "cpu_stats": {
                        "cpu_usage": {"total_usage": int(el * c["load"] * 1e9)},
                        "system_cpu_usage": int(el * 2 * 1e9),
                        "online_cpus": 2,
                    },
                    "memory_stats": {"usage": int(c["mem"] * 1.2), "stats": {"inactive_file": int(c["mem"] * 0.2)}},
                },
            )
            return
        self._send(404, {"message": "not found"})

    def do_POST(self):
        self.server.calls.append(("POST", self.path))
        m = re.match(r"/containers/(\w+)/(start|stop|restart)$", self.path)
        cs = self.server.containers
        if not m or m.group(1) not in cs:
            self._send(404, {"message": "No such container"})
            return
        c, action = cs[m.group(1)], m.group(2)
        if action == "start" and c["state"] == "running":
            self._send(304)
            return
        if action == "stop" and c["state"] != "running":
            self._send(304)
            return
        c["state"] = "exited" if action == "stop" else "running"
        self._send(204)


def start(path: str) -> FakeDocker:
    server = FakeDocker(path)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    srv = FakeDocker(sys.argv[1])
    print(f"Docker simulado em {sys.argv[1]}", flush=True)
    srv.serve_forever()
