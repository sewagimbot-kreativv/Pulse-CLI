import fs from 'fs';

// Uji Heikin Ashi + dua toggle (Tipe Candle / Sumber Indikator).
// Prinsip: level order & harga header tetap aktual; HA hanya untuk visual+indikator.
const modeSrc = fs.readFileSync('./pulse/web/static/js/chart-mode.js', 'utf8');
const chartSrc = fs.readFileSync('./pulse/web/static/js/chart.js', 'utf8');
const markersSrc = fs.readFileSync('./pulse/web/static/js/chart-markers.js', 'utf8');
const html = fs.readFileSync('./pulse/web/static/index.html', 'utf8');
const css = fs.readFileSync('./pulse/web/static/css/styles.css', 'utf8');

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

// --- Sandbox: jalankan modul dengan fake DOM/localStorage/global chart ---
function makeSandbox(opts = {}) {
    const store = Object.assign({}, opts.storage || {});
    const fakeWindow = {};
    const localStorage = {
        getItem: (k) => (k in store ? store[k] : null),
        setItem: (k, v) => { store[k] = String(v); }
    };
    const document = {
        getElementById: () => null,
        createElement: () => ({
            style: {}, classList: { add() {}, remove() {}, toggle() {} },
            setAttribute() {}, appendChild() {}, innerText: '', className: '', id: '', title: ''
        })
    };
    const setDataCalls = [];
    const candleSeries = { setData: (d) => setDataCalls.push(d) };
    const lastFetchedCandles = opts.candles || [];
    const chart = {
        timeScale: () => ({
            getVisibleLogicalRange: () => ({ from: 1, to: 2 }),
            setVisibleLogicalRange() {}
        })
    };
    const spy = { renderIndicators: 0, applyMarkers: 0, renderMtfStrip: 0, recolorVolumeVolatility: 0, applyPlanOverlay: 0 };
    const factory = new Function(
        'window', 'localStorage', 'document', 'ensureStatusRail', 'showToast',
        'candleSeries', 'lastFetchedCandles', 'chart', 'renderIndicators', 'applyMarkers',
        'renderMtfStrip', 'recolorVolumeVolatility', 'applyPlanOverlay', 'getOrchestratorData',
        'activeSingleTicker', 'journalOverlayState',
        modeSrc + '\nreturn window.PulseChartMode;'
    );
    const api = factory(
        fakeWindow, localStorage, document,
        () => null, () => {},
        candleSeries, lastFetchedCandles, chart,
        () => spy.renderIndicators++, () => spy.applyMarkers++, () => spy.renderMtfStrip++,
        () => spy.recolorVolumeVolatility++, () => spy.applyPlanOverlay++,
        () => Promise.resolve({ success: false }),
        'IHSG', { raw: null }
    );
    return { api, store, setDataCalls, spy };
}

// --- 1. Formula Heikin Ashi ---
const candles = [
    { time: 1, open: 10, high: 12, low: 9, close: 11, volume: 100 },
    { time: 2, open: 11, high: 13, low: 10, close: 12, volume: 200 },
    { time: 3, open: 12, high: 14, low: 11, close: 13, volume: 300 }
];
const sb0 = makeSandbox({ candles });
const ha = sb0.api.computeHeikinAshi(candles);
chk('HA panjang sama untuk data valid', ha.length === candles.length, ha.length);
chk('HA bar-1 close = (O+H+L+C)/4', Math.abs(ha[0].close - 10.5) < 1e-9, ha[0].close);
chk('HA bar-1 open = (O+C)/2', Math.abs(ha[0].open - 10.5) < 1e-9, ha[0].open);
chk('HA bar-2 open = (HA_O1+HA_C1)/2', Math.abs(ha[1].open - (ha[0].open + ha[0].close) / 2) < 1e-9, ha[1].open);
chk('HA close bar-2 = OHLC/4', Math.abs(ha[1].close - (11 + 13 + 10 + 12) / 4) < 1e-9, ha[1].close);
chk('HA high >= max(open,close) & raw high', ha.every((c, i) => c.high >= Math.max(c.open, c.close) - 1e-9 && c.high >= candles[i].high - 1e-9));
chk('HA low <= min(open,close) & raw low', ha.every((c, i) => c.low <= Math.min(c.open, c.close) + 1e-9 && c.low <= candles[i].low + 1e-9));
chk('time & volume tidak diubah', ha.every((c, i) => c.time === candles[i].time && c.volume === candles[i].volume));
chk('array mentah tidak termutasi', candles[0].close === 11 && candles[1].open === 11);
chk('input kosong => []', sb0.api.computeHeikinAshi([]).length === 0);
chk('input non-array => []', sb0.api.computeHeikinAshi(null).length === 0);

// --- 1b. Bar invalid tidak menghasilkan NaN ---
const dirty = [
    { time: 1, open: 10, high: 12, low: 9, close: 11, volume: 100 },
    { time: 2, open: NaN, high: 13, low: 10, close: 12, volume: 200 },
    { time: 3, open: 12, high: 14, low: 11, close: 13, volume: 300 }
];
const haDirty = sb0.api.computeHeikinAshi(dirty);
chk('bar invalid dilewati', haDirty.length === 2, haDirty.length);
chk('tanpa NaN pada output', haDirty.every(c => [c.open, c.high, c.low, c.close].every(Number.isFinite)));
chk('time tetap naik setelah skip', haDirty[0].time < haDirty[1].time);

// --- 2. Dua toggle & cache bersama ---
const sb = makeSandbox({ candles });
chk('default mode = candlestick', sb.api.getChartMode() === 'candlestick');
chk('default sumber indikator = actual', sb.api.getIndicatorSource() === 'actual');
chk('default display = raw', sb.api.getDisplayCandles(candles) === candles);
chk('default indikator = raw', sb.api.getIndicatorCandles(candles) === candles);

sb.api.setChartMode('heikin_ashi');
const display = sb.api.getDisplayCandles(candles);
chk('mode HA => display != raw', display !== candles);
chk('panjang display = panjang raw', display.length === candles.length, display.length);
chk('HA + indikator actual => indikator tetap raw', sb.api.getIndicatorCandles(candles) === candles);
chk('anti HA-of-HA: heikinAshiOf(display) === display', sb.api.heikinAshiOf(display) === display);
chk('localStorage chart mode = heikin_ashi', sb.store['fios_chart_mode'] === 'heikin_ashi');

const setDataBefore = sb.setDataCalls.length;
sb.api.setIndicatorSource('heikin_ashi');
chk('indikator HA => pakai array cache yang sama', sb.api.getIndicatorCandles(candles) === display);
chk('cache bersama: display & indikator = array HA yang sama',
    sb.api.getDisplayCandles(candles) === display && sb.api.getIndicatorCandles(candles) === display);
chk('localStorage indicator source = heikin_ashi', sb.store['fios_indicator_source'] === 'heikin_ashi');
chk('ganti sumber indikator saja tidak reset candle series', sb.setDataCalls.length === setDataBefore, sb.setDataCalls.length);

// --- 3. Constraint candle standar + restore pilihan ---
sb.api.setChartMode('candlestick');
chk('candle standar => effective source dipaksa actual', sb.api.effectiveIndicatorSource() === 'actual');
chk('pilihan HA tetap tersimpan', sb.api.getIndicatorSource() === 'heikin_ashi');
sb.api.setIndicatorSource('heikin_ashi');
chk('setIndicatorSource ditolak saat candle standar', sb.api.effectiveIndicatorSource() === 'actual');
sb.api.setChartMode('heikin_ashi');
chk('balik ke HA => pilihan HA pulih', sb.api.effectiveIndicatorSource() === 'heikin_ashi');

// --- 4. applyChartView memanggil konsumen ---
chk('setData pernah dipanggil', sb.setDataCalls.length >= 1, sb.setDataCalls.length);
chk('setData terakhir = array display aktif', sb.setDataCalls[sb.setDataCalls.length - 1] === sb.api.getDisplayCandles(candles));
chk('renderIndicators dipanggil ulang', sb.spy.renderIndicators >= 1, sb.spy.renderIndicators);
chk('applyMarkers dipanggil ulang', sb.spy.applyMarkers >= 1, sb.spy.applyMarkers);
chk('renderMtfStrip dipanggil ulang', sb.spy.renderMtfStrip >= 1, sb.spy.renderMtfStrip);
chk('recolorVolumeVolatility dipanggil ulang', sb.spy.recolorVolumeVolatility >= 1, sb.spy.recolorVolumeVolatility);

// --- 5. Assert statis integrasi ---
chk('chart.js renderIndicators pakai getIndicatorCandles', /function renderIndicators[\s\S]*?getIndicatorCandles\(candles\)/.test(chartSrc));
chk('chart.js updateFlowPanel pakai getIndicatorCandles', /function updateFlowPanel[\s\S]*?getIndicatorCandles\(candles\)/.test(chartSrc));
chk('chart.js recolorVolumeVolatility pakai getDisplayCandles', /function recolorVolumeVolatility[\s\S]*?getDisplayCandles\(lastFetchedCandles\)/.test(chartSrc));
chk('chart.js candleSeries.setData(displayCandles)', chartSrc.includes('candleSeries.setData(displayCandles)'));
chk('chart.js lastFetchedCandles tetap raw', chartSrc.includes('lastFetchedCandles = candles;'));
chk('harga header & plan overlay tetap lastRow.close',
    chartSrc.includes('loadBrokerSummary(ticker, lastRow.close)') &&
    chartSrc.includes('loadUnifiedOrchestrator(ticker, lastRow.close)'));
chk('warna volume hardcoded lama (#2ea043) hilang', !chartSrc.includes("'#2ea043'"));
chk('markers.js applyMarkers pakai getIndicatorCandles', /function applyMarkers[\s\S]*?getIndicatorCandles\(candles\)/.test(markersSrc));
chk('markers.js renderMtfStrip pakai getIndicatorCandles', /function renderMtfStrip[\s\S]*?getIndicatorCandles\(candles\)/.test(markersSrc));
chk('chart-mode.js tanpa fetch baru', !/fetch\s*\(/.test(modeSrc));
chk('chart-mode.js punya 2 kunci localStorage', modeSrc.includes('fios_chart_mode') && modeSrc.includes('fios_indicator_source'));

chk('HTML memuat chart-mode.js setelah chart-markers.js',
    html.indexOf('/js/chart-mode.js') > html.indexOf('/js/chart-markers.js'));
chk('HTML punya 4 tombol mode', ['chart-mode-candle', 'chart-mode-ha', 'indicator-source-actual', 'indicator-source-ha']
    .every(id => html.includes('id="' + id + '"')));
const tfLines = (html.match(/^.*tf-btn.*$/gm) || []).length;
chk('HTML jumlah baris .tf-btn tetap 5', tfLines === 5, tfLines);
chk('tombol mode tidak memakai class .tf-btn', !/data-chart-mode[^>]*tf-btn|tf-btn[^>]*data-chart-mode/.test(html));
chk('CSS .chart-mode-switch & .chart-mode-badge ada', css.includes('.chart-mode-switch {') && css.includes('.chart-mode-badge {'));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);