// ==========================================================================
// FIOS Arch Layout — REGISTRY
// Menentukan layout aktif SEBELUM modul lain dievaluasi (mencegah FOUC).
// Sumber: ?layout=arch|classic → localStorage['fios_layout'] → DEFAULT_LAYOUT.
// Pola ini meniru js/theme.js (URL param + localStorage + CustomEvent).
// ==========================================================================
(function () {
    'use strict';

    var LAYOUTS = ['classic', 'arch'];
    var LS_KEY = 'fios_layout';
    // Default: layout Arch (FIOS 2.0). Layout classic tetap tersedia lewat
    // ?layout=classic atau tombol CLASSIC di command bar arch.
    var DEFAULT_LAYOUT = 'arch';

    function readParam() {
        try {
            var p = new URLSearchParams(window.location.search).get('layout');
            return (p && LAYOUTS.indexOf(p) !== -1) ? p : null;
        } catch (e) {
            return null;
        }
    }

    function readStored() {
        try {
            var v = localStorage.getItem(LS_KEY);
            return (v && LAYOUTS.indexOf(v) !== -1) ? v : null;
        } catch (e) {
            return null;
        }
    }

    function get() {
        return readParam() || readStored() || DEFAULT_LAYOUT;
    }

    function set(name) {
        if (LAYOUTS.indexOf(name) === -1) return get();
        try { localStorage.setItem(LS_KEY, name); } catch (e) { /* storage bisa diblokir */ }
        document.documentElement.setAttribute('data-layout', name);
        window.dispatchEvent(new CustomEvent('fiosLayoutChanged', { detail: { layout: name } }));
        return name;
    }

    function isArch() { return get() === 'arch'; }

    // ---------------------------------------------------------------------
    // Penemuan layout: layout Arch bersifat opt-in (?layout=arch). Agar tidak
    // perlu menghafal URL (launcher membuka "http://localhost:PORT/"), tombol
    // ganti layout disuntikkan ke sidebar layout CLASSIC — bersebelahan dengan
    // tombol tema. Tidak mengubah index.html sedikit pun.
    // ---------------------------------------------------------------------
    function injectLayoutSwitch() {
        if (isArch()) return;
        var footer = document.querySelector('.fios-sidebar-footer');
        if (!footer || footer.querySelector('#arch-layout-switch')) return;

        var btn = document.createElement('button');
        btn.id = 'arch-layout-switch';
        btn.type = 'button';
        btn.className = 'arch-switch-pill';
        btn.title = 'Buka layout Arch (FIOS 2.0): workspace 3-zona + tema Slate';
        btn.innerHTML = '<span aria-hidden="true">\u25A6</span> ARCH';
        btn.addEventListener('click', function () { window.PulseLayout.switchTo('arch'); });
        footer.insertBefore(btn, footer.firstChild);
    }

    function onReady(fn) {
        if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
        else fn();
    }

    onReady(injectLayoutSwitch);

    // Terapkan sedini mungkin — script ini dimuat sebelum theme.js / chart.js.
    document.documentElement.setAttribute('data-layout', get());

    window.PulseLayout = {
        LAYOUTS: LAYOUTS,
        DEFAULT_LAYOUT: DEFAULT_LAYOUT,
        get: get,
        set: set,
        isArch: isArch,
        // Ganti layout lalu muat ulang supaya seluruh modul produksi
        // (chart.js, broker.js, screener.js) terinisialisasi ulang bersih.
        // PENTING: parameter ?layout= pada URL selalu menang atas pilihan
        // tersimpan, jadi parameter itu HAPUS lebih dulu — bila tidak, tombol
        // ganti layout tidak akan berpengaruh saat URL memuat ?layout=.
        switchTo: function (name) {
            if (LAYOUTS.indexOf(name) === -1) return;
            set(name);
            try {
                var url = new URL(window.location.href);
                url.searchParams.delete('layout');
                window.location.replace(url.toString());
            } catch (e) {
                window.location.reload();
            }
        }
    };
})();
