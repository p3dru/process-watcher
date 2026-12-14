// Cliente do processo coletor (collector/daemon.py).
//
// Lê uma linha JSON por leitura (stdout) e manda comandos pelo stdin.
// Nada aqui bloqueia o GNOME Shell: toda E/S é assíncrona.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const PYTHON = '/usr/bin/python3';
const RESTART_DELAY_S = 5;
const REQUEST_TIMEOUT_S = 45;

export class DaemonClient {
    constructor({path, onSnapshot, onFailure}) {
        this._script = GLib.build_filenamev([path, 'collector', 'daemon.py']);
        this._onSnapshot = onSnapshot;
        this._onFailure = onFailure;
        this._proc = null;
        this._stdin = null;
        this._cancel = null;
        this._restartId = 0;
        this._stopping = false;
        this._gotData = false;
        this._queue = [];
        this._writing = false;
        this._nextReq = 1;
        this._pending = new Map(); // req -> {resolve, timeoutId}
        this._config = null;
    }

    start() {
        this._stopping = false;
        try {
            this._proc = Gio.Subprocess.new([PYTHON, this._script],
                Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE |
                Gio.SubprocessFlags.STDERR_SILENCE);
        } catch (e) {
            this._onFailure(`não consegui iniciar o coletor: ${e.message}`);
            return;
        }
        this._gotData = false;
        this._stdin = this._proc.get_stdin_pipe();
        this._cancel = new Gio.Cancellable();
        const stream = new Gio.DataInputStream({
            base_stream: this._proc.get_stdout_pipe(),
            close_base_stream: true,
        });
        this._readLine(stream, this._cancel);
        if (this._config)
            this.send(this._config);

        const proc = this._proc;
        proc.wait_async(null, () => {
            if (this._stopping || proc !== this._proc)
                return;
            this._stdin = null;
            this._failPending('o coletor reiniciou');
            if (!this._gotData)
                this._onFailure('coletor parou: instale python3-psutil');
            this._restartId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, RESTART_DELAY_S, () => {
                this._restartId = 0;
                this.start();
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    /** Envia a configuração (e reenvia sozinho se o coletor reiniciar). */
    configure(intervals, extra = {}) {
        this._config = {cmd: 'config', intervals, ...extra};
        this.send(this._config);
    }

    send(obj) {
        if (!this._stdin)
            return false;
        this._queue.push(new TextEncoder().encode(`${JSON.stringify(obj)}\n`));
        this._flush();
        return true;
    }

    /** Manda um comando e devolve uma Promise com {ok, message}. */
    request(obj, timeoutS = REQUEST_TIMEOUT_S) {
        const req = this._nextReq++;
        return new Promise(resolve => {
            const timeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, timeoutS, () => {
                this._pending.delete(req);
                resolve({ok: false, message: 'o coletor não respondeu a tempo'});
                return GLib.SOURCE_REMOVE;
            });
            this._pending.set(req, {resolve, timeoutId});
            if (!this.send({...obj, req})) {
                GLib.source_remove(timeoutId);
                this._pending.delete(req);
                resolve({ok: false, message: 'coletor indisponível'});
            }
        });
    }

    stop() {
        this._stopping = true;
        if (this._restartId) {
            GLib.source_remove(this._restartId);
            this._restartId = 0;
        }
        this._failPending('extensão desativada');
        this._cancel?.cancel();
        this._proc?.force_exit();
        this._proc = null;
        this._stdin = null;
        this._queue = [];
    }

    _flush() {
        if (this._writing || !this._stdin || !this._queue.length)
            return;
        this._writing = true;
        const data = this._queue.shift();
        const stdin = this._stdin;
        stdin.write_bytes_async(new GLib.Bytes(data), GLib.PRIORITY_DEFAULT, null, (s, res) => {
            try {
                s.write_bytes_finish(res);
            } catch (e) {
                console.error(`[process-watcher] escrita no coletor falhou: ${e.message}`);
            }
            this._writing = false;
            this._flush();
        });
    }

    _failPending(message) {
        for (const [, p] of this._pending) {
            GLib.source_remove(p.timeoutId);
            p.resolve({ok: false, message});
        }
        this._pending.clear();
    }

    _readLine(stream, cancel) {
        stream.read_line_async(GLib.PRIORITY_LOW, cancel, (st, res) => {
            let line;
            try {
                [line] = st.read_line_finish_utf8(res);
            } catch {
                return; // cancelado ou pipe fechado
            }
            if (line === null)
                return;
            try {
                this._dispatch(JSON.parse(line));
            } catch (e) {
                console.error(`[process-watcher] ${e}`);
            }
            this._readLine(stream, cancel);
        });
    }

    _dispatch(msg) {
        if (msg.type === 'result') {
            const p = this._pending.get(msg.req);
            if (p) {
                GLib.source_remove(p.timeoutId);
                this._pending.delete(msg.req);
                p.resolve({ok: msg.ok, message: msg.message});
            }
            return;
        }
        this._gotData = true;
        this._onSnapshot(msg);
    }
}
