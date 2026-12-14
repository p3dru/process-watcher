// Notificações com fonte própria ("Process Watcher"), compatível com GNOME 45 a 50.
import * as Config from 'resource:///org/gnome/shell/misc/config.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';

const SHELL_MAJOR = parseInt(Config.PACKAGE_VERSION.split('.')[0], 10);
const TITLE = 'Process Watcher';
const ICON = 'utilities-system-monitor-symbolic';

export class Notifier {
    constructor() {
        this._source = null;
    }

    _getSource() {
        if (this._source)
            return this._source;
        const source = SHELL_MAJOR >= 46
            ? new MessageTray.Source({title: TITLE, iconName: ICON})
            : new MessageTray.Source(TITLE, ICON);
        source.connect('destroy', () => {
            this._source = null;
        });
        Main.messageTray.add(source);
        this._source = source;
        return source;
    }

    notify(title, body, {urgent = false} = {}) {
        try {
            const source = this._getSource();
            if (SHELL_MAJOR >= 46) {
                const n = new MessageTray.Notification({source, title, body});
                if (urgent)
                    n.urgency = MessageTray.Urgency.HIGH;
                source.addNotification(n);
            } else {
                const n = new MessageTray.Notification(source, title, body);
                if (urgent)
                    n.setUrgency(MessageTray.Urgency.HIGH);
                source.showNotification(n);
            }
        } catch (e) {
            console.error(`[process-watcher] notificação falhou: ${e}`);
            Main.notify(title, body);
        }
    }

    destroy() {
        this._source?.destroy();
        this._source = null;
    }
}
