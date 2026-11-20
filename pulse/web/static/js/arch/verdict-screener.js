/* ==========================================================================
   FIOS Verdict Screener — panel pencarian BUY/WAIT/AVOID di bawah Screener Matrix.
   Sumber data: /api/screener/verdicts (orchestrator, single source of truth).
   ========================================================================== */
(function () {
    'use strict';

    var byId = function (id) { return document.getElementById(id); };
    var state = { rows: [], filter: 'ALL', query: '', selected: -1, loaded: false };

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
            '</div></div>' +
            '<div class="vs-chips" role="group" aria-label="Filter verdict">' +
            ['ALL', 'BUY', 'WAIT', 'AVOID'].map(function (v) {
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

    function visibleRows() {
        var q = state.query;
        return state.rows.filter(function (r) {
            if (state.filter !== 'ALL' && r.verdict !== state.filter) return false;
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
            var badge = '<span class="vs-badge is-' + tone(r.verdict) + '">' + esc(r.verdict) + conf + '</span>';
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
                '<div class="vs-action">' + badge + vol + '</div></div>';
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
            var progress = byId('vs-progress');
            if (progress) {
                var pending = (data.pending || []).length;
                progress.textContent = pending
                    ? data.ready + '/' + data.total + ' siap · ' + pending + ' dihitung'
                    : data.ready + '/' + data.total + ' siap';
            }
            var foot = byId('vs-foot');
            if (foot) {
                foot.textContent = (data.cache_age_s !== null && data.cache_age_s !== undefined)
                    ? 'Diperbarui ' + Math.round(data.cache_age_s) + ' dtk lalu · klik ↻ untuk hitung ulang'
                    : 'Menghitung verdict perdana…';
            }
            paint();
            if ((data.pending || []).length) window.setTimeout(function () { load(false); }, 3000);
        } catch (err) {
            var p = byId('vs-progress');
            if (p) p.textContent = 'Error: ' + String(err.message || err).slice(0, 60);
        }
    }

    // Dipanggil dari bootstrap.js (initModules) setelah shell & adapter selesai,
    // sehingga #arch-screener-slot sudah ada dan panel masuk ke dalam dock.
    window.PulseVerdictScreener = { init: function () { build(); load(false); }, refresh: load };
})();
