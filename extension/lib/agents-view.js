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

function limitDot(used) {
    return dot(used >= 85 ? 'off' : used >= 65 ? 'warn' : 'on');
}

/** Uma linha de limite do plano: nome, barrinha, percentual usado e quando renova. */
function limitRow(box, label, used, resetsAt) {
    row(box, [
        limitDot(used),
        lbl(label, 'pw-name', 120),
        meter(used, levelClass, 80),
        lbl(`${Math.round(used)}%`, 'pw-val', 40, Clutter.ActorAlign.END),
        spacer(),
        lbl(resetsAt ? `renova ${fmtWhen(resetsAt)}` : '', 'pw-muted'),
    ]);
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
        const pl = c.plan_limits;
        section(box, 'Claude Code', pl?.plan ? `plano ${pl.plan}` : models);
        if (pl?.status === 'ok') {
            // os mesmos números do /usage do Claude Code
            for (const w of pl.windows)
                limitRow(box, w.label, w.used, w.resets_at);
            if (pl.stale)
                row(box, [indent(), lbl(`lido ${fmtWhen(pl.t)} · ${pl.stale}`, 'pw-sub-muted', 330)]);
        } else if (pl) {
            row(box, [indent(), lbl(`limites do plano: ${pl.status}`, 'pw-sub-muted', 330)]);
        }
        // sem o percentual do plano, mostra a janela de 5 h em tokens (dos logs)
        if (pl?.status !== 'ok' && c.block) {
            const left = c.block.end - now;
            row(box, [
                dot('on'),
                lbl('Janela de 5 h', 'pw-name', 120),
                lbl(`${fmtTokens(c.block.tokens)} tokens`, 'pw-val'),
                spacer(),
                lbl(`renova às ${fmtClock(c.block.end)} (${fmtAge(left)})`, 'pw-muted'),
            ]);
        } else if (pl?.status !== 'ok') {
            row(box, [dot('idle'), lbl('Janela de 5 h', 'pw-name', 120), lbl('sem uso agora', 'pw-muted')]);
        }
        row(box, [
            indent(),
            lbl(`tokens hoje ${fmtTokens(c.today)} · 7 dias ${fmtTokens(c.week)} · ${c.msgs_today} respostas hoje`,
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
        const windowLabel = (w, fallback, prefix = '') => {
            let label = fallback;
            if (w.minutes >= 1440)
                label = 'Semana';
            else if (w.minutes)
                label = `Janela de ${Math.round(w.minutes / 60)} h`;
            return prefix ? `${label} · ${prefix}` : label;
        };
        if (lim) {
            for (const [key, name] of [['primary', 'Janela de 5 h'], ['secondary', 'Semana']]) {
                if (lim[key])
                    limitRow(box, windowLabel(lim[key], name), lim[key].used, lim[key].resets_at);
            }
            // outros limites da conta (por exemplo, de um modelo específico)
            for (const e of lim.extra ?? []) {
                for (const [key, name] of [['primary', 'Janela de 5 h'], ['secondary', 'Semana']]) {
                    if (e[key])
                        limitRow(box, windowLabel(e[key], name, e.name), e[key].used, e[key].resets_at);
                }
            }
            if (lim.source === 'logs')
                row(box, [indent(), lbl(`da última resposta nos logs · codex app-server: ${x.limits_error}`, 'pw-sub-muted', 330)]);
            else if (lim.stale)
                row(box, [indent(), lbl(`lido ${fmtWhen(lim.t)} · ${lim.stale}`, 'pw-sub-muted', 330)]);
        } else if (x.limits_error) {
            row(box, [indent(), lbl(`limites do plano: ${x.limits_error}`, 'pw-sub-muted', 330)]);
        }
        row(box, [indent(), lbl(`tokens hoje ${fmtTokens(x.today)} · 7 dias ${fmtTokens(x.week)}`, 'pw-sub-muted')]);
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
                    limitRow(box, w.label, w.used, w.resets_at);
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
