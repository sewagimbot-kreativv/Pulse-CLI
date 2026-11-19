// ==========================================================================
// FIOS Arch Layout · HUD
// Readout OHLCV + EMA21 + RSI di bawah chip indikator.
//
// Sumber nilai:
//   - OHLCV  : lastFetchedCandles (array mentah produksi, selalu harga aktual)
//   - EMA/RSI: window.FIOS_INDICATOR_SNAPSHOT — hasil hitungan chart.js yang
//              diekspos read-only (build LightweightCharts ini tidak punya
//              series.data(), jadi ini satu-satunya sumber yang sah).
//   - Saat hover: param.seriesData dari event crosshair (nilai yang digambar).
// Indikator hanya ditampilkan bila chip-nya ON, supaya HUD tidak menampilkan
// garis yang tidak ada di chart.
// ==========================================================================
(function () {
    'use strict';

    var subscribed = false;

    function byId(id) { return document.getElementById(id); }

    function fmt(v, isIndex) {
        if (v === null || v === undefined || !isFinite(v)) return '--';
        if (isIndex) return Number(v).toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        return Math.round(v).toLocaleString('id-ID');
    }

    function fmtVol(v) {
        var n = Number(v);
        if (v === undefined || v === null || !isFinite(n) || n <= 0) return '--';
        if (n >= 1e9) return (n / 1e9).toFixed(2) + 'B';
        if (n >= 1e6) return (n / 1e6).toFixed(2) + 'M';
        if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
        return n.toLocaleString('id-ID');
    }

    function isIndexTicker(t) {
        return ['IHSG', 'LQ45', 'IDX30', 'JII'].indexOf((t || '').toUpperCase()) !== -1;
    }

    // Nilai terakhir dari snapshot indikator produksi (tanpa perhitungan ulang).
    function snapshotLast(key) {
        var snap = window.FIOS_INDICATOR_SNAPSHOT;
        var arr = snap && snap[key];
        if (!arr || !arr.length) return undefined;
        var last = arr[arr.length - 1];
        return (last && last.value !== undefined) ? last.value : undefined;
    }

    function paint(box) {
        var host = byId('arch-hud-vals');
        if (!host) return;
        var ticker = window.activeSingleTicker || 'IHSG';
        var isIdx = isIndexTicker(ticker);

        var bar = box.ohlc || {};
        var o = bar.open, h = bar.high, l = bar.low, c = bar.close;
        var cls = (o !== undefined && c !== undefined && c >= o) ? 'pos' : 'neg';

        host.innerHTML = [
            '<span class="k">' + (box.timeLabel || '--') + '</span>',
            '<span><span class="k">O</span> <span class="v">' + fmt(o, isIdx) + '</span></span>',
            '<span><span class="k">H</span> <span class="v">' + fmt(h, isIdx) + '</span></span>',
            '<span><span class="k">L</span> <span class="v">' + fmt(l, isIdx) + '</span></span>',
            '<span><span class="k">C</span> <span class="v ' + cls + '">' + fmt(c, isIdx) + '</span></span>',
            '<span><span class="k">VOL</span> <span class="v">' + fmtVol(bar.volume) + '</span></span>',
            '<span><span class="k">EMA21</span> <span class="v">' + fmt(box.ema, isIdx) + '</span></span>',
            '<span><span class="k">RSI</span> <span class="v">' + (box.rsi === undefined || box.rsi === null ? '--' : Number(box.rsi).toFixed(1)) + '</span></span>'
        ].join('');

        var mode = (typeof window.getChartMode === 'function' && window.getChartMode() === 'heikin_ashi') ? 'HEIKIN ASHI' : 'CANDLE';
        var src = 'HARGA AKTUAL';
        if (typeof window.effectiveIndicatorSource === 'function' && window.effectiveIndicatorSource() === 'heikin_ashi') {
            src = 'HA';
        }
        var modeEl = byId('arch-hud-mode');
        if (modeEl) modeEl.textContent = mode + ' · INDIKATOR: ' + src;
    }

    function lastBar() {
        var raw = window.lastFetchedCandles || [];
        var bar = raw.length ? raw[raw.length - 1] : null;
        if (!bar) return { ohlc: {}, timeLabel: 'LAST' };

        var box = {
            ohlc: { open: bar.open, high: bar.high, low: bar.low, close: bar.close, volume: bar.volume },
            timeLabel: 'LAST'
        };
        var ai = window.activeIndicators || {};
        if (ai.ema) box.ema = snapshotLast('ema21');
        if (ai.rsi) box.rsi = snapshotLast('rsi');
        return box;
    }

    function refresh() {
        var vals = byId('arch-hud-vals');
        var mode = byId('arch-hud-mode');
        if (!vals || !mode) return;
        paint(lastBar());
    }

    function subscribe() {
        if (subscribed || !window.chart || typeof chart.subscribeCrosshairMove !== 'function') return false;
        chart.subscribeCrosshairMove(function (param) {
            if (!param || !param.time || !param.seriesData) { refresh(); return; }
            var box = { ohlc: {}, timeLabel: 'HOVER' };
            var cs = param.seriesData.get(window.candleSeries);
            if (cs) box.ohlc = { open: cs.open, high: cs.high, low: cs.low, close: cs.close };
            var vs = param.seriesData.get(window.volumeSeries);
            if (vs) box.ohlc.volume = vs.value;
            var es = param.seriesData.get(window.ema21Series);
            if (es) box.ema = es.value;
            var rs = param.seriesData.get(window.rsiSeries);
            if (rs) box.rsi = rs.value;
            paint(box);
        });
        subscribed = true;
        refresh();
        return true;
    }

    function init() {
        var tries = 0;
        (function attempt() {
            if (subscribe() || tries++ > 40) return;
            setTimeout(attempt, 250);
        })();

        // Data candle & indikator diisi asinkron oleh loadStockData(). Identitas
        // header ditulis produksi di tengah proses itu, jadi HUD dijadwalkan
        // ulang dengan percobaan TERBATAS (bukan polling abadi) sampai nilai
        // siap — lalu berhenti sendiri.
        // Chip indikator memicu renderIndicators() di chart.js (snapshot
        // diperbarui) — refresh HUD setelahnya, termasuk chip LEVELS.
        var grid = byId('arch-ind');
        if (grid) {
            grid.addEventListener('click', function () {
                setTimeout(refresh, 120);
                setTimeout(refresh, 500);
            });
        }

        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { scheduleRefresh(); })
                .observe(sym, { childList: true, characterData: true, subtree: true });
        }
    }

    var _retryTimer = null;
    var _retryLeft = 0;

    function ohlcReady() {
        var raw = window.lastFetchedCandles || [];
        var b = raw.length ? raw[raw.length - 1] : null;
        return !!(b && typeof b.close === 'number' && isFinite(b.close) && b.close > 0);
    }

    function indicatorReady() {
        var rsiOn = !window.activeIndicators || window.activeIndicators.rsi !== false;
        if (!rsiOn) return true;
        try {
            return !!(window.rsiSeries && window.rsiSeries.data && window.rsiSeries.data().length > 0);
        } catch (e) { return false; }
    }

    function scheduleRefresh() {
        refresh();
        _retryLeft = 20; // ~8 detik maksimum
        if (_retryTimer) clearInterval(_retryTimer);
        _retryTimer = setInterval(function () {
            refresh();
            if (--_retryLeft <= 0 || (ohlcReady() && indicatorReady())) {
                clearInterval(_retryTimer);
                _retryTimer = null;
            }
        }, 400);
    }

    window.PulseArchHud = { init: init, refresh: refresh };
})();
