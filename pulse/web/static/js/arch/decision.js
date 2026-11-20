// ==========================================================================
// FIOS Arch Layout · DECISION DOCK (keputusan 5-detik)
// Mengonsumsi payload orchestrator yang SAMA (promise ter-cache):
//   plan{entry_price, stop_loss, stop_loss_pct, tp1, tp2, rr_ratio}
//   verdict{action, confidence, phase} · kalman_atr{stretch_pct}
// Position sizing diserahkan ke position-size.js (satu tempat hitung).
// Tidak ada angka yang dikarang: field kosong → '—'.
// ==========================================================================
(function () {
    'use strict';

    var state = { ticker: null, data: null, maxRisk: 1000000 };

    function byId(id) { return document.getElementById(id); }
    function isIndexTicker(t) { return ['IHSG', 'LQ45', 'IDX30', 'JII'].indexOf(String(t || '').toUpperCase()) !== -1; }

    function rp(v) {
        if (v === null || v === undefined || !isFinite(v)) return '\u2014';
        return 'Rp ' + Math.round(v).toLocaleString('id-ID');
    }

    function pct(v, base) {
        if (v === null || v === undefined || !base || !isFinite(v)) return { t: '', cls: 'muted' };
        var p = ((v - base) / base) * 100;
        return { t: (p >= 0 ? '+' : '') + p.toFixed(2) + '%', cls: p >= 0 ? 'pos' : 'neg' };
    }

    // Definisi kolom dock (dibuat sekali).
    // Panel keputusan kini hidup di panel ANALITIK (#arch-plan) karena dock
    // kanan dipakai AI Command Center. Host dibuat sekali, di paling atas
    // reservoir, supaya rencana tetap terbaca tanpa berebut ruang dengan chat.
    function planHost() {
        var host = byId('arch-plan');
        if (host) return host;
        host = document.createElement('div');
        host.id = 'arch-plan';
        host.className = 'arch-plan-card';
        var resBody = byId('arch-res-body');
        if (resBody) resBody.insertBefore(host, resBody.firstChild);
        else document.body.appendChild(host);
        return host;
    }

    function build() {
        var host = planHost();
        if (!host || byId('arch-sig-cell')) return;
        host.innerHTML = '' +
            '<div class="arch-ph"><span>RENCANA EKSEKUSI</span>' +
            '<span>ENTRY \u00b7 SL \u00b7 TP \u00b7 SIZING</span></div>' +
            '<div class="arch-dock-cell" id="arch-sig-cell">' +
            '<div class="arch-dock-head"><span>KEPUTUSAN 5-DETIK</span>' +
            '<span class="arch-rr" id="arch-rr">R:R <b>\u2014</b></span></div>' +
            '<div class="arch-dock-body">' +
            '<span class="arch-sig muted" id="arch-sig-badge">\u2014</span>' +
            '<span class="arch-conf"><span class="arch-conf-num" id="arch-conf-num">--</span>' +
            '<div class="arch-conf-lbl">CONFIDENCE</div></span>' +
            '</div>' +
            '<div class="arch-conf-bar"><div class="arch-conf-fill" id="arch-conf-fill"></div></div>' +
            '<div class="arch-dock-note" id="arch-sig-note">Menunggu payload orchestrator\u2026</div>' +
            '</div>' +

            '<div id="arch-lvl-host">' +
            '<div class="arch-dock-head" style="padding:6px 10px 0;background:var(--panel-2);border-bottom:1px solid var(--grid-line);"><span>LEVEL EKSEKUSI</span>' +
            '<span class="arch-na" id="arch-sl-pct">\u2014</span></div>' +
            '<div class="arch-levels">' +
            '<div class="arch-lvl"><div class="arch-lvl-k"><span>ENTRY ZONE</span></div>' +
            '<div class="arch-lvl-v entry" id="arch-lvl-entry">\u2014</div></div>' +
            '<div class="arch-lvl"><div class="arch-lvl-k"><span>STOP LOSS</span>' +
            '<span class="arch-lvl-pct muted" id="arch-lvl-sl-pct">\u2014</span></div>' +
            '<div class="arch-lvl-v sl" id="arch-lvl-sl">\u2014</div></div>' +
            '<div class="arch-lvl"><div class="arch-lvl-k"><span>TARGET 1</span>' +
            '<span class="arch-lvl-pct muted" id="arch-lvl-tp1-pct">\u2014</span></div>' +
            '<div class="arch-lvl-v tp" id="arch-lvl-tp1">\u2014</div></div>' +
            '<div class="arch-lvl"><div class="arch-lvl-k"><span>TARGET 2</span>' +
            '<span class="arch-lvl-pct muted" id="arch-lvl-tp2-pct">\u2014</span></div>' +
            '<div class="arch-lvl-v tp" id="arch-lvl-tp2">\u2014</div></div>' +
            '</div></div>' +

            '<div class="arch-dock-cell" id="arch-size-host">' +
            '<div class="arch-dock-head"><span>POSITION &amp; RISK SIZING</span>' +
            '<span class="arch-na" id="arch-size-mode">SAHAM \u00b7 LOT 100</span></div>' +
            '<div class="arch-risk"><label for="arch-risk-input">Max Risk (Rp)</label>' +
            '<input id="arch-risk-input" type="number" step="100000" min="0" value="1000000"></div>' +
            '<div class="arch-size">' +
            '<div><div class="arch-size-k" id="arch-size-k1">UKURAN LOT</div>' +
            '<div class="arch-size-v" id="arch-lots">\u2014</div></div>' +
            '<div><div class="arch-size-k" id="arch-size-k2">MODAL</div>' +
            '<div class="arch-size-v sm" id="arch-capital">\u2014</div></div>' +
            '</div>' +
            '<div class="arch-est"><div><span class="k">EST. TP1</span><span class="v" id="arch-gain1">\u2014</span></div>' +
            '<div><span class="k">EST. TP2</span><span class="v" id="arch-gain2">\u2014</span></div></div>' +
            '<div class="arch-hint muted" id="arch-size-hint">Estimasi alokasi \u2014 belum termasuk fee &amp; slippage.</div>' +
            '</div>';

        var input = byId('arch-risk-input');
        if (input) {
            input.value = String(state.maxRisk);
            input.addEventListener('input', function () {
                var v = Number(input.value);
                state.maxRisk = (isFinite(v) && v >= 0) ? v : 0;
                paintSizing();
            });
        }
    }

    // ---------------------------------------------------------- PAINT -----
    function planOf(data) { return (data && data.plan) || {}; }
    function verdictOf(data) { return (data && data.verdict) || {}; }

    function toneClass(tone) {
        return tone === 'buy' ? 'pos' : (tone === 'danger' ? 'neg' : 'warn');
    }

    function cssVar(name) {
        try {
            return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '';
        } catch (e) { return ''; }
    }

    function paintDecision() {
        var data = state.data || {};
        var plan = planOf(data);
        var verdict = verdictOf(data);
        var kalman = (data && data.kalman_atr) || {};

        var action = verdict.action || plan.action || plan.trade_quality || '';
        var confidence = (verdict.confidence !== undefined) ? verdict.confidence
            : (plan.confidence !== undefined ? plan.confidence : null);
        var stretch = (kalman.stretch_pct !== undefined) ? kalman.stretch_pct : null;

        // Klasifikasi tone memakai fungsi produksi agar dock & HUD chart konsisten.
        var tone = { tone: 'wait', label: 'WAIT & SEE' };
        if (typeof window.resolveHudTone === 'function') tone = window.resolveHudTone(action, stretch);

        var badge = byId('arch-sig-badge');
        if (badge) {
            badge.className = 'arch-sig ' + toneClass(tone.tone);
            badge.textContent = tone.label;
        }

        var num = byId('arch-conf-num');
        if (num) num.textContent = (confidence !== null && isFinite(confidence)) ? Math.round(confidence) + '%' : '--';

        var fill = byId('arch-conf-fill');
        if (fill) {
            var w = (confidence !== null && isFinite(confidence)) ? Math.max(4, Math.min(100, confidence)) : 0;
            fill.style.width = w + '%';
            fill.style.background = cssVar(tone.tone === 'buy' ? '--pos' : (tone.tone === 'danger' ? '--neg' : '--warn')) || '';
        }

        var rr = plan.rr_ratio;
        var rrEl = byId('arch-rr');
        if (rrEl) {
            rrEl.innerHTML = 'R:R <b>' + ((rr !== null && rr !== undefined && isFinite(Number(rr)))
                ? '1:' + Number(rr).toFixed(1) : '\u2014') + '</b>';
        }

        // Catatan hanya dari data yang ada — tidak ada narasi karangan.
        var notes = [];
        var dow = (data && data.dow) || {};
        if (dow.phase) notes.push('Fase ' + dow.phase + (dow.grade ? ' (' + dow.grade + ')' : ''));
        if (stretch !== null && isFinite(stretch)) notes.push('Stretch ' + (stretch >= 0 ? '+' : '') + Number(stretch).toFixed(1) + '%');
        // Konfirmasi partisipasi volume (soft modifier dari orchestrator):
        // hanya tampil bila state-nya informatif (bukan NETRAL/kosong).
        var volConf = verdict.volume_confirmation || {};
        var volState = String(volConf.state || '').toUpperCase();
        if ((volState === 'CONFIRMED' || volState === 'UNCONFIRMED') && volConf.label) {
            notes.push(String(volConf.label));
        }
        if (!notes.length) notes.push('Rencana teknikal belum tersedia untuk emiten ini');
        var note = byId('arch-sig-note');
        if (note) note.textContent = notes.join(' \u00b7 ');

        // Level eksekusi
        var entry = plan.entry_price, sl = plan.stop_loss, tp1 = plan.tp1, tp2 = plan.tp2;
        var base = Number(entry) || Number(data.price) || 0;
        level('arch-lvl-entry', 'arch-lvl-entry-pct', entry, 'entry', base);
        level('arch-lvl-sl', 'arch-lvl-sl-pct', sl, 'sl', base);
        level('arch-lvl-tp1', 'arch-lvl-tp1-pct', tp1, 'tp', base);
        level('arch-lvl-tp2', 'arch-lvl-tp2-pct', tp2, 'tp', base);

        var slPct = byId('arch-sl-pct');
        if (slPct) {
            slPct.textContent = (plan.stop_loss_pct !== undefined && plan.stop_loss_pct !== null && isFinite(plan.stop_loss_pct))
                ? 'Cut ' + Number(plan.stop_loss_pct).toFixed(2) + '%' : '\u2014';
        }

        paintSizing();
    }

    function level(id, pctId, value, cls, base) {
        var ok = (value !== null && value !== undefined && isFinite(value));
        var el = byId(id);
        if (el) {
            el.textContent = ok ? rp(value) : '\u2014';
            el.className = 'arch-lvl-v ' + cls + (ok ? '' : ' na');
        }
        var pe = byId(pctId);
        if (pe) {
            var p = ok ? pct(value, base) : { t: '\u2014', cls: 'muted' };
            pe.textContent = p.t;
            pe.className = 'arch-lvl-pct ' + p.cls;
        }
    }

    // Sizing: seluruh matematika ada di position-size.js (satu tempat hitung).
    function paintSizing() {
        var data = state.data || {};
        var plan = planOf(data);
        var isIdx = isIndexTicker(state.ticker);
        var S = window.PulseArchSizing;

        var res = (S ? S.compute({
            entry: plan.entry_price,
            sl: plan.stop_loss,
            tp1: plan.tp1,
            tp2: plan.tp2,
            maxRisk: state.maxRisk,
            isIndex: isIdx
        }) : null);

        var lotsEl = byId('arch-lots');
        var capEl = byId('arch-capital');
        var g1 = byId('arch-gain1');
        var g2 = byId('arch-gain2');
        var hint = byId('arch-size-hint');
        var mode = byId('arch-size-mode');

        if (mode) mode.textContent = isIdx ? 'INDEKS \u00b7 N/A' : 'SAHAM \u00b7 LOT 100';

        if (!res) {
            if (lotsEl) lotsEl.textContent = '\u2014';
            if (capEl) capEl.textContent = '\u2014';
            if (g1) g1.textContent = '\u2014';
            if (g2) g2.textContent = '\u2014';
            if (hint) {
                hint.className = 'arch-hint muted';
                hint.textContent = isIdx
                    ? 'Sizing tidak disediakan untuk indeks (tanpa asumsi multiplier kontrak).'
                    : 'Sizing butuh level plan (Entry & Stop Loss) yang valid.';
            }
            return;
        }

        if (lotsEl) lotsEl.textContent = res.lots.toLocaleString('id-ID') + ' Lot';
        if (capEl) capEl.textContent = S.compactRp(res.capital);
        if (g1) g1.textContent = res.gainTp1 === null ? '\u2014' : '+' + S.compactRp(res.gainTp1);
        if (g2) g2.textContent = res.gainTp2 === null ? '\u2014' : '+' + S.compactRp(res.gainTp2);

        if (hint) {
            if (res.lots < 1) {
                hint.className = 'arch-hint warn';
                hint.textContent = 'Modal tidak cukup untuk 1 lot pada batas risiko ini.';
            } else {
                hint.className = 'arch-hint';
                hint.textContent = 'Risiko terpakai ' + S.compactRp(res.riskActual)
                    + ' dari ' + S.compactRp(res.maxRisk) + ' \u00b7 belum termasuk fee & slippage.';
            }
        }
    }

    function refresh(ticker) {
        var t = (ticker || window.activeSingleTicker || 'IHSG').toUpperCase();
        state.ticker = t;
        build();
        if (typeof window.getOrchestratorData !== 'function') { paintDecision(); return; }
        window.getOrchestratorData(t).then(function (d) {
            if (state.ticker !== t) return; // guard anti-race
            state.data = (d && d.success !== false) ? d : null;
            paintDecision();
        }).catch(function () { state.data = null; paintDecision(); });
    }

    function init() {
        build();
        var sym = byId('symbol-display');
        if (sym && typeof MutationObserver === 'function') {
            new MutationObserver(function () { refresh(sym.textContent); })
                .observe(sym, { childList: true, characterData: true, subtree: true });
        }
        refresh();
    }

    window.PulseArchDecision = { init: init, refresh: refresh };
})();

