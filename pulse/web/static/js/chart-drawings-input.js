// Pulse Chart Drawing Tools — 3/4 · INPUT
// Event pointer, konversi koordinat → time/price, dan aksi toolbar.
(function () {
  'use strict';

  const ST = window.PulseDrawingState;
  const R = window.PulseDrawingRender;
  const S = ST.S;

  function ensureStyle() {
    if (document.getElementById('chart-drawing-style')) return;
    const style = document.createElement('style');
    style.id = 'chart-drawing-style';
    style.textContent = '#chart-container{position:relative;}';
    document.head.appendChild(style);
  }

  // LightweightCharts 4.x memakai mousedown/touchstart, BUKAN pointerdown.
  // Pasang di document (capture): tetap hidup walau node chart dipindah Arch.
  function attachOverlay() {
    ensureStyle();
    const container = document.getElementById('chart-container');
    if (!container) return;
    const legacy = document.getElementById('drawing-overlay');
    if (legacy && legacy.parentNode) legacy.parentNode.removeChild(legacy);

    S.overlay = container;
    if (S.eventAbort) return; // idempoten: jangan pasang listener dua kali
    S.eventAbort = new AbortController();
    const signal = S.eventAbort.signal;
    document.addEventListener('mousedown', onPointerDown, { capture: true, signal });
    document.addEventListener('mousemove', onPointerMove, { capture: true, signal });
    document.addEventListener('touchstart', onPointerDown, { capture: true, passive: false, signal });
    document.addEventListener('touchmove', onPointerMove, { capture: true, passive: false, signal });
    document.addEventListener('touchcancel', cancelDraft, { capture: true, signal });
    document.addEventListener('contextmenu', (e) => {
      if (!S.activeTool) return;
      e.preventDefault();
      e.stopPropagation();
    }, { capture: true, signal });
  }

  function snapTime(ts, x) {
    const bars = window.lastFetchedCandles || [];
    let best = null;
    let bestDist = Infinity;
    if (typeof ts.timeToCoordinate === 'function') {
      bars.forEach((bar) => {
        const cx = ts.timeToCoordinate(bar.time);
        if (cx === null || cx === undefined) return;
        const dist = Math.abs(cx - x);
        if (dist < bestDist) { bestDist = dist; best = ST.normalizeTime(bar.time); }
      });
    }
    if (best !== null) return best;
    return typeof ts.coordinateToTime === 'function'
      ? ST.normalizeTime(ts.coordinateToTime(x))
      : null;
  }

  // v4.0: coordinateToPrice/priceToCoordinate ada di ISeriesApi, bukan priceScale.
  function priceFromY(y) {
    const series = ST.candleSeries();
    if (!series) return null;
    if (typeof series.coordinateToPrice === 'function') {
      const direct = series.coordinateToPrice(y);
      if (direct !== null && Number.isFinite(direct)) return direct;
    }
    if (typeof series.priceToCoordinate !== 'function') return null;

    const bars = window.lastFetchedCandles || [];
    let lo = Infinity;
    let hi = -Infinity;
    bars.forEach((bar) => {
      if (Number.isFinite(bar.low)) lo = Math.min(lo, bar.low);
      if (Number.isFinite(bar.high)) hi = Math.max(hi, bar.high);
    });
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
    for (let i = 0; i < 40; i++) {
      const mid = (lo + hi) / 2;
      const cy = series.priceToCoordinate(mid);
      if (cy === null || !Number.isFinite(cy)) return null;
      if (cy > y) lo = mid; else hi = mid;
    }
    return (lo + hi) / 2;
  }

  function eventClient(e) {
    if (e && e.touches && e.touches.length) {
      return { x: e.touches[0].clientX, y: e.touches[0].clientY };
    }
    if (e && e.changedTouches && e.changedTouches.length) {
      return { x: e.changedTouches[0].clientX, y: e.changedTouches[0].clientY };
    }
    return { x: e ? e.clientX : 0, y: e ? e.clientY : 0 };
  }

  function isInsideChart(e) {
    if (!S.overlay || !e || !e.target) return true;
    return S.overlay === e.target || S.overlay.contains(e.target);
  }

  function pointFromEvent(e) {
    const c = ST.chart();
    if (!c || !S.overlay || !isInsideChart(e)) return null;
    const ts = c.timeScale ? c.timeScale() : null;
    if (!ts) return null;
    const rect = S.overlay.getBoundingClientRect();
    const client = eventClient(e);
    const x = client.x - rect.left;
    const y = client.y - rect.top;
    const price = priceFromY(y);
    const time = snapTime(ts, x);
    if (time === null || price === null || !Number.isFinite(price)) return null;
    return { time, price };
  }

  function isValid(d) {
    if (!ST.validPoint(d.start) || !ST.validPoint(d.end)) return false;
    if (d.type === 'trend') {
      const pts = ST.trendPoints(d);
      return ST.compareTime(pts[0].time, pts[1].time) !== 0 || pts[0].value !== pts[1].value;
    }
    return true;
  }

  function onPointerDown(e) {
    if (!S.activeTool) return;
    const client = eventClient(e);
    const now = Date.now();
    const key = Math.round(client.x) + ':' + Math.round(client.y);
    if (now - S.lastDownAt < 350 && key === S.lastDownKey) return;

    const point = pointFromEvent(e);
    if (!point) return;

    S.lastDownAt = now;
    S.lastDownKey = key;
    S.lastPoint = { time: point.time, price: point.price, clientX: client.x, clientY: client.y };
    S.eventCount += 1;
    e.preventDefault();
    if (e.stopPropagation) e.stopPropagation();

    if (!S.draft) {
      S.draft = { type: S.activeTool, start: point, end: point };
      R.refreshPreview();
      updateButtons();
      return;
    }
    const item = { type: S.draft.type, start: S.draft.start, end: point };
    R.destroyRender(S.draft);
    S.draft = null;
    if (isValid(item)) {
      S.items.push(item);
      R.renderItem(S.items[S.items.length - 1]);
      ST.saveItems();
    }
    updateButtons();
  }

  function onPointerMove(e) {
    if (!S.activeTool || !S.draft) return;
    const point = pointFromEvent(e);
    if (!point) return;
    const client = eventClient(e);
    S.lastPoint = { time: point.time, price: point.price, clientX: client.x, clientY: client.y };
    S.eventCount += 1;
    S.draft.end = point;
    R.refreshPreview();
  }

  function cancelDraft() {
    if (!S.draft) return;
    R.destroyRender(S.draft);
    S.draft = null;
    updateButtons();
  }

  function updateButtons() {
    document.querySelectorAll('[data-draw-tool]').forEach((btn) => {
      const on = btn.getAttribute('data-draw-tool') === S.activeTool;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    if (S.overlay) S.overlay.style.cursor = S.activeTool ? 'crosshair' : '';
  }

  function setDrawingTool(tool) {
    if (tool !== 'fib' && tool !== 'trend') return;
    cancelDraft();
    S.activeTool = S.activeTool === tool ? null : tool;
    updateButtons();
  }

  function clearDrawingTools() {
    cancelDraft();
    S.items.forEach(R.destroyRender);
    S.items = [];
    ST.saveItems();
    updateButtons();
  }

  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const target = e.target;
    const tag = target && target.tagName ? target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || (target && target.isContentEditable)) return;
    if (e.key === 'Escape') { cancelDraft(); return; }
    if (e.key === 'f' || e.key === 'F') { setDrawingTool('fib'); return; }
    if (e.key === 't' || e.key === 'T') setDrawingTool('trend');
  });

  window.PulseDrawingInput = {
    attachOverlay: attachOverlay,
    updateButtons: updateButtons,
    setDrawingTool: setDrawingTool,
    clearDrawingTools: clearDrawingTools,
    cancelDraft: cancelDraft
  };
})();
