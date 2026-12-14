// Anel de progresso (CPU, memória, temperatura/carga) desenhado com Cairo.
import GLib from 'gi://GLib';
import St from 'gi://St';

import {COLORS, levelColor} from './format.js';

export class Ring {
    constructor(caption) {
        this.caption = caption;
        this.value = 0;
        this.target = 0;
        this.text = '—';
        this.detail = '';
        this._anim = 0;
        this.actor = new St.DrawingArea({style_class: 'pw-ring', x_expand: true});
        this.actor.connect('repaint', a => this._draw(a));
    }

    set(v, text, detail, caption) {
        if (caption)
            this.caption = caption;
        this.text = text;
        this.detail = detail;
        this.target = Math.max(0, Math.min(v ?? 0, 100));
        if (!this.actor.mapped) {
            this.value = this.target;
            this.actor.queue_repaint();
            return;
        }
        if (!this._anim) {
            this._anim = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 40, () => {
                const d = this.target - this.value;
                if (Math.abs(d) < 0.5) {
                    this.value = this.target;
                    this.actor.queue_repaint();
                    this._anim = 0;
                    return GLib.SOURCE_REMOVE;
                }
                this.value += d * 0.45;
                this.actor.queue_repaint();
                return GLib.SOURCE_CONTINUE;
            });
        }
    }

    destroy() {
        if (this._anim) {
            GLib.source_remove(this._anim);
            this._anim = 0;
        }
    }

    _draw(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        const s = Math.min(w / 104, h / 98);
        cr.translate((w - 104 * s) / 2, 0);
        cr.scale(s, s);
        const cx = 52, cy = 41, r = 35;
        const start = -Math.PI / 2;

        cr.setLineWidth(6.5);
        cr.setLineCap(1); // ROUND
        cr.setSourceRGBA(...COLORS.track);
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.stroke();
        if (this.value > 0.3) {
            cr.setSourceRGB(...levelColor(this.value));
            cr.arc(cx, cy, r, start, start + 2 * Math.PI * this.value / 100);
            cr.stroke();
        }

        const center = (text, y) => {
            const ext = cr.textExtents(text);
            cr.moveTo(cx - ext.width / 2 - (ext.xBearing ?? 0), y);
            cr.showText(text);
        };
        cr.selectFontFace('Sans', 0, 1);
        cr.setFontSize(17);
        cr.setSourceRGB(...COLORS.text);
        center(this.text, cy + 3);
        cr.selectFontFace('Sans', 0, 0);
        cr.setFontSize(9);
        cr.setSourceRGB(...COLORS.muted);
        center(this.caption, cy + 16);
        if (this.detail) {
            cr.setFontSize(9.5);
            center(this.detail, cy + r + 17);
        }
        cr.$dispose();
    }
}
