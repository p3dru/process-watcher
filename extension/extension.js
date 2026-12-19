// Process Watcher: CPU, RAM, processos, portas, Docker e agentes de IA na barra superior do GNOME.
//
// A coleta roda num processo Python à parte (collector/daemon.py). A extensão só
// lê as linhas JSON que ele manda e redesenha o painel enquanto ele está aberto.
// A engrenagem da barra é um modelo 3D renderizado com o Sculta (pasta art/).

import GObject from 'gi://GObject';
import St from 'gi://St';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Clutter from 'gi://Clutter';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {renderAgents} from './lib/agents-view.js';
import {CHAT_TABS, chatTabLabel, renderChats} from './lib/chats-view.js';
import {AlertEngine} from './lib/alerts.js';
import {confirm} from './lib/confirm.js';
import {DaemonClient} from './lib/daemon.js';
import {COLORS, CONTAINER_STATES, applyPalette, cssColor, fmtBytes, fmtUptime, levelClass} from './lib/format.js';
import {Notifier} from './lib/notify.js';
import {Ring} from './lib/ring.js';
import {Sparkline} from './lib/sparkline.js';
import {ThemeWatcher} from './lib/theme.js';
import {chip, dot, iconButton, lbl, meter, row, shiftHeld, spacer} from './lib/ui.js';

const COG_FRAMES = 8; // quadros 0..7 (o 8 é igual ao 0: 8 dentes = simetria de 45°)
const MAX_PORTS = 6;
const CARD_IDS = ['system', 'procs', 'agents', 'chats', 'ports', 'containers'];
const CARD_TITLES = {
    system: 'Sistema', procs: 'Processos', agents: 'Agentes de IA', chats: 'Conversas ativas', ports: 'Portas abertas', containers: 'Contêineres',
};
// Abas do painel: cada card mora numa aba, para não precisar rolar uma tela só.
const TABS = [
    ['procs', 'Processos', ['system', 'procs']],
    ['ai', 'IA', ['agents', 'chats']],
    ['net', 'Contêineres e portas', ['containers', 'ports']],
];
const TAB_OF = Object.fromEntries(TABS.flatMap(([tab, , ids]) => ids.map(id => [id, tab])));
const BAR_ITEMS = [
    ['cpu', 'CPU', 'show-cpu', 'Uso de CPU'],
    ['ram', 'RAM', 'show-ram', 'Uso de memória'],
    ['ctr', 'CTR', 'show-containers', 'Contêineres Docker rodando'],
    ['ai', 'IA', 'show-agents', 'Sessões de agentes de IA rodando'],
];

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
        this._editing = false;
        this._tab = 'procs';
        this._chips = [];
        this._searchId = 0;
        this._notifier = new Notifier();
        this._alerts = new AlertEngine(this._settings, this._notifier);
        this._theme = new ThemeWatcher(this._settings, t => this._applyTheme(t));

        this._buildBar();
        this._buildMenu();
        this._applyTheme(this._theme.current);
        this._applyLayout();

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
        for (const [key, cap, , description] of BAR_ITEMS) {
            const box = new St.BoxLayout({style_class: 'pw-bar-item', accessible_name: description});
            const capLbl = lbl(cap, 'pw-bar-cap');
            capLbl.opacity = 150; // funciona com a barra clara ou escura
            box.add_child(capLbl);
            const val = lbl('—', 'pw-bar-val');
            box.add_child(val);
            bar.add_child(box);
            this._barItems[key] = {box, val};
        }
        this.add_child(bar);
        this._applyBarVisibility();
    }

    _loadCogFrames() {
        const color = this._theme.current.cog;
        const dir = GLib.build_filenamev([this._path, 'assets', 'cog', color]);
        this._frameUris = [...Array(COG_FRAMES).keys()].map(i =>
            GLib.filename_to_uri(GLib.build_filenamev([dir, `bar-${i}.png`]), null));
        this._cog.set_style(`background-image: url("${this._frameUris[this._frame]}");`);
        if (this._headIcon)
            this._headIcon.gicon = Gio.FileIcon.new(Gio.File.new_for_path(GLib.build_filenamev([dir, 'header.png'])));
    }

    _applyBarVisibility() {
        for (const [key, , setting] of BAR_ITEMS)
            this._barItems[key].box.visible = this._settings.get_boolean(setting);
    }

    get _agentsWanted() {
        const hidden = this._hidden();
        return this._settings.get_boolean('show-agents') || !hidden.includes('agents') || !hidden.includes('chats');
    }

    _applyIntervals() {
        const sys = this._settings.get_int('interval-sys');
        this._daemon.configure({
            sys,
            ports: this._settings.get_int('interval-ports'),
            docker: this._settings.get_int('interval-docker'),
            dstats: Math.max(10, this._settings.get_int('interval-docker') * 2),
            agents: this._settings.get_int('interval-agents'),
        }, {
            agents: this._agentsWanted,
            updates: {
                on: this._settings.get_boolean('update-check'),
                repo: this._settings.get_string('update-repo'),
                hours: this._settings.get_int('update-check-hours'),
            },
        });
        this._spark?.setCapacity(Math.round(this._settings.get_int('history-minutes') * 60 / sys));
    }

    _onSettingChanged(key) {
        if (['theme', 'use-accent', 'cog-color'].includes(key))
            return; // o ThemeWatcher cuida
        if (key.startsWith('show-'))
            this._applyBarVisibility();
        if (key === 'update-notified')
            return;
        if (key.startsWith('interval-') || key.startsWith('update-') || key === 'history-minutes' ||
            key === 'show-agents' || key === 'cards-hidden')
            this._applyIntervals();
        if (key.startsWith('cards-'))
            this._applyLayout();
        this._refreshChips();
        if (this.menu.isOpen)
            this._renderPanel();
    }

    // ------------------------------------------------------------- tema ---
    _applyTheme(t) {
        applyPalette(t.light, t.accent);
        for (const a of [this.menu.box, this.menu.actor]) {
            if (t.light)
                a.add_style_class_name('pw-light');
            else
                a.remove_style_class_name('pw-light');
        }
        this._loadCogFrames();
        this._refreshChips();
        for (const r of [this._rCpu, this._rMem, this._rTemp])
            r?.actor.queue_repaint();
        this._spark?.redraw();
        if (this.menu.isOpen)
            this._renderPanel();
    }

    get _accentCss() {
        return cssColor(this._theme.current.accent ?? [0.21, 0.52, 0.89]);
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
                this._fitHeight();
                this._renderPanel();
                this._spark.redraw();
            } else {
                this._setEditing(false);
                if (this._search.text)
                    this._search.text = '';
                this._searchRow.visible = false;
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
        this._editBtn = iconButton('document-edit-symbolic', 'Personalizar o painel', () => this._setEditing(!this._editing));
        head.add_child(this._editBtn);
        head.add_child(iconButton('emblem-system-symbolic', 'Preferências', () => this._openPrefs()));
        root.add_child(head);
        root.add_child(this._buildUpdateBanner());
        root.add_child(this._buildTabs());

        // Tudo abaixo do cabeçalho rola quando não cabe na tela.
        const body = new St.BoxLayout({vertical: true, style_class: 'pw-cards'});
        body.add_child(this._buildEditBar());
        this._cardsBox = new St.BoxLayout({vertical: true, style_class: 'pw-cards'});
        body.add_child(this._cardsBox);
        this._scroll = new St.ScrollView({
            style_class: 'pw-scroll',
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: true,
        });
        this._scroll.set_child(body);
        root.add_child(this._scroll);
        this._cards = {};

        // sistema: anéis + gráfico
        const sys = this._card('system');
        const ringRow = new St.BoxLayout({style_class: 'pw-rings'});
        this._rCpu = new Ring('CPU');
        this._rMem = new Ring('Memória');
        this._rTemp = new Ring('Temperatura');
        for (const r of [this._rCpu, this._rMem, this._rTemp])
            ringRow.add_child(r.actor);
        sys.body.add_child(ringRow);
        const histHead = new St.BoxLayout({style_class: 'pw-hist-head'});
        this._histTitle = lbl('Histórico', 'pw-card-count');
        histHead.add_child(this._histTitle);
        histHead.add_child(spacer());
        this._legendCpu = dot('cpu');
        histHead.add_child(this._legendCpu);
        histHead.add_child(lbl('CPU', 'pw-legend'));
        this._legendMem = dot('mem');
        histHead.add_child(this._legendMem);
        histHead.add_child(lbl('RAM', 'pw-legend'));
        sys.body.add_child(histHead);
        this._spark = new Sparkline();
        sys.body.add_child(this._spark.actor);

        // processos: ordenação, busca e lista
        const procs = this._card('procs');
        this._procsBox = procs.body;
        this._procsCount = procs.count;
        const byCpu = this._addChip(procs.tools, 'CPU', () => this._settings.set_string('procs-sort', 'cpu'),
            () => this._settings.get_string('procs-sort') === 'cpu', 'Ordenar por CPU');
        const byMem = this._addChip(procs.tools, 'RAM', () => this._settings.set_string('procs-sort', 'mem'),
            () => this._settings.get_string('procs-sort') === 'mem', 'Ordenar por memória');
        byCpu.add_style_class_name('pw-chip-small');
        byMem.add_style_class_name('pw-chip-small');
        procs.tools.add_child(iconButton('system-search-symbolic', 'Buscar processo', () => this._toggleSearch()));
        this._searchRow = new St.BoxLayout({style_class: 'pw-search-row', visible: false});
        this._search = new St.Entry({
            style_class: 'pw-search', hint_text: 'nome ou PID', can_focus: true, x_expand: true,
            primary_icon: new St.Icon({icon_name: 'system-search-symbolic', icon_size: 14}),
        });
        this._search.clutter_text.connect('text-changed', () => this._onSearchChanged());
        this._search.clutter_text.connect('key-press-event', (_a, ev) => {
            if (ev.get_key_symbol() === Clutter.KEY_Escape && this._search.text) {
                this._search.text = '';
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._searchRow.add_child(this._search);
        procs.actor.insert_child_above(this._searchRow, procs.head);

        const agents = this._card('agents');
        this._agentsBox = agents.body;
        this._agentsCount = agents.count;

        // conversas ativas: uma aba (chip) por IA
        const chats = this._card('chats');
        this._chatsBox = chats.body;
        this._chatsCount = chats.count;
        this._chatsTab = 'claude';
        this._chatTabs = {};
        const tabs = new St.BoxLayout({style_class: 'pw-chat-tabs'});
        for (const [key, name] of CHAT_TABS) {
            const c = this._addChip(tabs, name, () => {
                this._chatsTab = key;
                this._refreshChips();
                this._renderPanel();
            }, () => this._chatsTab === key, `Conversas do ${name}`);
            c.add_style_class_name('pw-chip-small');
            this._chatTabs[key] = [c, name];
        }
        chats.actor.insert_child_above(tabs, chats.head);

        const ports = this._card('ports');
        this._portsBox = ports.body;
        this._portsCount = ports.count;

        const ctr = this._card('containers');
        this._ctrBox = ctr.body;
        this._ctrCount = ctr.count;

        this._footer = lbl('', 'pw-footer', 0, Clutter.ActorAlign.CENTER);
        root.add_child(this._footer);
        this._loadCogFrames();
        return root;
    }

    // ------------------------------------------------------- atualização ---
    _buildUpdateBanner() {
        this._updBox = new St.BoxLayout({style_class: 'pw-update', visible: false});
        const texts = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._updTitle = lbl('', 'pw-update-title');
        this._updSub = lbl('', 'pw-sub', 300);
        texts.add_child(this._updTitle);
        texts.add_child(this._updSub);
        this._updBox.add_child(texts);
        this._updBtn = chip('Atualizar', () => this._updateAction(), 'Baixar e instalar a versão nova');
        this._updBtn.add_style_class_name('pw-update-btn');
        this._updBox.add_child(this._updBtn);
        return this._updBox;
    }

    _renderUpdate(u) {
        if (!this._updBox)
            return;
        if (u?.status === 'installed') {
            this._updBox.visible = true;
            this._updTitle.text = 'Atualizado';
            this._updSub.text = 'Saia da sessão e entre de novo para carregar a versão nova.';
            this._updBtn.visible = false;
            return;
        }
        this._updBox.visible = Boolean(u?.available);
        if (!u?.available)
            return;
        const n = u.behind === 1 ? '1 commit novo' : `${u.behind} commits novos`;
        this._updTitle.text = u.version ? `Versão ${u.version} disponível` : 'Atualização disponível';
        this._updSub.text = `${n} em ${u.branch}${u.subject ? `: ${u.subject}` : ''}`;
        this._updBtn.visible = true;
    }

    _maybeNotifyUpdate(u) {
        if (!u?.available || u.remote === this._settings.get_string('update-notified'))
            return;
        this._settings.set_string('update-notified', u.remote);
        const n = u.behind === 1 ? '1 commit novo' : `${u.behind} commits novos`;
        this._notifier.notify(u.version ? `Process Watcher ${u.version} disponível` : 'Atualização do Process Watcher',
            `${n} no GitHub. Abra o painel e clique em Atualizar.`);
    }

    _updateAction() {
        const u = this._snap?.update;
        if (!u?.available)
            return;
        const n = u.behind === 1 ? '1 commit novo' : `${u.behind} commits novos`;
        this._runAction({
            title: 'Atualizar o Process Watcher?',
            description: `Vou baixar ${n} de ${u.branch} (git pull) em ${u.repo} e reinstalar a extensão. ` +
                'Para carregar a versão nova, saia da sessão e entre de novo.',
            confirmLabel: 'Atualizar',
            command: {cmd: 'update-apply'},
            timeout: 240,
            onDone: res => {
                if (res.ok) {
                    this._notifier.notify('Process Watcher atualizado',
                        'Saia da sessão e entre de novo para carregar a versão nova.');
                }
            },
        });
    }

    _fitHeight() {
        const monitor = Main.layoutManager.primaryIndex;
        const area = Main.layoutManager.getWorkAreaForMonitor(monitor);
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        this._scroll.set_style(`max-height: ${Math.max(300, Math.floor(area.height / scale) - 150)}px;`);
    }

    _card(id) {
        const actor = new St.BoxLayout({vertical: true, style_class: 'pw-card'});
        const head = new St.BoxLayout({style_class: 'pw-card-head'});
        const title = lbl(CARD_TITLES[id], 'pw-card-title');
        head.add_child(title);
        head.add_child(spacer());
        const count = lbl('', 'pw-card-count');
        head.add_child(count);
        const tools = new St.BoxLayout({style_class: 'pw-card-tools'});
        head.add_child(tools);

        // controles do modo de edição: subir, descer, mostrar/esconder
        const edit = new St.BoxLayout({style_class: 'pw-card-edit', visible: false});
        edit.add_child(iconButton('go-up-symbolic', `Subir ${CARD_TITLES[id]}`, () => this._moveCard(id, -1)));
        edit.add_child(iconButton('go-down-symbolic', `Descer ${CARD_TITLES[id]}`, () => this._moveCard(id, 1)));
        const eye = iconButton('view-reveal-symbolic', `Mostrar ou esconder ${CARD_TITLES[id]}`, () => this._toggleCard(id));
        edit.add_child(eye);
        head.add_child(edit);

        actor.add_child(head);
        const body = new St.BoxLayout({vertical: true, style_class: 'pw-card-body'});
        actor.add_child(body);
        // o card do sistema não tem título: os anéis já dizem o que é
        if (id === 'system') {
            title.visible = false;
            count.visible = false;
            head.visible = false;
        }
        const card = {id, actor, head, body, count, tools, edit, eye, title};
        this._cards[id] = card;
        this._cardsBox.add_child(actor);
        return card;
    }

    // ---------------------------------------------- layout e personalização ---
    _order() {
        const saved = this._settings.get_strv('cards-order').filter(id => CARD_IDS.includes(id));
        return [...new Set([...saved, ...CARD_IDS])];
    }

    _hidden() {
        return this._settings.get_strv('cards-hidden');
    }

    _applyLayout() {
        if (!this._cards)
            return;
        const hidden = this._hidden();
        this._order().forEach((id, i) => {
            const c = this._cards[id];
            this._cardsBox.set_child_at_index(c.actor, i);
            const off = hidden.includes(id);
            c.actor.visible = this._inTab(id) && (this._editing || !off);
            c.actor.opacity = this._editing && off ? 110 : 255;
            c.eye.child.icon_name = off ? 'view-conceal-symbolic' : 'view-reveal-symbolic';
            c.edit.visible = this._editing;
            c.tools.visible = !this._editing;
            if (id === 'system') {
                c.head.visible = this._editing;
                c.title.visible = this._editing;
            }
        });
    }

    _moveCard(id, delta) {
        // troca de lugar com o vizinho da mesma aba (os das outras abas não aparecem)
        const order = this._order();
        const same = order.filter(o => TAB_OF[o] === TAB_OF[id]);
        const k = same.indexOf(id) + delta;
        if (k < 0 || k >= same.length)
            return;
        const i = order.indexOf(id);
        const j = order.indexOf(same[k]);
        [order[i], order[j]] = [order[j], order[i]];
        this._settings.set_strv('cards-order', order);
    }

    _toggleCard(id) {
        const hidden = this._hidden();
        this._settings.set_strv('cards-hidden',
            hidden.includes(id) ? hidden.filter(h => h !== id) : [...hidden, id]);
    }

    _setEditing(on) {
        if (this._editing === on)
            return;
        this._editing = on;
        this._editBar.visible = on;
        if (on)
            this._editBtn.add_style_class_name('active');
        else
            this._editBtn.remove_style_class_name('active');
        this._applyLayout();
        this._refreshChips();
        if (on && this.menu.isOpen)
            this._renderPanel();
    }

    _addChip(box, text, onClick, isActive, accessibleName) {
        const c = chip(text, onClick, accessibleName);
        box.add_child(c);
        this._chips.push({chip: c, isActive});
        return c;
    }

    _refreshChips() {
        const accent = this._accentCss;
        for (const {chip: c, isActive} of this._chips) {
            const on = isActive();
            if (on) {
                c.add_style_class_name('active');
                c.set_style(`background-color: ${accent}; color: #ffffff;`);
            } else {
                c.remove_style_class_name('active');
                c.set_style(null);
            }
        }
        this._procCountLbl?.set_text(String(this._settings.get_int('procs-count')));
    }

    // ------------------------------------------------------------- abas ---
    _buildTabs() {
        const tabs = new St.BoxLayout({style_class: 'pw-tabs'});
        for (const [key, name] of TABS) {
            const c = this._addChip(tabs, name, () => this._setTab(key), () => this._tab === key, `Aba ${name}`);
            c.add_style_class_name('pw-tab');
        }
        return tabs;
    }

    _setTab(tab) {
        if (this._tab === tab || !TABS.some(([key]) => key === tab))
            return;
        this._tab = tab;
        this._applyLayout();
        this._refreshChips();
        if (this.menu.isOpen) {
            this._renderPanel();
            this._spark?.redraw();
        }
    }

    _inTab(id) {
        return TAB_OF[id] === this._tab;
    }

    _buildEditBar() {
        const s = this._settings;
        const bar = new St.BoxLayout({vertical: true, style_class: 'pw-card pw-edit', visible: false});
        this._editBar = bar;
        const line = title => {
            const r = new St.BoxLayout({style_class: 'pw-edit-row'});
            r.add_child(lbl(title, 'pw-edit-label', 92));
            bar.add_child(r);
            return r;
        };

        bar.add_child(lbl('Personalizar o painel', 'pw-card-title'));

        const barRow = line('Barra');
        for (const [, cap, key, description] of BAR_ITEMS)
            this._addChip(barRow, cap, () => s.set_boolean(key, !s.get_boolean(key)), () => s.get_boolean(key), description);

        const themeRow = line('Tema');
        for (const [nick, text] of [['auto', 'Do sistema'], ['light', 'Claro'], ['dark', 'Escuro']])
            this._addChip(themeRow, text, () => s.set_string('theme', nick), () => s.get_string('theme') === nick);
        themeRow.add_child(lbl('·', 'pw-muted'));
        this._addChip(themeRow, 'Cor de destaque', () => s.set_boolean('use-accent', !s.get_boolean('use-accent')),
            () => s.get_boolean('use-accent'));

        const cogRow = line('Engrenagem');
        for (const [nick, text] of [['auto', 'Automática'], ['light', 'Clara'], ['blue', 'Azul'], ['green', 'Verde'], ['orange', 'Laranja']])
            this._addChip(cogRow, text, () => s.set_string('cog-color', nick), () => s.get_string('cog-color') === nick);

        const procRow = line('Processos');
        procRow.add_child(iconButton('list-remove-symbolic', 'Mostrar menos processos',
            () => s.set_int('procs-count', Math.max(3, s.get_int('procs-count') - 1))));
        this._procCountLbl = lbl(String(s.get_int('procs-count')), 'pw-val', 24, Clutter.ActorAlign.CENTER);
        procRow.add_child(this._procCountLbl);
        procRow.add_child(iconButton('list-add-symbolic', 'Mostrar mais processos',
            () => s.set_int('procs-count', Math.min(20, s.get_int('procs-count') + 1))));
        procRow.add_child(lbl('na lista', 'pw-muted'));

        const foot = new St.BoxLayout({style_class: 'pw-edit-row pw-edit-foot'});
        foot.add_child(lbl('Use ↑ ↓ e o olho em cada card para ordenar e esconder.', 'pw-sub-muted'));
        foot.add_child(spacer());
        foot.add_child(chip('Mais opções', () => this._openPrefs()));
        const done = chip('Concluir', () => this._setEditing(false));
        foot.add_child(done);
        this._chips.push({chip: done, isActive: () => true});
        bar.add_child(foot);
        return bar;
    }

    _openPrefs() {
        this.menu.close();
        this._ext.openPreferences();
    }

    _toggleSearch() {
        const show = !this._searchRow.visible;
        this._searchRow.visible = show;
        if (show)
            this._search.grab_key_focus();
        else
            this._search.text = '';
    }

    _onSearchChanged() {
        if (!this._settings)
            return; // a extensão está sendo desativada
        if (this._searchId)
            GLib.source_remove(this._searchId);
        this._searchId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
            this._searchId = 0;
            this._daemon?.send({cmd: 'procs', query: this._search.text.trim()});
            this._renderPanel();
            return GLib.SOURCE_REMOVE;
        });
    }

    // -------------------------------------------------------------- ações ---
    get _actionsOn() {
        return this._settings.get_boolean('actions-enabled');
    }

    async _runAction({title, description, confirmLabel, command, extraLabel, extraCommand, beforeSend, onDone, timeout}) {
        this.menu.close();
        let cmd = command;
        if (this._settings.get_boolean('confirm-actions')) {
            const answer = await confirm({title, description, confirmLabel, extraLabel});
            if (!answer)
                return;
            if (answer === 'extra')
                cmd = extraCommand;
        }
        beforeSend?.();
        const res = await this._daemon.request(cmd, timeout);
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

    _killAction(p, force = false) {
        const base = {cmd: 'kill', pid: p.pid, name: p.name};
        if (force) {
            this._runAction({
                title: `Forçar o fim de ${p.name}?`,
                description: `O processo ${p.pid} é encerrado na hora (SIGKILL), sem chance de salvar nada.`,
                confirmLabel: 'Forçar',
                command: {...base, force: true},
            });
            return;
        }
        this._runAction({
            title: `Encerrar ${p.name}?`,
            description: `O processo ${p.pid} recebe um pedido para terminar (SIGTERM). Trabalho não salvo nele ` +
                'pode se perder. Se ele travou e não responde, use Forçar (SIGKILL).',
            confirmLabel: 'Encerrar',
            command: base,
            extraLabel: 'Forçar',
            extraCommand: {...base, force: true},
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
            ? String(d.running ?? d.items.filter(c => c.state === 'running').length) : '–';
        this._barItems.ai.val.text = snap.agents ? String(snap.agents.sessions?.length ?? 0) : '–';
        this._alerts.check(snap);
        this._maybeNotifyUpdate(snap.update);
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
        this._legendCpu.set_style(`background-color: ${cssColor(COLORS.cpu)};`);
        this._legendMem.set_style(`background-color: ${cssColor(COLORS.mem)};`);

        this._renderUpdate(snap.update);
        // só desenha os cards da aba aberta (as outras são desenhadas ao trocar de aba)
        const show = id => this._inTab(id) && (this._editing || !this._hidden().includes(id));
        if (show('procs'))
            this._renderProcs(snap, actions);
        if (show('ports'))
            this._renderPorts(snap, actions);
        if (show('containers'))
            this._renderContainers(snap, actions);
        if (show('agents'))
            this._agentsCount.text = renderAgents(this._agentsBox, snap.agents);
        if (show('chats')) {
            const chats = snap.agents?.chats;
            for (const [key, [c, name]] of Object.entries(this._chatTabs))
                c.label = chatTabLabel(chats, key, name);
            this._chatsCount.text = renderChats(this._chatsBox, chats, this._chatsTab);
        }

        if (snap.self) {
            this._footer.text = `coletor ${snap.self.cpu.toFixed(1)}% CPU · ${fmtBytes(snap.self.rss)} · ` +
                `atualiza a cada ${this._settings.get_int('interval-sys')} s`;
        }
    }

    _renderProcs(snap, actions) {
        const sortMem = this._settings.get_string('procs-sort') === 'mem';
        const limit = this._settings.get_int('procs-count');
        const q = this._search.text.trim().toLowerCase();
        let list = snap.procs.slice();
        if (q)
            list = list.filter(p => p.name.toLowerCase().includes(q) || String(p.pid) === q);
        list.sort(sortMem ? (a, b) => b.mem - a.mem : (a, b) => b.cpu - a.cpu || b.mem - a.mem);

        this._procsBox.destroy_all_children();
        const memTotal = snap.sys.mem_total || 1;
        for (const p of list.slice(0, limit)) {
            const cells = [
                lbl(p.name, 'pw-name', 150),
                meter(sortMem ? p.mem / memTotal * 100 : p.cpu, levelClass),
                lbl(`${p.cpu.toFixed(1)}%`, sortMem ? 'pw-muted' : 'pw-val', 48, Clutter.ActorAlign.END),
                lbl(fmtBytes(p.mem), sortMem ? 'pw-val' : 'pw-muted', 60, Clutter.ActorAlign.END),
            ];
            if (actions) {
                cells.push(p.own
                    ? iconButton('process-stop-symbolic', `Encerrar ${p.name} (Shift: forçar)`,
                        ev => this._killAction(p, shiftHeld(ev)))
                    : new St.Widget({style_class: 'pw-action-placeholder'}));
            }
            row(this._procsBox, cells);
        }
        if (q && !list.length)
            row(this._procsBox, [lbl(`Nenhum processo com “${this._search.text.trim()}”.`, 'pw-muted')]);
        // sem busca, os botões CPU/RAM ao lado já dizem a ordem
        this._procsCount.text = q ? `${list.length} encontrados` : '';
    }

    _renderPorts(snap, actions) {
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
            row(this._portsBox, cells);
        }
        if (ports.length > MAX_PORTS)
            row(this._portsBox, [lbl(`+ ${ports.length - MAX_PORTS} portas`, 'pw-muted')]);
        this._portsCount.text = `${ports.length} · ${ports.filter(p => !p.local).length} públicas`;
    }

    _renderContainers(snap, actions) {
        this._ctrBox.destroy_all_children();
        const d = snap.docker;
        const msgs = {
            'ausente': 'Docker não encontrado.',
            'sem permissão': 'Sem acesso: sudo usermod -aG docker $USER',
            '…': 'consultando…',
        };
        if (d.status !== 'ok') {
            row(this._ctrBox, [lbl(msgs[d.status] ?? d.status, 'pw-muted')]);
            this._ctrCount.text = '';
            return;
        }
        if (!d.items.length) {
            row(this._ctrBox, [lbl('Nenhum contêiner.', 'pw-muted')]);
            this._ctrCount.text = '0 ativos';
            return;
        }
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
            row(this._ctrBox, cells);
        }
        const run = d.running ?? d.items.filter(c => c.state === 'running').length;
        this._ctrCount.text = `${run} de ${d.total ?? d.items.length} ativos`;
    }

    _setError(msg) {
        this._error = msg;
        this._barItems.cpu.val.text = '⚠';
        for (const key of ['ram', 'ctr', 'ai'])
            this._barItems[key].val.text = '';
        if (this.menu.isOpen)
            this._renderPanel();
    }

    destroy() {
        this._search?.clutter_text.set_text('');
        if (this._searchId) {
            GLib.source_remove(this._searchId);
            this._searchId = 0;
        }
        for (const id of this._settingsIds ?? [])
            this._settings.disconnect(id);
        this._settingsIds = null;
        this._theme?.destroy();
        this._theme = null;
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
