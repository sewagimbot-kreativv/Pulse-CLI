/*
 * Smoke test renderer Decision Gate Strip (stub DOM, tanpa jsdom).
 *
 * Ekstrak fungsi murni setGateText / setGateLines / renderDecisionGate dari
 * pulse/web/static/js/orchestrator.js, lalu jalankan di atas DOM tiruan dengan
 * fixture yang mencerminkan kontrak build_decision_gate():
 *   1. tiap kesimpulan jadi satu paragraf .dg-line (tidak disambung " · "),
 *   2. tidak ada paragraf yang berakhir di tengah kata / menggantung,
 *   3. daftar ALASAN tidak mengulang badan gate & tombolnya hilang saat kosong,
 *   4. payload cache lama (tanpa missing_items) tetap terender aman.
 *
 * Jalankan: node scratch/test_decision_gate_render.cjs
 */

const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'pulse/web/static/js/orchestrator.js'), 'utf8');

const REALISTIC = {
  status: 'WAIT', passed: 2, total: 3, veto: false, provenance: 'FULL', cache_age_s: 12,
  tf_operational: '4h', mtf_trend: 'BULL', regime_warning: null,
  missing: 'Konfirmasi flow (smart money + asing) belum solid.',
  missing_items: ['Konfirmasi flow (smart money + asing) belum solid.'],
  trigger: 'Konfluensi 4h: Kalman Lower 4h, Fib 0.786 4h, Support 1 (3 keluarga). ' +
           'Entry limit di zona, hindari mengejar harga.',
  reasons: [
    'Bullish Hammer with Long Lower Tail: Buyer aktif menyerap suplai di area MA21. ' +
    'Rebound solid, struktur dikonfirmasi garis Kalman.',
    'Peringatan Khusus: keaktifan broker scalper (XC) 2.2% Top 5, namun serapan ' +
    'Institusi Utama jauh lebih dominan menyerap pasar.'
  ]
};
const DEDUPE = {
  status: 'WAIT', passed: 2, total: 3, veto: false, provenance: 'FULL',
  missing_items: ['Konfirmasi flow (smart money + asing) belum solid.'],
  trigger: 'Tunggu retest demand.', reasons: []
};
const LEGACY = {
  status: 'READY', passed: 3, total: 3, veto: false, provenance: 'FULL',
  missing: 'Semua gate terpenuhi', trigger: '', reasons: []
};

function extract(name) {
  const start = SRC.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(`fungsi ${name} tidak ditemukan`);
  let depth = 0;
  for (let i = SRC.indexOf('{', start); i < SRC.length; i++) {
    if (SRC[i] === '{') depth++;
    else if (SRC[i] === '}') {
      depth -= 1;
      if (depth === 0) return SRC.slice(start, i + 1);
    }
  }
  throw new Error(`kurung tidak seimbang pada ${name}`);
}

function makeNode(tag) {
  const node = {
    tagName: tag, children: [], className: '', textContent: '',
    style: {}, attrs: {}, classes: new Set()
  };
  node.classList = {
    contains: (c) => node.classes.has(c),
    add: (c) => node.classes.add(c),
    remove: (...cs) => cs.forEach((c) => node.classes.delete(c)),
    toggle: (c, force) => {
      const on = force === undefined ? !node.classes.has(c) : force;
      if (on) node.classes.add(c); else node.classes.delete(c);
      return on;
    }
  };
  node.appendChild = (child) => { node.children.push(child); return child; };
  node.setAttribute = (k, v) => { node.attrs[k] = String(v); };
  node.getAttribute = (k) => (k in node.attrs ? node.attrs[k] : null);
  Object.defineProperty(node, 'innerHTML', {
    set() { node.children = []; node.textContent = ''; },
    get() { return node.children.map((c) => c.textContent).join(''); }
  });
  return node;
}

const IDS = ['ai-decision-gate', 'dg-ticker', 'dg-status', 'dg-count', 'dg-body',
  'dg-veto', 'dg-regime', 'dg-mtf', 'dg-prov', 'dg-reasons', 'dg-reasons-btn'];
const store = new Map(IDS.map((id) => [id, makeNode('div')]));
store.get('dg-reasons').classes.add('hidden');
global.document = {
  getElementById: (id) => store.get(id) || null,
  createElement: (tag) => makeNode(tag)
};

/* eslint-disable no-eval */
eval(`${['setGateText', 'setGateLines', 'renderDecisionGate'].map(extract).join('\n')}
global.__render = renderDecisionGate;`);

let failures = 0;
const check = (ok, label, detail = '') => {
  console.log(`${ok ? 'OK  ' : 'FAIL'} ${label}${detail ? ` — ${detail}` : ''}`);
  if (!ok) failures += 1;
};

const gate = store.get('ai-decision-gate');
const body = store.get('dg-body');
const list = store.get('dg-reasons');
const btn = store.get('dg-reasons-btn');

// --- Kasus utama: WAIT 2/3 seperti di screenshot MAPA -----------------------
__render(REALISTIC, 'MAPA');
const lines = body.children.slice();
const reasons = list.children.slice();
const bodyTexts = lines.map((n) => n.textContent.toLowerCase());

check(lines.length === REALISTIC.missing_items.length + 1,
  'kesimpulan + pemicu jadi paragraf terpisah', `${lines.length} paragraf`);
check(lines.every((n) => n.className === 'dg-line'), 'tiap baris pakai kelas .dg-line');
check(lines.every((n) => /[.!?…]$/.test(n.textContent)), 'tiap paragraf berakhir rapi');
check(!lines.some((n) => n.textContent.includes(' · ')), 'kesimpulan tidak disambung " · "');
check(lines[lines.length - 1].textContent.startsWith('Pemicu: '), 'pemicu jadi paragraf sendiri');
check(lines[lines.length - 1].textContent.endsWith('hindari mengejar harga.'),
  'kalimat pemicu utuh sampai akhir');
check(reasons.length === REALISTIC.reasons.length,
  'daftar ALASAN terender', `${reasons.length} butir`);
check(!reasons.some((li) => bodyTexts.includes(li.textContent.toLowerCase())),
  'ALASAN tidak mengulang badan gate');
check(btn.style.display === '', 'tombol ALASAN tampil saat ada isi');
check(gate.classes.has('is-wait'), 'status WAIT dipropagasi jadi kelas root');

// --- Dedupe: semua kandidat alasan sama dengan pemicu -----------------------
__render(DEDUPE, 'MAPA');
check(list.children.length === 0, 'ALASAN kosong saat semua kandidat duplikat');
check(btn.style.display === 'none', 'tombol ALASAN disembunyikan saat kosong');
check(body.children.every((n) => /[.!?…]$/.test(n.textContent)), 'kasus dedupe tetap rapi');

// --- Payload cache lama: hanya punya string "missing" ----------------------
__render(LEGACY, 'IHSG');
check(body.children.length === 1, 'payload lama tanpa missing_items tetap terender',
  `${body.children.length} paragraf`);
check(body.children[0].textContent === 'Semua gate terpenuhi.',
  'fallback string missing dinormalisasi jadi kalimat utuh');
check(gate.classes.has('is-ready'), 'status READY dipropagasi jadi kelas root');

console.log(failures ? `\n${failures} CEK GAGAL` : '\nSEMUA CEK LOLOS');
process.exit(failures ? 1 : 0);
