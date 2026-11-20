// Pulse Chart Module — Trading Plan Overlay & 3-Second Trade Idea HUD
// Menggambar Entry/SL/TP1/TP2 langsung di chart + bias badge di dalam kanvas.
// Mengonsumsi Single Source of Truth: orchestrator.js (nol fetch tambahan).

        // ==========================================================================
        // Plan Overlay: 3-Second Trade Idea Layer
        // Doktrin "Calculate Once, Consume Everywhere": kita tidak memanggil API
        // baru — kita menunggu promise hasil fetch orchestrator.js yang sudah ada.
        // ==========================================================================
        var planOverlayState = {
            ticker: null,
            lines: [],
            busy: false,
            // Toggle independen: chip LEVELS mengubah flag ini, semua pemanggil
            // applyPlanOverlay() tetap diizinkan memasukkan data terbaru.
            enabled: true,
            lastData: null
        };

        function fmtIDR(v) {
            return 'Rp ' + Math.round(v).toLocaleString('id-ID');
        }

        function clearPlanOverlay() {
            if (candleSeries && typeof candleSeries.removePriceLine === 'function') {
                planOverlayState.lines.forEach(pl => {
                    try { candleSeries.removePriceLine(pl); } catch (e) { /* noop */ }
                });
            }
            planOverlayState.lines = [];
        }

        function clearHud() {
            const hud = document.getElementById('chart-trade-hud');
            if (hud) hud.remove();
        }

        // Buat / ambil kontainer HUD yang menempel di dalam area chart
        function ensureHud() {
            const wrapper = document.querySelector('.chart-container-wrapper');
            if (!wrapper) return null;
            let hud = document.getElementById('chart-trade-hud');
            if (!hud) {
                hud = document.createElement('div');
                hud.id = 'chart-trade-hud';
                hud.className = 'chart-trade-hud';
                hud.innerHTML = `
                    <div class="hud-zone hud-zone-verdict">
                        <span class="hud-bias" id="chart-hud-action">—</span>
                        <div class="hud-conf-wrap">
                            <span class="hud-conf-num" id="chart-hud-conf">--</span>
                            <span class="hud-conf-lbl">confidence</span>
                        </div>
                        <div class="hud-conf-bar"><i id="chart-hud-conf-fill"></i></div>
                    </div>
                    <div class="hud-zone hud-zone-levels">
                        <div class="hud-rows" id="chart-hud-rows"></div>
                        <div class="hud-foot" id="chart-hud-risk"></div>
                    </div>`;
                wrapper.appendChild(hud);
            }
            return hud;
        }

        function pctText(v, base) {
            if (v === null || v === undefined || !base) return '';
            const p = ((v - base) / base) * 100;
            return (p >= 0 ? '+' : '') + p.toFixed(2) + '%';
        }

        // Terjemahkan verdict -> tone visual (buy / wait / danger)
        // danger = aksi defensif/keluar (mayoritas nuansa MERAH)
        // buy    = aksi akumulasi/entry (mayoritas nuansa HIJAU)
        function resolveHudTone(action, stretchPct) {
            const a = (action || '').toUpperCase();
            const isDanger =
                a.includes('AVOID') || a.includes('WAIT') || a.includes('EXIT') ||
                a.includes('CUT') || a.includes('SELL') || a.includes('CASH') ||
                a.includes('REDUCE') || a.includes('TRIM') || a.includes('STOP') ||
                a.includes('BEAR') || a.includes('RISK');
            if (isDanger) {
                return { tone: 'danger', label: '⚠ ' + (a || 'HATI-HATI') };
            }
            const isBuy =
                a.includes('BUY') || a.includes('ACCUM') || a.includes('ENTRY') ||
                a.includes('LONG') || a.includes('BULL') || a.includes('RIDE') ||
                a.includes('ADD');
            if (isBuy) {
                return { tone: 'buy', label: '▲ ' + (a || 'BUY AREA') };
            }
            if (stretchPct !== null && stretchPct !== undefined) {
                if (stretchPct > 4.5) return { tone: 'danger', label: '⚠ OVERBOUGHT' };
                if (stretchPct < -4.5) return { tone: 'buy', label: '▲ OVERSOLD' };
            }
            return { tone: 'wait', label: a || 'WAIT & SEE' };
        }

        // Render HUD + garis plan dari satu objek state (data orchestrate)
        function renderPlanOverlay(data) {
            if (!candleSeries || typeof candleSeries.createPriceLine !== 'function') return;

            const plan = (data && data.plan) || {};
            const verdict = (data && data.verdict) || {};
            const kalman = (data && data.kalman_atr) || {};
            const mtf = (data && data.mtf) || {};
            const price = (data && data.price) || (lastFetchedCandles.length ? lastFetchedCandles[lastFetchedCandles.length - 1].close : 0);

            // Level SMC/price-action sudah dihitung sekali di backend. Pakai bila
            // valid; jika tidak, turun ke plan teknikal biasa (nol fetch tambahan).
            const smc = (plan.smc_context && plan.smc_context.valid) ? plan.smc_context : null;
            const entry = (smc && smc.entry) || plan.entry_price || null;
            const sl = (smc && smc.sl) || plan.stop_loss || null;
            const tp1 = (smc && smc.tp) || plan.tp1 || null;
            const tp2 = plan.tp2 || null;
            const rr = (plan.net_rr !== undefined && plan.net_rr !== null)
                ? plan.net_rr : plan.rr_ratio;
            const stretch = (kalman.stretch_pct !== undefined) ? kalman.stretch_pct : null;
            const confidence = (verdict.confidence !== undefined) ? verdict.confidence : (plan.confidence !== undefined ? plan.confidence : null);
            const action = verdict.action || plan.action || plan.trade_quality || 'WATCH';

            const levelsOn = planOverlayState.enabled;

            clearPlanOverlay();
            if (!levelsOn && typeof clearKalmanCorridor === 'function') {
                clearKalmanCorridor();
            }

            const styleDashed = (typeof LightweightCharts !== 'undefined' && LightweightCharts.LineStyle)
                ? LightweightCharts.LineStyle.Dashed : 2;
            const styleSolid = (typeof LightweightCharts !== 'undefined' && LightweightCharts.LineStyle)
                ? LightweightCharts.LineStyle.Solid : 0;

            function addLine(priceVal, color, title, dashed, showAxisLabel) {
                if (priceVal === null || priceVal === undefined || !isFinite(priceVal)) return;
                try {
                    const pl = candleSeries.createPriceLine({
                        price: priceVal,
                        color: color,
                        lineWidth: 2,
                        lineStyle: dashed ? styleDashed : styleSolid,
                        axisLabelVisible: showAxisLabel !== false,
                        title: title
                    });
                    planOverlayState.lines.push(pl);
                } catch (e) { console.warn('plan overlay line warning:', e); }
            }

            // Garis plan — hanya digambar bila datanya valid dan toggle AKTIF.
            // Declutter: hanya ENTRY & SL yang tampil label kanan; TP1/TP2 tanpa
            // label agar poros harga kanan tidak bertumpuk (info TP ada di HUD).
            if (levelsOn) {
                addLine(tp2, 'rgba(63, 185, 80, 0.55)', 'TP2', true, false);
                addLine(tp1, 'rgba(63, 185, 80, 0.75)', 'TP1', true, false);
                addLine(entry, '#e3b341', 'ENTRY', false, true);
                addLine(sl, '#f85149', 'SL', true, true);
                // Zona entry konfluensi MTF (bila tersedia) — dua batas tanpa label
                // sumbu agar poros harga tidak bertumpuk.
                if (plan.entry_zone_low && plan.entry_zone_high) {
                    addLine(plan.entry_zone_low, 'rgba(227, 179, 65, 0.35)', 'ZONA', true, false);
                    addLine(plan.entry_zone_high, 'rgba(227, 179, 65, 0.35)', 'ZONA', true, false);
                }

                // ============ P1: Kalman Equilibrium Corridor ============
                // Pita koridor ekuilibrium (upper/lower stretch band) + garis fair value.
                // Ini "smart band" khas Pulse — pembeda visual dari chart TradingView generik.
                renderKalmanCorridor(kalman);
            } else if (typeof clearKalmanCorridor === 'function') {
                clearKalmanCorridor();
            }

            // ================= HUD (3-second trade idea) =================
            const hud = ensureHud();
            if (!hud) return;

            const toneInfo = resolveHudTone(action, stretch);
            const actionEl = document.getElementById('chart-hud-action');
            const confEl = document.getElementById('chart-hud-conf');
            const confFillEl = document.getElementById('chart-hud-conf-fill');
            const rowsEl = document.getElementById('chart-hud-rows');
            const riskEl = document.getElementById('chart-hud-risk');

            hud.classList.remove('tone-buy', 'tone-wait', 'tone-danger');
            hud.classList.add('tone-' + toneInfo.tone);
            // LEVELS OFF: HUD menyusut jadi strip ringkas agar tidak menutup chart.
            hud.classList.toggle('is-levels-off', !levelsOn);

            // --- Zona kiri: verdict + confidence ---
            if (actionEl) actionEl.innerText = toneInfo.label;
            if (confEl) confEl.innerText = (confidence !== null) ? `${Math.round(confidence)}` : '--';
            if (confFillEl) {
                const w = (confidence !== null) ? Math.max(4, Math.min(100, confidence)) : 0;
                confFillEl.style.width = w + '%';
            }

            // --- Zona kanan: ledger level (baris, hanya persen yang berwarna) ---
            if (rowsEl) {
                const base = entry || price;
                const rows = [];

                function row(label, value, pct, cls) {
                    if (value === null || value === undefined) return;
                    rows.push(
                        `<div class="hud-row ${cls || ''}">` +
                        `<span class="hud-row-k">${label}</span>` +
                        `<span class="hud-row-v">${fmtIDR(value)}</span>` +
                        `<span class="hud-row-p">${pct || ''}</span>` +
                        `</div>`
                    );
                }

                row('ENTRY', entry, '', 'entry');
                row('SL', sl, pctText(sl, base), 'sl');
                row('TP1', tp1, pctText(tp1, base), 'tp');
                row('TP2', tp2, pctText(tp2, base), 'tp');

                rowsEl.innerHTML = !levelsOn
                    ? '<span class="hud-empty">Level disembunyikan (toggle LEVELS)</span>'
                    : (rows.length
                        ? rows.join('')
                        : '<span class="hud-empty">Plan teknikal belum tersedia untuk emiten ini</span>');
            }

            // --- Footer: metrik risiko ---
            if (riskEl) {
                const parts = [];
                if (!levelsOn) parts.push('<em>LEVELS</em> OFF');
                if (rr) parts.push(`<em>R:R</em> 1:${Number(rr).toFixed(1)}${plan.net_rr ? ' net' : ''}`);
                if (smc) parts.push(`<em>SMC</em> ${smc.retesting ? 'retest' : 'limit'}`);
                if (mtf.decision && mtf.decision.tf_operational) {
                    parts.push(`<em>MTF</em> ${mtf.decision.tf_operational} ${mtf.decision.trend || ''}`.trim());
                }
                if (stretch !== null) parts.push(`<em>Kal</em> ${stretch >= 0 ? '+' : ''}${stretch.toFixed(1)}%`);
                riskEl.innerHTML = parts.join('<span class="hud-sep">·</span>');
            }
        }

        // ==========================================================================
        // P1: Kalman Equilibrium Corridor
        // Digambar dari data kalman_atr (upper/lower stretch band + fair value).
        // Menggunakan createPriceLine agar tidak perlu fetch data historis tambahan.
        // ==========================================================================
        var kalmanCorridorLines = [];

        function clearKalmanCorridor() {
            if (candleSeries && typeof candleSeries.removePriceLine === 'function') {
                kalmanCorridorLines.forEach(pl => {
                    try { candleSeries.removePriceLine(pl); } catch (e) { /* noop */ }
                });
            }
            kalmanCorridorLines = [];
        }

        function renderKalmanCorridor(kalman) {
            clearKalmanCorridor();
            if (!kalman || !candleSeries || typeof candleSeries.createPriceLine !== 'function') return;

            const upper = kalman.upper_stretch_band;
            const lower = kalman.lower_stretch_band;
            if (!upper || !lower) return;

            const styleDotted = (typeof LightweightCharts !== 'undefined' && LightweightCharts.LineStyle)
                ? LightweightCharts.LineStyle.Dotted : 1;

            function push(price, color, title, ls) {
                try {
                    const pl = candleSeries.createPriceLine({
                        price: price,
                        color: color,
                        lineWidth: 1,
                        lineStyle: ls,
                        axisLabelVisible: false,
                        title: title
                    });
                    kalmanCorridorLines.push(pl);
                } catch (e) { /* noop */ }
            }

            // Batas koridor (biru, tipis & dotted agar tidak bersaing dgn garis plan).
            // Declutter: tanpa label kanan (axisLabelVisible=false) — info cukup dari HUD.
            push(upper, 'rgba(56, 189, 248, 0.5)', 'Kalman Upper', styleDotted);
            push(lower, 'rgba(56, 189, 248, 0.5)', 'Kalman Lower', styleDotted);
        }

        window.clearKalmanCorridor = clearKalmanCorridor;

        function applyPlanOverlay(data) {
            if (data) planOverlayState.lastData = data;
            const payload = data || planOverlayState.lastData;
            try {
                renderPlanOverlay(payload);
            } catch (e) {
                console.warn('applyPlanOverlay failed:', e);
            }
        }

        // Satu-satunya tempat mengubah visibilitas level. Dipanggil chip LEVELS;
        // pemanggil lain tetap boleh menyuap data terbaru lewat applyPlanOverlay().
        function setPlanOverlayEnabled(on) {
            planOverlayState.enabled = !!on;
            if (!planOverlayState.enabled) {
                clearPlanOverlay();
                if (typeof clearKalmanCorridor === 'function') clearKalmanCorridor();
            }
            if (planOverlayState.lastData) applyPlanOverlay(planOverlayState.lastData);
        }

        function isPlanOverlayEnabled() { return planOverlayState.enabled; }

        // Ambil data orchestrate dari bus Single Source of Truth (orchestrator.js).
        // Retry singkat karena fetch chart & fetch orchestrate berjalan paralel.
        async function fetchPlanOverlayData(ticker) {
            if (typeof getOrchestratorData !== 'function') return null;
            for (let i = 0; i < 6; i++) {
                try {
                    const res = await getOrchestratorData(ticker);
                    if (res && res.success) return res;
                } catch (e) { /* coba lagi */ }
                await new Promise(r => setTimeout(r, 400));
            }
            return null;
        }

        // Dipanggil dari loadStockData() setelah candle selesai digambar.
        function initPlanOverlay(ticker) {
            const t = (ticker || 'IHSG').toUpperCase();
            planOverlayState.ticker = t;
            clearPlanOverlay();
            if (typeof clearKalmanCorridor === 'function') clearKalmanCorridor();
            clearHud();
            fetchPlanOverlayData(t).then(data => {
                // Guard anti-race: hanya render bila ticker masih aktif
                if (!data || planOverlayState.ticker !== t) return;
                planOverlayState.lastData = data;
                applyPlanOverlay(data);
            });
        }

        window.applyPlanOverlay = applyPlanOverlay;
        window.initPlanOverlay = initPlanOverlay;
        window.clearPlanOverlay = clearPlanOverlay;
        window.setPlanOverlayEnabled = setPlanOverlayEnabled;
        window.isPlanOverlayEnabled = isPlanOverlayEnabled;
