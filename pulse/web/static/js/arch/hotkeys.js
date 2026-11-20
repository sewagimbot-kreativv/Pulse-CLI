// ==========================================================================
// FIOS Arch Layout · HOTKEYS
// Semua pintasan MENERUSKAN ke aksi produksi. ⌘K/Ctrl+K sengaja TIDAK
// ditangani di sini karena sudah milik commands.js.
// ==========================================================================
(function () {
    'use strict';

    var TF_KEYS = { '1': 0, '2': 1, '3': 2, '4': 3, '5': 4, '6': 5, '7': 6, '8': 7, '9': 8 };

    function isTyping(target) {
        if (!target) return false;
        var tag = (target.tagName || '').toUpperCase();
        return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable === true;
    }

    function clickTimeframe(index) {
        var btns = document.querySelectorAll('#arch-tf-slot .tf-btn');
        if (btns[index]) btns[index].click();
    }

    function onKeydown(e) {
        // Biarkan browser & produksi menangani pintasan dengan modifier.
        if (e.ctrlKey || e.metaKey || e.altKey) return;

        var typing = isTyping(document.activeElement);

        if (e.key === 'Escape') {
            if (window.PulseArchPalette) window.PulseArchPalette.closeAll();
            if (typing && document.activeElement.blur) document.activeElement.blur();
            return;
        }

        if (typing) return;
        if (window.PulseArchPalette && window.PulseArchPalette.isCommandsOpen()) return;

        var k = e.key;

        if (k === '/') {
            e.preventDefault();
            if (window.PulseArchPalette) window.PulseArchPalette.openEmiten();
            return;
        }

        if (TF_KEYS[k] !== undefined) {
            e.preventDefault();
            clickTimeframe(TF_KEYS[k]);
            return;
        }

        if (k === 'ArrowDown' || k === 'ArrowUp') {
            e.preventDefault();
            if (window.PulseArchBar) window.PulseArchBar.cycleTicker(k === 'ArrowDown' ? 1 : -1);
            return;
        }

        var lower = k.toLowerCase();

        if (lower === 'w') {
            e.preventDefault();
            if (window.PulseArchBar) window.PulseArchBar.togglePanel('rail');
            return;
        }

        if (lower === 'p') {
            e.preventDefault();
            if (window.PulseArchBar) window.PulseArchBar.togglePanel('dock');
            return;
        }

        if (lower === 'h') {
            e.preventDefault();
            if (typeof window.getChartMode === 'function' && typeof window.setChartMode === 'function') {
                window.setChartMode(window.getChartMode() === 'heikin_ashi' ? 'candlestick' : 'heikin_ashi');
            }
            return;
        }

        if (lower === 'l') {
            e.preventDefault();
            if (window.PulseArchIndicator) window.PulseArchIndicator.setLevels(!window.PulseArchIndicator.isLevelsOn());
            return;
        }

        if (lower === 's') {
            e.preventDefault();
            if (window.PulseArchBar && typeof window.PulseArchBar.toggleScreener === 'function') {
                window.PulseArchBar.toggleScreener();
            }
            return;
        }

        if (lower === 'a') {
            e.preventDefault();
            if (window.PulseArchBar) window.PulseArchBar.openReservoir(true);
        }
    }

    function init() { document.addEventListener('keydown', onKeydown, false); }

    window.PulseArchHotkeys = { init: init };
})();
