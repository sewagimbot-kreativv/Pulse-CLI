// ==========================================================================
// FIOS Arch Layout · MULTI-TF (konteks struktur per horizon)
// Mengambil /api/history untuk 4 horizon (1M/3M/6M/1Y) SAAT tab dibuka.
// Sengaja TIDAK menghitung EMA/BB/RSI di sini: indikator teknikal hanya
// dihitung di chart.js agar tidak ada duplikasi (Calculate Once, Consume
// Everywhere). Yang digambar di sini hanya garis harga + band high/low.
// ==========================================================================
(function () {
    'use strict';

    var HORIZONS = [
        { key: '1mo', label: '1M HORIZON' },
        { key: '3mo', label: '3M HORIZON' },
        { key: '6mo', label: '6M HORIZON' },
        { key: '1y', label: '1Y HORIZON' }
    ];

    var loadedFor = null;
    var busy = false;

    function byId(id) { return document.getElementById(id); }

    function drawSpark(candles) {
        var closes = candles.map(function (c) { return Number(c.close); }).filter(isFinite);
        if (closes.length < 2) return { svg: '', lo: null, hi: null, chg: null };

        var w = 340, h = 132, pad = 8;
        var lo = Math.min.apply(null, closes);
        var hi = Math.max.apply(null, closes);
        var span = (hi - lo) || 1;
        var step = (w - pad * 2) / (closes.length - 1);

        var pts = closes.map(function (v, i) {
            var x = pad + i * step;
            var y = h - pad - ((v - lo) / span) * (h - pad * 2);
            return x.toFixed(1) + ',' + y.toFixed(1);
        });
        var up = closes[closes.length - 1] >= closes[0];
        var color = up ? '#34D399' : '#F87171';

        var svg = '<svg class="arch-mtf-canvas" viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none">' +
            '<polyline fill="none" stroke="' + color + '" stroke-width="1.6" points="' + pts.join(' ') + '"></polyline>' +
            '</svg>';

        return { svg: svg, lo: lo, hi: hi, chg: ((closes[closes.length - 1] - closes[0]) / closes[0]) * 100 };
    }

    function buildPane(ticker, item, candles) {
        var d = drawSpark(candles || []);
        var chgTxt = (d.chg === null) ? '\u2014' : (d.chg >= 0 ? '+' : '') + d.chg.toFixed(2) + '%';
        var chgCls = (d.chg === null) ? 'arch-na' : (d.chg >= 0 ? 'v pos' : 'v neg');

        return '<div class="arch-mtf-cell">' +
            '<div class="arch-mtf-head"><span>' + ticker + ' \u00b7 ' + item.label + '</span>' +
            '<span class="' + (d.chg === null ? 'arch-na' : '') + '">' + chgTxt + '</span></div>' +
            (d.svg || '<div class="arch-mtf-note">Data horizon ini belum tersedia dari /api/history.</div>') +
            '<div class="arch-mtf-meta"><span>Low <b>' + (d.lo === null ? '\u2014' : Math.round(d.lo).toLocaleString('id-ID')) + '</b></span>' +
            '<span>High <b>' + (d.hi === null ? '\u2014' : Math.round(d.hi).toLocaleString('id-ID')) + '</b></span></div>' +
            '</div>';
    }

    function fetchHorizon(ticker, period) {
        return fetch('/api/history?ticker=' + encodeURIComponent(ticker) + '&period=' + encodeURIComponent(period))
            .then(function (r) { return r.json(); })
            .then(function (j) {
                var arr = (j && (j.candles || j.data || j.history)) || [];
                return Array.isArray(arr) ? arr : [];
            })
            .catch(function () { return []; });
    }

    function ensure(force) {
        var host = byId('arch-mtf');
        if (!host) return;
        var ticker = (window.activeSingleTicker || 'IHSG').toUpperCase();
        if (!force && loadedFor === ticker) return;
        if (busy) return;
        busy = true;

        host.innerHTML = '<div class="arch-mtf-note">Memuat konteks horizon untuk ' + ticker + '\u2026</div>';

        Promise.all(HORIZONS.map(function (h) { return fetchHorizon(ticker, h.key); }))
            .then(function (results) {
                host.innerHTML = '<div class="arch-mtf-grid">' +
                    HORIZONS.map(function (h, i) { return buildPane(ticker, h, results[i]); }).join('') +
                    '</div>' +
                    '<div class="arch-mtf-note" style="margin-top:8px;">Garis = harga penutupan per horizon. ' +
                    'Tanpa indikator: EMA/BB/RSI tetap dihitung sekali di chart.js (tab Terminal).</div>';
                loadedFor = ticker;
            })
            .catch(function () {
                host.innerHTML = '<div class="arch-mtf-note">Gagal memuat /api/history. Coba lagi saat server siap.</div>';
            })
            .then(function () { busy = false; });
    }

    function init() {
        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { loadedFor = null; })
                .observe(sym, { childList: true, subtree: true });
        }
    }

    window.PulseArchMtf = { ensure: ensure, init: init };
})();
