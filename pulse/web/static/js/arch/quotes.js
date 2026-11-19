// ==========================================================================
// FIOS Arch Layout · QUOTE PROVIDER
// Satu tempat untuk mendapatkan harga/Δ% watchlist:
//   1. Tabel screener produksi  → instan, nol request.
//   2. /api/history?period=5d   → hanya untuk ticker yang belum tercakup,
//      diambil BERURUTAN (maks MAX_FETCH per siklus) supaya tidak membanjiri
//      server; setiap hasil memanggil onUpdate() agar rail menyegarkan baris.
// Tidak ada angka yang dikarang: bila kedua sumber gagal → nilai kosong.
// ==========================================================================
(function () {
    'use strict';

    var MAX_FETCH = 10;
    var cache = {};        // ticker -> { price, chg, pos, src }
    var missMarked = {};   // sudah dicoba, gagal → jangan ulang tiap render
    var busy = false;
    var gen = 0;

    function isCode(t) { return /^[A-Z]{4}$/.test(String(t || '')); }
    function normalize(t) { return String(t || '').toUpperCase().replace(/[^A-Z]/g, '').slice(0, 4); }
    function isIndexTicker(t) { return ['IHSG', 'LQ45', 'IDX30', 'JII'].indexOf(t) !== -1; }

    function fmtPrice(v, ticker) {
        var n = Number(v);
        if (!isFinite(n) || n <= 0) return '\u2014';
        if (isIndexTicker(ticker)) {
            return n.toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        }
        return Math.round(n).toLocaleString('id-ID');
    }

    // Harga dari tabel screener produksi (teks sel dipakai apa adanya).
    function tableQuotes() {
        var map = {};
        Array.prototype.forEach.call(document.querySelectorAll('#screener-matrix-tbody tr'), function (tr) {
            var td = tr.querySelectorAll('td');
            if (td.length < 3) return;
            var t = normalize((td[0].textContent || '').trim().split(/\s+/)[0]);
            if (!isCode(t)) return;
            var chg = (td[2].textContent || '').trim();
            map[t] = {
                price: (td[1].textContent || '').trim(),
                chg: chg || '\u2014',
                pos: !chg.startsWith('-'),
                src: 'table'
            };
        });
        return map;
    }

    function fetchQuote(ticker) {
        return fetch('/api/history?ticker=' + encodeURIComponent(ticker) + '&period=5d')
            .then(function (r) { return r.json(); })
            .then(function (j) {
                var d = (j && j.data) || [];
                if (!d.length) return null;
                var last = Number(d[d.length - 1].close);
                var prev = d.length > 1 ? Number(d[d.length - 2].close) : null;
                if (!isFinite(last) || last <= 0) return null;
                var chg = (prev && isFinite(prev) && prev > 0) ? ((last - prev) / prev) * 100 : null;
                return {
                    price: fmtPrice(last, ticker),
                    chg: chg === null ? '\u2014' : (chg >= 0 ? '+' : '') + chg.toFixed(2) + '%',
                    pos: chg === null ? true : chg >= 0,
                    src: 'history'
                };
            })
            .catch(function () { return null; });
    }

    function get(ticker) { return cache[ticker] || null; }

    // Daftar default: preset "watchlist" milik server (⭐ Watchlist Utama) — satu
    // panggilan yang sekaligus memberi ticker + harga + Δ%, sehingga rail tidak
    // bergantung pada apa yang kebetulan sedang tampil di tabel screener.
    var serverList = null;
    var serverLoaded = false;

    function loadServerWatchlist() {
        if (serverLoaded) return Promise.resolve(serverList || []);
        return fetch('/api/screener/matrix?preset=watchlist&refresh=false')
            .then(function (r) { return r.json(); })
            .then(function (j) {
                var rows = (j && j.results) || [];
                var list = [];
                rows.forEach(function (row) {
                    var t = normalize(row && row.ticker);
                    if (!isCode(t)) return;
                    if (list.indexOf(t) === -1) list.push(t);
                    var price = Number(row.price);
                    var chg = Number(row.change_pct);
                    if (isFinite(price) && price > 0) {
                        cache[t] = {
                            price: fmtPrice(price, t),
                            chg: isFinite(chg) ? (chg >= 0 ? '+' : '') + chg.toFixed(2) + '%' : '\u2014',
                            pos: isFinite(chg) ? chg >= 0 : true,
                            src: 'server'
                        };
                    }
                });
                serverList = list;
                serverLoaded = true;
                return list;
            })
            .catch(function () {
                serverLoaded = true;
                serverList = [];
                return [];
            });
    }

    function serverWatchlist() { return serverList; }
    function isServerLoaded() { return serverLoaded; }

    // Ambil harga yang belum ada. Berurutan + dibatasi agar server tetap aman.
    function ensure(list, onUpdate) {
        var myGen = ++gen;
        if (busy) return;
        var table = tableQuotes();
        var missing = list.filter(function (t) {
            return !table[t] && !cache[t] && !missMarked[t];
        }).slice(0, MAX_FETCH);
        if (!missing.length) return;
        busy = true;

        (function next(i) {
            if (i >= missing.length) { busy = false; return; }
            if (myGen !== gen) { busy = false; return; } // daftar berubah → batalkan
            fetchQuote(missing[i]).then(function (q) {
                if (q) cache[missing[i]] = q; else missMarked[missing[i]] = true;
                if (myGen === gen && typeof onUpdate === 'function') onUpdate();
                next(i + 1);
            });
        })(0);
    }

    window.PulseArchQuotes = {
        MAX_FETCH: MAX_FETCH,
        tableQuotes: tableQuotes,
        fetchQuote: fetchQuote,
        fmtPrice: fmtPrice,
        get: get,
        ensure: ensure,
        loadServerWatchlist: loadServerWatchlist,
        serverWatchlist: serverWatchlist,
        isServerLoaded: isServerLoaded
    };
})();
