// Formatação e cores compartilhadas.

// Cores usadas nos desenhos em Cairo (anéis e gráfico). applyPalette() troca os
// valores quando o tema (claro/escuro) ou a cor de destaque mudam.
export const COLORS = {
    track: [1, 1, 1, 0.08],
    grid: [1, 1, 1, 0.06],
    ok: [0.20, 0.82, 0.48],
    warn: [0.96, 0.83, 0.18],
    crit: [0.93, 0.20, 0.23],
    cpu: [0.21, 0.52, 0.89],
    mem: [0.57, 0.38, 0.85],
    text: [0.95, 0.95, 0.96],
    muted: [0.61, 0.61, 0.64],
};

const DARK = {
    track: [1, 1, 1, 0.08], grid: [1, 1, 1, 0.06],
    ok: [0.20, 0.82, 0.48], warn: [0.96, 0.83, 0.18], crit: [0.93, 0.20, 0.23],
    cpu: [0.21, 0.52, 0.89], mem: [0.57, 0.38, 0.85],
    text: [0.95, 0.95, 0.96], muted: [0.61, 0.61, 0.64],
};

const LIGHT = {
    track: [0, 0, 0, 0.08], grid: [0, 0, 0, 0.07],
    ok: [0.15, 0.64, 0.35], warn: [0.80, 0.56, 0.0], crit: [0.88, 0.11, 0.14],
    cpu: [0.11, 0.44, 0.85], mem: [0.51, 0.27, 0.75],
    text: [0.12, 0.12, 0.13], muted: [0.40, 0.40, 0.44],
};

/** Ajusta COLORS ao tema. accent é [r, g, b] (0 a 1) ou null para não usar destaque. */
export function applyPalette(light, accent) {
    Object.assign(COLORS, light ? LIGHT : DARK);
    if (accent) {
        COLORS.ok = accent;
        COLORS.cpu = accent;
        // com destaque roxo, a memória passa para azul para não confundir as linhas
        const [r, g, b] = accent;
        if (r > 0.4 && b > 0.55 && g < 0.5)
            COLORS.mem = light ? [0.11, 0.44, 0.85] : [0.21, 0.52, 0.89];
    }
}

/** [r, g, b] (0 a 1) → "rgba(...)" para usar no CSS. */
export function cssColor([r, g, b], alpha = 1) {
    return `rgba(${Math.round(r * 255)}, ${Math.round(g * 255)}, ${Math.round(b * 255)}, ${alpha})`;
}

/** Tokens de forma curta: 950, 34 mil, 1,2 mi. */
export function fmtTokens(n) {
    if (n === null || n === undefined)
        return '—';
    if (n >= 1e9)
        return `${(n / 1e9).toFixed(1).replace('.', ',')} bi`;
    if (n >= 1e6)
        return `${(n / 1e6).toFixed(n >= 1e8 ? 0 : 1).replace('.', ',')} mi`;
    if (n >= 1e3)
        return `${Math.round(n / 1e3)} mil`;
    return String(Math.round(n));
}

/** Hora local HH:MM de um timestamp em segundos. */
export function fmtClock(ts) {
    const d = new Date(ts * 1000);
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

const WEEKDAYS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];

/** Quando: só a hora se for nas próximas 20 h, senão o dia da semana e a hora. */
export function fmtWhen(ts) {
    if (ts - Date.now() / 1000 < 20 * 3600)
        return fmtClock(ts);
    return `${WEEKDAYS[new Date(ts * 1000).getDay()]} ${fmtClock(ts)}`;
}

/** Duração curta: 45 s, 12 min, 3h05, 2d 4h. */
export function fmtAge(s) {
    if (s < 60)
        return `${Math.max(0, Math.round(s))} s`;
    if (s < 3600)
        return `${Math.round(s / 60)} min`;
    return fmtUptime(s);
}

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
