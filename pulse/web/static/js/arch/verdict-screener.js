/* ==========================================================================
   FIOS Verdict Screener — panel pencarian BUY/WAIT/AVOID di bawah Screener Matrix.
   Sumber data: /api/screener/verdicts (orchestrator, single source of truth).
   ========================================================================== */
(function () {
    'use strict';

    var byId = function (id) { return document.getElementById(id); };
    var state = {
        rows: [], filter: 'ALL', query: '', selected: -1, loaded: false,
        universe: [], notice: '', cacheAge: null, summary: null
    };

    function esc(value) {
        return String(value === null || value === undefined ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function fmtPrice(value) {
        if (value === null || value === undefined || !isFinite(Number(value))) return '—';
        return Number(value).toLocaleString('id-ID', { maximumFractionDigits: 0 });
    }

    function tone(verdict) {
        if (verdict === 'BUY') return 'buy';
        if (verdict === 'AVOID') return 'avoid';
        return 'wait';
    }

    // Panel HANYA dibuat di dalam dock screener (#arch-screener-slot), di bawah
    // kartu Screener Matrix. Bila slot belum ada, kembalikan null — jangan
    // menempel ke body agar tidak muncul di luar layout.
    function host() {
        var existing = byId('arch-verdict-screener');
        if (existing) return existing;
        var slot = byId('arch-screener-slot');
        if (!slot) return null;
        var el = document.createElement('section');
        el.id = 'arch-verdict-screener';
        el.className = 'vs-panel';
        slot.appendChild(el);
        return el;
    }

    function build() {
        var el = host();
        if (!el) return false;
        if (el.dataset.built === '1') return true;
        el.dataset.built = '1';
        el.innerHTML = '' +
            '<div class="vs-head">' +
            '<div class="vs-title">VERDICT SCREENER <span class="vs-sub" id="vs-progress">Memuat…</span></div>' +
            '<div class="vs-search-wrap">' +
            '<span class="vs-search-icon">⌕</span>' +
            '<input id="vs-search" type="text" autocomplete="off" spellcheck="false" ' +
            'placeholder="Cari indeks / kode emiten (IHSG, BBCA, ANTM)…" ' +
            'aria-label="Cari emiten" />' +
            '<button type="button" id="vs-refresh" title="Hitung ulang verdict">↻</button>' +
            '</div>' +
            '<div class="vs-add-row">' +
            '<select id="vs-wl-select" aria-label="Tambah emiten dari watchlist">' +
            '<option value="">＋ Dari watchlist…</option>' +
            '</select>' +
            '<button type="button" id="vs-wl-all" title="Tambah semua watchlist ke universe verdict">SEMUA</button>' +
            '</div></div>' +
            '<div class="vs-chips" role="group" aria-label="Filter verdict">' +
            ['ALL', 'STRONG', 'BUY', 'WAIT', 'AVOID'].map(function (v) {
                return '<button type="button" class="vs-chip' + (v === 'ALL' ? ' is-active' : '') +
                    '" data-verdict="' + v + '">' + v + '</button>';
            }).join('') +
            '</div>' +
            '<div class="vs-list" id="vs-list" role="listbox"></div>' +
            '<div class="vs-foot" id="vs-foot"></div>';

        byId('vs-search').addEventListener('input', function (e) {
            state.query = String(e.target.value || '').toLowerCase().trim();
            state.selected = -1;
            paint();
        });
        byId('vs-search').addEventListener('keydown', function (e) {
            var visible = visibleRows();
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                if (!visible.length) return;
                state.selected = e.key === 'ArrowDown'
                    ? Math.min(visible.length - 1, state.selected + 1)
                    : Math.max(0, state.selected - 1);
                paint();
            } else if (e.key === 'Enter' && visible[state.selected]) {
                e.preventDefault();
                openTicker(visible[state.selected].ticker);
            } else if (e.key === 'Escape') {
                e.target.value = '';
                state.query = '';
                paint();
            }
        });
        byId('vs-refresh').addEventListener('click', function () { load(true); });
        byId('vs-wl-select').addEventListener('change', function (e) {
            var code = String(e.target.value || '');
            if (code) addCodes([code]);
        });
        byId('vs-wl-all').addEventListener('click', function () { addCodes(watchlistCandidates()); });
        el.querySelectorAll('.vs-chip').forEach(function (chip) {
            chip.addEventListener('click', function () {
                state.filter = chip.getAttribute('data-verdict');
                el.querySelectorAll('.vs-chip').forEach(function (c) { c.classList.remove('is-active'); });
                chip.classList.add('is-active');
                state.selected = -1;
                paint();
            });
        });
        return true;
    }

    // ------------------------------------------------------- WATCHLIST → UI --
    function watchlistCodes() {
        if (!window.PulseArchWatchlist || typeof window.PulseArchWatchlist.currentList !== 'function') {
            return [];
        }
        return (window.PulseArchWatchlist.currentList() || []).map(function (t) {
            return String(t || '').toUpperCase().trim();
        }).filter(function (t) { return /^[A-Z]{4}$/.test(t); });
    }

    function watchlistCandidates() {
        var inUniverse = {};
        state.universe.forEach(function (t) { inUniverse[String(t).toUpperCase()] = true; });
        var seen = {};
        return watchlistCodes().filter(function (t) {
            if (inUniverse[t] || seen[t]) return false;
            seen[t] = true;
            return true;
        });
    }

    function syncWatchlistOptions() {
        var select = byId('vs-wl-select');
        if (!select) return;
        var candidates = watchlistCandidates();
        var label = candidates.length
            ? '＋ Dari watchlist… (' + candidates.length + ')'
            : 'Watchlist sudah masuk universe';
        var html = '<option value="">' + label + '</option>';
        candidates.forEach(function (t) {
            html += '<option value="' + esc(t) + '">' + esc(t) + '</option>';
        });
        select.innerHTML = html;
        var all = byId('vs-wl-all');
        if (all) all.disabled = !candidates.length;
    }

    function ringkasanText() {
        var s = state.summary;
        if (!s) return '';
        return [s.strong_buy + ' STRONG BUY', s.buy + ' BUY', s.wait + ' WAIT', s.avoid + ' AVOID'].join(' · ');
    }

    function copyStrongList() {
        var rows = state.rows.filter(function (r) { return r.is_strong_buy && !r.is_index; });
        if (!rows.length) return;
        var lines = rows.map(function (r) {
            var chg = (r.change_pct === null || r.change_pct === undefined) ? ''
                : ' ' + (r.change_pct >= 0 ? '+' : '') + Number(r.change_pct).toFixed(2) + '%';
            return r.ticker + ' Rp ' + fmtPrice(r.price) + chg + ' · ' +
                (r.deepdive_label || r.tier || '') + ' · ' + (r.phase || '') +
                ' · ' + Math.round(r.confidence || 0) + '%';
        });
        var text = 'FIOS STRONG BUY (' + rows.length + ')\n' + lines.join('\n');
        if (typeof copyTextToClipboard === 'function') {
            copyTextToClipboard(text).then(function (ok) {
                showToast(ok ? '📋 ' + rows.length + ' STRONG BUY tersalin.' : 'Gagal menyalin ke clipboard.', !ok);
            });
        } else if (navigator.clipboard) {
            navigator.clipboard.writeText(text).then(function () {
                showToast('📋 ' + rows.length + ' STRONG BUY tersalin.');
            });
        }
    }

    function paintMeta() {
        var foot = byId('vs-foot');
        if (!foot) return;
        if (state.notice) {
            foot.textContent = state.notice;
            return;
        }
        var stamp = state.cacheAge !== null && state.cacheAge !== undefined
            ? 'Diperbarui ' + Math.round(state.cacheAge) + ' dtk lalu · ↻ hitung ulang'
            : 'Menghitung verdict perdana…';
        var ringkas = ringkasanText();
        foot.innerHTML = '<span>' + esc((ringkas ? ringkas + ' · ' : '') + stamp) + '</span>' +
            '<button type="button" class="vs-copy-strong" id="vs-copy-strong"' +
            (state.summary && state.summary.strong_buy ? '' : ' disabled') +
            ' title="Salin semua STRONG BUY dari engine">Salin STRONG BUY</button>';
        var btn = byId('vs-copy-strong');
        if (btn) btn.addEventListener('click', copyStrongList);
    }

    async function addCodes(codes) {
        var clean = (codes || []).map(function (t) {
            return String(t || '').toUpperCase().trim();
        }).filter(function (t) { return /^[A-Z]{4}$/.test(t); });
        if (!clean.length) return;

        var all = byId('vs-wl-all');
        if (all) all.disabled = true;
        state.notice = 'Menambahkan ' + clean.join(', ') + '…';
        paintMeta();
        try {
            var res = await fetch('/api/screener/verdicts/universe', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ codes: clean })
            });
            var data = await res.json();
            if (!data.success) throw new Error(data.error || 'Gagal menambah emiten');
            state.universe = data.universe || state.universe;
            var added = data.added || [];
            state.notice = added.length
                ? 'Ditambahkan: ' + added.join(', ') + ' · menghitung verdict…'
                : 'Ticker sudah berada di universe verdict';
            syncWatchlistOptions();
            await load(false);
        } catch (err) {
            state.notice = 'Error: ' + String(err.message || err).slice(0, 80);
            paintMeta();
        } finally {
            if (all) all.disabled = false;
            syncWatchlistOptions();
        }
    }

    function visibleRows() {
        var q = state.query;
        return state.rows.filter(function (r) {
            if (state.filter === 'STRONG' && !r.is_strong_buy) return false;
            if (state.filter !== 'ALL' && state.filter !== 'STRONG' && r.verdict !== state.filter) return false;
            if (!q) return true;
            return [r.ticker, r.name, r.sector].join(' ').toLowerCase().indexOf(q) !== -1;
        });
    }

    function paint() {
        var list = byId('vs-list');
        if (!list) return;
        var rows = visibleRows();
        if (!rows.length) {
            list.innerHTML = '<div class="vs-empty">' +
                (state.loaded ? 'Tidak ada emiten yang cocok.' : 'Menghitung verdict dari engine…') + '</div>';
            return;
        }
        list.innerHTML = rows.map(function (r, i) {
            var chg = r.change_pct;
            var chgTxt = (chg === null || chg === undefined) ? '—'
                : ((chg >= 0 ? '+' : '') + Number(chg).toFixed(2) + '%');
            var chgCls = (chg !== null && chg !== undefined && chg < 0) ? 'vs-neg' : 'vs-pos';
            var conf = (r.confidence === null || r.confidence === undefined)
                ? '' : ' <span class="vs-conf">· ' + Math.round(r.confidence) + '%</span>';
            var badge = '<span class="vs-badge is-' + tone(r.verdict) + '" title="' +
                esc(r.deepdive_label || r.action || '') + '">' + esc(r.verdict) + conf + '</span>';
            var strong = r.is_strong_buy
                ? '<span class="vs-strong" title="' + esc(r.deepdive_label || '') + '">STRONG</span>' : '';
            var vc = r.volume_confirmation || {};
            var vol = (vc.state === 'CONFIRMED' || vc.state === 'UNCONFIRMED')
                ? '<span class="vs-vol ' + (vc.state === 'CONFIRMED' ? 'ok' : 'warn') + '" title="' +
                  esc(vc.label || '') + '">VOL</span>' : '';
            return '<div class="vs-row' + (i === state.selected ? ' is-selected' : '') + '" role="option" ' +
                'data-ticker="' + esc(r.ticker) + '" tabindex="0">' +
                '<div class="vs-ident"><span class="vs-ticker">' + esc(r.ticker) + '</span>' +
                '<span class="vs-name">' + esc(r.name) + '</span>' +
                '<span class="vs-sector">' + esc(r.sector) + (r.is_index ? ' · INDEKS' : '') + '</span></div>' +
                '<div class="vs-nums"><span class="vs-price">' + fmtPrice(r.price) + '</span>' +
                '<span class="vs-chg ' + chgCls + '">' + chgTxt + '</span></div>' +
                '<div class="vs-action">' + badge + strong + vol + '</div></div>';
        }).join('');
        list.querySelectorAll('.vs-row').forEach(function (row) {
            row.addEventListener('click', function () { openTicker(row.getAttribute('data-ticker')); });
        });
    }

    function openTicker(ticker) {
        if (!ticker || ticker === 'IHSG') return;
        if (typeof window.loadStockData === 'function') window.loadStockData(ticker, '1D');
        if (typeof window.loadBrokerSummary === 'function') window.loadBrokerSummary(ticker);
        if (typeof window.PulseArchShell !== 'undefined') {
            var btn = byId('arch-screener-btn');
            if (btn) btn.click();
        }
    }

    async function load(force) {
        if (!build()) return;
        try {
            var res = await fetch('/api/screener/verdicts' + (force ? '?refresh=true' : ''));
            var data = await res.json();
            if (!data.success) throw new Error(data.error || 'Gagal memuat verdict');
            state.rows = data.results || [];
            state.loaded = true;
            state.universe = data.universe || state.universe;
            state.cacheAge = data.cache_age_s;
            state.summary = data.summary || null;
            var pending = (data.pending || []).length;
            var progress = byId('vs-progress');
            if (progress) {
                progress.textContent = pending
                    ? data.ready + '/' + data.total + ' siap · ' + pending + ' dihitung'
                    : data.ready + '/' + data.total + ' siap';
            }
            // Notifikasi "Ditambahkan…" dipertahankan selama ticker baru masih
            // dihitung, lalu dikembalikan ke info cache setelah selesai.
            if (!pending && /^(Menambahkan|Ditambahkan)/.test(state.notice)) state.notice = '';
            syncWatchlistOptions();
            paintMeta();
            paint();
            if (pending) window.setTimeout(function () { load(false); }, 3000);
        } catch (err) {
            var p = byId('vs-progress');
            if (p) p.textContent = 'Error: ' + String(err.message || err).slice(0, 60);
        }
    }

    // Dipanggil dari bootstrap.js (initModules) setelah shell & adapter selesai,
    // sehingga #arch-screener-slot sudah ada dan panel masuk ke dalam dock.
    window.PulseVerdictScreener = {
        init: function () {
            build();
            syncWatchlistOptions();
            load(false);
            // Rail watchlist dapat berubah kapan saja lewat tombol +/×.
            var rail = byId('arch-rail-list');
            if (rail && typeof MutationObserver === 'function') {
                new MutationObserver(function () { syncWatchlistOptions(); })
                    .observe(rail, { childList: true, subtree: true });
            }
        },
        refresh: load,
        addCodes: addCodes
    };
})();
