"""Aviso de versão nova: git fetch na pasta do repositório e git pull pelo painel."""

import json
import os
import subprocess

import pytest
import updates


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=GIT_ENV
    ).stdout.strip()


GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
    "GIT_CONFIG_GLOBAL": os.devnull,
}


def commit(repo, name, text, version=None):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if version:
        meta = repo / "extension" / "metadata.json"
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text(json.dumps({"version-name": version}))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"muda {name}")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """Um remoto (bare), a pasta de desenvolvimento e um segundo clone que publica commits."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, GIT_ENV[k])
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(origin), str(seed)], check=True, capture_output=True)
    git(seed, "checkout", "-q", "-b", "main")
    # install.sh falso: só marca que rodou
    (seed / "install.sh").write_text('#!/bin/bash\necho rodou >> "$(dirname "$0")/../instalou"\n')
    commit(seed, "README.md", "um", version="0.3.0")
    git(seed, "push", "-q", "origin", "main")
    dev = tmp_path / "dev"
    subprocess.run(["git", "clone", "-q", str(origin), str(dev)], check=True, capture_output=True)
    return {"origin": origin, "seed": seed, "dev": dev, "tmp": tmp_path}


def test_em_dia(repos):
    info = updates.check(str(repos["dev"]))
    assert info["status"] == "ok"
    assert info["available"] is False
    assert info["behind"] == 0
    assert info["branch"] == "origin/main"


def test_commit_novo_no_github(repos):
    commit(repos["seed"], "a.txt", "novo", version="0.4.0")
    commit(repos["seed"], "b.txt", "outro")
    git(repos["seed"], "push", "-q", "origin", "main")
    info = updates.check(str(repos["dev"]))
    assert info["available"] is True
    assert info["behind"] == 2
    assert info["subject"] == "muda b.txt"
    assert info["version"] == "0.4.0"
    assert len(info["remote"]) == 40


def test_commits_locais_nao_contam_como_atualizacao(repos):
    commit(repos["dev"], "local.txt", "só aqui")
    info = updates.check(str(repos["dev"]))
    assert info["available"] is False
    assert info["ahead"] == 1


def test_pasta_invalida(tmp_path):
    assert updates.check(str(tmp_path))["status"] == "error"
    assert updates.check("")["status"] == "error"


def test_remoto_fora_do_ar(repos):
    git(repos["dev"], "remote", "set-url", "origin", str(repos["tmp"] / "nao-existe.git"))
    info = updates.check(str(repos["dev"]))
    assert info["status"] == "error"
    assert info["message"]


def test_atualizar_baixa_e_instala(repos):
    commit(repos["seed"], "a.txt", "novo")
    git(repos["seed"], "push", "-q", "origin", "main")
    ok, msg = updates.apply(str(repos["dev"]))
    assert ok, msg
    assert (repos["dev"] / "a.txt").exists()
    assert (repos["tmp"] / "instalou").read_text().strip() == "rodou"
    assert updates.check(str(repos["dev"]))["available"] is False


def test_atualizar_com_branch_divergente_recusa(repos):
    commit(repos["seed"], "a.txt", "remoto")
    git(repos["seed"], "push", "-q", "origin", "main")
    commit(repos["dev"], "b.txt", "local")
    git(repos["dev"], "config", "pull.ff", "only")
    ok, msg = updates.apply(str(repos["dev"]))
    assert not ok
    assert "commits que não estão no GitHub" in msg
    assert not (repos["tmp"] / "instalou").exists()


def test_pasta_padrao_vem_do_install(tmp_path):
    (tmp_path / ".origem").write_text("/home/alguem/process-watcher\n")
    assert updates.default_repo(str(tmp_path)) == "/home/alguem/process-watcher"
    assert updates.default_repo(str(tmp_path / "nada")) == ""


def test_watcher_marca_instalado(repos, monkeypatch):
    commit(repos["seed"], "a.txt", "novo")
    git(repos["seed"], "push", "-q", "origin", "main")
    calls = []
    w = updates.UpdateWatcher(str(repos["tmp"]), on_change=lambda: calls.append(1))
    w.on, w.repo = True, str(repos["dev"])
    w.run_check()
    assert w.snapshot()["available"] is True
    ok, _ = w.run_apply()
    assert ok
    assert w.snapshot() == {"status": "installed"}
    assert len(calls) == 2
    w.configure(False)
    assert w.snapshot() is None
