// Regresi runtime drawSpark MULTI-TF: garis harga TIDAK boleh putus saat
// warna segmen berubah (harga melintasi garis Kalman).
require('module');
const fs = require('fs');

const file = '/Users/alindyasaputra/Developer/Pulse_Bot/Pulse-CLI/pulse/web/static/js/arch/multitf.js';
const src = fs.readFileSync(file, 'utf8').replace(
    'window.PulseArchMtf = { ensure: ensure, init: init, TIMEFRAMES: TIMEFRAMES };',
    'window.PulseArchMtf = { ensure: ensure, init: init, TIMEFRAMES: TIMEFRAMES, drawSpark: drawSpark, sampleIndexes: sampleIndexes };'
);

global.window = {};
global.document = { getElementById: () => null };
global.fetch = () => {};
global.AbortController = function () {};
global.MutationObserver = function () {};
eval(src);

const { drawSpark, sampleIndexes } = global.window.PulseArchMtf;
let pass = 0, fail = 0;
const chk = (label, cond, extra) => {
    console.log((cond ? 'PASS' : 'FAIL') + ' | ' + label + (extra ? ' => ' + extra : ''));
    cond ? pass++ : fail++;
};

function probe(n) {
    // Selang-seling di atas/bawah Kalman -> maksimal perubahan warna segmen.
    const candles = Array.from({ length: n }, (_, i) => ({
        time: 1700000000 + i * 300,
        close: i % 2 ? 95 : 105,
        high: 110,
        low: 90
    }));
    const kalman = candles.map((c) => ({ time: c.time, value: 100 }));
    const d = drawSpark(candles, kalman);

    const polys = [...d.svg.matchAll(/<polyline class="arch-mtf-price[^"]*"[^>]*points="([^"]+)"/g)]
        .map((m) => m[1]);
    const xs = new Set();
    polys.forEach((pts) => pts.split(' ').forEach((p) => xs.add(p.split(',')[0])));

    const idxs = sampleIndexes(n, 160);
    const step = (340 - 16) / (idxs.length - 1);
    const expected = idxs.map((_, pi) => (8 + pi * step).toFixed(1));
    const missing = expected.filter((x) => !xs.has(x));
    return { polys, missing, kalman: d.svg.includes('arch-mtf-kalman'), hasKalman: d.hasKalman };
}

for (const n of [24, 53, 3725]) {
    const r = probe(n);
    chk(`${n} bar: setiap titik harga punya polyline (tanpa celah)`,
        r.missing.length === 0, `hilang ${r.missing.length} dari ${sampleIndexes(n, 160).length} titik`);
    chk(`${n} bar: segmen warna tetap banyak & kalman utuh`,
        r.polys.length > 1 && r.kalman && r.hasKalman, `segmen=${r.polys.length}`);
}

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
