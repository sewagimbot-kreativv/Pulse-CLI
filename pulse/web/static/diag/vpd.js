// VPD Divergence Lab — halaman diagnostik mandiri (bukan produksi).
// Sumber sinyal: volume_flow kanonik dari /api/v2/ticker-orchestrate.
// Eksperimen slope 10/20 bar hanya untuk membandingkan bentuk gauge.
(function () {
    'use strict';

    var TH_P = 0.02;
    var TH_V = 0.05;
    var CANON = {
        ABSORPTION: { label: 'DIVERGEN BULLISH', cls: 'pos' },
        EXHAUSTION: { label: 'DIVERGEN BEARISH', cls: 'neg' },
        CONFIRM: { label: 'KONFIRMASI INFLOW', cls: 'accent' },
        NEUTRAL: { label: 'NETRAL', cls: 'warn' }
    };
    var el = function (id) { return document.getElementById(id); };
    var state = { candles: [], vf: null, vpdSeries: [], npHigh: [] };

    function fmt(v) {
        var n = Number(v) || 0;
        return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
    }

    // Regresi linier dinormalisasi rata-rata -> %/bar, bebas skala harga/volume.
    function slopePct(values) {
        var n = values.length;
        if (n < 2) return 0;
        var sx = 0, sy = 0, sxy = 0, sxx = 0;
        for (var i = 0; i < n; i++) {
            sx += i; sy += values[i]; sxy += i * values[i]; sxx += i * i;
        }
        var den = n * sxx - sx * sx;
        if (!den) return 0;
        var mean = sy / n;
        return mean ? ((n * sxy - sx * sy) / den) / mean * 100 : 0;
    }

    // Backend melakukan smoothing pada DERET PENUH sebelum slice.
    function smoothAll(values) {
        return values.map(function (_, i) {
            return (values[Math.max(0, i - 2)] + values[Math.max(0, i - 1)] + values[i]) / 3;
        });
    }

    function slopeSeries(candles, win, count) {
        if (!candles || candles.length < win) return [];
        var vols = smoothAll(candles.map(function (d) { return Number(d.volume) || 0; }));
        var out = [];
        var start = Math.max(win - 1, candles.length - count);
        for (var i = start; i < candles.length; i++) {
            var from = i - win + 1;
            var closes = [];
            for (var j = from; j <= i; j++) closes.push(Number(candles[j].close) || 0);
            out.push({
                i: i, time: candles[i].time,
                p: slopePct(closes), v: slopePct(vols.slice(from, i + 1))
            });
        }
        return out;
    }

    function adaptiveThreshold(series) {
        if (!series.length) return TH_V;
        var mean = series.reduce(function (s, x) { return s + x.v; }, 0) / series.length;
        var varSum = series.reduce(function (s, x) { return s + Math.pow(x.v - mean, 2); }, 0);
        return Math.max(0.02, 0.5 * Math.sqrt(varSum / series.length));
    }

    function localVerdict(s, thV) {
        var p = s.p, v = s.v;
        if (p > TH_P && v < -thV) return { label: 'BEARISH', cls: 'neg' };
        if (p < -TH_P && v > thV) return { label: 'BULLISH', cls: 'pos' };
        if ((p > TH_P && v > thV) || (p < -TH_P && v < -thV)) return { label: 'KONFIRMASI', cls: 'accent' };
        return { label: 'NETRAL', cls: 'warn' };
    }

    function setVerdict(id, info) {
        var node = el(id);
        node.textContent = info.label;
        node.className = 'verdict small ' + (info.cls || '');
    }

    function renderCanonical() {
        var vf = state.vf;
        var info = vf && CANON[String(vf.vpd_state)];
        if (!info) {
            el('canon-verdict').textContent = '—';
            el('canon-verdict').className = 'verdict';
            el('canon-spread').textContent = '—';
            el('canon-detail').textContent = 'volume_flow belum tersedia.';
            el('fields').textContent = '—';
            return;
        }
        var p = Number(vf.p_pct) || 0;
        var v = Number(vf.v_pct) || 0;
        var d = p - v;
        var scale = 2 * Math.max(Math.abs(p), Math.abs(v), 0.5);
        var w = Math.min(Math.abs(d) / scale, 1) * 50;
        var fill = el('canon-bar').querySelector('b');
        fill.style.width = w.toFixed(2) + '%';
        fill.style.left = (d >= 0 ? 50 : 50 - w).toFixed(2) + '%';
        fill.className = info.cls;
        el('canon-verdict').textContent = info.label;
        el('canon-verdict').className = 'verdict ' + info.cls;
        el('canon-spread').textContent = fmt(d) + '/bar';
        el('canon-detail').textContent = 'Harga ' + fmt(p) + '/bar · volume ' + fmt(v) +
            '/bar · close_pos ' + Number(vf.close_pos || 0).toFixed(2) + ' · ' + (vf.vpd_detail || '');
        var keys = ['vpd_state', 'p_pct', 'v_pct', 'close_pos', 'flow_score', 'obv_z', 'cmf', 'rel_vol_z'];
        el('fields').innerHTML = '';
        keys.forEach(function (k) {
            var row = document.createElement('div');
            var name = document.createElement('span');
            name.textContent = k;
            var val = document.createElement('b');
            val.textContent = vf[k] === undefined || vf[k] === null ? '—' : vf[k];
            row.appendChild(name); row.appendChild(val);
            el('fields').appendChild(row);
        });
    }

    function svgNode(tag, attrs) {
        var node = document.createElementNS('http://www.w3.org/2000/svg', tag);
        Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
        return node;
    }

    function draw(series, thV) {
        var root = el('chart');
        root.innerHTML = '';
        if (!series.length) return;
        var W = 640, H = 180, mid = H / 2;
        var peak = series.reduce(function (m, s) {
            return Math.max(m, Math.abs(s.p), Math.abs(s.v));
        }, 0.5) * 1.12;
        function xy(i, val) {
            return { x: (i / Math.max(1, series.length - 1)) * W, y: mid - (val / peak) * (mid - 10) };
        }
        root.appendChild(svgNode('line', {
            x1: 0, y1: mid, x2: W, y2: mid, stroke: '#3b4b46', 'stroke-width': 1
        }));
        for (var k = 0; k < series.length; k++) {
            var s = series[k];
            if (Math.sign(s.p) !== Math.sign(s.v) && Math.abs(s.p) > TH_P && Math.abs(s.v) > thV) {
                var a = xy(k, s.p), b = xy(k, s.v);
                root.appendChild(svgNode('rect', {
                    x: a.x - 2, y: Math.min(a.y, b.y), width: 4,
                    height: Math.max(2, Math.abs(a.y - b.y)),
                    fill: s.p > 0 ? 'rgba(248,113,113,.28)' : 'rgba(52,211,153,.28)'
                }));
            }
        }
        [['p', '#5eead4'], ['v', '#fbbf24']].forEach(function (pair) {
            var pts = series.map(function (s, i) {
                var q = xy(i, s[pair[0]]);
                return q.x.toFixed(1) + ',' + q.y.toFixed(1);
            }).join(' ');
            root.appendChild(svgNode('polyline', {
                points: pts, fill: 'none', stroke: pair[1], 'stroke-width': 1.6
            }));
        });
    }

    function renderSeries() {
        if (!state.candles.length) return;
        var canonical = state.vpdSeries.length ? state.vpdSeries.map(function (point) {
            return { p: Number(point.p_pct) || 0, v: Number(point.v_pct) || 0 };
        }) : slopeSeries(state.candles, 20, 60);
        if (!canonical.length) return;
        var thV = el('adaptive').checked ? adaptiveThreshold(canonical) : TH_V;
        var fast = slopeSeries(state.candles, 10, 1)[0];
        if (fast) {
            var fi = localVerdict(fast, thV);
            setVerdict('fast-verdict', fi);
            el('fast-detail').textContent = 'Harga ' + fmt(fast.p) + '/bar · volume ' + fmt(fast.v) +
                '/bar · THv ' + thV.toFixed(3);
        }
        var slow = canonical[canonical.length - 1];
        setVerdict('slow-verdict', localVerdict(slow, thV));
        var detail = (state.vpdSeries.length ? 'KANONIK · ' : 'LOKAL · ') +
            'Harga ' + fmt(slow.p) + '/bar · volume ' + fmt(slow.v) +
            '/bar · D ' + fmt(slow.p - slow.v);
        var lastEvent = state.npHigh.length ? state.npHigh[state.npHigh.length - 1] : null;
        var lastBar = state.candles[state.candles.length - 1];
        if (lastEvent && String(lastEvent.time) === String(lastBar.time)) {
            detail += ' · ⚠ HIGH TANPA VOLUME relVol ' + Number(lastEvent.rel_vol || 0).toFixed(2);
        }
        el('slow-detail').textContent = detail;
        draw(canonical, thV);
    }

    function status(text, isError) {
        el('status').textContent = text;
        el('status').className = 'status' + (isError ? ' err' : '');
    }

    async function load() {
        var t = (el('ticker').value || 'BBCA').trim().toUpperCase();
        var period = el('period').value;
        status('Memuat ' + t + '…', false);
        el('load').disabled = true;
        try {
            var urls = [
                '/api/history?ticker=' + encodeURIComponent(t) + '&period=' + encodeURIComponent(period),
                // Engine hanya menerima period harian di jalur ini; deret kanonik
                // untuk ribbon tetap berasal dari /api/history pada TF pilihan.
                '/api/v2/ticker-orchestrate?ticker=' + encodeURIComponent(t) +
                    '&period=3mo&style=swing'
            ];
            var results = await Promise.all(urls.map(function (u) {
                return fetch(u).then(function (r) { return r.json(); }).catch(function () { return {}; });
            }));
            var hist = results[0], orch = results[1];
            if (!hist || !hist.data || !hist.data.length) {
                throw new Error(hist && hist.error ? hist.error : 'Data history kosong');
            }
            state.candles = hist.data;
            var vpd = hist.vpd || {};
            state.vpdSeries = Array.isArray(vpd.series) ? vpd.series : [];
            state.npHigh = Array.isArray(vpd.np_high) ? vpd.np_high : [];
            state.vf = orch && orch.success !== false ? (orch.volume_flow || null) : null;
            renderCanonical();
            renderSeries();
            status(t + ' · ' + hist.data.length + ' bar · ' + (hist.stale ? 'data stale' : 'data segar'), !!hist.stale);
        } catch (err) {
            status('Gagal: ' + (err.message || err), true);
            state.candles = []; state.vf = null; state.vpdSeries = []; state.npHigh = [];
            renderCanonical();
            el('chart').innerHTML = '';
        } finally {
            el('load').disabled = false;
        }
    }

    el('load').addEventListener('click', load);
    el('adaptive').addEventListener('change', renderSeries);
    load();
})();
