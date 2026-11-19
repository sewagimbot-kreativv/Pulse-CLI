// ==========================================================================
// FIOS Arch Layout · BAR — command bar, tab view, toggle panel, aksi.
// Semua aksi MENERUSKAN ke fungsi produksi (toggleTheme / toggleCommandPalette /
// selectQuickStock), tidak ada logika baru.
// ==========================================================================
(function () {
    'use strict';

    function byId(id) { return document.getElementById(id); }

    // --------------------------------------------------------------- TAB ---
    function showView(name) {
        ['terminal', 'multitf', 'screener'].forEach(function (v) {
            var sec = byId('arch-view-' + v);
            if (sec) sec.classList.toggle('is-active', v === name);
        });
        document.querySelectorAll('#arch-tabs .arch-tab').forEach(function (tab) {
            tab.classList.toggle('is-active', tab.getAttribute('data-arch-view') === name);
        });
        if (name === 'multitf' && window.PulseArchMtf) window.PulseArchMtf.ensure();
        if (name === 'screener' && window.PulseArchWatchlist) window.PulseArchWatchlist.refresh();
        // Chart di section tersembunyi berukuran 0 — paksa ukur ulang saat kembali.
        if (name === 'terminal' && window.chart && typeof chart.resize === 'function') {
            setTimeout(function () {
                var wrap = byId('arch-chartwrap');
                if (wrap) chart.resize(wrap.clientWidth, wrap.clientHeight);
            }, 30);
        }
        return name;
    }

    // ------------------------------------------------------------ TOGGLE ---
    function togglePanel(which) {
        var el = byId(which === 'rail' ? 'arch-rail' : 'arch-dock');
        if (!el) return;
        el.classList.toggle('is-collapsed');
        var on = !el.classList.contains('is-collapsed');
        var btn = document.querySelector('[data-arch-toggle="' + which + '"]');
        if (btn) btn.classList.toggle('is-on', on);
    }

    // --------------------------------------------------------- RESERVOIR ---
    function openReservoir(open) {
        var res = byId('arch-reservoir');
        if (!res) return;
        res.classList.toggle('is-open', open !== false);
    }

    // Fokus kolom emiten produksi (#ticker-input).
    function focusTicker() {
        var input = byId('ticker-input');
        if (input) input.focus();
    }

    // ------------------------------------------------------ QUICK PILL -----
    function railTickers() {
        return Array.prototype.map.call(
            document.querySelectorAll('#arch-rail-list .arch-rail-item'),
            function (b) { return b.getAttribute('data-ticker'); }
        ).filter(Boolean);
    }

    function cycleTicker(dir) {
        var list = railTickers();
        if (!list.length) return;
        var curEl = byId('arch-q-ticker');
        var idx = list.indexOf((curEl ? curEl.textContent : '').toUpperCase());
        var next = list[(idx + dir + list.length) % list.length];
        if (typeof window.selectQuickStock === 'function') window.selectQuickStock(next);
    }

    function syncQuickTicker(ticker) {
        var el = byId('arch-q-ticker');
        if (el) el.textContent = (ticker || '--').toUpperCase();
    }

    // --------------------------------------------------------------- INIT ---
    function init() {
        document.querySelectorAll('#arch-tabs .arch-tab').forEach(function (tab) {
            tab.addEventListener('click', function () { showView(tab.getAttribute('data-arch-view')); });
        });

        document.querySelectorAll('[data-arch-toggle]').forEach(function (btn) {
            btn.classList.add('is-on');
            btn.addEventListener('click', function () { togglePanel(btn.getAttribute('data-arch-toggle')); });
        });

        var themeBtn = byId('arch-theme-btn');
        if (themeBtn) themeBtn.addEventListener('click', function () {
            if (typeof window.toggleTheme === 'function') window.toggleTheme();
        });

        var classicBtn = byId('arch-classic-btn');
        if (classicBtn) classicBtn.addEventListener('click', function () {
            if (window.PulseLayout) window.PulseLayout.switchTo('classic');
        });

        // ANALITIK kini berada di floating pill (bersebelahan Ganti Emiten).
        var analyticsBtn = byId('arch-q-analytics');
        if (analyticsBtn) analyticsBtn.addEventListener('click', function () { openReservoir(true); });

        var resClose = byId('arch-res-close');
        if (resClose) resClose.addEventListener('click', function () { openReservoir(false); });

        var tickerBtn = byId('arch-ticker-btn');
        if (tickerBtn) tickerBtn.addEventListener('click', focusTicker);

        var cmdBtn = byId('arch-command-btn');
        if (cmdBtn) cmdBtn.addEventListener('click', function () {
            if (typeof window.toggleCommandPalette === 'function') window.toggleCommandPalette(true);
        });

        var qOpen = byId('arch-q-open');
        if (qOpen) qOpen.addEventListener('click', focusTicker);

        document.querySelectorAll('[data-arch-cycle]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                cycleTicker(Number(btn.getAttribute('data-arch-cycle')) || 1);
            });
        });

        // Sumber kebenaran ticker aktif adalah #symbol-display yang ditulis
        // produksi (chart.js renderChartIdentity). Quick-pill ikut berubah
        // setiap kali ticker berganti — bukan hanya sekali saat load.
        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { syncQuickTicker(sym.textContent); })
                .observe(sym, { childList: true, characterData: true, subtree: true });
        }
    }

    window.PulseArchBar = {
        init: init,
        showView: showView,
        togglePanel: togglePanel,
        openReservoir: openReservoir,
        focusTicker: focusTicker,
        cycleTicker: cycleTicker,
        syncQuickTicker: syncQuickTicker,
        railTickers: railTickers
    };
})();
