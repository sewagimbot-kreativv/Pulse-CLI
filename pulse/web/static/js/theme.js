// Pulse Theme Engine Module (4 Distinct Financial Themes)
// Neon Lime Dark | Dark Yellow Gold | Earthy Minimalism Soft UI | Slate (FIOS 2.0 Arch)

const THEME_CYCLE = ['neon', 'yellow', 'earthy', 'slate'];
const THEME_LABELS = {
    'neon': '⚡ Neon Lime',
    'yellow': '🟡 Dark Yellow',
    'earthy': '🌿 Earthy Soft UI',
    'slate': '▦ Slate Arch'
};

const LS_THEME = 'fios_theme';
const LS_THEME_EXPLICIT = 'fios_theme_explicit';

// Default tema mengikuti LAYOUT: Arch (FIOS 2.0) → Slate, Classic → Neon.
const LAYOUT_DEFAULT_THEME = { arch: 'slate', classic: 'neon' };

function currentLayoutName() {
    return document.documentElement.getAttribute('data-layout') === 'arch' ? 'arch' : 'classic';
}

function defaultThemeForLayout() {
    return LAYOUT_DEFAULT_THEME[currentLayoutName()] || 'neon';
}

// Pilihan pengguna hanya dianggap eksplisit bila dibuat lewat tombol tema /
// dropdown drawer (ditandai LS_THEME_EXPLICIT). Nilai yang hanya hasil default
// otomatis TIDAK dianggap pilihan, sehingga default per-layout tetap berlaku.
function isThemeExplicit() {
    try { return localStorage.getItem(LS_THEME_EXPLICIT) === '1'; } catch (e) { return false; }
}

function getSavedTheme() {
    try {
        const urlParams = new URLSearchParams(window.location.search);
        const paramTheme = urlParams.get('theme');
        if (paramTheme && THEME_CYCLE.includes(paramTheme)) {
            return paramTheme;
        }
        if (isThemeExplicit()) {
            const saved = localStorage.getItem(LS_THEME);
            if (saved && THEME_CYCLE.includes(saved)) return saved;
        }
    } catch (e) {
        console.warn('LocalStorage error reading theme:', e);
    }
    return defaultThemeForLayout();
}

// Penerap tema INTERNAL. Dipanggil dengan (nama, isExplicit).
// Nama sengaja berbeda dari window.applyTheme agar penimpaan ekspor publik
// di bawah tidak menciptakan rekursi (applyTheme → applyTheme → ...).
function applyThemeInternal(themeName, isExplicit) {
    if (!THEME_CYCLE.includes(themeName)) {
        themeName = defaultThemeForLayout();
    }

    document.documentElement.setAttribute('data-theme', themeName);

    try {
        localStorage.setItem(LS_THEME, themeName);
        if (isExplicit) localStorage.setItem(LS_THEME_EXPLICIT, '1');
    } catch (e) {
        console.warn('LocalStorage error saving theme:', e);
    }

    // Update Theme Toggle Buttons in DOM
    const sidebarThemeLabel = document.getElementById('sidebar-theme-label');
    if (sidebarThemeLabel) {
        sidebarThemeLabel.innerText = THEME_LABELS[themeName] || themeName;
    }

    const drawerThemeSelect = document.getElementById('drawer-theme-select');
    if (drawerThemeSelect) {
        drawerThemeSelect.value = themeName;
    }

    // Notify TradingView Chart module
    if (typeof window.syncChartTheme === 'function') {
        window.syncChartTheme(themeName);
    }

    // Notify Broker Flow canvas module
    if (typeof window.syncBrokerTheme === 'function') {
        window.syncBrokerTheme(themeName);
    }

    // Dispatch Custom Event for other modules
    window.dispatchEvent(new CustomEvent('fiosThemeChanged', { detail: { theme: themeName } }));
}

function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'neon';
    const nextIndex = (THEME_CYCLE.indexOf(current) + 1) % THEME_CYCLE.length;
    const nextTheme = THEME_CYCLE[nextIndex];
    applyThemeInternal(nextTheme, true); // aksi pengguna → pilihan eksplisit

    if (typeof showToast === 'function') {
        showToast(`🎨 Tema: ${THEME_LABELS[nextTheme]}`);
    }
}

// Auto-initialize theme on script execution.
// Tidak bertanda eksplisit: bila pengguna belum pernah memilih tema, tema
// mengikuti layout aktif (Arch → Slate, Classic → Neon).
(function initTheme() {
    applyThemeInternal(getSavedTheme());
})();

window.PulseTheme = {
    // Dipakai dropdown drawer & tombol tema → selalu pilihan EKSPLISIT.
    apply: function (themeName) { return applyThemeInternal(themeName, true); },
    toggle: toggleTheme,
    get: () => document.documentElement.getAttribute('data-theme') || 'neon',
    defaultForLayout: defaultThemeForLayout,
    isExplicit: isThemeExplicit,
    clearExplicit: function () {
        try { localStorage.removeItem(LS_THEME_EXPLICIT); } catch (e) { /* noop */ }
    }
};
window.toggleTheme = toggleTheme;
window.applyTheme = function (themeName) { return applyThemeInternal(themeName, true); };
window.getSavedTheme = getSavedTheme;
