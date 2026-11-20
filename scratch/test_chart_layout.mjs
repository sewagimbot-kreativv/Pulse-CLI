import fs from 'fs';

// Uji layout header & kontrol chart: identitas emiten+sektor, kolom rapi, skala font.
const html = fs.readFileSync('./pulse/web/static/index.html', 'utf8');
const chartSrc = fs.readFileSync('./pulse/web/static/js/chart.js', 'utf8');
const css = fs.readFileSync('./pulse/web/static/css/styles.css', 'utf8');
const orch = fs.readFileSync('./pulse/core/orchestrator.py', 'utf8');

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

// --- 1. Identitas header: nama emiten + sektor ---
chk('HTML tidak lagi memuat "IDX Equities"', !html.includes('IDX Equities'));
chk('chart.js tidak lagi memuat "IDX Equities"', !chartSrc.includes('IDX Equities'));
chk('HTML #name-display default "Memuat profil"', /id="name-display">Memuat profil/.test(html));
chk('HTML punya #sector-display', html.includes('id="sector-display"'));
chk('HTML punya .chart-title-meta', html.includes('chart-title-meta'));
chk('chart.js punya renderChartIdentity()', chartSrc.includes('function renderChartIdentity'));
chk('chart.js punya bindChartIdentity()', chartSrc.includes('function bindChartIdentity'));
chk('identitas pakai getOrchestratorData (nol fetch baru)',
    /function bindChartIdentity[\s\S]*?getOrchestratorData\(t\)/.test(chartSrc));
chk('guard anti-race identityToken', chartSrc.includes('identityToken'));
chk('label indeks tetap ada', chartSrc.includes("IHSG: 'IDX Composite Index'") && chartSrc.includes("LQ45: 'IDX LQ45 Index'"));
chk('chip sektor diberi prefix "Sektor "', chartSrc.includes('Sektor ${finalSector}'));
chk('tidak ada teks sektor karangan', !chartSrc.includes('Sektor tidak tersedia'));

// --- 2. Backend payload (tanpa I/O baru) ---
chk('orchestrator ekspos sector', /"sector": stock\.sector,/.test(orch));
chk('orchestrator ekspos industry', /"industry": stock\.industry,/.test(orch));

// --- 3. Struktur kontrol & kolom ---
chk('wrapper .legend-indicator.chart-controls', /class="legend-indicator chart-controls"/.test(html));
chk('label kolom "Tampilan"', html.includes('chart-controls-label">Tampilan'));
chk('label kolom "Indikator"', html.includes('chart-controls-label">Indikator'));
chk('label pill kedua = "Sumber"', html.includes('<span class="chart-switch-label">Sumber</span>'));
chk('tidak ada pill berlabel "Indikator" lagi', !html.includes('<span class="chart-switch-label">Indikator</span>'));
chk('baris indikator memakai --indicators', html.includes('chart-controls-row--indicators'));
chk('7 chip indikator utuh (Flow diganti Kalman)', ['ind-ema', 'ind-bb1', 'ind-bb2', 'ind-rsi', 'ind-obv', 'ind-kalman', 'ind-vpd'].every(id => html.includes('id="' + id + '"')) && !html.includes('id="ind-flow"'));
chk('inline opacity:0.4 dihapus dari chip', !/legend-item"[^>]*style="opacity:\s*0\.4/.test(html));
chk('chart.js pakai class is-off', chartSrc.includes("classList.toggle('is-off'") && !chartSrc.includes('el.style.opacity'));
chk('4 tombol mode utuh', ['chart-mode-candle', 'chart-mode-ha', 'indicator-source-actual', 'indicator-source-ha'].every(id => html.includes('id="' + id + '"')));
const tfButtons = (html.match(/<button[^>]*class="[^"]*\btf-btn\b/g) || []).length;
chk('tf-btn tetap 9 tombol', tfButtons === 9, tfButtons);

// --- 4. CSS layout & skala font ---
chk('CSS .legend-indicator.chart-controls grid', /\.legend-indicator\.chart-controls\s*\{[^}]*display:\s*grid/s.test(css));
chk('CSS grid 2 kolom (74px + 1fr)', /\.legend-indicator\.chart-controls\s*\{[^}]*grid-template-columns:\s*74px minmax\(0,\s*1fr\)/s.test(css));
chk('CSS .chart-controls-row', css.includes('.chart-controls-row {'));
chk('CSS baris indikator auto-fit', /\.chart-controls-row--indicators\s*\{[^}]*grid-template-columns:\s*repeat\(auto-fit/s.test(css));
chk('CSS .chart-title-meta', css.includes('.chart-title-meta {'));
chk('CSS .chart-title-sector', css.includes('.chart-title-sector {'));
chk('CSS .legend-item.is-off', css.includes('.legend-item.is-off {'));
chk('CSS symbol 1.4rem', /\.chart-title-symbol\s*\{[^}]*font-size:\s*1\.4rem/s.test(css));
chk('CSS harga 1.4rem', /\.current-price\s*\{[^}]*font-size:\s*1\.4rem/s.test(css));
chk('CSS nama 0.72rem', /\.chart-title-fullname\s*\{[^}]*font-size:\s*0\.72rem/s.test(css));
chk('CSS sektor 0.62rem', /\.chart-title-sector\s*\{[^}]*font-size:\s*0\.62rem/s.test(css));
chk('CSS chip 0.70rem', /\.legend-item\s*\{[^}]*font-size:\s*0\.70rem/s.test(css));
chk('CSS price-change 0.76rem', /\.price-change\s*\{[^}]*font-size:\s*0\.76rem/s.test(css));
chk('CSS label pill 0.62rem', /\.chart-mode-switch \.chart-switch-label\s*\{[^}]*font-size:\s*0\.62rem/s.test(css));
chk('CSS tombol pill 0.70rem + min-height 26px', /\.chart-mode-btn\s*\{[^}]*font-size:\s*0\.70rem[^}]*min-height:\s*26px/s.test(css));
chk('mobile: label kolom 1 kolom', /@media \(max-width: 650px\)[\s\S]*?\.legend-indicator\.chart-controls\s*\{[^}]*grid-template-columns:\s*1fr/s.test(css));
chk('mobile: chip min-height 36px', /@media \(max-width: 650px\)[\s\S]*?\.legend-item\s*\{[^}]*min-height:\s*36px/s.test(css));
chk('regresi: .chart-mode-switch & .chart-mode-badge tetap ada', css.includes('.chart-mode-switch {') && css.includes('.chart-mode-badge {'));

// --- 5. Kontrak lama tetap ---
chk('legend-caption & legend-candle-swatch tetap ada', html.includes('legend-caption') && html.includes('legend-candle-swatch'));
chk('chart-identity tetap ada', html.includes('chart-identity'));
chk('CSS .legend-item border+hover tetap ada', /\.legend-item\s*\{[^}]*border:\s*1px solid/s.test(css) && css.includes('.legend-item:hover'));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
