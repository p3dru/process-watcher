// Regras de alerta: CPU/RAM altas por um tempo, porta pública nova e contêiner que parou.
// Cada alerta tem um tempo mínimo entre repetições (cooldown).

const INTENTIONAL_MS = 60 * 1000; // paradas feitas pelo próprio usuário não geram alerta

export class AlertEngine {
    constructor(settings, notifier) {
        this._settings = settings;
        this._notifier = notifier;
        this._lastFired = new Map();
        this._above = {cpu: null, ram: null};
        this._lastSysT = null;
        this._knownPorts = null;
        this._containerStates = null;
        this._intentional = new Map();
    }

    /** Marca um contêiner que o usuário mandou parar/reiniciar, para não alertar. */
    markIntentional(id) {
        this._intentional.set(id, Date.now());
    }

    check(snap) {
        if (!this._settings.get_boolean('alerts-enabled'))
            return;
        const now = Date.now();
        this._checkLoad(snap, now);
        this._checkPorts(snap);
        this._checkContainers(snap, now);
    }

    _fire(key, title, body, urgent = false) {
        const cooldown = this._settings.get_int('alert-cooldown') * 1000;
        const last = this._lastFired.get(key) ?? 0;
        if (Date.now() - last < cooldown)
            return false;
        this._lastFired.set(key, Date.now());
        this._notifier.notify(title, body, {urgent});
        return true;
    }

    _checkLoad(snap, now) {
        const s = snap.sys;
        if (!s || s.t === this._lastSysT)
            return;
        this._lastSysT = s.t;
        const sustain = this._settings.get_int('alert-sustain') * 1000;
        const top = snap.procs?.[0];
        const rules = [
            ['cpu', s.cpu, this._settings.get_int('alert-cpu'), 'CPU',
                top ? `Maior consumo: ${top.name} (${top.cpu.toFixed(0)}%)` : ''],
            ['ram', s.mem, this._settings.get_int('alert-ram'), 'Memória',
                `${(s.mem_used / 2 ** 30).toFixed(1)} GB em uso`],
        ];
        for (const [key, value, limit, label, detail] of rules) {
            if (value < limit) {
                this._above[key] = null;
                continue;
            }
            this._above[key] ??= now;
            const secs = Math.round((now - this._above[key]) / 1000);
            if (now - this._above[key] >= sustain)
                this._fire(key, `${label} em ${Math.round(value)}%`, `Acima de ${limit}% há ${secs} s. ${detail}`.trim(), true);
        }
    }

    _checkPorts(snap) {
        if (!this._settings.get_boolean('alert-new-port') || !snap.ports)
            return;
        const exposed = new Map(snap.ports.filter(p => !p.local).map(p => [`${p.proto}/${p.port}`, p]));
        if (this._knownPorts === null) { // primeira leitura: só aprende o estado atual
            this._knownPorts = new Set(exposed.keys());
            return;
        }
        for (const [key, p] of exposed) {
            if (this._knownPorts.has(key))
                continue;
            this._knownPorts.add(key);
            const who = p.proc ?? 'processo de outro usuário';
            const where = p.ip === '0.0.0.0' || p.ip === '::' ? 'todas as interfaces' : p.ip;
            this._fire(`port:${key}`, `Porta pública nova: ${p.port}/${p.proto}`, `${who} está escutando em ${where}.`);
        }
        for (const key of [...this._knownPorts]) {
            if (!exposed.has(key))
                this._knownPorts.delete(key);
        }
    }

    _checkContainers(snap, now) {
        const d = snap.docker;
        if (!this._settings.get_boolean('alert-container-down') || d?.status !== 'ok')
            return;
        const states = new Map(d.items.map(c => [c.id, c]));
        if (this._containerStates === null) {
            this._containerStates = new Map([...states].map(([id, c]) => [id, c.state]));
            return;
        }
        for (const [id, c] of states) {
            const before = this._containerStates.get(id);
            const intentional = now - (this._intentional.get(id) ?? 0) < INTENTIONAL_MS;
            if (before === 'running' && c.state !== 'running' && c.state !== 'restarting' && !intentional)
                this._fire(`ctr:${id}`, `Contêiner parou: ${c.name}`, `Estado atual: ${c.status || c.state}.`, true);
            this._containerStates.set(id, c.state);
        }
        for (const id of [...this._containerStates.keys()]) {
            if (!states.has(id))
                this._containerStates.delete(id);
        }
    }
}
