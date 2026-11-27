// ==========================================================================
// FIOS Arch Layout · BAR — command bar, tab view, toggle panel, aksi.
// Semua aksi MENERUSKAN ke fungsi produksi (toggleTheme / toggleCommandPalette /
// selectQuickStock), tidak ada logika baru.
// ==========================================================================
(function () {
    'use strict';

    function byId(id) { return document.getElementById(id); }

    // Ukur chart dari #chart-container, BUKAN #arch-chartwrap: chartwrap juga
    // memuat rail VPD 64px. Resize ke tinggi chartwrap membuat canvas chart
    // meluber 64px dan menutupi histogram rail saat dock berganti mode.
    function remeasureChart() {
        if (!window.chart || typeof chart.resize !== 'function') return;
        var host = byId('chart-container');
        if (!host || !host.clientWidth || !host.clientHeight) return;
        chart.resize(host.clientWidth, host.clientHeight);
    }

    // --------------------------------------------------------------- TAB ---
    function showView(name) {
        ['terminal', 'multitf'].forEach(function (v) {
            var sec = byId('arch-view-' + v);
            if (sec) sec.classList.toggle('is-active', v === name);
        });
        document.querySelectorAll('#arch-tabs .arch-tab').forEach(function (tab) {
            tab.classList.toggle('is-active', tab.getAttribute('data-arch-view') === name);
        });
        // Dock tetap bersebelahan dengan chart. Mode screener/decision hanya
        // mengganti ISI dock, bukan view — tidak ada arch-view-screener lagi.
        if (name === 'multitf' && window.PulseArchMtf) window.PulseArchMtf.ensure();
        // Chart di section tersembunyi berukuran 0 — paksa ukur ulang saat kembali.
        if (name === 'terminal') setTimeout(remeasureChart, 30);
        return name;
    }

    // Dock kanan bergantian: decision (default) <-> screener. Chart tidak
    // pernah berpindah halaman; lebar dock juga tidak diubah.
    function setDockMode(mode) {
        var dock = byId('arch-dock');
        if (!dock) return mode;
        var screener = mode === 'screener';
        dock.classList.toggle('is-screener', screener);
        dock.classList.remove('is-collapsed');
        var dBtn = document.querySelector('[data-arch-toggle="dock"]');
        if (dBtn) dBtn.classList.add('is-on');
        var sBtn = byId('arch-screener-btn');
        if (sBtn) {
            sBtn.classList.toggle('is-on', screener);
            sBtn.setAttribute('aria-pressed', screener ? 'true' : 'false');
        }
        if (screener) {
            // Tabel sudah dimuat orchestrator.js saat init; ini hanya pengaman.
            if (typeof window.loadScreenerMatrix === 'function') window.loadScreenerMatrix(false, true);
            if (window.PulseArchWatchlist) window.PulseArchWatchlist.refresh();
        }
        setTimeout(remeasureChart, 30);
        return screener ? 'screener' : 'decision';
    }

    function isScreenerOn() {
        var dock = byId('arch-dock');
        return !!(dock && dock.classList.contains('is-screener'));
    }

    function toggleScreener() {
        setDockMode(isScreenerOn() ? 'decision' : 'screener');
        showView('terminal'); // pastikan chart tetap di samping dock
    }

    // ------------------------------------------------------------ TOGGLE ---
    function togglePanel(which) {
        var el = byId(which === 'rail' ? 'arch-rail' : 'arch-dock');
        if (!el) return;
        // DECISION / hotkey P saat screener aktif mengembalikan panel decision,
        // bukan sekadar menyembunyikan dock.
        if (which === 'dock' && isScreenerOn()) {
            setDockMode('decision');
            return;
        }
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

    // -------------------------------------------------------- VOL / GRID ---
    function toggleVolume() {
        var btn = byId('arch-vol-toggle');
        if (!btn) return;
        var on = !btn.classList.contains('is-on');
        btn.classList.toggle('is-on', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        btn.innerHTML = on ? 'VOL <strong>ON</strong>' : 'VOL <strong>OFF</strong>';
        if (window.volumeSeries && typeof window.volumeSeries.applyOptions === 'function') {
            window.volumeSeries.applyOptions({ visible: on });
        }
        return on;
    }

    function toggleGrid() {
        var btn = byId('arch-grid-toggle');
        if (!btn) return;
        var on = !btn.classList.contains('is-on');
        btn.classList.toggle('is-on', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        if (window.chart && typeof window.chart.applyOptions === 'function') {
            window.chart.applyOptions({
                grid: { vertLines: { visible: on }, horzLines: { visible: on } }
            });
        }
        return on;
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

        var screenerBtn = byId('arch-screener-btn');
        if (screenerBtn) screenerBtn.addEventListener('click', toggleScreener);

        var cmdBtn = byId('arch-command-btn');
        if (cmdBtn) cmdBtn.addEventListener('click', function () {
            if (typeof window.toggleCommandPalette === 'function') window.toggleCommandPalette(true);
        });

        var volBtn = byId('arch-vol-toggle');
        if (volBtn) volBtn.addEventListener('click', toggleVolume);
        var gridBtn = byId('arch-grid-toggle');
        if (gridBtn) gridBtn.addEventListener('click', toggleGrid);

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
        setDockMode: setDockMode,
        isScreenerOn: isScreenerOn,
        toggleScreener: toggleScreener,
        togglePanel: togglePanel,
        openReservoir: openReservoir,
        focusTicker: focusTicker,
        cycleTicker: cycleTicker,
        syncQuickTicker: syncQuickTicker,
        railTickers: railTickers
    };
})();
