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

            // 1. Update Hero Card FIOS View
            const heroThesisTitle = document.getElementById('hero-thesis-title');
            const heroThesisSub = document.getElementById('hero-thesis-sub');
            const heroConfRing = document.getElementById('hero-confidence-ring');
            const heroFactsProse = document.getElementById('hero-facts-prose');

            if (heroThesisTitle) {
                heroThesisTitle.innerText = phase;
                if (phase.includes('ACC') || phase.includes('MARKUP')) {
                    heroThesisTitle.style.color = '#E7B83F';
                    if (heroThesisSub) heroThesisSub.innerText = score >= 75 ? 'Strong Smart Money Accumulation' : 'Early Markup Phase';
                } else if (phase.includes('DIST') || phase.includes('MARKDOWN')) {
                    heroThesisTitle.style.color = '#FF4D4D';
                    if (heroThesisSub) heroThesisSub.innerText = 'Distribution Warning Phase';
                } else {
                    heroThesisTitle.style.color = '#929BA7';
                    if (heroThesisSub) heroThesisSub.innerText = 'Consolidation / Sideways';
                }
            }

            if (heroConfRing) heroConfRing.innerText = `${score}%`;

            if (heroFactsProse) {
                heroFactsProse.innerText = `${ticker} terdeteksi dalam fase ${phase} dengan Flow Score ${score}/100. Akumulasi utama dipimpin oleh [${topBuyersStr}] vs tekanan jual dari [${topSellersStr}]. Rata-rata harga bandar berada di Rp ${Math.round(avgBandar).toLocaleString('id-ID')}.`;
            }

            // Signals
            const sigTrend = document.getElementById('hero-sig-trend');
            const sigMom = document.getElementById('hero-sig-momentum');
            const sigVol = document.getElementById('hero-sig-volume');

            if (sigTrend) {
                if ((data && data.price_diff_pct >= 0) || phase.includes('ACC') || phase.includes('MARKUP')) {
                    sigTrend.innerText = '↑ Uptrend';
                    sigTrend.style.color = '#2FD071';
                } else {
                    sigTrend.innerText = '↓ Downtrend';
                    sigTrend.style.color = '#FF4D4D';
                }
            }

            if (sigMom) {
                if (score >= 70) {
                    sigMom.innerText = '↑ Strong';
                    sigMom.style.color = '#2FD071';
                } else if (score >= 40) {
                    sigMom.innerText = '→ Neutral';
                    sigMom.style.color = '#929BA7';
                } else {
                    sigMom.innerText = '↓ Weak';
                    sigMom.style.color = '#FF4D4D';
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
                
                document.getElementById('broker-symbol-display').innerText = ticker;
                const phaseBadge = document.getElementById('broker-phase-badge');
                const avgBadge = document.getElementById('broker-avg-badge');
                const cr3Badge = document.getElementById('broker-cr3-badge');
                const scoreBadge = document.getElementById('broker-score-badge');
                const buyersList = document.getElementById('top-buyers-list');
                const sellersList = document.getElementById('top-sellers-list');

                if (!data || !data.success || !data.top_buyers || data.top_buyers.length === 0) {
                    phaseBadge.innerText = 'DATA OFFLINE';
                    phaseBadge.style.backgroundColor = 'rgba(139, 148, 158, 0.15)';
                    phaseBadge.style.color = 'var(--text-muted)';
                    phaseBadge.style.borderColor = 'rgba(139, 148, 158, 0.3)';
                    
                    scoreBadge.style.display = 'none';
                    avgBadge.style.display = 'none';
                    cr3Badge.style.display = 'none';

                    buyersList.innerHTML = `<div style="color: var(--text-muted); font-size: 0.8rem; padding: 14px; text-align: center;">⚠️ Data broker tidak tersedia<br><span style="font-size: 0.72rem; opacity: 0.8;">(Token Stockbit expired / butuh pembaruan di Settings ⚙️)</span></div>`;
                    sellersList.innerHTML = `<div style="color: var(--text-muted); font-size: 0.8rem; padding: 14px; text-align: center;">⚠️ Data broker tidak tersedia<br><span style="font-size: 0.72rem; opacity: 0.8;">(Token Stockbit expired / butuh pembaruan di Settings ⚙️)</span></div>`;
                    document.getElementById('total-buy-val').innerText = '-';
                    document.getElementById('total-sell-val').innerText = '-';
                    document.getElementById('pct-foreign').innerText = '0%';
                    document.getElementById('pct-domestic').innerText = '0%';
                    document.getElementById('pct-retail').innerText = '0%';
                    drawBrokerPieChart(0, 0);
                    return;
                }

                scoreBadge.style.display = 'inline-block';
                phaseBadge.innerText = (data.phase || 'NEUTRAL').toUpperCase();

                if (data.phase.toLowerCase().includes('acc')) {
                    phaseBadge.style.backgroundColor = 'rgba(46, 160, 67, 0.15)';
                    phaseBadge.style.color = 'var(--success)';
                    phaseBadge.style.borderColor = 'rgba(46, 160, 67, 0.3)';
                } else if (data.phase.toLowerCase().includes('dist')) {
                    phaseBadge.style.backgroundColor = 'rgba(248, 81, 73, 0.15)';
                    phaseBadge.style.color = 'var(--danger)';
                    phaseBadge.style.borderColor = 'rgba(248, 81, 73, 0.3)';
                } else {
                    phaseBadge.style.backgroundColor = 'rgba(139, 148, 158, 0.15)';
                    phaseBadge.style.color = 'var(--text-muted)';
                    phaseBadge.style.borderColor = 'rgba(139, 148, 158, 0.3)';
                }

                scoreBadge.innerText = `Flow Score: ${data.flow_momentum_score || 0}/100`;

                // Update Bandar Avg & CR3 Badges
                if (data.bandar_avg && data.bandar_avg > 0) {
                    const diffStr = data.price_diff_pct !== undefined && data.price_diff_pct !== null ? ` (${data.price_diff_pct > 0 ? '+' : ''}${data.price_diff_pct.toFixed(1)}%)` : '';
                    avgBadge.innerText = `🏷️ Avg Bandar: Rp ${Math.round(data.bandar_avg).toLocaleString('id-ID')}${diffStr}`;
                    avgBadge.style.display = 'inline-block';
                } else {
                    avgBadge.style.display = 'none';
                }

                if (data.cr3 && data.cr3 > 0) {
                    cr3Badge.innerText = `📊 CR3: ${data.cr3.toFixed(1)}%`;
                    cr3Badge.style.display = 'inline-block';
                } else {
                    cr3Badge.style.display = 'none';
                }

                // Render Participation Percentages & Draw Pie Chart
                const foreignPct = data.broker_composition?.foreign_pct || 0;
                const retailPct = data.broker_composition?.retail_pct || 0;
                const domesticPct = Math.max(0, 100 - foreignPct - retailPct);
                document.getElementById('pct-foreign').innerText = `${foreignPct.toFixed(1)}%`;
                document.getElementById('pct-domestic').innerText = `${domesticPct.toFixed(1)}%`;
                document.getElementById('pct-retail').innerText = `${retailPct.toFixed(1)}%`;
                drawBrokerPieChart(foreignPct, retailPct);

                // Render Top Buyers
                buyersList.innerHTML = '';
                let sumBuy = 0;
                (data.top_buyers || []).forEach(b => {
                    sumBuy += b.net_value || 0;
                    const valFormatted = (b.net_value / 1e9).toFixed(2) + 'B';
                    const bName = (b.name && b.name !== 'null') ? b.name : (b.code + ' Sekuritas');
                    buyersList.innerHTML += `
                        <div style="display: flex; align-items: center; justify-content: space-between; font-size: 0.82rem; padding: 6px 8px; border-radius: 6px; background-color: rgba(255,255,255,0.03);">
                            <div style="display: flex; align-items: center; gap: 8px;">
                                <span style="font-weight: 700; color: #ffffff; background-color: #2ea043; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem;">${b.code}</span>
                                <span style="color: var(--text-main); font-weight: 500;">${bName}</span>
                            </div>
                            <span style="color: var(--success); font-weight: 600;">+Rp ${valFormatted}</span>
                        </div>
                    `;
                });
                document.getElementById('total-buy-val').innerText = 'Total Top 5: Rp ' + (sumBuy / 1e9).toFixed(2) + 'B';

                // Render Top Sellers
                sellersList.innerHTML = '';
                let sumSell = 0;
                (data.top_sellers || []).forEach(s => {
                    const absVal = Math.abs(s.net_value || 0);
                    sumSell += absVal;
                    const valFormatted = (absVal / 1e9).toFixed(2) + 'B';
                    const sName = (s.name && s.name !== 'null') ? s.name : (s.code + ' Sekuritas');
                    sellersList.innerHTML += `
                        <div style="display: flex; align-items: center; justify-content: space-between; font-size: 0.82rem; padding: 6px 8px; border-radius: 6px; background-color: rgba(255,255,255,0.03);">
                            <div style="display: flex; align-items: center; gap: 8px;">
                                <span style="font-weight: 700; color: #ffffff; background-color: #f85149; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem;">${s.code}</span>
                                <span style="color: var(--text-main); font-weight: 500;">${sName}</span>
                            </div>
                            <span style="color: var(--danger); font-weight: 600;">-Rp ${valFormatted}</span>
                        </div>
                    `;
                });
                document.getElementById('total-sell-val').innerText = 'Total Top 5: Rp ' + (sumSell / 1e9).toFixed(2) + 'B';

                // Dynamically update Hero Card FIOS View & FIOS Analysis Narrative Box
                updateFIOSViewAndNarrative(ticker, data, lastPriceOverride);
            } catch (err) {
                console.warn('Failed to load broker summary:', err);
            }
        }

        // Draw HTML5 Canvas Donut Pie Chart for Broker Ownership Participation
        function drawBrokerPieChart(foreignPct, retailPct) {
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

            const domesticPct = Math.max(0, 100 - foreignPct - retailPct);
            const slices = [
                { pct: foreignPct, color: '#38bdf8' },
                { pct: domesticPct, color: '#a371f7' },
                { pct: retailPct, color: '#f0883e' }
            ];

            let startAngle = -Math.PI / 2;
            slices.forEach(slice => {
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

            // Center Text
            ctx.fillStyle = '#ffffff';
            ctx.font = 'bold 11px sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText('FLOW', centerX, centerY - 6);
            ctx.fillStyle = 'rgba(255,255,255,0.6)';
            ctx.font = '10px sans-serif';
            ctx.fillText(`${foreignPct.toFixed(0)}% For`, centerX, centerY + 8);
        }

        // Trigger manual loading
