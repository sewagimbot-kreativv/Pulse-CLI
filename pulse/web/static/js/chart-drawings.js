// Pulse Chart Drawing Tools — 4/4 · CONTROLLER
// Dipanggil chart.js lewat window.PulseDrawingTools (onChartReady/onDataLoaded).
(function () {
  'use strict';

  const ST = window.PulseDrawingState;
  const R = window.PulseDrawingRender;
  const I = window.PulseDrawingInput;
  const S = ST.S;

  function onChartReady() {
    R.clearRendered();
    I.attachOverlay();
    S.contextKey = ST.currentKey();
    S.items = ST.loadItems();
    R.rebuildAll();
  }

  function onDataLoaded() {
    R.clearRendered();
    I.attachOverlay();
    S.contextKey = ST.currentKey();
    S.items = ST.loadItems();
    R.rebuildAll();
  }

  function debugState() {
    return {
      attached: Boolean(S.overlay),
      target: S.overlay ? (S.overlay.id || S.overlay.className || S.overlay.tagName) : null,
      activeTool: S.activeTool,
      eventCount: S.eventCount,
      lastPoint: S.lastPoint,
      drawings: S.items.length,
      draft: Boolean(S.draft)
    };
  }

  window.setDrawingTool = I.setDrawingTool;
  window.clearDrawingTools = I.clearDrawingTools;
  window.PulseDrawingTools = {
    onChartReady: onChartReady,
    onDataLoaded: onDataLoaded,
    setTool: I.setDrawingTool,
    clear: I.clearDrawingTools,
    cancel: I.cancelDraft,
    debug: debugState
  };

  I.updateButtons();
  I.attachOverlay();
})();
