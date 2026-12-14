// Diálogo de confirmação no estilo do GNOME Shell.
import Clutter from 'gi://Clutter';

import * as Dialog from 'resource:///org/gnome/shell/ui/dialog.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';

/**
 * Pergunta e devolve uma Promise com false (cancelou), true (confirmou) ou
 * 'extra' (escolheu o botão extra, como "Forçar" ao encerrar um processo).
 */
export function confirm({title, description, confirmLabel, extraLabel}) {
    return new Promise(resolve => {
        const dialog = new ModalDialog.ModalDialog({styleClass: 'pw-confirm'});
        dialog.contentLayout.add_child(new Dialog.MessageDialogContent({title, description}));
        let answered = false;
        const answer = value => {
            if (answered)
                return;
            answered = true;
            dialog.close();
            resolve(value);
        };
        const buttons = [{label: 'Cancelar', action: () => answer(false), key: Clutter.KEY_Escape}];
        if (extraLabel)
            buttons.push({label: extraLabel, action: () => answer('extra')});
        buttons.push({label: confirmLabel, action: () => answer(true), default: true});
        dialog.setButtons(buttons);
        dialog.connect('closed', () => answer(false));
        dialog.open();
    });
}
