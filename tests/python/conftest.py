import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
COLLECTOR_DIR = os.path.join(ROOT, "extension", "collector")
sys.path.insert(0, COLLECTOR_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_docker  # noqa: E402


@pytest.fixture
def docker(tmp_path, monkeypatch):
    sock = str(tmp_path / "docker.sock")
    server = fake_docker.start(sock)
    monkeypatch.setenv("PW_DOCKER_SOCK", sock)
    yield server
    server.shutdown()
    server.server_close()
