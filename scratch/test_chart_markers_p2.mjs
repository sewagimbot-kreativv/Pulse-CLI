import fs from 'fs';

// Uji logika P2: deteksi cross EMA, marker builder, agregasi weekly, MTF bias.
const markersSrc = fs.readFileSync('./pulse/web/static/js/chart-markers.js', 'utf8');
const chartSrc = fs.readFileSync('./pulse/web/static/js/chart.js', 'utf8');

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

const bundle = new Function(
  [
    extract(chartSrc, 'calculateEMA'),
    extract(markersSrc, 'timeToCell'),
    extract(markersSrc, 'dateKeyOf'),
    extract(markersSrc, 'detectEmaCrosses'),
    extract(markersSrc, 'buildMarkers'),
    extract(markersSrc, 'aggregateWeekly'),
    extract(markersSrc, 'mtfBias'),
  ].join('\n') +
  '\nvar journalOverlayState={ticker:null,summary:null,raw:null};' +
  'var markersEnabled={cross:true,journal:true};' +
  '\nreturn {detectEmaCrosses, buildMarkers, aggregateWeekly, mtfBias, timeToCell, dateKeyOf};'
)();
const { detectEmaCrosses, buildMarkers, aggregateWeekly, mtfBias } = bundle;

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

function mk(closes) {
  // Mulai dari tengah malam UTC (seperti data API yfinance) agar round-trip
  // epoch -> ISO date -> epoch konsisten.
  const base = Math.floor(Date.parse('2024-01-01T00:00:00Z') / 1000);
  return closes.map((c, i) => ({ time: base + i * 86400, open: c, high: c * 1.01, low: c * 0.99, close: c, volume: 1000 }));
}

// 1) Golden cross: turun panjang lalu naik tajam -> fast memotong slow ke atas
const downThenUp = mk([
  ...Array.from({ length: 80 }, (_, i) => 1000 - i * 3),
  ...Array.from({ length: 40 }, (_, i) => 760 + i * 12),
]);
const gc = detectEmaCrosses(downThenUp, 21, 50);
chk('deteksi golden cross', gc.some(c => c.type === 'golden'), JSON.stringify(gc));
chk('cross punya time valid', gc.every(c => typeof c.time === 'number'));

// 2) Death cross: naik panjang lalu jatuh tajam
const upThenDown = mk([
  ...Array.from({ length: 80 }, (_, i) => 1000 + i * 3),
  ...Array.from({ length: 40 }, (_, i) => 1240 - i * 12),
]);
const dc = detectEmaCrosses(upThenDown, 21, 50);
chk('deteksi death cross', dc.some(c => c.type === 'death'), JSON.stringify(dc));

// 3) Data terlalu pendek -> tidak ada cross
chk('data pendek => []', detectEmaCrosses(mk([1, 2, 3]), 21, 50).length === 0);

// 4) buildMarkers: marker terurut naik (syarat LightweightCharts)
// Gunakan tanggal yang BENAR-BENAR ada di data candle (epoch -> YYYY-MM-DD).
const candles = mk(Array.from({ length: 60 }, (_, i) => 1000 + (i % 2 === 0 ? 20 : -20)));
function isoDate(epochSec) { return new Date(epochSec * 1000).toISOString().slice(0, 10); }
const dWin = isoDate(candles[10].time);
const dLoss = isoDate(candles[30].time);
const dOpen = isoDate(candles[50].time);
const journal = { signals: [
  { date: dWin, result: 'win', R: 1.5, status: 'settled' },
  { date: dLoss, result: 'loss', R: -1.0, status: 'settled' },
  { date: dOpen, result: null, status: 'open' },
]};
const markers = buildMarkers(candles, journal);
let sorted = true;
for (let i = 1; i < markers.length; i++) if (markers[i].time < markers[i - 1].time) sorted = false;
chk('marker terurut naik', sorted);
chk('marker win pakai ✔', markers.some(m => m.text && m.text.includes('✔')), JSON.stringify(markers.filter(m=>m.text)));
chk('marker win sertakan R', markers.some(m => m.text && m.text.includes('+1.5R')));
chk('marker loss pakai ✖', markers.some(m => m.text && m.text.includes('✖')));
chk('marker open pakai ⏳', markers.some(m => m.text && m.text.includes('⏳')));
chk('marker hanya utk time yg ada di candle', markers.every(m => candles.some(c => c.time === m.time)));

// 5) Marker yang tanggalnya di luar rentang candle dibuang
const outside = { signals: [{ date: '1999-01-04', result: 'win', R: 1, status: 'settled' }] };
chk('sinyal di luar rentang dibuang', buildMarkers(candles, outside).filter(m => m.text && m.text.includes('✔')).length === 0);

// 6) aggregateWeekly: 10 hari kerja (2 minggu) -> 2 bar
const daily = [];
for (let i = 0; i < 10; i++) {
  daily.push({ time: Math.floor(Date.parse('2024-01-0' + (i < 9 ? (i + 1) : 9) + 'T00:00:00Z') / 1000) + (i >= 9 ? 86400 : 0), open: 100 + i, high: 110 + i, low: 90 + i, close: 105 + i, volume: 1000 });
}
const wk = aggregateWeekly(daily);
chk('aggregateWeekly menghasilkan >=2 bar', wk.length >= 2, wk.length);
chk('weekly OHLC konsisten (high>=low)', wk.every(w => w.high >= w.low));
chk('weekly volume terakumulasi', wk.reduce((a, w) => a + w.volume, 0) === 10000);

// 7) mtfBias: uptrend -> bull, downtrend -> bear
const up = mk(Array.from({ length: 60 }, (_, i) => 1000 + i * 5));
const dn = mk(Array.from({ length: 60 }, (_, i) => 1300 - i * 5));
chk('mtfBias uptrend => bull', mtfBias(up, 21, 50).bias === 'bull', JSON.stringify(mtfBias(up, 21, 50)));
chk('mtfBias downtrend => bear', mtfBias(dn, 21, 50).bias === 'bear', JSON.stringify(mtfBias(dn, 21, 50)));
chk('mtfBias data pendek => null', mtfBias(mk([1, 2, 3]), 21, 50) === null);

// 8) Jurnal harian -> candle intraday WIB + dedupe marker OPEN
const { dateKeyOf, timeToCell } = bundle;
chk('dateKeyOf candle 09:00 WIB = tanggal lokal',
  dateKeyOf(Math.floor(Date.parse('2026-11-19T09:00:00+07:00') / 1000)) === '2026-11-19');
const intraBase = Math.floor(Date.parse('2026-11-19T09:00:00+07:00') / 1000);
const intraCandles = [0, 1, 2].map(i => ({
  time: intraBase + i * 3600, open: 100 + i, high: 101 + i,
  low: 99 + i, close: 100 + i, volume: 1000
}));
const dupJournal = { signals: [
  { date: '2026-11-19', status: 'open', result: null },
  { date: '2026-11-19', status: 'open', result: null },
  { date: '2026-11-19', status: 'open', result: null },
]};
const openMarkers = buildMarkers(intraCandles, dupJournal).filter(m => m.text && m.text.includes('⏳'));
chk('marker jurnal muncul di TF intraday', openMarkers.length === 1, JSON.stringify(openMarkers));
chk('duplikat digabung jadi satu marker ×3',
  openMarkers.length === 1 && openMarkers[0].text.includes('×3'), openMarkers[0]?.text);
chk('marker intraday memakai time candle pertama', openMarkers[0]?.time === intraCandles[0].time);

// 9) LightweightCharts v4 mengubah time harian jadi objek BusinessDay
const bdTime = { year: 2026, month: 11, day: 18 };
chk('timeToCell terima BusinessDay', timeToCell(bdTime) === Math.floor(Date.UTC(2026, 10, 18) / 1000));
chk('dateKeyOf terima BusinessDay', dateKeyOf(bdTime) === '2026-11-18');
const bdCandles = [{ time: bdTime, open: 100, high: 101, low: 99, close: 100, volume: 1 }];
const bdMarkers = buildMarkers(bdCandles, { signals: [{ date: '2026-11-18', status: 'open' }] });
chk('marker jurnal muncul pada candle BusinessDay', bdMarkers.some(m => m.text && m.text.includes('⏳')), JSON.stringify(bdMarkers));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
