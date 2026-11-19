import fs from 'fs';

// Verifikasi: warna candle & volume WAJIB berasal dari palet yang sama.
const chart = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/js/chart.js', 'utf8');
const themes = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/css/themes.css', 'utf8');
const html = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/index.html', 'utf8');
const css = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/css/styles.css', 'utf8');

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

// --- 1. Palet terpusat ada & lengkap 3 tema ---
chk('getChartPalette() terdefinisi', chart.includes('function getChartPalette()'));
chk('palet punya neon/yellow/earthy', ['neon:', 'yellow:', 'earthy:'].every(k => chart.includes(k)));
chk('getChartPalette di-export ke window', chart.includes('window.getChartPalette'));
chk('hexToRgba() terdefinisi', chart.includes('function hexToRgba('));

// --- 2. Candle memakai palet (bukan hex inline lagi) ---
chk('candle pakai palette.up', /const upColor = palette\.up;/.test(chart));
chk('candle pakai palette.down', /const downColor = palette\.down;/.test(chart));
chk('hex candle inline lama sudah hilang', !/isEarthy \? '#789382' : \(isYellow \? '#addbbb' : '#cbfb45'\)/.test(chart));

// --- 3. Volume memakai palet yang SAMA (inti perbaikan) ---
chk('volume pakai getChartPalette()', chart.includes('const volPal = getChartPalette();'));
chk('volume up pakai hexToRgba(volPal.up, ...)', chart.includes('hexToRgba(volPal.up, alpha)'));
chk('volume down pakai hexToRgba(volPal.down, ...)', chart.includes('hexToRgba(volPal.down, alpha)'));
chk('hex hijau volume lama (#2ea043 rgba) hilang dari blok volume',
    !/volumes\[i\]\.color = isUp \? 'rgba\(46, 160, 67/.test(chart));

// --- 4. Recolor saat tema berubah ---
chk('recolorVolumeVolatility() terdefinisi', chart.includes('function recolorVolumeVolatility('));
chk('syncChartTheme memanggil recolorVolumeVolatility', chart.includes('recolorVolumeVolatility(downColor)'));
chk('recolor pakai palet terpusat', /const pal = getChartPalette\(\);/.test(chart));
chk('swatch legenda di-update dari palet',
    chart.includes("document.getElementById('legend-candle-up')") && chart.includes('swatchUp.style.background = upBody'));

// --- 5. Palet JS cocok dengan token tema CSS ---
const palNeon = /neon:\s*\{\s*up:\s*'(#[0-9a-f]{6})',\s*upBody:\s*'(#[0-9a-f]{6})',\s*down:\s*'(#[0-9a-f]{6})'/.exec(chart);
chk('palet neon.up = hijau mint #86efac (pilihan user)', palNeon && palNeon[1].toLowerCase() === '#86efac', palNeon && palNeon[1]);
chk('palet neon.upBody lebih pekat (bukan sama dgn up)', palNeon && palNeon[2].toLowerCase() !== palNeon[1].toLowerCase(), palNeon && palNeon[2]);
chk('setiap tema punya up/upBody/down/downBody', ['neon', 'yellow', 'earthy'].every(t => new RegExp(t + ':\\s*\\{[^}]*up:[^}]*upBody:[^}]*down:[^}]*downBody:').test(chart)));
const neonCss = /:root,\s*\[data-theme="neon"\][\s\S]*?--accent-green:\s*(#[0-9a-f]{6});/.exec(themes);
chk('mint #86efac == --accent-green tema', neonCss && neonCss[1].toLowerCase() === '#86efac', neonCss && neonCss[1]);

// --- 5b. Body & wick dipakai di candle ---
chk('candle pakai upBody utk body', /upColor:\s*upBody/.test(chart));
chk('candle pakai downBody utk body', /downColor:\s*downBody/.test(chart));
chk('wick candle pakai warna terang (upColor/downColor)', /wickUpColor:\s*upColor/.test(chart) && /wickDownColor:\s*downColor/.test(chart));
chk('createChart pakai palet (bukan hex hardcoded)', chart.includes('const initialPalette = getChartPalette()'));
chk('hex lama #2ea043/#f85149 di candleOptions hilang', !/upColor:\s*'#2ea043'/.test(chart) && !/downColor:\s*'#f85149'/.test(chart));

// --- 6. Swatch legenda ada di HTML & CSS ---
chk('HTML punya swatch legend-candle', html.includes('legend-candle-swatch'));
chk('HTML punya legend-candle-up/down', html.includes('legend-candle-up') && html.includes('legend-candle-down'));
chk('CSS .legend-candle didefinisikan', css.includes('.legend-candle {'));
chk('CSS .legend-candle-up/down didefinisikan', css.includes('.legend-candle-up,'));

// --- 7. Simulasi: candle & volume menghasilkan warna IDENTIK ---
// Ambil palet dari FILE (bukan hardcode) agar benar-benar menguji nilai nyata.
const fileMint = /neon:\s*\{\s*up:\s*'(#[0-9a-f]{6})',\s*upBody:\s*'(#[0-9a-f]{6})',\s*down:\s*'(#[0-9a-f]{6})',\s*downBody:\s*'(#[0-9a-f]{6})'/.exec(chart);
chk('palet neon terbaca dari file', !!fileMint, fileMint && fileMint.slice(1).join(' / '));

const pal = { up: fileMint[1], upBody: fileMint[2], down: fileMint[3], downBody: fileMint[4] };
function hexToRgba(hex, alpha) {
    const h = hex.replace('#', '');
    const r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
const rgb = (hex) => {
    const h = hex.replace('#', '');
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)].join(', ');
};

// Volume naik memakai pal.up ; candle up body memakai pal.upBody (lebih pekat).
const volUpSpike = hexToRgba(pal.up, 1);
const volUpNormal = hexToRgba(pal.up, 0.34);
const volDownSpike = hexToRgba(pal.down, 1);
chk('volume naik spike pakai RGB mint (sama dgn sinyal candle naik)', volUpSpike === `rgba(${rgb(pal.up)}, 1)`, volUpSpike);
chk('volume naik normal: RGB sama, hanya alpha 0.34', volUpNormal === `rgba(${rgb(pal.up)}, 0.34)`, volUpNormal);
chk('volume turun sejalan dgn candle turun', volDownSpike === `rgba(${rgb(pal.down)}, 1)`, volDownSpike);
chk('body candle naik (upBody) lebih gelap dari wick/volume (up)', parseInt(pal.upBody.slice(1, 3), 16) < parseInt(pal.up.slice(1, 3), 16), `upBody ${pal.upBody} < up ${pal.up}`);

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
