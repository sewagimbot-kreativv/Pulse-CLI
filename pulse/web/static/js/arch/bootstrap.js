// ==========================================================================
// FIOS Arch Layout · BOOTSTRAP
// Orkestrator urutan init. Dimuat SEBELUM theme.js/chart.js supaya:
//   1. shell + relokasi node selesai lebih dulu → chart.js menemukan
//      #chart-container / #ticker-input / .tf-btn pada posisi baru;
//   2. modul panel diinisialisasi setelah window.load (chart & orchestrator
//      produksi sudah hidup).
// Pada layout classic, script ini tidak melakukan apa pun.
// ==========================================================================
(function () {
    'use strict';

    var ready = false;

    function initModules() {
        if (ready) return;
        ready = true;

        // Urutan tidak kritikal (semua idempotent), dipilih agar yang terlihat
        // lebih dulu siap lebih awal.
        if (window.PulseArchBar) window.PulseArchBar.init();
        if (window.PulseArchIndicator) window.PulseArchIndicator.init();
        if (window.PulseArchTelemetry) window.PulseArchTelemetry.init();
        if (window.PulseArchDecision) window.PulseArchDecision.init();
        if (window.PulseArchWatchlist) window.PulseArchWatchlist.init();
        if (window.PulseArchHud) window.PulseArchHud.init();
        if (window.PulseArchMtf) window.PulseArchMtf.init();
        if (window.PulseArchModalWatch) window.PulseArchModalWatch.init();
        if (window.PulseArchHotkeys) window.PulseArchHotkeys.init();
        // Verdict Screener: di-mount di #arch-screener-slot (di bawah matrix).
        if (window.PulseVerdictScreener) window.PulseVerdictScreener.init();
    }

    function boot() {
        if (!window.PulseLayout || !window.PulseLayout.isArch()) return;
        if (!window.PulseArchShell || !window.PulseArchAdapter) {
            console.error('[FIOS arch] shell/adapter tidak termuat — layout arch dibatalkan.');
            return;
        }

        // 1) Kerangka + relokasi node produksi (WAJIB sinkron, sebelum script
        //    produksi dievaluasi).
        window.PulseArchShell.build();
        var summary = window.PulseArchAdapter.run();
        if (!summary || !summary.header || !summary.chart) {
            console.error('[FIOS arch] relokasi tidak lengkap:', summary);
        }

        // 2) Modul panel menunggu window.load.
        if (document.readyState === 'complete') initModules();
        else window.addEventListener('load', initModules);

        // 3) Sinkronisasi label ticker pada quick-pill.
        window.addEventListener('load', function () {
            var sym = document.getElementById('symbol-display');
            if (sym && window.PulseArchBar) window.PulseArchBar.syncQuickTicker(sym.textContent);
        });
    }

    boot();

    window.PulseArch = { boot: boot, initModules: initModules, isReady: function () { return ready; } };
})();
