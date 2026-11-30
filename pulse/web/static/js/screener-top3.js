/* ==========================================================================
   FIOS — SCREENER TOP-3 (EOD 15:30:15 WIB, SENIN–JUMAT)
   Prompt dijalankan background via /api/command; tidak menyentuh chat.
   Hasil di-cache localStorage -> klik/refresh berikutnya instan.
   Parser memakai kontrak format_results() (Calculate Once).
   Blok hasil normal-flow: tanpa position fixed/absolute & tanpa z-index.
   ========================================================================== */
(function () {
    'use strict';

    const PROMPT = 'rekomendasikan 3 saham yang bisa lanjut naik esok hari berdasarkan data yang sudah ada';
    const TRIGGER_SECONDS = 15 * 3600 + 30 * 60 + 15; // 15:30:15 WIB
    const CHECK_MS = 25000;
    const RETRIES = 3;
    const RETRY_DELAY_MS = 20000;
    const CLAIM_KEY = 'fios_top3_claim_v1';
    const RESULT_KEY = 'fios_top3_result_v1';
    const CLAIM_TTL_MS = 3 * 60 * 1000;
    const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
    const TAB_ID = String(Date.now()) + '-' + Math.random().toString(36).slice(2, 8);

    let running = false;
    let doneDateKey = null;

    function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

    /* ---------------------------------------------------------------- WIB --- */
    function wibParts(date) {
        try {
            const fmt = new Intl.DateTimeFormat('en-GB', {
                timeZone: 'Asia/Jakarta', hourCycle: 'h23',
                weekday: 'short', year: 'numeric', month: '2-digit', day: '2-digit',
                hour: '2-digit', minute: '2-digit', second: '2-digit'
            });
            const p = {};
            fmt.formatToParts(date || new Date()).forEach(function (x) { p[x.type] = x.value; });
            const h = Number(p.hour), mi = Number(p.minute), s = Number(p.second);
            return {
                weekday: p.weekday,
                dateKey: p.year + '-' + p.month + '-' + p.day,
                h: h, mi: mi, s: s,
                seconds: h * 3600 + mi * 60 + s,
                hhmm: String(h).padStart(2, '0') + ':' + String(mi).padStart(2, '0')
            };
        } catch (e) {
            const d = date || new Date();
            const h = d.getHours(), mi = d.getMinutes(), s = d.getSeconds();
            return {
                weekday: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d.getDay()],
                dateKey: d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') +
                    '-' + String(d.getDate()).padStart(2, '0'),
                h: h, mi: mi, s: s, seconds: h * 3600 + mi * 60 + s,
                hhmm: String(h).padStart(2, '0') + ':' + String(mi).padStart(2, '0')
            };
        }
    }

    function isDue(w) {
        return WEEKDAYS.indexOf(w.weekday) >= 0 && w.seconds >= TRIGGER_SECONDS;
    }

    /* ------------------------------------------------------------ STORAGE --- */
    function readJson(key) {
        try {
            const raw = window.localStorage.getItem(key);
            return raw ? JSON.parse(raw) : null;
        } catch (e) { return null; }
    }
    function writeJson(key, value) {
        try { window.localStorage.setItem(key, JSON.stringify(value)); return true; }
        catch (e) { return false; }
    }
    function removeKey(key) { try { window.localStorage.removeItem(key); } catch (e) { /* noop */ } }

    function readResult() {
        const r = readJson(RESULT_KEY);
        return (r && Array.isArray(r.picks) && r.picks.length) ? r : null;
    }
    function claimFresh(c, dateKey) {
        return !!(c && c.dateKey === dateKey && typeof c.at === 'number' &&
            (Date.now() - c.at) < CLAIM_TTL_MS);
    }
    function shouldRun(w) {
        if (!isDue(w) || doneDateKey === w.dateKey) return false;
        const r = readResult();
        if (r && r.dateKey === w.dateKey && r.scheduled) return false;
        return !claimFresh(readJson(CLAIM_KEY), w.dateKey);
    }
    async function claimSlot(w) {
        await sleep(Math.floor(Math.random() * 1500));
        if (claimFresh(readJson(CLAIM_KEY), w.dateKey)) return false;
        return writeJson(CLAIM_KEY, { dateKey: w.dateKey, at: Date.now(), tabId: TAB_ID });
    }

    /* ------------------------------------------------------------- PARSER --- */
    function parseScreening(rawText) {
        const text = String(rawText || '');
        const lines = text.split(/\r?\n/);
        const anchor = lines.findIndex(function (l) { return /Stock Screening Results/i.test(l); });
        if (anchor < 0) return { narrative: text.trim(), total: 0, entries: [] };

        const narrative = lines.slice(0, anchor).join('\n')
            .replace(/^\s*-{3,}\s*$/gm, '').trim();
        const head = lines.slice(anchor, anchor + 6).join('\n');
        const found = head.match(/Found\s+(\d+)\s+stocks/i);
        const total = found ? Number(found[1]) : 0;

        const entries = [];
        let current = null;
        for (let i = anchor + 1; i < lines.length; i++) {
            const line = lines[i].trim();
            const item = line.match(/^\d+\.\s+([A-Z]{4,5})\s*-\s*(.+)$/);
            if (item) {
                current = {
                    ticker: item[1].toUpperCase(), name: item[2].trim(),
                    price: null, change: null, rsi: null, rsiStatus: null,
                    macd: null, support: null, resistance: null,
                    signals: [], score: null
                };
                entries.push(current);
                continue;
            }
            if (!current || !line) continue;
            let m;
            if ((m = line.match(/^Price:\s*Rp\s*([\d.,]+)\s*\(([-+]?[\d.,]+)\s*%\)/i))) {
                current.price = m[1]; current.change = m[2] + '%';
            } else if ((m = line.match(/^RSI:\s*([\d.,]+)\s*\(([^)]*)\)\s*\|\s*MACD:\s*(.+)$/i))) {
                current.rsi = m[1]; current.rsiStatus = m[2].trim(); current.macd = m[3].trim();
            } else if ((m = line.match(/^RSI:\s*([\d.,]+)/i))) {
                current.rsi = m[1];
            } else if ((m = line.match(/^Support:\s*([\d.,]+)\s*\|\s*Resistance:\s*([\d.,]+)/i))) {
                current.support = m[1]; current.resistance = m[2];
            } else if ((m = line.match(/^Signals:\s*(.+)$/i))) {
                current.signals = m[1].split(',').map(function (s) { return s.trim(); }).filter(Boolean);
            } else if ((m = line.match(/^Score:\s*([\d.,]+)\s*\/100/i))) {
                current.score = Number(m[1].replace(',', '.'));
            }
        }
        return { narrative: narrative, total: total || entries.length, entries: entries };
    }

    function pickCandidates(parsed, limit) {
        const max = limit || 3;
        const byTicker = new Map(parsed.entries.map(function (e) { return [e.ticker, e]; }));
        const picked = [];
        const upper = parsed.narrative.toUpperCase();
        const re = /\b([A-Z]{4,5})\b/g;
        let match;
        while ((match = re.exec(upper)) !== null && picked.length < max) {
            const t = match[1];
            if (byTicker.has(t) && picked.indexOf(t) < 0) picked.push(t);
        }
        if (picked.length < max) {
            const ranked = parsed.entries.slice().sort(function (a, b) { return (b.score || 0) - (a.score || 0); });
            for (let i = 0; i < ranked.length && picked.length < max; i++) {
                if (picked.indexOf(ranked[i].ticker) < 0) picked.push(ranked[i].ticker);
            }
        }
        return picked.map(function (t) { return byTicker.get(t); }).filter(Boolean);
    }

    function narrativeFor(entry, narrative) {
        const flat = String(narrative || '').replace(/\s+/g, ' ').trim();
        const sentences = flat.match(/[^.!?]+[.!?]?/g) || [];
        const re = new RegExp('\\b' + entry.ticker + '\\b', 'i');
        return sentences.map(function (s) { return s.trim(); })
            .filter(function (s) { return re.test(s); }).slice(0, 3).join(' ');
    }

    function metricItems(entry) {
        const out = [];
        if (entry.score !== null) out.push('Skor ' + entry.score + '/100');
        if (entry.rsi) out.push('RSI ' + entry.rsi + (entry.rsiStatus ? ' (' + entry.rsiStatus + ')' : ''));
        if (entry.macd) out.push('MACD ' + entry.macd);
        if (entry.change) out.push(entry.change + ' hari ini');
        if (entry.signals.length) out.push('Sinyal: ' + entry.signals.join(', '));
        if (entry.support && entry.resistance) out.push('Support ' + entry.support + ' | Resistance ' + entry.resistance);
        return out;
    }

    function fallbackReason(entry) {
        const rsi = entry.rsi || 'N/A';
        const macd = entry.macd || 'N/A';
        const score = entry.score === null ? 'N/A' : entry.score + '/100';
        const volume = entry.signals.some(function (s) { return /volume/i.test(s); })
            ? 'akumulasi volume di atas rata-rata' : 'volume mengikuti rata-rata';
        return 'Terpilih karena kombinasi RSI sehat (' + rsi + ') dan ' + volume +
            ': skor ' + score + ', MACD ' + macd +
            '. RSI masih memberi ruang ekspansi sebelum batas jenuh sehingga momentum berpeluang berlanjut esok hari.';
    }

    /* ------------------------------------------------------------- RENDER --- */
    function makeEl(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    }
    function clearNode(node) { while (node.firstChild) node.removeChild(node.firstChild); }

    function setStatus(text, kind, detail) {
        const el = document.getElementById('sc-top3-status');
        if (!el) return;
        el.textContent = text;
        el.className = 'sc-top3-status' + (kind ? ' is-' + kind : '');
        if (detail) el.title = detail;
    }

    function buildReasonNodes(entry, narrative) {
        const frag = document.createDocumentFragment();
        const head = makeEl('div', 'sc-top3-reason-head');
        head.appendChild(makeEl('strong', null, entry.ticker));
        head.appendChild(makeEl('span', 'sc-top3-reason-name', entry.name || ''));
        frag.appendChild(head);
        frag.appendChild(makeEl('p', 'sc-top3-reason-text',
            narrativeFor(entry, narrative) || fallbackReason(entry)));
        const metrics = makeEl('div', 'sc-top3-metrics');
        metricItems(entry).forEach(function (label) { metrics.appendChild(makeEl('span', 'sc-top3-metric', label)); });
        if (metrics.childNodes.length) frag.appendChild(metrics);
        frag.appendChild(makeEl('p', 'sc-top3-disclaimer',
            'Bukan rekomendasi jual/beli. DYOR & gunakan manajemen risiko.'));
        return frag;
    }

    function renderResults(payload, asOf) {
        const host = document.getElementById('sc-top3-results');
        if (!host) return;
        clearNode(host);
        if (payload.dateKey !== wibParts().dateKey) {
            host.appendChild(makeEl('div', 'sc-top3-stale', 'DATA LAMA · ' + payload.dateKey));
        }
        const statusEl = document.getElementById('sc-top3-status');
        if (statusEl) {
            statusEl.title = (asOf || payload.asOfLabel || 'EOD') + ' · ' +
                payload.picks.length + ' saham · klik kode untuk alasan';
        }

        const chips = makeEl('div', 'sc-top3-chips');
        chips.setAttribute('role', 'group');
        chips.setAttribute('aria-label', 'Kode emiten rekomendasi');
        payload.picks.forEach(function (entry) {
            const chip = makeEl('button', 'sc-top3-chip', entry.ticker);
            chip.type = 'button';
            chip.setAttribute('aria-expanded', 'false');
            chip.title = 'Klik untuk melihat alasan pemilihan ' + entry.ticker;
            chips.appendChild(chip);
        });
        host.appendChild(chips);
        host.appendChild(makeEl('p', 'sc-top3-hint', 'Klik kode emiten untuk melihat alasan pemilihan.'));

        const reason = makeEl('div', 'sc-top3-reason');
        reason.hidden = true;
        reason.setAttribute('aria-live', 'polite');
        host.appendChild(reason);

        chips.addEventListener('click', function (ev) {
            const chip = ev.target.closest ? ev.target.closest('.sc-top3-chip') : null;
            if (!chip) return;
            const ticker = chip.textContent.trim();
            const entry = payload.picks.filter(function (p) { return p.ticker === ticker; })[0];
            if (!entry) return;
            Array.prototype.forEach.call(chips.querySelectorAll('.sc-top3-chip'), function (c) {
                c.classList.remove('is-active');
                c.setAttribute('aria-expanded', 'false');
            });
            if (host.dataset.activeTicker === ticker) {
                reason.hidden = true; clearNode(reason); host.dataset.activeTicker = '';
                return;
            }
            clearNode(reason);
            reason.appendChild(buildReasonNodes(entry, payload.narrative || ''));
            reason.hidden = false;
            chip.classList.add('is-active');
            chip.setAttribute('aria-expanded', 'true');
            host.dataset.activeTicker = ticker;
        });
    }

    /* --------------------------------------------------- BACKGROUND RUN --- */
    async function executeRun(w, scheduled) {
        const asOf = scheduled
            ? 'EOD 15:30 WIB · ' + w.dateKey
            : 'Manual ' + w.hhmm + ' WIB · ' + w.dateKey;
        setStatus('PROSES', 'busy', asOf + ' · menjalankan prompt…');

        let lastErr = null, raw = '';
        for (let attempt = 1; attempt <= RETRIES; attempt++) {
            try {
                const res = await fetch('/api/command', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message: PROMPT })
                });
                if (!res.ok) throw new Error('Server status ' + res.status);
                const data = await res.json();
                if (data && data.error) throw new Error(data.error);
                raw = (data && (data.response || data.message)) || '';
                if (parseScreening(raw).entries.length) break;
                lastErr = new Error('Blok screening tidak ditemukan pada respons AI');
                raw = '';
            } catch (e) {
                lastErr = e; raw = '';
            }
            if (attempt < RETRIES) {
                setStatus('PROSES ' + (attempt + 1) + '/' + RETRIES, 'busy', asOf);
                await sleep(RETRY_DELAY_MS);
            }
        }
        if (!raw) throw lastErr || new Error('Prompt gagal');

        const parsed = parseScreening(raw);
        const picks = pickCandidates(parsed, 3);
        if (!picks.length) throw new Error('Tidak ada kandidat yang bisa ditampilkan');

        const payload = {
            dateKey: w.dateKey, generatedAt: Date.now(), asOfLabel: asOf,
            scheduled: !!scheduled, total: parsed.total,
            narrative: parsed.narrative, picks: picks
        };
        writeJson(RESULT_KEY, payload);
        if (scheduled) doneDateKey = w.dateKey;
        renderResults(payload, asOf);
    }

    async function requestRun(scheduled) {
        if (running) return;
        running = true;
        const w = wibParts();
        try {
            if (scheduled) {
                if (!(await claimSlot(w))) return;
            } else {
                removeKey(CLAIM_KEY);
                writeJson(CLAIM_KEY, { dateKey: w.dateKey, at: Date.now(), tabId: TAB_ID });
            }
            await executeRun(w, scheduled);
        } catch (e) {
            // Gagal scheduled: kunci hari ini agar tidak retry tiap 3 menit.
            // Tombol TOP 3 EOD tetap bisa dipakai untuk retry manual.
            if (scheduled) doneDateKey = w.dateKey;
            setStatus('GAGAL', 'error',
                (e && e.message ? e.message : String(e)) + ' · klik tombol untuk ulang');
        } finally {
            running = false;
        }
    }

    function evaluate() {
        const w = wibParts();
        if (!shouldRun(w)) return;
        requestRun(true);
    }

    window.runScreenerTop3 = function () {
        const cached = readResult();
        if (cached) {
            renderResults(cached, cached.asOfLabel);
            setStatus(cached.picks.length + ' saham' +
                (cached.dateKey !== wibParts().dateKey ? ' · LAMA' : ''), 'ok',
                (cached.asOfLabel || cached.dateKey) + ' · klik kode untuk alasan');
            return;
        }
        requestRun(false);
    };

    /* ---------------------------------------------------------------- INIT --- */
    function init() {
        const cached = readResult();
        if (cached) {
            renderResults(cached, cached.asOfLabel);
            setStatus(cached.picks.length + ' saham' +
                (cached.dateKey !== wibParts().dateKey ? ' · LAMA' : ''), 'ok',
                (cached.asOfLabel || cached.dateKey) + ' · klik kode untuk alasan');
        } else {
            setStatus('MENUNGGU', 'idle', 'EOD 15:30 WIB · Senin–Jumat');
        }
        evaluate();
        window.setInterval(evaluate, CHECK_MS);
        document.addEventListener('visibilitychange', function () { if (!document.hidden) evaluate(); });
        window.addEventListener('focus', evaluate);
        window.addEventListener('storage', function (e) {
            if (e.key !== RESULT_KEY) return;
            const r = readResult();
            if (r) {
                renderResults(r, r.asOfLabel);
                setStatus(r.picks.length + ' saham', 'ok',
                    (r.asOfLabel || r.dateKey) + ' · klik kode untuk alasan');
            }
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();

    // Hook uji murni (tanpa DOM) untuk verifikasi jam & parser di Node.
    window.__SC_TOP3_TEST = {
        PROMPT: PROMPT, TRIGGER_SECONDS: TRIGGER_SECONDS,
        wibParts: wibParts, isDue: isDue, shouldRun: shouldRun,
        parseScreening: parseScreening, pickCandidates: pickCandidates,
        narrativeFor: narrativeFor, metricItems: metricItems, fallbackReason: fallbackReason
    };
})();
