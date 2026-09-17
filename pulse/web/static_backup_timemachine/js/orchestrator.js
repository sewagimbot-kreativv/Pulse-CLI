// Pulse Global Orchestrator & Event Coordinator
// Market Intelligence Without The Noise

        function getQueryParams() {
            const params = new URLSearchParams(window.location.search);
            return {
                ticker: params.get("ticker") || "IHSG",
                period: params.get("period") || "3mo"
            };
        }

        // Backup to GitHub function

        function triggerLoad(isExplicitSubmit = false) {
            const val = tickerInput.value.trim();
            if (!val) return;

            // Check if user entered multiple tickers separated by commas or spaces
            const rawTokens = val.split(/[,\s]+/);
            const stopwords = new Set(["HTTP", "JSON", "POST", "DATA", "DATE", "FLOW", "BUY", "SELL", "HIGH", "LOW", "OPEN", "GAIN", "LOSS", "LOTS", "VOL", "INFO", "COST", "SAFE", "DIFF", "BULL", "BEAR", "RISK", "BATCH"]);
            const detectedTickers = rawTokens.map(t => t.toUpperCase().trim()).filter(t => t.length === 4 && /^[A-Z]+$/.test(t) && !stopwords.has(t));

            if (detectedTickers.length > 1 && isExplicitSubmit) {
                // Batch mode: support up to 15 tickers
                const batchList = [...new Set(detectedTickers)].slice(0, 15);
                showToast(`📊 Batch Screening ${batchList.length} Saham (${batchList.join(', ')})`);
                handleBatchTickersUpload(batchList);
                return;
            }

            const ticker = detectedTickers.length > 0 ? detectedTickers[0] : val;
            const newurl = window.location.protocol + "//" + window.location.host + window.location.pathname + `?ticker=${encodeURIComponent(ticker)}&period=${currentPeriod}`;
            window.history.pushState({ path: newurl }, '', newurl);
            loadStockData(ticker, currentPeriod);
        }


        window.addEventListener("load", () => {
            createChart();
            const params = getQueryParams();
            tickerInput.value = params.ticker;
            currentPeriod = params.period;

            // Highlight active timeframe button
            tfButtons.forEach(btn => {
                if (btn.getAttribute("data-period") === currentPeriod) {
                    btn.classList.add("active");
                } else {
                    btn.classList.remove("active");
                }
            });

            loadStockData(params.ticker, currentPeriod);

            // Load and initialize settings
            loadSettings();
        });

        // Settings toggle event listeners
        const sToggleBtn = document.getElementById('settings-toggle-btn');
        if (sToggleBtn) sToggleBtn.addEventListener('click', () => toggleDrawer(true));
        const sCloseBtn = document.getElementById('settings-close-btn');
        if (sCloseBtn) sCloseBtn.addEventListener('click', () => toggleDrawer(false));
        const sBackdrop = document.getElementById('settings-backdrop');
        if (sBackdrop) sBackdrop.addEventListener('click', () => toggleDrawer(false));
        const sSaveBtn = document.getElementById('save-settings-btn');
        if (sSaveBtn) sSaveBtn.addEventListener('click', saveSettings);

        // Hook ticker input & timeframe actions
        if (loadBtn) loadBtn.addEventListener("click", () => triggerLoad(true));
        if (tickerInput) tickerInput.addEventListener("keypress", (e) => {
            if (e.key === "Enter") {
                triggerLoad(true);
            }
        });

        if (tfButtons && tfButtons.length) {
            tfButtons.forEach(btn => {
                btn.addEventListener("click", (e) => {
                    tfButtons.forEach(b => b.classList.remove("active"));
                    e.target.classList.add("active");
                    currentPeriod = e.target.getAttribute("data-period");
                    const activeTicker = (typeof activeSingleTicker !== 'undefined' && activeSingleTicker) ? activeSingleTicker : (tickerInput ? tickerInput.value.trim() : "IHSG");
                    loadStockData(activeTicker, currentPeriod);
                });
            });
        }

        // Global Orchestrator Namespace
        window.PulseOrchestrator = {
            triggerLoad,
            getQueryParams,
        };
