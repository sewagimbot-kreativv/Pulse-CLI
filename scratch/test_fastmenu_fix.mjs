import fs from 'fs';

// Regresi: pastikan anti-deadlock & kontrak SSE tetap terjaga.
const server = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/server.py', 'utf8');
const term = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/web/static/js/terminal.js', 'utf8');
const client = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/ai/client.py', 'utf8');
const macro = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/core/analysis/macro.py', 'utf8');

let pass = 0, fail = 0;
const chk = (l, c, x) => { console.log((c ? 'PASS' : 'FAIL') + ' | ' + l + (x !== undefined ? ' => ' + x : '')); c ? pass++ : fail++; };

// --- 1. shared() tidak memanggil factory di dalam lock ---
const sharedStart = server.indexOf('def shared(name: str, factory):');
const sharedEnd = server.indexOf('\n\ndef ', sharedStart + 10);
const body = server.slice(sharedStart, sharedEnd);
chk('shared() ditemukan', sharedStart > -1 && sharedEnd > sharedStart);

// Urutan blok harus: with lock (get) -> factory() -> with lock (set)
const blocks = [...body.matchAll(/with _SHARED_LOCK:/g)].map(m => m.index);
// Cari pemanggilan factory() yang BUKAN di komentar (awali baris dengan spasi lalu 'obj = factory()').
const callMatch = /^\s*obj = factory\(\)/m.exec(body);
const factoryCall = callMatch ? callMatch.index : -1;
chk('ada dua blok with _SHARED_LOCK (check-lock-check)', blocks.length === 2, blocks.length);
chk('factory() dipanggil di ANTARA dua blok lock',
    blocks.length === 2 && factoryCall > blocks[0] && factoryCall < blocks[1],
    `lock1=${blocks[0]} factory=${factoryCall} lock2=${blocks[1]}`);
chk('factory() bukan di dalam blok lock (indentasi lebih dangkal)',
    !!callMatch && !/^\s{8,}obj = factory\(\)/m.test(body),
    callMatch ? JSON.stringify(callMatch[0]) : 'tidak ditemukan');
chk('ada komentar anti-deadlock', /deadlock/i.test(body));

// --- 2. Tidak ada import lazy CommandRegistry di dalam fungsi ---
chk('get_registry TIDAK import di dalam fungsi',
    !/def get_registry\(\):[\s\S]{0,200}from pulse\.cli\.commands\.registry import/.test(server));
chk('CommandRegistry diimpor di module level', /^from pulse\.cli\.commands\.registry import CommandRegistry/m.test(server));

// --- 3. Pre-import lengkap di __main__ ---
const mainBlock = server.slice(server.indexOf('if __name__ == "__main__":'));
['pulse.cli.commands.registry', 'pulse.cli.commands.handlers.flow', 'pulse.cli.commands.handlers.market',
 'pulse.core.orchestrator', 'pulse.ai.client', 'pulse.ai.response_guard',
 'pulse.ai.morning_brew_fallback', 'pulse.core.decision_gate',
 'pulse.core.smart_agent'].forEach(m => {
    chk(`pre-import: ${m}`, mainBlock.includes(`import ${m}`));
});
chk('pre-import SEBELUM run()', mainBlock.indexOf('import pulse.core.smart_agent') < mainBlock.indexOf('\n    run()'));

// --- 4. Health-check AI backend ---
chk('check_ai_backend() terdefinisi', server.includes('def check_ai_backend()'));
chk('health-check dipanggil di __main__', mainBlock.includes('check_ai_backend()'));
chk('health-check timeout 3s', /urlopen\([^)]*timeout=3\)/.test(server));

// --- 5. Kontrak SSE: [DONE] dikirim di jalur sukses DAN gagal ---
const doneCount = (server.match(/data: \[DONE\]/g) || []).length;
chk('minimal 2 tempat kirim [DONE] (sukses + except)', doneCount >= 2, doneCount);
chk('except block kirim [DONE]', /except Exception as e:[\s\S]{0,900}b"data: \[DONE\]/.test(server));

// --- 6. Frontend tampilkan error, bukan telan ---
chk('frontend tidak lagi throw parsed.error', !term.includes('throw new Error(parsed.error)'));
chk('frontend appendMessage error ke UI', /appendMessage\('⚠️ ' \+ parsed\.error/.test(term));

// --- 7. Provider cliproxy menghormati base_url ---
chk('AIClient punya cabang cliproxy/antigravity/local', /provider in \("cliproxy", "antigravity", "local"\)/.test(client));
chk('cabang cliproxy pakai PULSE_AI__BASE_URL', /cliproxy[\s\S]{0,600}PULSE_AI__BASE_URL/.test(client));
chk('list_models kenal cliproxy', /provider in \("cliproxy", "antigravity", "local"\)/.test(
    fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/core/config.py', 'utf8')));

// --- 8. Bug macro `now` ---
chk('macro.py mendefinisikan now sebelum dipakai', /now = datetime\.now\(\)/.test(macro));
// Pastikan SETIAP pemakaian now.strftime punya definisi `now =` lebih dulu di fungsi yang sama.
{
    const fnStart = macro.indexOf('async def fetch_live_macro');
    const fnEnd = macro.indexOf('\n    async def ', fnStart + 10);
    const fn = macro.slice(fnStart, fnEnd > 0 ? fnEnd : fnStart + 3000);
    const defIdx = fn.indexOf('now = datetime.now()');
    const useIdx = fn.indexOf('now.strftime');
    chk('dalam fetch_live_macro: definisi now mendahului pemakaian',
        defIdx > -1 && useIdx > -1 && defIdx < useIdx || useIdx === -1,
        `def=${defIdx} use=${useIdx}`);
}

// --- 9. Peluncur tunggal ---
const launcher = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/start_fios.command', 'utf8');
chk('start_fios.command ada & menyalakan proxy', launcher.includes('cliproxyapi'));
chk('start_fios.command menyalakan server web', launcher.includes('pulse.web.server'));
chk('start_fios.command dukung --stop', launcher.includes('--stop'));
chk('config/cliproxy.yaml punya port 8317', fs.existsSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/config/cliproxy.yaml') &&
    /port:\s*8317/.test(fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/config/cliproxy.yaml', 'utf8')));

// --- 10. Anti disclaimer-only & Decision Gate ---
const orchPy = fs.readFileSync('/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI/pulse/core/orchestrator.py', 'utf8');
chk('client.py memakai response_guard', /from pulse\.ai\.response_guard import/.test(client));
chk('client.py tidak lagi menempelkan disclaimer hardcoded',
    !/Catatan: Sebagian analisis terpotong batas token provider/.test(client));
chk('server memakai guard_command_response', /guard_command_response\(/.test(server));
chk('orchestrator menghasilkan decision_gate',
    /result\["decision_gate"\] = build_decision_gate\(result\)/.test(orchPy));
chk('pre-import response_guard & decision_gate ada',
    mainBlock.includes('import pulse.ai.response_guard') &&
    mainBlock.includes('import pulse.core.decision_gate'));

console.log('\n=== RESULT: ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
