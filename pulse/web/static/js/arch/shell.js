// ==========================================================================
// FIOS Arch Layout — 2/13 · SHELL
// Membangun kerangka 3-zona (command bar / rail / main / dock / footer).
// HANYA menyediakan wadah kosong; isi teknis diisi oleh ADAPTER (relokasi
// node produksi) dan modul panel. Tidak ada markup duplikat.
// ==========================================================================
(function () {
    'use strict';

    // Ganti Emiten & ANALITIK sekarang berupa tombol klik di .arch-quick
    // (dipindah ke footer oleh adapter.js), jadi petunjuknya tidak diulang.
    var FOOT_KEYS = [
        '<kbd class="arch-kbd">[&#8593;/&#8595;]</kbd> Watchlist',
        '<kbd class="arch-kbd">[1-9]</kbd> Timeframe',
        '<kbd class="arch-kbd">[H]</kbd> Heikin Ashi',
        '<kbd class="arch-kbd">[L]</kbd> Level Plan',
        '<kbd class="arch-kbd">[W]</kbd> Watchlist',
        '<kbd class="arch-kbd">[P]</kbd> Decision',
        '<kbd class="arch-kbd">[&#8984;K]</kbd> Perintah'
    ];

    var BAR_LEFT = '' +
        '<span class="arch-badge">FIOS</span>' +
        '<span class="arch-bar-title">INTERACTIVE TERMINAL</span>';

    // View switch dipindah ke footer rail Watchlist (dua grup dengan pemisah).
    var RAIL_TABS = '' +
        '<div class="arch-tabs" role="tablist" id="arch-tabs">' +
        '<button type="button" class="arch-tab is-active" data-arch-view="terminal" role="tab">TERMINAL</button>' +
        '<button type="button" class="arch-tab" data-arch-view="multitf" role="tab">MULTI-TF</button>' +
        '</div>';

    var BAR_RIGHT = '' +
        '<button type="button" class="arch-btn" data-arch-toggle="rail" title="Sembunyikan/tampilkan watchlist">WATCHLIST <kbd>W</kbd></button>' +
        '<button type="button" class="arch-btn" data-arch-toggle="dock" title="Sembunyikan/tampilkan panel keputusan">DECISION <kbd>P</kbd></button>' +
        '<button type="button" class="arch-btn" id="arch-screener-btn" title="Buka preset &amp; hasil screener (tekan lagi untuk kembali)">SCREENER <kbd>S</kbd></button>' +
        '<button type="button" class="arch-btn" id="arch-command-btn" title="Palet perintah (Ctrl/Cmd+K)">PERINTAH</button>' +
        '<button type="button" class="arch-btn" id="arch-theme-btn" title="Rotasi tema">TEMA</button>' +
        '<button type="button" class="arch-btn" id="arch-classic-btn" title="Kembali ke layout klasik">CLASSIC</button>';

    function barHTML() {
        return '<header class="arch-bar" id="arch-bar">' +
            '<div class="arch-bar-left">' + BAR_LEFT + '</div>' +
            '<div class="arch-bar-center">' +
            '<div class="arch-tf arch-search" id="arch-search-slot"></div>' +
            '<div class="arch-tf" id="arch-tf-slot"></div>' +
            '</div>' +
            '<div class="arch-bar-right">' +
            BAR_RIGHT +
            '</div>' +
            '</header>';
    }

    function bodyHTML() {
        return '<div class="arch-body">' +
            '<aside class="arch-rail" id="arch-rail">' +
            '<div class="arch-ph">' +
            '<span>WATCHLIST <span class="arch-wl-count" id="arch-wl-count">0</span></span>' +
            '<span class="arch-ph-tools">' +
            '<button type="button" id="arch-wl-add" title="Tambah emiten ke watchlist">\uFF0B</button>' +
            '<button type="button" id="arch-wl-reset" title="Kembalikan ke daftar dari server">\u21BA</button>' +
            '</span>' +
            '</div>' +
            '<div class="arch-wl-add-row" id="arch-wl-add-row" hidden>' +
            '<input id="arch-wl-input" type="text" maxlength="4" autocomplete="off" spellcheck="false"' +
            ' placeholder="KODE" aria-label="Kode emiten 4 huruf" />' +
            '<button type="button" id="arch-wl-save" title="Simpan ke watchlist">\uFF0B</button>' +
            '</div>' +
            '<div class="arch-rail-list" id="arch-rail-list"></div>' +
            '<div class="arch-rail-menu" id="arch-rail-menu">' +
            '<div class="arch-rail-menu-group" data-group="view">' + RAIL_TABS + '</div>' +
            '<div class="arch-rail-menu-group" data-group="tools" id="arch-actions-slot"></div>' +
            '</div>' +
            '</aside>' +
            '<main class="arch-main">' +
            '<section class="arch-view is-active" id="arch-view-terminal">' +
            '<div class="arch-header-row">' +
            '<div class="arch-asset" id="arch-asset"></div>' +
            '<div class="arch-display" id="arch-display">' +
            '<div class="arch-quick-toggles">' +
            '<button type="button" class="arch-quick-toggle is-on" id="arch-vol-toggle" aria-pressed="true">VOL <strong>ON</strong></button>' +
            '<button type="button" class="arch-quick-toggle is-on" id="arch-grid-toggle" aria-pressed="true">GRID</button>' +
            '</div>' +
            '</div>' +
            '</div>' +
            '<div class="arch-ind" id="arch-ind"></div>' +
            '<div class="arch-hud" id="arch-hud">' +
            '<div class="arch-hud-vals" id="arch-hud-vals"></div>' +
            '<div class="arch-hud-mode" id="arch-hud-mode"></div>' +
            '</div>' +
            '<div class="arch-chartwrap" id="arch-chartwrap"></div>' +
            // Telemetri 6-kolom ditempatkan di BAWAH chart: chart mendapat ruang
            // vertikal maksimal, sementara konteks alur dana tetap sejajar di bawah.
            '<div class="arch-tel" id="arch-tel"></div>' +
            '</section>' +
            '<section class="arch-view" id="arch-view-multitf">' +
            '<div class="arch-sc-head">' +
            '<div><div class="arch-sc-title">KONTEKS STRUKTUR PER TIMEFRAME</div>' +
            '<div class="arch-sc-sub">5m &rarr; 15m &rarr; 4H &rarr; 1W (candle mingguan, bukan lookback 7 hari). ' +
            'Harga + garis Kalman &amp; skala waktu per TF. Hijau = di atas Kalman, merah = di bawah; deret dari /api/history.</div></div>' +
            '</div>' +
            '<div id="arch-mtf"></div>' +
            '</section>' +
            '</main>' +
            // Dock kanan = SATU slot aktif: decision (default) bergantian dengan
            // screener. Chart di main tidak pernah diganti / ditutup.
            '<aside class="arch-dock" id="arch-dock">' +
            '<div class="arch-dock-slot arch-dock-decision" id="arch-decision-slot"></div>' +
            '<div class="arch-dock-slot arch-dock-screener" id="arch-screener-slot">' +
            '<div class="arch-sc-head arch-dock-sc-head">' +
            '<div><div class="arch-sc-title">SCREENER MATRIX</div>' +
            '<div class="arch-sc-sub">Preset &amp; hasil produksi. Radar Scalper memakai universe terpilih; ' +
            'bila kosong, coba &#9889; Scalper Momentum.</div></div>' +
            '</div>' +
            '</div>' +
            '</aside>' +
            '</div>';
    }

    function footHTML() {
        return '<footer class="arch-foot" id="arch-foot">' +
            '<div class="arch-foot-keys">' + FOOT_KEYS.join('') + '</div>' +
            '<div class="arch-foot-feed"><span class="arch-dot"></span>' +
            '<span>IDX EOD / INTRADAY FEED &#183; TOKEN HARIAN WAJIB DIPERBARUI</span></div>' +
            '</footer>';
    }

    function reservoirHTML() {
        return '<div class="arch-res-head">' +
            '<div><div class="arch-res-title">PANEL ANALITIK KLASIK</div>' +
            '<div class="arch-res-sub">Bento FIOS, Bandarmology, analisa naratif, dan AI Command Center tetap aktif.</div></div>' +
            '<button type="button" class="arch-res-close" id="arch-res-close">TUTUP [ESC]</button>' +
            '</div>' +
            '<div class="arch-res-body" id="arch-res-body"></div>';
    }

    function quickHTML() {
        return '<div class="arch-quick" id="arch-quick">' +
            '<button type="button" class="arch-q-step" data-arch-cycle="-1" title="Emiten sebelumnya">&#8249;</button>' +
            '<button type="button" class="arch-q-open" id="arch-q-open" title="Cari / ganti emiten">' +
            '<span class="arch-q-ticker" id="arch-q-ticker">IHSG</span><span>&#183;</span>' +
            '<span>Ganti Emiten</span><kbd class="arch-kbd">/</kbd>' +
            '</button>' +
            '<button type="button" class="arch-q-step" data-arch-cycle="1" title="Emiten berikutnya">&#8250;</button>' +
            // ANALITIK dipindah ke sini (semula di command bar, sejajar TEMA):
            // panel klasik + AI Command Center lebih terjangkau di dekat
            // interaksi utama (ganti emiten) daripada di deretan utilitas bar.
            '<span class="arch-q-sep" aria-hidden="true"></span>' +
            '<button type="button" class="arch-q-open arch-q-act" id="arch-q-analytics" title="Panel analitik klasik &amp; AI Command Center">' +
            '<span>ANALITIK</span><kbd class="arch-kbd">A</kbd>' +
            '</button>' +
            '</div>';
    }

    function build() {
        var root = document.getElementById('arch-root');
        if (root) return root;

        root = document.createElement('div');
        root.className = 'arch-root';
        root.id = 'arch-root';
        root.innerHTML = barHTML() + bodyHTML() + footHTML() + quickHTML();
        document.body.appendChild(root);

        var overlays = document.createElement('div');
        overlays.className = 'arch-overlays';
        overlays.id = 'arch-overlays';
        document.body.appendChild(overlays);

        var reservoir = document.createElement('div');
        reservoir.className = 'arch-reservoir';
        reservoir.id = 'arch-reservoir';
        reservoir.innerHTML = reservoirHTML();
        document.body.appendChild(reservoir);

        return root;
    }

    window.PulseArchShell = {
        build: build,
        mount: function (id) { return document.getElementById(id); }
    };
})();
