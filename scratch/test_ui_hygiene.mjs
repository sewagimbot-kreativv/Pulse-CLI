import fs from 'fs';

// Verifikasi UI hygiene: tidak ada tumpang tindih posisi & class style lengkap.
const html = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/index.html', 'utf8');
const css = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/css/styles.css', 'utf8');
const chart = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/js/chart.js', 'utf8');
const overlay = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/js/plan-overlay.js', 'utf8');
const markers = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/js/chart-markers.js', 'utf8');

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

// --- 1. Anti tumpang tindih: badge tidak lagi position:absolute sendiri ---
const squeezeBlock = /\.chart-squeeze-badge\s*\{[^}]*\}/s.exec(css);
chk('squeeze badge TIDAK pakai position:absolute', squeezeBlock && !/position:\s*absolute/.test(squeezeBlock[0]));
const journalBlock = /\.chart-journal-badge\s*\{[^}]*\}/s.exec(css);
chk('journal badge TIDAK pakai position:absolute', journalBlock && !/position:\s*absolute/.test(journalBlock[0]));

// --- 2. Rail bersama ada & dipakai ---
chk('CSS .chart-status-rail didefinisikan', css.includes('.chart-status-rail'));
chk('chart.js punya ensureStatusRail()', chart.includes('function ensureStatusRail'));
chk('markers.js pakai ensureStatusRail()', markers.includes('ensureStatusRail()'));

// --- 3. HUD "Duo-Zone Card": struktur lengkap ---
chk('HUD punya zona verdict', overlay.includes('hud-zone-verdict'));
chk('HUD punya zona levels', overlay.includes('hud-zone-levels'));
chk('HUD punya confidence bar', overlay.includes('hud-conf-bar') && overlay.includes('hud-conf-fill'));
chk('HUD punya baris ledger (.hud-row)', overlay.includes('hud-row'));
chk('CSS .hud-zone-verdict lebar tetap (124px)', /\.hud-zone-verdict\s*\{[^}]*width:\s*124px/s.test(css));
chk('CSS .hud-zone-levels punya border-left pemisah', /\.hud-zone-levels\s*\{[^}]*border-left:\s*1px solid/s.test(css));
chk('CSS .hud-row pakai grid 3 kolom', /\.hud-row\s*\{[^}]*grid-template-columns:\s*42px 1fr auto/s.test(css));
chk('CSS .hud-foot pakai <em> (bukan <b>)', /\.hud-foot em\s*\{/s.test(css));

// --- 3b. Palet memakai TOKEN TEMA (bukan hex GitHub) ---
chk('tone-buy pakai --accent-green token', /\.chart-trade-hud\.tone-buy\s+\.hud-zone-verdict\s*\{[^}]*--accent-green/s.test(css));
chk('tone-danger pakai --loss token', /\.chart-trade-hud\.tone-danger\s+\.hud-zone-verdict\s*\{[^}]*--loss/s.test(css));
chk('tone-wait pakai --warning token', /\.chart-trade-hud\.tone-wait\s+\.hud-zone-verdict\s*\{[^}]*--warning/s.test(css));
chk('entry pakai --accent token', css.includes('.hud-row.entry .hud-row-v { color: var(--accent,'));
chk('SL pakai --loss token', /\.hud-row\.sl\s+\.hud-row-p\s*\{\s*color:\s*var\(--loss/s.test(css));
chk('TP pakai --accent-green token', /\.hud-row\.tp\s+\.hud-row-p\s*\{\s*color:\s*var\(--accent-green/s.test(css));
chk('HUD bg pakai --bg-card token', /\.chart-trade-hud\s*\{[^}]*background:\s*var\(--bg-card/s.test(css));
chk('HUD border pakai --border-color token', /\.chart-trade-hud\s*\{[^}]*border:\s*1px solid var\(--border-color/s.test(css));
chk('HUD shadow pakai --card-shadow token', /\.chart-trade-hud\s*\{[^}]*box-shadow:\s*var\(--card-shadow/s.test(css));
chk('warna GitHub lama (#3fb950/#f85149/#e3b341) hilang dari blok HUD', (() => {
    const block = /\.chart-trade-hud[\s\S]*?tone-wait \.hud-zone-verdict\s*\{[\s\S]*?\n        \}/.exec(css);
    return block && !/#3fb950|#f85149|#e3b341/.test(block[0]);
})());

// --- 4. Selector lama sudah dibuang ---
chk('CSS tidak lagi punya .chart-hud-meta', !css.includes('.chart-hud-meta'));
chk('CSS tidak lagi punya .chart-hud-action', !css.includes('.chart-hud-action'));
chk('CSS tidak lagi punya .chart-hud-risk', !css.includes('.chart-hud-risk'));
chk('CSS tidak lagi punya .hud-cell (grid lama)', !css.includes('.hud-cell'));
chk('CSS tidak lagi punya .hud-levels (grid lama)', !css.includes('.hud-levels'));

// --- 5. Label kanan chart dikurangi (TP tanpa axis label) ---
chk('TP1/TP2 digambar tanpa label kanan', overlay.includes("addLine(tp2, 'rgba(63, 185, 80, 0.55)', 'TP2', true, false)") && overlay.includes("addLine(tp1, 'rgba(63, 185, 80, 0.75)', 'TP1', true, false)"));
chk('ENTRY & SL tetap punya label kanan', overlay.includes("addLine(entry, '#e3b341', 'ENTRY', false, true)") && overlay.includes("addLine(sl, '#f85149', 'SL', true, true)"));
// Scope-kan pemeriksaan ke dalam renderKalmanCorridor saja.
const kalmanFn = /function renderKalmanCorridor\(kalman\)\s*\{[\s\S]*?\n        \}/.exec(overlay);
chk('Kalman corridor tanpa label kanan', kalmanFn && kalmanFn[0].includes('axisLabelVisible: false') && !kalmanFn[0].includes("'Fair Value'"));
chk('corridor tidak punya dead var (fair/styleDashed/styleSolid)', kalmanFn && !/const fair =/.test(kalmanFn[0]) && !/const styleDashed/.test(kalmanFn[0]) && !/const styleSolid/.test(kalmanFn[0]));

// --- 6. Header chart: legend di baris terpisah ---
chk('HTML pakai .chart-identity', html.includes('chart-identity'));
chk('HTML legend punya .legend-caption', html.includes('legend-caption'));
chk('legend TIDAK lagi inline style margin-left:auto', !/legend-indicator"[^>]*margin-left:\s*auto/.test(html));
chk('HTML tidak lagi pakai .chart-info', !html.includes('class="chart-info"'));
chk('HTML tidak lagi pakai .chart-ticker-name', !html.includes('chart-ticker-name'));

// --- 7. Legend chip punya affordance ---
chk('CSS .legend-item punya border', /\.legend-item\s*\{[^}]*border:\s*1px solid/s.test(css));
chk('CSS .legend-item punya hover state', css.includes('.legend-item:hover'));
chk('CSS .legend-caption didefinisikan', css.includes('.legend-caption'));

// --- 8. Responsif: di breakpoint sempit, HUD jadi kolom (verdict di atas) ---
chk('breakpoint sempit: HUD jadi kolom', /@media \(max-width: 650px\)[\s\S]*\.chart-trade-hud\s*\{[^}]*flex-direction:\s*column/.test(css));
chk('breakpoint sempit: zona verdict jadi baris horizontal', /@media \(max-width: 650px\)[\s\S]*\.hud-zone-verdict\s*\{[^}]*flex-direction:\s*row/.test(css));
chk('breakpoint sempit: zona verdict lebar auto', /@media \(max-width: 650px\)[\s\S]*\.hud-zone-verdict\s*\{[^}]*width:\s*auto/.test(css));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
