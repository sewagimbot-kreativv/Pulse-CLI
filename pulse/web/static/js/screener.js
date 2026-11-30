// ============================================================================
// P1/P3: Screener Funnel & Signal Journal
// ============================================================================
function openFunnelModal(gaya) {
    // Gaya funnel juga menjadi konteks TF operasional orchestrator (MTF).
    window.activeTradingStyle = gaya;
    const modal = document.getElementById('funnel-modal');
    const backdrop = document.getElementById('funnel-backdrop');
    const content = document.getElementById('funnel-content');
    const title = document.getElementById('funnel-modal-title');
    // Modal harus muncul SINKRON saat klik; kalau tidak, seolah tombol mati.
    if (!modal || !backdrop || !content) {
        alert('Modal Funnel tidak ditemukan. Hard refresh: Cmd+Shift+R');
        return;
    }
    modal.style.display = 'flex';
    backdrop.style.display = 'block';
    // Judul per gaya. "swing" = satu-satunya profil net-positif hasil riset
    // (docs/edge_calibration.md) — momentum kuat, tahan 5-10 hari, TP 8%/SL 4%.
    const FUNNEL_TITLES = {
        intraday: '🎯 Screener Funnel — Intraday Murni',
        btst: '🌙 Screener Funnel — BTST (Beli Sore, Jual Pagi)',
        swing: '📈 Screener Funnel — Swing Momentum (5-10 Hari)'
    };
    title.textContent = FUNNEL_TITLES[gaya] || FUNNEL_TITLES.intraday;
    content.innerHTML = `
        <div style="padding: 32px 16px; text-align: center; color: var(--text-muted); font-size: 0.85rem;">
            <span class="spinner" style="display:inline-block; width:18px; height:18px; border:2px solid var(--primary, #e3b341); border-top-color:transparent; border-radius:50%; animation:spin 0.8s linear infinite; vertical-align:middle; margin-right:10px;"></span>
            <span id="funnel-progress">Menyiapkan data preset preset matrix...</span>
        </div>
    `;
    runFunnel(gaya);
}

async function runFunnel(gaya) {
    const content = document.getElementById('funnel-content');
    const setProgress = (txt) => {
        const el = document.getElementById('funnel-progress');
        if (el) el.textContent = txt;
    };
    try {
        // Funnel mengonsumsi cache preset matrix. Bila belum ada, isi otomatis
        // supaya tombol tetap berfungsi walau user belum membuka tab matrix.
        const presetCacheReady = await ensurePresetCacheFilled(setProgress);
        if (!presetCacheReady) {
            setProgress('Cache preset kosong. Funnel mencoba jalan dengan cache yang ada...');
        }

        setProgress('Funnel berjalan: vote antar-preset → verifikasi engine (Dow, Kalman, Plan, Bandarmology) → SAPTA. Butuh 15–40 detik...');
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 180000);
        const res = await fetch(`/api/screener/funnel?gaya=${gaya}&preset=all&refresh=true`, { signal: controller.signal });
        clearTimeout(timeoutId);
        const data = await res.json();
        renderFunnelResult(data, gaya);
    } catch (e) {
        content.innerHTML = `<div style="padding: 24px 16px; text-align:center; color: var(--loss, #f85149); font-size: 0.85rem;">Gagal memuat funnel: ${e.message}<br><span style="color:var(--text-muted); font-size:0.75rem;">Jika berulang, buka tab Screener Matrix sekali lalu klik tombol Funnel lagi.</span></div>`;
    }
}

async function ensurePresetCacheFilled(setProgress) {
    try {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 90000);
        // Panggil matrix tanpa refresh: server hanya menghitung bila cache dingin.
        const res = await fetch('/api/screener/matrix?preset=scalper&refresh=false', { signal: controller.signal });
        clearTimeout(timeoutId);
        const data = await res.json();
        if (data && data.success === false) return false;
        return true;
    } catch (e) {
        return false;
    }
}

function closeFunnelModal() {
    const modal = document.getElementById('funnel-modal');
    const backdrop = document.getElementById('funnel-backdrop');
    if (modal) modal.style.display = 'none';
    if (backdrop) backdrop.style.display = 'none';
}

function renderFunnelResult(data, gaya) {
    const content = document.getElementById('funnel-content');
    if (!content) return;
    if (!data || !data.success) {
        content.innerHTML = `
            <div style="padding: 32px 16px; text-align: center; color: var(--text-muted);">
                <div style="font-size: 2rem; margin-bottom: 8px;">🚧</div>
                <div style="font-size: 0.9rem; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Funnel belum bisa dijalankan</div>
                <div style="font-size: 0.8rem; max-width: 480px; margin: 0 auto;">${(data && data.error) || 'Coba lagi.'}</div>
            </div>`;
        return;
    }
    const cands = data.candidates || [];
    const f = data.funnel || {};
    if (cands.length === 0) {
        content.innerHTML = `
            <div style="padding: 32px 16px; text-align: center; color: var(--text-muted);">
                <div style="font-size: 2rem; margin-bottom: 8px;">🛡️</div>
                <div style="font-size: 0.95rem; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Tidak Ada Sinyal Layak Hari Ini</div>
                <div style="font-size: 0.8rem; max-width: 480px; margin: 0 auto;">${data.market_summary || ''}</div>
            </div>`;
        return;
    }
    const edgeBadge = (gaya === 'intraday' || gaya === 'btst')
        ? `<div style="font-size:0.72rem; color:#e3b341; background:rgba(227,179,65,0.10); border:1px solid rgba(227,179,65,0.3); border-radius:6px; padding:6px 10px; margin-bottom:8px;">SCREENING ONLY - ${data.net_edge || 'net-edge negatif setelah fee 0.4%'}. ${data.net_edge_note || ''}</div>`
        : '';
    let html = `
        <div style="background: rgba(63, 185, 80, 0.08); border: 1px solid rgba(63, 185, 80, 0.25); border-radius: 8px; padding: 10px 14px; margin-bottom: 10px; font-size: 0.78rem; color: #e6edf3;">
            ${data.market_summary || ''}
            <span style="display:block; margin-top:4px; color: var(--text-muted); font-size: 0.72rem;">
                ${f.union} kandidat awal (gabungan semua preset) · ${f.verified} diverifikasi engine · ${f.gugur} ditolak (fase distribusi/markdown) · ${f.skipped_by_cost || 0} tidak dinilai (batas waktu) · Preset: ${(data.verified_presets || []).join(', ') || '-'}${data.snapshot_as_of ? ` · Snapshot: <b style="color:#e3b341;">${data.snapshot_as_of}</b>` : ''}${data.snapshot_age_s != null ? ` (${Math.round(data.snapshot_age_s)} dtk)` : ''}
            </span>
        </div>${edgeBadge}`;
    cands.forEach(c => { html += renderFunnelCandidateCard(c); });
    content.innerHTML = html;
}

function renderFunnelCandidateCard(c) {
    const p = c.plan || {};
    const gradeColor = c.grade === 'A' ? '#3fb950' : (c.grade === 'B' ? '#e3b341' : '#8b949e');
    const verifiedBadge = c.data_verified
        ? '<span style="font-size:0.68rem; color:#3fb950; border:1px solid rgba(63,185,80,0.3); border-radius:4px; padding:1px 6px;">DATA TERVERIFIKASI</span>'
        : '<span style="font-size:0.68rem; color:#d29922; border:1px solid rgba(210,153,34,0.3); border-radius:4px; padding:1px 6px;">UNVERIFIED</span>';
    // Badge SMC: gate price-action dijalankan "soft" (bonus/penalti skor, bukan veto).
    // Lolos = setup pullback struktural (OB + FVG berdekatan, harga retest zona).
    let smcBadge = '';
    if (c.smc_enabled) {
        if (c.smc_pass) {
            const zone = c.smc_zone ? ` (${c.smc_zone})` : '';
            smcBadge = `<div style="margin-top:5px; font-size:0.72rem; color:#3fb950; background:rgba(63,185,80,0.10); border:1px solid rgba(63,185,80,0.3); border-radius:5px; padding:4px 8px;">✅ <b>SMC VALID</b>${zone}${c.smc_net_rr != null ? ` · netRR <b>${c.smc_net_rr}x</b>` : ''}${c.smc_trend ? ` · tren <b>${c.smc_trend}</b>` : ''}</div>`;
        } else if (c.smc_evaluated) {
            smcBadge = `<div style="margin-top:5px; font-size:0.72rem; color:#8b949e; background:rgba(139,148,158,0.08); border:1px solid rgba(139,148,158,0.25); border-radius:5px; padding:4px 8px;">⚪ SMC belum valid: ${c.smc_reason || 'tanpa zona retest'} <span style="opacity:0.7;">(−8 skor)</span></div>`;
        } else {
            // Data intraday tidak tersedia -> jangan menuduh setup buruk, dan
            // jangan memberi penalti (konsisten dengan grade()).
            smcBadge = `<div style="margin-top:5px; font-size:0.72rem; color:#8b949e;">SMC: ${c.smc_reason || 'data intraday belum tersedia'} (tanpa penalti)</div>`;
        }
    }
    // RSI tinggi = INFO, bukan veto/penalti. Teks sudah dihitung orchestrator.
    const rsiInfoBadge = c.rsi_high_warning
        ? `<div style="margin-top:5px; font-size:0.72rem; color:#e3b341; background:rgba(227,179,65,0.10); border:1px solid rgba(227,179,65,0.3); border-radius:5px; padding:4px 8px;">${c.rsi_high_warning} <span style="opacity:0.7">(tanpa penalti)</span></div>`
        : '';
    return `
        <div class="scalper-candidate-card">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; flex-wrap:wrap;">
                <div style="display:flex; align-items:center; gap:10px;">
                    <button onclick="closeFunnelModal(); loadStockData('${c.ticker}', currentPeriod); tickerInput.value='${c.ticker}';"
                        style="font-family:'JetBrains Mono', monospace; font-size:1.15rem; font-weight:800; color:var(--accent,#e3b341); background:rgba(227,179,65,0.12); border:1px solid rgba(227,179,65,0.3); border-radius:6px; padding:4px 10px; cursor:pointer;"
                        title="Buka chart ${c.ticker}">${c.ticker} ↗</button>
                    <div>
                        <div style="font-size:0.88rem; font-weight:700; color:var(--text-main);">
                            ${c.name || c.ticker}
                            <span style="font-size:0.72rem; color:${(c.change_pct||0)>=0?'var(--profit,#3fb950)':'var(--loss,#f85149)'}; margin-left:6px;">
                                Rp ${c.price ? c.price.toLocaleString('id-ID') : '-'} (${(c.change_pct||0)>=0?'+':''}${(c.change_pct||0).toFixed(2)}%)
                            </span>
                        </div>
                        <div style="font-size:0.72rem; color:var(--text-muted); margin-top:2px;">
                            ${verifiedBadge} · Fase: <b>${c.dow_phase || '-'}</b> · CR3: <b>${c.cr3 != null ? c.cr3 + '%' : '—'}</b> · Rvol: <b>${(c.rel_vol||0).toFixed(1)}x</b> · SAPTA: <b>${c.sapta_status || '-'}</b>${c.sapta_foreign_flow ? ' · Flow: <b>' + ({net_buy:'Asing Net Buy', net_sell:'Asing Net Sell', flat:'Asing Netral'}[c.sapta_foreign_flow] || c.sapta_foreign_flow) + '</b>' : ''}${c.sapta_obv_divergence && c.sapta_obv_divergence !== 'none' ? ' · OBV: <b>' + c.sapta_obv_divergence + '</b>' : ''}${c.sapta_data_availability === 'TECHNICAL_ONLY' ? ' · <span title="Data broker EOD tidak tersedia — dinilai dari price action" style="color:#d29922;">Tier-A</span>' : ''} · Vote: <b>${c.vote_count}</b> (${(c.votes||[]).join(', ')})
                        </div>
                        ${smcBadge}
                        ${rsiInfoBadge}
                    </div>
                </div>
                <span style="display:inline-block; font-size:0.78rem; font-weight:800; font-family:'JetBrains Mono', monospace; background:rgba(0,0,0,0.35); color:${gradeColor}; border:1px solid ${gradeColor}55; border-radius:6px; padding:4px 10px;">
                    ${c.grade} · ${c.signal_score}
                </span>
            </div>
            <div style="background:rgba(0,0,0,0.35); border-left:3px solid ${gradeColor}; border-radius:0 6px 6px 0; padding:8px 12px; font-size:0.78rem; line-height:1.5; margin-top:8px;">
                <div style="display:flex; gap:14px; flex-wrap:wrap; font-family:'JetBrains Mono', monospace;">
                    <span>Entry: <b style="color:#e6edf3;">Rp ${p.entry ? p.entry.toLocaleString('id-ID') : '-'}</b></span>
                    <span>Target: <b style="color:#3fb950;">Rp ${p.target ? p.target.toLocaleString('id-ID') : '-'}</b> (+${p.tp_pct}%)</span>
                    <span>Cut Loss: <b style="color:#f85149;">Rp ${p.cut_loss ? p.cut_loss.toLocaleString('id-ID') : '-'}</b> (${p.sl_pct}%)</span>
                    <span>R:R: <b style="color:${p.rr_ok ? '#3fb950' : '#d29922'};">${p.rr_ratio}x</b></span>
                    <span>Tick: <b>${p.tick_pct}%</b></span>
                    ${p.hold_days ? `<span>Tahan: <b style="color:#a371f7;">${p.hold_days} hari</b></span>` : ''}
                    ${p.net_edge ? `<span title="Hasil kalibrasi docs/edge_calibration.md (fee roundtrip 0.4%)">Edge terukur: <b style="color:${String(p.net_edge).startsWith('positif') ? '#3fb950' : '#d29922'};">${p.net_edge}</b></span>` : ''}
                </div>
                <div style="color:var(--text-muted); font-size:0.72rem; margin-top:4px;">Fee roundtrip IDX ≈0.4% sudah diperhitungkan di atas · ${p.note || ''} · Sinyal dicatat otomatis ke jurnal untuk kalibrasi.</div>
            </div>
        </div>`;
}



async function showFunnelJournal() {
    const content = document.getElementById('funnel-content');
    if (!content) return;
    content.innerHTML = `<div style="padding: 24px 16px; text-align:center; color: var(--text-muted); font-size:0.85rem;">
        <span class="spinner" style="display:inline-block; width:18px; height:18px; border:2px solid var(--primary,#e3b341); border-top-color:transparent; border-radius:50%; animation:spin 0.8s linear infinite; vertical-align:middle; margin-right:10px;"></span>
        Menilai sinyal open & menghitung hit-rate...</div>`;
    try {
        const res = await fetch('/api/funnel/journal');
        const data = await res.json();
        if (!data.success) throw new Error(data.error || 'gagal');
        const s = data.stats || {};
        const ov = s.overall || {};
        const fmtAgg = (a) => (a && a.n) ? `${a.hit_rate}% win (${a.wins}W/${a.losses}L, avg R ${a.avg_R})` : 'belum ada data';
        let html = `
            <div style="background:rgba(88,166,255,0.08); border:1px solid rgba(88,166,255,0.25); border-radius:8px; padding:10px 14px; margin-bottom:10px; font-size:0.82rem; color:#e6edf3;">
                <b>Overall:</b> ${fmtAgg(ov)} · Total sinyal: <b>${s.total_signals}</b> · Masih open: <b>${s.open}</b>
                <div style="font-size:0.72rem; color:var(--text-muted); margin-top:4px;">Settle: ${JSON.stringify(data.settle || {})} · Aturan konservatif: TP &amp; CL tersentuh di hari yang sama dihitung CL.</div>
            </div>`;
        const table = (title, obj) => {
            const keys = Object.keys(obj || {});
            if (!keys.length) return '';
            let t = `<div style="margin-top:10px;"><div style="font-size:0.78rem; font-weight:700; color:var(--text-main); margin-bottom:4px;">${title}</div>
                <table style="width:100%; font-size:0.74rem; color:#e6edf3; border-collapse:collapse;">
                <tr style="color:var(--text-muted);"><th style="text-align:left; padding:3px 6px;">Kunci</th><th style="text-align:right; padding:3px 6px;">N</th><th style="text-align:right; padding:3px 6px;">Win</th><th style="text-align:right; padding:3px 6px;">Loss</th><th style="text-align:right; padding:3px 6px;">Hit-Rate</th><th style="text-align:right; padding:3px 6px;">Avg R</th></tr>`;
            keys.forEach(k => { const a = obj[k]; t += `<tr><td style="padding:3px 6px;">${k}</td><td style="text-align:right; padding:3px 6px;">${a.n}</td><td style="text-align:right; padding:3px 6px; color:#3fb950;">${a.wins}</td><td style="text-align:right; padding:3px 6px; color:#f85149;">${a.losses}</td><td style="text-align:right; padding:3px 6px;">${a.hit_rate != null ? a.hit_rate + '%' : '—'}</td><td style="text-align:right; padding:3px 6px;">${a.avg_R != null ? a.avg_R : '—'}</td></tr>`; });
            return t + '</table></div>';
        };
        html += table('Per Gaya', s.by_gaya) + table('Per Preset (vote)', s.by_preset) + table('Per Jam Sinyal', s.by_hour);
        const recents = data.recent || [];
        if (recents.length) {
            html += `<div style="margin-top:10px; font-size:0.72rem; color:var(--text-muted);">
                <b style="color:var(--text-main);">Sinyal terakhir:</b> ` +
                recents.slice(0, 8).map(r => `${r.ticker} (${r.gaya}${r.result ? ', ' + r.result : ', open'})`).join(' · ') + `</div>`;
        }
        content.innerHTML = html;
    } catch (e) {
        content.innerHTML = `<div style="padding:24px 16px; text-align:center; color:var(--loss,#f85149); font-size:0.85rem;">Gagal memuat jurnal: ${e.message}</div>`;
    }
}

// Pulse Screener & Batch Analysis Module

        const urlParams = new URLSearchParams(window.location.search);
        window.currentScreenerPreset = urlParams.get('preset') || 'confluence';

        function changeScreenerUniverse(preset) {
            window.currentScreenerPreset = preset || 'confluence';
            const selectEl = document.getElementById('screener-universe-select');
            if (selectEl && selectEl.value !== window.currentScreenerPreset) {
                selectEl.value = window.currentScreenerPreset;
            }
            loadScreenerMatrix(true);
        }
        window.changeScreenerUniverse = changeScreenerUniverse;

        // Indikator konfirmasi partisipasi volume (soft modifier, bukan veto).
        // Ringkas: dot + rasio, supaya kolom ACTION tetap muat di dock 345px.
        function volIndicator(r) {
            const state = String((r && r.volume_state) || 'NETRAL').toUpperCase();
            if (state !== 'CONFIRMED' && state !== 'UNCONFIRMED') return '';
            const rawRatio = (r.volume_ratio_20d !== null && r.volume_ratio_20d !== undefined)
                ? r.volume_ratio_20d : r.volume_ratio;
            const ratio = (rawRatio !== null && rawRatio !== undefined) ? Number(rawRatio) : null;
            const ratioText = (ratio !== null && isFinite(ratio)) ? ratio.toFixed(2) + 'x' : '';
            const isOk = state === 'CONFIRMED';
            const dot = ''; // Swiss: status memakai marker kotak via CSS
            const color = isOk ? 'var(--success, #3fb950)' : 'var(--warning, #e3b341)';
            const delta = Number(r.volume_delta);
            const deltaText = (isFinite(delta) && delta !== 0)
                ? ' · ' + (delta > 0 ? '+' + delta : String(delta)) + ' confidence' : '';
            const tip = String(r.volume_label || (isOk ? 'Partisipasi terkonfirmasi' : 'Partisipasi belum terkonfirmasi')) + deltaText;
            return `<span class="screener-vol-badge ${isOk ? 'vol-ok' : 'vol-warn'}" title="${tip}" style="display:inline-flex; align-items:center; gap:2px; margin-left:4px; font-family:'JetBrains Mono',monospace; font-size:0.6rem; font-weight:700; color:${color};">${dot}${ratioText}</span>`;
        }

        // Urutan matriks: lonjakan volume terbesar di atas, terkecil di bawah.
        // Memakai field yang SAMA dengan volIndicator — tidak menghitung ulang.
        function matrixVolumeRatio(r) {
            // Sinkron dengan volIndicator(): baris tanpa badge tidak ikut
            // diurutkan sebagai "lonjakan" dan diletakkan di paling akhir.
            const state = String((r && r.volume_state) || 'NETRAL').toUpperCase();
            if (state !== 'CONFIRMED' && state !== 'UNCONFIRMED') return -1;
            const raw = (r && r.volume_ratio_20d !== null && r.volume_ratio_20d !== undefined)
                ? r.volume_ratio_20d
                : (r && r.volume_ratio);
            const n = Number(raw);
            return (raw !== null && raw !== undefined && isFinite(n)) ? n : -1;
        }

        // Load dynamic Screener Matrix Table with Seamless Real-Time Streaming
        async function loadScreenerMatrix(forceRefresh = false, isSilent = false) {
            const tbody = document.getElementById('screener-matrix-tbody');
            if (!tbody) return;

            const preset = window.currentScreenerPreset || 'confluence';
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
                    } else if (preset === 'confluence') {
                        emptyMsg = 'Belum ada emiten yang memenuhi kriteria Triple Confluence (Paus + Spike + Tren) saat ini.';
                    } else if (preset === 'flow_bullish') {
                        emptyMsg = 'Belum ada emiten dengan Flow Bullish Divergence (akumulasi tersembunyi: harga melemah, volume/OBV naik) saat ini.';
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

                const sortedResults = data.results.slice().sort(function (a, b) {
                    return matrixVolumeRatio(b) - matrixVolumeRatio(a);
                });
                tbody.innerHTML = sortedResults.map(r => {
                    const isUp = r.change_pct >= 0;
                    const chgSign = isUp ? '+' : '';
                    const chgClass = isUp ? 'color: var(--profit);' : 'color: var(--loss);';
                    const priceStr = r.price > 0 ? `Rp ${Math.round(r.price).toLocaleString('id-ID')}` : '-';

                    let phaseClass = 'rgba(139, 148, 158, 0.15)';
                    let phaseColor = 'var(--text-muted)';
                    const pLower = (r.phase || '').toLowerCase();
                    if (pLower.includes('gold') || pLower.includes('gap down') || pLower.includes('mega whale') || pLower.includes('confluence')) {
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
                    // 1. Gold: Triple Confluence / Gap Down Reversal / Mega Whale
                    // 2. Green: Reclaim MA21 post-wick sweep / Whale Inflow
                    // 3. Blue: Standar Pullback Sehat Terkonfirmasi (New high & Rebound)
                    // 4. White: Pantau Konfirmasi (Perlu konfirmasi lanjutan / Pindah Kantong)
                    const notch = r.notch || (
                        r.action_type === 'gold' ? 'gold' :
                        r.action_type === 'pullback' ? 'blue' :
                        r.action_type === 'buy' ? 'green' :
                        r.action_type === 'watch' ? 'white' : ''
                    );

                    const isWhaleItem = (preset === 'whale' || (r.action || '').includes('WHALE') || (r.phase || '').toLowerCase().includes('whale'));
                    const isConfluence = (preset === 'confluence' || (r.phase || '').toLowerCase().includes('confluence') || (r.action || '').includes('TRIPLE'));

                    // Swiss theme: hierarki ditandai marker 2px di CSS, bukan emoji/glow.
                    let tierClass = '';
                    if (notch === 'gold' || isConfluence) {
                        tierClass = 'is-tier-top';
                    } else if (notch === 'green') {
                        tierClass = 'is-tier-buy';
                    } else if (notch === 'blue') {
                        tierClass = 'is-tier-blue';
                    } else if (notch === 'white') {
                        tierClass = 'is-tier-watch';
                    }

                    // Clean and format action labels
                    let actText = r.action || '—';
                    if (actText === 'ACCUMULATION') actText = 'ACCUM BUY';

                    let actClass = 'screener-action-pill watch';
                    if (notch === 'gold' || r.action_type === 'gold' || actText.includes('GOLD') || actText.includes('WHALE ACCUM') || actText.includes('TRIPLE')) {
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
                        <tr class="${tierClass}" onclick="loadStockData('${r.ticker}', currentPeriod); loadBrokerSummary('${r.ticker}');" title="${r.ticker} - ${r.name || ''} (Klik untuk load)">
                            <td style="font-weight: 700;">
                                <span class="broker-badge buy">${r.ticker}</span>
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
                                ${r.cr3 != null ? r.cr3 + '%' : '—'}
                            </td>
                            <td style="text-align: center;">
                                <span class="${actClass}"><span class="act-dot"></span>${actText}</span>
                                ${volIndicator(r)}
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

        // Scheduled Intraday Auto-Refresh at 5 IDX Checkpoints: 09:30, 10:00, 11:00, 14:00, 15:30 WIB
        const CHECKPOINTS = ["09:30", "10:00", "11:00", "14:00", "15:30"];
        let _lastExecutedCheckpoint = null;
        let _checkpointCheckerTimer = null;

        function checkScreenerCheckpoint() {
            try {
                const now = new Date();
                const wibTimeStr = now.toLocaleTimeString("en-GB", { timeZone: "Asia/Jakarta", hour: '2-digit', minute: '2-digit' });
                if (CHECKPOINTS.includes(wibTimeStr) && _lastExecutedCheckpoint !== wibTimeStr) {
                    _lastExecutedCheckpoint = wibTimeStr;
                    console.log(`[Screener Matrix] Triggering scheduled checkpoint auto-refresh at ${wibTimeStr} WIB`);
                    loadScreenerMatrix(false, true);
                }
            } catch (e) {
                const now = new Date();
                const h = String(now.getHours()).padStart(2, '0');
                const m = String(now.getMinutes()).padStart(2, '0');
                const timeStr = `${h}:${m}`;
                if (CHECKPOINTS.includes(timeStr) && _lastExecutedCheckpoint !== timeStr) {
                    _lastExecutedCheckpoint = timeStr;
                    console.log(`[Screener Matrix] Triggering scheduled checkpoint auto-refresh at ${timeStr}`);
                    loadScreenerMatrix(false, true);
                }
            }
        }

        function initScreenerAutoRefresh() {
            if (_checkpointCheckerTimer) clearInterval(_checkpointCheckerTimer);
            // Check every 25 seconds against the scheduled checkpoints
            _checkpointCheckerTimer = setInterval(() => {
                checkScreenerCheckpoint();
            }, 25000);
        }
        window.initScreenerAutoRefresh = initScreenerAutoRefresh;

        // Initialize scheduled checkpoints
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
            // Retry wajib memakai emiten & TF yang sedang tampil, bukan isi input
            // (baris screener memanggil loadStockData() tanpa mengubah input).
            const t = (typeof activeSingleTicker !== 'undefined' && activeSingleTicker)
                ? activeSingleTicker
                : (tickerInput ? tickerInput.value.trim() : 'IHSG');
            if (tickerInput) tickerInput.value = t;
            loadStockData(t, currentPeriod);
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

        // Two-Stage Scalper Radar Modal Logic
        async function openScalperRadarModal() {
            const modal = document.getElementById('scalper-radar-modal');
            const backdrop = document.getElementById('scalper-radar-backdrop');
            const content = document.getElementById('scalper-radar-content');
            if (!modal || !backdrop || !content) return;

            modal.style.display = 'flex';
            backdrop.style.display = 'block';

            const selectEl = document.getElementById('screener-universe-select');
            const preset = (selectEl && selectEl.value) || window.currentScreenerPreset || 'confluence';
            window.currentScreenerPreset = preset;
            const presetLabel = (selectEl && selectEl.options && selectEl.selectedIndex >= 0 && selectEl.options[selectEl.selectedIndex]) ? selectEl.options[selectEl.selectedIndex].text : preset;

            content.innerHTML = `
                <div style="padding: 32px 16px; text-align: center; color: var(--text-muted); font-size: 0.85rem;">
                    <span class="spinner" style="display:inline-block; width:18px; height:18px; border:2px solid var(--primary, #e3b341); border-top-color:transparent; border-radius:50%; animation:spin 0.8s linear infinite; vertical-align:middle; margin-right:10px;"></span>
                    Menyaring 3 setup scalper 1-day terbaik dari kategori <b>${presetLabel}</b>...
                </div>
            `;

            try {
                const controller = new AbortController();
                const timeoutId = setTimeout(() => controller.abort(), 60000);
                const res = await fetch(`/api/screener/scalper-radar?preset=${encodeURIComponent(preset)}&refresh=true`, { signal: controller.signal });
                clearTimeout(timeoutId);
                const data = await res.json();

                if (!data.success || !data.candidates || data.candidates.length === 0) {
                    content.innerHTML = `
                        <div style="padding: 32px 16px; text-align: center; color: var(--text-muted);">
                            <div style="font-size: 2rem; margin-bottom: 8px;">🛡️</div>
                            <div style="font-size: 0.95rem; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">
                                Tidak Ada Setup Scalper di [${data.preset_label || preset}]
                            </div>
                            <div style="font-size: 0.8rem; line-height: 1.5; max-width: 480px; margin: 0 auto; color: var(--text-muted);">
                                ${data.market_summary || 'Tidak ada emiten yang lolos filter volatilitas scalper (Spread &gt;= 2.2% &amp; Volume Surge) atau seluruh emiten teridentifikasi sebagai Big Cap defensif yang terlalu kaku untuk scalping 1-day.'}
                            </div>
                        </div>
                    `;
                    return;
                }

                const f = data.funnel || {};
                let html = `
                    <div style="display: flex; justify-content: space-between; align-items: center; background: rgba(227, 179, 65, 0.08); border: 1px solid rgba(227, 179, 65, 0.25); border-radius: 8px; padding: 10px 14px; margin-bottom: 8px;">
                        <span style="font-size: 0.8rem; color: #e6edf3;">
                            Kategori: <b style="color: var(--accent, #e3b341);">${data.preset_label || preset}</b> · Ditemukan <b>${data.candidates.length} emiten</b> setup scalper terkuat
                            ${data.disqualified_big_caps ? `<span style="font-size: 0.72rem; color: var(--text-muted); margin-left: 6px;">(${data.disqualified_big_caps} Big Cap lambat dieleminasi)</span>` : ''}
                        </span>
                        <span style="font-size: 0.72rem; color: var(--text-muted); font-family: 'JetBrains Mono', monospace;">
                            ${new Date().toLocaleTimeString('id-ID')} WIB
                        </span>
                    </div>
                    <div style="font-size: 0.7rem; color: var(--text-muted); margin-bottom: 8px; font-family: 'JetBrains Mono', monospace;">
                        SETUP 1-DAY: ${(data.setup_rules || []).join(' · ')}
                        ${f.math_candidates !== undefined ? ` · Funnel: ${f.math_candidates} matematika → ${f.engine_pass || 0} lolos engine` : ''}
                        ${(data.fallback_used || data.universe_fallback) ? ' · ⚠️ Universe awal tanpa setup, fallback Scalper Momentum' : ''}
                    </div>
                    ${data.regime_warning ? `<div style="font-size: 0.74rem; color: #e3b341; background: rgba(227,179,65,0.10); border: 1px solid rgba(227,179,65,0.3); border-radius: 6px; padding: 7px 10px; margin-bottom: 8px;">${data.regime_warning}</div>` : ''}
                    ${data.churning_warning ? `<div style="font-size: 0.74rem; color: #e3b341; background: rgba(227,179,65,0.10); border: 1px solid rgba(227,179,65,0.3); border-radius: 6px; padding: 7px 10px; margin-bottom: 8px;">${data.churning_warning}</div>` : ''}
                `;

                data.candidates.forEach(c => {
                    const score = c.scalper_score || c.anomaly_score || 0;
                    const topBuyer = c.top_buyer || '-';
                    const relVol = c.rvol ? c.rvol.toFixed(1) : '-';
                    const cr3 = c.cr3 ? c.cr3.toFixed(1) : '-';
                    const asym = c.buyer_seller_ratio ? c.buyer_seller_ratio.toFixed(1) : '-';
                    const entryTrigger = c.entry_trigger || 'Haka saat volume tembus pivot';
                    const cutLoss = c.cut_loss || '-1.8% dari entry';
                    const targetQuick = c.target_quick || '+2.0% s/d +3.5%';
                    const anomalyNote = c.anomaly_note || c.setup_name || 'Scalping momentum cepat memanfaatkan dominasi serapan buyer.';
                    const setupType = c.signal_type || '-';
                    const engineVol = c.engine && c.engine.volume_ratio ? c.engine.volume_ratio.toFixed(2) : '-';

                    html += `
                        <div class="scalper-candidate-card">
                            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; flex-wrap: wrap;">
                                <div style="display: flex; align-items: center; gap: 10px;">
                                    <button onclick="closeScalperRadarModal(); loadStockData('${c.ticker}', currentPeriod); tickerInput.value='${c.ticker}';"
                                        style="font-family: 'JetBrains Mono', monospace; font-size: 1.15rem; font-weight: 800; color: var(--accent, #e3b341); background: rgba(227,179,65,0.12); border: 1px solid rgba(227,179,65,0.3); border-radius: 6px; padding: 4px 10px; cursor: pointer;"
                                        title="Buka chart ${c.ticker}">
                                        ${c.ticker} ↗
                                    </button>
                                    <div>
                                        <div style="font-size: 0.88rem; font-weight: 700; color: var(--text-main);">
                                            Rp ${c.price ? c.price.toLocaleString('id-ID') : '-'}
                                            <span style="font-size: 0.75rem; color: ${c.change_pct >= 0 ? 'var(--profit, #3fb950)' : 'var(--loss, #f85149)'}; margin-left: 4px;">
                                                (${c.change_pct >= 0 ? '+' : ''}${c.change_pct ? c.change_pct.toFixed(2) : '0.00'}%)
                                            </span>
                                        </div>
                                        <div style="font-size: 0.72rem; color: var(--text-muted);">
                                            Setup: <b style="color: #3fb950;">${setupType}</b> · Vol/MA20: <b>${engineVol}x</b> · Top Buyer: <b style="color: var(--accent, #e3b341);">${topBuyer}</b> · Surge: <b>${relVol}x</b> · CR3: <b>${cr3}%</b> · Asimetri: <b>${asym}x</b>
                                        </div>
                                    </div>
                                </div>
                                <div style="text-align: right;">
                                    <span style="display: inline-block; font-size: 0.75rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; background: rgba(63, 185, 80, 0.15); color: #3fb950; border: 1px solid rgba(63, 185, 80, 0.3); border-radius: 4px; padding: 3px 8px;">
                                        SCORE ${score}/100
                                    </span>
                                </div>
                            </div>

                            <!-- Stage 2 AI Playbook -->
                            <div style="background: rgba(0, 0, 0, 0.35); border-left: 3px solid #3fb950; border-radius: 0 6px 6px 0; padding: 8px 12px; font-size: 0.78rem; line-height: 1.45;">
                                <div style="display: flex; gap: 14px; margin-bottom: 4px; flex-wrap: wrap; font-size: 0.73rem;">
                                    <span>🎯 Entry: <b style="color: var(--accent, #e3b341);">${entryTrigger}</b></span>
                                    <span>🛡️ SL: <b style="color: var(--loss, #f85149);">${cutLoss}</b></span>
                                    <span>💰 Target: <b style="color: var(--profit, #3fb950);">${targetQuick}</b></span>
                                </div>
                                <div style="color: #c9d1d9;">
                                    💡 <b>Taktik:</b> ${anomalyNote}
                                </div>
                            </div>
                        </div>
                    `;
                });

                content.innerHTML = html;
            } catch (err) {
                console.error('Scalper radar fetch error:', err);
                const isTimeout = err.name === 'AbortError';
                content.innerHTML = `
                    <div style="padding: 28px 16px; text-align: center; color: var(--loss, #f85149); font-size: 0.85rem;">
                        <div style="font-size: 1.8rem; margin-bottom: 8px;">⚠️</div>
                        <div style="font-weight: 700; margin-bottom: 6px; color: var(--text-main);">
                            ${isTimeout ? 'Waktu Koneksi Habis (Timeout 15s)' : 'Gagal Memuat Radar Scalper'}
                        </div>
                        <div style="color: var(--text-muted); font-size: 0.78rem; margin-bottom: 14px; line-height: 1.4;">
                            ${isTimeout ? 'Server sedang memproses kuota API bursa yang padat. Silakan klik muat ulang.' : err.message}
                        </div>
                        <button onclick="openScalperRadarModal()" style="background: rgba(227, 179, 65, 0.15); border: 1px solid var(--primary, #e3b341); color: var(--primary, #e3b341); padding: 6px 14px; border-radius: 6px; font-size: 0.78rem; cursor: pointer; font-weight: 600;">
                            🔄 Coba Lagi
                        </button>
                    </div>
                `;
            }
        }
        window.openScalperRadarModal = openScalperRadarModal;

        function closeScalperRadarModal() {
            const modal = document.getElementById('scalper-radar-modal');
            const backdrop = document.getElementById('scalper-radar-backdrop');
            if (modal) modal.style.display = 'none';
            if (backdrop) backdrop.style.display = 'none';
        }
        window.closeScalperRadarModal = closeScalperRadarModal;


