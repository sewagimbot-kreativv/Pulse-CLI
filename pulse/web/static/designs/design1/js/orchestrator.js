// Pulse Global Orchestrator & Event Coordinator
// Market Intelligence Without The Noise

        function getQueryParams() {
            const params = new URLSearchParams(window.location.search);
            return {
                ticker: params.get("ticker") || "IHSG",
                period: params.get("period") || "3mo"
            };
        }

        // Dynamic View & Navigation Rail Router
        function switchNav(viewName) {
            // Update active state in Navigation Rail
            document.querySelectorAll('.fios-nav-item').forEach(el => el.classList.remove('active'));
            const targetNav = document.getElementById(`nav-${viewName}`);
            if (targetNav) targetNav.classList.add('active');

            if (viewName === 'overview') {
                window.scrollTo({ top: 0, behavior: 'smooth' });
                const hero = document.getElementById('fios-hero-card');
                if (hero) {
                    hero.style.transition = 'box-shadow 0.4s ease';
                    hero.style.boxShadow = '0 0 24px var(--accent-glow, rgba(203, 251, 69, 0.2))';
                    setTimeout(() => { hero.style.boxShadow = ''; }, 1200);
                }
            } else if (viewName === 'bandarmology') {
                const bandarSec = document.getElementById('bandarmology-section');
                if (bandarSec) {
                    bandarSec.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    bandarSec.style.transition = 'opacity 0.3s ease';
                }
            } else if (viewName === 'screener') {
                const screenerCard = document.getElementById('screener-assistant-split');
                if (screenerCard) {
                    screenerCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }
            } else if (viewName === 'assistant') {
                const botCard = document.getElementById('ai-assistant-card') || document.querySelector('.bot-card');
                if (botCard) {
                    botCard.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    botCard.style.transition = 'border-color 0.4s ease, box-shadow 0.4s ease';
                    botCard.style.borderColor = 'var(--accent)';
                    botCard.style.boxShadow = '0 0 24px var(--accent-glow, rgba(203, 251, 69, 0.2))';
                    setTimeout(() => {
                        botCard.style.borderColor = '';
                        botCard.style.boxShadow = '';
                    }, 1400);
                    const botInput = document.getElementById('bot-input');
                    if (botInput) setTimeout(() => botInput.focus(), 350);
                }
            }
        }
        window.switchNav = switchNav;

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

            // Populate Screener Matrix Table (Mockup 3)
            if (typeof loadScreenerMatrix === 'function') {
                loadScreenerMatrix();
            }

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
        if (tickerInput) {
            tickerInput.addEventListener("keypress", (e) => {
                if (e.key === "Enter") {
                    const dd = document.getElementById('stock-picker-dropdown');
                    if (dd) dd.style.display = 'none';
                    triggerLoad(true);
                }
            });

            // Show floating dropdown on focus
            tickerInput.addEventListener("focus", () => {
                const dd = document.getElementById('stock-picker-dropdown');
                if (dd) dd.style.display = 'block';
            });
        }

        // Close dropdown when clicking outside
        document.addEventListener("click", (e) => {
            const pickerContainer = document.getElementById('stock-picker-container');
            const dropdown = document.getElementById('stock-picker-dropdown');
            if (pickerContainer && dropdown && !pickerContainer.contains(e.target)) {
                dropdown.style.display = 'none';
            }
        });

        // Quick Stock Selector
        function selectQuickStock(ticker) {
            if (tickerInput) tickerInput.value = ticker;
            const dropdown = document.getElementById('stock-picker-dropdown');
            if (dropdown) dropdown.style.display = 'none';
            triggerLoad(true);
        }
        window.selectQuickStock = selectQuickStock;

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

        // ==========================================================================
        // Single Source of Truth: Unified Orchestrator Data Binder (gb2 fix)
        // ==========================================================================

        // --- Bus SSoT: satu fetch orchestrate dibagikan ke semua konsumen ---
        // chart.js (plan overlay) tidak perlu memanggil API baru; ia menunggu
        // promise ini. Mencegah duplikasi network sesuai doktrin AGENTS.md.
        var orchestratorCache = {
            ticker: null,
            promise: null,
            data: null
        };

        function getOrchestratorData(ticker) {
            const t = (ticker || 'IHSG').toUpperCase();
            if (orchestratorCache.ticker === t && orchestratorCache.promise) {
                return orchestratorCache.promise;
            }
            orchestratorCache.ticker = t;
            orchestratorCache.data = null;
            orchestratorCache.promise = fetch(`/api/v2/ticker-orchestrate?ticker=${encodeURIComponent(t)}`)
                .then(res => res.json())
                .then(data => {
                    orchestratorCache.data = data;
                    return data;
                })
                .catch(err => {
                    console.error('orchestrator fetch failed:', err);
                    return { success: false };
                });
            return orchestratorCache.promise;
        }
        window.getOrchestratorData = getOrchestratorData;

        async function loadUnifiedOrchestrator(ticker, currentPrice) {
            const tUpper = (ticker || 'IHSG').toUpperCase();

            // 1. Immediately establish clear ticker attribution & pending state
            const tickerBadge = document.getElementById('ai-scenario-ticker-badge');
            if (tickerBadge) tickerBadge.innerText = tUpper;

            const bullTitle = document.getElementById('ai-bull-title');
            if (bullTitle) bullTitle.innerText = `📈 Skenario Bullish Target (${tUpper})`;

            const bearTitle = document.getElementById('ai-bear-title');
            if (bearTitle) bearTitle.innerText = `📉 Skenario Risiko Bearish (${tUpper})`;

            const bullTarget = document.getElementById('ai-bull-target');
            const bullDesc = document.getElementById('ai-bull-desc');
            const bearTarget = document.getElementById('ai-bear-target');
            const bearDesc = document.getElementById('ai-bear-desc');

            if (bullTarget) bullTarget.innerText = `Menghitung target ${tUpper}...`;
            if (bullDesc) bullDesc.innerText = `Menganalisis area demand dan target markup ${tUpper}...`;
            if (bearTarget) bearTarget.innerText = `Menghitung batas risiko ${tUpper}...`;
            if (bearDesc) bearDesc.innerText = `Menghitung level stop loss dan invalidasi tren ${tUpper}...`;

            try {
                const data = await getOrchestratorData(tUpper);
                if (!data || !data.success) {
                    // Fallback to price-based calculation if API fails
                    const fbPrice = currentPrice || 1000;
                    if (bullTarget) bullTarget.innerText = `Target ${tUpper}: Rp ${Math.round(fbPrice * 1.05).toLocaleString('id-ID')} (+5.0%)`;
                    if (bearTarget) bearTarget.innerText = `Stop Loss / Invalidation ${tUpper}: < Rp ${Math.round(fbPrice * 0.96).toLocaleString('id-ID')} (-4.0%)`;
                    if (bullDesc) bullDesc.innerText = `Estimasi target swing wajar berdasarkan volatilitas teknikal ${tUpper}.`;
                    if (bearDesc) bearDesc.innerText = `Batas proteksi modal anti-sweep support kunci ${tUpper}.`;
                    return;
                }

                const verdict = data.verdict || {};
                const dow = data.dow || {};
                const plan = data.plan || {};
                const kalman = data.kalman_atr || {};
                const whale = data.whale || {};
                const price = data.price || currentPrice || 0;

                // Bento 1: FIOS View & Status (Coordinated with CIO Executive Thesis)
                const thesisTitle = document.getElementById('hero-thesis-title');
                const thesisSub = document.getElementById('hero-thesis-sub');
                const confVal = document.getElementById('radial-confidence-val');
                const confArc = document.getElementById('radial-confidence-arc');
                const prose = document.getElementById('hero-facts-prose');
                const buyAreaBadge = document.getElementById('hero-buy-area-badge');

                const phase = (verdict.phase || dow.phase || 'NEUTRAL').toUpperCase();
                const action = (verdict.action || dow.action || plan.trade_quality || 'WATCH').toUpperCase();
                const grade = verdict.primary_thesis || dow.grade || 'Analysis Active';
                const confidence = verdict.confidence !== undefined ? verdict.confidence : (dow.confidence !== undefined ? dow.confidence : 50);

                if (buyAreaBadge) {
                    const buyArea = verdict.buy_area || (plan.entry_price ? `Rp ${Math.round(plan.entry_price).toLocaleString('id-ID')}` : '-');
                    buyAreaBadge.innerText = `AREA: ${buyArea}`;
                    if (buyArea.includes('NO BUY') || buyArea.includes('Wait') || buyArea.includes('AVOID')) {
                        buyAreaBadge.style.color = '#f85149';
                        buyAreaBadge.style.borderColor = 'rgba(248, 81, 73, 0.3)';
                        buyAreaBadge.style.background = 'rgba(248, 81, 73, 0.1)';
                    } else {
                        buyAreaBadge.style.color = '#e3b341';
                        buyAreaBadge.style.borderColor = 'rgba(227, 179, 65, 0.3)';
                        buyAreaBadge.style.background = 'rgba(227, 179, 65, 0.1)';
                    }
                }

                if (thesisTitle) {
                    thesisTitle.innerText = phase;
                    if (phase.includes('ACC') || phase.includes('MARKUP')) {
                        thesisTitle.style.background = 'rgba(63, 185, 80, 0.15)';
                        thesisTitle.style.color = '#3fb950';
                        thesisTitle.style.borderColor = 'rgba(63, 185, 80, 0.35)';
                    } else if (phase.includes('DIST') || phase.includes('MARKDOWN') || action.includes('AVOID') || action.includes('CASH')) {
                        thesisTitle.style.background = 'rgba(248, 81, 73, 0.15)';
                        thesisTitle.style.color = '#f85149';
                        thesisTitle.style.borderColor = 'rgba(248, 81, 73, 0.35)';
                    } else {
                        thesisTitle.style.background = 'rgba(139, 148, 158, 0.15)';
                        thesisTitle.style.color = '#8b949e';
                        thesisTitle.style.borderColor = 'rgba(139, 148, 158, 0.25)';
                    }
                }
                if (thesisSub) thesisSub.innerText = grade;
                if (confVal) confVal.innerText = `${confidence}%`;
                if (confArc) {
                    const circum = 264;
                    confArc.style.strokeDashoffset = Math.max(0, circum - (circum * confidence / 100));
                    confArc.style.stroke = (phase.includes('ACC') || phase.includes('MARKUP')) ? '#3fb950' : (phase.includes('DIST') || phase.includes('MARKDOWN') ? '#f85149' : '#e3b341');
                }
                if (prose) {
                    const thesis = verdict.cio_thesis || plan.entry_note || `${tUpper} terdeteksi dalam fase ${grade}. Target TP1: Rp ${Math.round(plan.tp1 || price * 1.05).toLocaleString('id-ID')}.`;
                    prose.innerHTML = `<span style="display: inline-block; font-size: 0.72rem; font-weight: 700; color: var(--accent, #e3b341); text-transform: uppercase; letter-spacing: 0.8px; margin-bottom: 4px;">📌 CIO EXECUTIVE THESIS</span><br><span style="color: #e6edf3; font-size: 0.82rem; line-height: 1.5;">${thesis}</span>`;
                }

                // Bento 2: Phase Metrics & Dynamic Flow
                const bentoGrade = document.getElementById('bento-flow-grade');
                const barDowVal = document.getElementById('bar-dow-val');
                const barDowFill = document.getElementById('bar-dow-fill');
                const barFlowVal = document.getElementById('bar-flow-val');
                const barFlowFill = document.getElementById('bar-flow-fill');
                const barKalmanVal = document.getElementById('bar-kalman-val');
                const barKalmanFill = document.getElementById('bar-kalman-fill');

                if (bentoGrade) {
                    if (phase.includes('ACC') || phase.includes('MARKUP')) {
                        bentoGrade.innerText = 'ACCUMULATION / MARKUP FLOW';
                        bentoGrade.style.color = '#3fb950';
                    } else if (phase.includes('DIST') || phase.includes('MARKDOWN')) {
                        bentoGrade.innerText = 'DISTRIBUTION / MARKDOWN DANGER';
                        bentoGrade.style.color = '#f85149';
                    } else {
                        bentoGrade.innerText = 'CONSOLIDATION / SIDELINES';
                        bentoGrade.style.color = '#e3b341';
                    }
                }

                if (barDowVal) barDowVal.innerText = `${confidence}%`;
                if (barDowFill) {
                    barDowFill.style.width = `${Math.min(100, Math.max(8, confidence))}%`;
                    barDowFill.style.background = (phase.includes('ACC') || phase.includes('MARKUP')) ? '#3fb950' : '#f85149';
                }

                // Dynamic Smart Money Flow Index (0-100)
                const smfi = verdict.smart_money_flow_index !== undefined ? verdict.smart_money_flow_index : (dow.smart_money_net !== undefined ? (dow.smart_money_net > 0 ? 80 : 25) : 50);
                if (barFlowVal) barFlowVal.innerText = `${smfi}/100`;
                if (barFlowFill) {
                    barFlowFill.style.width = `${Math.min(100, Math.max(8, smfi))}%`;
                    barFlowFill.style.background = smfi >= 60 ? '#3fb950' : (smfi <= 35 ? '#f85149' : '#e3b341');
                }

                if (barKalmanVal) {
                    const stretch = kalman.stretch_pct !== undefined ? kalman.stretch_pct : 0;
                    barKalmanVal.innerText = `${stretch >= 0 ? '+' : ''}${stretch.toFixed(1)}% (${(kalman.regime || 'CORRIDOR').replace(/_/g, ' ')})`;
                }
                if (barKalmanFill) {
                    const stretch = kalman.stretch_pct !== undefined ? kalman.stretch_pct : 0;
                    barKalmanFill.style.width = `${Math.min(100, Math.max(10, 50 + stretch * 5))}%`;
                    barKalmanFill.style.background = Math.abs(stretch) < 4 ? '#3fb950' : '#e3b341';
                }

                // Signals: Trend, Momentum, Volume
                const sigTrend = document.getElementById('hero-sig-trend');
                const sigMom = document.getElementById('hero-sig-momentum');
                const sigVol = document.getElementById('hero-sig-volume');

                if (sigTrend) {
                    const isUp = kalman.is_uptrend_velocity || phase.includes('ACC') || phase.includes('MARKUP');
                    sigTrend.innerText = isUp ? '↑ Uptrend' : '↓ Downtrend';
                    sigTrend.style.color = isUp ? '#3fb950' : '#f85149';
                }
                if (sigMom) {
                    const vel = kalman.velocity_pct || 0;
                    sigMom.innerText = vel >= 0 ? '↑ Improving' : '↓ Weakening';
                    sigMom.style.color = vel >= 0 ? '#3fb950' : '#f85149';
                }
                if (sigVol) {
                    const rvol = kalman.rel_vol || 1.0;
                    sigVol.innerText = rvol > 1.3 ? '↑ High' : (rvol < 0.7 ? '↓ Low' : 'Normal');
                    sigVol.style.color = rvol > 1.3 ? '#e3b341' : '#8b949e';
                }

                // Bento 3: Smart Key Levels & Tactical Plan
                const rrEl = document.getElementById('bento-rr-ratio');
                const supEl = document.getElementById('hero-lvl-support');
                const pivEl = document.getElementById('hero-lvl-pivot');
                const resEl = document.getElementById('hero-lvl-resistance');
                const invEl = document.getElementById('hero-lvl-invalidation');
                const actionPill = document.getElementById('bento-action-pill');

                if (rrEl) rrEl.innerText = plan.rr_ratio ? `R:R 1:${plan.rr_ratio.toFixed(1)}` : 'R:R 1:2.0';
                if (supEl) {
                    supEl.innerText = plan.stop_loss ? `Rp ${Math.round(plan.stop_loss).toLocaleString('id-ID')}` : '-';
                    supEl.style.color = '#f85149';
                }
                if (pivEl) {
                    pivEl.innerText = plan.entry_price ? `Rp ${Math.round(plan.entry_price).toLocaleString('id-ID')}` : (price > 0 ? `Rp ${Math.round(price).toLocaleString('id-ID')}` : '-');
                    pivEl.style.color = '#e3b341';
                }
                if (resEl) {
                    resEl.innerText = plan.tp1 ? `Rp ${Math.round(plan.tp1).toLocaleString('id-ID')}` : '-';
                    resEl.style.color = '#3fb950';
                }
                if (invEl) {
                    const emSl = plan.exit_tactical?.emergency_sl || (plan.stop_loss ? plan.stop_loss * 0.98 : null);
                    invEl.innerText = emSl ? `< ${Math.round(emSl).toLocaleString('id-ID')}` : '-';
                    invEl.style.color = '#f85149';
                }

                if (actionPill) {
                    actionPill.innerText = action;
                    if (action.includes('BUY') || action.includes('ACC')) {
                        actionPill.className = 'screener-action-pill buy';
                        actionPill.style.background = 'rgba(63, 185, 80, 0.15)';
                        actionPill.style.color = '#3fb950';
                        actionPill.style.borderColor = 'rgba(63, 185, 80, 0.35)';
                    } else if (action.includes('AVOID') || action.includes('EXIT') || action.includes('CASH')) {
                        actionPill.className = 'screener-action-pill avoid';
                        actionPill.style.background = 'rgba(248, 81, 73, 0.15)';
                        actionPill.style.color = '#f85149';
                        actionPill.style.borderColor = 'rgba(248, 81, 73, 0.35)';
                    } else {
                        actionPill.className = 'screener-action-pill watch';
                        actionPill.style.background = 'rgba(139, 148, 158, 0.15)';
                        actionPill.style.color = '#8b949e';
                        actionPill.style.borderColor = 'rgba(139, 148, 158, 0.25)';
                    }
                }

                // 2. Update AI Assistant Accordions dynamically with explicit ticker attribution
                if (bullTarget) {
                    if (plan.tp1) {
                        const tp1Val = Math.round(plan.tp1);
                        const tp2Val = plan.tp2 ? Math.round(plan.tp2) : null;
                        const refPx = price || plan.entry_price || tp1Val;
                        const potPct = plan.tp1_pct !== undefined ? plan.tp1_pct : ((tp1Val - refPx) / refPx * 100);
                        const tp2Str = tp2Val ? ` – Rp ${tp2Val.toLocaleString('id-ID')}` : '';
                        bullTarget.innerText = `Target ${tUpper}: Rp ${tp1Val.toLocaleString('id-ID')}${tp2Str} (+${Math.abs(potPct).toFixed(1)}%)`;
                    } else if (price > 0) {
                        const tpEst = Math.round(price * 1.05);
                        bullTarget.innerText = `Target ${tUpper}: Rp ${tpEst.toLocaleString('id-ID')} (+5.0%)`;
                    } else {
                        bullTarget.innerText = `Target ${tUpper}: Menunggu Konfirmasi`;
                    }
                }

                if (bullDesc) {
                    if (plan.entry_note) {
                        bullDesc.innerText = plan.entry_note;
                    } else {
                        bullDesc.innerText = `Di Area Demand Zone (${grade}) — Akumulasi Bertahap untuk ${tUpper}.`;
                    }
                }

                if (bearTarget) {
                    if (plan.stop_loss) {
                        const slVal = Math.round(plan.stop_loss);
                        const refPx = price || plan.entry_price || slVal;
                        const slPct = plan.stop_loss_pct !== undefined ? Math.abs(plan.stop_loss_pct) : Math.abs(((refPx - slVal) / refPx) * 100);
                        bearTarget.innerText = `Stop Loss / Invalidation ${tUpper}: < Rp ${slVal.toLocaleString('id-ID')} (-${slPct.toFixed(1)}%)`;
                    } else if (price > 0) {
                        const slEst = Math.round(price * 0.96);
                        bearTarget.innerText = `Stop Loss / Invalidation ${tUpper}: < Rp ${slEst.toLocaleString('id-ID')} (-4.0%)`;
                    } else {
                        bearTarget.innerText = `Stop Loss ${tUpper}: Menunggu Konfirmasi`;
                    }
                }

                if (bearDesc) {
                    if (plan.exit_tactical?.emergency_desc) {
                        bearDesc.innerText = plan.exit_tactical.emergency_desc;
                    } else if (plan.stop_loss) {
                        bearDesc.innerText = `Anti-Sweep SL (Support Kunci ${tUpper} - 2 Tick BEI)`;
                    } else {
                        bearDesc.innerText = `Breakdown di bawah support level membatalkan struktur akumulasi ${tUpper}.`;
                    }
                }

                // Update Narrative Potential Scenarios
                const scenBull = document.getElementById('scen-bull');
                const scenNeut = document.getElementById('scen-neut');
                const scenBear = document.getElementById('scen-bear');
                if (scenBull && plan.tp1) scenBull.innerText = `${Math.round(plan.tp1).toLocaleString('id-ID')} – ${Math.round(plan.tp2 || plan.tp1 * 1.08).toLocaleString('id-ID')}`;
                if (scenNeut && plan.entry_price) scenNeut.innerText = `${Math.round(plan.stop_loss || price * 0.96).toLocaleString('id-ID')} – ${Math.round(plan.tp1 || price * 1.05).toLocaleString('id-ID')}`;
                if (scenBear && plan.stop_loss) scenBear.innerText = `${Math.round(plan.exit_tactical?.emergency_sl || plan.stop_loss * 0.95).toLocaleString('id-ID')} – ${Math.round(plan.stop_loss).toLocaleString('id-ID')}`;

                // 3-Second Trade Idea: gambar garis Entry/SL/TP + HUD bias di chart.
                // Memakai data yang SAMA (nol fetch tambahan — Single Source of Truth).
                if (typeof applyPlanOverlay === 'function') {
                    applyPlanOverlay(data);
                }

            } catch (e) {
                console.warn('Unified orchestrator error:', e);
                if (bullTarget) bullTarget.innerText = `Target ${tUpper}: Rp ${Math.round((currentPrice || 1000) * 1.05).toLocaleString('id-ID')} (+5.0%)`;
                if (bearTarget) bearTarget.innerText = `Stop Loss / Invalidation ${tUpper}: < Rp ${Math.round((currentPrice || 1000) * 0.96).toLocaleString('id-ID')} (-4.0%)`;
            }
        }
        window.loadUnifiedOrchestrator = loadUnifiedOrchestrator;

        // Global Orchestrator Namespace
        window.PulseOrchestrator = {
            triggerLoad,
            getQueryParams,
            loadUnifiedOrchestrator,
            getOrchestratorData,
        };
