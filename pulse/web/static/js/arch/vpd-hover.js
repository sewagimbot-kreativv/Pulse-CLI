// ==========================================================================
// FIOS Arch Layout · VPD RAIL HOVER
// Penanda posisi histogram flow per hari: bulatan di bar terakhir (HARI INI)
// dan bulatan yang mengikuti pointer rail / crosshair chart.
// TIDAK menghitung indikator — hanya memakai bar yang sudah digambar vpd-rail.js.
// ==========================================================================
(function () {
    'use strict';

    var railAttached = false, subscribed = false, handler = null, tries = 0, timer = null;

    function api() { return window.PulseVpdRail || null; }

    // x rail (viewBox) → bar terdekat yang sudah punya koordinat.
    function onMove(event) {
        var rail = api();
        if (!rail || !event) return;
        var el = rail.svg();
        var bars = rail.bars() || [];
        if (!el || !bars.length) return;
        var rect = el.getBoundingClientRect();
        if (!rect.width) return;
        var vb = Number((el.getAttribute('viewBox') || '').split(' ')[2]) || rect.width;
        var x = (event.clientX - rect.left) * vb / rect.width;
        var best = null, bestD = Infinity;
        for (var i = 0; i < bars.length; i++) {
            var d = Math.abs(bars[i].x - x);
            if (d < bestD) { bestD = d; best = bars[i]; }
        }
        if (best && bestD <= 12) rail.setHover(best.point, 'rail');
        else rail.clearHover();
    }

    function attachRail() {
        var el = api() && api().svg();
        if (!el || railAttached) return;
        el.addEventListener('mousemove', onMove);
        el.addEventListener('mouseleave', function () {
            var rail = api();
            if (rail) rail.clearHover();
        });
        railAttached = true;
    }

    // Crosshair chart → rail. Rail yang sedang di-hover tidak ditimpa.
    function attachCrosshair() {
        var rail = api();
        var chart = window.chart;
        if (!rail || !chart || subscribed || typeof chart.subscribeCrosshairMove !== 'function') return;
        handler = function (param) {
            if (rail.hoverFrom() === 'rail') return;
            if (!param || !param.time) { rail.clearHover(); return; }
            var point = rail.pointForTime(param.time);
            if (point) rail.setHover(point, 'chart');
            else rail.clearHover();
        };
        try {
            chart.subscribeCrosshairMove(handler);
            subscribed = true;
        } catch (err) { subscribed = false; }
    }

    function init() {
        attachRail();
        attachCrosshair();
        if (!subscribed && tries++ < 40) {
            timer = setTimeout(init, 250);
        } else if (timer) {
            clearTimeout(timer);
            timer = null;
        }
    }

    init();
    window.PulseVpdRailHover = { init: init };
})();
