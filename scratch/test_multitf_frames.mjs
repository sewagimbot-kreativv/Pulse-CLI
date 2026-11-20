import fs from 'fs';

// Regresi statis kontrak 4 panel MULTI-TF (5m/15m/4h/1W mingguan).
const base = '/Users/alindyasaputra/Developer/Pulse_Bot/Pulse-CLI/';
const js = fs.readFileSync(base + 'pulse/web/static/js/arch/multitf.js', 'utf8');
const server = fs.readFileSync(base + 'pulse/web/server.py', 'utf8');
const shell = fs.readFileSync(base + 'pulse/web/static/js/arch/shell.js', 'utf8');
const html = fs.readFileSync(base + 'pulse/web/static/index.html', 'utf8');
const css = fs.readFileSync(base + 'pulse/web/static/css/arch/overlays.css', 'utf8');

let pass = 0, fail = 0;
const chk = (label, cond, extra) => {
    console.log((cond ? 'PASS' : 'FAIL') + ' | ' + label + (extra ? ' => ' + extra : ''));
    cond ? pass++ : fail++;
};

const keys = [...js.matchAll(/key:\s*'([^']+)'/g)].map((m) => m[1]);
chk('empat TIMEFRAMES tepat 5m/15m/4h/1wk',
    JSON.stringify(keys) === JSON.stringify(['5m', '15m', '4h', '1wk']),
    keys.join(','));
chk('horizon lama (1mo/3mo/6mo/1y) tidak dipakai',
    !/['"](1mo|3mo|6mo|1y)['"]/.test(js));
chk('variabel HORIZONS sudah diganti TIMEFRAMES',
    /var TIMEFRAMES\s*=/.test(js) && !/HORIZONS/.test(js));
chk('1W diberi label mingguan (bukan lookback 7 hari)',
    /1W · MINGGUAN/.test(js) && /candle mingguan/.test(js));
chk('multitf.js tidak menghitung indikator',
    !/calculateEMA|calculateRSI|calculateBB|computeEMA|computeRSI/.test(js));
chk('server punya resolver 1wk', /"1wk":\s*\(/.test(server));
chk('server alias 1w -> 1wk', /"1w":\s*"1wk"/.test(server));
chk('server memakai resample_weekly untuk fallback', /resample_weekly\(raw\)/.test(server));
chk('server tidak memasukkan 1wk ke intraday', !/_CHART_INTRADAY[^\\n]*1wk/.test(server));
chk('judul tab memakai TIMEFRAME', /KONTEKS STRUKTUR PER TIMEFRAME/.test(shell));
chk('cache-busting script/CSS diperbarui',
    /multitf\.js\?v=20261119_kalman_v3/.test(html) &&
    /shell\.js\?v=20261120_ui_v2/.test(html) &&
    /overlays\.css\?v=20261120_ui_v2/.test(html));
chk('MULTI-TF mengonsumsi deret kalman dari /api/history',
    /j\.kalman/.test(js) && /res\.kalman/.test(js) && /kalman: \(j && Array\.isArray/.test(js));
chk('MULTI-TF menggambar garis kalman + segmen tren',
    /arch-mtf-kalman/.test(js) && /arch-mtf-price/.test(js) &&
    /is-bull/.test(js) && /is-bear/.test(js));
chk('MULTI-TF punya skala waktu per panel',
    /arch-mtf-axis/.test(js) && /fmtStamp\(/.test(js) && /arch-mtf-axis/.test(css));
chk('MULTI-TF punya badge BULLISH/BEARISH',
    /BULLISH/.test(js) && /BEARISH/.test(js) && /arch-mtf-trend/.test(css));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
