// Roteiro do teste de fumaça: roda dentro de um GNOME Shell sem tela.
// Registra "PW-SMOKE ..." no log e salva capturas em $PW_SMOKE_OUT.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const UUID = 'process-watcher@p3dru.github.io';
const OUT = GLib.getenv('PW_SMOKE_OUT') ?? '/tmp';
const SOCK = GLib.getenv('PW_DOCKER_SOCK');

const log = msg => console.log(`PW-SMOKE ${msg}`);
const indicator = () => Main.panel.statusArea[UUID];

function shot(name) {
    const path = `${OUT}/${name}.png`;
    const stream = Gio.File.new_for_path(path).replace(null, false, Gio.FileCreateFlags.NONE, null);
    new Shell.Screenshot().screenshot(false, stream, (o, res) => {
        try {
            o.screenshot_finish(res);
            log(`shot ${path}`);
        } catch (e) {
            log(`shot-failed ${e}`);
        }
        stream.close(null);
    });
}

function pressReturn() {
    const seat = Clutter.get_default_backend().get_default_seat();
    const kbd = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
    const t = GLib.get_monotonic_time();
    kbd.notify_keyval(t, Clutter.KEY_Return, Clutter.KeyState.PRESSED);
    kbd.notify_keyval(t + 1000, Clutter.KEY_Return, Clutter.KeyState.RELEASED);
}

function spawn(argv) {
    Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE);
}

// Estado da extensão segundo o próprio GNOME (1 = ativa, 3 = erro, ...) e o erro, se houver.
function logExtension() {
    const ext = Main.extensionManager.lookup(UUID);
    if (!ext) {
        log('ext-state NOT-FOUND');
        return;
    }
    log(`ext-state ${ext.state} error=${ext.error || '-'}`);
    for (const e of Main.extensionManager.getExtensionErrors?.(UUID) ?? [])
        log(`ext-error ${e}`);
}

function container(id) {
    return indicator()?._snap?.docker?.items?.find(c => c.id === id);
}

export default class Harness extends Extension {
    enable() {
        const steps = [
            [5, () => logExtension()],
            [8, () => Main.overview.visible && Main.overview.hide()],
            [10, () => {
                log(`indicator ${indicator() ? 'present' : 'MISSING'}`);
                if (!indicator())
                    logExtension();
                shot('01-barra');
            }],
            [11, () => indicator()?.menu.open()],
            [24, () => {
                const ind = indicator();
                const row = ind._procsBox.get_first_child();
                log(`action-button-width ${Math.round(row?.get_last_child()?.width ?? 0)}`);
                shot('02-painel');
            }],
            // ação com confirmação: parar o contêiner b2
            [26, () => {
                const c = container('b2');
                log(`b2-before ${c?.state}`);
                indicator()._containerAction(c, 'stop');
            }],
            [28, () => shot('03-confirmacao')],
            [29, () => pressReturn()],
            // um contêiner "cai" sozinho: deve gerar alerta
            [31, () => spawn(['curl', '-s', '--unix-socket', SOCK, '-X', 'POST', 'http://docker/containers/c3/stop'])],
            [36, () => {
                log(`b2-after ${container('b2')?.state}`);
                log(`c3-after ${container('c3')?.state}`);
                const src = Main.messageTray.getSources().find(s => s.title === 'Process Watcher');
                const n = src?.notifications?.length ?? 0;
                log(`notifications ${n}: ${(src?.notifications ?? []).map(x => x.title).join(' | ')}`);
                shot('04-alerta');
            }],
            [38, () => indicator()?.menu.open()],
            [41, () => shot('05-painel-depois')],
            [42, () => indicator()?.menu.close()],
            [43, () => spawn(['gnome-extensions', 'prefs', UUID])],
            [52, () => shot('06-preferencias')],
            [53, () => spawn(['pkill', '-f', 'gnome-shell-extension-prefs|org.gnome.Shell.Extensions'])],
            // agentes de IA (logs falsos do Claude Code e do Codex, Orca falso)
            [55, () => {
                const a = indicator()?._snap?.agents;
                log(`agents claude-block=${a?.claude?.block?.tokens} codex-5h=${a?.codex?.limits?.primary?.used} ` +
                    `agy-5h=${a?.agy?.groups?.[0]?.windows?.[0]?.used} chats-claude=${a?.chats?.claude?.total} orca=${a?.orca?.status}/${a?.orca?.total} sessions=${a?.sessions?.length}`);
                log(`bar-ai ${indicator()?._barItems.ai.val.text}`);
                // aba IA: cards de agentes e de conversas, sem os processos
                const ind = indicator();
                ind?.menu.open();
                ind?._setTab('ai');
                log(`tab-ai agents=${ind?._cards.agents.actor.visible} chats=${ind?._cards.chats.actor.visible} ` +
                    `procs=${ind?._cards.procs.actor.visible}`);
            }],
            [56, () => shot('07-aba-ia')],
            // modo de edição
            [57, () => {
                indicator()?._setTab('procs');
                indicator()?._setEditing(true);
            }],
            [59, () => {
                log(`edit-bar ${indicator()?._editBar.visible}`);
                shot('07-personalizar');
            }],
            // esconde as portas e sobe os agentes pelo modo de edição; depois tema claro
            [60, () => {
                const ind = indicator();
                ind._toggleCard('ports');
                ind._moveCard('chats', -1);
                ind._setEditing(false);
                ind._setTab('net');
                ind._settings.set_string('theme', 'light');
            }],
            [63, () => {
                const ind = indicator();
                log(`layout ports-visible=${ind._cards.ports.actor.visible} ` +
                    `containers-visible=${ind._cards.containers.actor.visible} order=${ind._order().join(',')}`);
                log(`light ${ind.menu.box.has_style_class_name('pw-light')}`);
                shot('08-tema-claro');
            }],
            // busca de processo
            [64, () => {
                const ind = indicator();
                ind._setTab('procs');
                ind._settings.set_strv('cards-order', ['procs', 'system', 'agents', 'chats', 'ports', 'containers']);
                ind._settings.set_string('procs-sort', 'mem');
                ind._toggleSearch();
                ind._search.text = 'python';
            }],
            [68, () => {
                log(`search ${indicator()?._procsCount.text}`);
                shot('09-busca');
            }],
            // aviso de versão nova (o coletor checa aos 62 s) e o botão Atualizar
            [70, () => {
                const ind = indicator();
                ind._search.text = '';
                ind._toggleSearch();
                ind._settings.reset('cards-order');
                ind._settings.reset('cards-hidden');
                ind._settings.set_string('procs-sort', 'cpu');
                ind._settings.set_string('theme', 'auto');
                const u = ind._snap?.update;
                log(`update available=${u?.available} behind=${u?.behind} version=${u?.version} status=${u?.status}`);
                const src = Main.messageTray.getSources().find(s => s.title === 'Process Watcher');
                log(`notifications ${(src?.notifications ?? []).map(x => x.title).join(' | ')}`);
                ind.menu.open();
            }],
            [73, () => shot('10-atualizacao')],
            [74, () => indicator()._updateAction()],
            [76, () => pressReturn()],
            [82, () => {
                log(`update-after ${indicator()?._snap?.update?.status}`);
                indicator()?.menu.open();
            }],
            [84, () => log('done')],
        ];
        this._ids = steps.map(([t, fn]) => GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, t, () => {
            try {
                fn();
            } catch (e) {
                log(`step-error t=${t} ${e}`);
            }
            return GLib.SOURCE_REMOVE;
        }));
    }

    disable() {
        for (const id of this._ids ?? [])
            GLib.source_remove(id);
        this._ids = null;
    }
}
