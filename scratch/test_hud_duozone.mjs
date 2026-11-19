import fs from 'fs';

// Verifikasi RENDER markup HUD Duo-Zone dengan data NYATA (VKTR & BBCA).
const src = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/js/plan-overlay.js', 'utf8');
const vktr = JSON.parse(fs.readFileSync('/tmp/orch_vktr.json', 'utf8'));
const bbca = JSON.parse(fs.readFileSync('/tmp/orch_bbca.json', 'utf8'));

function extract(name) {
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

// Bangun ulang renderPlanOverlay tanpa DOM: fokus pada logika baris & tone.
const { fmtIDR, pctText, resolveHudTone } = new Function(
  [extract('fmtIDR'), extract('pctText'), extract('resolveHudTone')].join('\n') +
  '\nreturn {fmtIDR, pctText, resolveHudTone};'
)();

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

function buildRows(data) {
  const plan = data.plan || {};
  const price = data.price || 0;
  const entry = plan.entry_price, sl = plan.stop_loss, tp1 = plan.tp1, tp2 = plan.tp2;
  const base = entry || price;
  const rows = [];
  function row(label, value, pct, cls) {
    if (value === null || value === undefined) return;
    rows.push({ label, cls, value: fmtIDR(value), pct: pct || '' });
  }
  row('ENTRY', entry, '', 'entry');
  row('SL', sl, pctText(sl, base), 'sl');
  row('TP1', tp1, pctText(tp1, base), 'tp');
  row('TP2', tp2, pctText(tp2, base), 'tp');
  return rows;
}

for (const [name, data] of [['VKTR', vktr], ['BBCA', bbca]]) {
  const plan = data.plan || {};
  const verdict = data.verdict || {};
  const kalman = data.kalman_atr || {};
  const tone = resolveHudTone(verdict.action || plan.action || plan.trade_quality, kalman.stretch_pct);
  const rows = buildRows(data);
  const conf = verdict.confidence !== undefined ? verdict.confidence : plan.confidence;

  console.log(`\n─── ${name} ───`);
  console.log(`  tone=${tone.tone}  bias="${tone.label}"  confidence=${conf}`);
  rows.forEach(r => console.log(`  [${r.cls.padEnd(5)}] ${r.label.padEnd(6)} ${r.value.padEnd(10)} ${r.pct}`));

  chk(`${name}: tepat 4 baris ledger`, rows.length === 4, rows.length);
  chk(`${name}: urutan ENTRY,SL,TP1,TP2`, rows.map(r => r.label).join(',') === 'ENTRY,SL,TP1,TP2');
  chk(`${name}: ENTRY tanpa persen`, rows[0].pct === '');
  chk(`${name}: SL punya persen negatif`, rows[1].pct.startsWith('-'), rows[1].pct);
  chk(`${name}: TP1 & TP2 persen positif`, rows[2].pct.startsWith('+') && rows[3].pct.startsWith('+'));
  chk(`${name}: confidence terisi`, typeof conf === 'number', conf);
  chk(`${name}: tone valid (buy/danger/wait)`, ['buy', 'danger', 'wait'].includes(tone.tone), tone.tone);
}

// Skenario sell/avoid harus memetakan ke tone danger (nuansa merah)
const dangerCases = ['SELL NOW', 'AVOID / CASH', 'EXIT', 'CUT LOSS', 'REDUCE POSITION', 'TRIM', 'STOP OUT', 'BEARISH', 'HIGH RISK', 'WAIT & SEE'];
dangerCases.forEach(c => chk(`"${c}" => tone danger`, resolveHudTone(c, 0).tone === 'danger', resolveHudTone(c, 0).tone));

// Skenario buy harus memetakan ke tone buy (nuansa hijau)
const buyCases = ['STRONG BUY / RIDE', 'BUY AREA', 'ACCUMULATE', 'ENTRY NOW', 'LONG', 'BULLISH', 'ADD POSITION'];
buyCases.forEach(c => chk(`"${c}" => tone buy`, resolveHudTone(c, 0).tone === 'buy', resolveHudTone(c, 0).tone));

// Overbought/oversold dari Kalman stretch saat aksi netral
chk('netral + stretch +8.7% => danger', resolveHudTone('WATCH', 8.7).tone === 'danger');
chk('netral + stretch -6% => buy', resolveHudTone('WATCH', -6).tone === 'buy');
chk('netral + stretch +1% => wait', resolveHudTone('WATCH', 1).tone === 'wait');

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
