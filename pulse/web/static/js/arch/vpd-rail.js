// FIOS Arch Layout · VPD RAIL
// Rail divergensi harga vs volume DI LUAR canvas chart (LightweightCharts
// 4.0.1 tidak punya pane; series di dalam canvas bertabrakan dengan volume/RSI).
// Sumber: payload.vpd dari /api/history (kanonik) + vpd_state engine.
(function () {
    'use strict';

    // Ambang state (0.02 / 0.05) hanya didefinisikan di backend (vpd_series.py).
    var LABEL = {
        EXHAUSTION: 'DIVERGEN BEARISH',
        ABSORPTION: 'DIVERGEN BULLISH',
        CONFIRM: 'KONFIRMASI INFLOW',
        NEUTRAL: 'NETRAL'
    };
    var state = {
        series: [], events: [], scale: 0, streak: 0, lastTime: null,
        vpdState: 'NEUTRAL', ticker: null, active: true, alertKey: null,
        ts: null, handler: null, subscribed: false,
        bars: [], byTime: {}, hoverPoint: null, hoverFrom: null
    };
    var rail = null, svg = null, verdict = null, detail = null, badge = null, wrapper = null;

    function byId(id) { return document.getElementById(id); }
    function fmt(v) {
        var n = Number(v) || 0;
        return (n >= 0 ? '+' : '') + n.toFixed(2) + '%';
    }
    function node(tag, attrs) {
        var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
        Object.keys(attrs).forEach(function (k) { el.setAttribute(k, attrs[k]); });
        return el;
    }

    // Kunci waktu: string harian & BusinessDay crosshair → YYYY-MM-DD; epoch → angka.
    function timeKey(v) {
        if (v === null || v === undefined) return '';
        if (typeof v === 'number') return String(Math.floor(v));
        if (typeof v === 'string') return v;
        if (typeof v === 'object' && v.year !== undefined && v.month !== undefined && v.day !== undefined) {
            return v.year + '-' + String(v.month).padStart(2, '0') + '-' + String(v.day).padStart(2, '0');
        }
        return String(v);
    }

    function fmtTime(t) {
        if (typeof t === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(t)) return t;
        if (typeof t === 'number') {
            var d = new Date(t * 1000);
            if (!isNaN(d.getTime())) {
                return new Intl.DateTimeFormat('id-ID', {
                    timeZone: 'Asia/Jakarta', day: '2-digit', month: 'short',
                    hour: '2-digit', minute: '2-digit', hour12: false
                }).format(d).replace(/\./g, '');
            }
        }
        return String(t);
    }

    function setHover(point, source) {
        if (state.hoverPoint === point && state.hoverFrom === source) return;
        state.hoverPoint = point;
        state.hoverFrom = source;
        if (rail) rail.classList.toggle('is-hover', !!point);
        render();
    }

    function clearHover() {
        if (!state.hoverPoint) return;
        state.hoverPoint = null;
        state.hoverFrom = null;
        if (rail) rail.classList.remove('is-hover');
        render();
    }

    function parseQuery(url, key) {
        var match = new RegExp('[?&]' + key + '=([^&#]*)').exec(url);
        return match ? decodeURIComponent(match[1].replace(/\+/g, ' ')) : '';
    }

    // /api/history dipakai juga oleh quotes.js (harga watchlist, period=5d)
    // dan multitf.js (5m/15m/4h/1wk). Tanpa pagar ini, deret VPD chart aktif
    // tertimpa deret emiten/TF lain → histogram flow menghilang saat tombol
    // SCREENER menekan refresh watchlist. Sumber kanonik: chart.js menulis
    // activeSingleTicker/activeChartPeriod SEBELUM fetch (currentPeriod jaga-jaga).
    function isActiveChartRequest(url) {
        var activeTicker = String(window.activeSingleTicker || '').toUpperCase();
        var activeTf = String(window.activeChartPeriod || window.currentPeriod || '1day').toLowerCase();
        var reqTicker = parseQuery(url, 'ticker').toUpperCase();
        var reqTf = parseQuery(url, 'period').toLowerCase();
        if (activeTicker && reqTicker && reqTicker !== activeTicker) return false;
        if (activeTf && reqTf && reqTf !== activeTf) return false;
        return true;
    }

    // Mengintip /api/history tanpa request kedua (Response.clone()).
    function installFetchInterceptor() {
        var original = window.fetch;
        if (typeof original !== 'function' || window.__vpdRailFetchHooked) return;
        window.__vpdRailFetchHooked = true;
        window.fetch = function () {
            var url = String(arguments[0] || '');
            var promise = original.apply(window, arguments);
            if (url.indexOf('/api/history') === -1 || !isActiveChartRequest(url)) return promise;
            return promise.then(function (response) {
                if (!response || typeof response.clone !== 'function') return response;
                // Ticker/TF bisa berubah saat request terbang → periksa lagi
                // sebelum menimpa state rail.
                if (!isActiveChartRequest(url)) return response;
                response.clone().json().then(function (payload) {
                    if (!payload || !Array.isArray(payload.data)) return;
                    var vpd = payload.vpd || {};
                    state.series = Array.isArray(vpd.series) ? vpd.series : [];
                    state.hoverPoint = null;
                    state.hoverFrom = null;
                    state.byTime = {};
                    state.series.forEach(function (point) {
                        state.byTime[timeKey(point.time)] = point;
                    });
                    state.events = Array.isArray(vpd.np_high) ? vpd.np_high : [];
                    state.scale = Number(vpd.scale) || 0;
                    state.streak = Number(vpd.streak) || 0;
                    state.lastTime = payload.data.length
                        ? payload.data[payload.data.length - 1].time : null;
                    state.ticker = payload.ticker || state.ticker;
                    ensureRail();
                    render();
                    syncEngine();
                }).catch(function () { /* chart.js yang menangani error payload */ });
                return response;
            });
        };
    }

    function syncEngine() {
        if (!state.ticker || typeof window.getOrchestratorData !== 'function') return;
        window.getOrchestratorData(state.ticker).then(function (data) {
            var vf = data && data.volume_flow;
            if (vf && vf.vpd_state) {
                state.vpdState = vf.vpd_state;
                render();
            }
        }).catch(function () { /* biarkan label dari deret */ });
    }

    function ensureRail() {
        var host = document.querySelector('.chart-container-wrapper');
        if (!host) return;
        wrapper = host;
        if (!rail) {
            rail = document.createElement('div');
            rail.id = 'vpd-rail';
            rail.className = 'vpd-rail';
            rail.innerHTML = '<div class="vpd-rail-head"><b id="vpd-rail-verdict">—</b>' +
                '<span id="vpd-rail-detail"></span></div>' +
                '<svg id="vpd-rail-svg" viewBox="0 0 640 40" preserveAspectRatio="none" ' +
                'role="img" aria-label="Rail divergensi slope harga vs volume"></svg>';
            rail.title = 'Warna menandakan posisi bar terhadap garis batas: hijau = di atas batas ' +
                '(slope harga > slope volume); merah = di bawah batas. Verdict mengikuti state kanonik dari backend.';
        }
        // adapter.js memindahkan wrapper ke #arch-chartwrap setelah script ini dimuat.
        if (rail.parentNode !== wrapper.parentNode) {
            wrapper.parentNode.insertBefore(rail, wrapper.nextSibling);
        }
        verdict = byId('vpd-rail-verdict');
        detail = byId('vpd-rail-detail');
        svg = byId('vpd-rail-svg');
    }

    function ensureBadge(hit, event) {
        if (!wrapper) return;
        if (!badge) {
            badge = document.createElement('div');
            badge.id = 'vpd-div-alert';
            badge.className = 'vpd-div-alert';
            wrapper.appendChild(badge);
        }
        badge.style.display = hit ? 'block' : 'none';
        if (hit) {
            var rel = Number(event.rel_vol || 0).toFixed(2);
            badge.textContent = '⚠ HIGH TANPA VOLUME · relVol ' + rel + '×';
            var key = String(event.time);
            if (state.alertKey !== key) {
                state.alertKey = key;
                if (typeof window.showChartNotice === 'function') {
                    window.showChartNotice('⚠ HIGH TANPA VOLUME — high baru dengan volume ' + rel + '× rata-rata');
                }
            }
        }
        var cell = byId('arch-tel-vpd-v');
        if (cell) cell.classList.toggle('vpd-alert', !!hit);
    }

    function currentLabel() {
        // Satu definisi state per bar sudah dihitung backend (vpd_series.py).
        // Frontend dilarang mengulang rumus: p<0 & v<0 = outflow, bukan CONFIRM.
        var last = state.series.length ? state.series[state.series.length - 1] : null;
        if (!last) return 'NEUTRAL';
        return LABEL[last.state] ? last.state : 'NEUTRAL';
    }

    function rightWidth() {
        var chart = window.chart;
        if (!chart || !chart.priceScale) return 0;
        try {
            var scale = chart.priceScale('right');
            return scale && typeof scale.width === 'function' ? scale.width() : 0;
        } catch (err) { return 0; }
    }

    function drawBars() {
        if (!svg || !state.series.length) return;
        var H = 40, mid = H / 2;
        var width = Math.max(120, (wrapper.clientWidth || 640) - rightWidth());
        svg.setAttribute('viewBox', '0 0 ' + width + ' ' + H);
        svg.style.width = width + 'px';
        svg.style.height = H + 'px';
        svg.innerHTML = '';
        state.bars = [];
        svg.appendChild(node('line', {
            x1: 0, y1: mid, x2: width, y2: mid,
            stroke: '#3b4b46', 'stroke-dasharray': '3 3'
        }));

        var chart = window.chart;
        var ts = chart && chart.timeScale && chart.timeScale();
        var peak = state.series.reduce(function (m, point) {
            return Math.max(m, Math.abs(Number(point.spread) || 0));
        }, 0);
        var scale = state.scale > 0 ? state.scale : (peak || 1);
        var last = state.series[state.series.length - 1];

        state.series.forEach(function (point) {
            var x = null;
            if (ts && typeof ts.timeToCoordinate === 'function') {
                x = ts.timeToCoordinate(point.time);
            }
            if (x === null || x === undefined || !isFinite(x) || x < -4 || x > width + 4) return;
            var spread = Number(point.spread) || 0;
            var height = Math.min(Math.abs(spread) / scale, 1) * (mid - 5);
            var attrs = {
                x: (Number(x) - 1.5).toFixed(1),
                y: spread > 0 ? (mid - height).toFixed(1) : String(mid),
                width: 3,
                height: Math.max(1, height).toFixed(1),
                fill: spread > 0 ? 'rgba(52,211,153,0.72)' : 'rgba(248,113,113,0.58)'
            };
            if (point === last) {
                attrs.stroke = 'rgba(255,255,255,0.75)';
                attrs['stroke-width'] = 1;
            }
            svg.appendChild(node('rect', attrs));
            state.bars.push({ x: Number(x), point: point });
        });
        drawFocus(scale, mid);
    }

    // Bulatan penanda posisi: default di bar terakhir (HARI INI),
    // mengikuti bar yang di-hover di rail atau di crosshair chart.
    function drawFocus(scale, mid) {
        var last = state.series.length ? state.series[state.series.length - 1] : null;
        var focus = state.hoverPoint || last;
        if (!focus) return;
        var hit = null;
        for (var i = 0; i < state.bars.length; i++) {
            if (state.bars[i].point === focus) { hit = state.bars[i]; break; }
        }
        if (!hit) return;
        svg.appendChild(node('line', {
            x1: hit.x.toFixed(1), y1: 0, x2: hit.x.toFixed(1), y2: 40,
            stroke: state.hoverPoint ? 'rgba(255,255,255,0.45)' : 'rgba(255,255,255,0.25)',
            'stroke-dasharray': '2 2'
        }));
        var spread = Number(focus.spread) || 0;
        var height = Math.min(Math.abs(spread) / scale, 1) * (mid - 5);
        var dot = node('circle', {
            cx: hit.x.toFixed(1), cy: (spread > 0 ? mid - height : mid + height).toFixed(1),
            r: 3.4, fill: spread > 0 ? '#34D399' : '#F87171',
            stroke: 'rgba(255,255,255,0.9)', 'stroke-width': 1
        });
        var tip = node('title', {});
        tip.textContent = (state.hoverPoint ? fmtTime(focus.time) : 'HARI INI · ' + fmtTime(focus.time)) +
            ' · Δ ' + fmt(focus.spread) + '/bar · harga ' + fmt(focus.p_pct) +
            ' · volume ' + fmt(focus.v_pct);
        dot.appendChild(tip);
        svg.appendChild(dot);
    }

    function render() {
        ensureRail();
        if (!svg || !verdict || !detail) return;
        var key = currentLabel();
        verdict.textContent = LABEL[key];
        verdict.className = key === 'EXHAUSTION' ? 'neg'
            : (key === 'ABSORPTION' ? 'pos' : (key === 'CONFIRM' ? 'accent' : 'warn'));
        var last = state.series.length ? state.series[state.series.length - 1] : null;
        var focus = state.hoverPoint || last;
        detail.textContent = focus
            ? ((state.hoverPoint ? fmtTime(focus.time) : 'HARI INI · ' + fmtTime(focus.time)) +
               ' · Δ ' + fmt(focus.spread) + '/bar · harga ' + fmt(focus.p_pct) +
               ' · volume ' + fmt(focus.v_pct) +
               (state.hoverPoint ? '' : ' · streak ' + state.streak + ' bar (TF chart)' +
                 (state.vpdState ? ' · engine(TF ops): ' + state.vpdState : '')))
            : 'menunggu data /api/history';
        detail.title = 'Streak dihitung pada TF chart. engine(TF ops) adalah state kanonik orchestrator ' +
            'pada TF operasional (15m bila tersedia) — keduanya bisa berbeda tanpa kontradiksi.';
        var event = state.events.length ? state.events[state.events.length - 1] : null;
        ensureBadge(!!event && String(event.time) === String(state.lastTime), event);
        if (!state.active) { svg.innerHTML = ''; return; }
        drawBars();
    }

    function attachTimeline() {
        var chart = window.chart;
        var ts = chart && chart.timeScale && chart.timeScale();
        if (!ts || state.subscribed) return;
        state.ts = ts;
        if (typeof ts.subscribeVisibleLogicalRangeChange !== 'function') return;
        state.handler = function () { render(); };
        try {
            ts.subscribeVisibleLogicalRangeChange(state.handler);
            state.subscribed = true;
        } catch (err) { state.subscribed = false; }
    }

    function detachTimeline() {
        if (state.subscribed && state.ts && typeof state.ts.unsubscribeVisibleLogicalRangeChange === 'function') {
            try { state.ts.unsubscribeVisibleLogicalRangeChange(state.handler); } catch (err) { /* noop */ }
        }
        state.subscribed = false;
        state.handler = null;
        state.ts = null;
    }

    // Rail VPD sengaja TANPA toggle: chip tambahan membuat grid indikator
    // menjadi 3 baris dan memakan ruang chart. Status konfirmasi inflow di
    // telemetri juga selalu aktif — jadi VPD always-on di kedua tempat.
    function installChip() {
        state.active = true;
        var old = byId('ind-vpdribbon');
        if (old && typeof old.remove === 'function') old.remove();
    }

    function installHooks() {
        var tools = window.PulseDrawingTools || {};
        ['onChartReady', 'onDataLoaded'].forEach(function (name) {
            var previous = tools[name];
            tools[name] = function () {
                var result;
                if (typeof previous === 'function') result = previous.apply(this, arguments);
                detachTimeline();
                setTimeout(function () { attachTimeline(); ensureRail(); render(); }, 0);
                return result;
            };
        });
        window.PulseDrawingTools = tools;
    }

    installFetchInterceptor();
    installChip();
    installHooks();
    attachTimeline();
    ensureRail();
    render();
    if (typeof window.addEventListener === 'function') {
        window.addEventListener('resize', function () { render(); });
    }

    window.PulseVpdRail = {
        svg: function () { return svg; },
        bars: function () { return state.bars; },
        pointForTime: function (t) { return state.byTime[timeKey(t)]; },
        hoverFrom: function () { return state.hoverFrom; },
        setHover: setHover,
        clearHover: clearHover
    };
})();
