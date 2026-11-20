// ==========================================================================
// FIOS Arch Layout · MULTI-TF (konteks struktur per TIMEFRAME)
// Empat panel: 5m, 15m, 4h, 1wk. 1wk = candle mingguan (W1), bukan lookback
// 7 hari. Data diambil dari /api/history SAAT tab dibuka.
// Garis Kalman + skala waktu ditampilkan per panel. Deret Kalman BERASAL dari
// payload /api/history (dihitung sekali di backend via KalmanFilter1D) — panel
// ini tidak menghitung indikator, hanya menggambar (Calculate Once, Consume
// Everywhere).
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
    // Indeks yang SAMA dipakai harga & Kalman supaya keduanya tetap sejajar.
    function sampleIndexes(length, limit) {
        var out = [];
        if (length <= 0) return out;
        if (length <= limit) {
            for (var i = 0; i < length; i++) out.push(i);
            return out;
        }
        var last = length - 1;
        for (var j = 0; j < limit; j++) out.push(Math.round(j * last / (limit - 1)));
        out[out.length - 1] = last;
        return out;
    }

    // time intraday = epoch detik (Asia/Jakarta), time mingguan = YYYY-MM-DD.
    function fmtStamp(raw, intraday) {
        if (raw === null || raw === undefined) return '\u2014';
        try {
            var d, opt;
            if (intraday && /^\d+$/.test(String(raw))) {
                d = new Date(Number(raw) * 1000);
                opt = { timeZone: 'Asia/Jakarta', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false };
            } else if (/^\d{4}-\d{2}-\d{2}$/.test(String(raw))) {
                d = new Date(String(raw) + 'T00:00:00Z');
                opt = { timeZone: 'UTC', day: '2-digit', month: 'short', year: '2-digit' };
            } else {
                d = new Date(String(raw));
                opt = { timeZone: 'Asia/Jakarta', day: '2-digit', month: 'short', year: '2-digit' };
            }
            if (!isNaN(d.getTime())) return new Intl.DateTimeFormat('id-ID', opt).format(d).replace(/\./g, '');
        } catch (e) { /* fallback: string mentah */ }
        return String(raw);
    }

    function trendOf(rows, kRows) {
        if (!rows.length || !kRows.length) return { label: 'NETRAL', cls: '' };
        var kLast = num(kRows[kRows.length - 1].value);
        if (kLast === null) return { label: 'NETRAL', cls: '' };
        var tail = kRows.slice(-Math.min(6, kRows.length)).map(function (r) { return num(r.value); })
            .filter(function (v) { return v !== null; });
        var slope = tail.length > 1 ? tail[tail.length - 1] - tail[0] : 0;
        var above = rows[rows.length - 1].close >= kLast;
        if (above && slope > 0) return { label: 'BULLISH', cls: 'is-bull' };
        if (!above && slope < 0) return { label: 'BEARISH', cls: 'is-bear' };
        return { label: 'NETRAL', cls: '' };
    }

    function drawSpark(candles, kalman) {
        var rows = (candles || []).map(function (c) {
            return { close: num(c && c.close), low: num(c && c.low), high: num(c && c.high), time: c && c.time };
        }).filter(function (r) { return r.close !== null; });
        if (rows.length < 2) return { svg: '', lo: null, hi: null, chg: null, bars: 0 };

        var kRows = (kalman || []).map(function (k) {
            return { time: k && k.time, value: num(k && k.value) };
        }).filter(function (k) { return k.value !== null; });
        var kByTime = {};
        kRows.forEach(function (k) { kByTime[String(k.time)] = k.value; });
        function kalmanAt(i) {
            var v = kByTime[String(rows[i].time)];
            return v !== undefined ? v : (kRows[i] ? kRows[i].value : null);
        }

        var closes = rows.map(function (r) { return r.close; });
        var lows = rows.map(function (r) { return r.low === null ? r.close : r.low; });
        var highs = rows.map(function (r) { return r.high === null ? r.close : r.high; });
        var kValues = kRows.map(function (k) { return k.value; });
        var lo = Math.min.apply(null, lows.concat(kValues));
        var hi = Math.max.apply(null, highs.concat(kValues));
        var span = (hi - lo) || 1;

        var idxs = sampleIndexes(rows.length, 160);
        var w = 340, h = 132, pad = 8;
        var step = (w - pad * 2) / (idxs.length - 1);
        var xOf = function (i) { return pad + i * step; };
        var yOf = function (v) { return h - pad - ((v - lo) / span) * (h - pad * 2); };

        // Harga dipecah per segmen: hijau saat close DI ATAS Kalman, merah di bawah.
        // Dengan ini area bullish/bearish terbaca sepanjang sumbu waktu, bukan
        // hanya dari warna satu garis utuh.
        var segs = [], run = [], runUp = null, prev = null;
        idxs.forEach(function (idx, pi) {
            var kv = kalmanAt(idx);
            var up = kv === null
                ? (pi === 0 || closes[idxs[pi - 1]] <= closes[idx])
                : closes[idx] >= kv;
            var point = xOf(pi).toFixed(1) + ',' + yOf(closes[idx]).toFixed(1);
            if (runUp === null) {
                runUp = up;
            } else if (up !== runUp) {
                // Segmen baru HARUS dimulai dari titik terakhir segmen lama.
                // Tanpa titik overlap ini, ruas tempat warna berganti hilang
                // dan garis harga tampak putus-putus (kalman tetap utuh karena
                // ia satu polyline tanpa pemecahan).
                segs.push({ up: runUp, pts: run });
                run = prev ? [prev] : [];
                runUp = up;
            }
            run.push(point);
            prev = point;
        });
        if (run.length) segs.push({ up: runUp, pts: run });
        var priceSvg = segs.map(function (s) {
            return '<polyline class="arch-mtf-price ' + (s.up ? 'is-bull' : 'is-bear') + '" fill="none" stroke="' +
                (s.up ? '#34D399' : '#F87171') + '" stroke-width="1.6" points="' + s.pts.join(' ') + '"></polyline>';
        }).join('');

        var kPts = [];
        idxs.forEach(function (idx, pi) {
            var v = kalmanAt(idx);
            if (v === null) return;
            kPts.push(xOf(pi).toFixed(1) + ',' + yOf(v).toFixed(1));
        });
        var hasKalman = kPts.length > 1;
        var kalmanSvg = hasKalman
            ? '<polyline class="arch-mtf-kalman" fill="none" stroke="#8B5CF6" stroke-width="1.8" stroke-dasharray="3 2" points="' + kPts.join(' ') + '"></polyline>'
            : '';
        var svg = '<svg class="arch-mtf-canvas" viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none">' +
            priceSvg + kalmanSvg + '</svg>';

        return {
            svg: svg, lo: lo, hi: hi, hasKalman: hasKalman, bars: rows.length,
            chg: ((closes[closes.length - 1] - closes[0]) / closes[0]) * 100,
            firstTime: rows[0].time,
            midTime: rows[Math.floor((rows.length - 1) / 2)].time,
            lastTime: rows[rows.length - 1].time,
            trend: trendOf(rows, kRows)
        };
    }

    function metaBadges(meta, trend, hasKalman) {
        var m = meta || {};
        var out = [];
        if (trend && trend.label) {
            out.push('<span class="arch-mtf-badge arch-mtf-trend ' + (trend.cls || '') + '">' + trend.label + '</span>');
        }
        if (hasKalman) out.push('<span class="arch-mtf-badge arch-mtf-kal-legend">KALMAN</span>');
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
        var d = drawSpark(res.candles || [], res.kalman || []);
        var meta = res.meta || {};
        var intraday = ['5m', '15m', '4h'].indexOf(item.key) !== -1;
        var axis = d.svg
            ? '<div class="arch-mtf-axis"><span>' + fmtStamp(d.firstTime, intraday) + '</span>' +
              '<span>' + fmtStamp(d.midTime, intraday) + '</span>' +
              '<span>' + fmtStamp(d.lastTime, intraday) + '</span></div>'
            : '';
        var range = d.bars
            ? item.range + ' · ' + d.bars + ' bar · ' + fmtStamp(d.firstTime, intraday) + ' → ' + fmtStamp(d.lastTime, intraday)
            : item.range;

        var chgTxt = (d.chg === null) ? '—' : (d.chg >= 0 ? '+' : '') + d.chg.toFixed(2) + '%';
        var chgCls = (d.chg === null) ? 'arch-na' : (d.chg >= 0 ? 'v pos' : 'v neg');

        return '<div class="arch-mtf-cell">' +
            '<div class="arch-mtf-head"><span>' + ticker + ' · ' + item.label + '</span>' +
            '<span class="' + chgCls + '">' + chgTxt + '</span></div>' +
            (d.svg || '<div class="arch-mtf-note">Data TF ini belum tersedia dari /api/history.</div>') +
            axis +
            '<div class="arch-mtf-meta"><span>Low <b>' +
            (d.lo === null ? '—' : Math.round(d.lo).toLocaleString('id-ID')) + '</b></span>' +
            '<span>High <b>' +
            (d.hi === null ? '—' : Math.round(d.hi).toLocaleString('id-ID')) + '</b></span></div>' +
            '<div class="arch-mtf-range">' + range + '</div>' +
            metaBadges(meta, d.trend, d.hasKalman) +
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
                    kalman: (j && Array.isArray(j.kalman)) ? j.kalman : [],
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
            return { candles: [], kalman: [], meta: { error: 'fetch gagal' } };
        });
    }

    // Skeleton per panel: grid terlihat sejak awal, tiap sel diisi mandiri
    // saat fetch-nya selesai (progressive) — tidak semua-orang-tunggu-satu.
    function paneSkeleton(item) {
        return '<div class="arch-mtf-cell" id="arch-mtf-pane-' + item.key + '">' +
            '<div class="arch-mtf-head"><span>' + item.label + '</span>' +
            '<span class="arch-na">\u2014</span></div>' +
            '<div class="arch-mtf-note">Memuat ' + item.key + '\u2026</div>' +
            '</div>';
    }

    function legendNote() {
        return '<div class="arch-mtf-note" style="margin-top:8px;">' +
            'Hijau/merah = harga di atas/di bawah garis Kalman (ungu gelap putus-putus, dari /api/history). ' +
            'BULLISH = harga di atas Kalman &amp; slope naik; BEARISH = di bawah &amp; slope turun. ' +
            'Sumbu waktu: awal · tengah · akhir per TF (Asia/Jakarta); 1W = candle mingguan (W1).</div>';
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

        // Skeleton dulu supaya panel terlihat sejak awal, lalu tiap sel diisi
        // saat fetch-nya sendiri selesai (render progresif).
        host.innerHTML = '<div class="arch-mtf-grid">' +
            TIMEFRAMES.map(function (h) { return paneSkeleton(h); }).join('') +
            '</div>' + legendNote();

        // BERURUTAN, bukan Promise.all: 4 TF masing-masing punya rantai
        // fallback (5m→1m→15m, 4h→15m→30m→1h→1d, dst = ±10 request Yahoo
        // serentak). Parallel membuat Yahoo men-throttle SEMUA request sekaligus
        // (frame kosong) dan chart utama ikut kena 503. Urutan 15m sebelum 4h
        // sengaja: sumber mentah 15m/60d dipakai bersama kedua TF lewat cache
        // server, jadi 4h tidak fetch ulang.
        var chain = Promise.resolve();
        TIMEFRAMES.forEach(function (h) {
            chain = chain.then(function () {
                if (token !== requestToken) return null;
                return fetchFrame(ticker, h.key, signal).then(function (res) {
                    if (token !== requestToken) return null;
                    var cell = byId('arch-mtf-pane-' + h.key);
                    if (cell) cell.outerHTML = buildPane(ticker, h, res);
                    return null;
                });
            });
        });
        chain.then(function () {
            if (token === requestToken) loadedFor = ticker;
        }).catch(function (e) {
            if (e && e.name === 'AbortError') return;
            if (token !== requestToken) return;
            host.innerHTML = '<div class="arch-mtf-note">Gagal memuat /api/history. Coba lagi saat server siap.</div>';
        }).then(function () {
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
