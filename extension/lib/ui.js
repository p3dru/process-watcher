// Pequenos construtores de widgets St usados pelo painel.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';

export function lbl(text, styleClass, width = 0, xAlign = Clutter.ActorAlign.START) {
    const l = new St.Label({text, style_class: styleClass, y_align: Clutter.ActorAlign.CENTER, x_align: xAlign});
    if (width) {
        l.set_style(`width: ${width}px;`);
        l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    } else {
        l.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    }
    return l;
}

export function dot(state) {
    return new St.Widget({style_class: `pw-dot ${state}`, y_align: Clutter.ActorAlign.CENTER});
}

export function spacer() {
    return new St.Widget({x_expand: true});
}

/** Botão só com ícone. onClick recebe o evento (para saber se o Shift estava apertado). */
export function iconButton(iconName, tooltip, onClick) {
    const b = new St.Button({
        style_class: 'pw-action',
        child: new St.Icon({icon_name: iconName, icon_size: 14}),
        accessible_name: tooltip,
        can_focus: true,
        y_align: Clutter.ActorAlign.CENTER,
    });
    b.connect('clicked', () => onClick(Clutter.get_current_event()));
    return b;
}

/** Botão de texto pequeno que pode ficar marcado (filtros, opções do modo de edição). */
export function chip(text, onClick, accessibleName = text) {
    const b = new St.Button({
        style_class: 'pw-chip',
        label: text,
        accessible_name: accessibleName,
        can_focus: true,
        y_align: Clutter.ActorAlign.CENTER,
    });
    b.connect('clicked', () => onClick());
    return b;
}

export function row(box, cells, styleClass = 'pw-row') {
    const r = new St.BoxLayout({style_class: styleClass});
    for (const c of cells)
        r.add_child(c);
    box.add_child(r);
    return r;
}

/** Shift ou botão do meio apertado no clique? */
export function shiftHeld(event) {
    if (!event)
        return false;
    return (event.get_state() & Clutter.ModifierType.SHIFT_MASK) !== 0;
}

/** Barrinha horizontal de 0 a 100%, verde/amarela/vermelha conforme o nível. */
export function meter(pct, levelClassFn, width = 44) {
    const track = new St.Widget({style_class: 'pw-meter', y_align: Clutter.ActorAlign.CENTER});
    track.set_style(`width: ${width}px;`);
    const fill = new St.Widget({style_class: `pw-meter-fill ${levelClassFn(pct)}`});
    fill.set_style(`width: ${Math.max(2, Math.round(Math.min(pct, 100) * width / 100))}px;`);
    track.add_child(fill);
    return track;
}
