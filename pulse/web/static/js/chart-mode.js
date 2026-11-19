// Pulse Chart Mode Module — Heikin Ashi transform + Tipe Candle / Sumber Indikator
//
// Dua toggle terpisah:
//   1. Tipe Candle      : candlestick | heikin_ashi
//   2. Sumber Indikator : actual | heikin_ashi  (hanya aktif saat candle = HA)
//
// Doktrin "Calculate Once, Consume Everywhere":
//   - HA dihitung SEKALI per array mentah, hasilnya di-cache dan dipakai
//     bersama oleh candle maupun indikator.
//   - Level order (Entry/SL/TP), harga header, broker summary, AI, dan jurnal
//     TETAP memakai harga aktual (lastFetchedCandles tidak pernah ditimpa).
//
// Referensi: TradingView Pine Docs — "Non-standard charts data" menyatakan OHLC
// Heikin Ashi bersifat sintetis dan bukan harga transaksi.

(function () {
    'use strict';

    var CHART_MODES = ['candlestick', 'heikin_ashi'];
    var INDICATOR_SOURCES = ['actual', 'heikin_ashi'];
    var LS_CHART_MODE = 'fios_chart_mode';
    var LS_INDICATOR_SOURCE = 'fios_indicator_source';

    var chartMode = readStored(LS_CHART_MODE, CHART_MODES, 'candlestick');
    var indicatorSource = readStored(LS_INDICATOR_SOURCE, INDICATOR_SOURCES, 'actual');

    // Cache HA bersama: satu array hasil transform per array mentah.
    var _haCache = { raw: null, data: null };
    // Array candle terakhir yang sudah dikirim ke candleSeries.setData().
    var _lastAppliedDisplay = null;

    function readStored(key, allowed, fallback) {
        try {
            var v = localStorage.getItem(key);
            if (v && allowed.indexOf(v) !== -1) return v;
        } catch (e) { /* localStorage bisa diblokir browser */ }
        return fallback;
    }

    function store(key, value) {
        try { localStorage.setItem(key, value); } catch (e) { /* noop */ }
    }

    function isFiniteNumber(v) {
        return typeof v === 'number' && isFinite(v);
    }

    // Terima number maupun numeric string (antisipasi sumber data berbeda).
    function toNumber(v) {
        if (typeof v === 'number') return isFinite(v) ? v : NaN;
        if (typeof v === 'string' && v.trim() !== '') return Number(v);
        return NaN;
    }

    // -------------------------------------------------------------------------
    // Heikin Ashi baku. Non-mutating: array mentah tidak pernah diubah.
    //   HA_Close = (O + H + L + C) / 4
    //   HA_Open  = (HA_Open[-1] + HA_Close[-1]) / 2   (bar pertama: (O + C) / 2)
    //   HA_High  = max(H, HA_Open, HA_Close)
    //   HA_Low   = min(L, HA_Open, HA_Close)
    // `time` dan `volume` dilewatkan apa adanya. Bar invalid dilewati agar tidak
    // menghasilkan NaN; urutan & time tetap naik.
    // -------------------------------------------------------------------------
    function computeHeikinAshi(candles) {
        if (!Array.isArray(candles) || candles.length === 0) return [];

        var out = [];
        var prevHaOpen = null;
        var prevHaClose = null;

        for (var i = 0; i < candles.length; i++) {
            var c = candles[i];
            if (!c) continue;

            var o = toNumber(c.open), h = toNumber(c.high), l = toNumber(c.low), cl = toNumber(c.close);
            if (!isFiniteNumber(o) || !isFiniteNumber(h) || !isFiniteNumber(l) || !isFiniteNumber(cl)) continue;

            var haClose = (o + h + l + cl) / 4;
            var haOpen = (prevHaOpen === null) ? (o + cl) / 2 : (prevHaOpen + prevHaClose) / 2;
            var haHigh = Math.max(h, haOpen, haClose);
            var haLow = Math.min(l, haOpen, haClose);

            out.push({
                time: c.time,
                open: haOpen,
                high: haHigh,
                low: haLow,
                close: haClose,
                volume: c.volume
            });

            prevHaOpen = haOpen;
            prevHaClose = haClose;
        }
        return out;
    }

    // Cache HA bersama. Guard `raw === _haCache.data` mencegah HA-dari-HA bila
    // array hasil transform ikut dipanggil ulang.
    function heikinAshiOf(raw) {
        if (!Array.isArray(raw)) return raw;
        if (raw === _haCache.data) return raw;
        if (_haCache.raw !== raw) _haCache = { raw: raw, data: computeHeikinAshi(raw) };
        return _haCache.data;
    }

    function getChartMode() { return chartMode; }

    function getIndicatorSource() { return indicatorSource; }

    // Saat candle standar, sumber indikator dipaksa harga aktual. Kombinasi
    // "candle standar + indikator HA" sengaja tidak disediakan (tidak ada di
    // TradingView dan berpotensi membingungkan). Pilihan user tetap tersimpan
    // dan pulih begitu candle kembali ke Heikin Ashi.
    function effectiveIndicatorSource() {
        return chartMode === 'candlestick' ? 'actual' : indicatorSource;
    }

    // Untuk candleSeries + warna bar volume (mengikuti candle yang terlihat).
    function getDisplayCandles(raw) {
        return chartMode === 'heikin_ashi' ? heikinAshiOf(raw) : raw;
    }

    // Untuk EMA/BB/RSI/OBV/VPD/Squeeze/GC-DC/MTF/divergensi lokal panel Flow.
    function getIndicatorCandles(raw) {
        return effectiveIndicatorSource() === 'heikin_ashi' ? heikinAshiOf(raw) : raw;
    }

    function noteDisplayApplied(display) {
        _lastAppliedDisplay = display;
    }
    // -------------------------------------------------------------------------
    // UI Sync
    // -------------------------------------------------------------------------
    function setPressed(id, active) {
        var el = document.getElementById(id);
        if (!el) return;
        if (el.classList && typeof el.classList.toggle === 'function') {
            el.classList.toggle('active', active);
        }
        el.setAttribute('aria-pressed', active ? 'true' : 'false');
    }

    function syncChartModeUI() {
        setPressed('chart-mode-candle', chartMode === 'candlestick');
        setPressed('chart-mode-ha', chartMode === 'heikin_ashi');

        var effective = effectiveIndicatorSource();
        setPressed('indicator-source-actual', effective === 'actual');
        setPressed('indicator-source-ha', effective === 'heikin_ashi');

        var groupDisabled = chartMode === 'candlestick';
        var group = document.getElementById('indicator-source-switch');
        if (group) {
            if (group.classList && typeof group.classList.toggle === 'function') {
                group.classList.toggle('is-disabled', groupDisabled);
            }
            group.setAttribute('aria-disabled', groupDisabled ? 'true' : 'false');
        }

        var btnActual = document.getElementById('indicator-source-actual');
        if (btnActual) {
            btnActual.title = 'Indikator dihitung dari harga aktual — konsisten dengan kartu analisis FIOS';
        }

        var btnHa = document.getElementById('indicator-source-ha');
        if (btnHa) {
            btnHa.setAttribute('aria-disabled', groupDisabled ? 'true' : 'false');
            btnHa.title = groupDisabled
                ? 'Aktifkan Heikin Ashi dulu untuk memilih sumber indikator HA'
                : 'Indikator (EMA/BB/RSI/OBV/VPD/Squeeze/MTF) dihitung dari OHLC Heikin Ashi sintetis. Entry/SL/TP tetap harga aktual.';
        }

        syncChartModeBadge();
    }

    function syncChartModeBadge() {
        var rail = (typeof ensureStatusRail === 'function') ? ensureStatusRail() : null;
        if (!rail) return;

        var badge = document.getElementById('chart-mode-badge');
        if (!badge) {
            badge = document.createElement('span');
            badge.id = 'chart-mode-badge';
            badge.className = 'chart-mode-badge';
            rail.appendChild(badge);
        }

        if (chartMode !== 'heikin_ashi') {
            badge.style.display = 'none';
            return;
        }

        var srcHa = effectiveIndicatorSource() === 'heikin_ashi';
        badge.innerText = srcHa ? 'HA · INDIKATOR HA' : 'HA · INDIKATOR AKTUAL';
        badge.title = srcHa
            ? 'Candle & indikator memakai OHLC Heikin Ashi sintetis. Entry/SL/TP, harga header, broker, & AI tetap harga aktual.'
            : 'Candle Heikin Ashi sintetis, tetapi indikator tetap harga aktual — sejajar dengan kartu analisis FIOS.';
        badge.style.display = 'inline-flex';
    }
    // -------------------------------------------------------------------------
    // Re-render tanpa fetch baru. Dipakai setelah toggle mode/sumber.
    // -------------------------------------------------------------------------
    function applyChartView() {
        if (typeof lastFetchedCandles === 'undefined' || !lastFetchedCandles || !lastFetchedCandles.length) return;
        if (typeof candleSeries === 'undefined' || !candleSeries) return;

        var raw = lastFetchedCandles;
        var display = getDisplayCandles(raw);

        // Simpan posisi zoom agar toggle tidak melempar viewport.
        var timeScale = (typeof chart !== 'undefined' && chart && typeof chart.timeScale === 'function')
            ? chart.timeScale() : null;
        var range = null;
        if (timeScale && typeof timeScale.getVisibleLogicalRange === 'function') {
            try { range = timeScale.getVisibleLogicalRange(); } catch (e) { range = null; }
        }

        // Hanya setData bila candle benar-benar berubah. Ganti sumber indikator
        // saja tidak perlu mereset series candle (marker & price line tetap utuh).
        if (display !== _lastAppliedDisplay) {
            try { candleSeries.setData(display); } catch (e) { console.warn('chart mode setData failed:', e); }
            _lastAppliedDisplay = display;
        }

        if (range && timeScale && typeof timeScale.setVisibleLogicalRange === 'function') {
            try { timeScale.setVisibleLogicalRange(range); } catch (e) { /* noop */ }
        }

        if (typeof renderIndicators === 'function') renderIndicators(raw);
        if (typeof applyMarkers === 'function') {
            var journalRaw = (typeof journalOverlayState !== 'undefined' && journalOverlayState)
                ? journalOverlayState.raw : null;
            applyMarkers(raw, journalRaw);
        }
        if (typeof renderMtfStrip === 'function') renderMtfStrip(raw);
        if (typeof recolorVolumeVolatility === 'function') recolorVolumeVolatility();

        if (typeof applyPlanOverlay === 'function' && typeof getOrchestratorData === 'function'
            && typeof activeSingleTicker !== 'undefined' && activeSingleTicker) {
            getOrchestratorData(activeSingleTicker).then(function (d) {
                if (d && d.success) applyPlanOverlay(d);
            }).catch(function () { /* noop */ });
        }
    }

    // -------------------------------------------------------------------------
    // Setters (dipanggil dari tombol di index.html)
    // -------------------------------------------------------------------------
    function setChartMode(mode) {
        if (CHART_MODES.indexOf(mode) === -1 || chartMode === mode) return;
        chartMode = mode;
        store(LS_CHART_MODE, chartMode);
        syncChartModeUI();
        if (typeof showToast === 'function') {
            showToast(chartMode === 'heikin_ashi' ? '🕯️ Candle: Heikin Ashi' : '🕯️ Candle: Standar');
        }
        applyChartView();
    }

    function setIndicatorSource(source) {
        if (INDICATOR_SOURCES.indexOf(source) === -1) return;
        // Kombinasi candle standar + indikator HA tidak disediakan.
        if (chartMode === 'candlestick') {
            syncChartModeUI();
            return;
        }
        if (indicatorSource === source) return;
        indicatorSource = source;
        store(LS_INDICATOR_SOURCE, indicatorSource);
        syncChartModeUI();
        if (typeof showToast === 'function') {
            showToast(indicatorSource === 'heikin_ashi' ? '📈 Indikator: Heikin Ashi' : '📈 Indikator: Harga Aktual');
        }
        applyChartView();
    }

    // -------------------------------------------------------------------------
    // Exports
    // -------------------------------------------------------------------------
    window.PulseChartMode = {
        CHART_MODES: CHART_MODES,
        INDICATOR_SOURCES: INDICATOR_SOURCES,
        computeHeikinAshi: computeHeikinAshi,
        heikinAshiOf: heikinAshiOf,
        getChartMode: getChartMode,
        getIndicatorSource: getIndicatorSource,
        effectiveIndicatorSource: effectiveIndicatorSource,
        getDisplayCandles: getDisplayCandles,
        getIndicatorCandles: getIndicatorCandles,
        noteDisplayApplied: noteDisplayApplied,
        syncChartModeUI: syncChartModeUI,
        applyChartView: applyChartView,
        setChartMode: setChartMode,
        setIndicatorSource: setIndicatorSource
    };

    // Alias global agar onclick di index.html tetap sederhana.
    window.computeHeikinAshi = computeHeikinAshi;
    window.heikinAshiOf = heikinAshiOf;
    window.getDisplayCandles = getDisplayCandles;
    window.getIndicatorCandles = getIndicatorCandles;
    window.getChartMode = getChartMode;
    window.getIndicatorSource = getIndicatorSource;
    window.effectiveIndicatorSource = effectiveIndicatorSource;
    window.setChartMode = setChartMode;
    window.setIndicatorSource = setIndicatorSource;
    window.applyChartView = applyChartView;

    // DOM sudah ter-parse (script dimuat di akhir body).
    syncChartModeUI();
})();
