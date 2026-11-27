// ==========================================================================
// FIOS Arch Layout — 3/13 · ADAPTER (Relocation Adapter)
// Doktrin: node teknis produksi DIPINDAH, bukan di-duplikasi. Dengan ini
// chart.js / chart-mode.js / commands.js / settings.js / broker.js tetap
// bekerja tanpa satu pun perubahan pada file produksi.
//
// Urutan eksekusi wajib: registry → shell → adapter → modul panel,
// dan seluruhnya BERJALAN SEBELUM theme.js/chart.js dievaluasi.
// ==========================================================================
(function () {
    'use strict';

    function q(sel) { return document.querySelector(sel); }
    function byId(id) { return document.getElementById(id); }

    function move(node, target) {
        if (!node || !target) return false;
        target.appendChild(node);
        return true;
    }

    // Pindahkan seluruh anak langsung `src` ke `target` (urutan tetap).
    function moveChildren(src, target) {
        if (!src || !target) return 0;
        var n = 0;
        while (src.firstElementChild) {
            target.appendChild(src.firstElementChild);
            n++;
        }
        return n;
    }

    function run() {
        var controls = byId('chart-controls');
        var grid = q('.dashboard-grid');

        // ---- 1. Command bar: ambil 3 sub-blok omnibar klasik ----
        move(q('.omnibar-search-wrapper'), byId('arch-search-slot'));
        move(q('.omnibar-timeframes'), byId('arch-tf-slot'));
        move(q('.omnibar-actions'), byId('arch-actions-slot'));

        // ---- 2. Asset header + kontrol tampilan ----
        move(q('.chart-header'), byId('arch-asset'));

        // Baris "Tampilan" (swatch candle + Tipe + Sumber) tetap dipertahankan
        // karena chart-mode.js menulis statusnya ke elemen-elemen ini.
        var rows = controls ? controls.querySelectorAll('.chart-controls-row') : [];
        var captions = controls ? controls.querySelectorAll(':scope > .legend-caption') : [];
        // Caption dulu supaya ikut terbaca di sebelah kiri kontrolnya.
        move(captions[0], byId('arch-display'));
        move(rows[0], byId('arch-display'));

        // Baris indikator (7 chip #ind-*) → grid 4x2 arsitektural.
        move(rows[1], byId('arch-ind'));
        // Caption "Indikator" duplikatif di grid — disembunyikan, bukan dihapus.
        if (captions[1]) captions[1].classList.add('arch-caption-hidden');

        // ---- 3. Zona chart ----
        var chartwrap = byId('arch-chartwrap');
        move(q('.chart-container-wrapper'), chartwrap);
        move(byId('loading-overlay'), chartwrap);
        move(byId('error-overlay'), chartwrap);
        // Quick pill (Ganti Emiten / ANALITIK) adalah kontrol navigasi, bukan
        // elemen chart. Taruh di footer supaya tidak menutupi rail VPD/volume.
        move(byId('arch-quick'), byId('arch-foot'));

        // ---- 4. Overlay layer: node fixed agar palette/toast/drawer tetap hidup ----
        var ov = byId('arch-overlays');
        ['toast', 'floating-scroll-nav', 'drag-drop-overlay', 'settings-backdrop',
         'settings-drawer', 'cmd-palette-modal'].forEach(function (id) {
            move(byId(id), ov);
        });
        document.querySelectorAll('.scalper-radar-backdrop, .scalper-radar-modal').forEach(function (el) {
            ov.appendChild(el);
        });

        // ---- 5/6. Dock kanan = SATU slot aktif, bergantian ----
        // Screener tidak membuka halaman baru: kartu produksinya dipindah ke
        // slot screener di dalam dock yang sama dengan AI Command Center.
        // Panel keputusan (sinyal/level/sizing) TIDAK dihapus: decision.js
        // memindahkannya ke blok "Rencana" di panel ANALITIK (#arch-plan).
        move(byId('ai-assistant-card'), byId('arch-decision-slot'));
        move(byId('screener-matrix-card'), byId('arch-screener-slot'));

        // ---- 7. Reservoir: analitik klasik yang tetap hidup ----
        // Hanya kartu BERISI yang dipindahkan. Sisa `#m3-omnibar` (brand saja)
        // dan shell `.chart-card` (isinya sudah direlokasi) sengaja DIBIARKAN di
        // dalam wrapper klasik yang tersembunyi — dahulu keduanya ikut terbawa
        // sehingga muncul dua kotak kosong di panel ANALITIK.
        // Baris tag pasar juga dilewati karena memang disembunyikan di layout arch.
        var resBody = byId('arch-res-body');
        var SKIP = ['.market-tags-row', '.chart-card'];
        Array.prototype.slice.call(grid.children).forEach(function (el) {
            var skip = SKIP.some(function (sel) {
                return el.matches && el.matches(sel);
            });
            // Wadah split yang kini kosong (tabel screener → tab SCREENER,
            // AI Command Center → dock kanan) dibuang agar tidak tampil sebagai
            // kotak kosong di panel ANALITIK.
            if (!skip && el.children.length === 0) skip = true;
            if (!skip) resBody.appendChild(el);
        });

        return {
            header: !!q('.chart-header'),
            indicators: document.querySelectorAll('#arch-ind .legend-item').length,
            chart: !!byId('chart-container')
        };
    }

    window.PulseArchAdapter = { run: run, move: move, moveChildren: moveChildren };
})();
