// Pulse Chart Module — P2 Event Markers, Journal Overlay & Multi-Timeframe Strip
// Semua data berasal dari sumber yang sudah ada (candle historis + jurnal sinyal).
// Doktrin "Calculate Once, Consume Everywhere": nol perhitungan indikator baru.

        // Normalisasi time candle ke bentuk yang bisa dibandingkan lintas format.
        // API /api/history mengirim tanggal string ("2026-05-18"), sedang data
        // internal/LightweightCharts bisa memakai epoch detik. Kita dukung keduanya.
        function timeToCell(t) {
            if (typeof t === 'number') return t;
            if (typeof t === 'string') {
                const ms = Date.parse(t.length <= 10 ? t + 'T00:00:00Z' : t);
                return isFinite(ms) ? Math.floor(ms / 1000) : NaN;
            }
            return NaN;
        }
        window.timeToCell = timeToCell;
        function detectEmaCrosses(candles, fast = 21, slow = 50) {
            const crosses = [];
            if (!candles || candles.length < slow + 2) return crosses;

            const emaFast = calculateEMA(candles, fast);
            const emaSlow = calculateEMA(candles, slow);
            if (emaFast.length < 2 || emaSlow.length < 2) return crosses;

            // Map berdasarkan time agar sinkron meski panjang series berbeda
            const slowMap = new Map(emaSlow.map(p => [p.time, p.value]));
            let prevDiff = null;
            for (const p of emaFast) {
                const s = slowMap.get(p.time);
                if (s === undefined) continue;
                const diff = p.value - s;
                if (prevDiff !== null) {
                    if (prevDiff <= 0 && diff > 0) crosses.push({ time: p.time, type: 'golden' });
                    else if (prevDiff >= 0 && diff < 0) crosses.push({ time: p.time, type: 'death' });
                }
                prevDiff = diff;
            }
            return crosses;
        }

        // ==========================================================================
        // P2-2: Journal Overlay — tandai candle historis dgn hasil sinyal nyata
        // Sumber: /api/journal/ticker (jurnal sinyal ter-settle)
        // ==========================================================================
        async function fetchJournalSignals(ticker) {
            try {
                const res = await fetch(`/api/journal/ticker?ticker=${encodeURIComponent(ticker)}`);
                const data = await res.json();
                if (!data || !data.success) return null;
                return data;
            } catch (e) {
                console.warn('journal overlay fetch failed:', e);
                return null;
            }
        }

        var journalOverlayState = { ticker: null, summary: null, raw: null };
        var markersEnabled = { cross: true, journal: true };

        // ==========================================================================
        // P2: Bangun & pasang seluruh marker ke candleSeries
        // ==========================================================================
        function buildMarkers(candles, journalData) {
            const markers = [];
            // Peta: waktu(yang bisa dibandingkan) -> time ASLI candle (bisa string/epoch)
            const cellToRawTime = new Map();
            for (const c of candles) {
                const cell = timeToCell(c.time);
                if (isFinite(cell)) cellToRawTime.set(cell, c.time);
            }

            // --- Cross EMA (golden / death) ---
            if (markersEnabled.cross) {
                const crosses = detectEmaCrosses(candles, 21, 50);
                for (const c of crosses) {
                    const raw = cellToRawTime.get(timeToCell(c.time));
                    if (raw === undefined) continue;
                    if (c.type === 'golden') {
                        markers.push({
                            time: raw, position: 'belowBar', color: '#3fb950',
                            shape: 'arrowUp', text: 'GC', size: 1
                        });
                    } else {
                        markers.push({
                            time: raw, position: 'aboveBar', color: '#f85149',
                            shape: 'arrowDown', text: 'DC', size: 1
                        });
                    }
                }
            }

            // --- Hasil sinyal jurnal (kalibrasi visual: sinyal yang sudah terbukti) ---
            if (markersEnabled.journal && journalData && Array.isArray(journalData.signals)) {
                for (const s of journalData.signals) {
                    if (!s.date) continue;
                    // Tanggal jurnal -> cell -> time ASLI candle (anti mismatch format)
                    const raw = cellToRawTime.get(timeToCell(s.date));
                    if (raw === undefined) continue;

                    if (s.result === 'win') {
                        markers.push({
                            time: raw, position: 'belowBar', color: '#3fb950',
                            shape: 'circle',
                            text: `✔ ${s.R !== null && s.R !== undefined ? '+' + Number(s.R).toFixed(1) + 'R' : 'WIN'}`,
                            size: 1
                        });
                    } else if (s.result === 'loss') {
                        markers.push({
                            time: raw, position: 'aboveBar', color: '#f85149',
                            shape: 'circle',
                            text: `✖ ${s.R !== null && s.R !== undefined ? Number(s.R).toFixed(1) + 'R' : 'LOSS'}`,
                            size: 1
                        });
                    } else if (s.status === 'open') {
                        markers.push({
                            time: raw, position: 'aboveBar', color: '#e3b341',
                            shape: 'square', text: '⏳ OPEN', size: 1
                        });
                    }
                }
            }

            // LightweightCharts mensyaratkan marker terurut naik berdasarkan time
            markers.sort((a, b) => timeToCell(a.time) - timeToCell(b.time));
            return markers;
        }

        function applyMarkers(candles, journalData) {
            if (!candleSeries || typeof candleSeries.setMarkers !== 'function') return;
            try {
                // GC/DC mengikuti sumber indikator aktif (HA atau harga aktual).
                const src = (typeof getIndicatorCandles === 'function') ? getIndicatorCandles(candles) : candles;
                candleSeries.setMarkers(buildMarkers(src, journalData));
            } catch (e) {
                console.warn('setMarkers failed:', e);
            }
        }

        // ==========================================================================
        // P2-3: Multi-Timeframe Strip — bias W1 vs D1 dari candle yang sama
        // Tidak ada fetch tambahan: agregasi mingguan dihitung dari candle harian.
        // ==========================================================================
        function aggregateWeekly(candles) {
            const weeks = new Map();
            const weekOrder = [];
            for (const c of candles) {
                // Dukung time string ("2026-05-18") maupun epoch detik.
                const cell = timeToCell(c.time);
                if (!isFinite(cell)) continue;
                const d = new Date(cell * 1000);
                const day = d.getUTCDay();
                const offset = (day + 6) % 7; // Senin=0
                const monday = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() - offset);
                const key = Math.floor(monday / 1000);
                let w = weeks.get(key);
                if (!w) {
                    // Simpan time dalam format yang SAMA dengan candle pertama minggu itu
                    w = { time: c.time, open: c.open, high: c.high, low: c.low, close: c.close, volume: c.volume || 0 };
                    weeks.set(key, w);
                    weekOrder.push(key);
                } else {
                    w.high = Math.max(w.high, c.high);
                    w.low = Math.min(w.low, c.low);
                    w.close = c.close;
                    w.volume += (c.volume || 0);
                }
            }
            weekOrder.sort((a, b) => a - b);
            return weekOrder.map(k => weeks.get(k));
        }

        function mtfBias(candles, fast, slow) {
            if (!candles || candles.length < slow + 1) return null;
            const ef = calculateEMA(candles, fast);
            const es = calculateEMA(candles, slow);
            if (!ef.length || !es.length) return null;
            const f = ef[ef.length - 1].value;
            const s = es[es.length - 1].value;
            const last = candles[candles.length - 1].close;
            return { bias: f > s ? 'bull' : 'bear', above: last > s };
        }

        function renderMtfStrip(candles) {
            const wrapper = document.querySelector('.chart-container-wrapper');
            if (!wrapper) return;
            // Bias MTF mengikuti sumber indikator aktif (HA atau harga aktual).
            const src = (typeof getIndicatorCandles === 'function') ? getIndicatorCandles(candles) : candles;
            const weekly = aggregateWeekly(src);
            const w1 = mtfBias(weekly, 5, 20);
            const d1 = mtfBias(src, 21, 50);

            let strip = document.getElementById('chart-mtf-strip');
            if (!strip) {
                strip = document.createElement('div');
                strip.id = 'chart-mtf-strip';
                strip.className = 'chart-mtf-strip';
                wrapper.appendChild(strip);
            }

            function chip(label, info) {
                if (!info) return `<span class="mtf-chip neutral">${label} —</span>`;
                const cls = info.bias === 'bull' ? 'bull' : 'bear';
                const arrow = info.bias === 'bull' ? '▲' : '▼';
                const above = info.above ? 'P>S' : 'P<S';
                return `<span class="mtf-chip ${cls}" title="${label}: EMA fast ${info.bias === 'bull' ? 'di atas' : 'di bawah'} slow · harga ${above} EMA slow">${label} ${arrow} ${above}</span>`;
            }

            strip.innerHTML = chip('W1', w1) + chip('D1', d1);
            strip.style.display = 'flex';
        }

        // Align: pengguna tahu bila TF besar & kecil searah (confluence) atau lawan.
        function mtfAlignmentNote(candles) {
            const weekly = aggregateWeekly(candles);
            const w1 = mtfBias(weekly, 5, 20);
            const d1 = mtfBias(candles, 21, 50);
            if (!w1 || !d1) return null;
            return w1.bias === d1.bias ? 'aligned' : 'conflict';
        }

        window.renderMtfStrip = renderMtfStrip;
        window.aggregateWeekly = aggregateWeekly;

        // ==========================================================================
        // Orchestrator P2: dipanggil sekali dari loadStockData()
        // ==========================================================================
        async function initChartMarkers(ticker) {
            const t = (ticker || 'IHSG').toUpperCase();
            journalOverlayState.ticker = t;
            journalOverlayState.summary = null;
            journalOverlayState.raw = null;

            // Cross EMA + MTF strip langsung dari candle (tanpa network)
            applyMarkers(lastFetchedCandles, null);
            renderMtfStrip(lastFetchedCandles);
            hideJournalBadge();

            const data = await fetchJournalSignals(t);
            // Guard anti-race: hanya pakai bila ticker masih aktif
            if (!data || journalOverlayState.ticker !== t) return;

            journalOverlayState.summary = data.summary || null;
            journalOverlayState.raw = data;
            applyMarkers(lastFetchedCandles, data);
            if (data.summary && data.summary.settled > 0) {
                showJournalBadge(data.summary);
            }
        }

        // Badge hit-rate sinyal historis — masuk ke rail bersama (anti tumpang tindih)
        function showJournalBadge(summary) {
            const rail = ensureStatusRail();
            if (!rail) return;
            let badge = document.getElementById('chart-journal-badge');
            if (!badge) {
                badge = document.createElement('span');
                badge.id = 'chart-journal-badge';
                badge.className = 'chart-journal-badge';
                rail.appendChild(badge);
            }
            const hr = summary.hit_rate;
            const tone = (hr === null || hr === undefined) ? 'neutral' : (hr >= 55 ? 'good' : (hr >= 40 ? 'mid' : 'bad'));
            badge.classList.remove('good', 'mid', 'bad', 'neutral');
            badge.classList.add(tone);
            badge.innerText = `📓 ${summary.wins}W/${summary.losses}L${(hr !== null && hr !== undefined) ? ' · ' + hr.toFixed(0) + '%' : ''}`;
            badge.title = `Kinerja sinyal historis tersimpan: ${summary.settled} ter-settle dari ${summary.total} sinyal. Kalibrasi nyata dari jurnal, bukan backtest teoretis.`;
            badge.style.display = 'inline-flex';
        }

        function hideJournalBadge() {
            const badge = document.getElementById('chart-journal-badge');
            if (badge) badge.style.display = 'none';
        }

        window.initChartMarkers = initChartMarkers;
        window.applyMarkers = applyMarkers;
        window.hideJournalBadge = hideJournalBadge;
