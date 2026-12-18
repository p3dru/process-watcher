// Card "Conversas ativas": uma aba por IA (Claude, Codex, Gemini), com as
// conversas que mudaram nas últimas horas.
import GLib from 'gi://GLib';
import St from 'gi://St';

import {fmtAge} from './format.js';
import {dot, lbl, row, spacer} from './ui.js';

export const CHAT_TABS = [
    ['claude', 'Claude'],
    ['codex', 'Codex'],
    ['gemini', 'Gemini'],
];
const LIVE = 120; // segundos: mudou agora há pouco, provavelmente respondendo

function basename(path) {
    if (!path)
        return '';
    if (path === GLib.get_home_dir())
        return '~';
    return path.split('/').filter(Boolean).pop() ?? path;
}

function shortModel(m) {
    return (m ?? '').replace(/^claude-/, '').replace(/-\d{8}$/, '');
}

/** Rótulo da aba: nome e quantas conversas ativas. */
export function chatTabLabel(chats, key, name) {
    const n = chats?.[key]?.total ?? 0;
    return n ? `${name} ${n}` : name;
}

/** Desenha a aba escolhida. Devolve o texto do contador do cabeçalho. */
export function renderChats(box, chats, tab) {
    box.destroy_all_children();
    if (!chats) {
        row(box, [lbl('lendo…', 'pw-muted')]);
        return '';
    }
    const now = Date.now() / 1000;
    const hours = Math.round((chats.window ?? 7200) / 3600);
    const list = chats[tab];
    if (!list?.items?.length) {
        const name = CHAT_TABS.find(([k]) => k === tab)?.[1] ?? tab;
        row(box, [lbl(`Nenhuma conversa do ${name} nas últimas ${hours} h.`, 'pw-muted')]);
    } else {
        for (const c of list.items) {
            const age = c.updated ? now - c.updated : Infinity;
            const state = age < LIVE ? 'on' : c.open ? 'warn' : 'idle';
            const where = [c.source, basename(c.cwd), shortModel(c.model)].filter(Boolean).join(' · ');
            row(box, [
                dot(state),
                lbl(c.title, 'pw-name', 230),
                spacer(),
                lbl(c.open ? 'aberta' : 'fechada', `pw-badge ${c.open ? 'on' : ''}`),
                lbl(Number.isFinite(age) ? fmtAge(age) : '', 'pw-muted', 52),
            ]);
            const detail = [where, c.prompts ? `${c.prompts} pedidos` : ''].filter(Boolean).join(' · ');
            if (detail)
                row(box, [indent(), lbl(detail, 'pw-sub-muted', 330)]);
            if (c.last && c.last !== c.title)
                row(box, [indent(), lbl(`“${c.last}”`, 'pw-sub-muted', 330)]);
        }
        if (list.total > list.items.length)
            row(box, [lbl(`+ ${list.total - list.items.length} conversas`, 'pw-muted')]);
    }
    const open = ['claude', 'codex', 'gemini'].reduce((n, k) => n + (chats[k]?.open ?? 0), 0);
    const total = ['claude', 'codex', 'gemini'].reduce((n, k) => n + (chats[k]?.total ?? 0), 0);
    return total ? `${open} abertas · ${total} nas últimas ${hours} h` : '';
}

// Recuo do tamanho de um "dot" + espaçamento, para alinhar linhas secundárias.
function indent() {
    return new St.Widget({style_class: 'pw-indent'});
}
