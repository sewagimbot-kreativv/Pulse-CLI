// ==========================================================================
// FIOS Arch Layout · TELEMETRI 6-KOLOM
// OBV Divergence (Tier-A) · VPD · Fase Dow · Asing · Smart Money · Provenance
//
// Sumber tunggal (nol fetch baru):
//   - getOrchestratorData(ticker) → dow.* (promise ter-cache di orchestrator.js)
//   - detectOBVDivergence() / detectVPDivergence() → fungsi chart.js
// Nilai yang tidak tersedia ditampilkan '—' (bukan angka karangan).
// ==========================================================================
(function () {
    'use strict';

    var CELLS = [
        { id: 'obv', k: 'OBV DIVERGENCE (TIER-A)' },
        { id: 'vpd', k: 'VPD (VOLUME×PRICE)' },
        { id: 'dow', k: 'FASE DOW' },
        { id: 'asing', k: 'ASING' },
        { id: 'smart', k: 'SMART MONEY' },
        { id: 'prov', k: 'PROVENANCE' }
    ];

    var OBV_LABEL = {
        bullish: 'Bullish (akumulasi tersembunyi)',
        bearish: 'Bearish (distribusi)',
        none: 'Tidak ada divergence'
    };
    var VPD_LABEL = {
        bullish: 'Bullish (harga turun, volume naik)',
        bearish: 'Bearish (harga naik, volume turun)',
        confirm: 'Konfirmasi (harga & volume searah)',
        none: 'Tidak ada sinyal'
    };

    var state = { ticker: null, lastData: null, flowEnabled: true };

    function byId(id) { return document.getElementById(id); }

    function build() {
        var host = byId('arch-tel');
        if (!host || byId('arch-tel-grid')) return;
        host.innerHTML = '<div class="arch-tel-grid" id="arch-tel-grid">' +
            CELLS.map(function (c) {
                return '<div class="arch-tel-cell">' +
                    '<div class="arch-tel-k">' + c.k + '</div>' +
                    '<div class="arch-tel-v mono" id="arch-tel-' + c.id + '-v">\u2014</div>' +
                    '<div class="arch-tel-d" id="arch-tel-' + c.id + '-d">menunggu data</div>' +
                    '</div>';
            }).join('') + '</div>';
    }

    function set(id, value, desc, cls) {
        var v = byId('arch-tel-' + id + '-v');
        var d = byId('arch-tel-' + id + '-d');
        if (v) {
            v.textContent = value;
            v.className = 'arch-tel-v mono' + (cls ? ' ' + cls : '');
        }
        if (d) d.textContent = desc;
    }

    function fmtFlow(v) {
        if (v === null || v === undefined || !isFinite(v)) return { text: '\u2014', cls: '' };
        var abs = Math.abs(v) >= 1e9 ? (Math.abs(v) / 1e9).toFixed(1) + 'B' : (Math.abs(v) / 1e6).toFixed(1) + 'M';
        return {
            text: (v >= 0 ? 'Net Buy Rp ' : 'Net Sell Rp ') + abs,
            cls: v >= 0 ? 'pos' : 'neg'
        };
    }

    function renderLocalDivergence() {
        var raw = window.lastFetchedCandles || [];
        if (!raw.length) return;
        var src = (typeof window.getIndicatorCandles === 'function') ? window.getIndicatorCandles(raw) : raw;

        if (typeof window.detectOBVDivergence === 'function') {
            var obv = window.detectOBVDivergence(src);
            set('obv', OBV_LABEL[obv] || obv,
                'Volume vs harga dibandingkan langsung (Tier-A)',
                obv === 'bullish' ? 'pos' : (obv === 'bearish' ? 'neg' : ''));
        }

        if (typeof window.detectVPDivergence === 'function') {
            var vpd = window.detectVPDivergence(src);
            set('vpd', VPD_LABEL[vpd.signal] || vpd.signal || '\u2014',
                vpd.detail || 'Konflik tren harga vs volume (pivot-based)',
                vpd.signal === 'bullish' ? 'pos' : (vpd.signal === 'bearish' ? 'neg' : ''));
        }
    }

    function renderOrchestrator(data) {
        state.lastData = data || null;
        var dow = (data && data.dow) || {};

        if (!state.flowEnabled) {
            ['dow', 'asing', 'smart', 'prov'].forEach(function (id) {
                set(id, '\u2014', 'Flow dinonaktifkan (chip Flow OFF)', '');
            });
            return;
        }

        if (dow.phase) {
            var up = String(dow.phase).toUpperCase();
            var cls = up.indexOf('MARKDOWN') !== -1 ? 'neg'
                : (up.indexOf('MARKUP') !== -1 || up.indexOf('ACCUM') !== -1 ? 'accent' : '');
            set('dow', dow.phase + (dow.grade ? ' (' + dow.grade + ')' : ''),
                'Fase struktural Dow dari engine', cls);
        } else {
            set('dow', '\u2014', 'Fase Dow belum tersedia', '');
        }

        var f = fmtFlow(dow.foreign_net);
        set('asing', f.text, 'Net flow investor asing sesi berjalan', f.cls);

        var s = fmtFlow(dow.smart_money_net);
        set('smart', s.text, 'Agregat broker institusi besar', s.cls);

        // Provenance — kejujuran data (DECISIONS.md §0)
        if (dow.data_availability === 'FULL') {
            set('prov', 'Broker EOD (FULL)', 'Transaksi bursa terverifikasi', 'pos');
        } else if (dow.data_availability) {
            set('prov', 'Price Action (Tier-A)', 'Broker belum tersedia — indikator Tier-A saja', 'warn');
        } else {
            set('prov', '\u2014', 'Provenance belum dilaporkan', '');
        }
    }

    function setFlowEnabled(on) {
        state.flowEnabled = !!on;
        var grid = byId('arch-tel-grid');
        if (grid) grid.classList.toggle('flow-off', !state.flowEnabled);
        // Tampilkan status OFF segera, walau payload orchestrator belum tiba.
        // Saat data tiba, refresh() akan memanggil renderOrchestrator lagi.
        renderOrchestrator(state.lastData || {});
    }

    function refresh(ticker) {
        var t = (ticker || window.activeSingleTicker || 'IHSG').toUpperCase();
        state.ticker = t;
        build();
        renderLocalDivergence();

        if (typeof window.getOrchestratorData !== 'function') return;
        window.getOrchestratorData(t).then(function (d) {
            if (state.ticker !== t) return; // guard anti-race
            if (!d || d.success === false) {
                if (!state.flowEnabled) {
                    ['dow', 'asing', 'smart', 'prov'].forEach(function (id) {
                        set(id, '\u2014', 'Flow dinonaktifkan (chip Flow OFF)', '');
                    });
                    return;
                }
                set('asing', '\u2014', 'Orchestrator belum merespons', '');
                set('smart', '\u2014', 'Orchestrator belum merespons', '');
                set('prov', '\u2014', 'Tanpa payload orchestrator', '');
                return;
            }
            renderOrchestrator(d);
        }).catch(function () { /* pertahankan nilai terakhir */ });
    }

    function init() {
        build();
        // Identitas header ditulis produksi (chart.js renderChartIdentity) saat
        // ticker berganti → MutationObserver sebagai pemicu, tanpa polling.
        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { refresh(sym.textContent); })
                .observe(sym, { childList: true, characterData: true, subtree: true });
        }
        var flowOn = !window.activeIndicators || window.activeIndicators.flow !== false;
        setFlowEnabled(flowOn);
        refresh();
    }

    window.PulseArchTelemetry = { init: init, refresh: refresh, setFlowEnabled: setFlowEnabled };
})();
