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
var rsiSeries = null;
var currentPeriod = "3mo";
var activeIndicators = { ema: true, bb1: true, bb2: true, rsi: true };
var activeSingleTicker = "IHSG";
var lastFetchedCandles = [];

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
                        fontFamily: "'Outfit', sans-serif",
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
                    },
                    timeScale: {
                        borderColor: '#30363d',
                        timeVisible: true,
                        secondsVisible: false,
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
                const candleOptions = {
                    upColor: '#2ea043',
                    downColor: '#f85149',
                    borderDownColor: '#f85149',
                    borderUpColor: '#2ea043',
                    wickDownColor: '#f85149',
                    wickUpColor: '#2ea043',
                };
                if (typeof chart.addCandlestickSeries === 'function') {
                    candleSeries = chart.addCandlestickSeries(candleOptions);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.CandlestickSeries) {
                    candleSeries = chart.addSeries(LightweightCharts.CandlestickSeries, candleOptions);
                }

                // Add EMA Lines (21, 50)
                const ema21Opt = { color: '#ffffff', lineWidth: 1.5, title: 'EMA21' };
                const ema50Opt = { color: '#38bdf8', lineWidth: 1.5, title: 'EMA50' };
                if (typeof chart.addLineSeries === 'function') {
                    ema21Series = chart.addLineSeries(ema21Opt);
                    ema50Series = chart.addLineSeries(ema50Opt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    ema21Series = chart.addSeries(LightweightCharts.LineSeries, ema21Opt);
                    ema50Series = chart.addSeries(LightweightCharts.LineSeries, ema50Opt);
                }

                // Add BB1 Lines (Clean upper/lower boundaries)
                const bb1UpperOpt = { color: 'rgba(255, 255, 255, 0.45)', lineWidth: 1.5, title: 'BB1 High' };
                const bb1LowerOpt = { color: 'rgba(255, 255, 255, 0.45)', lineWidth: 1.5, title: 'BB1 Low' };

                if (typeof chart.addLineSeries === 'function') {
                    bb1UpperSeries = chart.addLineSeries(bb1UpperOpt);
                    bb1LowerSeries = chart.addLineSeries(bb1LowerOpt);
                } else if (typeof chart.addSeries === 'function' && LightweightCharts.LineSeries) {
                    bb1UpperSeries = chart.addSeries(LightweightCharts.LineSeries, bb1UpperOpt);
                    bb1LowerSeries = chart.addSeries(LightweightCharts.LineSeries, bb1LowerOpt);
                }

                // Add BB2 Lines (Gold / Amber)
                const bb2Opt = { color: '#fbbf24', lineWidth: 1.5, title: 'BB2' };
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

                // Add RSI Sub-chart strictly in Bottom 18% Box (82% to 98%) with Orange Line
                const rsiOpt = { color: '#f97316', lineWidth: 2, title: 'RSI(14)', priceScaleId: 'rsi_scale' };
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
                            title: '80 (OB)'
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
                            title: '20 (OS)'
                        });
                    } catch (e) { console.warn("RSI price line warning:", e); }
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
            } catch (err) {
                console.error("Failed to initialize lightweight chart:", err);
                container.innerHTML = `<div style="color: var(--danger); padding: 20px; text-align: center;">Error initializing chart: ${err.message}</div>`;
            }
        }

        // Dynamic Chart Theme Synchronizer (Neon | Yellow | Earthy)
        function syncChartTheme(themeName) {
            if (!chart) return;
            const isEarthy = themeName === 'earthy';
            const isYellow = themeName === 'yellow';

            const bgColor = isEarthy ? '#ffffff' : (isYellow ? '#18191b' : '#121214');
            const textColor = isEarthy ? '#2d312e' : (isYellow ? '#94969c' : '#a1a1aa');
            const gridColor = isEarthy ? 'rgba(0, 0, 0, 0.06)' : 'rgba(255, 255, 255, 0.04)';
            const borderColor = isEarthy ? '#e2e0d8' : (isYellow ? '#313338' : '#27272a');

            // Candlestick Colors
            const upColor = isEarthy ? '#789382' : (isYellow ? '#addbbb' : '#cbfb45');
            const downColor = isEarthy ? '#d9776c' : (isYellow ? '#e67575' : '#ff5555');

            chart.applyOptions({
                layout: {
                    background: { type: 'solid', color: bgColor },
                    textColor: textColor,
                    fontFamily: "'Outfit', 'Plus Jakarta Sans', sans-serif",
                },
                grid: {
                    vertLines: { color: gridColor },
                    horzLines: { color: gridColor },
                },
                rightPriceScale: { borderColor: borderColor },
                timeScale: { borderColor: borderColor }
            });

            if (candleSeries) {
                candleSeries.applyOptions({
                    upColor: upColor,
                    downColor: downColor,
                    borderDownColor: downColor,
                    borderUpColor: upColor,
                    wickDownColor: downColor,
                    wickUpColor: upColor,
                });
            }
        }
        window.syncChartTheme = syncChartTheme;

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

        function renderIndicators(candles) {
            if (!candles || candles.length === 0) return;

            // Compute and update EMAs safely (EMA 21, EMA 50)
            const ema21 = calculateEMA(candles, 21);
            const ema50 = calculateEMA(candles, 50);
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
            const bb1 = calculateBollinger(candles, bb1Len, bb1Mult, bb1Offset);
            const bb2 = calculateBollinger(candles, bb2Len, bb2Mult, bb2Offset);
            if (bb1UpperSeries) bb1UpperSeries.setData(activeIndicators.bb1 ? bb1.upper : []);
            if (bb1LowerSeries) bb1LowerSeries.setData(activeIndicators.bb1 ? bb1.lower : []);
            if (bb2UpperSeries) bb2UpperSeries.setData(activeIndicators.bb2 ? bb2.upper : []);
            if (bb2LowerSeries) bb2LowerSeries.setData(activeIndicators.bb2 ? bb2.lower : []);

            // Compute and update RSI(14) Sub-chart
            const rsi = calculateRSI(candles, 14);
            if (rsiSeries) rsiSeries.setData(activeIndicators.rsi ? rsi : []);
        }

        function toggleIndicator(indType) {
            activeIndicators[indType] = !activeIndicators[indType];
            const el = document.getElementById('ind-' + indType);
            if (el) {
                if (activeIndicators[indType]) el.style.opacity = '1';
                else el.style.opacity = '0.4';
            }
            if (lastFetchedCandles) {
                renderIndicators(lastFetchedCandles);
            }
        }

        // Fetch data and update chart
        async function loadStockData(ticker, period) {
            loadingOverlay.style.display = "flex";
            errorOverlay.style.display = "none";

            try {
                if (!chart) {
                    createChart();
                }

                const response = await fetch(`/api/history?ticker=${encodeURIComponent(ticker)}&period=${period}`);
                const result = await response.json();

                if (!response.ok || result.error) {
                    throw new Error(result.error || "Failed to load data");
                }

                const data = result.data;
                if (!data || data.length === 0) {
                    throw new Error("No data returned from server");
                }

                // Update info headers
                document.getElementById("symbol-display").innerText = result.ticker;

                // Set descriptive index name if index
                const nameDisplay = document.getElementById("name-display");
                if (result.ticker === "IHSG") nameDisplay.innerText = "IDX Composite Index";
                else if (result.ticker === "LQ45") nameDisplay.innerText = "IDX LQ45 Index";
                else nameDisplay.innerText = "IDX Equities";

                // Setup metric headers
                const lastRow = data[data.length - 1];
                const prevRow = data[data.length - 2] || lastRow;
                const change = lastRow.close - prevRow.close;
                const changePct = (change / prevRow.close) * 100;

                const priceDisplay = document.getElementById("price-display");
                const changeDisplay = document.getElementById("change-display");

                priceDisplay.innerText = `Rp ${lastRow.close.toLocaleString('id-ID', { maximumFractionDigits: 2 })}`;

                changeDisplay.className = "price-change " + (change >= 0 ? "up" : "down");
                changeDisplay.innerText = `${change >= 0 ? '+' : ''}${change.toLocaleString('id-ID', { maximumFractionDigits: 2 })} (${change >= 0 ? '+' : ''}${changePct.toFixed(2)}%)`;

                // Map data for candlesticks and volume
                const candles = data.map(item => ({
                    time: item.time,
                    open: item.open,
                    high: item.high,
                    low: item.low,
                    close: item.close
                }));

                const volumes = data.map((item, index) => {
                    const prevClose = index > 0 ? data[index - 1].close : item.close;
                    return {
                        time: item.time,
                        value: item.volume,
                        color: item.close >= prevClose ? '#2ea043' : '#f85149'
                    };
                });

                // Update candlestick & volume series safely
                if (candleSeries) candleSeries.setData(candles);
                if (volumeSeries) volumeSeries.setData(volumes);

                lastFetchedCandles = candles;
                activeSingleTicker = ticker;
                renderIndicators(candles);

                // Fit time scale safely
                if (chart) chart.timeScale().fitContent();

                loadingOverlay.style.display = "none";

                // Load Broker Summary & Bandarmologi (Sprint 3)
                loadBrokerSummary(ticker, lastRow.close);

                // Single Source of Truth: Unified Orchestrator for 3 Bento Cards (gb2 fix)
                if (typeof loadUnifiedOrchestrator === 'function') {
                    loadUnifiedOrchestrator(ticker, lastRow.close);
                }
            } catch (err) {
                console.error("Error loading data:", err);
                loadingOverlay.style.display = "none";
                errorText.innerText = err.message;
                errorOverlay.style.display = "flex";
            }
        }

        // Dynamic FIOS View & FIOS Analysis Renderer (Anti-Hardcode)
