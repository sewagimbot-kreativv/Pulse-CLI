// ==========================================================================
// FIOS Arch Layout · WATCHLIST RAIL (dapat diedit)
//
// Daftar disimpan di localStorage['fios_arch_watchlist_v1'].
// Sebelum pengguna mengedit apa pun, isi rail mengikuti SUMBER SERVER (preset
// "watchlist" pada tabel screener), lalu jatuh ke dropdown saran cepat
// produksi — jadi tidak ada daftar emiten yang dipaku di kode.
//
// Harga: tabel screener produksi (nol biaya tambahan) → ticker yang belum
// tercakup diambil satu per satu dari /api/history?period=5d (ringan, berurutan,
// maksimum MAX_FETCH per siklus) agar daftar pribadi tetap punya harga nyata.
// ==========================================================================
(function () {
    'use strict';

    var LS_KEY = 'fios_arch_watchlist_v1';

    // Penyedia harga dipisah ke js/arch/quotes.js (satu tanggung jawab per file).
    function QP() { return window.PulseArchQuotes || null; }

    function byId(id) { return document.getElementById(id); }
    function isCode(t) { return /^[A-Z]{4}$/.test(String(t || '')); }
    function normalize(t) { return String(t || '').toUpperCase().replace(/[^A-Z]/g, '').slice(0, 4); }
    function isIndexTicker(t) { return ['IHSG', 'LQ45', 'IDX30', 'JII'].indexOf(t) !== -1; }

    // ---------------------------------------------------------------- STORE --
    function readStored() {
        try {
            var raw = localStorage.getItem(LS_KEY);
            if (!raw) return null;
            var arr = JSON.parse(raw);
            if (!Array.isArray(arr)) return null;
            return arr.map(normalize).filter(isCode);
        } catch (e) { return null; }
    }

    function writeStored(list) {
        try { localStorage.setItem(LS_KEY, JSON.stringify(list)); } catch (e) { /* storage bisa diblokir */ }
    }

    function clearStored() {
        try { localStorage.removeItem(LS_KEY); } catch (e) { /* noop */ }
    }

    // ---------------------------------------------- SUMBER DAFTAR (SERVER) --
    // Daftar default = preset "watchlist" milik server (⭐ Watchlist Utama),
    // diambil lewat API oleh js/arch/quotes.js — BUKAN dari isi tabel screener
    // (tabel menampilkan universe terpilih & sebagian barisnya bertanda ikon,
    // sehingga tidak bisa diandalkan sebagai daftar kode) dan BUKAN dari daftar
    // emiten yang dipaku di markup.
    function isUserList() { return readStored() !== null; }

    function currentList() {
        var stored = readStored();
        if (stored !== null) return stored;       // daftar milik pengguna
        var fromServer = QP() ? QP().serverWatchlist() : null;
        // null = API belum menjawab → kembalikan kosong supaya rail menampilkan
        // status "memuat", bukan daftar sementara yang berbeda dari server.
        return fromServer || [];
    }

    // ---------------------------------------------------------- RENDER -----
    function esc(s) {
        return String(s === null || s === undefined ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function build() {
        var host = byId('arch-rail-list');
        if (!host) return;

        var list = currentList();
        var tq = QP() ? QP().tableQuotes() : {};
        var symEl = byId('symbol-display');
        var active = ((symEl && symEl.textContent) || '').trim().toUpperCase();
        syncHeaderAdd();

        var countEl = byId('arch-wl-count');
        if (countEl) {
            countEl.textContent = String(list.length);
            countEl.title = isUserList() ? 'Daftar Anda (dapat diedit)' : 'Daftar server (belum diedit)';
            countEl.classList.toggle('is-user', isUserList());
        }

        if (!list.length) {
            var loading = QP() && !QP().isServerLoaded() && !isUserList();
            host.innerHTML = '<div class="arch-rail-empty">' + (loading
                ? 'Memuat daftar watchlist dari server\u2026'
                : 'Watchlist kosong.<br>Klik <b>\uFF0B</b> untuk menambah kode emiten, ' +
                  'atau <b>\u21BA</b> untuk memuat kembali daftar dari server.') + '</div>';
            return;
        }

        host.innerHTML = list.map(function (t) {
            var qq = tq[t] || (QP() ? QP().get(t) : null) || null;
            var price = qq ? qq.price : '\u2014';
            var chg = qq ? qq.chg : '\u2014';
            var pos = qq ? qq.pos : true;
            return '<div class="arch-rail-item' + (t === active ? ' is-active' : '') + '"' +
                ' data-ticker="' + t + '" role="button" tabindex="0">' +
                '<span class="arch-rail-main"><span class="arch-rail-dot ' + (pos ? 'pos' : 'neg') + '"></span>' +
                '<span class="arch-rail-sym">' + t + '</span></span>' +
                '<span class="arch-rail-num">' + esc(price) +
                '<div class="arch-rail-chg ' + (pos ? 'pos' : 'neg') + '">' + esc(chg) + '</div></span>' +
                '<button type="button" class="arch-rail-del" data-del="' + t + '"' +
                ' title="Hapus ' + t + ' dari watchlist" aria-label="Hapus ' + t + '">\u00D7</button>' +
                '</div>';
        }).join('');
    }

    function toast(msg) {
        if (typeof window.showToast === 'function') window.showToast(msg);
    }

    // ----------------------------------------------------------- ACTIONS ---
    function addTicker(raw) {
        var t = normalize(raw);
        if (!isCode(t)) return { ok: false, msg: 'Kode harus 4 huruf (mis. ANTM)' };
        var list = currentList().slice();
        if (list.indexOf(t) !== -1) return { ok: false, msg: t + ' sudah ada di watchlist' };
        if (list.length >= 24) return { ok: false, msg: 'Maksimum 24 emiten' };
        list.push(t);
        writeStored(list);
        build();
        if (QP()) QP().ensure(list, build);
        toast('\u2605 ' + t + ' ditambahkan ke watchlist');
        return { ok: true, msg: t + ' ditambahkan' };
    }

    function removeTicker(t) {
        var list = currentList().slice();
        var i = list.indexOf(t);
        if (i === -1) return false;
        list.splice(i, 1);
        writeStored(list);
        build();
        toast('\u2715 ' + t + ' dihapus dari watchlist');
        return true;
    }

    function resetToServer() {
        clearStored();
        build();
        if (QP()) QP().ensure(currentList(), build);
        toast('\u21BA Watchlist kembali ke daftar server');
    }

    function toggleAddRow(show) {
        var row = byId('arch-wl-add-row');
        var input = byId('arch-wl-input');
        if (!row) return;
        var open = (show === undefined) ? row.hasAttribute('hidden') : !!show;
        if (open) {
            row.removeAttribute('hidden');
            if (input) { input.value = ''; input.focus(); }
        } else {
            row.setAttribute('hidden', '');
        }
    }

    // ------------------------------------------------- HEADER QUICK ADD -----
    // Tombol "+" satu klik di samping ticker pada header chart: menambahkan
    // emiten AKTIF ke watchlist tanpa mengetik kode. Saat sudah tersimpan,
    // tombol berubah menjadi "✓" dan klik berikutnya menghapus (manual).
    function activeTicker() {
        var symEl = byId('symbol-display');
        return normalize((symEl && symEl.textContent) || '');
    }

    function ensureHeaderButton() {
        var symEl = byId('symbol-display');
        if (!symEl || !symEl.parentNode) return null;
        var btn = byId('arch-header-add');
        if (!btn) {
            btn = document.createElement('button');
            btn.type = 'button';
            btn.id = 'arch-header-add';
            btn.className = 'arch-header-add';
            btn.addEventListener('click', function () {
                var t = activeTicker();
                if (!isCode(t)) { toast('Ticker aktif belum valid untuk watchlist'); return; }
                if (currentList().indexOf(t) !== -1) removeTicker(t);
                else addTicker(t);
            });
            symEl.parentNode.insertBefore(btn, symEl.nextSibling);
        }
        return btn;
    }

    function syncHeaderAdd() {
        // Hanya aktif pada layout arch (rail watchlist ada).
        if (!byId('arch-rail-list')) return;
        var btn = ensureHeaderButton();
        if (!btn) return;
        var t = activeTicker();
        var saved = isCode(t) && currentList().indexOf(t) !== -1;
        btn.textContent = saved ? '\u2713' : '\uFF0B';
        btn.classList.toggle('is-saved', saved);
        btn.setAttribute('aria-pressed', saved ? 'true' : 'false');
        btn.title = saved
            ? 'Hapus ' + t + ' dari watchlist (sudah tersimpan)'
            : 'Tambah ' + (t || 'emiten aktif') + ' ke watchlist';
        btn.setAttribute('aria-label', btn.title);
    }

    // ---------------------------------------------------------------- INIT --
    // Ambil daftar default dari server, lalu bangun ulang & lengkapi harga.
    function loadServerThenBuild() {
        var qp = QP();
        if (!qp) return;
        qp.loadServerWatchlist().then(function () {
            if (!isUserList()) build();
            qp.ensure(currentList(), build);
        });
    }

    function refresh() {
        build();
        loadServerThenBuild();
    }

    function init() {
        var host = byId('arch-rail-list');
        if (host) {
            // Delegasi: baris dibangun ulang terus, listener di kontainer bertahan.
            host.addEventListener('click', function (ev) {
                var del = ev.target.closest ? ev.target.closest('.arch-rail-del') : null;
                if (del) {
                    ev.stopPropagation();
                    removeTicker(del.getAttribute('data-del'));
                    return;
                }
                var item = ev.target.closest ? ev.target.closest('.arch-rail-item') : null;
                if (item) {
                    var t = item.getAttribute('data-ticker');
                    if (t && typeof window.selectQuickStock === 'function') window.selectQuickStock(t);
                }
            });
        }

        var addBtn = byId('arch-wl-add');
        if (addBtn) addBtn.addEventListener('click', function () { toggleAddRow(); });

        var resetBtn = byId('arch-wl-reset');
        if (resetBtn) resetBtn.addEventListener('click', resetToServer);

        var input = byId('arch-wl-input');
        var saveBtn = byId('arch-wl-save');

        function submit() {
            if (!input) return;
            var res = addTicker(input.value);
            if (res.ok) {
                input.value = '';
                toggleAddRow(false);
            } else {
                input.value = '';
                input.placeholder = res.msg;
                input.focus();
            }
        }

        if (input) {
            input.addEventListener('keydown', function (ev) {
                if (ev.key === 'Enter') { ev.preventDefault(); submit(); }
                else if (ev.key === 'Escape') { ev.preventDefault(); toggleAddRow(false); }
            });
        }
        if (saveBtn) saveBtn.addEventListener('click', submit);

        build();
        if (host) syncHeaderAdd();

        // Tabel screener & simbol aktif diisi produksi secara asinkron.
        var tbody = byId('screener-matrix-tbody');
        if (tbody && typeof MutationObserver === 'function') {
            new MutationObserver(function () { build(); }).observe(tbody, { childList: true, subtree: true });
        }
        var dd = byId('stock-picker-dropdown');
        if (dd && typeof MutationObserver === 'function') {
            new MutationObserver(function () { build(); }).observe(dd, { childList: true, subtree: true });
        }
        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { build(); }).observe(sym, { childList: true, subtree: true });
        }

        loadServerThenBuild();
    }

    window.PulseArchWatchlist = {
        init: init,
        refresh: refresh,
        addTicker: addTicker,
        removeTicker: removeTicker,
        resetToServer: resetToServer,
        currentList: currentList,
        isUserList: isUserList
    };
})();
