// Pulse Command Palette Data & Interaction Module
// Modular Dynamic Rendering without HTML Bloat

const PULSE_COMMANDS = [
    {
        id: 'cmd-sleeper',
        icon: '⚡',
        title: '🎯 Sleeper Freq Anomaly Screener (Confidence > 60%)',
        syntax: '/sleeper',
        desc: 'Saring emiten sepi/unwatched yang mengalami lonjakan frekuensi & order splitting institusi tepat saat harga masih diam.',
        category: 'screener dow',
        featured: true,
        autoRun: true
    },
    // Dow Theory
    {
        id: 'cmd-dow-trending',
        icon: '🔥',
        title: 'Scan Trending Stockbit / Live Market',
        syntax: '/dow scan trending',
        desc: 'Petakan saham paling ramai ditransaksikan & trending di Stockbit/Bursa ke 4 fase Dow.',
        category: 'dow',
        autoRun: true
    },
    {
        id: 'cmd-dow-anomali-val',
        icon: '💥',
        title: 'Scan Anomali Value vs 20-Day',
        syntax: '/dow scan anomali_val',
        desc: 'Saring emiten yang nilai transaksinya melonjak abnormal terhadap rata-rata 20 hari.',
        category: 'dow',
        autoRun: true
    },
    {
        id: 'cmd-dow-anomali-freq',
        icon: '⚡',
        title: 'Scan Anomali Frekuensi vs 20-Day',
        syntax: '/dow scan anomali_freq',
        desc: 'Deteksi akumulasi terselubung via lonjakan frekuensi transaksi agresif.',
        category: 'dow',
        autoRun: true
    },
    {
        id: 'cmd-dow-gems',
        icon: '💎',
        title: 'Screener Saham Akumulasi Senyap',
        syntax: '/dow scan gems',
        desc: 'Temukan saham hidden gems yang diam-diam diakumulasi di rentang support kritis.',
        category: 'dow',
        autoRun: true
    },
    {
        id: 'cmd-dow-lq45',
        icon: '🏆',
        title: 'Pemetaan 45 Saham LQ45 ke Siklus Dow',
        syntax: '/dow scan lq45',
        desc: 'Screening komprehensif seluruh anggota indeks LQ45 ke 4 kuadran fase pasar.',
        category: 'dow',
        autoRun: true
    },
    {
        id: 'cmd-dow-idx80',
        icon: '🌐',
        title: 'Pemetaan 80 Saham Terbesar IDX80',
        syntax: '/dow scan idx80',
        desc: 'Penyaringan menyeluruh pada 80 saham paling likuid di Bursa Efek Indonesia.',
        category: 'dow',
        autoRun: true
    },
    {
        id: 'cmd-dow-single',
        icon: '🟡',
        title: 'Diagnosis 4 Fase Siklus Dow Spesifik',
        syntax: '/dow <TICKER>',
        desc: 'Evaluasi mendalam status fase pasar emiten (Akumulasi, Markup, Distribusi, Markdown).',
        category: 'dow',
        autoRun: false,
        placeholder: '/dow '
    },
    // Bandar & Flow
    {
        id: 'cmd-bandar-top-flow',
        icon: '🌊',
        title: 'Scan Saham Top Net Foreign Flow',
        syntax: '/bandar scan top_flow',
        desc: 'Daftar emiten dengan net foreign inflow terbesar hari ini.',
        category: 'bandar',
        autoRun: true
    },
    {
        id: 'cmd-bandar-top-accum',
        icon: '🏦',
        title: 'Scan Akumulasi Bandar Terbesar',
        syntax: '/bandar scan top_accum',
        desc: 'Peringkat saham dengan rasio net volume beli broker institusi terpadat.',
        category: 'bandar',
        autoRun: true
    },
    {
        id: 'cmd-bandar-cr3',
        icon: '🎯',
        title: 'Scan Konsentrasi Bandar Tinggi (CR3 > 60%)',
        syntax: '/bandar scan cr3_high',
        desc: 'Cari saham yang pergerakannya dikendalikan oleh 3 broker dominan.',
        category: 'bandar',
        autoRun: true
    },
    {
        id: 'cmd-bandar-shift',
        icon: '🔄',
        title: 'Deteksi Perubahan Aliran Dana Asing',
        syntax: '/bandar scan foreign_shift',
        desc: 'Identifikasi saham yang mengalami pembalikan arah flow dari outflow ke inflow.',
        category: 'bandar',
        autoRun: true
    },
    {
        id: 'cmd-bandar-single',
        icon: '💼',
        title: 'Broker Summary & Deteksi Partisipasi',
        syntax: '/bandar <TICKER>',
        desc: 'Bedah mendalam broker buyers vs sellers, harga rata-rata bandar, dan foreign ratio.',
        category: 'bandar',
        autoRun: false,
        placeholder: '/bandar '
    },
    // Screener
    {
        id: 'cmd-scan-lq45',
        icon: '📈',
        title: 'Overall FIOS Screener (LQ45)',
        syntax: '/scan lq45',
        desc: 'Funnel 5-tahap penyaringan saham terbaik dengan Risk:Reward minimal 1:2.0.',
        category: 'screener',
        autoRun: true
    },
    {
        id: 'cmd-scan-idx80',
        icon: '🧭',
        title: 'Overall FIOS Screener (IDX80)',
        syntax: '/scan idx80',
        desc: 'Penyaringan 80 saham teratas untuk mencari kandidat setup swing trade berkualitas.',
        category: 'screener',
        autoRun: true
    },
    {
        id: 'cmd-scan-fios',
        icon: '⚡',
        title: 'FIOS Pre-Markup Detection',
        syntax: '/fios <TICKER>',
        desc: 'Evaluasi skor SAPTA dan deteksi kompresi pegas sebelum ledakan harga.',
        category: 'screener',
        autoRun: false,
        placeholder: '/fios '
    },
    // Technical & Trading Plan
    {
        id: 'cmd-teknikal-single',
        icon: '📐',
        title: 'Teknikal & Trading Plan Realistis',
        syntax: '/teknikal <TICKER>',
        desc: 'Analisis indikator tren, RSI, MACD, support/resist, dan level SL/TP1/TP2 terukur.',
        category: 'technical',
        autoRun: false,
        placeholder: '/teknikal '
    },
    {
        id: 'cmd-tahp-single',
        icon: '📱',
        title: 'Mobile Ultra-Concise Trading Plan',
        syntax: '/tahp <TICKER>',
        desc: 'Format ultra-ringkas (max 10 baris) khusus layar HP dengan 3-dot signal & broker flow.',
        category: 'technical',
        autoRun: false,
        placeholder: '/tahp '
    },
    {
        id: 'cmd-plan-single',
        icon: '⚖️',
        title: 'Kalkulator Trading Plan & Ukuran Lot',
        syntax: '/plan <TICKER> [modal]',
        desc: 'Hitung otomatis batasan risiko akun, rasio Risk:Reward, dan alokasi modal maksimal.',
        category: 'technical',
        autoRun: false,
        placeholder: '/plan '
    },
    // Market & Macro
    {
        id: 'cmd-market-overview',
        icon: '🌅',
        title: 'FIOS Morning Brew (Standard)',
        syntax: '/overview',
        desc: 'Ringkasan pagi IHSG, Rupiah, Komoditas, dan katalis harian (maksimal 20 baris).',
        category: 'market',
        autoRun: true
    },
    {
        id: 'cmd-market-ovhp',
        icon: '☕',
        title: 'Ultra-Short Morning Brief (HP)',
        syntax: '/ovhp',
        desc: 'Kopi pagi kilat (maksimal 10 baris / 500 karakter) untuk membaca sentimen dalam 30 detik.',
        category: 'market',
        autoRun: true
    },
    {
        id: 'cmd-market-ihsg',
        icon: '📊',
        title: 'Status Indeks IHSG',
        syntax: '/ihsg',
        desc: 'Kondisi terkini pergerakan Indeks Harga Saham Gabungan dan pasar global.',
        category: 'market',
        autoRun: true
    },
    // Utility
    {
        id: 'cmd-util-clear',
        icon: '🧹',
        title: 'Bersihkan Riwayat Chat',
        syntax: '/clear',
        desc: 'Hapus pesan percakapan di kontainer chat bot untuk memulai sesi baru yang bersih.',
        category: 'util',
        autoRun: true
    }
];

let currentCommandCategory = 'all';
let currentCommandSearch = '';

function renderCommandList() {
    const listEl = document.getElementById('cmd-list');
    if (!listEl) return;

    const query = currentCommandSearch.toLowerCase().trim();

    const filtered = PULSE_COMMANDS.filter(cmd => {
        const matchesCat = currentCommandCategory === 'all' || cmd.category.includes(currentCommandCategory);
        const matchesQuery = !query || 
            cmd.title.toLowerCase().includes(query) || 
            cmd.syntax.toLowerCase().includes(query) || 
            cmd.desc.toLowerCase().includes(query);
        return matchesCat && matchesQuery;
    });

    if (filtered.length === 0) {
        listEl.innerHTML = `
            <div style="padding: 30px; text-align: center; color: var(--text-muted); font-size: 0.9rem;">
                Tidak ada perintah yang sesuai dengan kata kunci "${escapeHtml(currentCommandSearch)}"
            </div>
        `;
        return;
    }

    listEl.innerHTML = filtered.map(cmd => {
        const isFeatured = cmd.featured ? 'featured' : '';
        const actionLabel = cmd.autoRun ? 'Jalankan ⚡' : 'Ketik ✍️';
        const targetText = cmd.autoRun ? cmd.syntax : (cmd.placeholder || cmd.syntax);

        return `
            <div class="cmd-card ${isFeatured}" data-cat="${cmd.category}" onclick="handleCommandCardClick('${escapeAttr(targetText)}', ${cmd.autoRun})">
                <div class="cmd-card-left">
                    <span class="cmd-card-icon">${cmd.icon}</span>
                    <div class="cmd-card-info">
                        <div class="cmd-card-title">
                            <span>${escapeHtml(cmd.title)}</span>
                            <span class="cmd-syntax-badge">${escapeHtml(cmd.syntax)}</span>
                        </div>
                        <div class="cmd-card-desc">${escapeHtml(cmd.desc)}</div>
                    </div>
                </div>
                <div class="cmd-card-action">
                    <span class="cmd-use-btn">${actionLabel}</span>
                </div>
            </div>
        `;
    }).join('');
}

function handleCommandCardClick(syntax, autoRun) {
    toggleCommandPalette(false);
    insertCommandText(syntax, autoRun);
}

function filterCommands(val) {
    currentCommandSearch = val || '';
    renderCommandList();
}

function filterCommandCategory(cat, btnEl) {
    currentCommandCategory = cat;
    document.querySelectorAll('.cmd-cat-btn').forEach(b => b.classList.remove('active'));
    if (btnEl) btnEl.classList.add('active');
    renderCommandList();
}

function toggleCommandPalette(show) {
    const backdrop = document.getElementById('cmd-backdrop');
    const modal = document.getElementById('cmd-palette-modal');
    if (!modal) return;

    if (show === undefined) {
        show = !(modal.classList.contains('active') || modal.style.display === 'flex');
    }

    if (show) {
        if (backdrop) {
            backdrop.classList.add('active');
            backdrop.style.display = 'block';
        }
        modal.classList.add('active');
        modal.style.display = 'flex';
        const inp = document.getElementById('cmd-search-input');
        if (inp) {
            inp.value = '';
            currentCommandSearch = '';
            setTimeout(() => inp.focus(), 50);
        }
        renderCommandList();
    } else {
        if (backdrop) {
            backdrop.classList.remove('active');
            backdrop.style.display = 'none';
        }
        modal.classList.remove('active');
        modal.style.display = 'none';
    }
}

window.toggleCommandPalette = toggleCommandPalette;
window.filterCommandCategory = filterCommandCategory;
window.filterCommands = filterCommands;
window.insertCommandText = insertCommandText;

function insertCommandText(text, autoRun = false) {
    const botInput = document.getElementById('bot-input');
    if (!botInput) return;

    botInput.value = text;
    botInput.focus();

    if (autoRun) {
        if (typeof sendBotMessage === 'function') {
            sendBotMessage(text);
        }
    }
}

// Global Keyboard Shortcut: ⌘K or Ctrl+K and Esc
window.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        const modal = document.getElementById('cmd-palette-modal');
        const isVisible = modal && modal.style.display === 'flex';
        toggleCommandPalette(!isVisible);
    } else if (e.key === 'Escape') {
        const modal = document.getElementById('cmd-palette-modal');
        if (modal && modal.style.display === 'flex') {
            toggleCommandPalette(false);
        }
    }
});

// Helper XSS Escapes
function escapeHtml(s) {
    return String(s || '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}
function escapeAttr(s) {
    return escapeHtml(s).replaceAll("'", '&#39;');
}

// Render on load
window.addEventListener('load', () => {
    renderCommandList();
});
