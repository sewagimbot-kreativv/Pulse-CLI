// ==========================================================================
// FIOS Arch Layout · TELEMETRI 6-KOLOM
// OBV Divergence (Tier-A) · VPD · Fase Dow · Asing · Smart Money · Provenance
//
// Sumber tunggal (nol fetch baru):
//   - getOrchestratorData(ticker) → dow.* (promise ter-cache di orchestrator.js)
//   - detectOBVDivergence() → fungsi chart.js (OBV lokal, Tier-A)
//   - volume_flow → payload orchestrator (VPD KANONIK; chart.js tidak diubah)
// Nilai yang tidak tersedia ditampilkan '—' (bukan angka karangan).
// Panel ini SELALU ditampilkan: tidak ada lagi toggle Flow yang mematikannya.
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
    // VPD mengikuti 4 state kanonik volume_flow.py — bukan duplikat chart.js.
    var VPD_STATE = {
        ABSORPTION: { text: 'DIVERGEN BULLISH', cls: 'pos' },
        EXHAUSTION: { text: 'DIVERGEN BEARISH', cls: 'neg' },
        CONFIRM:    { text: 'KONFIRMASI INFLOW', cls: 'accent' },
        NEUTRAL:    { text: 'NETRAL', cls: 'warn' }
    };

    var state = { ticker: null, lastData: null, vf: null };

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
                    (c.id === 'vpd' ? '<div class="arch-vpd-bar" id="arch-tel-vpd-bar"><i></i><b></b></div>' : '') +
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

    function fmtPct(v) {
        var n = Number(v) || 0;
        return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
    }

    // Spread D = slope harga - slope volume (sama-sama %/bar), 0-centered.
    function applySpread(d, p, v, cls) {
        var bar = byId('arch-tel-vpd-bar');
        if (!bar) return;
        var fill = bar.querySelector('b');
        if (!fill) return;
        var scale = 2 * Math.max(Math.abs(p || 0), Math.abs(v || 0), 0.5);
        var width = Math.min(Math.abs(d || 0) / scale, 1) * 50;
        fill.style.width = width.toFixed(2) + '%';
        fill.style.left = (d >= 0 ? 50 : 50 - width).toFixed(2) + '%';
        fill.className = cls || '';
    }

    // Satu-satunya sumber VPD di UI: volume_flow dari engine (Calculate Once).
    function renderVpd(vf) {
        var info = VPD_STATE[String((vf && vf.vpd_state) || '')] || null;
        if (!info) {
            set('vpd', '\u2014', 'Menunggu volume_flow dari engine', '');
            applySpread(0, 0, 0, '');
            return;
        }
        var p = Number(vf.p_pct) || 0;
        var v = Number(vf.v_pct) || 0;
        var d = p - v;
        var cp = (vf.close_pos === null || vf.close_pos === undefined)
            ? '\u2014' : Number(vf.close_pos).toFixed(2);
        set('vpd', info.text + ' · Δ' + fmtPct(d),
            'Harga ' + fmtPct(p) + '/bar · volume ' + fmtPct(v) + '/bar · close ' + cp,
            info.cls);
        applySpread(d, p, v, info.cls);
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

        // VPD sengaja TIDAK dihitung lokal: chart.js memakai rel-vol & bisa
        // membaca HA sintetis tanpa guardrail doktrin. Sinyal menunggu engine.
    }

    function renderOrchestrator(data) {
        state.lastData = data || null;
        state.vf = (data && data.volume_flow) || null;
        renderVpd(state.vf);
        var dow = (data && data.dow) || {};

        if (dow.phase) {
            var up = String(dow.phase).toUpperCase();
            var cls = up.indexOf('MARKDOWN') !== -1 ? 'neg'
                : (up.indexOf('MARKUP') !== -1 || up.indexOf('ACCUM') !== -1 ? 'accent' : '');
            set('dow', dow.phase + (dow.grade ? ' (' + dow.grade + ')' : ''),
                'Fase struktural Dow dari engine', cls);
        } else {
            set('dow', '\u2014', 'Fase Dow belum tersedia', '');
        }

        var brokerMissing = dow.data_availability && dow.data_availability !== 'FULL';
        var flowDesc = brokerMissing ? 'Data broker EOD belum tersedia' : null;

        var f = fmtFlow(dow.foreign_net);
        set('asing', f.text,
            flowDesc || 'Net flow investor asing · akumulasi 10 hari EOD', f.cls);

        // SMART MONEY = agregat institusi (big fund asing + institusi lokal
        // CC/NI/...). Dihitung sekali di backend; CC tidak lagi hilang.
        var inst = (dow.institutional_net !== undefined && dow.institutional_net !== null)
            ? dow.institutional_net : dow.smart_money_net;
        var s = fmtFlow(inst);
        set('smart', s.text,
            flowDesc || 'Institusi asing + lokal (CC, NI, …) · 10 hari EOD', s.cls);

        var sv = byId('arch-tel-smart-v');
        if (sv && dow.latest_eod) {
            var e = dow.latest_eod;
            sv.title = 'EOD ' + String(e.date || '').slice(0, 10)
                + ' · asing ' + fmtFlow(e.smart_money_net).text
                + ' · lokal ' + fmtFlow(e.local_inst_net).text
                + ' · agregat ' + fmtFlow(e.institutional_net).text;
        }

        // Provenance — kejujuran data (DECISIONS.md §0)
        if (dow.data_availability === 'FULL') {
            set('prov', 'Broker EOD (FULL)',
                (data && data.stale) ? 'Analisa terakhir (stale) — transaksi bursa terverifikasi'
                    : 'Transaksi bursa terverifikasi', 'pos');
        } else if (dow.data_availability) {
            set('prov', 'Price Action (Tier-A)', 'Broker belum tersedia — indikator Tier-A saja', 'warn');
        } else {
            set('prov', '\u2014', 'Provenance belum dilaporkan', '');
        }
    }

    function refresh(ticker) {
        var t = (ticker || window.activeSingleTicker || 'IHSG').toUpperCase();
        state.ticker = t;
        build();
        renderLocalDivergence();
        renderVpd(null); // jangan tampilkan state ticker lama saat fetch berjalan
        state.vf = null;

        if (typeof window.getOrchestratorData !== 'function') {
            renderVpd(null);
            return;
        }
        window.getOrchestratorData(t).then(function (d) {
            if (state.ticker !== t) return; // guard anti-race
            if (!d || d.success === false) {
                state.vf = null;
                renderVpd(null);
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
        refresh();
    }

    window.PulseArchTelemetry = { init: init, refresh: refresh };
})();
