// Pulse Theme Engine Module (3 Distinct Financial Themes)
// Neon Lime Dark | Dark Yellow Gold | Earthy Minimalism Soft UI

const THEME_CYCLE = ['neon', 'yellow', 'earthy'];
const THEME_LABELS = {
    'neon': '⚡ Neon Lime',
    'yellow': '🟡 Dark Yellow',
    'earthy': '🌿 Earthy Soft UI'
};

function getSavedTheme() {
    try {
        const urlParams = new URLSearchParams(window.location.search);
        const paramTheme = urlParams.get('theme');
        if (paramTheme && THEME_CYCLE.includes(paramTheme)) {
            return paramTheme;
        }
        const saved = localStorage.getItem('fios_theme');
        if (saved && THEME_CYCLE.includes(saved)) {
            return saved;
        }
    } catch (e) {
        console.warn('LocalStorage error reading theme:', e);
    }
    return 'neon'; // Default: Neon Lime Dark
}

function applyTheme(themeName) {
    if (!THEME_CYCLE.includes(themeName)) {
        themeName = 'neon';
    }

    document.documentElement.setAttribute('data-theme', themeName);

    try {
        localStorage.setItem('fios_theme', themeName);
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
    applyTheme(nextTheme);

    if (typeof showToast === 'function') {
        showToast(`🎨 Tema: ${THEME_LABELS[nextTheme]}`);
    }
}

// Auto-initialize theme on script execution
(function initTheme() {
    const initialTheme = getSavedTheme();
    applyTheme(initialTheme);
})();

window.PulseTheme = {
    apply: applyTheme,
    toggle: toggleTheme,
    get: () => document.documentElement.getAttribute('data-theme') || 'neon'
};
window.toggleTheme = toggleTheme;
window.applyTheme = applyTheme;
window.getSavedTheme = getSavedTheme;
