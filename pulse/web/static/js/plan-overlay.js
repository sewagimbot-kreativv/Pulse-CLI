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
            const metrics = document.getElementById('arch-plan-metrics');
            if (metrics) metrics.innerHTML = '';
        }

        // Host metrik ringkas di strip HUD arsitektural (di luar chart).
        // Ditempel di #arch-hud, bukan #arch-hud-vals, karena hud.js menimpa
        // innerHTML valuasi OHLCV setiap refresh. Tanpa fetch/indikator baru.
        function ensureArchMetrics() {
            const strip = document.getElementById('arch-hud');
            if (!strip) return null;
            let el = document.getElementById('arch-plan-metrics');
            if (!el) {
                el = document.createElement('span');
                el.id = 'arch-plan-metrics';
                el.className = 'arch-plan-metrics';
                strip.appendChild(el);
            }
            return el;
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
                    <div class="hud-zone hud-zone-signal">
                        <div class="hud-position" id="chart-hud-position">—</div>
                        <div class="hud-next" id="chart-hud-next"></div>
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

        // Ringkasan 5 detik: status posisi dalam istilah Inggris yang umum.
        // Status harus selaras dengan verdict — jangan bilang "trend jalan" saat
        // keputusan sistem adalah AVOID / CASH.
        function resolvePosition(price, entry, sl, tp1, tp2, tone, refPrice) {
            const base = refPrice || entry || price;
            if (!price || !entry) return { label: 'NO PLAN DATA', detail: 'Waiting for orchestrator' };
            if (sl && price <= sl) return { label: 'STOP HIT', detail: 'Exit / no new entry' };
            if (tone === 'danger') {
                return {
                    label: 'WAIT / STAY OUT',
                    detail: `SL ${fmtIDR(sl || entry)} · TP1 ${fmtIDR(tp1 || entry)}`
                };
            }
            if (price <= entry * 1.01) return { label: 'IN ENTRY ZONE', detail: 'Scale in around entry' };
            if (tp1 && price >= tp1) {
                if (tp2 && price >= tp2) return { label: 'TP2 HIT', detail: 'Book profit / trail stop' };
                return { label: 'TP1 HIT', detail: 'Partial exit · trail to TP2' };
            }
            const toTp1 = tp1 ? ((tp1 - base) / base) * 100 : null;
            const fromEntry = ((price - entry) / entry) * 100;
            const detail = tp1
                ? `TP1 ${fmtIDR(tp1)} (+${toTp1.toFixed(1)}%) · SL ${fmtIDR(sl || entry)}`
                : `+${fromEntry.toFixed(1)}% from entry`;
            return { label: 'ABOVE ENTRY', detail };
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

            // Satu sumber level: plan headline orchestrator = angka FIOS Deepdive.
            // SMC/MTF sekarang advisory: garis ZONA + info, tidak menimpa ENTRY/SL/TP.
            const entry = plan.entry_price || null;
            const sl = plan.stop_loss || null;
            const tp1 = plan.tp1 || null;
            const tp2 = plan.tp2 || null;
            const rr = (plan.net_rr !== undefined && plan.net_rr !== null)
                ? plan.net_rr : plan.rr_ratio;
            const confluence = plan.confluence || null;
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

            // Label kanan dipakai eksklusif untuk level rencana. Series indikator
            // tidak boleh menyisipkan label E21/E50/KLM yang menyesatkan.
            const indicatorSeries = [];
            if (typeof ema21Series !== 'undefined') indicatorSeries.push(ema21Series);
            if (typeof ema50Series !== 'undefined') indicatorSeries.push(ema50Series);
            if (typeof kalmanSeries !== 'undefined') indicatorSeries.push(kalmanSeries);
            indicatorSeries.forEach((series) => {
                if (series && typeof series.applyOptions === 'function') {
                    series.applyOptions({ lastValueVisible: false, priceLineVisible: false });
                }
            });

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

            // Garis plan & label price-axis dipasangkan satu-satu: judul, warna,
            // dan harga berasal dari objek yang sama agar tidak tertukar.
            if (levelsOn) {
                addLine(tp2, '#2ea043', 'TP2', true, true);
                addLine(tp1, '#3fb950', 'TP1', true, true);
                addLine(entry, '#e3b341',
                    (plan.entry_type && plan.entry_type !== 'market') ? 'ENTRY LIMIT' : 'ENTRY',
                    false, true);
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
            const positionEl = document.getElementById('chart-hud-position');
            const nextEl = document.getElementById('chart-hud-next');
            const archMetricsEl = ensureArchMetrics();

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

            // LEVELS OFF: metrik teknis tetap tampil di strip HUD arsitektural,
            // tetapi tidak mengganggu visual overlay di chart.
            if (archMetricsEl) {
                if (levelsOn) {
                    const info = [];
                    if (confluence && confluence.valid) {
                        if (confluence.zone_low && confluence.zone_high) {
                            info.push(`<em>ZONA</em> ${fmtIDR(confluence.zone_low)}–${fmtIDR(confluence.zone_high)}`);
                        }
                        info.push(`<em>KONFLUENSI</em> ${confluence.basis || 'MTF/SMC'}`);
                        if (confluence.net_rr !== null && confluence.net_rr !== undefined) {
                            info.push(`<em>netRR</em> 1:${Number(confluence.net_rr).toFixed(1)}`);
                        }
                    }
                    archMetricsEl.innerHTML = info.join('<span class="hud-sep">·</span>');
                } else {
                    const parts = ['<em>LEVELS</em> OFF'];
                    if (rr) parts.push(`<em>R:R</em> 1:${Number(rr).toFixed(1)}${plan.net_rr ? ' net' : ''}`);
                    if (confluence && confluence.valid) {
                        parts.push(`<em>SMC</em> ${confluence.retesting ? 'retest' : 'limit'}`);
                    }
                    if (mtf.decision && mtf.decision.tf_operational) {
                        parts.push(`<em>MTF</em> ${mtf.decision.tf_operational} ${mtf.decision.trend || ''}`.trim());
                    }
                    if (stretch !== null) parts.push(`<em>Kal</em> ${stretch >= 0 ? '+' : ''}${stretch.toFixed(1)}%`);
                    archMetricsEl.innerHTML = parts.join('<span class="hud-sep">·</span>');
                }
            }

            // Ringkasan 5 detik: di mana harga berada + level berikutnya.
            if (positionEl && nextEl) {
                if (!levelsOn) {
                    positionEl.textContent = '';
                    nextEl.textContent = '';
                } else {
                    const pos = resolvePosition(price, entry, sl, tp1, tp2, toneInfo.tone, plan.entry_price);
                    positionEl.textContent = pos.label;
                    nextEl.textContent = pos.detail;
                }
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
