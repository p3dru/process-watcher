// Gráfico do histórico recente de CPU e memória.
import St from 'gi://St';

import {COLORS} from './format.js';

export class Sparkline {
    constructor() {
        this.cpu = [];
        this.mem = [];
        this.capacity = 90;
        this.actor = new St.DrawingArea({style_class: 'pw-spark', x_expand: true});
        this.actor.connect('repaint', a => this._draw(a));
    }

    setCapacity(n) {
        this.capacity = Math.max(10, n);
        this._trim();
    }

    push(cpu, mem) {
        this.cpu.push(cpu);
        this.mem.push(mem);
        this._trim();
    }

    redraw() {
        if (this.actor.mapped)
            this.actor.queue_repaint();
    }

    _trim() {
        while (this.cpu.length > this.capacity) {
            this.cpu.shift();
            this.mem.shift();
        }
    }

    _draw(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        const pad = 2;
        const plotH = h - 2 * pad;
        // linhas de grade em 50% e 100%
        cr.setLineWidth(1);
        cr.setSourceRGBA(...COLORS.grid);
        for (const f of [0, 0.5]) {
            const y = Math.round(pad + plotH * f) + 0.5;
            cr.moveTo(0, y);
            cr.lineTo(w, y);
            cr.stroke();
        }
        const step = w / Math.max(1, this.capacity - 1);
        const x0 = w - step * (this.cpu.length - 1);
        const plot = (series, color, fill) => {
            if (series.length < 2)
                return;
            cr.moveTo(x0, pad + plotH * (1 - series[0] / 100));
            for (let i = 1; i < series.length; i++)
                cr.lineTo(x0 + i * step, pad + plotH * (1 - series[i] / 100));
            if (fill) {
                cr.lineTo(x0 + (series.length - 1) * step, h);
                cr.lineTo(x0, h);
                cr.closePath();
                cr.setSourceRGBA(...color, 0.14);
                cr.fill();
                return;
            }
            cr.setLineWidth(1.6);
            cr.setLineJoin(1); // ROUND
            cr.setSourceRGB(...color);
            cr.stroke();
        };
        plot(this.mem, COLORS.mem, true);
        plot(this.mem, COLORS.mem, false);
        plot(this.cpu, COLORS.cpu, true);
        plot(this.cpu, COLORS.cpu, false);
        cr.$dispose();
    }
}
