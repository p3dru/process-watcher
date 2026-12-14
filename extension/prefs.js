// Tela de preferências do Process Watcher (libadwaita).
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const COG_COLORS = [['light', 'Claro'], ['blue', 'Azul'], ['green', 'Verde'], ['orange', 'Laranja']];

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
        window.set_default_size(560, 720);

        // ---------------------------------------------------------- geral
        const general = new Adw.PreferencesPage({title: 'Geral', icon_name: 'preferences-system-symbolic'});

        const color = new Adw.ComboRow({
            title: 'Cor da engrenagem',
            subtitle: 'Modelo 3D renderizado com o Sculta',
            model: Gtk.StringList.new(COG_COLORS.map(([, label]) => label)),
        });
        const syncColor = () => {
            const idx = COG_COLORS.findIndex(([nick]) => nick === settings.get_string('cog-color'));
            color.selected = Math.max(0, idx);
        };
        syncColor();
        color.connect('notify::selected', () => settings.set_string('cog-color', COG_COLORS[color.selected][0]));
        settings.connect('changed::cog-color', syncColor);

        group(general, 'Barra superior', null, [
            switchRow(settings, 'show-cpu', 'Mostrar CPU'),
            switchRow(settings, 'show-ram', 'Mostrar memória'),
            switchRow(settings, 'show-containers', 'Mostrar contêineres rodando'),
            color,
        ]);
        group(general, 'Atualização', 'Intervalos maiores gastam menos CPU.', [
            spinRow(settings, 'interval-sys', 'CPU, memória e processos', 'segundos', 1, 10),
            spinRow(settings, 'interval-ports', 'Portas abertas', 'segundos', 2, 60),
            spinRow(settings, 'interval-docker', 'Docker', 'segundos', 2, 60),
            spinRow(settings, 'history-minutes', 'Histórico no gráfico', 'minutos', 1, 15),
        ]);
        group(general, 'Ações rápidas', 'Botões para encerrar processos e controlar contêineres.', [
            switchRow(settings, 'actions-enabled', 'Mostrar ações'),
            switchRow(settings, 'confirm-actions', 'Pedir confirmação', 'Recomendado'),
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
