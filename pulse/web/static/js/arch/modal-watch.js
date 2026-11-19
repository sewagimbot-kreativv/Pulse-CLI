// ==========================================================================
// FIOS Arch Layout · MODAL ELAPSED WATCH
// Screener Funnel bisa berjalan puluhan detik sampai beberapa menit (vote antar
// preset + verifikasi engine + SAPTA). Modal hanya menampilkan SATU pesan statis,
// sehingga layar terlihat "macet" walau prosesnya berjalan normal.
//
// Modul ini menambahkan penghitung waktu berjalan di kepala modal Funnel dan
// Radar Scalper, berwarna bertahap (aman → perhatian → lewat batas), tanpa
// menyentuh kode produksi: elemennya disuntikkan ke header modal yang sudah ada.
// ==========================================================================
(function () {
    'use strict';

    var TARGETS = ['funnel-modal', 'scalper-radar-modal'];
    var timers = {};

    function byId(id) { return document.getElementById(id); }

    function ensureBadge(modal) {
        var header = modal.querySelector('.scalper-radar-header');
        if (!header) return null;
        var badge = header.querySelector('.arch-modal-elapsed');
        if (!badge) {
            badge = document.createElement('span');
            badge.className = 'arch-modal-elapsed';
            badge.setAttribute('role', 'timer');
            header.appendChild(badge);
        }
        return badge;
    }

    function start(id) {
        var modal = byId(id);
        if (!modal) return;
        var badge = ensureBadge(modal);
        if (!badge) return;

        var t0 = Date.now();
        function paint() {
            var s = Math.round((Date.now() - t0) / 1000);
            badge.textContent = '\u23F1 ' + s + 's';
            badge.setAttribute('data-level', s >= 240 ? 'danger' : (s >= 90 ? 'warn' : 'ok'));
        }
        paint();
        clearInterval(timers[id]);
        timers[id] = setInterval(paint, 1000);
    }

    function stop(id) {
        clearInterval(timers[id]);
        timers[id] = null;
        var modal = byId(id);
        var badge = modal ? modal.querySelector('.arch-modal-elapsed') : null;
        if (badge) badge.textContent = '';
    }

    function isOpen(modal) {
        var d = modal.style.display;
        return !!(d && d !== 'none');
    }

    function watch(id) {
        var modal = byId(id);
        if (!modal || typeof MutationObserver !== 'function') return;
        var wasOpen = isOpen(modal);

        function check() {
            var open = isOpen(modal);
            if (open === wasOpen) return;
            wasOpen = open;
            if (open) start(id); else stop(id);
        }

        new MutationObserver(check).observe(modal, { attributes: true, attributeFilter: ['style'] });
        if (wasOpen) start(id);
    }

    function init() { TARGETS.forEach(watch); }

    window.PulseArchModalWatch = { init: init };
})();
