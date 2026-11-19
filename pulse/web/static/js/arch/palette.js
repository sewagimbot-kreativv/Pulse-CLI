// ==========================================================================
// FIOS Arch Layout · PALETTE (peta semantik, bukan UI baru)
// Layout arch TIDAK membuat palet kedua. Dua kebutuhan berbeda dipetakan ke
// aset produksi yang sudah ada:
//
//   1. Ganti EMITEN   → #ticker-input + dropdown saran cepat produksi
//                       (orchestrator.js: focus handler + selectQuickStock).
//   2. Perintah /perintah → #cmd-palette-modal via toggleCommandPalette()
//                       (commands.js) — pintasan ⌘K/Ctrl+K tetap milik produksi.
//
// Filter BUY/WAIT/AVOID pada script luar TIDAK diduplikasi karena di produksi
// sudah ada preset & Screener Funnel (screener.js) dengan data terverifikasi.
// ==========================================================================
(function () {
    'use strict';

    function byId(id) { return document.getElementById(id); }

    function openEmiten() {
        var input = byId('ticker-input');
        if (!input) return false;
        input.focus();               // memicu focus handler produksi (dropdown terbuka)
        try { input.select(); } catch (e) { /* noop */ }
        return true;
    }

    function openCommands() {
        if (typeof window.toggleCommandPalette === 'function') {
            window.toggleCommandPalette(true);
            return true;
        }
        return false;
    }

    function isCommandsOpen() {
        var m = byId('cmd-palette-modal');
        return !!(m && m.style.display === 'flex');
    }

    function closeAll() {
        if (typeof window.toggleCommandPalette === 'function' && isCommandsOpen()) {
            window.toggleCommandPalette(false);
        }
        if (window.PulseArchBar) window.PulseArchBar.openReservoir(false);
        var dd = byId('stock-picker-dropdown');
        if (dd) dd.style.display = 'none';
        return true;
    }

    window.PulseArchPalette = {
        openEmiten: openEmiten,
        openCommands: openCommands,
        isCommandsOpen: isCommandsOpen,
        closeAll: closeAll
    };
})();
