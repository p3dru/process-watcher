#!/usr/bin/env python3
"""Processo coletor do Process Watcher.

Protocolo (JSON, uma mensagem por linha):

  saída (stdout)
    {"type": "snapshot", ...}                      a cada leitura
    {"type": "result", "req": N, "ok": bool, "message": "..."}

  entrada (stdin)
    {"cmd": "config", "intervals": {"sys": 2, "ports": 5, "docker": 5}}
    {"cmd": "docker", "req": N, "action": "start|stop|restart", "id": "..."}
    {"cmd": "kill",   "req": N, "pid": 123, "name": "python3", "force": false}
    {"cmd": "config", ..., "agents": true}         liga/desliga a leitura de agentes de IA
    {"cmd": "procs", "query": "firefox"}           inclui na lista os processos com esse nome
    {"cmd": "config", ..., "updates": {"on": true, "repo": "", "hours": 6}}
                                                   aviso de versão nova (git fetch na pasta do repositório)
    {"cmd": "update-check"}                        checa agora
    {"cmd": "update-apply", "req": N}              git pull + reinstala

Quando o stdin fecha (a extensão foi desativada ou o GNOME Shell caiu),
o processo termina sozinho.
"""

import json
import os
import signal
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collector import Collector, kill_process  # noqa: E402

_out_lock = threading.Lock()


def emit(obj: dict) -> None:
    line = json.dumps(obj, separators=(",", ":")) + "\n"
    try:
        with _out_lock:
            sys.stdout.write(line)
            sys.stdout.flush()
    except (BrokenPipeError, OSError):
        os._exit(0)


def handle(cmd: dict, collector: Collector) -> None:
    kind = cmd.get("cmd")
    req = cmd.get("req")
    if kind == "config":
        collector.set_intervals(cmd.get("intervals") or {})
        if "agents" in cmd:
            collector.set_agents(cmd["agents"])
        upd = cmd.get("updates")
        if isinstance(upd, dict):
            collector.updates.configure(bool(upd.get("on")), str(upd.get("repo") or ""), upd.get("hours") or 6)
        return
    if kind == "update-check":
        if collector.updates.on:
            collector.updates.run_check()
        return
    if kind == "procs":
        collector.proc_query = str(cmd.get("query") or "")[:64]
        collector.refresh("sys")
        return
    if kind == "docker":
        ok, msg = collector.docker.action(str(cmd.get("action")), str(cmd.get("id")))
        collector.refresh("docker", "dstats", "ports")
    elif kind == "update-apply":
        ok, msg = collector.updates.run_apply()
    elif kind == "kill":
        try:
            pid = int(cmd.get("pid"))
        except (TypeError, ValueError):
            ok, msg = False, "pid inválido"
        else:
            ok, msg = kill_process(pid, str(cmd.get("name")), bool(cmd.get("force")))
        collector.refresh("sys", "ports")
    else:
        ok, msg = False, f"comando desconhecido: {kind}"
    emit({"type": "result", "req": req, "ok": ok, "message": msg})


def read_commands(collector: Collector) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line)
        except ValueError:
            continue
        # Ações podem demorar (parar um contêiner leva segundos): não travam a coleta.
        threading.Thread(target=handle, args=(cmd, collector), daemon=True).start()
    os._exit(0)  # stdin fechado: a extensão saiu


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    collector = Collector(lambda snap: emit({"type": "snapshot", **snap}))
    collector.start()
    read_commands(collector)


if __name__ == "__main__":
    main()
