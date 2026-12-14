// Process Watcher: CPU, RAM, processos, portas e Docker na barra superior do GNOME.
//
// A coleta roda num processo Python à parte (collector/daemon.py). A extensão só
// lê as linhas JSON que ele manda e redesenha o painel enquanto ele está aberto.
// A engrenagem da barra é um modelo 3D renderizado com o Sculta (pasta art/).

import GObject from 'gi://GObject';
import St from 'gi://St';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {AlertEngine} from './lib/alerts.js';
import {confirm} from './lib/confirm.js';
import {DaemonClient} from './lib/daemon.js';
import {CONTAINER_STATES, fmtBytes, fmtUptime, levelClass} from './lib/format.js';
import {Notifier} from './lib/notify.js';
import {Ring} from './lib/ring.js';
import {Sparkline} from './lib/sparkline.js';

const COG_FRAMES = 8; // quadros 0..7 (o 8 é igual ao 0: 8 dentes = simetria de 45°)
const MAX_PROCS = 5;
const MAX_PORTS = 6;

// ------------------------------------------------------------- helpers ---
function lbl(text, styleClass, width = 0, xAlign = Clutter.ActorAlign.START) {
    const l = new St.Label({text, style_class: styleClass, y_align: Clutter.ActorAlign.CENTER, x_align: xAlign});
    if (width) {
        l.set_style(`width: ${width}px;`);
        l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    } else {
        l.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    }
    return l;
}

function dot(state) {
    return new St.Widget({style_class: `pw-dot ${state}`, y_align: Clutter.ActorAlign.CENTER});
}

function spacer() {
    return new St.Widget({x_expand: true});
}

function iconButton(iconName, tooltip, onClick) {
    const b = new St.Button({
        style_class: 'pw-action',
        child: new St.Icon({icon_name: iconName, icon_size: 14}),
        accessible_name: tooltip,
        can_focus: true,
        y_align: Clutter.ActorAlign.CENTER,
    });
    b.connect('clicked', onClick);
    return b;
}

// ---------------------------------------------------------- indicador ---
const ProcessWatcherIndicator = GObject.registerClass(
class ProcessWatcherIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(0.5, 'Process Watcher', false);
        this._ext = ext;
        this._path = ext.path;
        this._settings = ext.getSettings();
        this._snap = null;
        this._frame = 0;
        this._error = null;
        this._lastSysT = null;
        this._notifier = new Notifier();
        this._alerts = new AlertEngine(this._settings, this._notifier);

        this._buildBar();
        this._buildMenu();

        this._daemon = new DaemonClient({
            path: this._path,
            onSnapshot: snap => this._onSnap(snap),
            onFailure: msg => this._setError(msg),
        });
        this._daemon.start();
        this._applyIntervals();

        this._settingsIds = [
            this._settings.connect('changed', (_s, key) => this._onSettingChanged(key)),
        ];
    }

    // ------------------------------------------------------------ barra ---
    _buildBar() {
        const bar = new St.BoxLayout({style_class: 'pw-bar'});
        this._cog = new St.Widget({style_class: 'pw-bar-cog', y_align: Clutter.ActorAlign.CENTER});
        bar.add_child(this._cog);
        this._barItems = {};
        for (const [key, cap] of [['cpu', 'CPU'], ['ram', 'RAM'], ['ctr', 'CTR']]) {
            const box = new St.BoxLayout({style_class: 'pw-bar-item'});
            box.add_child(lbl(cap, 'pw-bar-cap'));
            const val = lbl('—', 'pw-bar-val');
            box.add_child(val);
            bar.add_child(box);
            this._barItems[key] = {box, val};
        }
        this.add_child(bar);
        this._loadCogFrames();
        this._applyBarVisibility();
    }

    _loadCogFrames() {
        const color = this._settings.get_string('cog-color');
        const dir = GLib.build_filenamev([this._path, 'assets', 'cog', color]);
        this._frameUris = [...Array(COG_FRAMES).keys()].map(i =>
            GLib.filename_to_uri(GLib.build_filenamev([dir, `bar-${i}.png`]), null));
        this._cog.set_style(`background-image: url("${this._frameUris[this._frame]}");`);
        if (this._headIcon)
            this._headIcon.gicon = Gio.FileIcon.new(Gio.File.new_for_path(GLib.build_filenamev([dir, 'header.png'])));
    }

    _applyBarVisibility() {
        this._barItems.cpu.box.visible = this._settings.get_boolean('show-cpu');
        this._barItems.ram.box.visible = this._settings.get_boolean('show-ram');
        this._barItems.ctr.box.visible = this._settings.get_boolean('show-containers');
    }

    _applyIntervals() {
        const sys = this._settings.get_int('interval-sys');
        this._daemon.configure({
            sys,
            ports: this._settings.get_int('interval-ports'),
            docker: this._settings.get_int('interval-docker'),
            dstats: Math.max(10, this._settings.get_int('interval-docker') * 2),
        });
        this._spark?.setCapacity(Math.round(this._settings.get_int('history-minutes') * 60 / sys));
    }

    _onSettingChanged(key) {
        if (key === 'cog-color')
            this._loadCogFrames();
        else if (key.startsWith('show-'))
            this._applyBarVisibility();
        else if (key.startsWith('interval-') || key === 'history-minutes')
            this._applyIntervals();
        else if (key.startsWith('actions-') || key === 'confirm-actions')
            this._renderPanel();
    }

    // ------------------------------------------------------------ painel ---
    _buildMenu() {
        this.menu.box.add_style_class_name('pw-menu');
        this.menu.actor.add_style_class_name('pw-menu-boxpointer');
        const item = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false, style_class: 'pw-item'});
        item.add_child(this._buildPanel());
        this.menu.addMenuItem(item);
        this.menu.connect('open-state-changed', (_m, open) => {
            if (open) {
                this._renderPanel();
                this._spark.redraw();
            }
        });
    }

    _buildPanel() {
        const root = new St.BoxLayout({vertical: true, style_class: 'pw-root'});

        const head = new St.BoxLayout({style_class: 'pw-head'});
        this._headIcon = new St.Icon({icon_size: 36, style_class: 'pw-head-icon'});
        head.add_child(this._headIcon);
        const titles = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        titles.add_child(lbl('Sistema', 'pw-title'));
        this._sub = lbl('iniciando…', 'pw-sub');
        titles.add_child(this._sub);
        head.add_child(titles);
        const prefs = iconButton('emblem-system-symbolic', 'Preferências', () => {
            this.menu.close();
            this._ext.openPreferences();
        });
        head.add_child(prefs);
        root.add_child(head);
        this._loadCogFrames();

        const rings = new St.BoxLayout({vertical: true, style_class: 'pw-card'});
        const ringRow = new St.BoxLayout({style_class: 'pw-rings'});
        this._rCpu = new Ring('CPU');
        this._rMem = new Ring('Memória');
        this._rTemp = new Ring('Temperatura');
        for (const r of [this._rCpu, this._rMem, this._rTemp])
            ringRow.add_child(r.actor);
        rings.add_child(ringRow);

        const histHead = new St.BoxLayout({style_class: 'pw-hist-head'});
        this._histTitle = lbl('Histórico', 'pw-card-count');
        histHead.add_child(this._histTitle);
        histHead.add_child(spacer());
        histHead.add_child(dot('cpu'));
        histHead.add_child(lbl('CPU', 'pw-legend'));
        histHead.add_child(dot('mem'));
        histHead.add_child(lbl('RAM', 'pw-legend'));
        rings.add_child(histHead);
        this._spark = new Sparkline();
        rings.add_child(this._spark.actor);
        root.add_child(rings);

        [this._procsBox, this._procsCount] = this._card(root, 'Processos');
        [this._portsBox, this._portsCount] = this._card(root, 'Portas abertas');
        [this._ctrBox, this._ctrCount] = this._card(root, 'Contêineres');

        this._footer = lbl('', 'pw-footer', 0, Clutter.ActorAlign.CENTER);
        root.add_child(this._footer);
        return root;
    }

    _card(root, title) {
        const card = new St.BoxLayout({vertical: true, style_class: 'pw-card'});
        const head = new St.BoxLayout({style_class: 'pw-card-head'});
        head.add_child(lbl(title, 'pw-card-title'));
        head.add_child(spacer());
        const count = lbl('', 'pw-card-count');
        head.add_child(count);
        card.add_child(head);
        const body = new St.BoxLayout({vertical: true, style_class: 'pw-card-body'});
        card.add_child(body);
        root.add_child(card);
        return [body, count];
    }

    _row(box, cells) {
        const r = new St.BoxLayout({style_class: 'pw-row'});
        for (const c of cells)
            r.add_child(c);
        box.add_child(r);
    }

    _meter(pct) {
        const track = new St.Widget({style_class: 'pw-meter', y_align: Clutter.ActorAlign.CENTER});
        const fill = new St.Widget({style_class: `pw-meter-fill ${levelClass(pct)}`});
        fill.set_style(`width: ${Math.max(2, Math.round(Math.min(pct, 100) * 0.44))}px;`);
        track.add_child(fill);
        return track;
    }

    // -------------------------------------------------------------- ações ---
    get _actionsOn() {
        return this._settings.get_boolean('actions-enabled');
    }

    async _runAction({title, description, confirmLabel, command, beforeSend, onDone}) {
        this.menu.close();
        if (this._settings.get_boolean('confirm-actions')) {
            const ok = await confirm({title, description, confirmLabel});
            if (!ok)
                return;
        }
        beforeSend?.();
        const res = await this._daemon.request(command);
        if (!res.ok)
            this._notifier.notify(`Não deu certo: ${title.replace(/\?$/, '')}`, res.message, {urgent: true});
        onDone?.(res);
    }

    _containerAction(c, action) {
        const verbs = {
            stop: ['Parar', 'parar'], start: ['Iniciar', 'iniciar'], restart: ['Reiniciar', 'reiniciar'],
        };
        const [Verb, verb] = verbs[action];
        this._runAction({
            title: `${Verb} o contêiner ${c.name}?`,
            description: `Imagem ${c.image}. O Docker vai ${verb} o contêiner agora.`,
            confirmLabel: Verb,
            command: {cmd: 'docker', action, id: c.id},
            // parada pedida pelo usuário não deve gerar alerta de "contêiner parou"
            beforeSend: () => this._alerts?.markIntentional(c.id),
        });
    }

    _killAction(p) {
        this._runAction({
            title: `Encerrar ${p.name}?`,
            description: `O processo ${p.pid} recebe um pedido para terminar (SIGTERM). Trabalho não salvo nele pode se perder.`,
            confirmLabel: 'Encerrar',
            command: {cmd: 'kill', pid: p.pid, name: p.name},
        });
    }

    _copyPort(p) {
        const text = p.local ? `localhost:${p.port}` : String(p.port);
        St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, text);
        this._sub.text = `copiado: ${text}`;
    }

    // -------------------------------------------------------------- dados ---
    _onSnap(snap) {
        this._snap = snap;
        this._error = null;
        const s = snap.sys;
        if (s) {
            this._barItems.cpu.val.text = `${Math.round(s.cpu)}%`;
            this._barItems.ram.val.text = `${Math.round(s.mem)}%`;
            if (s.t !== this._lastSysT) {
                this._lastSysT = s.t;
                this._spark.push(s.cpu, s.mem);
                // gira 1 a 3 quadros por leitura, mais rápido com a CPU alta
                this._frame = (this._frame + 1 + Math.floor(s.cpu / 40)) % COG_FRAMES;
                this._cog.set_style(`background-image: url("${this._frameUris[this._frame]}");`);
            }
        }
        const d = snap.docker;
        this._barItems.ctr.val.text = d?.status === 'ok'
            ? String(d.items.filter(c => c.state === 'running').length) : '–';
        this._alerts.check(snap);
        if (this.menu.isOpen) {
            this._renderPanel();
            this._spark.redraw();
        }
    }

    _renderPanel() {
        if (this._error) {
            this._sub.text = this._error;
            return;
        }
        const snap = this._snap;
        if (!snap?.sys)
            return;
        const s = snap.sys;
        const actions = this._actionsOn;
        this._sub.text = `ativo há ${fmtUptime(s.uptime)} · ${s.nprocs} processos · carga ${s.load1.toFixed(2)}`;
        this._rCpu.set(s.cpu, `${Math.round(s.cpu)}%`, `${s.ncpu} núcleos`);
        this._rMem.set(s.mem, `${Math.round(s.mem)}%`, `${fmtBytes(s.mem_used)} / ${fmtBytes(s.mem_total)}`);
        if (s.temp !== null && s.temp !== undefined)
            this._rTemp.set(s.temp, `${Math.round(s.temp)}°`, s.temp_label ?? 'sensor', 'Temperatura');
        else
            this._rTemp.set(s.load_pct, `${Math.round(s.load_pct)}%`, `load ${s.load1.toFixed(2)}`, 'Carga');
        this._histTitle.text = `Últimos ${this._settings.get_int('history-minutes')} min`;

        // processos
        this._procsBox.destroy_all_children();
        for (const p of snap.procs.slice(0, MAX_PROCS)) {
            const cells = [
                lbl(p.name, 'pw-name', 150),
                this._meter(p.cpu),
                lbl(`${p.cpu.toFixed(1)}%`, 'pw-val', 48, Clutter.ActorAlign.END),
                lbl(fmtBytes(p.mem), 'pw-muted', 60, Clutter.ActorAlign.END),
            ];
            if (actions) {
                cells.push(p.own
                    ? iconButton('process-stop-symbolic', `Encerrar ${p.name}`, () => this._killAction(p))
                    : new St.Widget({style_class: 'pw-action-placeholder'}));
            }
            this._row(this._procsBox, cells);
        }
        this._procsCount.text = 'por CPU';

        // portas
        this._portsBox.destroy_all_children();
        const ports = snap.ports;
        for (const p of ports.slice(0, MAX_PORTS)) {
            const pub = !p.local;
            const cells = [
                dot(pub ? 'warn' : 'idle'),
                lbl(String(p.port), 'pw-val', 46),
                lbl(p.proto, 'pw-muted', 26),
                lbl(p.proc ?? 'outro usuário', p.proc ? 'pw-name' : 'pw-muted', 150),
                spacer(),
                lbl(pub ? 'pública' : 'local', `pw-badge ${pub ? 'pub' : ''}`),
            ];
            if (actions)
                cells.push(iconButton('edit-copy-symbolic', `Copiar ${p.port}`, () => this._copyPort(p)));
            this._row(this._portsBox, cells);
        }
        if (ports.length > MAX_PORTS)
            this._row(this._portsBox, [lbl(`+ ${ports.length - MAX_PORTS} portas`, 'pw-muted')]);
        this._portsCount.text = `${ports.length} · ${ports.filter(p => !p.local).length} públicas`;

        // contêineres
        this._ctrBox.destroy_all_children();
        const d = snap.docker;
        const msgs = {
            'ausente': 'Docker não encontrado.',
            'sem permissão': 'Sem acesso: sudo usermod -aG docker $USER',
            '…': 'consultando…',
        };
        if (d.status !== 'ok') {
            this._row(this._ctrBox, [lbl(msgs[d.status] ?? d.status, 'pw-muted')]);
            this._ctrCount.text = '';
        } else if (!d.items.length) {
            this._row(this._ctrBox, [lbl('Nenhum contêiner.', 'pw-muted')]);
            this._ctrCount.text = '0 ativos';
        } else {
            const usage = snap.docker_usage ?? {};
            for (const c of d.items) {
                const u = usage[c.id] ?? {};
                const running = c.state === 'running';
                const state = running ? 'on' : (['paused', 'restarting'].includes(c.state) ? 'warn' : 'idle');
                const cpu = running
                    ? (u.cpu !== null && u.cpu !== undefined ? `${u.cpu.toFixed(1)}%` : '…')
                    : (CONTAINER_STATES[c.state] ?? c.state);
                const cells = [
                    dot(state),
                    lbl(c.name, 'pw-name', 128),
                    lbl(c.image.split('/').pop(), 'pw-sub-muted', 96),
                    spacer(),
                    lbl(cpu, running ? 'pw-val' : 'pw-muted', 66, Clutter.ActorAlign.END),
                    lbl(running && u.mem ? fmtBytes(u.mem) : '', 'pw-muted', 56, Clutter.ActorAlign.END),
                ];
                if (actions) {
                    const btns = new St.BoxLayout({style_class: 'pw-actions'});
                    if (running) {
                        btns.add_child(iconButton('view-refresh-symbolic', `Reiniciar ${c.name}`,
                            () => this._containerAction(c, 'restart')));
                        btns.add_child(iconButton('media-playback-stop-symbolic', `Parar ${c.name}`,
                            () => this._containerAction(c, 'stop')));
                    } else {
                        btns.add_child(new St.Widget({style_class: 'pw-action-placeholder'}));
                        btns.add_child(iconButton('media-playback-start-symbolic', `Iniciar ${c.name}`,
                            () => this._containerAction(c, 'start')));
                    }
                    cells.push(btns);
                }
                this._row(this._ctrBox, cells);
            }
            const run = d.items.filter(c => c.state === 'running').length;
            this._ctrCount.text = `${run} de ${d.total ?? d.items.length} ativos`;
        }

        if (snap.self) {
            this._footer.text = `coletor ${snap.self.cpu.toFixed(1)}% CPU · ${fmtBytes(snap.self.rss)} · ` +
                `atualiza a cada ${this._settings.get_int('interval-sys')} s`;
        }
    }

    _setError(msg) {
        this._error = msg;
        this._barItems.cpu.val.text = '⚠';
        this._barItems.ram.val.text = '';
        this._barItems.ctr.val.text = '';
        if (this.menu.isOpen)
            this._renderPanel();
    }

    destroy() {
        for (const id of this._settingsIds ?? [])
            this._settings.disconnect(id);
        this._settingsIds = null;
        this._daemon?.stop();
        this._daemon = null;
        for (const r of [this._rCpu, this._rMem, this._rTemp])
            r?.destroy();
        this._notifier?.destroy();
        this._notifier = null;
        this._settings = null;
        super.destroy();
    }
});

export default class ProcessWatcherExtension extends Extension {
    enable() {
        this._indicator = new ProcessWatcherIndicator(this);
        Main.panel.addToStatusArea(this.uuid, this._indicator, 0, 'right');
    }

    disable() {
        this._indicator?.destroy();
        this._indicator = null;
    }
}
