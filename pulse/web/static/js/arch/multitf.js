// ==========================================================================
// FIOS Arch Layout · MULTI-TF (konteks struktur per TIMEFRAME)
// Empat panel: 5m, 15m, 4h, 1wk. 1wk = candle mingguan (W1), bukan lookback
// 7 hari. Data diambil dari /api/history SAAT tab dibuka.
// Sengaja TIDAK menghitung EMA/BB/RSI/Kalman di sini: indikator teknikal hanya
// dihitung di chart.js agar tidak ada duplikasi (Calculate Once, Consume
// Everywhere). Yang digambar di sini hanya garis harga + rentang high/low.
// ==========================================================================
(function () {
    'use strict';

    var TIMEFRAMES = [
        { key: '5m', label: '5M · EKSEKUSI', range: '≈60 hari' },
        { key: '15m', label: '15M · OPERASIONAL', range: '≈60 hari' },
        { key: '4h', label: '4H · KONFIRMASI', range: '16×15m' },
        { key: '1wk', label: '1W · MINGGUAN', range: '≈1 tahun' }
    ];

    var loadedFor = null;
    var busy = false;
    var requestToken = 0;
    var activeController = null;

    function byId(id) { return document.getElementById(id); }

    function num(v) {
        var n = Number(v);
        return isFinite(n) ? n : null;
    }

    // 60 hari 5m bisa >1000 bar; cukup sampel merata untuk polyline.
    function downsample(values, limit) {
        if (!values.length || values.length <= limit) return values;
        var out = [];
        var last = values.length - 1;
        for (var i = 0; i < limit; i++) {
            out.push(values[Math.round(i * last / (limit - 1))]);
        }
        out[out.length - 1] = values[last];
        return out;
    }

    function drawSpark(candles) {
        var rows = (candles || []).map(function (c) {
            return { close: num(c && c.close), low: num(c && c.low), high: num(c && c.high) };
        }).filter(function (r) { return r.close !== null; });
        if (rows.length < 2) return { svg: '', lo: null, hi: null, chg: null };

        var closes = rows.map(function (r) { return r.close; });
        var lows = rows.map(function (r) { return r.low === null ? r.close : r.low; });
        var highs = rows.map(function (r) { return r.high === null ? r.close : r.high; });
        var lo = Math.min.apply(null, lows);
        var hi = Math.max.apply(null, highs);
        var span = (hi - lo) || 1;

        var plotted = downsample(closes, 160);
        var w = 340, h = 132, pad = 8;
        var step = (w - pad * 2) / (plotted.length - 1);
        var pts = plotted.map(function (v, i) {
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

    function metaBadges(meta) {
        var m = meta || {};
        var out = [];
        if (m.source_interval) {
            out.push('<span class="arch-mtf-badge">SUMBER ' + String(m.source_interval).toUpperCase() + '</span>');
        }
        if (m.degraded) out.push('<span class="arch-mtf-badge is-degraded">DEGRADED</span>');
        if (m.stale) out.push('<span class="arch-mtf-badge is-stale">STALE</span>');
        if (m.cached) out.push('<span class="arch-mtf-badge">CACHE</span>');
        if (m.error) out.push('<span class="arch-mtf-badge is-stale">ERROR</span>');
        return out.length ? '<div class="arch-mtf-badges">' + out.join('') + '</div>' : '';
    }

    function buildPane(ticker, item, result) {
        var res = result || {};
        var d = drawSpark(res.candles || []);
        var meta = res.meta || {};
        var chgTxt = (d.chg === null) ? '—' : (d.chg >= 0 ? '+' : '') + d.chg.toFixed(2) + '%';
        var chgCls = (d.chg === null) ? 'arch-na' : (d.chg >= 0 ? 'v pos' : 'v neg');

        return '<div class="arch-mtf-cell">' +
            '<div class="arch-mtf-head"><span>' + ticker + ' · ' + item.label + '</span>' +
            '<span class="' + chgCls + '">' + chgTxt + '</span></div>' +
            (d.svg || '<div class="arch-mtf-note">Data TF ini belum tersedia dari /api/history.</div>') +
            '<div class="arch-mtf-meta"><span>Low <b>' +
            (d.lo === null ? '—' : Math.round(d.lo).toLocaleString('id-ID')) + '</b></span>' +
            '<span>High <b>' +
            (d.hi === null ? '—' : Math.round(d.hi).toLocaleString('id-ID')) + '</b></span></div>' +
            '<div class="arch-mtf-range">' + item.range + '</div>' +
            metaBadges(meta) +
            '</div>';
    }

    function fetchFrame(ticker, period, signal) {
        return fetch(
            '/api/history?ticker=' + encodeURIComponent(ticker) + '&period=' + encodeURIComponent(period),
            signal ? { signal: signal } : undefined
        ).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (j) {
                var arr = (j && (j.candles || j.data || j.history)) || [];
                return {
                    candles: Array.isArray(arr) ? arr : [],
                    meta: {
                        source_interval: j && j.source_interval,
                        degraded: !!(j && j.degraded),
                        stale: !!(j && j.stale),
                        cached: !!(j && j.cached),
                        error: r.ok ? null : ((j && j.error) || 'HTTP ' + r.status)
                    }
                };
            });
        }).catch(function (e) {
            if (e && e.name === 'AbortError') throw e;
            return { candles: [], meta: { error: 'fetch gagal' } };
        });
    }

    function ensure(force) {
        var host = byId('arch-mtf');
        if (!host) return;
        var ticker = (window.activeSingleTicker || 'IHSG').toUpperCase();
        if (!force && loadedFor === ticker) return;
        if (busy && loadedFor === ticker) return;
        busy = true;

        var token = ++requestToken;
        if (activeController) {
            try { activeController.abort(); } catch (e) { /* noop */ }
        }
        activeController = (typeof AbortController === 'function') ? new AbortController() : null;
        var signal = activeController ? activeController.signal : null;

        host.innerHTML = '<div class="arch-mtf-note">Memuat konteks TF untuk ' + ticker + '…</div>';

        Promise.all(TIMEFRAMES.map(function (h) { return fetchFrame(ticker, h.key, signal); }))
            .then(function (results) {
                if (token !== requestToken) return;
                host.innerHTML = '<div class="arch-mtf-grid">' +
                    TIMEFRAMES.map(function (h, i) { return buildPane(ticker, h, results[i]); }).join('') +
                    '</div>' +
                    '<div class="arch-mtf-note" style="margin-top:8px;">' +
                    'Garis = harga penutupan per timeframe. 1W = candle mingguan (W1), bukan lookback 7 hari. ' +
                    'Tanpa indikator: EMA/BB/RSI tetap dihitung sekali di chart.js (tab Terminal).</div>';
                loadedFor = ticker;
            })
            .catch(function (e) {
                if (e && e.name === 'AbortError') return;
                if (token !== requestToken) return;
                host.innerHTML = '<div class="arch-mtf-note">Gagal memuat /api/history. Coba lagi saat server siap.</div>';
            })
            .then(function () {
                if (token === requestToken) {
                    busy = false;
                    activeController = null;
                }
            });
    }

    function init() {
        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { loadedFor = null; })
                .observe(sym, { childList: true, subtree: true });
        }
    }

    window.PulseArchMtf = { ensure: ensure, init: init, TIMEFRAMES: TIMEFRAMES };
})();
