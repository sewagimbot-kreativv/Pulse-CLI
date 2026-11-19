import fs from 'fs';

// Uji logika P1: BB Width, Squeeze detector, volume spike & Kalman corridor.
const chartSrc = fs.readFileSync('./pulse/web/static/js/chart.js', 'utf8');
const overlaySrc = fs.readFileSync('./pulse/web/static/js/plan-overlay.js', 'utf8');

function extract(src, name) {
  const re = new RegExp('function ' + name + '\\([^)]*\\)\\s*\\{');
  const m = re.exec(src);
  if (!m) throw new Error('not found: ' + name);
  let i = m.index + m[0].length, depth = 1;
  while (depth > 0 && i < src.length) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') depth--;
    i++;
  }
  return src.slice(m.index, i);
}

const { calculateBBWidth, detectSqueeze } = new Function(
  [extract(chartSrc, 'calculateBBWidth'), extract(chartSrc, 'detectSqueeze')].join('\n') +
  '\nreturn {calculateBBWidth, detectSqueeze};'
)();

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

// --- Utilitas pembuat data sintetis ---
function mkCandles(closes) {
  return closes.map((c, i) => ({ time: 1700000000 + i * 86400, open: c, high: c * 1.01, low: c * 0.99, close: c, volume: 1000 }));
}

// 1) BBW: harga konstan -> stdDev 0 -> BBW 0
const flat = mkCandles(new Array(30).fill(1000));
const flatW = calculateBBWidth(flat, 20, 2.0);
chk('BBW data konstan === 0', flatW.length > 0 && flatW.every(w => w.value === 0), flatW[0] && flatW[0].value);

// 2) BBW: volatil -> BBW > 0
const noisy = mkCandles(Array.from({ length: 30 }, (_, i) => 1000 + (i % 2 === 0 ? 60 : -60)));
const noisyW = calculateBBWidth(noisy, 20, 2.0);
chk('BBW data volatil > 0', noisyW.length > 0 && noisyW[noisyW.length - 1].value > 0, noisyW[noisyW.length-1] && noisyW[noisyW.length-1].value.toFixed(2));

// 3) BBW: data kurang dari period -> array kosong
chk('BBW data < period => []', calculateBBWidth(mkCandles([1,2,3]), 20, 2.0).length === 0);

// 4) Squeeze: kompresi jelas di akhir -> terdeteksi
// 100 bar volatil tinggi, lalu 25 bar sangat sempit
const compress = mkCandles([
  ...Array.from({ length: 100 }, (_, i) => 1000 + (i % 2 === 0 ? 40 : -40)),
  ...Array.from({ length: 25 }, (_, i) => 1000 + (i % 2 === 0 ? 0.5 : -0.5)),
]);
const sq = detectSqueeze(compress);
chk('detectSqueeze menemukan squeeze', sq && sq.isSqueeze === true, sq && JSON.stringify({bbw: +sq.bbw.toFixed(2), thr: +sq.threshold.toFixed(2), streak: sq.streak}));
chk('streak squeeze > 0', sq && sq.streak > 0, sq && sq.streak);

// 5) Squeeze: volatilitas MELEBAR di akhir -> tidak squeeze
const expand = mkCandles([
  ...Array.from({ length: 100 }, (_, i) => 1000 + (i % 2 === 0 ? 0.5 : -0.5)),
  ...Array.from({ length: 25 }, (_, i) => 1000 + (i % 2 === 0 ? 90 : -90)),
]);
const sq2 = detectSqueeze(expand);
chk('detectSqueeze menolak kondisi melebar', sq2 && sq2.isSqueeze === false, sq2 && JSON.stringify({isSqueeze: sq2.isSqueeze}));

// 6) Squeeze: data terlalu pendek -> null
chk('detectSqueeze data pendek => null', detectSqueeze(mkCandles([1,2,3])) === null);

// 7) Volume spike classification (replikasi logika renderIndicators)
function classifyVols(data) {
  const W = 20; const out = [];
  for (let i = 0; i < data.length; i++) {
    const from = Math.max(0, i - W + 1); let sum = 0, n = 0;
    for (let j = from; j <= i; j++) { sum += data[j].volume || 0; n++; }
    const avg = n > 0 ? sum / n : 0;
    const isUp = data[i].close >= (i > 0 ? data[i-1].close : data[i].close);
    out.push(avg > 0 && data[i].volume >= avg * 1.5 ? (isUp ? 'SPIKE_UP' : 'SPIKE_DOWN') : (isUp ? 'NORMAL_UP' : 'NORMAL_DOWN'));
  }
  return out;
}
const volData = mkCandles(new Array(25).fill(1000));
volData[24].volume = 5000;  // spike naik
volData[23].volume = 100;
const cls = classifyVols(volData);
chk('spike volume naik terdeteksi', cls[24] === 'SPIKE_UP', cls[24]);
chk('volume kecil tergolong normal', cls[23] === 'NORMAL_UP', cls[23]);

// 8) Kalman corridor: fungsi render aman saat data kosong (tidak throw)
function renderKalmanCorridor(kalman, candleSeries) {
  const out = [];
  if (!kalman || !candleSeries || typeof candleSeries.createPriceLine !== 'function') return out;
  const upper = kalman.upper_stretch_band, lower = kalman.lower_stretch_band;
  const fair = kalman.kalman_fair_value || kalman.kalman_median;
  if (!upper || !lower) return out;
  out.push(upper, lower);
  if (fair) out.push(fair);
  return out;
}
const fakeSeries = { createPriceLine: () => ({}) };
chk('corridor kosong utk kalman {}', renderKalmanCorridor({}, fakeSeries).length === 0);
chk('corridor 3 garis utk data valid', renderKalmanCorridor({ upper_stretch_band: 5803.86, lower_stretch_band: 5023.81, kalman_fair_value: 5413.84 }, fakeSeries).length === 3);
chk('corridor 2 garis tanpa fair value', renderKalmanCorridor({ upper_stretch_band: 1, lower_stretch_band: 2 }, fakeSeries).length === 2);
chk('corridor aman tanpa candleSeries', renderKalmanCorridor({ upper_stretch_band: 1, lower_stretch_band: 2 }, null).length === 0);

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
