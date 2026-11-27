// Pulse Chart Drawing Tools — 1/4 · STATE
// Satu sumber state, konstanta, storage, dan derivasi waktu/harga.
(function () {
  'use strict';

  const STORAGE_KEY = 'pulse:chart-drawings:v1';
  const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
  const COLOR_FIB = '#c8f526';
  const COLOR_FIB_BASE = '#d9dee8';
  const COLOR_TREND = '#7ab8ff';

  // State mutable tunggal; modul lain memakai objek yang SAMA.
  const S = {
    activeTool: null,
    draft: null,
    items: [],
    overlay: null,
    contextKey: '',
    eventCount: 0,
    lastPoint: null,
    lastDownAt: 0,
    lastDownKey: '',
    eventAbort: null
  };

  function chart() { return window.chart || null; }
  function candleSeries() { return window.candleSeries || null; }
  function storage() { try { return window.localStorage; } catch (e) { return null; } }

  function currentKey() {
    const ticker = window.activeSingleTicker || 'IHSG';
    const period = window.activeChartPeriod || window.currentPeriod || '1day';
    return ticker + '|' + period;
  }

  function readAll() {
    const store = storage();
    if (!store) return {};
    try {
      const parsed = JSON.parse(store.getItem(STORAGE_KEY) || '{}');
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (e) { return {}; }
  }

  function writeAll(all) {
    const store = storage();
    if (!store) return;
    try { store.setItem(STORAGE_KEY, JSON.stringify(all)); } catch (e) {}
  }

  function validPoint(p) {
    return Boolean(p) &&
      (typeof p.time === 'string' || Number.isFinite(p.time)) &&
      Number.isFinite(p.price);
  }

  function validStored(d) {
    return Boolean(d) && (d.type === 'fib' || d.type === 'trend') &&
      validPoint(d.start) && validPoint(d.end);
  }

  function cloneItem(d) {
    return {
      type: d.type,
      start: { time: d.start.time, price: d.start.price },
      end: { time: d.end.time, price: d.end.price }
    };
  }

  function loadItems() {
    const all = readAll();
    const list = all[currentKey()];
    return Array.isArray(list) ? list.filter(validStored).map(cloneItem) : [];
  }

  function saveItems() {
    const all = readAll();
    all[currentKey()] = S.items.map(cloneItem);
    writeAll(all);
  }

  function compareTime(a, b) {
    if (a === b) return 0;
    if (typeof a === 'number' && typeof b === 'number') return a - b;
    return String(a) < String(b) ? -1 : 1;
  }

  function nextDay(value) {
    const d = new Date(value);
    if (!Number.isNaN(d.getTime())) {
      d.setUTCDate(d.getUTCDate() + 1);
      return d.toISOString().slice(0, 10);
    }
    return String(value) + '#';
  }

  function trendPoints(d) {
    let a = { time: d.start.time, value: d.start.price };
    let b = { time: d.end.time, value: d.end.price };
    if (a.time === b.time) {
      const bars = window.lastFetchedCandles || [];
      const idx = bars.findIndex((c) => c.time === a.time);
      if (idx >= 0 && bars[idx + 1]) b.time = bars[idx + 1].time;
      else b.time = typeof a.time === 'number' ? a.time + 1 : nextDay(a.time);
    }
    return compareTime(a.time, b.time) <= 0 ? [a, b] : [b, a];
  }

  function pct(ratio) {
    if (ratio === 0) return '0%';
    if (ratio === 1) return '100%';
    return (ratio * 100).toFixed(1).replace('.', ',') + '%';
  }

  function fibPrice(d, ratio) {
    return d.start.price + (d.end.price - d.start.price) * ratio;
  }

  function dashedStyle() {
    return window.LightweightCharts && window.LightweightCharts.LineStyle
      ? window.LightweightCharts.LineStyle.Dashed
      : 2;
  }

  // coordinateToTime() dapat mengembalikan BusinessDay; validPoint/setData
  // hanya menerima string 'YYYY-MM-DD' atau angka UTC.
  function normalizeTime(value) {
    if (value && typeof value === 'object' &&
        Number.isFinite(value.year) && Number.isFinite(value.month) && Number.isFinite(value.day)) {
      return value.year + '-' + String(value.month).padStart(2, '0') +
        '-' + String(value.day).padStart(2, '0');
    }
    return value;
  }

  window.PulseDrawingState = {
    S: S,
    FIB_LEVELS: FIB_LEVELS,
    COLOR_FIB: COLOR_FIB,
    COLOR_FIB_BASE: COLOR_FIB_BASE,
    COLOR_TREND: COLOR_TREND,
    chart: chart,
    candleSeries: candleSeries,
    currentKey: currentKey,
    loadItems: loadItems,
    saveItems: saveItems,
    validPoint: validPoint,
    compareTime: compareTime,
    trendPoints: trendPoints,
    pct: pct,
    fibPrice: fibPrice,
    dashedStyle: dashedStyle,
    normalizeTime: normalizeTime
  };
})();
