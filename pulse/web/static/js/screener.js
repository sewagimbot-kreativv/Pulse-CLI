// Pulse Screener & Batch Analysis Module

        const urlParams = new URLSearchParams(window.location.search);
        window.currentScreenerPreset = urlParams.get('preset') || 'watchlist';

        function changeScreenerUniverse(preset) {
            window.currentScreenerPreset = preset || 'watchlist';
            const selectEl = document.getElementById('screener-universe-select');
            if (selectEl && selectEl.value !== window.currentScreenerPreset) {
                selectEl.value = window.currentScreenerPreset;
            }
            loadScreenerMatrix(true);
        }
        window.changeScreenerUniverse = changeScreenerUniverse;

        // Load dynamic Screener Matrix Table with Seamless Real-Time Streaming
        async function loadScreenerMatrix(forceRefresh = false, isSilent = false) {
            const tbody = document.getElementById('screener-matrix-tbody');
            if (!tbody) return;

            const preset = window.currentScreenerPreset || 'watchlist';
            const selectEl = document.getElementById('screener-universe-select');
            if (selectEl && selectEl.value !== preset) {
                selectEl.value = preset;
            }

            const liveBadge = document.getElementById('screener-live-badge');
            const liveText = document.getElementById('screener-live-text');
            const refreshBtn = document.getElementById('screener-refresh-btn');

            if (!isSilent && (forceRefresh || tbody.children.length === 0)) {
                tbody.innerHTML = `<tr><td colspan="6" style="padding: 24px; text-align: center; color: var(--text-muted); font-size: 0.8rem;"><span class="spinner" style="display:inline-block; width:14px; height:14px; border:2px solid var(--primary); border-top-color:transparent; border-radius:50%; animation:spin 0.8s linear infinite; vertical-align:middle; margin-right:8px;"></span>Memuat matriks ${preset}...</td></tr>`;
            }

            if (refreshBtn && forceRefresh) {
                refreshBtn.style.opacity = '0.6';
                refreshBtn.style.transform = 'rotate(180deg)';
                refreshBtn.style.transition = 'transform 0.4s ease';
            }

            try {
                const res = await fetch(`/api/screener/matrix?preset=${encodeURIComponent(preset)}&refresh=${forceRefresh ? 'true' : 'false'}`);
                const data = await res.json();

                if (refreshBtn) {
                    refreshBtn.style.opacity = '1';
                    refreshBtn.style.transform = 'rotate(0deg)';
                }

                if (!data.success || !data.results || data.results.length === 0) {
                    let emptyMsg = 'Tidak ada saham untuk universe ini.';
                    if (preset === 'open_low') {
                        emptyMsg = 'Belum ada emiten dengan Open = Low (Kenaikan 2-4% & Value > 1M/2M) saat ini.';
                    } else if (preset === 'pullback') {
                        emptyMsg = 'Belum ada emiten yang memenuhi kriteria Pullback Sehat saat ini.';
                    } else if (preset === 'whale') {
                        emptyMsg = 'Belum ada deteksi Whale aktif di universe saat ini.';
                    }
                    tbody.innerHTML = `<tr><td colspan="6" style="padding: 24px; text-align: center; color: var(--text-muted); font-size: 0.78rem;">${emptyMsg}</td></tr>`;
                    return;
                }

                // Update Live Badge Timestamp
                if (liveText) {
                    const now = new Date();
                    const timeStr = now.toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
                    liveText.textContent = `LIVE · ${timeStr}`;
                }

                tbody.innerHTML = data.results.map(r => {
                    const isUp = r.change_pct >= 0;
                    const chgSign = isUp ? '+' : '';
                    const chgClass = isUp ? 'color: var(--profit);' : 'color: var(--loss);';
                    const priceStr = r.price > 0 ? `Rp ${Math.round(r.price).toLocaleString('id-ID')}` : '-';

                    let phaseClass = 'rgba(139, 148, 158, 0.15)';
                    let phaseColor = 'var(--text-muted)';
                    const pLower = (r.phase || '').toLowerCase();
                    if (pLower.includes('gold') || pLower.includes('gap down') || pLower.includes('mega whale')) {
                        phaseClass = 'rgba(250, 204, 21, 0.18)';
                        phaseColor = '#fbbf24';
                    } else if (pLower.includes('acc') || pLower.includes('whale') || pLower.includes('inflow') || pLower.includes('absorption')) {
                        phaseClass = 'rgba(46, 160, 67, 0.15)';
                        phaseColor = 'var(--profit)';
                    } else if (pLower.includes('markup') || pLower.includes('open=low') || pLower.includes('syndicate')) {
                        phaseClass = 'rgba(56, 189, 248, 0.15)';
                        phaseColor = '#38bdf8';
                    } else if (pLower.includes('retest') || pLower.includes('demand') || pLower.includes('crossing')) {
                        phaseClass = 'rgba(245, 158, 11, 0.15)';
                        phaseColor = 'var(--warning)';
                    } else if (pLower.includes('dist') || pLower.includes('markdown') || pLower.includes('trap') || pLower.includes('exit')) {
                        phaseClass = 'rgba(248, 81, 73, 0.15)';
                        phaseColor = 'var(--loss)';
                    }

                    // Notch border & background accent based on priority hierarchy:
                    // 1. Gold: Gap Down Reversal to Hammer / Dragonfly Doji / Mega Whale
                    // 2. Green: Reclaim MA21 post-wick sweep / Whale Inflow
                    // 3. Blue: Standar Pullback Sehat Terkonfirmasi (New high & Rebound)
                    // 4. White: Pantau Konfirmasi (Perlu konfirmasi lanjutan / Pindah Kantong)
                    let rowNotchStyle = '';
                    let badgePrefix = '';
                    const notch = r.notch || (
                        r.action_type === 'gold' ? 'gold' :
                        r.action_type === 'pullback' ? 'blue' :
                        r.action_type === 'buy' ? 'green' :
                        r.action_type === 'watch' ? 'white' : ''
                    );

                    const isWhaleItem = (preset === 'whale' || (r.action || '').includes('WHALE') || (r.phase || '').toLowerCase().includes('whale'));

                    if (notch === 'gold') {
                        rowNotchStyle = 'border-left: 3.5px solid #fbbf24; background: rgba(250, 204, 21, 0.035);';
                        badgePrefix = isWhaleItem ? '🐋 ' : '👑 ';
                    } else if (notch === 'green') {
                        rowNotchStyle = 'border-left: 3.5px solid #3fb950; background: rgba(46, 160, 67, 0.025);';
                        if (isWhaleItem) badgePrefix = '🐋 ';
                    } else if (notch === 'blue') {
                        rowNotchStyle = 'border-left: 3.5px solid #38bdf8; background: rgba(56, 189, 248, 0.025);';
                    } else if (notch === 'white') {
                        rowNotchStyle = 'border-left: 3.5px solid #e6edf3; background: rgba(240, 246, 252, 0.02);';
                        if (isWhaleItem) badgePrefix = '👀 ';
                    }

                    // Clean and format action labels
                    let actText = r.action || 'WATCH';
                    if (actText === 'ACCUMULATION') actText = 'ACCUM BUY';

                    let actClass = 'screener-action-pill watch';
                    if (notch === 'gold' || r.action_type === 'gold' || actText.includes('GOLD') || actText.includes('WHALE ACCUM')) {
                        actClass = 'screener-action-pill gold';
                    } else if (notch === 'white' || actText.includes('PANTAU') || actText.includes('KONFIRMASI') || actText.includes('PINDAH KANTONG')) {
                        actClass = 'screener-action-pill white';
                    } else if (notch === 'blue' || r.action_type === 'pullback' || actText.includes('PULLBACK')) {
                        actClass = 'screener-action-pill blue';
                    } else if (notch === 'green' || r.action_type === 'buy' || actText.includes('BUY') || actText.includes('INFLOW')) {
                        actClass = 'screener-action-pill buy';
                    } else if (r.action_type === 'avoid' || actText.includes('TRAP') || actText.includes('AVOID') || actText.includes('EXIT')) {
                        actClass = 'screener-action-pill avoid';
                    }

                    return `
                        <tr onclick="loadStockData('${r.ticker}', currentPeriod); loadBrokerSummary('${r.ticker}');" title="${r.ticker} - ${r.name || ''} (Klik untuk load)" style="${rowNotchStyle}">
                            <td style="font-weight: 700;">
                                <span class="broker-badge buy" style="font-size: 0.72rem; font-weight: 800; padding: 2px 5px;">${badgePrefix}${r.ticker}</span>
                            </td>
                            <td style="text-align: right;">
                                <span class="screener-price-badge">${priceStr.replace('Rp ', '')}</span>
                            </td>
                            <td style="text-align: right; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 0.74rem; ${chgClass}">
                                ${chgSign}${r.change_pct.toFixed(2)}%
                            </td>
                            <td>
                                <span class="screener-phase-badge" style="background: ${phaseClass}; color: ${phaseColor};">
                                    ${r.phase}
                                </span>
                            </td>
                            <td style="text-align: right; font-family: 'JetBrains Mono', monospace; color: var(--text-muted); font-size: 0.74rem;">
                                ${r.cr3}%
                            </td>
                            <td style="text-align: center;">
                                <span class="${actClass}"><span class="act-dot"></span>${actText}</span>
                            </td>
                        </tr>
                    `;
                }).join('');
            } catch (e) {
                console.warn('Error loading screener matrix:', e);
                if (refreshBtn) {
                    refreshBtn.style.opacity = '1';
                    refreshBtn.style.transform = 'rotate(0deg)';
                }
            }
        }
        window.loadScreenerMatrix = loadScreenerMatrix;

        // Auto-refresh interval (Real-Time Intraday Polling every 10 seconds)
        let _screenerIntervalTimer = null;
        function initScreenerAutoRefresh() {
            if (_screenerIntervalTimer) clearInterval(_screenerIntervalTimer);
            _screenerIntervalTimer = setInterval(() => {
                if (!document.hidden) {
                    loadScreenerMatrix(false, true); // Silent background tick update
                }
            }, 10000);
        }
        window.initScreenerAutoRefresh = initScreenerAutoRefresh;

        // Auto trigger when document tab regains visibility
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) {
                loadScreenerMatrix(false, true);
            }
        });

        // Initialize auto refresh on startup
        initScreenerAutoRefresh();

        function toggleAccordion(id) {
            const el = document.getElementById(id);
            if (!el) return;
            el.classList.toggle('open');
            const arrow = document.getElementById(id.replace('-scenario', '-arrow'));
            if (arrow) {
                arrow.innerText = el.classList.contains('open') ? '▲' : '▼';
            }
        }
        window.toggleAccordion = toggleAccordion;

        async function backupToGitHub() {
            const btn = document.getElementById('backup-github-btn');
            if (btn) btn.innerText = '⌛ Backing up...';
            try {
                const res = await fetch('/api/backup-github', { method: 'POST' });
                const data = await res.json();
                if (data.success) {
                    showToast('🚀 ' + data.message, false);
                } else {
                    showToast('⚠️ Backup error: ' + (data.error || 'Failed'), true);
                }
            } catch (err) {
                showToast('⚠️ Backup error: ' + err.message, true);
            } finally {
                if (btn) btn.innerText = 'Backup GitHub';
            }
        }

        // Setup the TradingView chart

        function scrollToTop() {
            window.scrollTo({ top: 0, behavior: 'smooth' });
            const botMsgs = document.getElementById('bot-messages');
            if (botMsgs) botMsgs.scrollTop = 0;
        }

        function scrollToBottom() {
            window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
            const botMsgs = document.getElementById('bot-messages');
            if (botMsgs) botMsgs.scrollTop = botMsgs.scrollHeight;
        }

        function renderBatchScreenResults(data, summaryTxt, tbody, mobileContainer) {
            if (!data.results || data.results.length === 0) {
                tbody.innerHTML = `<tr><td colspan="11" style="padding: 16px; text-align: center; color: var(--text-muted);">Tidak ada data untuk saham terpilih.</td></tr>`;
                if (mobileContainer) {
                    mobileContainer.innerHTML = `<div style="padding: 16px; text-align: center; color: var(--text-muted);">Tidak ada data untuk saham terpilih.</div>`;
                }
                return;
            }

            tbody.innerHTML = data.results.map(r => {
                let decBg = 'rgba(234, 179, 8, 0.15)';
                let decColor = '#eab308';
                let decSymbol = '⏳ WAIT';
                if (r.decision === 'BUY') {
                    decBg = 'rgba(46, 160, 67, 0.18)';
                    decColor = 'var(--success)';
                    decSymbol = '🚀 BUY';
                } else if (r.decision === 'AVOID') {
                    decBg = 'rgba(248, 81, 73, 0.18)';
                    decColor = 'var(--danger)';
                    decSymbol = '🚨 AVOID';
                }

                // Dynamic Signal Color Dots for Trend, Loc, Vol
                const trendDot = r.trend_score >= 20 ? '🟢' : (r.trend_score >= 10 ? '🟡' : '🔴');
                const locDot = r.loc_score >= 20 ? '🟢' : (r.loc_score >= 15 ? '🟡' : '🔴');
                const volDot = r.vol_score >= 8 ? '🟢' : '🟡';

                const priceFmt = r.price ? (`Rp ${Math.round(r.price).toLocaleString('id-ID')}`) : '-';

                return `
                    <tr style="border-bottom: 1px solid rgba(255, 255, 255, 0.06); transition: background 0.2s;" onmouseover="this.style.background='rgba(255,255,255,0.03)'" onmouseout="this.style.background='transparent'">
                        <td style="padding: 14px 10px; font-weight: 700; color: #ffffff; cursor: pointer; font-size: 0.95rem;" onclick="loadStockData('${r.ticker_code}', currentPeriod); loadBrokerSummary('${r.ticker_code}');">${r.ticker}</td>
                        <td style="padding: 14px 8px; text-align: right; font-weight: 600; color: #ffffff; font-family: 'JetBrains Mono', monospace;">${priceFmt}</td>
                        <td style="padding: 14px 8px; text-align: center; font-size: 1.05rem;" title="Trend Score: ${r.trend_score}/25">${trendDot}</td>
                        <td style="padding: 14px 8px; text-align: center; font-size: 1.05rem;" title="Loc Score: ${r.loc_score}/25">${locDot}</td>
                        <td style="padding: 14px 8px; text-align: center; font-size: 1.05rem;" title="Vol Score: ${r.vol_score}/10">${volDot}</td>
                        <td style="padding: 14px 8px; text-align: center; font-weight: 700; color: #38bdf8;">${r.total_score_fmt}</td>
                        <td style="padding: 14px 10px; font-size: 0.85rem;">${r.dow_phase_cr3}</td>
                        <td style="padding: 14px 10px; font-size: 0.85rem; color: ${r.bandar_avg_label.includes('Disc') ? 'var(--success)' : 'var(--text-main)'};">${r.bandar_avg_label}</td>
                        <td style="padding: 14px 10px; font-size: 0.85rem; font-weight: 600; color: #c084fc;">${r.valuation_fmt || '-'}</td>
                        <td style="padding: 14px 10px; font-size: 0.82rem; color: var(--text-muted);">${r.entry_sl_fmt}</td>
                        <td style="padding: 14px 10px; text-align: center;">
                            <span style="padding: 6px 12px; border-radius: 8px; font-size: 0.8rem; font-weight: 700; background-color: ${decBg}; color: ${decColor}; border: 1px solid ${decColor}40;">
                                ${decSymbol}
                            </span>
                        </td>
                    </tr>
                `;
            }).join('');

            if (mobileContainer) {
                mobileContainer.innerHTML = data.results.map(r => {
                    let decBg = 'rgba(234, 179, 8, 0.15)';
                    let decColor = '#eab308';
                    let decSymbol = '⏳ WAIT';
                    if (r.decision === 'BUY') {
                        decBg = 'rgba(46, 160, 67, 0.18)';
                        decColor = 'var(--success)';
                        decSymbol = '🚀 BUY';
                    } else if (r.decision === 'AVOID') {
                        decBg = 'rgba(248, 81, 73, 0.18)';
                        decColor = 'var(--danger)';
                        decSymbol = '🚨 AVOID';
                    }

                    const trendDot = r.trend_score >= 20 ? '🟢' : (r.trend_score >= 10 ? '🟡' : '🔴');
                    const locDot = r.loc_score >= 20 ? '🟢' : (r.loc_score >= 15 ? '🟡' : '🔴');
                    const volDot = r.vol_score >= 8 ? '🟢' : '🟡';
                    const priceFmt = r.price ? (`Rp ${Math.round(r.price).toLocaleString('id-ID')}`) : '-';

                    return `
                        <div class="vision-mobile-card" onclick="loadStockData('${r.ticker_code}', currentPeriod); loadBrokerSummary('${r.ticker_code}');">
                            <div style="display: flex; align-items: center; justify-content: space-between;">
                                <div style="display: flex; align-items: baseline; gap: 8px;">
                                    <span style="font-weight: 700; font-size: 1.1rem; color: #ffffff;">${r.ticker}</span>
                                    <span style="font-size: 0.85rem; font-weight: 600; color: var(--text-muted); font-family: 'JetBrains Mono', monospace;">${priceFmt}</span>
                                </div>
                                <div style="display: flex; align-items: center; gap: 8px;">
                                    <span style="font-size: 0.85rem; font-weight: 700; color: #38bdf8; background: rgba(56, 189, 248, 0.12); padding: 4px 8px; border-radius: 6px;">${r.total_score_fmt}</span>
                                    <span style="padding: 4px 10px; border-radius: 6px; font-size: 0.78rem; font-weight: 700; background-color: ${decBg}; color: ${decColor}; border: 1px solid ${decColor}40;">${decSymbol}</span>
                                </div>
                            </div>
                            <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; background: rgba(0,0,0,0.2); padding: 8px; border-radius: 8px; font-size: 0.85rem; text-align: center;">
                                <div><span style="color: var(--text-muted); font-size: 0.75rem;">Trend:</span> ${trendDot}</div>
                                <div><span style="color: var(--text-muted); font-size: 0.75rem;">Loc:</span> ${locDot}</div>
                                <div><span style="color: var(--text-muted); font-size: 0.75rem;">Vol:</span> ${volDot}</div>
                            </div>
                            <div style="font-size: 0.82rem; color: var(--text-main); display: flex; flex-direction: column; gap: 4px;">
                                <div><span style="color: var(--text-muted);">Phase:</span> ${r.dow_phase_cr3}</div>
                                <div><span style="color: var(--text-muted);">Avg Bandar:</span> <span style="color: ${r.bandar_avg_label.includes('Disc') ? 'var(--success)' : 'var(--text-main)'};">${r.bandar_avg_label}</span></div>
                                <div><span style="color: var(--text-muted);">Valuation:</span> <span style="color: #c084fc; font-weight: 600;">${r.valuation_fmt || '-'}</span></div>
                                <div style="font-size: 0.78rem; color: var(--text-muted); border-top: 1px dashed var(--border-color); padding-top: 4px; margin-top: 2px;">${r.entry_sl_fmt}</div>
                            </div>
                        </div>
                    `;
                }).join('');
            }
        }

        async function handleBatchTickersUpload(tickersList) {
            const resultCard = document.getElementById('vision-result-card');
            const summaryTxt = document.getElementById('vision-summary-text');
            const tbody = document.getElementById('vision-table-body');
            const mobileContainer = document.getElementById('vision-cards-mobile');

            if (!resultCard || !tbody) return;

            resultCard.style.display = 'block';
            summaryTxt.innerText = `🔄 Memproses Batch Screening (${tickersList.length} Saham: ${tickersList.join(', ')})...`;
            tbody.innerHTML = `<tr><td colspan="10" style="padding: 24px; text-align: center; color: var(--text-muted);">⏳ Mengambil data & menganalisis batch screening...</td></tr>`;
            if (mobileContainer) {
                mobileContainer.innerHTML = `<div style="padding: 16px; text-align: center; color: var(--text-muted);">⏳ Mengambil data & menganalisis batch screening...</div>`;
            }

            try {
                const res = await fetch('/api/vision-screen', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ tickers: tickersList })
                });
                const data = await res.json();

                if (!data.success) {
                    summaryTxt.innerText = `❌ Error: ${data.error || 'Gagal memproses batch'}`;
                    tbody.innerHTML = '';
                    if (mobileContainer) mobileContainer.innerHTML = '';
                    return;
                }

                summaryTxt.innerText = data.summary || `Batch Screening Selesai (${data.results.length} Saham).`;
                renderBatchScreenResults(data, summaryTxt, tbody, mobileContainer);

            } catch (err) {
                console.error('Batch screening error:', err);
                summaryTxt.innerText = `❌ Error: ${err.message}`;
                tbody.innerHTML = '';
                if (mobileContainer) mobileContainer.innerHTML = '';
            }
        }

        function retryLoad() {
            triggerLoad();
        }

        // Settings State and Configuration
        let activeProvider = 'google';
        let currentModel = '';
        let hasDeepseekKey = false;
        let hasGeminiKey = false;
        let hasSumopodKey = false;
        let sumopodModelsList = [];

        const providerModels = {
            google: [
                { id: 'gemini-2.5-flash', name: 'Gemini 2.5 Flash' },
                { id: 'gemini-2.5-pro', name: 'Gemini 2.5 Pro' },
                { id: 'gemini-1.5-flash', name: 'Gemini 1.5 Flash' },
                { id: 'gemini-1.5-pro', name: 'Gemini 1.5 Pro' }
            ],
            deepseek: [
                { id: 'deepseek-chat', name: 'DeepSeek V3 (Chat)' },
                { id: 'deepseek-reasoner', name: 'DeepSeek R1 (Reasoner)' }
            ],
            sumopod: [
                { id: 'gpt-4o-mini', name: 'gpt-4o-mini (Sumopod)' },
                { id: 'gpt-4o', name: 'gpt-4o (Sumopod)' },
                { id: 'claude-3-5-sonnet', name: 'claude-3-5-sonnet (Sumopod)' }
            ]
        };

