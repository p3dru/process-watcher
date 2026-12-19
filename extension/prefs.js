// Tela de preferências do Process Watcher (libadwaita).
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const COG_COLORS = [['auto', 'Automática'], ['light', 'Clara'], ['blue', 'Azul'], ['green', 'Verde'], ['orange', 'Laranja']];
const THEMES = [['auto', 'Do sistema'], ['light', 'Claro'], ['dark', 'Escuro']];
const CARDS = [
    ['system', 'Sistema', 'Anéis de CPU, memória e temperatura, e o gráfico'],
    ['procs', 'Processos', 'Os que mais usam CPU ou memória, com busca'],
    ['agents', 'Agentes de IA', 'Limites do plano e tokens do Claude Code, do Codex e do Antigravity, sessões rodando e Orca'],
    ['chats', 'Conversas ativas', 'Conversas das últimas 2 horas, numa aba por IA: Claude, Codex e Gemini'],
    ['ports', 'Portas abertas', null],
    ['containers', 'Contêineres', 'Docker'],
];

/** Linha de lista ligada a uma chave de texto (enum) do GSettings. */
function comboRow(settings, key, title, subtitle, options) {
    const row = new Adw.ComboRow({title, subtitle, model: Gtk.StringList.new(options.map(([, label]) => label))});
    const sync = () => {
        row.selected = Math.max(0, options.findIndex(([nick]) => nick === settings.get_string(key)));
    };
    sync();
    row.connect('notify::selected', () => {
        if (options[row.selected][0] !== settings.get_string(key))
            settings.set_string(key, options[row.selected][0]);
    });
    settings.connect(`changed::${key}`, sync);
    return row;
}

/** Interruptor "mostrar card" ligado à lista cards-hidden. */
function cardRow(settings, id, title, subtitle) {
    const row = new Adw.SwitchRow({title, subtitle: subtitle ?? ''});
    const sync = () => {
        row.active = !settings.get_strv('cards-hidden').includes(id);
    };
    sync();
    row.connect('notify::active', () => {
        const hidden = settings.get_strv('cards-hidden').filter(h => h !== id);
        if (!row.active)
            hidden.push(id);
        if (hidden.join() !== settings.get_strv('cards-hidden').join())
            settings.set_strv('cards-hidden', hidden);
    });
    settings.connect('changed::cards-hidden', sync);
    return row;
}

function switchRow(settings, key, title, subtitle = '') {
    const row = new Adw.SwitchRow({title, subtitle});
    settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
    return row;
}

function spinRow(settings, key, title, subtitle, min, max, step = 1) {
    const row = new Adw.SpinRow({
        title,
        subtitle,
        adjustment: new Gtk.Adjustment({lower: min, upper: max, step_increment: step, page_increment: step * 5}),
    });
    settings.bind(key, row, 'value', Gio.SettingsBindFlags.DEFAULT);
    return row;
}

function group(page, title, description, rows) {
    const g = new Adw.PreferencesGroup({title, description});
    for (const r of rows)
        g.add(r);
    page.add(g);
    return g;
}

export default class ProcessWatcherPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window.set_default_size(580, 760);

        // ---------------------------------------------------------- geral
        const general = new Adw.PreferencesPage({title: 'Geral', icon_name: 'preferences-system-symbolic'});

        group(general, 'Barra superior', null, [
            switchRow(settings, 'show-cpu', 'Mostrar CPU'),
            switchRow(settings, 'show-ram', 'Mostrar memória'),
            switchRow(settings, 'show-containers', 'Mostrar contêineres rodando', 'Aparece como CTR'),
            switchRow(settings, 'show-agents', 'Mostrar sessões de IA rodando', 'Aparece como IA'),
            comboRow(settings, 'cog-color', 'Cor da engrenagem', 'Modelo 3D renderizado com o Sculta', COG_COLORS),
        ]);
        group(general, 'Aparência', 'Dica: o botão de lápis no painel mostra tudo isso ao vivo.', [
            comboRow(settings, 'theme', 'Tema do painel', 'Do sistema acompanha o modo claro ou escuro', THEMES),
            switchRow(settings, 'use-accent', 'Usar a cor de destaque',
                'Anéis, gráfico e botões na cor de destaque do sistema'),
        ]);
        group(general, 'Painel', 'A ordem dos cards muda no modo de edição (lápis no painel).', [
            ...CARDS.map(([id, title, sub]) => cardRow(settings, id, title, sub)),
            spinRow(settings, 'procs-count', 'Processos na lista', '', 3, 20),
            comboRow(settings, 'procs-sort', 'Ordenar processos por', '', [['cpu', 'CPU'], ['mem', 'Memória']]),
        ]);
        group(general, 'Atualização', 'Intervalos maiores gastam menos CPU.', [
            spinRow(settings, 'interval-sys', 'CPU, memória e processos', 'segundos', 1, 10),
            spinRow(settings, 'interval-ports', 'Portas abertas', 'segundos', 2, 60),
            spinRow(settings, 'interval-docker', 'Docker', 'segundos', 2, 60),
            spinRow(settings, 'interval-agents', 'Agentes de IA', 'segundos', 5, 120),
            spinRow(settings, 'history-minutes', 'Histórico no gráfico', 'minutos', 1, 15),
        ]);
        group(general, 'Ações rápidas', 'Botões para encerrar processos e controlar contêineres.', [
            switchRow(settings, 'actions-enabled', 'Mostrar ações'),
            switchRow(settings, 'confirm-actions', 'Pedir confirmação', 'Recomendado'),
        ]);
        const repoRow = new Adw.EntryRow({
            title: 'Pasta do repositório (vazio: a do install.sh)',
            text: settings.get_string('update-repo'),
            show_apply_button: true,
        });
        repoRow.connect('apply', () => settings.set_string('update-repo', repoRow.text.trim()));
        const hoursRow = spinRow(settings, 'update-check-hours', 'Checar a cada', 'horas', 1, 168);
        for (const r of [repoRow, hoursRow])
            settings.bind('update-check', r, 'sensitive', Gio.SettingsBindFlags.GET);
        group(general, 'Atualizações da extensão',
            'Faz git fetch na pasta do repositório e avisa quando o GitHub tem commits novos. ' +
            'O botão Atualizar no painel faz o git pull e reinstala.', [
                switchRow(settings, 'update-check', 'Avisar sobre versão nova'),
                repoRow,
                hoursRow,
            ]);
        window.add(general);

        // --------------------------------------------------------- alertas
        const alerts = new Adw.PreferencesPage({title: 'Alertas', icon_name: 'preferences-system-notifications-symbolic'});
        const master = switchRow(settings, 'alerts-enabled', 'Ativar alertas');
        group(alerts, null, null, [master]);
        const load = group(alerts, 'Uso alto', 'Avisa quando o uso fica acima do limite por um tempo.', [
            spinRow(settings, 'alert-cpu', 'Limite de CPU', '%', 10, 100, 5),
            spinRow(settings, 'alert-ram', 'Limite de memória', '%', 10, 100, 5),
            spinRow(settings, 'alert-sustain', 'Tempo acima do limite', 'segundos', 2, 300, 5),
        ]);
        const events = group(alerts, 'Eventos', null, [
            switchRow(settings, 'alert-new-port', 'Porta pública nova', 'Algum programa começou a escutar na rede'),
            switchRow(settings, 'alert-container-down', 'Contêiner parou', 'Sem contar paradas feitas por você'),
            spinRow(settings, 'alert-cooldown', 'Intervalo entre alertas iguais', 'segundos', 30, 3600, 30),
        ]);
        for (const g of [load, events])
            settings.bind('alerts-enabled', g, 'sensitive', Gio.SettingsBindFlags.GET);
        window.add(alerts);
    }
}
