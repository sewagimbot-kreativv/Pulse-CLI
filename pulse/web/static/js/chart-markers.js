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
            // LightweightCharts v4 mengganti string tanggal dengan objek
            // BusinessDay {year, month, day} setelah setData().
            if (t && typeof t === 'object' && typeof t.year === 'number') {
                return Math.floor(Date.UTC(t.year, t.month - 1, t.day) / 1000);
            }
            return NaN;
        }
        window.timeToCell = timeToCell;

        // Kunci tanggal WIB (UTC+7). Jurnal menyimpan tanggal harian, sedangkan
        // candle intraday memakai epoch detik pada jam 09:00 WIB. Membandingkan
        // epoch langsung dengan midnight UTC membuat marker hilang di TF 1m–4H.
        function dateKeyOf(t) {
            if (typeof t === 'string') return t.slice(0, 10);
            if (t && typeof t === 'object' && typeof t.year === 'number') {
                return `${t.year}-${String(t.month).padStart(2, '0')}-${String(t.day).padStart(2, '0')}`;
            }
            if (typeof t === 'number' && isFinite(t)) {
                return new Date((t + 7 * 3600) * 1000).toISOString().slice(0, 10);
            }
            return '';
        }
        window.dateKeyOf = dateKeyOf;

        // Cross Kalman (fair-value dari /api/history) vs EMA21.
        // Tidak ada indikator baru: EMA21 memakai calculateEMA(), Kalman memakai
        // deret yang sudah dihitung backend dan diekspos window.lastFetchedKalman.
        function detectKalmanEmaCrosses(candles, kalmanPoints) {
            const crosses = [];
            if (!candles || candles.length < 23) return crosses;
            if (!Array.isArray(kalmanPoints) || !kalmanPoints.length) return crosses;

            const ema21 = calculateEMA(candles, 21);
            if (!ema21 || ema21.length < 2) return crosses;

            const kalmanMap = new Map();
            kalmanPoints.forEach(function (p) {
                if (!p) return;
                const t = (p.time !== undefined) ? p.time : p.date;
                const cell = timeToCell(t);
                const value = Number(p.value);
                if (isFinite(cell) && isFinite(value)) kalmanMap.set(cell, value);
            });

            let prevDiff = null;
            for (const p of ema21) {
                const k = kalmanMap.get(timeToCell(p.time));
                if (k === undefined) continue;
                const diff = k - p.value; // >0 = Kalman di atas EMA21
                if (prevDiff !== null) {
                    const epsilon = Math.max(0.01, Math.abs(p.value) * 0.0005);
                    if (prevDiff <= 0 && diff > epsilon) crosses.push({ time: p.time, type: 'golden' });
                    else if (prevDiff >= 0 && diff < -epsilon) crosses.push({ time: p.time, type: 'death' });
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
            // Peta tanggal WIB -> candle PERTAMA hari itu (untuk jurnal harian
            // yang dipetakan ke chart intraday).
            const dateToRawTime = new Map();
            for (const c of candles) {
                const cell = timeToCell(c.time);
                if (isFinite(cell)) cellToRawTime.set(cell, c.time);
                const key = dateKeyOf(c.time);
                if (key && !dateToRawTime.has(key)) dateToRawTime.set(key, c.time);
            }

            // --- Cross Kalman vs EMA21 (GC / DC) — simbol kecil, tanpa teks ---
            if (markersEnabled.cross) {
                const crosses = detectKalmanEmaCrosses(candles, window.lastFetchedKalman || []);
                for (const c of crosses) {
                    const raw = cellToRawTime.get(timeToCell(c.time));
                    if (raw === undefined) continue;
                    if (c.type === 'golden') {
                        markers.push({
                            time: raw, position: 'belowBar', color: '#c8f526',
                            shape: 'arrowUp', text: '', size: 1
                        });
                    } else {
                        markers.push({
                            time: raw, position: 'aboveBar', color: '#f85149',
                            shape: 'arrowDown', text: '', size: 1
                        });
                    }
                }
            }

            // --- Hasil sinyal jurnal (kalibrasi visual: sinyal yang sudah terbukti) ---
            if (markersEnabled.journal && journalData && Array.isArray(journalData.signals)) {
                // Funnel bisa mencatat beberapa sinyal identik pada tanggal sama.
                // Gabungkan jadi SATU marker + jumlah, bukan tumpukan label.
                const groupedJournal = new Map();
                for (const s of journalData.signals) {
                    if (!s.date) continue;
                    const key = dateKeyOf(s.date);
                    // Utamakan petakan tanggal WIB ke candle pertama hari itu
                    // (bekerja di 1m/5m/15m/1H/4H); fallback ke cell eksak untuk
                    // candle harian bertanggal string.
                    let raw = key ? dateToRawTime.get(key) : undefined;
                    if (raw === undefined) raw = cellToRawTime.get(timeToCell(s.date));
                    if (raw === undefined) continue;

                    let marker = null;
                    if (s.result === 'win') {
                        marker = {
                            time: raw, position: 'belowBar', color: '#3fb950',
                            shape: 'circle',
                            text: `✔ ${s.R !== null && s.R !== undefined ? '+' + Number(s.R).toFixed(1) + 'R' : 'WIN'}`,
                            size: 1
                        };
                    } else if (s.result === 'loss') {
                        marker = {
                            time: raw, position: 'aboveBar', color: '#f85149',
                            shape: 'circle',
                            text: `✖ ${s.R !== null && s.R !== undefined ? Number(s.R).toFixed(1) + 'R' : 'LOSS'}`,
                            size: 1
                        };
                    }
                    // Sinyal "open" sengaja tidak ditandai: labelnya menutup candle.
                    if (!marker) continue;

                    const groupKey = `${marker.time}|${marker.text}`;
                    const existing = groupedJournal.get(groupKey);
                    if (existing) existing.count += 1;
                    else groupedJournal.set(groupKey, { marker: marker, count: 1 });
                }
                for (const entry of groupedJournal.values()) {
                    if (entry.count > 1) entry.marker.text = `${entry.marker.text} ×${entry.count}`;
                    markers.push(entry.marker);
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
