import fs from 'fs';

// Regresi statis perubahan UI: telemetri always-on, chip Kalman, garis Kalman,
// deret kanonik dari /api/history, dan MULTI-TF dengan skala waktu + badge tren.
const base = '/Users/alindyasaputra/Developer/Pulse_Bot/Pulse-CLI/';
const read = (p) => fs.readFileSync(base + p, 'utf8');
const html = read('pulse/web/static/index.html');
const chart = read('pulse/web/static/js/chart.js');
const tel = read('pulse/web/static/js/arch/telemetry.js');
const mtf = read('pulse/web/static/js/arch/multitf.js');
const css = read('pulse/web/static/css/arch/overlays.css');
const controls = read('pulse/web/static/css/arch/controls.css');
const tokens = read('pulse/web/static/css/arch/tokens.css');
const server = read('pulse/web/server.py');
const styles = read('pulse/web/static/css/styles.css');
const overlayMod = read('pulse/web/static/js/plan-overlay.js');
const shellJs = read('pulse/web/static/js/arch/shell.js');
const shellCss = read('pulse/web/static/css/arch/shell.css');

let pass = 0, fail = 0;
const chk = (label, cond, extra) => {
    console.log((cond ? 'PASS' : 'FAIL') + ' | ' + label + (extra ? ' => ' + extra : ''));
    cond ? pass++ : fail++;
};

// --- 1. Telemetri selalu menyala, markup/CSS tidak berubah ---
chk('telemetri 6 kolom utuh',
    ['obv', 'vpd', 'dow', 'asing', 'smart', 'prov'].every(id => tel.includes("id: '" + id + "'")));
chk('telemetri tidak punya jalur OFF',
    !/flowEnabled|setFlowEnabled|Flow dinonaktifkan|flow-off/.test(tel));
chk('panel Flow klasik tidak punya toggle hide',
    !/indType === 'flow'/.test(chart) &&
    !/panel\.style\.display\s*=\s*activeIndicators\.flow/.test(chart));
chk('panel Flow klasik default tampil',
    /id="flow-panel" style="display:block/.test(html));
chk('CSS telemetri tidak disentuh (masih 3 kolom + breakpoint 2 kolom)',
    /grid-template-columns: repeat\(3/.test(read('pulse/web/static/css/arch/panels.css')) &&
    /max-width: 1100px/.test(read('pulse/web/static/css/arch/responsive.css')));

// --- 2. Chip Kalman menggantikan Flow ---
chk('chip Flow hilang, chip Kalman ada',
    !/id="ind-flow"/.test(html) && /id="ind-kalman"/.test(html));
chk('chip Kalman memanggil toggleIndicator(kalman)',
    /id="ind-kalman" onclick="toggleIndicator\('kalman'\)"/.test(html));
chk('activeIndicators memakai kalman, bukan flow',
    /kalman:\s*true/.test(chart) && !/flow:\s*true/.test(chart));
chk('token warna chip diganti (ungu gelap matte)',
    /--ind-kalman:\s*#8B5CF6/.test(tokens) && !/--ind-flow/.test(tokens) &&
    /#ind-kalman\s*\{[^}]*--ind-kalman/.test(controls));

// --- 3. Garis Kalman di chart harga ---
chk('kalmanSeries dibuat & diisi dari payload',
    /var kalmanSeries = null/.test(chart) && /kalmanSeries\.setData\(/.test(chart) &&
    /result\.kalman/.test(chart));
chk('garis memakai skala harga candle (tanpa priceScaleId)',
    /title: 'KLM'/.test(chart) && /kalmanOpt = \{[^}]*lastValueVisible: false/.test(chart) &&
    !/kalmanOpt = \{[^}]*priceScaleId/.test(chart));

// --- 4. Deret kanonik dari backend ---
chk('server memakai KalmanFilter1D kanonik',
    /from pulse\.core\.analysis\.kalman import KalmanFilter1D/.test(server) &&
    /KalmanFilter1D\(\)\.filter/.test(server));
chk('payload /api/history menyertakan kalman',
    /"kalman": _kalman_series_from_data\(data_list\)/.test(server));
chk('payload cache lama self-heal',
    /_ensure_payload_kalman/.test(server) &&
    /_ensure_payload_kalman\(dict\(entry\["payload"\]\)\)/.test(server));

// --- 5. MULTI-TF: garis, waktu, tren ---
chk('MULTI-TF mengonsumsi kalman dari payload',
    /j\.kalman/.test(mtf) && /res\.kalman/.test(mtf));
chk('MULTI-TF punya sumbu waktu & badge tren',
    /arch-mtf-axis/.test(mtf) && /fmtStamp\(/.test(mtf) &&
    /BULLISH/.test(mtf) && /BEARISH/.test(mtf) &&
    /arch-mtf-axis/.test(css) && /arch-mtf-trend/.test(css));
chk('cache-busting diperbarui',
    /chart\.js\?v=20261123_swiss_scale_v1/.test(html) &&
    /telemetry\.js\?v=20261119_kalman_v1/.test(html) &&
    /multitf\.js\?v=20261119_kalman_v3/.test(html));
chk('garis Kalman ungu gelap & BB1 putus-putus + zona',
    /color: '#8B5CF6'/.test(chart) && /stroke="#8B5CF6"/.test(mtf) &&
    /bb1ZoneUpperSeries/.test(chart) && /invertFilledArea/.test(chart) &&
    /lineStyle: bb1Dash/.test(chart));

// --- 6. Perbaikan UI putaran terakhir ---
chk('warna EMA21/EMA50 ditukar',
    /ema21Opt = \{ color: '#38bdf8'/.test(chart) &&
    /ema50Opt = \{ color: '#f0883e'/.test(chart) &&
    /--ind-ema:\s*#38bdf8/.test(tokens));
chk('legend price scale Swiss: font mono 9px + title pendek + RSI bulat',
    /fontSize: SWISS_AXIS_FONT_SIZE/.test(chart) &&
    /SWISS_AXIS_FONT_FAMILY = "'JetBrains Mono'/.test(chart) &&
    /title: 'E21'/.test(chart) && /title: 'VAVG20'/.test(chart) &&
    /title: '80'/.test(chart) && !/title: '80 \(OB\)'/.test(chart) &&
    /precision: 0, minMove: 1/.test(chart));
chk('HUD LEVELS OFF menyusut (ledger sembunyi, foot tetap)',
    /classList\.toggle\('is-levels-off'/.test(overlayMod) &&
    /\.chart-trade-hud\.is-levels-off \.hud-rows\s*\{[^}]*display:\s*none/.test(styles) &&
    /\.chart-trade-hud\.is-levels-off \.hud-foot\s*\{/.test(styles));
chk('tombol SCREENER menggantikan CARI EMITEN',
    /id="arch-screener-btn"/.test(shellJs) && !/arch-ticker-btn/.test(shellJs));
chk('dock satu slot aktif (decision ↔ screener), chart tidak berpindah',
    /id="arch-decision-slot"/.test(shellJs) && /id="arch-screener-slot"/.test(shellJs) &&
    /\.arch-dock\.is-screener \.arch-dock-decision\s*\{\s*display:\s*none/.test(shellCss) &&
    !/arch-view-screener/.test(shellJs) && !/data-arch-view="screener"/.test(shellJs));
chk('screener compact di dock sempit (4 kolom, dock tidak melebar)',
    /#arch-screener-slot \.screener-matrix-table col:nth-child\(4\)/.test(css) &&
    /col:nth-child\(6\) \{ width: 30% !important/.test(css) &&
    /min-height: 0 !important/.test(css) && !/clamp\(380px/.test(shellCss));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
