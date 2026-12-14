// Acompanha o tema do sistema: claro/escuro e cor de destaque.
//
// - Claro ou escuro: chave color-scheme do GNOME (e o sufixo -dark do tema GTK,
//   que o Ubuntu usa).
// - Cor de destaque: chave accent-color (GNOME 47 em diante) ou, no Ubuntu 24.04
//   (GNOME 46), o nome do tema Yaru (Yaru-blue, Yaru-sage-dark, ...).
import Gio from 'gi://Gio';

// Cores de destaque do GNOME 47+ (libadwaita).
const ADW_ACCENTS = {
    blue: '#3584e4', teal: '#2190a4', green: '#3a944a', yellow: '#c88800', orange: '#ed5b00',
    red: '#e62d42', pink: '#d56199', purple: '#9141ac', slate: '#6f8396',
};

// Variantes do Yaru (Ubuntu). O Yaru sem sufixo é o laranja padrão.
const YARU_ACCENTS = {
    '': '#e95420', bark: '#787859', sage: '#657b69', olive: '#4b8501', viridian: '#03875b',
    prussiangreen: '#308280', blue: '#0073e5', purple: '#7764d8', magenta: '#b34cb3', red: '#da3450',
};

const FALLBACK = '#3584e4';

function hexToRgb(hex) {
    const n = parseInt(hex.slice(1), 16);
    return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
}

/** Engrenagem (4 cores renderizadas) mais próxima da cor de destaque. */
function cogFor([r, g, b]) {
    const max = Math.max(r, g, b), min = Math.min(r, g, b);
    if (max - min < 0.18)
        return 'light'; // cinza/ardósia
    let h;
    if (max === r)
        h = ((g - b) / (max - min) + 6) % 6;
    else if (max === g)
        h = (b - r) / (max - min) + 2;
    else
        h = (r - g) / (max - min) + 4;
    h *= 60;
    if (h < 65 || h >= 300)
        return 'orange'; // vermelho, laranja, amarelo, rosa
    if (h < 170)
        return 'green';
    return 'blue'; // azul, ciano, roxo
}

export class ThemeWatcher {
    /** onChange é chamado com o tema atual sempre que algo muda. */
    constructor(settings, onChange) {
        this._settings = settings;
        this._onChange = onChange;
        this._iface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        const keys = this._iface.settings_schema.list_keys();
        this._hasAccent = keys.includes('accent-color');
        this._ids = ['color-scheme', 'gtk-theme', ...this._hasAccent ? ['accent-color'] : []]
            .map(k => this._iface.connect(`changed::${k}`, () => this._emit()));
        this._ownIds = ['theme', 'use-accent', 'cog-color']
            .map(k => this._settings.connect(`changed::${k}`, () => this._emit()));
        this.current = this._read();
    }

    _read() {
        const gtk = this._iface.get_string('gtk-theme');
        const systemDark = this._iface.get_string('color-scheme') === 'prefer-dark' || /-dark$/i.test(gtk);
        const mode = this._settings.get_string('theme');
        const light = mode === 'auto' ? !systemDark : mode === 'light';

        let hex = null;
        let source = 'padrão';
        if (this._hasAccent) {
            hex = ADW_ACCENTS[this._iface.get_string('accent-color')];
            source = 'GNOME';
        }
        const yaru = /^Yaru(?:-([a-z]+?))?(?:-dark)?$/i.exec(gtk);
        if (!hex && yaru && (yaru[1] ?? '') in YARU_ACCENTS) {
            hex = YARU_ACCENTS[(yaru[1] ?? '').toLowerCase()];
            source = 'Yaru';
        }
        const accentRgb = hexToRgb(hex ?? FALLBACK);
        const useAccent = this._settings.get_boolean('use-accent');
        const cogSetting = this._settings.get_string('cog-color');
        return {
            light,
            systemDark,
            accent: useAccent ? accentRgb : null,
            accentRgb,
            accentSource: hex ? source : 'padrão',
            cog: cogSetting === 'auto' ? (useAccent ? cogFor(accentRgb) : (light ? 'blue' : 'light')) : cogSetting,
        };
    }

    _emit() {
        this.current = this._read();
        this._onChange(this.current);
    }

    destroy() {
        for (const id of this._ids)
            this._iface.disconnect(id);
        for (const id of this._ownIds)
            this._settings.disconnect(id);
        this._ids = this._ownIds = [];
        this._iface = null;
    }
}
