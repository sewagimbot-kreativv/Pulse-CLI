// Pulse Broker Flow & Bandarmology Module

        function updateFIOSViewAndNarrative(ticker, data, lastPriceOverride) {
            let lastPrice = lastPriceOverride;
            if (!lastPrice || lastPrice <= 0) {
                const priceTxt = document.getElementById('price-display')?.innerText || '0';
                lastPrice = parseFloat(priceTxt.replace(/[^0-9.]/g, '')) || (data && data.bandar_avg ? data.bandar_avg : 1000);
            }

            const phase = (data && data.phase ? data.phase : 'ACCUMULATION').toUpperCase();
            const score = data && data.flow_momentum_score !== undefined && data.flow_momentum_score !== null ? data.flow_momentum_score : 74;
            const avgBandar = data && data.bandar_avg && data.bandar_avg > 0 ? data.bandar_avg : lastPrice;
            const cr3 = data && data.cr3 ? data.cr3 : 0;
            const topBuyersArr = (data && data.top_buyers ? data.top_buyers : []).map(b => b.code);
            const topSellersArr = (data && data.top_sellers ? data.top_sellers : []).map(s => s.code);
            const topBuyersStr = topBuyersArr.length > 0 ? topBuyersArr.slice(0, 3).join(', ') : 'Smart money';
            const topSellersStr = topSellersArr.length > 0 ? topSellersArr.slice(0, 3).join(', ') : 'Retail';
            const foreignPct = data && data.broker_composition ? (data.broker_composition.foreign_pct || 0) : 0;

            // 1. Update Hero Card FIOS View & M3 Bento Radial Arc
            const heroThesisTitle = document.getElementById('hero-thesis-title');
            const heroThesisSub = document.getElementById('hero-thesis-sub');
            const heroConfRing = document.getElementById('hero-confidence-ring');
            const heroFactsProse = document.getElementById('hero-facts-prose');
            const radialArc = document.getElementById('radial-confidence-arc');
            const radialVal = document.getElementById('radial-confidence-val');

            if (heroThesisTitle) {
                heroThesisTitle.innerText = phase;
                if (phase.includes('ACC') || phase.includes('MARKUP')) {
                    heroThesisTitle.style.color = 'var(--accent)';
                    if (heroThesisSub) heroThesisSub.innerText = score >= 75 ? 'Strong Smart Money Accumulation' : 'Early Markup Phase';
                } else if (phase.includes('DIST') || phase.includes('MARKDOWN')) {
                    heroThesisTitle.style.color = 'var(--loss)';
                    if (heroThesisSub) heroThesisSub.innerText = 'Distribution Warning Phase';
                } else {
                    heroThesisTitle.style.color = 'var(--text-muted)';
                    if (heroThesisSub) heroThesisSub.innerText = 'Consolidation / Sideways';
                }
            }

            if (heroConfRing) heroConfRing.innerText = `${score}%`;
            if (radialVal) radialVal.innerText = `${score}%`;
            if (radialArc) {
                const circum = 264;
                const offset = Math.max(0, circum - (circum * score / 100));
                radialArc.style.strokeDashoffset = offset;
                radialArc.style.stroke = (phase.includes('ACC') || phase.includes('MARKUP')) ? 'var(--profit)' : (phase.includes('DIST') || phase.includes('MARKDOWN') ? 'var(--loss)' : 'var(--accent)');
            }

            if (heroFactsProse) {
                let prose = `${ticker} terdeteksi dalam fase ${phase} dengan Flow Score ${score}/100. Akumulasi utama dipimpin oleh [${topBuyersStr}] vs tekanan jual dari [${topSellersStr}]. Rata-rata harga bandar berada di Rp ${Math.round(avgBandar).toLocaleString('id-ID')}.`;
                if (data && data.whale) {
                    const w = data.whale;
                    if (w.short_trading_risk) {
                        prose += ` ⚠️ Peringatan: Pembelian didominasi broker short-trading (${w.short_ab_share_pct ? w.short_ab_share_pct.toFixed(1) : '20+'}% Top 5). Waspada guyuran mendadak!`;
                    } else if (w.symmetric_crossing_detected) {
                        prose += ` 🔄 Peringatan: Terdeteksi Crossing / Tukar Lot Simetris (Volume semu pindah kantong).`;
                    } else if (w.status && w.status.includes('Mega Whale')) {
                        prose += ` 🐋 Mega Whale Inflow aktif (${w.persona}) dengan penguasaan ${w.whale_inflow_share_pct ? w.whale_inflow_share_pct.toFixed(1) : ''}% inflow.`;
                    }
                }
                heroFactsProse.innerText = prose;
            }

            // Update Bento Progress Bars
            const barDowVal = document.getElementById('bar-dow-val');
            const barDowFill = document.getElementById('bar-dow-fill');
            const bentoGrade = document.getElementById('bento-flow-grade');
            if (barDowVal) barDowVal.innerText = `${score}%`;
            if (barDowFill) {
                barDowFill.style.width = `${Math.min(100, Math.max(8, score))}%`;
                barDowFill.style.background = (phase.includes('ACC') || phase.includes('MARKUP')) ? 'var(--profit)' : 'var(--loss)';
            }
            if (bentoGrade) {
                bentoGrade.innerText = (phase.includes('ACC') || phase.includes('MARKUP')) ? 'TRENDING UP / ACCUMULATION' : 'TRENDING DOWN / DISTRIBUTION';
                bentoGrade.style.color = (phase.includes('ACC') || phase.includes('MARKUP')) ? 'var(--profit)' : 'var(--loss)';
            }

            const barFlowVal = document.getElementById('bar-flow-val');
            const barFlowFill = document.getElementById('bar-flow-fill');
            if (barFlowVal) barFlowVal.innerText = `${score}/100`;
            if (barFlowFill) {
                barFlowFill.style.width = `${Math.min(100, Math.max(8, score))}%`;
                barFlowFill.style.background = score >= 60 ? 'var(--profit)' : (score >= 40 ? 'var(--accent)' : 'var(--loss)');
            }

            const barKalmanVal = document.getElementById('bar-kalman-val');
            const barKalmanFill = document.getElementById('bar-kalman-fill');
            const diffBandarPct = avgBandar > 0 ? ((lastPrice - avgBandar) / avgBandar * 100) : 0;
            if (barKalmanVal) barKalmanVal.innerText = `${diffBandarPct >= 0 ? '+' : ''}${diffBandarPct.toFixed(1)}% vs Modal Bandar`;
            if (barKalmanFill) {
                const fillW = Math.min(100, Math.max(10, 50 + diffBandarPct * 4));
                barKalmanFill.style.width = `${fillW}%`;
                barKalmanFill.style.background = diffBandarPct >= 0 ? 'var(--profit)' : 'var(--accent)';
            }

            // Signals
            const sigTrend = document.getElementById('hero-sig-trend');
            const sigMom = document.getElementById('hero-sig-momentum');
            const sigVol = document.getElementById('hero-sig-volume');

            if (sigTrend) {
                if ((data && data.price_diff_pct >= 0) || phase.includes('ACC') || phase.includes('MARKUP')) {
                    sigTrend.innerText = '↑ Uptrend';
                    sigTrend.style.color = 'var(--profit)';
                } else {
                    sigTrend.innerText = '↓ Downtrend';
                    sigTrend.style.color = 'var(--loss)';
                }
            }

            if (sigMom) {
                if (score >= 70) {
                    sigMom.innerText = '↑ Strong';
                    sigMom.style.color = 'var(--profit)';
                } else if (score >= 40) {
                    sigMom.innerText = '→ Neutral';
                    sigMom.style.color = 'var(--text-muted)';
                } else {
                    sigMom.innerText = '↓ Weak';
                    sigMom.style.color = 'var(--loss)';
                }
            }

            if (sigVol) {
                sigVol.innerText = cr3 > 50 ? '↑ High' : '-- Normal';
            }

            // Key Levels
            const supLvl = Math.round(lastPrice * 0.94);
            const pivLvl = Math.round(avgBandar);
            const resLvl = Math.round(lastPrice * 1.06);
            const invLvl = Math.round(lastPrice * 0.93);

            if (document.getElementById('hero-lvl-support')) document.getElementById('hero-lvl-support').innerText = `Rp ${supLvl.toLocaleString('id-ID')}`;
            if (document.getElementById('hero-lvl-pivot')) document.getElementById('hero-lvl-pivot').innerText = `Rp ${pivLvl.toLocaleString('id-ID')}`;
            if (document.getElementById('hero-lvl-resistance')) document.getElementById('hero-lvl-resistance').innerText = `Rp ${resLvl.toLocaleString('id-ID')}`;
            if (document.getElementById('hero-lvl-invalidation')) document.getElementById('hero-lvl-invalidation').innerText = `< ${invLvl.toLocaleString('id-ID')}`;

            // Trade Recommendation Action Pill
            const bentoAction = document.getElementById('bento-action-pill');
            if (bentoAction) {
                if (phase.includes('ACC')) {
                    bentoAction.className = 'screener-action-pill buy';
                    bentoAction.innerText = score >= 75 ? 'STRONG BUY' : 'ACCUMULATION';
                } else if (phase.includes('MARKUP')) {
                    bentoAction.className = 'screener-action-pill buy';
                    bentoAction.innerText = 'RIDE MARKUP';
                } else if (phase.includes('DIST') || phase.includes('MARKDOWN')) {
                    bentoAction.className = 'screener-action-pill avoid';
                    bentoAction.innerText = 'AVOID / EXIT';
                } else {
                    bentoAction.className = 'screener-action-pill watch';
                    bentoAction.innerText = 'WATCH';
                }
            }

            // Safety Margin & Smart Status Chips
            const safetyBadge = document.getElementById('broker-safety-badge');
            const smartStatus = document.getElementById('broker-smart-status');
            if (safetyBadge) {
                safetyBadge.innerText = `${diffBandarPct >= 0 ? '+' : ''}${diffBandarPct.toFixed(1)}% ${diffBandarPct >= 0 ? 'Di Atas Bandar' : 'Di Bawah Bandar'}`;
                safetyBadge.style.color = diffBandarPct >= 0 ? 'var(--profit)' : 'var(--loss)';
            }
            if (smartStatus) {
                smartStatus.innerText = score >= 60 ? 'Smart Money Accumulating' : (score >= 40 ? 'Neutral / Observasi' : 'Distribution Active');
                smartStatus.style.color = score >= 60 ? 'var(--profit)' : (score >= 40 ? 'var(--accent)' : 'var(--loss)');
            }

            // 2. Update FIOS Analysis 4-Column Narrative elements
            const takeaway = document.getElementById('narrative-takeaway');
            const bullcase = document.getElementById('narrative-bullcase');
            const risk = document.getElementById('narrative-risk');
            const scenBull = document.getElementById('scen-bull');
            const scenNeut = document.getElementById('scen-neut');
            const scenBear = document.getElementById('scen-bear');

            if (takeaway) {
                takeaway.innerText = `${ticker} menunjukkan pola ${phase.toLowerCase()} oleh broker utama (${topBuyersStr}) dengan skor flow ${score}/100. Harga berada di sekitar rata-rata bandar (Rp ${Math.round(avgBandar).toLocaleString('id-ID')}). Konfirmasi breakout di atas Rp ${resLvl.toLocaleString('id-ID')} membuka ruang kenaikan lanjutan.`;
            }

            if (bullcase) {
                bullcase.innerHTML = `
                    <li>Flow asing/lokal ${foreignPct > 50 ? 'net buy dominan' : 'terakumulasi'} (${foreignPct.toFixed(1)}%)</li>
                    <li>Top Buyer aktif: [${topBuyersStr}]</li>
                    <li>Harga terdistribusi dekat avg bandar (Rp ${Math.round(avgBandar).toLocaleString('id-ID')})</li>
                    <li>Flow Score terkonfirmasi ${score}/100</li>
                `;
            }

            if (risk) {
                risk.innerHTML = `
                    <li>Breakdown di bawah batas invalidasi Rp ${invLvl.toLocaleString('id-ID')}</li>
                    <li>Tekanan distribusi dari seller [${topSellersStr}]</li>
                    <li>Konsentrasi transaksi CR3 sebesar ${cr3.toFixed(1)}%</li>
                    <li>Potensi aksi profit taking di area resistance</li>
                `;
            }

            if (scenBull) scenBull.innerText = `${resLvl.toLocaleString('id-ID')} – ${Math.round(lastPrice * 1.15).toLocaleString('id-ID')}`;
            if (scenNeut) scenNeut.innerText = `${supLvl.toLocaleString('id-ID')} – ${resLvl.toLocaleString('id-ID')}`;
            if (scenBear) scenBear.innerText = `${Math.round(lastPrice * 0.85).toLocaleString('id-ID')} – ${supLvl.toLocaleString('id-ID')}`;
        }

        async function loadBrokerSummary(ticker, lastPriceOverride) {
            try {
                const res = await fetch(`/api/broker-summary?ticker=${encodeURIComponent(ticker)}`);
                const data = await res.json();
                
                const symDisplay = document.getElementById('broker-symbol-display');
                if (symDisplay) symDisplay.innerText = ticker;
                const phaseBadge = document.getElementById('broker-phase-badge');
                const avgBadge = document.getElementById('broker-avg-badge');
                const cr3Badge = document.getElementById('broker-cr3-badge');
                const scoreBadge = document.getElementById('broker-score-badge');
                const buyersList = document.getElementById('top-buyers-list');
                const sellersList = document.getElementById('top-sellers-list');

                if (!data || !data.success || !data.top_buyers || data.top_buyers.length === 0) {
                    const isIndex = data?.is_index || ticker === 'IHSG' || ticker === 'LQ45' || ticker === 'IDX30' || ticker.startsWith('^');
                    if (phaseBadge) {
                        phaseBadge.innerText = isIndex ? 'INDEX' : (data?.phase || 'DATA OFFLINE');
                        phaseBadge.style.backgroundColor = isIndex ? 'rgba(56, 189, 248, 0.15)' : 'rgba(139, 148, 158, 0.15)';
                        phaseBadge.style.color = isIndex ? 'var(--primary)' : 'var(--text-muted)';
                    }
                    if (scoreBadge) scoreBadge.style.display = 'none';
                    if (avgBadge) avgBadge.style.display = 'none';
                    if (cr3Badge) cr3Badge.style.display = 'none';

                    let errorMsg = '';
                    if (isIndex) {
                        errorMsg = `<div style="color: var(--text-muted); font-size: 0.8rem; padding: 14px; text-align: center;">ℹ️ Data Broker Flow tidak berlaku untuk Indeks<br><span style="font-size: 0.72rem; opacity: 0.8; color: var(--accent);">Pilih emiten saham individual (misal: BBCA, BBRI, ADMR, BMRI)</span></div>`;
                    } else if (data?.phase === 'TOKEN EXPIRED' || data?.error?.includes('Token')) {
                        errorMsg = `
                            <div style="color: var(--loss); font-size: 0.82rem; padding: 16px; text-align: center; line-height: 1.5;">
                                <span style="font-weight: 600;">🔑 Token Stockbit Kedaluwarsa / Perlu Diperbarui</span><br>
                                <span style="font-size: 0.74rem; opacity: 0.85; color: var(--text-muted);">${data.error}</span><br>
                                <button onclick="typeof toggleDrawer === 'function' ? toggleDrawer(true) : null" style="margin-top: 10px; background: rgba(56, 189, 248, 0.15); color: var(--primary); border: 1px solid var(--primary); padding: 6px 14px; border-radius: 6px; font-size: 0.75rem; cursor: pointer; font-weight: 600;">⚙️ Buka Settings & Perbarui Token</button>
                            </div>
                        `;
                    } else if (data?.error) {
                        errorMsg = `<div style="color: var(--text-muted); font-size: 0.8rem; padding: 14px; text-align: center;">⚠️ ${data.error}</div>`;
                    } else {
                        errorMsg = `<div style="color: var(--text-muted); font-size: 0.8rem; padding: 14px; text-align: center;">⚠️ Data broker tidak tersedia untuk ${ticker}</div>`;
                    }

                    if (buyersList) buyersList.innerHTML = errorMsg;
                    if (sellersList) sellersList.innerHTML = errorMsg;
                    if (document.getElementById('total-buy-val')) document.getElementById('total-buy-val').innerText = '-';
                    if (document.getElementById('total-sell-val')) document.getElementById('total-sell-val').innerText = '-';
                    if (document.getElementById('pct-foreign')) document.getElementById('pct-foreign').innerText = '0%';
                    if (document.getElementById('pct-domestic')) document.getElementById('pct-domestic').innerText = '0%';
                    if (document.getElementById('pct-retail')) document.getElementById('pct-retail').innerText = '0%';
                    drawBrokerPieChart(0, 0);
                    return;
                }

                if (scoreBadge) {
                    scoreBadge.style.display = 'inline-flex';
                    scoreBadge.innerHTML = `Flow Score: <b>${data.flow_momentum_score || 0}/100</b>`;
                }

                if (phaseBadge) {
                    phaseBadge.innerText = (data.phase || 'NEUTRAL').toUpperCase();
                    if (data.phase.toLowerCase().includes('acc')) {
                        phaseBadge.style.backgroundColor = 'rgba(46, 160, 67, 0.15)';
                        phaseBadge.style.color = 'var(--profit)';
                        phaseBadge.style.borderColor = 'rgba(46, 160, 67, 0.4)';
                    } else if (data.phase.toLowerCase().includes('dist')) {
                        phaseBadge.style.backgroundColor = 'rgba(248, 81, 73, 0.15)';
                        phaseBadge.style.color = 'var(--loss)';
                        phaseBadge.style.borderColor = 'rgba(248, 81, 73, 0.4)';
                    } else {
                        phaseBadge.style.backgroundColor = 'rgba(139, 148, 158, 0.15)';
                        phaseBadge.style.color = 'var(--text-muted)';
                        phaseBadge.style.borderColor = 'rgba(139, 148, 158, 0.3)';
                    }
                }

                // Update Bandar Avg & CR3 Badges
                if (data.bandar_avg && data.bandar_avg > 0) {
                    const diffStr = data.price_diff_pct !== undefined && data.price_diff_pct !== null ? ` (${data.price_diff_pct > 0 ? '+' : ''}${data.price_diff_pct.toFixed(1)}%)` : '';
                    if (avgBadge) {
                        avgBadge.innerText = `Rp ${Math.round(data.bandar_avg).toLocaleString('id-ID')}${diffStr}`;
                        avgBadge.style.display = 'inline';
                    }
                }

                if (data.cr3 && data.cr3 > 0) {
                    if (cr3Badge) {
                        cr3Badge.innerText = `${data.cr3.toFixed(1)}%`;
                        cr3Badge.style.display = 'inline';
                    }
                }

                // Scope sumBuy and sumSell at outer level to prevent ReferenceError
                let sumBuy = 0;
                let sumSell = 0;

                // Render Participation Percentages & Draw Pie Chart
                const foreignPct = data.broker_composition?.foreign_pct || 0;
                const retailPct = data.broker_composition?.retail_pct || 0;
                const domesticPct = Math.max(0, 100 - foreignPct - retailPct);
                if (document.getElementById('pct-foreign')) document.getElementById('pct-foreign').innerText = `${foreignPct.toFixed(1)}%`;
                if (document.getElementById('pct-domestic')) document.getElementById('pct-domestic').innerText = `${domesticPct.toFixed(1)}%`;
                if (document.getElementById('pct-retail')) document.getElementById('pct-retail').innerText = `${retailPct.toFixed(1)}%`;
                drawBrokerPieChart(foreignPct, retailPct);

                // Calculate maximum net value to size horizontal bars proportionally (Mockup 2)
                const allBuyerVals = (data.top_buyers || []).map(b => Math.abs(b.net_value || 0));
                const allSellerVals = (data.top_sellers || []).map(s => Math.abs(s.net_value || 0));
                const maxNetVal = Math.max(...allBuyerVals, ...allSellerVals, 1);

                // Render Top Buyers as Horizontal Volume Bars
                if (buyersList) {
                    buyersList.innerHTML = '';
                    (data.top_buyers || []).forEach(b => {
                        const absVal = Math.abs(b.net_value || 0);
                        sumBuy += absVal;
                        const valFormatted = (absVal / 1e9).toFixed(2) + 'B';
                        const bName = (b.name && b.name !== 'null') ? b.name : (b.code + ' Sekuritas');
                        const barWidthPct = Math.max(8, Math.min(100, (absVal / maxNetVal) * 100));
                        buyersList.innerHTML += `
                            <div class="broker-bar-item">
                                <div class="broker-bar-header">
                                    <div style="display: flex; align-items: center; gap: 8px;">
                                        <span class="broker-badge buy">${b.code}</span>
                                        <span style="color: var(--text-main); font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 130px;" title="${bName}">${bName}</span>
                                    </div>
                                    <span style="color: var(--profit); font-weight: 700; font-family: 'JetBrains Mono', monospace;">+Rp ${valFormatted}</span>
                                </div>
                                <div class="broker-bar-track">
                                    <div class="broker-bar-fill buy" style="width: ${barWidthPct.toFixed(1)}%;"></div>
                                </div>
                            </div>
                        `;
                    });
                    if (document.getElementById('total-buy-val')) {
                        document.getElementById('total-buy-val').innerText = 'Total Top 5: Rp ' + (sumBuy / 1e9).toFixed(2) + 'B';
                    }
                }

                // Render Top Sellers as Horizontal Volume Bars
                if (sellersList) {
                    sellersList.innerHTML = '';
                    (data.top_sellers || []).forEach(s => {
                        const absVal = Math.abs(s.net_value || 0);
                        sumSell += absVal;
                        const valFormatted = (absVal / 1e9).toFixed(2) + 'B';
                        const sName = (s.name && s.name !== 'null') ? s.name : (s.code + ' Sekuritas');
                        const barWidthPct = Math.max(8, Math.min(100, (absVal / maxNetVal) * 100));
                        sellersList.innerHTML += `
                            <div class="broker-bar-item">
                                <div class="broker-bar-header">
                                    <div style="display: flex; align-items: center; gap: 8px;">
                                        <span class="broker-badge sell">${s.code}</span>
                                        <span style="color: var(--text-main); font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 130px;" title="${sName}">${sName}</span>
                                    </div>
                                    <span style="color: var(--loss); font-weight: 700; font-family: 'JetBrains Mono', monospace;">-Rp ${valFormatted}</span>
                                </div>
                                <div class="broker-bar-track">
                                    <div class="broker-bar-fill sell" style="width: ${barWidthPct.toFixed(1)}%;"></div>
                                </div>
                            </div>
                        `;
                    });
                    if (document.getElementById('total-sell-val')) {
                        document.getElementById('total-sell-val').innerText = 'Total Top 5: Rp ' + (sumSell / 1e9).toFixed(2) + 'B';
                    }
                }

                // Update Total Donut Volume
                const donutVolEl = document.getElementById('broker-donut-total-vol');
                if (donutVolEl) {
                    const totalVolShares = ((sumBuy + sumSell) / Math.max(1, data.bandar_avg || lastPriceOverride || 1000));
                    donutVolEl.innerText = (totalVolShares / 1e6).toFixed(1) + 'M';
                }

                // Helper format currency nicely (Triliun or Miliar)
                const fmtFlowCurrency = (val) => {
                    const absVal = Math.abs(val || 0);
                    const sign = (val || 0) >= 0 ? '+' : '-';
                    if (absVal >= 1e12) {
                        return `${sign}Rp ${(absVal / 1e12).toFixed(2)}T`;
                    }
                    return `${sign}Rp ${(absVal / 1e9).toFixed(1)}B`;
                };

                // Render 10-Day Daily Net Inflow / Outflow Histogram & Conviction Trajectory
                const flowBarsContainer = document.getElementById('flow-bars-container');
                const dailyFlows = data.daily_flow || [];
                const diag = data.flow_diagnostics || {};

                if (flowBarsContainer) {
                    flowBarsContainer.innerHTML = '';

                    if (dailyFlows.length > 0) {
                        // Zero line overlay
                        const zeroLine = document.createElement('div');
                        zeroLine.className = 'flow-zero-line';
                        const zeroLabel = document.createElement('div');
                        zeroLabel.className = 'flow-zero-label';
                        zeroLabel.innerText = 'Rp 0';
                        flowBarsContainer.appendChild(zeroLine);
                        flowBarsContainer.appendChild(zeroLabel);

                        const maxAbsVal = Math.max(...dailyFlows.map(d => Math.abs(d.net_value || 0)), 1e9);

                        dailyFlows.forEach((d) => {
                            const isPositive = (d.net_value || 0) >= 0;
                            const absVal = Math.abs(d.net_value || 0);
                            const heightPct = Math.min(92, Math.max(12, (absVal / maxAbsVal) * 90));

                            const col = document.createElement('div');
                            col.className = 'flow-bar-col';
                            col.innerHTML = `
                                <div class="flow-bar-chart-area">
                                    <div class="flow-bar-top-half">
                                        ${isPositive ? `<div class="flow-bar-rect inflow" style="height: ${heightPct}%;"></div>` : ''}
                                    </div>
                                    <div class="flow-bar-bottom-half">
                                        ${!isPositive ? `<div class="flow-bar-rect outflow" style="height: ${heightPct}%;"></div>` : ''}
                                    </div>
                                </div>
                                <div class="flow-bar-date-label">${d.date}</div>
                            `;

                            // Hover interactivity
                            col.addEventListener('mouseenter', () => {
                                const tipDate = document.getElementById('flow-tooltip-date');
                                const tipVal = document.getElementById('flow-tooltip-val');
                                if (tipDate && tipVal) {
                                    tipDate.innerHTML = `<b>🗓️ ${d.date_full || d.date}</b> | Sinyal: <span style="color: ${isPositive ? 'var(--profit)' : 'var(--loss)'}; font-weight:700;">${d.accdist}</span> | Top Buyer: <b>${d.top_buyer}</b>, Seller: <b>${d.top_seller}</b>`;
                                    tipVal.innerHTML = `Net: <span style="color: ${isPositive ? 'var(--profit)' : 'var(--loss)'}; font-weight: 800;">${fmtFlowCurrency(d.net_value)}</span> <span style="font-size: 0.68rem; opacity: 0.8; margin-left: 4px;">(Asing: ${fmtFlowCurrency(d.foreign_net_value)} | Ritel: ${fmtFlowCurrency(d.retail_net_value)})</span>`;
                                }
                            });

                            flowBarsContainer.appendChild(col);
                        });
                    } else {
                        flowBarsContainer.innerHTML = `
                            <div style="width: 100%; display: flex; align-items: center; justify-content: center; color: var(--text-muted); font-size: 0.8rem;">
                                Data aliran 10 hari belum tersedia untuk emiten ini
                            </div>
                        `;
                    }
                }

                // Render 10-Day Diagnostics
                const streakVal = diag.accumulation_streak !== undefined ? diag.accumulation_streak : 0;
                const total10dNet = diag.total_10d_net !== undefined ? diag.total_10d_net : 0;

                const streakBadge = document.getElementById('flow-10d-streak-badge');
                if (streakBadge) {
                    const isAccStreak = streakVal >= 0;
                    streakBadge.innerHTML = isAccStreak 
                        ? `Streak: <b style="color: var(--profit);">${streakVal}H Inflow 🔥</b>`
                        : `Streak: <b style="color: var(--loss);">${Math.abs(streakVal)}H Outflow ⚠️</b>`;
                }

                const totalBadge = document.getElementById('flow-10d-total-badge');
                if (totalBadge) {
                    const isPos = total10dNet >= 0;
                    totalBadge.innerHTML = `10D Net: <b style="color: ${isPos ? 'var(--profit)' : 'var(--loss)'};">${fmtFlowCurrency(total10dNet)}</b>`;
                }

                const diagNetEl = document.getElementById('diag-10d-net');
                if (diagNetEl) {
                    diagNetEl.innerText = fmtFlowCurrency(total10dNet);
                    diagNetEl.style.color = total10dNet >= 0 ? 'var(--profit)' : 'var(--loss)';
                }

                const diagStreakEl = document.getElementById('diag-10d-streak');
                if (diagStreakEl) {
                    diagStreakEl.innerText = streakVal >= 0 ? `${streakVal} Hari Inflow 🔥` : `${Math.abs(streakVal)} Hari Distribusi ⚠️`;
                    diagStreakEl.style.color = streakVal >= 0 ? 'var(--profit)' : 'var(--loss)';
                }

                const diagForeignEl = document.getElementById('diag-foreign-net');
                if (diagForeignEl) {
                    const fNet = diag.foreign_10d_net || 0;
                    diagForeignEl.innerText = fmtFlowCurrency(fNet);
                    diagForeignEl.style.color = fNet >= 0 ? 'var(--profit)' : 'var(--loss)';
                }

                const diagRetailEl = document.getElementById('diag-retail-net');
                if (diagRetailEl) {
                    const rNet = diag.retail_10d_net || 0;
                    diagRetailEl.innerText = fmtFlowCurrency(rNet);
                    diagRetailEl.style.color = rNet >= 0 ? 'var(--profit)' : 'var(--loss)';
                }

                // Render Bandar Absorption Zone
                const absZone = diag.absorption_zone || {};
                const absRangeEl = document.getElementById('diag-abs-range');
                const absAvgEl = document.getElementById('diag-abs-avg');
                const safetyPillEl = document.getElementById('diag-safety-pill');
                const absNoteEl = document.getElementById('diag-abs-note');

                const curPx = lastPriceOverride || data.bandar_avg || 0;
                const bandarAvgPx = absZone.bandar_avg || data.bandar_avg || 0;

                if (absRangeEl) {
                    const low = absZone.low || Math.round(bandarAvgPx * 0.985);
                    const high = absZone.high || Math.round(bandarAvgPx * 1.015);
                    absRangeEl.innerText = `Rp ${low.toLocaleString('id-ID')} – Rp ${high.toLocaleString('id-ID')}`;
                }

                if (absAvgEl) {
                    absAvgEl.innerText = `Rp ${Math.round(bandarAvgPx).toLocaleString('id-ID')}`;
                }

                if (safetyPillEl && bandarAvgPx > 0 && curPx > 0) {
                    const diffPct = ((curPx - bandarAvgPx) / bandarAvgPx) * 100;
                    const isAbove = diffPct >= 0;
                    safetyPillEl.innerText = `${isAbove ? '+' : ''}${diffPct.toFixed(1)}% ${isAbove ? 'Di Atas Bandar' : 'Di Bawah Bandar'}`;
                    safetyPillEl.style.color = isAbove ? 'var(--profit)' : 'var(--loss)';
                    safetyPillEl.style.border = `1px solid ${isAbove ? 'var(--profit)' : 'var(--loss)'}`;

                    if (absNoteEl) {
                        if (Math.abs(diffPct) <= 2.5) {
                            absNoteEl.innerHTML = `Harga saat ini berada di <b>zona ekuilibrium modal bandar</b>. Risiko downside relatif terbatas.`;
                        } else if (diffPct > 2.5) {
                            absNoteEl.innerHTML = `Harga sudah terapresiasi <b>${diffPct.toFixed(1)}% di atas modal rata-rata bandar</b>. Cermati potensi profit taking.`;
                        } else {
                            absNoteEl.innerHTML = `Harga berada <b>${Math.abs(diffPct).toFixed(1)}% di bawah modal bandar</b> (Zona Diskon / Undervalued Bandar).`;
                        }
                    }
                }

                // Render Whale Detector & Short-Trading Trap Radar Bento Card
                renderWhaleDetector(data.whale, curPx, data.bandar_avg);

                // Dynamically update Hero Card FIOS View & FIOS Analysis Narrative Box
                updateFIOSViewAndNarrative(ticker, data, lastPriceOverride);

            } catch (err) {
                console.warn('Failed to load broker summary:', err);
            }
        }

        // Render Whale Detector & Short-Trading Trap UI
        function renderWhaleDetector(w, currentPrice, fallbackCost) {
            const cardEl = document.getElementById('whale-detector-card');
            if (!cardEl) return;

            const sessionBadge = document.getElementById('whale-session-badge');
            const scoreBadge = document.getElementById('whale-score-badge');
            const statusTitle = document.getElementById('whale-status-title');
            const personaDesc = document.getElementById('whale-persona-desc');
            const absLabel = document.getElementById('whale-absorption-label');
            const brokersList = document.getElementById('whale-brokers-list');
            const inflowVal = document.getElementById('whale-inflow-val');
            const sharePct = document.getElementById('whale-share-pct');
            const shortTrapBadge = document.getElementById('whale-short-trap-badge');
            const shortTrapStatus = document.getElementById('whale-short-trap-status');
            const shortShare = document.getElementById('whale-short-share');
            const shortWarning = document.getElementById('whale-short-warning');
            const crossingBadge = document.getElementById('whale-crossing-badge');
            const crossingStatus = document.getElementById('whale-crossing-status');
            const crossingDetails = document.getElementById('whale-crossing-details');
            const crossingSubnote = document.getElementById('whale-crossing-subnote');
            const costBadge = document.getElementById('whale-cost-badge');
            const anchorBadge = document.getElementById('whale-anchor-badge');
            const behaviorBadge = document.getElementById('whale-behavior-badge');

            if (!w) {
                if (statusTitle) statusTitle.innerText = 'Data Whale Tidak Tersedia';
                if (personaDesc) personaDesc.innerText = 'Periksa token Stockbit di Settings';
                if (scoreBadge) scoreBadge.innerText = 'Score: --/100';
                return;
            }

            // Session & Score
            if (sessionBadge) {
                sessionBadge.innerText = w.session_label || (w.is_intraday ? '🟢 LIVE PROXY' : '🏁 EOD AUDIT');
                sessionBadge.style.color = w.is_intraday ? 'var(--profit)' : 'var(--accent)';
            }
            if (scoreBadge) {
                scoreBadge.innerText = `Score: ${w.score || 0}/100`;
                scoreBadge.style.color = (w.score >= 70) ? 'var(--profit)' : (w.score >= 40 ? 'var(--accent)' : 'var(--loss)');
            }

            // Status & Persona
            if (statusTitle) {
                const sEmoji = (w.status && w.status.includes('Mega')) ? '🐋' : ((w.status && w.status.includes('Active')) ? '🐬' : '⚪');
                statusTitle.innerText = `${sEmoji} ${w.status || 'Neutral Flow'}`;
                statusTitle.style.color = (w.status && (w.status.includes('Mega') || w.status.includes('Active'))) ? 'var(--profit)' : 'var(--text-main)';
            }
            if (personaDesc) {
                personaDesc.innerText = w.persona || 'General Institutional';
            }
            if (absLabel) {
                absLabel.innerText = w.absorption_label || `${w.absorption_ratio ? w.absorption_ratio.toFixed(1) : 1.0}:1`;
            }

            // Key Whales & Inflow
            if (brokersList) {
                const bList = (w.whale_brokers && w.whale_brokers.length > 0) ? w.whale_brokers.join(', ') : 'None Dominant';
                brokersList.innerText = bList;
            }
            if (inflowVal) {
                const netVal = w.whale_net_value || 0;
                const sign = netVal >= 0 ? '+' : '-';
                const formatted = Math.abs(netVal) >= 1e12 
                    ? `Rp ${(Math.abs(netVal) / 1e12).toFixed(2)}T` 
                    : `Rp ${(Math.abs(netVal) / 1e9).toFixed(1)}B`;
                inflowVal.innerText = `${sign}${formatted}`;
                inflowVal.style.color = netVal >= 0 ? 'var(--profit)' : 'var(--loss)';
            }
            if (sharePct) {
                sharePct.innerText = `${w.whale_inflow_share_pct ? w.whale_inflow_share_pct.toFixed(1) : '0.0'}% Top 5`;
            }

            // Short-Trading Trap Guard (XC & MG)
            if (w.short_trading_risk) {
                if (shortTrapBadge) {
                    shortTrapBadge.innerText = 'HIGH RISK';
                    shortTrapBadge.style.backgroundColor = 'rgba(248, 81, 73, 0.2)';
                    shortTrapBadge.style.color = 'var(--loss)';
                    shortTrapBadge.style.borderColor = 'var(--loss)';
                }
                if (shortTrapStatus) {
                    shortTrapStatus.innerText = '⚠️ SHORT-TRAP RISK!';
                    shortTrapStatus.style.color = 'var(--loss)';
                }
                if (shortShare) {
                    shortShare.innerText = `Dominasi XC/MG: ${(w.short_ab_share_pct || 0).toFixed(1)}% Inflow Top 5`;
                    shortShare.style.color = 'var(--loss)';
                }
                if (shortWarning) {
                    shortWarning.innerText = w.short_trading_warning || 'Serapan didominasi broker short-trading resmi BEI (XC/MG). Waspada guyuran mendadak!';
                    shortWarning.style.color = '#f87171';
                }
            } else {
                if (shortTrapBadge) {
                    shortTrapBadge.innerText = 'AMAN';
                    shortTrapBadge.style.backgroundColor = 'rgba(46, 160, 67, 0.15)';
                    shortTrapBadge.style.color = 'var(--profit)';
                    shortTrapBadge.style.borderColor = 'rgba(46, 160, 67, 0.4)';
                }
                if (shortTrapStatus) {
                    shortTrapStatus.innerText = 'AMAN (Low Risk)';
                    shortTrapStatus.style.color = 'var(--profit)';
                }
                if (shortShare) {
                    shortShare.innerText = `Partisipasi XC/MG: ${(w.short_ab_share_pct || 0).toFixed(1)}% Top 5`;
                    shortShare.style.color = 'var(--text-muted)';
                }
                if (shortWarning) {
                    shortWarning.innerText = 'Tidak ada dominasi serapan oleh broker short trading (XC/MG aman).';
                    shortWarning.style.color = 'var(--text-muted)';
                }
            }

            // Symmetric Crossing Radar (Pindah Kantong)
            if (w.symmetric_crossing_detected) {
                if (crossingBadge) {
                    crossingBadge.innerText = 'DETECTED';
                    crossingBadge.style.backgroundColor = 'rgba(234, 179, 8, 0.2)';
                    crossingBadge.style.color = 'var(--accent)';
                    crossingBadge.style.borderColor = 'var(--accent)';
                }
                if (crossingStatus) {
                    crossingStatus.innerText = '🔄 CROSSING DETECTED!';
                    crossingStatus.style.color = 'var(--accent)';
                }
                if (crossingDetails) {
                    crossingDetails.innerText = w.symmetric_crossing_details || 'Terdeteksi tukar lot simetris antar-whale.';
                    crossingDetails.style.color = 'var(--accent)';
                }
                if (crossingSubnote) {
                    crossingSubnote.innerText = 'Potensi volume semu / tukar barang pindah kantong.';
                    crossingSubnote.style.color = 'var(--accent)';
                }
            } else {
                if (crossingBadge) {
                    crossingBadge.innerText = 'CLEAN';
                    crossingBadge.style.backgroundColor = 'rgba(46, 160, 67, 0.15)';
                    crossingBadge.style.color = 'var(--profit)';
                    crossingBadge.style.borderColor = 'rgba(46, 160, 67, 0.4)';
                }
                if (crossingStatus) {
                    crossingStatus.innerText = 'CLEAN (Volume Riil)';
                    crossingStatus.style.color = 'var(--profit)';
                }
                if (crossingDetails) {
                    crossingDetails.innerText = 'Tidak ada indikasi tukar lot simetris.';
                    crossingDetails.style.color = 'var(--text-muted)';
                }
                if (crossingSubnote) {
                    crossingSubnote.innerText = 'Seluruh transaksi adalah inflow/outflow riil murni.';
                    crossingSubnote.style.color = 'var(--text-muted)';
                }
            }

            // Anchors & Behavior
            const wCost = w.whale_avg_cost || fallbackCost || 0;
            const wAnchor = w.safety_anchor || Math.round(wCost * 0.95);
            if (costBadge) {
                const diffPct = w.price_vs_whale_pct !== undefined ? ` (${w.price_vs_whale_pct > 0 ? '+' : ''}${w.price_vs_whale_pct.toFixed(1)}%)` : '';
                costBadge.innerText = `Rp ${Math.round(wCost).toLocaleString('id-ID')}${diffPct}`;
            }
            if (anchorBadge) {
                anchorBadge.innerText = `Rp ${Math.round(wAnchor).toLocaleString('id-ID')} (Defending Base)`;
            }
            if (behaviorBadge) {
                behaviorBadge.innerText = w.behavior_label || 'STEALTH ACCUMULATION';
            }
        }

        let lastBrokerPieForeign = 71;
        let lastBrokerPieRetail = 15;

        // Draw HTML5 Canvas Donut Pie Chart for Broker Ownership Participation
        function drawBrokerPieChart(foreignPct, retailPct) {
            lastBrokerPieForeign = foreignPct;
            lastBrokerPieRetail = retailPct;

            const canvas = document.getElementById('broker-pie-chart');
            if (!canvas || !canvas.getContext) return;
            const ctx = canvas.getContext('2d');
            const width = canvas.width;
            const height = canvas.height;
            const centerX = width / 2;
            const centerY = height / 2;
            const radius = Math.min(centerX, centerY) - 8;
            const innerRadius = radius * 0.58;

            ctx.clearRect(0, 0, width, height);

            const currentTheme = (window.PulseTheme && window.PulseTheme.get) ? window.PulseTheme.get() : 'neon';
            const isEarthy = currentTheme === 'earthy';
            const isYellow = currentTheme === 'yellow';

            // Highly descriptive, distinct semantic colors across all themes:
            // Foreign (Asing): Vibrant Sky Cyan (#38bdf8)
            // Domestic (Domestik Institusi): Warm Amber Gold (#eab308)
            // Retail: Coral Orange (#f97316)
            const colorForeign = '#38bdf8';
            const colorDomestic = '#eab308';
            const colorRetail = '#f97316';

            const domesticPct = Math.max(0, 100 - foreignPct - retailPct);
            const slices = [
                { pct: foreignPct, color: colorForeign },
                { pct: domesticPct, color: colorDomestic },
                { pct: retailPct, color: colorRetail }
            ];

            let startAngle = -Math.PI / 2;
            slices.forEach(slice => {
                if (slice.pct <= 0) return;
                const sliceAngle = (slice.pct / 100) * (Math.PI * 2);
                const endAngle = startAngle + sliceAngle;

                ctx.beginPath();
                ctx.arc(centerX, centerY, radius, startAngle, endAngle);
                ctx.arc(centerX, centerY, innerRadius, endAngle, startAngle, true);
                ctx.closePath();
                ctx.fillStyle = slice.color;
                ctx.fill();

                startAngle = endAngle;
            });

            // Center text is rendered cleanly by HTML overlay to avoid any stacking/overlapping (gb1 fix)
        }

        function syncBrokerTheme() {
            drawBrokerPieChart(lastBrokerPieForeign, lastBrokerPieRetail);
        }
        window.syncBrokerTheme = syncBrokerTheme;
