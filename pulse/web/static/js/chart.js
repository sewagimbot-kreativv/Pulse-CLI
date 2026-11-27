// Pulse Chart Module — LightweightCharts & Technical Indicators

var chart = null;
var candleSeries = null;
var volumeSeries = null;
var ema21Series = null;
var ema50Series = null;
var bb1UpperSeries = null;
var bb1LowerSeries = null;
var bb2UpperSeries = null;
var bb2LowerSeries = null;
var bb1ZoneUpperSeries = null;
var bb1ZoneLowerSeries = null;
var rsiSeries = null;
var volAvgSeries = null;
var obvSeries = null;
var vpdSeries = null;
var kalmanSeries = null;
var currentPeriod = "1day";
// Default startup: Candle/Volume + EMA + Flow(Kalman) + RSI ON.
// BB1/BB2/OBV/VPD default OFF agar chart tidak kusut; tetap bisa diaktifkan.
// Telemetri alur dana selalu tampil (chip Flow = garis Kalman).
var activeIndicators = { ema: true, bb1: false, bb2: false, rsi: true, obv: false, kalman: true, vpd: false };
var lastFetchedKalman = [];
var activeSingleTicker = "IHSG";
var lastFetchedCandles = [];
var identityToken = 0;
var chartRequestToken = 0;
var chartAbortController = null;
var activeChartPeriod = "1day";

// Swiss price-scale legend: smaller mono type + shorter titles keep the right
// axis column compact without hiding the values traders still need.
const SWISS_AXIS_FONT_SIZE = 9;
const SWISS_AXIS_FONT_FAMILY = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace";

// Initialize UI Elements
var tickerInput = document.getElementById("ticker-input");
var loadBtn = document.getElementById("load-btn");
var loadingOverlay = document.getElementById("loading-overlay");
var errorOverlay = document.getElementById("error-overlay");
var errorText = document.getElementById("error-text");
var tfButtons = document.querySelectorAll(".tf-btn");


        function createChart() {
            const container = document.getElementById("chart-container");
            container.innerHTML = ""; // Clear container

            if (typeof LightweightCharts === 'undefined') {
                const errorDiv = document.createElement("div");
                errorDiv.style.color = "var(--danger)";
                errorDiv.style.padding = "20px";
                errorDiv.style.textAlign = "center";
                errorDiv.style.fontWeight = "600";
                errorDiv.innerText = "Error: TradingView Lightweight Charts library failed to load from CDN. Please check your internet connection.";
                container.appendChild(errorDiv);
                console.error("LightweightCharts library is not defined");
                return;
            }

            try {
                chart = LightweightCharts.createChart(container, {
                    layout: {
                        background: { type: 'solid', color: '#181820' },
                        textColor: '#94A3B8',
                        fontFamily: SWISS_AXIS_FONT_FAMILY,
                        fontSize: SWISS_AXIS_FONT_SIZE,
                    },
                    grid: {
                        vertLines: { color: 'rgba(255, 255, 255, 0.04)', style: 1 },
                        horzLines: { color: 'rgba(255, 255, 255, 0.04)', style: 1 },
                    },
                    crosshair: {
                        mode: LightweightCharts.CrosshairMode.Normal,
                    },
                    rightPriceScale: {
                        borderColor: '#30363d',
                        alignLabels: true,
                        ticksVisible: false,
                        entireTextOnly: false,
                    },
                    timeScale: {
                        borderColor: '#30363d',
                        timeVisible: true,
                        secondsVisible: false,
                        rightOffset: 12,
                    },
                });

                // Top 52% reserved strictly for Price Candlesticks & MAs
                chart.priceScale('right').applyOptions({
                    scaleMargins: {
                        top: 0.04,
                        bottom: 0.44,
                    },
                });

                // Add candle series with version fallback
                // Warna awal dari palet terpusat; akan di-refresh oleh syncChartTheme().
                const initialPalette = getChartPalette();
                const candleOptions = {
                    upColor: initialPalette.upBody || initialPalette.up,
                    downColor: initialPalette.downBody || initialPalette.down,
                    borderDownColor: initialPalette.down,
                    borderUpColor: initialPalette.up,
                    wickDownColor: initialPalette.down,
                    wickUpColor: initialPalette.up,
                };
                if (typeof chart.addCandlestickSeries === 'function') {
                    candleSeries = chart.addCandlestickSeries(candleOptions);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.CandlestickSeries) {
                    candleSeries = chart.addSeries(LightweightCharts.CandlestickSeries, candleOptions);
                }

                // Add EMA Lines (21, 50)
                // lastValueVisible=false: matikan label kanan agar tidak bertumpuk
                const ema21Opt = { color: '#38bdf8', lineWidth: 1.5, title: 'E21', lastValueVisible: false, priceLineVisible: false };
                const ema50Opt = { color: '#f0883e', lineWidth: 1.5, title: 'E50', lastValueVisible: false, priceLineVisible: false };
                if (typeof chart.addLineSeries === 'function') {
                    ema21Series = chart.addLineSeries(ema21Opt);
                    ema50Series = chart.addLineSeries(ema50Opt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    ema21Series = chart.addSeries(LightweightCharts.LineSeries, ema21Opt);
                    ema50Series = chart.addSeries(LightweightCharts.LineSeries, ema50Opt);
                }

                // BB1 zona tipis: dua area series translusen yang saling bertumpuk.
                // LightweightCharts 4.0.1 belum menyediakan topValue/bottomValue,
                // jadi area atas (upper → bawah) + area bawah (lower → atas)
                // menghasilkan pita yang sedikit lebih pekat DI ANTARA kedua garis.
                const bb1ZoneOpt = {
                    lineColor: 'rgba(255, 255, 255, 0)',
                    topColor: 'rgba(226, 232, 240, 0.09)',
                    bottomColor: 'rgba(226, 232, 240, 0.03)',
                    priceLineVisible: false,
                    lastValueVisible: false,
                    crosshairMarkerVisible: false,
                };
                if (typeof chart.addAreaSeries === 'function') {
                    bb1ZoneUpperSeries = chart.addAreaSeries(bb1ZoneOpt);
                    bb1ZoneLowerSeries = chart.addAreaSeries(Object.assign({}, bb1ZoneOpt, { invertFilledArea: true }));
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.AreaSeries) {
                    bb1ZoneUpperSeries = chart.addSeries(LightweightCharts.AreaSeries, bb1ZoneOpt);
                    bb1ZoneLowerSeries = chart.addSeries(LightweightCharts.AreaSeries, Object.assign({}, bb1ZoneOpt, { invertFilledArea: true }));
                }

                // Add BB1 Lines (20, 0.7) — putus-putus, tanpa label kanan.
                const bb1Dash = (typeof LightweightCharts !== 'undefined' && LightweightCharts.LineStyle)
                    ? LightweightCharts.LineStyle.Dashed : 2;
                const bb1UpperOpt = { color: 'rgba(226, 232, 240, 0.7)', lineWidth: 1.2, lineStyle: bb1Dash, title: 'B1H', lastValueVisible: false, priceLineVisible: false };
                const bb1LowerOpt = { color: 'rgba(226, 232, 240, 0.7)', lineWidth: 1.2, lineStyle: bb1Dash, title: 'B1L', lastValueVisible: false, priceLineVisible: false };

                if (typeof chart.addLineSeries === 'function') {
                    bb1UpperSeries = chart.addLineSeries(bb1UpperOpt);
                    bb1LowerSeries = chart.addLineSeries(bb1LowerOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    bb1UpperSeries = chart.addSeries(LightweightCharts.LineSeries, bb1UpperOpt);
                    bb1LowerSeries = chart.addSeries(LightweightCharts.LineSeries, bb1LowerOpt);
                }

                // Add BB2 Lines (Gold / Amber — default OFF, tanpa label kanan)
                const bb2Opt = { color: '#fbbf24', lineWidth: 1.5, title: 'B2', lastValueVisible: false, priceLineVisible: false };
                if (typeof chart.addLineSeries === 'function') {
                    bb2UpperSeries = chart.addLineSeries(bb2Opt);
                    bb2LowerSeries = chart.addLineSeries(bb2Opt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    bb2UpperSeries = chart.addSeries(LightweightCharts.LineSeries, bb2Opt);
                    bb2LowerSeries = chart.addSeries(LightweightCharts.LineSeries, bb2Opt);
                }

                // Add Volume Histogram in Middle Sub-chart Section (58% to 78%)
                const volOpt = {
                    color: '#26a69a',
                    priceFormat: { type: 'volume' },
                    priceScaleId: 'vol_scale',
                };
                if (typeof chart.addHistogramSeries === 'function') {
                    volumeSeries = chart.addHistogramSeries(volOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.HistogramSeries) {
                    volumeSeries = chart.addSeries(LightweightCharts.HistogramSeries, volOpt);
                }

                if (chart.priceScale('vol_scale')) {
                    chart.priceScale('vol_scale').applyOptions({
                        scaleMargins: {
                            top: 0.58,
                            bottom: 0.22,
                        },
                        visible: false,
                    });
                }

                // P1: Garis referensi volume rata-rata 20D (di panel volume yang sama)
                const volAvgOpt = {
                    color: 'rgba(148, 163, 184, 0.75)',
                    lineWidth: 1,
                    title: 'VAVG20',
                    priceScaleId: 'vol_scale',
                    lastValueVisible: false,
                    priceLineVisible: false,
                };
                if (typeof chart.addLineSeries === 'function') {
                    volAvgSeries = chart.addLineSeries(volAvgOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    volAvgSeries = chart.addSeries(LightweightCharts.LineSeries, volAvgOpt);
                }

                // Add RSI Sub-chart strictly in Bottom 18% Box (82% to 98%) with Orange Line
                const rsiOpt = {
                    color: '#f97316',
                    lineWidth: 2,
                    title: 'RSI',
                    priceScaleId: 'rsi_scale',
                    // Swiss axis: integer RSI labels (80 / 50 / 20 / 41) instead of 80.00.
                    priceFormat: { type: 'price', precision: 0, minMove: 1 },
                };
                if (typeof chart.addLineSeries === 'function') {
                    rsiSeries = chart.addLineSeries(rsiOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    rsiSeries = chart.addSeries(LightweightCharts.LineSeries, rsiOpt);
                }

                if (chart.priceScale('rsi_scale')) {
                    chart.priceScale('rsi_scale').applyOptions({
                        scaleMargins: {
                            top: 0.82,
                            bottom: 0.02,
                        },
                        visible: false,
                    });
                }

                // Add subtle dashed reference lines (20 (OS) - 50 - 80 (OB)) for RSI
                if (rsiSeries && typeof rsiSeries.createPriceLine === 'function') {
                    try {
                        const styleDashed = LightweightCharts.LineStyle ? LightweightCharts.LineStyle.Dashed : 2;
                        rsiSeries.createPriceLine({
                            price: 80,
                            color: 'rgba(244, 63, 94, 0.6)',
                            lineStyle: styleDashed,
                            axisLabelVisible: true,
                            title: '80'
                        });
                        rsiSeries.createPriceLine({
                            price: 50,
                            color: 'rgba(139, 148, 158, 0.4)',
                            lineStyle: styleDashed,
                            axisLabelVisible: true,
                            title: '50'
                        });
                        rsiSeries.createPriceLine({
                            price: 20,
                            color: 'rgba(46, 160, 67, 0.6)',
                            lineStyle: styleDashed,
                            axisLabelVisible: true,
                            title: '20'
                        });
                    } catch (e) { console.warn("RSI price line warning:", e); }
                }

                // OBV Overlay (Tier-A money-flow proxy) — rose line on its own scale.
                // Tetap bisa dibaca saat data broker EOD absen (graceful degradation).
                const obvOpt = { color: '#F472B6', lineWidth: 2, title: 'OBV', priceScaleId: 'obv_scale', lastValueVisible: false };
                if (typeof chart.addLineSeries === 'function') {
                    obvSeries = chart.addLineSeries(obvOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    obvSeries = chart.addSeries(LightweightCharts.LineSeries, obvOpt);
                }
                if (chart.priceScale('obv_scale')) {
                    chart.priceScale('obv_scale').applyOptions({
                        scaleMargins: { top: 0.05, bottom: 0.55 },
                        autoScale: true,
                        visible: false,
                    });
                }

                // VPD (Volume-Price Divergence) — garis volume relatif (rasio vs avg 20D)
                // pada skala tersendiri. Divergensi harga vs volume (pivot-based)
                // dibaca dari pergerakan garis ini melawan tren harga.
                const vpdOpt = { color: '#2DD4BF', lineWidth: 2, title: 'VPD', priceScaleId: 'vpd_scale', lastValueVisible: false };
                if (typeof chart.addLineSeries === 'function') {
                    vpdSeries = chart.addLineSeries(vpdOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    vpdSeries = chart.addSeries(LightweightCharts.LineSeries, vpdOpt);
                }
                if (chart.priceScale('vpd_scale')) {
                    chart.priceScale('vpd_scale').applyOptions({
                        scaleMargins: { top: 0.05, bottom: 0.55 },
                        autoScale: true,
                        visible: false,
                    });
                }

                // Garis Kalman fair-value — DERET dari /api/history. Sengaja di
                // skala harga yang sama dengan candle (tanpa priceScaleId) agar
                // posisi harga vs ekuilibrium langsung terbaca. Tanpa label kanan
                // supaya poros harga tidak bertumpuk dengan level plan.
                // Ungu gelap matte: jelas terbedakan dari candle hijau/merah,
                // EMA biru, BB abu/amber, OBV rose, dan VPD teal (bukan neon glow).
                const kalmanOpt = { color: '#8B5CF6', lineWidth: 2.5, title: 'KLM', lastValueVisible: false, priceLineVisible: false };
                if (typeof chart.addLineSeries === 'function') {
                    kalmanSeries = chart.addLineSeries(kalmanOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    kalmanSeries = chart.addSeries(LightweightCharts.LineSeries, kalmanOpt);
                }

                // Responsive sizing
                const resizeObserver = new ResizeObserver(entries => {
                    if (entries.length === 0 || entries[0].target !== container) return;
                    const { width, height } = entries[0].contentRect;
                    chart.resize(width, height);
                });
                resizeObserver.observe(container);

                // Initial Theme Synchronization
                syncChartTheme(window.PulseTheme ? window.PulseTheme.get() : 'neon');

                // Drawing tools (Fibonacci / trendline) menempel pada chart yang baru dibuat.
                if (window.PulseDrawingTools && typeof window.PulseDrawingTools.onChartReady === 'function') {
                    window.PulseDrawingTools.onChartReady();
                }
            } catch (err) {
                console.error("Failed to initialize lightweight chart:", err);
                container.innerHTML = `<div style="color: var(--danger); padding: 20px; text-align: center;">Error initializing chart: ${err.message}</div>`;
            }
        }

        // ==========================================================================
        // Palet chart terpusat — SATU sumber warna untuk candle, volume, dan marker.
        // Dengan ini candle naik & bar volume naik dijamin selalu sama persis,
        // dan keduanya tetap ikut berubah saat pengguna berganti tema.
        // ==========================================================================
        function getChartPalette() {
            const theme = (window.PulseTheme ? window.PulseTheme.get() : null) || 'neon';
            const palettes = {
                // Neon Lime: hijau mint (--accent-green) agar konsisten dengan
                // nuansa hijau untuk sinyal buy; putih body = hijau tua agar kontras.
                neon: { up: '#86efac', upBody: '#22c55e', down: '#ff5555', downBody: '#e64545' },
                yellow: { up: '#addbbb', upBody: '#7fb894', down: '#e67575', downBody: '#cf5c5c' },
                earthy: { up: '#789382', upBody: '#5f7a6a', down: '#d9776c', downBody: '#c4635a' },
                // Slate (FIOS 2.0): emerald/koral matte sesuai palet Architectural Grid.
                slate: { up: '#34d399', upBody: '#10b981', down: '#f87171', downBody: '#ef4444' },
            };
            return palettes[theme] || palettes.neon;
        }
        window.getChartPalette = getChartPalette;

        // Ubah hex (#rrggbb) menjadi rgba dengan alpha tertentu.
        function hexToRgba(hex, alpha) {
            const h = (hex || '').replace('#', '');
            if (h.length !== 6) return hex;
            const r = parseInt(h.slice(0, 2), 16);
            const g = parseInt(h.slice(2, 4), 16);
            const b = parseInt(h.slice(4, 6), 16);
            return `rgba(${r}, ${g}, ${b}, ${alpha})`;
        }

        // Dynamic Chart Theme Synchronizer (Neon | Yellow | Earthy | Slate)
        function syncChartTheme(themeName) {
            if (!chart) return;
            const isEarthy = themeName === 'earthy';
            const isYellow = themeName === 'yellow';
            const isSlate = themeName === 'slate';

            const bgColor = isEarthy ? '#ffffff' : (isYellow ? '#18191b' : (isSlate ? '#0B0D10' : '#121214'));
            const textColor = isEarthy ? '#2d312e' : (isYellow ? '#94969c' : (isSlate ? '#7E8694' : '#a1a1aa'));
            const gridColor = isEarthy ? 'rgba(0, 0, 0, 0.06)' : 'rgba(255, 255, 255, 0.04)';
            const borderColor = isEarthy ? '#e2e0d8' : (isYellow ? '#313338' : (isSlate ? '#1E222B' : '#27272a'));

            // Candlestick Colors — dari SATU sumber palet terpusat
            const palette = getChartPalette();
            const upColor = palette.up;
            const downColor = palette.down;
            // Body lebih pekat dari wick agar candle terlihat tegas & premium.
            const upBody = palette.upBody || upColor;
            const downBody = palette.downBody || downColor;

            chart.applyOptions({
                layout: {
                    background: { type: 'solid', color: bgColor },
                    textColor: textColor,
                    fontFamily: SWISS_AXIS_FONT_FAMILY,
                    fontSize: SWISS_AXIS_FONT_SIZE,
                },
                grid: {
                    vertLines: { color: gridColor },
                    horzLines: { color: gridColor },
                },
                rightPriceScale: {
                    borderColor: borderColor,
                    alignLabels: true,
                    ticksVisible: false,
                    entireTextOnly: false,
                },
                timeScale: { borderColor: borderColor }
            });

            if (candleSeries) {
                candleSeries.applyOptions({
                    upColor: upBody,
                    downColor: downBody,
                    borderDownColor: downColor,
                    borderUpColor: upColor,
                    wickDownColor: downColor,
                    wickUpColor: upColor,
                });
            }

            // Volume & avg-line ikut palet yang sama agar konsisten dengan candle.
            recolorVolumeVolatility(downColor);

            if (volAvgSeries) {
                volAvgSeries.applyOptions({
                    color: isEarthy ? 'rgba(45, 49, 46, 0.6)' : 'rgba(148, 163, 184, 0.75)'
                });
            }

            // Swatch legenda ikut warna candle agar tidak ada dua sistem warna berbeda.
            const swatchUp = document.getElementById('legend-candle-up');
            const swatchDown = document.getElementById('legend-candle-down');
            if (swatchUp) swatchUp.style.background = upBody;
            if (swatchDown) swatchDown.style.background = downBody;
        }
        window.syncChartTheme = syncChartTheme;

        // Warnai ulang bar volume memakai palet terpusat (dipanggil saat tema berubah).
        // Warna up/down HARUS identik dengan candle agar tidak terlihat seperti dua sistem berbeda.
        function recolorVolumeVolatility(downOverride) {
            if (!volumeSeries || !lastFetchedCandles || !lastFetchedCandles.length) return;
            const pal = getChartPalette();
            const upHex = pal.up;
            const downHex = downOverride || pal.down;

            // Arah warna mengikuti candle yang tampil (Heikin Ashi / standar).
            const display = (typeof getDisplayCandles === 'function') ? getDisplayCandles(lastFetchedCandles) : lastFetchedCandles;
            const volData = lastFetchedCandles.map((c, i) => {
                const d = display[i] || c;
                const prevClose = i > 0 ? (display[i - 1] || lastFetchedCandles[i - 1]).close : d.close;
                const isUp = d.close >= prevClose;
                return { time: c.time, value: c.volume, isUp: isUp };
            });

            const AVG_WIN = 20;
            for (let i = 0; i < volData.length; i++) {
                const from = Math.max(0, i - AVG_WIN + 1);
                let sum = 0, n = 0;
                for (let j = from; j <= i; j++) { sum += volData[j].value || 0; n++; }
                const avg = n > 0 ? sum / n : 0;
                const spike = avg > 0 && volData[i].value >= avg * 1.5;
                const alpha = spike ? 1 : 0.34;
                volData[i].color = volData[i].isUp ? hexToRgba(upHex, alpha) : hexToRgba(downHex, alpha);
                delete volData[i].isUp;
            }

            try { volumeSeries.setData(volData); } catch (e) { /* noop */ }
        }
        window.recolorVolumeVolatility = recolorVolumeVolatility;

        // Calculate Exponential Moving Average (Adaptive for periods like 200 on short timeframes)
        function calculateEMA(data, period) {
            const result = [];
            if (!data || data.length === 0) return result;

            const effectivePeriod = Math.min(period, data.length);
            const k = 2 / (effectivePeriod + 1);
            let sum = 0;
            for (let i = 0; i < effectivePeriod; i++) {
                sum += data[i].close;
            }
            let ema = sum / effectivePeriod;
            result.push({ time: data[effectivePeriod - 1].time, value: ema });

            for (let i = effectivePeriod; i < data.length; i++) {
                ema = (data[i].close - ema) * k + ema;
                result.push({ time: data[i].time, value: ema });
            }
            return result;
        }

        // Calculate Bollinger Bands (Length, Multiplier, Offset)
        function calculateBollinger(data, period = 20, multiplier = 2.0, offset = 0) {
            const upper = [];
            const lower = [];
            if (!data || data.length < period) return { upper, lower };

            for (let i = 0; i < data.length; i++) {
                if (i < period - 1) continue;
                let sum = 0;
                for (let j = 0; j < period; j++) {
                    sum += data[i - j].close;
                }
                const mean = sum / period;
                let variance = 0;
                for (let j = 0; j < period; j++) {
                    variance += Math.pow(data[i - j].close - mean, 2);
                }
                const stdDev = Math.sqrt(variance / period);

                const targetIdx = i + offset;
                if (targetIdx >= 0 && targetIdx < data.length) {
                    upper.push({ time: data[targetIdx].time, value: mean + multiplier * stdDev });
                    lower.push({ time: data[targetIdx].time, value: mean - multiplier * stdDev });
                } else if (offset === 0) {
                    upper.push({ time: data[i].time, value: mean + multiplier * stdDev });
                    lower.push({ time: data[i].time, value: mean - multiplier * stdDev });
                }
            }
            return { upper, lower };
        }

        // P1: Hitung Bollinger Band Width (squeeze detector).
        // BBW = (upper - lower) / middle. Squeeze = BBW di bawah persentil ke-20
        // dari 120 bar terakhir → energi terkompresi, waspadai ekspansi.
        function calculateBBWidth(data, period = 20, multiplier = 2.0) {
            const out = [];
            if (!data || data.length < period) return out;

            for (let i = period - 1; i < data.length; i++) {
                let sum = 0;
                for (let j = 0; j < period; j++) sum += data[i - j].close;
                const mean = sum / period;
                let variance = 0;
                for (let j = 0; j < period; j++) variance += Math.pow(data[i - j].close - mean, 2);
                const stdDev = Math.sqrt(variance / period);
                if (mean === 0) continue;
                out.push({ time: data[i].time, value: ((2 * multiplier * stdDev) / mean) * 100 });
            }
            return out;
        }

        // Deteksi bar terakhir berada di kondisi squeeze + hitung durasi squeeze.
        function detectSqueeze(candles) {
            if (!candles || candles.length < 40) return null;
            const widths = calculateBBWidth(candles, 20, 2.0);
            if (widths.length < 20) return null;

            const lookback = widths.slice(-120);
            const sorted = lookback.map(w => w.value).slice().sort((a, b) => a - b);
            const p20 = sorted[Math.floor(sorted.length * 0.2)];
            const current = widths[widths.length - 1].value;

            // Hitung berapa bar berturut-turut di bawah ambang squeeze
            let streak = 0;
            for (let i = widths.length - 1; i >= 0; i--) {
                if (widths[i].value <= p20) streak++;
                else break;
            }

            return {
                isSqueeze: current <= p20,
                bbw: current,
                threshold: p20,
                streak: streak
            };
        }

        // Calculate RSI (14)
        function calculateRSI(data, period = 14) {
            const result = [];
            if (data.length <= period) return result;

            let gains = 0;
            let losses = 0;

            for (let i = 1; i <= period; i++) {
                const diff = data[i].close - data[i - 1].close;
                if (diff >= 0) gains += diff;
                else losses -= diff;
            }

            let avgGain = gains / period;
            let avgLoss = losses / period;
            let rs = avgLoss === 0 ? 100 : avgGain / avgLoss;
            let rsi = 100 - (100 / (1 + rs));
            result.push({ time: data[period].time, value: rsi });

            for (let i = period + 1; i < data.length; i++) {
                const diff = data[i].close - data[i - 1].close;
                const gain = diff >= 0 ? diff : 0;
                const loss = diff < 0 ? -diff : 0;

                avgGain = (avgGain * (period - 1) + gain) / period;
                avgLoss = (avgLoss * (period - 1) + loss) / period;

                rs = avgLoss === 0 ? 100 : avgGain / avgLoss;
                rsi = 100 - (100 / (1 + rs));
                result.push({ time: data[i].time, value: rsi });
            }

            return result;
        }

        // OBV (On-Balance Volume) — proxy Tier-A alur dana ketika data broker EOD
        // tidak tersedia. Menjumlah volume saat close naik, mengurangi saat turun.
        function calculateOBV(data) {
            const result = [];
            if (!data || data.length === 0) return result;
            let obv = 0;
            result.push({ time: data[0].time, value: 0 });
            for (let i = 1; i < data.length; i++) {
                const prev = data[i - 1].close;
                const cur = data[i].close;
                const vol = data[i].volume || 0;
                if (cur > prev) obv += vol;
                else if (cur < prev) obv -= vol;
                result.push({ time: data[i].time, value: obv });
            }
            return result;
        }

        // Deteksi divergence OBV vs price secara sederhana (paruh awal vs paruh akhir).
        // Cermin dari logika anti_distribution.py di backend (Tier-A fallback).
        function detectOBVDivergence(data) {
            if (!data || data.length < 20) return 'none';
            const obv = calculateOBV(data);
            const half = Math.floor(obv.length / 2);
            const firstHalf = obv.slice(0, half);
            const secondHalf = obv.slice(half);
            const firstOBV = firstHalf[firstHalf.length - 1]?.value - firstHalf[0]?.value;
            const secondOBV = secondHalf[secondHalf.length - 1]?.value - secondHalf[0]?.value;
            const firstClose = data[half - 1]?.close - data[0]?.close;
            const secondClose = data[data.length - 1]?.close - data[half]?.close;
            if (secondClose > 0 && secondOBV < 0) return 'bearish';
            if (secondClose < 0 && secondOBV > 0) return 'bullish';
            return 'none';
        }

        // =====================================================================
        // VPD — Volume × Price Divergence (pivot-based, Option B)
        //--------------------------------------------------------------------
        // Logika: deteksi swing pivot (high/low) pada harga dengan lookback kiri
        // & kanan, lalu bandingkan VOLUME di pivot tersebut.
        //   - Harga membuat Higher High TAPI volume di pivot turun  -> BEARISH
        //   - Harga membuat Lower Low   TAPI volume di pivot naik   -> BULLISH
        //   - Harga & volume bergerak searah                        -> KONFIRMASI
        // Murni Tier-A (dari candle + volume), konsisten dengan semangat VSA di
        // modul absorption/anti_distribution backend.
        // =====================================================================
        function detectPivots(data, left = 3, right = 3) {
            const highs = [];
            const lows = [];
            for (let i = left; i < data.length - right; i++) {
                let isHigh = true, isLow = true;
                for (let j = i - left; j <= i + right; j++) {
                    if (j === i) continue;
                    if (data[j].high >= data[i].high) isHigh = false;
                    if (data[j].low <= data[i].low) isLow = false;
                }
                if (isHigh) highs.push({ index: i, time: data[i].time, price: data[i].high, volume: data[i].volume || 0 });
                if (isLow) lows.push({ index: i, time: data[i].time, price: data[i].low, volume: data[i].volume || 0 });
            }
            return { highs, lows };
        }

        // Garis VPD: rasio volume harian terhadap rata-rata 20D (relatif, 1.0 = normal).
        function calculateVPDLine(data, period = 20) {
            const result = [];
            if (!data || data.length === 0) return result;
            for (let i = 0; i < data.length; i++) {
                const from = Math.max(0, i - period + 1);
                let sum = 0, n = 0;
                for (let j = from; j <= i; j++) { sum += data[j].volume || 0; n++; }
                const avg = n > 0 ? sum / n : 0;
                const ratio = avg > 0 ? (data[i].volume || 0) / avg : 1.0;
                result.push({ time: data[i].time, value: ratio });
            }
            return result;
        }

        // =====================================================================
        // Regresi linear (kemiringan) untuk X = 0..n-1.
        // Dasar deteksi divergensi: bandingkan SLOPE, bukan nilai absolut.
        // =====================================================================
        function linregSlope(values) {
            const n = values.length;
            if (n < 2) return 0;
            let sx = 0, sy = 0, sxy = 0, sxx = 0;
            for (let i = 0; i < n; i++) {
                sx += i; sy += values[i]; sxy += i * values[i]; sxx += i * i;
            }
            const denom = n * sxx - sx * sx;
            return denom === 0 ? 0 : (n * sxy - sx * sy) / denom;
        }

        // Rata-rata volume bergerak 3-bar (kurangi noise) untuk sebuah segmen.
        function smoothedVolume(seg) {
            return seg.map((d, i) => {
                const from = Math.max(0, i - 2);
                let s = 0, n = 0;
                for (let k = from; k <= i; k++) { s += seg[k].volume || 0; n++; }
                return n > 0 ? s / n : 0;
            });
        }

        // =====================================================================
        // VPD — Volume × Price Divergence (SLOPE-BASED)
        //--------------------------------------------------------------------
        // Definisi baku:
        //   - Bearish divergence: slope HARGA positif, slope VOLUME negatif
        //     (harga naik tapi partisipasi volume menurun -> distribusi).
        //   - Bullish divergence: slope HARGA negatif, slope VOLUME positif
        //     (harga turun tapi volume naik -> absorpsi/akumulasi).
        //   - Konfirmasi: harga & volume bergerak SEARAH.
        //
        // KUNCI KONSISTENSI TIMEFRAME: perhitungan memakai jendela TRAILING TETAP
        // (VPD_LOOKBACK bar terakhir), sehingga 4H/1M/3M/6M/1Y menghasilkan sinyal
        // yang SAMA untuk aksi harga/volume terbaru — tidak bergantung panjang window.
        // Murni Tier-A (dari candle + volume), konsisten dengan semangat VSA.
        // =====================================================================
        const VPD_LOOKBACK = 20;      // bar terakhir yang dibandingkan (tetap)
        const VPD_PRICE_TH = 0.02;    // ambang slope harga (%/bar)
        const VPD_VOL_TH = 0.05;      // ambang slope volume (%/bar)

        function detectVPDivergence(data, lookback = VPD_LOOKBACK) {
            if (!data || data.length < Math.min(lookback, 10)) {
                return { signal: 'none', detail: '' };
            }
            // Jendela trailing TETAP -> konsisten lintas timeframe.
            const seg = data.slice(-lookback);
            const vols = smoothedVolume(seg);

            const pSlope = linregSlope(seg.map(d => d.close));
            const vSlope = linregSlope(vols);

            const avgPrice = seg.reduce((s, d) => s + d.close, 0) / seg.length;
            const avgVol = vols.reduce((s, v) => s + v, 0) / vols.length;
            // Normalisasi: perubahan relatif per bar (independen skala harga/volume).
            const pPct = avgPrice ? (pSlope / avgPrice) * 100 : 0;
            const vPct = avgVol ? (vSlope / avgVol) * 100 : 0;

            const pUp = pPct > VPD_PRICE_TH;
            const pDown = pPct < -VPD_PRICE_TH;
            const vUp = vPct > VPD_VOL_TH;
            const vDown = vPct < -VPD_VOL_TH;

            const pLabel = `${pPct >= 0 ? '+' : ''}${pPct.toFixed(2)}%/bar`;
            const vLabel = `${vPct >= 0 ? '+' : ''}${vPct.toFixed(2)}%/bar`;

            if (pUp && vDown) {
                return { signal: 'bearish', detail: `Harga ${pLabel} tapi volume ${vLabel} (kenaikan tanpa dukungan partisipasi)` };
            }
            if (pDown && vUp) {
                return { signal: 'bullish', detail: `Harga ${pLabel} tapi volume ${vLabel} (absorpsi/akumulasi di bawah)` };
            }
            if ((pUp && vUp) || (pDown && vDown)) {
                return { signal: 'confirm', detail: `Harga ${pLabel} & volume ${vLabel} searah` };
            }
            return { signal: 'none', detail: `Slope lemah (harga ${pLabel}, volume ${vLabel})` };
        }

        function renderIndicators(candles) {
            if (!candles || candles.length === 0) return;

            // Sumber indikator mengikuti toggle "Indikator: HA / Harga Aktual".
            // Saat candle standar, getIndicatorCandles() otomatis mengembalikan
            // harga aktual (lihat chart-mode.js).
            const src = (typeof getIndicatorCandles === 'function') ? getIndicatorCandles(candles) : candles;

            // Compute and update EMAs safely (EMA 21, EMA 50)
            const ema21 = calculateEMA(src, 21);
            const ema50 = calculateEMA(src, 50);
            if (ema21Series) ema21Series.setData(activeIndicators.ema ? ema21 : []);
            if (ema50Series) ema50Series.setData(activeIndicators.ema ? ema50 : []);

            // Read custom Bollinger Bands settings from drawer
            const bb1Len = parseInt(document.getElementById('bb1-len')?.value || 20);
            const bb1Mult = parseFloat(document.getElementById('bb1-mult')?.value || 0.7);
            const bb1Offset = parseInt(document.getElementById('bb1-offset')?.value || 0);

            const bb2Len = parseInt(document.getElementById('bb2-len')?.value || 20);
            const bb2Mult = parseFloat(document.getElementById('bb2-mult')?.value || 2.0);
            const bb2Offset = parseInt(document.getElementById('bb2-offset')?.value || 0);

            // Update Legend Text
            const bb1Legend = document.querySelector('#ind-bb1 span:last-child');
            if (bb1Legend) bb1Legend.innerText = `BB (${bb1Len},${bb1Mult})`;

            const bb2Legend = document.querySelector('#ind-bb2 span:last-child');
            if (bb2Legend) bb2Legend.innerText = `BB (${bb2Len},${bb2Mult})`;

            // Compute and update Dual Bollinger Bands with custom parameters
            const bb1 = calculateBollinger(src, bb1Len, bb1Mult, bb1Offset);
            const bb2 = calculateBollinger(src, bb2Len, bb2Mult, bb2Offset);
            // Zona fill tipis mengikuti toggle BB1 yang sama dengan garisnya.
            if (bb1ZoneUpperSeries) bb1ZoneUpperSeries.setData(activeIndicators.bb1 ? bb1.upper : []);
            if (bb1ZoneLowerSeries) bb1ZoneLowerSeries.setData(activeIndicators.bb1 ? bb1.lower : []);
            if (bb1UpperSeries) bb1UpperSeries.setData(activeIndicators.bb1 ? bb1.upper : []);
            if (bb1LowerSeries) bb1LowerSeries.setData(activeIndicators.bb1 ? bb1.lower : []);
            if (bb2UpperSeries) bb2UpperSeries.setData(activeIndicators.bb2 ? bb2.upper : []);
            if (bb2LowerSeries) bb2LowerSeries.setData(activeIndicators.bb2 ? bb2.lower : []);

            // Compute and update RSI(14) Sub-chart
            const rsi = calculateRSI(src, 14);
            if (rsiSeries) rsiSeries.setData(activeIndicators.rsi ? rsi : []);

            // Snapshot indikator untuk konsumen UI (layout arch — js/arch/hud.js).
            // Nilai yang SUDAH dihitung diekspos read-only agar klien tidak
            // menghitung ulang (doktrin "Calculate Once, Consume Everywhere").
            // Build LightweightCharts ini tidak menyediakan series.data(), jadi
            // snapshot inilah satu-satunya sumber nilai indikator yang sah.
            window.FIOS_INDICATOR_SNAPSHOT = {
                ticker: activeSingleTicker,
                ema21: ema21,
                ema50: ema50,
                rsi: rsi,
                source: (typeof effectiveIndicatorSource === 'function') ? effectiveIndicatorSource() : 'actual'
            };

            // Compute and update OBV overlay (Tier-A money-flow proxy)
            if (obvSeries) {
                const obv = calculateOBV(src);
                obvSeries.setData(activeIndicators.obv ? obv : []);
            }

            // Compute and update VPD overlay (Volume-Price Divergence, pivot-based)
            if (vpdSeries) {
                const vpdLine = calculateVPDLine(src, 20);
                vpdSeries.setData(activeIndicators.vpd ? vpdLine : []);
            }

            // Garis Kalman — deret dihitung sekali di backend (KalmanFilter1D)
            // dan dikirim lewat /api/history. Klien TIDAK menghitung ulang;
            // toggle hanya mengosongkan/mengisi data series.
            if (kalmanSeries) {
                kalmanSeries.setData(activeIndicators.kalman ? lastFetchedKalman : []);
            }

            // Telemetri alur dana SELALU aktif: panel Flow klasik & 6 kolom Arch
            // diperbarui tanpa syarat (tidak ada lagi toggle Flow).
            updateFlowPanel(candles);

            // P1: Deteksi BB Squeeze & pamerkan sebagai badge (bukan garis mentah).
            const squeeze = detectSqueeze(src);
            if (squeeze && squeeze.isSqueeze) {
                showSqueezeBadge(squeeze);
            } else {
                hideSqueezeBadge();
            }
        }

        // Panel Flow: status alur dana (SAPTA/Dow) + provenance data.
        // Sumber: OBV divergence lokal (Tier-A) dan payload orchestrator
        // (/api/v2/ticker-orchestrate -> .dow) yang kini membawa data_availability.
        function updateFlowPanel(candles) {
            const panel = document.getElementById('flow-panel');
            const content = document.getElementById('flow-panel-content');
            if (!panel || !content) return;
            panel.style.display = 'block';

            // Divergensi lokal mengikuti sumber indikator (HA / harga aktual).
            const src = (typeof getIndicatorCandles === 'function') ? getIndicatorCandles(candles) : candles;
            const obvDiv = detectOBVDivergence(src);
            const vpd = detectVPDivergence(src);
            const parts = [];

            const obvLabel = { bullish: 'Bullish (akumulasi tersembunyi)', bearish: 'Bearish (distribusi)', none: 'Tidak ada divergence' };
            parts.push(`OBV Divergence (Tier-A): <b>${obvLabel[obvDiv] || obvDiv}</b>`);

            const vpdLabel = { bullish: 'Bullish (harga turun, volume naik)', bearish: 'Bearish (harga naik, volume turun)', confirm: 'Konfirmasi (harga & volume searah)', none: 'Tidak ada sinyal' };
            const vpdColor = vpd.signal === 'bearish' ? '#f85149' : (vpd.signal === 'bullish' ? '#3fb950' : 'inherit');
            parts.push(`VPD (Volume×Price): <b style="color:${vpdColor}">${vpdLabel[vpd.signal] || vpd.signal}</b>${vpd.detail ? ' — <i>' + vpd.detail + '</i>' : ''}`);

            const ticker = (activeSingleTicker || 'IHSG').toUpperCase();
            if (typeof getOrchestratorData === 'function') {
                getOrchestratorData(ticker).then(d => {
                    if (!d || d.success === false) return;
                    const extra = [];
                    const dow = d.dow || {};
                    if (dow.phase) extra.push(`Fase Dow: <b>${dow.phase}</b>${dow.grade ? ' (' + dow.grade + ')' : ''}`);
                    if (dow.foreign_net != null) {
                        const fn = dow.foreign_net;
                        extra.push(`Asing: <b style="color:${fn >= 0 ? '#3fb950' : '#f85149'}">${fn >= 0 ? 'Net Buy' : 'Net Sell'} Rp ${(Math.abs(fn) / 1e9).toFixed(1)}B</b>`);
                    }
                    if (dow.smart_money_net != null) {
                        const sm = dow.smart_money_net;
                        extra.push(`Smart Money: <b style="color:${sm >= 0 ? '#3fb950' : '#f85149'}">${sm >= 0 ? 'Net Buy' : 'Net Sell'} Rp ${(Math.abs(sm) / 1e9).toFixed(1)}B</b>`);
                    }
                    if (dow.data_availability) {
                        const full = dow.data_availability === 'FULL';
                        extra.push(`Provenance: <b style="color:${full ? '#3fb950' : '#d29922'}">${full ? 'Broker EOD (FULL)' : 'Price Action (Tier-A)'}</b>`);
                    }
                    const v = d.verdict || {};
                    if (v.phase && v.phase.toUpperCase().includes('MARKDOWN')) {
                        extra.push('<b style="color:#f85149;">⚠ Panic/Markdown terdeteksi — hindari menangkap pisau jatuh</b>');
                    }
                    const merged = parts.concat(extra).join(' &nbsp;·&nbsp; ');
                    content.innerHTML = merged;
                }).catch(() => { content.innerHTML = parts.join(' &nbsp;·&nbsp; '); });
            } else {
                content.innerHTML = parts.join(' &nbsp;·&nbsp; ');
            }
        }

        // Rail bersama untuk semua badge status chart (anti tumpang tindih).
        function ensureStatusRail() {
            const wrapper = document.querySelector('.chart-container-wrapper');
            if (!wrapper) return null;
            let rail = document.getElementById('chart-status-rail');
            if (!rail) {
                rail = document.createElement('div');
                rail.id = 'chart-status-rail';
                rail.className = 'chart-status-rail';
                wrapper.appendChild(rail);
            }
            return rail;
        }

        // Badge "SQUEEZE" — indikator energi terkompresi (dalam rail, bukan absolute).
        function showSqueezeBadge(sq) {
            const rail = ensureStatusRail();
            if (!rail) return;
            let badge = document.getElementById('chart-squeeze-badge');
            if (!badge) {
                badge = document.createElement('span');
                badge.id = 'chart-squeeze-badge';
                badge.className = 'chart-squeeze-badge';
                rail.appendChild(badge);
            }
            badge.innerHTML = `<span class="sqz-dot"></span>SQUEEZE`;
            badge.title = `Bollinger Band Width ${sq.bbw.toFixed(2)}% (ambang ${sq.threshold.toFixed(2)}%) · ${sq.streak} bar terkompresi`;
            badge.style.display = 'inline-flex';
        }

        function hideSqueezeBadge() {
            const badge = document.getElementById('chart-squeeze-badge');
            if (badge) badge.style.display = 'none';
        }

        function toggleIndicator(indType) {
            activeIndicators[indType] = !activeIndicators[indType];
            syncIndicatorLegend();
            if (lastFetchedCandles) {
                renderIndicators(lastFetchedCandles);
                // P2: setMarkers terhapus saat series di-set ulang → pasang kembali
                if (typeof applyMarkers === 'function') {
                    applyMarkers(lastFetchedCandles, journalOverlayState ? journalOverlayState.raw : null);
                }
            }
            if (typeof applyPlanOverlay === 'function' && typeof getOrchestratorData === 'function' && activeSingleTicker) {
                // Re-render overlay agar garis plan tetap di atas setelah setData.
                getOrchestratorData(activeSingleTicker).then(d => {
                    if (d && d.success) applyPlanOverlay(d);
                }).catch(() => { });
            }
        }

        // Sinkronkan status aktif chip legend (kelas, bukan inline opacity)
        function syncIndicatorLegend() {
            Object.keys(activeIndicators).forEach(indType => {
                const el = document.getElementById('ind-' + indType);
                if (!el) return;
                const on = !!activeIndicators[indType];
                el.classList.toggle('is-off', !on);
                el.setAttribute('aria-pressed', on ? 'true' : 'false');
            });
        }
        syncIndicatorLegend();

        // ---------------------------------------------------------------------
        // Identitas header: nama emiten + sektor dari payload orchestrator yang
        // SAMA (promise getOrchestratorData sudah di-cache) — nol fetch tambahan.
        // ---------------------------------------------------------------------
        const CHART_INDEX_LABELS = {
            IHSG: 'IDX Composite Index',
            LQ45: 'IDX LQ45 Index',
            IDX30: 'IDX30 Index',
            JII: 'Jakarta Islamic Index'
        };

        function renderChartIdentity(ticker, name, sector, industry) {
            const symbolDisplay = document.getElementById('symbol-display');
            const nameDisplay = document.getElementById('name-display');
            const sectorDisplay = document.getElementById('sector-display');
            if (symbolDisplay) symbolDisplay.innerText = ticker;
            if (!nameDisplay) return;

            const indexLabel = CHART_INDEX_LABELS[ticker];
            const finalName = name || indexLabel || ticker;
            const finalSector = sector || (indexLabel ? 'Indeks' : '');
            const fullTitle = industry
                ? `${finalName} · ${finalSector} · ${industry}`
                : `${finalName}${finalSector ? ' · ' + finalSector : ''}`;

            nameDisplay.innerText = finalName;
            nameDisplay.title = fullTitle;

            if (sectorDisplay) {
                if (finalSector) {
                    sectorDisplay.innerText = indexLabel ? finalSector : `Sektor ${finalSector}`;
                    sectorDisplay.title = fullTitle;
                    sectorDisplay.hidden = false;
                } else {
                    sectorDisplay.innerText = '';
                    sectorDisplay.hidden = true;
                }
            }
        }

        function bindChartIdentity(ticker) {
            const t = (ticker || 'IHSG').toUpperCase();
            identityToken += 1;
            const token = identityToken;
            renderChartIdentity(t, null, null, null);

            // Indeks tidak punya sektor perusahaan; label statis sudah cukup.
            if (CHART_INDEX_LABELS[t] || typeof getOrchestratorData !== 'function') return;

            getOrchestratorData(t).then(d => {
                // Guard anti-race: hasil hanya dipakai bila ticker belum berganti.
                if (token !== identityToken) return;
                if (!d || d.success === false) return;
                renderChartIdentity(t, d.name, d.sector, d.industry);
            }).catch(() => { /* noop */ });
        }
        window.renderChartIdentity = renderChartIdentity;
        window.bindChartIdentity = bindChartIdentity;

        function isIntradayPeriod(p) {
            return ['1m', '5m', '15m', '1h', '4h'].indexOf(String(p || '').toLowerCase()) !== -1;
        }

        // Label timeframe pada dock AI: "SESSION: <TICKER> · 1D|1W|4H|..."
        const TF_BADGES = {
            '1m': '1m', '5m': '5m', '15m': '15m', '1h': '1H', '4h': '4H',
            '1day': '1D', '1d': '1D', '1week': '1W', '1wk': '1W',
            '1mo': '1MO', '3mo': '3M', '6mo': '6M', '1y': '1Y'
        };

        function updateDockSessionLabel(ticker, period) {
            const el = document.getElementById('dock-session-label');
            if (!el) return;
            const t = (ticker || 'IHSG').toUpperCase();
            const key = String(period || '').toLowerCase();
            const badge = TF_BADGES[key] || String(period || '').toUpperCase();
            el.textContent = `SESSION: ${t} · ${badge}`;
        }
        window.updateDockSessionLabel = updateDockSessionLabel;

        // Banner non-blocking: data fallback/stale tetap ditampilkan, chart tidak hilang.
        function showChartNotice(text) {
            let el = document.getElementById('chart-notice');
            if (!el) {
                el = document.createElement('div');
                el.id = 'chart-notice';
                (document.querySelector('.chart-card') || document.body).appendChild(el);
            }
            el.textContent = text;
            el.style.display = 'block';
        }

        function hideChartNotice() {
            const el = document.getElementById('chart-notice');
            if (el) el.style.display = 'none';
        }
        window.showChartNotice = showChartNotice;

        // Fetch data and update chart
        async function loadStockData(ticker, period) {
            const requestedTicker = (ticker || 'IHSG').toUpperCase();
            const token = ++chartRequestToken;

            // Tulis state SEBELUM fetch: TF/Retry berikutnya tidak memakai ticker
            // lama saat request sedang gagal (bug lama: overlay 4H → TF = emiten sebelumnya).
            activeSingleTicker = requestedTicker;
            activeChartPeriod = period;

            if (chartAbortController) chartAbortController.abort();
            chartAbortController = new AbortController();
            const signal = chartAbortController.signal;

            loadingOverlay.style.display = "flex";
            errorOverlay.style.display = "none";
            hideChartNotice();

            try {
                if (!chart) {
                    createChart();
                }

                const response = await fetch(
                    `/api/history?ticker=${encodeURIComponent(requestedTicker)}&period=${encodeURIComponent(period)}`,
                    { signal: signal }
                );
                const result = await response.json().catch(() => ({}));

                if (token !== chartRequestToken) return; // respons lama dibuang

                if (!response.ok || result.error) {
                    throw new Error(result.error || "Failed to load data");
                }

                const data = result.data;
                if (!data || data.length === 0) {
                    throw new Error("No data returned from server");
                }

                // Label jujur bila server memakai sumber fallback / cache stale.
                if (result.stale || result.degraded) {
                    const src = result.source_interval
                        ? String(result.source_interval).toUpperCase()
                        : 'alternatif';
                    showChartNotice(result.stale
                        ? `⚠ Data terakhir (sumber ${src}) — request Yahoo sedang dibatasi. Klik Retry untuk membarui.`
                        : `⚠ TF direduksi ke sumber ${src} — interval diminta belum tersedia.`);
                }

                // Label timeframe pada dock AI: "SESSION: <TICKER> · 1D|1W|4H|..."
                updateDockSessionLabel(result.ticker || requestedTicker, period);

                // Update info headers: ticker + nama emiten + sektor (orchestrator).
                bindChartIdentity(result.ticker);

                // Setup metric headers
                const lastRow = data[data.length - 1];
                const prevRow = data[data.length - 2] || lastRow;
                const change = lastRow.close - prevRow.close;
                const changePct = (change / prevRow.close) * 100;

                const priceDisplay = document.getElementById("price-display");
                const priceUnit = document.getElementById("price-unit");
                const changeDisplay = document.getElementById("change-display");
                const isIndexChart = ['IHSG', 'LQ45', 'IDX30', 'JII']
                    .indexOf(String(ticker || '').toUpperCase()) !== -1;
                const decimals = isIndexChart ? 2 : 0;

                if (priceUnit) {
                    priceUnit.hidden = false;
                    priceUnit.textContent = isIndexChart ? 'PTS' : 'IDR';
                }
                priceDisplay.innerText = isIndexChart
                    ? Number(lastRow.close).toLocaleString('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                    : `Rp ${Math.round(lastRow.close).toLocaleString('id-ID')}`;

                changeDisplay.className = "price-change " + (change >= 0 ? "up pos" : "down neg");
                const changeSign = change >= 0 ? '+' : '-';
                changeDisplay.innerText = `${changeSign}${Math.abs(change).toLocaleString('id-ID', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })} (${change >= 0 ? '+' : ''}${changePct.toFixed(2)}%)`;

                // Map data for candlesticks and volume
                // PENTING: sertakan `volume` agar indikator OBV/VPD dapat menghitung
                // alur dana (tanpa field ini semua volume = 0 → garis lurus).
                const candles = data.map(item => ({
                    time: item.time,
                    open: item.open,
                    high: item.high,
                    low: item.low,
                    close: item.close,
                    volume: item.volume
                }));

                // Candle tampil: Heikin Ashi atau standar (mengikuti toggle Tipe Candle).
                const displayCandles = (typeof getDisplayCandles === 'function') ? getDisplayCandles(candles) : candles;

                const volumes = data.map((item, index) => ({
                    time: item.time,
                    value: item.volume,
                    color: '' // diisi dari palet terpusat di loop berikutnya
                }));

                // P1: Konteks Volume — avg 20D + atenuasi bar di bawah rata-rata.
                // Bar >= 1.5x avg dipertahankan pekat (spike = aksi), sisanya diredupkan.
                // Warna WAJIB memakai palet yang sama dengan candle (bukan hex terpisah)
                // agar candle naik & bar volume naik tampil identik.
                const volPal = getChartPalette();
                const AVG_WIN = 20;
                for (let i = 0; i < volumes.length; i++) {
                    const from = Math.max(0, i - AVG_WIN + 1);
                    let sum = 0, n = 0;
                    for (let j = from; j <= i; j++) { sum += data[j].volume || 0; n++; }
                    const avg = n > 0 ? sum / n : 0;
                    // Arah bar volume mengikuti candle tampil (HA/standar).
                    const d = displayCandles[i] || data[i];
                    const prevD = i > 0 ? (displayCandles[i - 1] || data[i - 1]) : d;
                    const isUp = d.close >= prevD.close;
                    const alpha = (avg > 0 && data[i].volume >= avg * 1.5) ? 1 : 0.34;
                    volumes[i].color = isUp
                        ? hexToRgba(volPal.up, alpha)
                        : hexToRgba(volPal.down, alpha);
                }

                // Garis avg volume 20D (referensi "volume normal")
                const volAvgLine = data.map((item, index) => {
                    const from = Math.max(0, index - AVG_WIN + 1);
                    let sum = 0, n = 0;
                    for (let j = from; j <= index; j++) { sum += data[j].volume || 0; n++; }
                    return { time: item.time, value: n > 0 ? sum / n : 0 };
                });
                if (volAvgSeries) volAvgSeries.setData(volAvgLine);

                // Update candlestick & volume series safely
                if (candleSeries) {
                    candleSeries.setData(displayCandles);
                    if (typeof window.PulseChartMode !== 'undefined' && window.PulseChartMode.noteDisplayApplied) {
                        window.PulseChartMode.noteDisplayApplied(displayCandles);
                    }
                }
                if (volumeSeries) volumeSeries.setData(volumes);

                lastFetchedCandles = candles;
                lastFetchedKalman = Array.isArray(result.kalman) ? result.kalman : [];
                activeSingleTicker = ticker;
                renderIndicators(candles);

                // Tampilan awal: fokus ~120 bar terakhir, posisikan candle terakhir
                // di area TENGAH chart agar ruang kanan-kiri seimbang dan candle
                // terakhir mudah dianalisa (bukan menempel di tepi kanan).
                if (chart && candles.length > 0) {
                    const total = candles.length;
                    const visible = Math.min(120, total);
                    const from = Math.max(0, total - visible);
                    const to = total - 1;
                    try {
                        chart.timeScale().setVisibleLogicalRange({
                            from: from - Math.round(visible * 0.35),
                            to: to + Math.round(visible * 0.35)
                        });
                    } catch (e) {
                        chart.timeScale().fitContent();
                    }
                }

                // Data candle siap → inisiasi 3-Second Trade Idea Overlay (Entry/SL/TP + HUD)
                if (typeof initPlanOverlay === 'function') {
                    initPlanOverlay(ticker);
                }
                // Sinkronkan state chip LEVELS setelah ticker berganti.
                if (window.PulseArchIndicator && typeof window.PulseArchIndicator.refresh === 'function') {
                    window.PulseArchIndicator.refresh();
                }

                // P2: Event markers (GC/DC), journal overlay & MTF strip
                if (typeof initChartMarkers === 'function') {
                    initChartMarkers(ticker);
                }

                if (chart && chart.timeScale && typeof chart.timeScale().applyOptions === 'function') {
                    chart.timeScale().applyOptions({
                        timeVisible: isIntradayPeriod(period),
                        secondsVisible: false,
                    });
                }

                // Muat ulang drawing untuk ticker + timeframe yang sedang aktif.
                if (window.PulseDrawingTools && typeof window.PulseDrawingTools.onDataLoaded === 'function') {
                    window.PulseDrawingTools.onDataLoaded();
                }

                loadingOverlay.style.display = "none";

                // Load Broker Summary & Bandarmologi (Sprint 3)
                loadBrokerSummary(ticker, lastRow.close);

                // Single Source of Truth: Unified Orchestrator for 3 Bento Cards (gb2 fix)
                if (typeof loadUnifiedOrchestrator === 'function') {
                    loadUnifiedOrchestrator(ticker, lastRow.close);
                }
            } catch (err) {
                if (err && err.name === "AbortError") return;
                if (token !== chartRequestToken) return;
                console.error("Error loading data:", err);
                loadingOverlay.style.display = "none";
                if (lastFetchedCandles.length > 0 && activeSingleTicker === requestedTicker) {
                    // Candle terakhir tetap berguna; error tidak boleh menghilangkan chart.
                    showChartNotice(`⚠ Gagal membarui data: ${err.message}. Menampilkan candle terakhir.`);
                    errorOverlay.style.display = "none";
                } else {
                    errorText.innerText = err.message;
                    errorOverlay.style.display = "flex";
                }
            }
        }

        // Dynamic FIOS View & FIOS Analysis Renderer (Anti-Hardcode)
