// Pulse Screener & Batch Analysis Module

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

