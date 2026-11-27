// Pulse Chart Drawing Tools — 2/4 · RENDER
// Hanya membuat/menghapus price line & line series. Tidak menyimpan state.
(function () {
  'use strict';

  const ST = window.PulseDrawingState;
  const S = ST.S;

  function buildPriceLines(d) {
    const series = ST.candleSeries();
    if (!series || typeof series.createPriceLine !== 'function') return [];
    return ST.FIB_LEVELS.map((ratio, i) => {
      const base = i === 0 || i === ST.FIB_LEVELS.length - 1;
      return series.createPriceLine({
        price: ST.fibPrice(d, ratio),
        color: base ? ST.COLOR_FIB_BASE : ST.COLOR_FIB,
        lineWidth: 1,
        lineStyle: base ? 0 : ST.dashedStyle(),
        axisLabelVisible: true,
        title: ST.pct(ratio)
      });
    });
  }

  function buildTrendSeries(d) {
    const c = ST.chart();
    if (!c) return null;
    const opts = {
      color: ST.COLOR_TREND,
      lineWidth: 2,
      title: 'TREND',
      lastValueVisible: false,
      priceLineVisible: false,
      crosshairMarkerVisible: false
    };
    let series = null;
    if (typeof c.addLineSeries === 'function') series = c.addLineSeries(opts);
    else if (typeof c.addSeries === 'function' && window.LightweightCharts && window.LightweightCharts.LineSeries) {
      series = c.addSeries(window.LightweightCharts.LineSeries, opts);
    }
    if (series) {
      try { series.setData(ST.trendPoints(d)); } catch (e) {}
    }
    return series;
  }

  function destroyRender(d) {
    if (!d) return;
    if (d._lines) {
      const series = ST.candleSeries();
      d._lines.forEach((line) => {
        try {
          if (series && typeof series.removePriceLine === 'function') series.removePriceLine(line);
        } catch (e) {}
      });
      d._lines = null;
    }
    if (d._series) {
      try { if (ST.chart()) ST.chart().removeSeries(d._series); } catch (e) {}
      d._series = null;
    }
  }

  function renderItem(d) {
    destroyRender(d);
    if (d.type === 'fib') d._lines = buildPriceLines(d);
    else d._series = buildTrendSeries(d);
  }

  function refreshPreview() {
    if (!S.draft) return;
    if (S.draft.type === 'fib') {
      if (!S.draft._lines) S.draft._lines = buildPriceLines(S.draft);
      S.draft._lines.forEach((line, i) => {
        try { line.applyOptions({ price: ST.fibPrice(S.draft, ST.FIB_LEVELS[i]) }); } catch (e) {}
      });
    } else {
      if (!S.draft._series) S.draft._series = buildTrendSeries(S.draft);
      if (S.draft._series) {
        try { S.draft._series.setData(ST.trendPoints(S.draft)); } catch (e) {}
      }
    }
  }

  function clearRendered() {
    S.items.forEach(destroyRender);
    if (S.draft) destroyRender(S.draft);
    S.draft = null;
  }

  function rebuildAll() {
    S.items.forEach(renderItem);
    refreshPreview();
    if (window.PulseDrawingInput) window.PulseDrawingInput.updateButtons();
  }

  window.PulseDrawingRender = {
    buildPriceLines: buildPriceLines,
    buildTrendSeries: buildTrendSeries,
    destroyRender: destroyRender,
    renderItem: renderItem,
    refreshPreview: refreshPreview,
    clearRendered: clearRendered,
    rebuildAll: rebuildAll
  };
})();
