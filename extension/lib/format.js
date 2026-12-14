// Formatação e cores compartilhadas.

export const COLORS = {
    track: [1, 1, 1, 0.08],
    ok: [0.20, 0.82, 0.48],
    warn: [0.96, 0.83, 0.18],
    crit: [0.93, 0.20, 0.23],
    cpu: [0.21, 0.52, 0.89],
    mem: [0.57, 0.38, 0.85],
    text: [0.95, 0.95, 0.96],
    muted: [0.61, 0.61, 0.64],
};

export const CONTAINER_STATES = {
    running: 'rodando',
    exited: 'parado',
    restarting: 'reiniciando',
    paused: 'pausado',
    created: 'criado',
    dead: 'morto',
};

export function fmtBytes(n) {
    for (const [u, d] of [['GB', 2 ** 30], ['MB', 2 ** 20], ['KB', 2 ** 10]]) {
        if (n >= d) {
            const v = n / d;
            return v < 100 ? `${v.toFixed(1)} ${u}` : `${Math.round(v)} ${u}`;
        }
    }
    return `${Math.round(n)} B`;
}

export function fmtUptime(s) {
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    return d ? `${d}d ${h}h` : `${h}h${String(m).padStart(2, '0')}`;
}

export function levelColor(v) {
    if (v >= 85)
        return COLORS.crit;
    if (v >= 65)
        return COLORS.warn;
    return COLORS.ok;
}

export function levelClass(v) {
    if (v >= 85)
        return 'crit';
    if (v >= 65)
        return 'warn';
    return '';
}
