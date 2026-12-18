// Card "Agentes de IA": uso do Claude Code, do Codex e do Antigravity, sessões rodando e Orca.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {fmtAge, fmtClock, fmtTokens, fmtWhen, levelClass} from './format.js';
import {dot, lbl, meter, row, spacer} from './ui.js';

const ORCA_STATES = {
    working: ['trabalhando', 'on'],
    blocked: ['bloqueado', 'off'],
    waiting: ['esperando você', 'warn'],
    done: ['concluído', 'idle'],
};
const MAX_ORCA_ROWS = 6;

function basename(path) {
    if (!path)
        return '';
    if (path === GLib.get_home_dir())
        return '~';
    return path.split('/').filter(Boolean).pop() ?? path;
}

// Recuo do tamanho de um "dot" + espaçamento, para alinhar linhas secundárias.
function indent() {
    return new St.Widget({style_class: 'pw-indent'});
}

function section(box, title, extra = '') {
    return row(box, [lbl(title, 'pw-section'), spacer(), lbl(extra, 'pw-sub-muted')], 'pw-row pw-section-row');
}

function shortModel(m) {
    return m.replace(/^claude-/, '').replace(/-\d{8}$/, '');
}

/** Desenha o card. Devolve o texto do contador do cabeçalho. */
export function renderAgents(box, data) {
    box.destroy_all_children();
    if (!data) {
        row(box, [lbl('lendo…', 'pw-muted')]);
        return '';
    }
    const now = Date.now() / 1000;
    let any = false;

    // ---------------------------------------------------------- Claude Code
    const c = data.claude;
    if (c) {
        any = true;
        const models = (c.models ?? []).map(shortModel).join(', ');
        section(box, 'Claude Code', models);
        if (c.block) {
            const left = c.block.end - now;
            row(box, [
                dot('on'),
                lbl('Janela de 5 h', 'pw-name', 120),
                lbl(`${fmtTokens(c.block.tokens)} tokens`, 'pw-val'),
                spacer(),
                lbl(`renova às ${fmtClock(c.block.end)} (${fmtAge(left)})`, 'pw-muted'),
            ]);
        } else {
            row(box, [dot('idle'), lbl('Janela de 5 h', 'pw-name', 120), lbl('sem uso agora', 'pw-muted')]);
        }
        row(box, [
            indent(),
            lbl(`hoje ${fmtTokens(c.today)} · 7 dias ${fmtTokens(c.week)} · ${c.msgs_today} respostas hoje`,
                'pw-sub-muted'),
        ]);
        // O total inclui o cache (é o que a API cobra e o que o /cost mostra);
        // aqui fica a parte que é entrada + saída de verdade.
        if (c.today_io !== undefined) {
            row(box, [
                indent(),
                lbl(`hoje: ${fmtTokens(c.today_io)} entrada/saída + ${fmtTokens(c.today_cache)} cache`,
                    'pw-sub-muted'),
            ]);
        }
    }

    // ---------------------------------------------------------------- Codex
    const x = data.codex;
    if (x) {
        any = true;
        const lim = x.limits;
        section(box, 'Codex', lim?.plan ? `plano ${lim.plan}` : '');
        if (lim) {
            for (const [key, name] of [['primary', 'Janela de 5 h'], ['secondary', 'Semana']]) {
                const w = lim[key];
                if (!w)
                    continue;
                let label = name;
                if (w.minutes >= 1440)
                    label = 'Semana';
                else if (w.minutes)
                    label = `Janela de ${Math.round(w.minutes / 60)} h`;
                row(box, [
                    dot(w.used >= 85 ? 'off' : w.used >= 65 ? 'warn' : 'on'),
                    lbl(label, 'pw-name', 120),
                    meter(w.used, levelClass, 80),
                    lbl(`${Math.round(w.used)}%`, 'pw-val', 40, Clutter.ActorAlign.END),
                    spacer(),
                    lbl(w.resets_at ? `renova ${fmtWhen(w.resets_at)}` : '', 'pw-muted'),
                ]);
            }
        }
        row(box, [indent(), lbl(`hoje ${fmtTokens(x.today)} tokens · 7 dias ${fmtTokens(x.week)}`, 'pw-sub-muted')]);
    }

    // ---------------------------------------------------------- Antigravity
    const g = data.agy;
    if (g) {
        any = true;
        if (g.status !== 'ok') {
            section(box, 'Antigravity', '');
            row(box, [dot('idle'), lbl(`agy usage: ${g.status}`, 'pw-muted')]);
        } else {
            section(box, 'Antigravity', g.stale ? `lido ${fmtWhen(g.t)}` : 'agy usage');
            if (!g.groups.length)
                row(box, [lbl('Nenhuma cota informada.', 'pw-muted')]);
            for (const grp of g.groups) {
                row(box, [lbl(grp.name, 'pw-sub-muted')]);
                for (const w of grp.windows) {
                    if (w.disabled) {
                        row(box, [dot('idle'), lbl(w.label, 'pw-name', 120), lbl('indisponível no plano', 'pw-muted')]);
                        continue;
                    }
                    row(box, [
                        dot(w.used >= 85 ? 'off' : w.used >= 65 ? 'warn' : 'on'),
                        lbl(w.label, 'pw-name', 120),
                        meter(w.used, levelClass, 80),
                        lbl(`${Math.round(w.used)}%`, 'pw-val', 40, Clutter.ActorAlign.END),
                        spacer(),
                        lbl(w.resets_at ? `renova ${fmtWhen(w.resets_at)}` : '', 'pw-muted'),
                    ]);
                }
            }
        }
    }

    // ------------------------------------------------------ sessões rodando
    const sessions = data.sessions ?? [];
    if (sessions.length) {
        any = true;
        section(box, 'Rodando agora', `${sessions.length} ${sessions.length === 1 ? 'sessão' : 'sessões'}`);
        for (const s of sessions) {
            row(box, [
                dot(s.cpu > 1 ? 'on' : 'idle'),
                lbl(s.agent, 'pw-name', 100),
                lbl(basename(s.cwd), 'pw-sub-muted', 150),
                spacer(),
                lbl(`${s.cpu.toFixed(1)}%`, 'pw-val', 44, Clutter.ActorAlign.END),
                lbl(s.started ? fmtAge(now - s.started) : '', 'pw-muted', 52, Clutter.ActorAlign.END),
            ]);
        }
    }

    // ------------------------------------------------------------------ Orca
    const o = data.orca;
    let working = 0;
    if (o) {
        any = true;
        if (o.status !== 'ok') {
            section(box, 'Orca', '');
            row(box, [dot('idle'), lbl(o.status === 'fechado' ? 'Orca fechado.' : `Orca: ${o.status}`, 'pw-muted')]);
        } else {
            working = o.working;
            section(box, 'Orca', `${o.working} trabalhando · ${o.total} abertos`);
            if (!o.agents.length)
                row(box, [lbl('Nenhum agente aberto.', 'pw-muted')]);
            for (const a of o.agents.slice(0, MAX_ORCA_ROWS)) {
                const [stateText, stateDot] = ORCA_STATES[a.state] ?? [a.state, 'idle'];
                row(box, [
                    dot(stateDot),
                    lbl(a.title || a.workspace, 'pw-name', 170),
                    lbl(`${a.agent} · ${a.workspace}`, 'pw-sub-muted', 120),
                    spacer(),
                    lbl(stateText, `pw-badge ${stateDot === 'on' ? 'on' : stateDot === 'warn' ? 'pub' : ''}`),
                ]);
                if (a.last && a.state !== 'done')
                    row(box, [indent(), lbl(a.last, 'pw-sub-muted', 400)]);
            }
            if (o.total > MAX_ORCA_ROWS)
                row(box, [lbl(`+ ${o.total - MAX_ORCA_ROWS} agentes`, 'pw-muted')]);
        }
    }

    if (!any)
        row(box, [lbl('Nenhum agente encontrado (Claude Code, Codex, Antigravity ou Orca).', 'pw-muted')]);
    const n = sessions.length;
    return working ? `${n} rodando · ${working} no Orca` : `${n} rodando`;
}
