// Diálogo de confirmação no estilo do GNOME Shell.
import Clutter from 'gi://Clutter';

import * as Dialog from 'resource:///org/gnome/shell/ui/dialog.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';

export function confirm({title, description, confirmLabel}) {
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
        dialog.setButtons([
            {label: 'Cancelar', action: () => answer(false), key: Clutter.KEY_Escape},
            {label: confirmLabel, action: () => answer(true), default: true},
        ]);
        dialog.connect('closed', () => answer(false));
        dialog.open();
    });
}
