// ==========================================================================
// FIOS Arch Layout · INDICATOR
// Grid 4x2 = 7 chip produksi (#ind-ema .. #ind-vpd) + 1 chip LEVELS.
// Chip produksi tetap memakai toggleIndicator()/syncIndicatorLegend() di
// chart.js (kelas .is-off). Chip LEVELS memicu plan-overlay.js.
// Tidak ada satu pun indikator yang dihitung di sini.
// ==========================================================================
(function () {
    'use strict';

    var levelsOn = false;

    function byId(id) { return document.getElementById(id); }

    // Chip kedelapan: overlay level eksekusi (Entry/SL/TP) di chart.
    function buildLevelsChip() {
        var grid = byId('arch-ind');
        if (!grid || byId('arch-chip-levels')) return;

        var chip = document.createElement('button');
        chip.type = 'button';
        chip.id = 'arch-chip-levels';
        chip.className = 'arch-chip-levels';
        chip.title = 'Tampilkan/sembunyikan garis level rencana (Entry/SL/TP) di chart';
        chip.innerHTML = '<span class="color-dot"></span><span>LEVELS</span>';
        chip.addEventListener('click', toggleLevels);
        grid.appendChild(chip);
    }

    function applyLevels(on) {
        levelsOn = !!on;
        var chip = byId('arch-chip-levels');
        if (chip) {
            chip.classList.toggle('is-on', levelsOn);
            chip.setAttribute('aria-pressed', levelsOn ? 'true' : 'false');
        }

        // Satu kontrak state untuk semua konsumen overlay (orchestrator, chart,
        // chart-mode). Chip ini tidak menggambar garis sendiri.
        if (typeof window.setPlanOverlayEnabled === 'function') {
            window.setPlanOverlayEnabled(levelsOn);
        }

        if (levelsOn) {
            var ticker = (window.activeSingleTicker || (byId('arch-q-ticker') && byId('arch-q-ticker').textContent) || 'IHSG');
            if (typeof window.getOrchestratorData === 'function' && typeof window.applyPlanOverlay === 'function') {
                window.getOrchestratorData(ticker).then(function (d) {
                    if (d && d.success) window.applyPlanOverlay(d);
                }).catch(function () { /* biarkan HUD produksi menampilkan status kosong */ });
            }
        }
    }

    function toggleLevels() { applyLevels(!levelsOn); }

    // Dipanggil setelah ticker berganti supaya garis level tidak tertinggal.
    function refresh() {
        if (typeof window.isPlanOverlayEnabled === 'function') {
            levelsOn = !!window.isPlanOverlayEnabled();
        }
        var chip = byId('arch-chip-levels');
        if (chip) {
            chip.classList.toggle('is-on', levelsOn);
            chip.setAttribute('aria-pressed', levelsOn ? 'true' : 'false');
        }
        if (levelsOn) applyLevels(true);
    }

    function init() {
        buildLevelsChip();
        if (typeof window.isPlanOverlayEnabled === 'function') {
            levelsOn = !!window.isPlanOverlayEnabled();
            if (levelsOn) applyLevels(true);
        }
    }

    window.PulseArchIndicator = { init: init, refresh: refresh, setLevels: applyLevels, isLevelsOn: function () { return levelsOn; } };
})();
