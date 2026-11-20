#!/usr/bin/env python3
"""Uji runtime layout FIOS Arch (Playwright/Chromium headless).

Membuktikan Relocation Adapter benar-benar bekerja saat dieksekusi browser:
node produksi harus berada di dalam zona arch, chrome klasik tersembunyi,
dan seluruh modul panel terisi — tanpa console error.

Jalankan server lebih dulu:
    FIOS_PORT=8499 .venv/bin/python -m pulse.web.server &
    .venv/bin/python scratch/test_arch_layout_runtime.py
"""
import os
import sys
from playwright.sync_api import sync_playwright

# Port server FIOS yang aktif. Default 8402 = port yang dibuka FIOS.app
# (launchd com.fios.web). Override: FIOS_TEST_BASE=http://127.0.0.1:8499
BASE = os.getenv("FIOS_TEST_BASE", "http://127.0.0.1:8402")
fails, warns, checks = [], [], 0


def check(cond, ok_msg, fail_msg, soft=False):
    global checks
    checks += 1
    if cond:
        print("  OK   " + ok_msg)
    else:
        print(("  WARN " if soft else "  FAIL ") + fail_msg)
        (warns if soft else fails).append(fail_msg)


SNIFF_ARCH = """() => {
    const q = (x) => document.querySelector(x);
    const cs = (x) => { const e = q(x); return e ? getComputedStyle(e) : null; };
    const indentRow = q('#arch-ind > .chart-controls-row');
    return {
        layout: document.documentElement.getAttribute('data-layout'),
        archRoot: !!q('#arch-root'),
        barH: q('#arch-bar') ? q('#arch-bar').offsetHeight : 0,
        chartInArch: !!q('#arch-chartwrap > .chart-container-wrapper > #chart-container'),
        chartCanvas: document.querySelectorAll('#chart-container canvas').length,
        chartW: q('#chart-container') ? q('#chart-container').offsetWidth : 0,
        chartH: q('#chart-container') ? q('#chart-container').offsetHeight : 0,
        headerInArch: !!q('#arch-asset .chart-header'),
        tickerInputInBar: !!q('#arch-search-slot #ticker-input'),
        tfInBar: document.querySelectorAll('#arch-tf-slot .tf-btn').length,
        modeSwitchInDisplay: !!q('#arch-display #chart-mode-switch'),
        legendItems: document.querySelectorAll('#arch-ind .legend-item').length,
        levelsChip: !!q('#arch-chip-levels'),
        screenerBtn: !!q('#arch-screener-btn'),
        tickerBtnLegacy: !!q('#arch-ticker-btn'),
        bottomTabs: document.querySelectorAll('#arch-tabs .arch-tab').length,
        screenerTabLegacy: !!q('.arch-tab[data-arch-view="screener"]'),
        dockSlots: document.querySelectorAll('#arch-dock .arch-dock-slot').length,
        indentRowContents: indentRow ? getComputedStyle(indentRow).display : null,
        sidebarHidden: cs('.fios-sidebar') ? cs('.fios-sidebar').display === 'none' : false,
        wrapperHidden: cs('.fios-main-wrapper') ? cs('.fios-main-wrapper').display === 'none' : false,
        flowPanelHidden: cs('#flow-panel') ? cs('#flow-panel').display === 'none' : false,
        telCells: document.querySelectorAll('#arch-tel .arch-tel-cell').length,
        telObv: (q('#arch-tel-obv-v') || {}).textContent || '',
        telProv: (q('#arch-tel-prov-v') || {}).textContent || '',
        dockLevels: document.querySelectorAll('#arch-plan .arch-lvl').length,
        riskInput: !!q('#arch-risk-input'),
        aiInDock: !!q('#arch-dock #ai-assistant-card'),
        aiInReservoir: !!q('#arch-res-body #ai-assistant-card'),
        planInReservoir: !!q('#arch-res-body #arch-plan'),
        telAfterChart: (() => {
            const c = q('#arch-chartwrap');
            const t = q('#arch-tel');
            if (!c || !t) return null;
            return (c.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
        })(),
        railItems: document.querySelectorAll('#arch-rail-list .arch-rail-item').length,
        quickPill: !!q('#arch-quick'),
        reservoirKids: document.querySelectorAll('#arch-res-body > *').length,
        paletteMoved: !!q('#arch-overlays #cmd-palette-modal'),
        toastMoved: !!q('#arch-overlays #toast'),
        maxScroll: document.documentElement.scrollHeight - window.innerHeight,
        symText: ((q('#symbol-display') || {}).textContent || '').trim(),
        quickTicker: ((q('#arch-q-ticker') || {}).textContent || '').trim(),
        railActive: (() => { const e = q('#arch-rail-list .arch-rail-item.is-active'); return e ? e.getAttribute('data-ticker') : ''; })(),
        railTickers: [...document.querySelectorAll('#arch-rail-list .arch-rail-item')].map(e => e.getAttribute('data-ticker')),
        railVsTable: (() => {
            const tmap = {};
            document.querySelectorAll('#screener-matrix-tbody tr').forEach(tr => {
                const td = tr.querySelectorAll('td');
                if (td.length < 3) return;
                const t = (td[0].textContent || '').trim().toUpperCase().split(/\s+/)[0];
                if (/^[A-Z]{4}$/.test(t)) tmap[t] = (td[1].textContent || '').trim();
            });
            const out = {};
            document.querySelectorAll('#arch-rail-list .arch-rail-item').forEach(b => {
                const t = b.getAttribute('data-ticker');
                const num = (b.querySelector('.arch-rail-num') || {}).textContent || '';
                out[t] = { shown: num.replace(/\s+/g, ' ').trim(), table: tmap[t] || null };
            });
            return out;
        })(),
        hudText: ((q('#arch-hud-vals') || {}).textContent || '').trim(),
        barHasAnalytics: !!q('#arch-analytics-btn'),
        pillAnalytics: !!q('#arch-q-analytics'),
        wlRows: document.querySelectorAll('#arch-rail-list .arch-rail-item').length,
        wlDel: document.querySelectorAll('#arch-rail-list .arch-rail-del').length,
        wlUser: !!q('#arch-wl-count.is-user'),
        wlTools: !!q('#arch-wl-add') && !!q('#arch-wl-reset') && !!q('#arch-wl-input'),
        quotesMod: typeof (window.PulseArchQuotes && window.PulseArchQuotes.ensure),
        modalWatch: typeof (window.PulseArchModalWatch && window.PulseArchModalWatch.init),
        resLeftovers: ['#m3-omnibar', '.chart-card', '.market-tags-row'].filter(sel => !!document.querySelector('#arch-res-body ' + sel)),
        indGeom: (() => {
            const items = [...document.querySelectorAll('#arch-ind > .chart-controls-row > *, #arch-ind > .arch-chip-levels')];
            const tops = [...new Set(items.map(e => Math.round(e.getBoundingClientRect().top)))];
            const lefts = [...new Set(items.map(e => Math.round(e.getBoundingClientRect().left)))];
            return { n: items.length, rows: tops.length, cols: lefts.length };
        })()
    };
}"""


def test_arch(page, s):
    check(s["layout"] == "arch", "data-layout=arch diterapkan", f"data-layout={s['layout']}")
    check(s["archRoot"], "#arch-root dibangun", "#arch-root tidak ada")
    check(s["barH"] > 20, f"command bar terlihat ({s['barH']}px)", f"bar tinggi {s['barH']}px")
    check(s["chartInArch"], "RELOCATION OK: #chart-container produksi di dalam #arch-chartwrap",
          "chart-container tidak berada di zona arch")
    check(s["chartCanvas"] > 0, f"LightweightCharts merender {s['chartCanvas']} canvas",
          "canvas chart tidak ada (CDN/jaringan?)", soft=True)
    check(s["chartW"] > 400 and s["chartH"] > 150, f"chart mengisi zona ({s['chartW']}x{s['chartH']})",
          f"chart berukuran {s['chartW']}x{s['chartH']}", soft=True)
    check(s["headerInArch"], "asset header produksi (.chart-header) direlokasi", "header tidak direlokasi")
    check(s["tickerInputInBar"], "#ticker-input produksi berada di command bar", "#ticker-input tidak direlokasi")
    check(s["tfInBar"] == 5, f"5 tombol timeframe di bar ({s['tfInBar']})", f"tombol timeframe = {s['tfInBar']}")
    check(s["modeSwitchInDisplay"], "switch Tipe/Sumber indikator tetap hidup (chart-mode.js)", "switch mode hilang")
    check(s["legendItems"] == 7, f"7 chip indikator produksi ({s['legendItems']})", f"chip indikator = {s['legendItems']}")
    check(s["levelsChip"], "chip LEVELS (ke-8) dibuat", "chip LEVELS tidak ada")
    check(s["screenerBtn"] and not s["tickerBtnLegacy"],
          "tombol atas SCREENER menggantikan CARI EMITEN",
          "tombol SCREENER tidak ada / CARI EMITEN masih di bar")
    check(s["bottomTabs"] == 2 and not s["screenerTabLegacy"],
          f"tab bawah hanya TERMINAL/MULTI-TF ({s['bottomTabs']})",
          "tombol SCREENER bawah masih ada")
    check(s["dockSlots"] == 2, "dock punya 2 slot bergantian (decision & screener)",
          f"jumlah slot dock = {s['dockSlots']}")
    check(s["indentRowContents"] == "contents", "grid 4x2 aktif (wrapper chip = display:contents)",
          f"wrapper display={s['indentRowContents']}")
    check(s["sidebarHidden"], "sidebar klasik disembunyikan", "sidebar klasik masih tampil")
    check(s["wrapperHidden"], "wrapper klasik disembunyikan", "wrapper klasik masih tampil")
    check(s["flowPanelHidden"], "panel Flow klasik disembunyikan (anti duplikasi)", "panel Flow masih tampil")
    check(s["telCells"] == 6, f"telemetri 6 kolom terisi ({s['telCells']})", f"sel telemetri = {s['telCells']}")
    check(len(s["telObv"]) > 0, f"nilai OBV terisi: '{s['telObv']}'", "sel OBV kosong")
    check(len(s["telProv"]) > 0, f"nilai Provenance terisi: '{s['telProv']}'", "sel Provenance kosong")
    check(s["dockLevels"] == 4, f"level eksekusi 2x2 tetap ada di panel RENCANA (#arch-plan): {s['dockLevels']}",
          f"sel level = {s['dockLevels']}")
    check(s["riskInput"], "input Max Risk ada (ikut pindah ke panel rencana)", "input Max Risk tidak ada")
    check(s["aiInDock"], "dock kanan berisi AI Command Center (menggantikan decision bento)",
          "AI Command Center tidak berada di dock kanan")
    check(not s["aiInReservoir"], "AI Command Center tidak lagi berada di panel ANALITIK",
          "AI Command Center masih dobel di panel ANALITIK")
    check(s["telAfterChart"] is True, "telemetri 6-kolom berada di BAWAH chart",
          "telemetri masih di atas chart")
    check(s["railItems"] >= 6, f"watchlist rail terisi ({s['railItems']} emiten dari dropdown produksi)",
          f"rail hanya {s['railItems']} item")
    check(s["quickPill"], "quick-pill emiten ada", "quick-pill tidak ada")
    check(s["reservoirKids"] >= 5, f"panel ANALITIK menyimpan {s['reservoirKids']} blok klasik (tidak hilang)",
          f"reservoir hanya {s['reservoirKids']} blok")
    check(s["paletteMoved"], "command palette produksi tetap hidup (direlokasi)", "palette hilang")
    check(s["toastMoved"], "toast produksi tetap hidup", "toast hilang")
    check(s["maxScroll"] <= 4, f"zero-scroll terjaga (overflow {s['maxScroll']}px)",
          f"halaman masih bisa digulir {s['maxScroll']}px", soft=True)

    # --- perbaikan hasil review screenshot ---
    check(s["barH"] <= 56, f"command bar SATU baris ({s['barH']}px, target 38px)",
          f"command bar masih membungkus: {s['barH']}px")
    check(s["indGeom"]["n"] == 8 and s["indGeom"]["cols"] == 4 and s["indGeom"]["rows"] == 2,
          f"grid indikator tepat 4x2 ({s['indGeom']['n']} chip, {s['indGeom']['cols']} kolom x {s['indGeom']['rows']} baris)",
          f"grid indikator tidak 4x2: {s['indGeom']}")
    check(s["quickTicker"] == s["symText"] and s["symText"] != "",
          f"quick-pill sinkron dengan emiten aktif ('{s['quickTicker']}')",
          f"quick-pill '{s['quickTicker']}' != emiten aktif '{s['symText']}'")
    # Rail hanya berisi daftar cepat produksi. Bila emiten aktif tidak ada di
    # daftar itu, tidak ada item yang wajar disorot (perilaku benar).
    if s["symText"] in s["railTickers"]:
        check(s["railActive"] == s["symText"],
              f"rail menyorot emiten aktif ({s['railActive']})",
              f"rail menyorot '{s['railActive']}' padahal aktif '{s['symText']}'")
    else:
        check(s["railActive"] == "",
              f"emiten aktif '{s['symText']}' tidak ada di daftar cepat → rail tidak menyorot apa pun (benar)",
              f"rail menyorot '{s['railActive']}' yang bukan emiten aktif '{s['symText']}'")
    check("O --" not in s["hudText"] and any(ch.isdigit() for ch in s["hudText"]),
          f"HUD OHLCV terisi: {s['hudText'][:80]}",
          f"HUD masih kosong: {s['hudText'][:80]}")
    check("RSI --" not in s["hudText"], f"HUD RSI terisi dari snapshot produksi: {s['hudText'][:80]}",
          f"HUD RSI kosong padahal chip RSI ON: {s['hudText'][:80]}")

    # --- Panel ANALITIK dirapikan & tombol ANALITIK pindah ke floating pill ---
    check(not s["barHasAnalytics"], "ANALITIK sudah tidak lagi di command bar (sejajar TEMA)",
          "tombol ANALITIK masih menempel di command bar")
    check(s["pillAnalytics"], "ANALITIK tersedia di floating pill (bersebelahan Ganti Emiten)",
          "tombol ANALITIK tidak ada di pill")
    check(not s["resLeftovers"],
          "panel ANALITIK tanpa sisa cangkang kosong (#m3-omnibar / .chart-card / .market-tags-row)",
          f"masih ada sisa cangkang di reservoir: {s['resLeftovers']}")

    # --- Watchlist: dapat diedit, daftar default dari API server (async) ---
    check(s["wlTools"], "rail punya kontrol tambah/hapus/reset + input kode",
          "kontrol watchlist (＋/↺/input) tidak lengkap")
    check(not s["wlUser"],
          "kunjungan pertama memakai daftar dari SERVER (belum ditandai sebagai daftar pengguna)",
          "watchlist sudah bertanda daftar pengguna pada kunjungan pertama")

    # Daftar default diambil asinkron dari preset "watchlist" server → tunggu
    # sampai rail terisi sebelum membandingkan (bukan menilai snapshot awal).
    api_list = page.evaluate("""async () => {
        try {
            const r = await fetch('/api/screener/matrix?preset=watchlist&refresh=false');
            const j = await r.json();
            return ((j && j.results) || []).map(x => String(x.ticker || '').toUpperCase());
        } catch (e) { return []; }
    }""")
    rail_now = s["railTickers"]
    for _ in range(24):
        if api_list and set(rail_now) == set(api_list):
            break
        page.wait_for_timeout(500)
        rail_now = page.evaluate("() => [...document.querySelectorAll('#arch-rail-list .arch-rail-item')].map(e => e.getAttribute('data-ticker'))")

    check(len(rail_now) > 0 and page.evaluate("() => document.querySelectorAll('#arch-rail-list .arch-rail-del').length") == len(rail_now),
          f"setiap baris watchlist punya tombol hapus ({len(rail_now)} baris)",
          "rail kosong / tombol hapus tidak lengkap")
    if api_list:
        check(set(rail_now) == set(api_list),
              f"daftar watchlist default = preset 'watchlist' server ({len(api_list)} emiten: {', '.join(api_list[:5])}\u2026)",
              f"daftar tidak cocok API: rail={sorted(rail_now)} api={sorted(api_list)}")
        priced = page.evaluate("""() => [...document.querySelectorAll('#arch-rail-list .arch-rail-item')]
            .filter(e => { const n = e.querySelector('.arch-rail-num'); return n && n.textContent.indexOf('\\u2014') === -1; }).length""")
        check(priced >= max(1, len(api_list) - 1),
              f"harga rail terisi dari data server ({priced}/{len(api_list)})",
              f"terlalu banyak harga kosong: {priced}/{len(api_list)}")
    check(s["quotesMod"] == "function", "modul penyedia harga (quotes.js) termuat", "quotes.js tidak termuat")
    check(s["modalWatch"] == "function", "modul penghitung waktu modal termuat", "modal-watch.js tidak termuat")


def test_arch_interaction(page):
    print("\n  -- interaksi --")
    # JWT gate bisa membuka drawer Settings otomatis saat token kosong.
    # Tutup dulu agar klik chip tidak diblokir backdrop.
    page.evaluate("""() => {
        ['settings-backdrop', 'settings-drawer'].forEach(id => {
            var el = document.getElementById(id);
            if (el) el.classList.remove('active');
        });
    }""")

    levels_before = page.evaluate(
        "() => window.isPlanOverlayEnabled ? window.isPlanOverlayEnabled() : null"
    )
    page.click("#arch-chip-levels")
    levels_after = page.evaluate(
        "() => window.isPlanOverlayEnabled ? window.isPlanOverlayEnabled() : null"
    )
    check(levels_before is not None and levels_before != levels_after,
          f"chip LEVELS mengubah state overlay ({levels_before} → {levels_after})",
          "chip LEVELS tidak mengubah state overlay")
    check(("is-on" in (page.get_attribute("#arch-chip-levels", "class") or "")) == levels_after,
          "kelas is-on sinkron dengan state overlay", "kelas is-on tidak sinkron dengan state")
    page.click("#arch-chip-levels")  # kembalikan ke state awal

    kalman_before = page.evaluate(
        "() => !!window.activeIndicators && window.activeIndicators.kalman !== false"
    )
    levels_before_kalman = page.evaluate(
        "() => window.isPlanOverlayEnabled ? window.isPlanOverlayEnabled() : null"
    )
    page.click("#ind-kalman")
    kalman_after = page.evaluate(
        "() => !!window.activeIndicators && window.activeIndicators.kalman !== false"
    )
    levels_after_kalman = page.evaluate(
        "() => window.isPlanOverlayEnabled ? window.isPlanOverlayEnabled() : null"
    )
    check(kalman_before != kalman_after,
          f"chip KALMAN mengubah state independen ({kalman_before} → {kalman_after})",
          "chip KALMAN tidak merespons")
    check(levels_after_kalman == levels_before_kalman,
          "toggle KALMAN tidak mengubah state LEVELS (independen)",
          "toggle KALMAN ikut mengubah state LEVELS")
    # Nilai Fase Dow bergantung pada orchestrator (bisa lambat / gagal saat
    # upstream dibatasi). Tunggu sebentar; kegagalan pengisian bukan berarti
    # panel dimatikan — status itu memang jujur "—" bila data belum ada.
    try:
        page.wait_for_function(
            "() => { const e = document.getElementById('arch-tel-dow-v'); "
            "return e && e.textContent && e.textContent.trim() !== '\\u2014'; }",
            timeout=8000,
        )
    except Exception:
        pass
    tel = page.evaluate(
        """() => ({
            cells: document.querySelectorAll('#arch-tel .arch-tel-cell').length,
            dow: (document.getElementById('arch-tel-dow-v') || {}).textContent || '',
            prov: (document.getElementById('arch-tel-prov-d') || {}).textContent || ''
        })"""
    )
    check(tel["cells"] == 6,
          f"telemetri 6 kolom tetap tampil ({tel['cells']})",
          "telemetri tidak lengkap")
    check("Flow dinonaktifkan" not in tel["prov"],
          f"telemetri tidak punya status OFF: {tel['prov'][:60]}",
          f"telemetri masih bisa dimatikan: {tel['prov'][:60]}")
    check(tel["dow"].strip() not in ("", "\u2014"),
          f"nilai Fase Dow tetap terisi: {tel['dow'][:60]}",
          "nilai Fase Dow kosong setelah toggle KALMAN (orchestrator belum merespons)",
          soft=True)
    page.click("#ind-kalman")  # kembalikan KALMAN ke state awal

    before = page.evaluate("() => window.getChartMode()")
    page.keyboard.press("h")
    after = page.evaluate("() => window.getChartMode()")
    check(before != after, f"pintasan H mengubah tipe candle ({before} → {after})",
          f"pintasan H tidak bekerja ({before})")
    page.keyboard.press("h")

    page.keyboard.press("w")
    collapsed = page.evaluate("() => document.getElementById('arch-rail').classList.contains('is-collapsed')")
    check(collapsed, "pintasan W menyembunyikan rail (chart menyesuaikan via ResizeObserver)",
          "pintasan W tidak bekerja")
    page.keyboard.press("w")

    page.keyboard.press("/")
    focused = page.evaluate("() => document.activeElement && document.activeElement.id")
    check(focused == "ticker-input", f"pintasan / fokus ke kolom emiten ({focused})", f"fokus ada di {focused}")

    # Chip EMA ON → HUD EMA21 harus terisi dari snapshot chart.js (nol hitung ulang)
    page.click("#ind-ema")
    page.wait_for_timeout(1400)
    hud = page.evaluate("() => (document.getElementById('arch-hud-vals').textContent || '')")
    check("EMA21 --" not in hud, f"chip EMA ON → HUD EMA21 terisi: {hud[:80]}",
          f"HUD EMA21 masih kosong setelah chip ON: {hud[:80]}")
    page.click("#ind-ema")
    page.wait_for_timeout(300)

    # HUD ringkas saat LEVELS OFF — diuji setelah HUD benar-benar terbentuk.
    page.click("#arch-chip-levels")
    try:
        page.wait_for_function(
            "() => { const h = document.getElementById('chart-trade-hud'); "
            "return h && h.classList.contains('is-levels-off'); }",
            timeout=6000,
        )
    except Exception:
        pass
    hud_off = page.evaluate(
        """() => { const h = document.getElementById('chart-trade-hud');
            if (!h) return null;
            const rows = h.querySelector('.hud-rows');
            const foot = h.querySelector('.hud-foot');
            return { cls: h.classList.contains('is-levels-off'),
                     rows: rows ? getComputedStyle(rows).display : null,
                     foot: foot ? foot.textContent.trim() : '' }; }"""
    )
    if hud_off is None:
        # HUD hanya dibuat setelah data chart+orchestrator tersedia; saat
        # upstream dibatasi, kontrak tetap diverifikasi test statis.
        print("  (info) HUD plan belum terbentuk (data chart belum siap)")
    else:
        check(hud_off["cls"] and hud_off["rows"] == "none" and len(hud_off["foot"]) > 0,
              f"HUD LEVELS OFF ringkas, metrik tetap terbaca: {hud_off['foot'][:60]}",
              f"HUD LEVELS OFF masih penuh / metrik hilang ({hud_off})")
    page.click("#arch-chip-levels")  # kembalikan LEVELS ke state awal

    dock_w_before = page.evaluate(
        "() => { const d = document.getElementById('arch-dock');"
        " return d ? Math.round(d.getBoundingClientRect().width) : 0; }")
    page.click("#arch-screener-btn")
    page.wait_for_timeout(800)
    scr = page.evaluate("""() => {
        const dock = document.getElementById('arch-dock');
        const main = document.querySelector('.arch-main');
        const card = document.querySelector('#arch-screener-slot #screener-matrix-card');
        const ai = document.getElementById('ai-assistant-card');
        const chart = document.getElementById('chart-container');
        const dr = dock ? dock.getBoundingClientRect() : null;
        const mr = main ? main.getBoundingClientRect() : null;
        const chr = chart ? chart.getBoundingClientRect() : null;
        const rows = [...document.querySelectorAll('#screener-matrix-tbody tr')];
        const visibleCols = rows.length && rows[0].querySelectorAll('td').length
            ? [...rows[0].querySelectorAll('td')].filter(td => getComputedStyle(td).display !== 'none').length
            : 0;
        return {
            terminal: !!document.querySelector('#arch-view-terminal.is-active'),
            chartVisible: !!(chr && chr.width > 600),
            dockMode: !!(dock && dock.classList.contains('is-screener')),
            dockVisible: dock ? getComputedStyle(dock).display !== 'none' : false,
            dockWidth: dr ? Math.round(dr.width) : 0,
            card: !!card,
            preset: !!document.querySelector('#arch-screener-slot #screener-universe-select'),
            results: rows.length,
            visibleCols: visibleCols,
            aiHidden: ai ? getComputedStyle(ai.closest('.arch-dock-slot')).display === 'none' : false,
            sideBySide: !!(dr && mr && chr && dr.left >= mr.right - 2 && chr.right <= mr.right + 2)
        };
    }""")
    check(scr["terminal"] and scr["chartVisible"],
          f"chart tetap tampil di halaman yang sama (lebar {int(scr['chartVisible'])})",
          "chart ikut tertutup saat screener dibuka")
    # Dock boleh dilebarkan sedikit (--dock-w 345px) supaya kolom ACTION tidak
    # terpotong, tetapi lebarnya TIDAK boleh berubah saat berganti mode dan
    # harus tetap proporsional (tidak mendominasi chart).
    check(scr["dockMode"] and scr["dockVisible"] and 240 <= scr["dockWidth"] <= 360
          and scr["dockWidth"] == dock_w_before,
          f"screener menggantikan isi dock tanpa mengubah lebar ({scr['dockWidth']}px)",
          f"dock tidak masuk mode screener / melebar: {scr} (sebelum {dock_w_before}px)")
    check(scr["card"] and scr["preset"], "preset + hasil screener ada di dock",
          f"kartu/preset screener tidak ada: {scr}")
    check(scr["aiHidden"], "panel decision tersembunyikan saat screener aktif",
          "panel decision masih tampil bersama screener")
    check(scr["sideBySide"], "screener bersebelahan dengan chart (tanpa overlap)",
          f"screener tidak bersebelahan dengan chart: {scr}")
    check(scr["visibleCols"] == 4,
          f"tabel screener ringkas 4 kolom di dock (dapat {scr['visibleCols']})",
          f"kolom tabel tidak ringkas: {scr['visibleCols']}")
    check(scr["results"] > 0, "tabel hasil screener terisi",
          f"baris hasil = {scr['results']}", soft=True)

    page.click("#arch-screener-btn")  # klik lagi → kembali ke decision
    page.wait_for_timeout(400)
    back = page.evaluate(
        """() => { const d = document.getElementById('arch-dock');
            const ai = document.getElementById('ai-assistant-card');
            return { mode: !d.classList.contains('is-screener'),
                     ai: ai ? getComputedStyle(ai.closest('.arch-dock-slot')).display !== 'none' : false,
                     chart: !!document.querySelector('#arch-view-terminal.is-active') }; }"""
    )
    check(back["mode"] and back["ai"] and back["chart"],
          "klik kedua SCREENER kembali ke panel decision + chart",
          f"tidak bisa kembali ke decision: {back}")

    page.click("#arch-screener-btn")
    page.wait_for_timeout(300)
    page.click('[data-arch-toggle="dock"]')
    page.wait_for_timeout(300)
    via_decision = page.evaluate(
        "() => !document.getElementById('arch-dock').classList.contains('is-screener')"
    )
    check(via_decision, "tombol DECISION saat screener aktif kembali ke decision",
          "tombol DECISION tidak mengembalikan panel decision")

    page.click("#arch-q-analytics")
    page.wait_for_timeout(400)
    res_open = page.evaluate("() => document.getElementById('arch-reservoir').classList.contains('is-open')")
    check(res_open, "tombol ANALITIK di pill membuka panel klasik", "panel ANALITIK tidak terbuka")
    res_info = page.evaluate("""() => {
        const body = document.getElementById('arch-res-body');
        const plan = document.getElementById('arch-plan');
        const kids = [...body.children];
        const bodyW = body.getBoundingClientRect().width;
        const planW = plan ? plan.getBoundingClientRect().width : 0;
        return {
            kids: kids.length,
            planVisible: !!(plan && plan.getBoundingClientRect().height > 80),
            planLevels: plan ? plan.querySelectorAll('.arch-lvl').length : 0,
            planPct: bodyW ? Math.round(planW / bodyW * 100) : 0,
            aiInDock: !!document.querySelector('#arch-dock #ai-assistant-card'),
            aiHeight: (() => { const ai = document.querySelector('#arch-dock #ai-assistant-card'); return ai ? Math.round(ai.getBoundingClientRect().height) : 0; })(),
            trailingGap: body.scrollHeight - kids.reduce((a, el) => a + el.getBoundingClientRect().height, 0)
        };
    }""")
    check(res_info["kids"] >= 4, f"panel analitik berisi {res_info['kids']} blok nyata (bukan cangkang kosong)",
          f"panel analitik hanya {res_info['kids']} blok")
    check(res_info["planVisible"], "blok RENCANA EKSEKUSI tampil di panel analitik (tidak hilang dari dock)", 
          "blok rencana tidak tampil di panel analitik")
    check(res_info["planLevels"] == 4, f"level eksekusi tetap lengkap di panel rencana ({res_info['planLevels']}/4)",
          f"level di panel rencana = {res_info['planLevels']}")
    check(res_info["planPct"] >= 98, f"blok rencana lebar penuh {res_info['planPct']}% (tanpa kolom kosong)",
          f"blok rencana hanya {res_info['planPct']}% lebar")
    check(res_info["aiInDock"] and res_info["aiHeight"] > 200,
          f"AI Command Center mengisi dock kanan (tinggi {res_info['aiHeight']}px)",
          f"AI di dock terlalu pendek ({res_info['aiHeight']}px) / tidak ada")
    check(res_info["trailingGap"] < 320, f"tidak ada ruang kosong besar di bawah panel (gap {res_info['trailingGap']}px)",
          f"masih ada ruang kosong {res_info['trailingGap']}px di bawah panel")
    page.screenshot(path="/tmp/fios_reservoir.png")
    print("  screenshot: /tmp/fios_reservoir.png")
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)

    # Pintasan A diiklankan di footer → wajib benar-benar bekerja.
    page.keyboard.press("a")
    page.wait_for_timeout(350)
    res_a = page.evaluate("() => document.getElementById('arch-reservoir').classList.contains('is-open')")
    check(res_a, "pintasan [A] membuka panel analitik (sesuai footer)", "pintasan [A] tidak membuka panel")
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)


def test_arch_rail_click(page):
    """Uji end-to-end: klik rail harus memindahkan emiten lewat selectQuickStock()."""
    print("\n  -- uji end-to-end ganti emiten dari rail --")
    target = page.evaluate("""() => {
        const e = document.querySelector('#arch-rail-list .arch-rail-item');
        return e ? e.getAttribute('data-ticker') : '';
    }""")
    if not target:
        check(False, "", "rail kosong — uji klik dilewati")
        return
    page.click("#arch-rail-list .arch-rail-item")
    page.wait_for_timeout(6000)
    state = page.evaluate("""() => ({
        sym: (document.getElementById('symbol-display').textContent || '').trim(),
        quick: (document.getElementById('arch-q-ticker').textContent || '').trim(),
        railActive: (() => { const e = document.querySelector('#arch-rail-list .arch-rail-item.is-active'); return e ? e.getAttribute('data-ticker') : ''; })()
    })""")
    check(state["sym"] == target, f"klik rail memindahkan emiten ke {target} (selectQuickStock produksi)",
          f"klik rail tidak berpindah (masih '{state['sym']}', target {target})")
    check(state["quick"] == target, f"quick-pill ikut sinkron ({state['quick']})",
          f"quick-pill '{state['quick']}' tidak sinkron dengan '{target}'")
    check(state["railActive"] == target, f"rail menyorot emiten baru ({state['railActive']})",
          f"rail menyorot '{state['railActive']}' bukan '{target}'")


def test_watchlist_edit(page):
    print("\n  -- watchlist dapat diedit (tambah / hapus / reset) --")
    before = page.evaluate("() => document.querySelectorAll('#arch-rail-list .arch-rail-item').length")

    page.click("#arch-wl-add")
    page.fill("#arch-wl-input", "AB")
    page.keyboard.press("Enter")
    page.wait_for_timeout(700)
    bad = page.evaluate("() => document.querySelectorAll('#arch-rail-list .arch-rail-item').length")
    check(bad == before, f"kode tidak valid (AB) ditolak — jumlah tetap {bad}", f"kode tidak valid ikut masuk ({bad})")

    page.fill("#arch-wl-input", "ANTM")
    page.keyboard.press("Enter")
    page.wait_for_timeout(3500)
    st = page.evaluate("""() => {
        const rows = [...document.querySelectorAll('#arch-rail-list .arch-rail-item')];
        const an = rows.find(e => e.getAttribute('data-ticker') === 'ANTM');
        return {
            rows: rows.length,
            has: !!an,
            price: an ? an.querySelector('.arch-rail-num').textContent.replace(/\\s+/g, ' ').trim() : '',
            stored: (() => { try { return localStorage.getItem('fios_arch_watchlist_v1'); } catch (e) { return null; } })(),
            userMark: !!document.querySelector('#arch-wl-count.is-user'),
            addRowOpen: !document.querySelector('#arch-wl-add-row').hasAttribute('hidden')
        };
    }""")
    check(st["has"], "emiten ANTM ditambahkan ke watchlist", "ANTM tidak masuk watchlist")
    check(st["rows"] == before + 1, f"jumlah baris bertambah ({before} \u2192 {st['rows']})", f"jumlah baris aneh: {st['rows']}")
    check(bool(st["stored"]) and "ANTM" in st["stored"], f"daftar tersimpan di localStorage ({st['stored']})", "daftar tidak tersimpan")
    check(st["userMark"], "daftar ditandai sebagai daftar pengguna (dapat diedit)", "penanda daftar pengguna tidak muncul")
    check(not st["addRowOpen"], "baris input tertutup setelah berhasil disimpan", "baris input masih terbuka")
    print(f"     harga ANTM: {st['price'] or '(kosong)'}")

    page.reload(wait_until="load")
    page.wait_for_selector("#arch-root", timeout=20000)
    page.wait_for_timeout(3000)
    persisted = page.evaluate("""() => [...document.querySelectorAll('#arch-rail-list .arch-rail-item')].some(e => e.getAttribute('data-ticker') === 'ANTM')""")
    check(persisted, "watchlist bertahan setelah reload halaman (localStorage)", "ANTM hilang setelah reload")

    page.hover('#arch-rail-list .arch-rail-item[data-ticker="ANTM"]')
    page.click('#arch-rail-list .arch-rail-item[data-ticker="ANTM"] .arch-rail-del')
    page.wait_for_timeout(1200)
    removed = page.evaluate("""() => ![...document.querySelectorAll('#arch-rail-list .arch-rail-item')].some(e => e.getAttribute('data-ticker') === 'ANTM')""")
    check(removed, "ANTM dihapus lewat tombol \u00D7 pada barisnya", "ANTM masih ada setelah dihapus")

    page.click("#arch-wl-reset")
    page.wait_for_timeout(1500)
    rst = page.evaluate("""() => ({
        userMark: !!document.querySelector('#arch-wl-count.is-user'),
        rows: document.querySelectorAll('#arch-rail-list .arch-rail-item').length
    })""")
    check(not rst["userMark"], f"tombol \u21BA mengembalikan daftar ke sumber server ({rst['rows']} baris)", "reset tidak mengembalikan ke daftar server")


def test_screener_modals(page):
    print("\n  -- funnel & radar: umpan balik progres --")
    page.click("#arch-screener-btn")
    page.wait_for_timeout(1200)

    page.click("#funnel-swing-btn")
    page.wait_for_timeout(2600)
    el = page.evaluate("""() => {
        const m = document.getElementById('funnel-modal');
        const b = m ? m.querySelector('.arch-modal-elapsed') : null;
        return {
            open: !!m && m.style.display === 'flex',
            text: b ? b.textContent.trim() : '',
            level: b ? b.getAttribute('data-level') : ''
        };
    }""")
    check(el["open"], "modal Funnel Swing terbuka saat tombol diklik", "modal funnel tidak terbuka")
    check(bool(el["text"]),
          f"penghitung waktu tampil di kepala modal ({el['text']!r}) — proses panjang tidak lagi tampak macet",
          "penghitung waktu tidak muncul")
    page.wait_for_timeout(2200)
    el2 = page.evaluate("() => { const b = document.querySelector('#funnel-modal .arch-modal-elapsed'); return b ? b.textContent.trim() : ''; }")
    check(el2 != el["text"], f"penghitung waktu berjalan ({el['text']!r} \u2192 {el2!r})", f"penghitung waktu tidak berjalan (tetap {el2!r})")
    page.screenshot(path="/tmp/fios_funnel.png")
    page.evaluate("() => window.closeFunnelModal && window.closeFunnelModal()")
    page.wait_for_timeout(400)

    page.click("#scalper-radar-btn")
    page.wait_for_timeout(2600)
    rl = page.evaluate("""() => {
        const m = document.getElementById('scalper-radar-modal');
        const b = m ? m.querySelector('.arch-modal-elapsed') : null;
        const c = document.getElementById('scalper-radar-content');
        return {
            open: !!m && m.style.display === 'flex',
            badge: b ? b.textContent.trim() : '',
            head: (c ? c.textContent : '').trim().slice(0, 120)
        };
    }""")
    check(rl["open"], "modal Radar Scalper terbuka", "modal radar tidak terbuka")
    check(bool(rl["badge"]), f"penghitung waktu tampil di radar ({rl['badge']!r})", "penghitung waktu radar tidak muncul")
    print(f"     isi radar: {' '.join(rl['head'].split())}")
    page.evaluate("() => window.closeScalperRadarModal && window.closeScalperRadarModal()")
    page.click("#arch-screener-btn")  # tutup screener → decision
    page.wait_for_timeout(400)


def main():
    errors, page_errors = [], []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ==================== LAYOUT ARCH ====================
        print("\n=== LAYOUT ARCH (?layout=arch) ===")
        ctx = browser.new_context(viewport={"width": 1512, "height": 950})
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(BASE + "/?layout=arch&ticker=IHSG", wait_until="load", timeout=60000)
        # Watchlist rail diisi asinkron dari API; tunggu terisi sebelum SNIFF_ARCH
        # supaya pemeriksaan tidak menilai snapshot awal yang masih kosong.
        try:
            page.wait_for_function(
                "() => document.querySelectorAll('#arch-rail-list .arch-rail-item').length > 0",
                timeout=10000,
            )
        except Exception:
            pass
        try:
            page.wait_for_selector("#arch-root", timeout=20000)
        except Exception:
            # Server FIOS sesekali ter-reset saat sibuk (ERR_CONNECTION_RESET) →
            # satu kali muat ulang, bukan dianggap kegagalan kode.
            print("  (info) #arch-root belum tampil — memuat ulang halaman sekali")
            page.goto(BASE + "/?layout=arch&ticker=IHSG", wait_until="load", timeout=60000)
            page.wait_for_selector("#arch-root", timeout=25000)
        page.wait_for_timeout(4000)  # beri waktu orchestrator & chart produksi
        test_arch(page, page.evaluate(SNIFF_ARCH))
        test_arch_interaction(page)
        page.screenshot(path="/tmp/fios_arch.png")
        print("  screenshot: /tmp/fios_arch.png")
        test_arch_rail_click(page)
        test_watchlist_edit(page)
        test_screener_modals(page)

        # ==================== REGRESI CLASSIC ====================
        print("\n=== REGRESI LAYOUT CLASSIC (?layout=classic) ===")
        ctx2 = browser.new_context(viewport={"width": 1512, "height": 950})
        p2 = ctx2.new_page()
        p2.on("pageerror", lambda e: page_errors.append("classic: " + str(e)))
        p2.goto(BASE + "/?layout=classic&ticker=BBCA", wait_until="load", timeout=60000)
        for attempt in (1, 2):
            try:
                p2.wait_for_function("() => document.documentElement.getAttribute('data-layout') === 'classic'", timeout=20000)
                break
            except Exception as e:
                print(f"  (info) muat ulang classic {attempt}: {str(e)[:70]}")
                p2.goto(BASE + "/?layout=classic&ticker=BBCA", wait_until="load", timeout=60000)
        p2.wait_for_timeout(3000)
        c = p2.evaluate("""() => {
            const q = (x) => document.querySelector(x);
            const cs = (x) => { const e = q(x); return e ? getComputedStyle(e) : null; };
            return {
                layout: document.documentElement.getAttribute('data-layout'),
                archRoot: !!q('#arch-root'),
                wrapperVisible: cs('.fios-main-wrapper') ? cs('.fios-main-wrapper').display !== 'none' : false,
                sidebarVisible: cs('.fios-sidebar') ? cs('.fios-sidebar').display !== 'none' : false,
                themeLabel: q('#sidebar-theme-label') ? q('#sidebar-theme-label').textContent : '',
                chartCanvas: document.querySelectorAll('#chart-container canvas').length,
                chartInCard: !!q('.chart-card .chart-container-wrapper > #chart-container')
            };
        }""")
        check(c["layout"] == "classic", "data-layout=classic", f"data-layout={c['layout']}")
        check(not c["archRoot"], "tidak ada #arch-root di classic", "#arch-root muncul di classic")
        check(c["wrapperVisible"], "wrapper klasik terlihat kembali", "wrapper klasik tetap tersembunyi")
        check(c["sidebarVisible"], "sidebar klasik terlihat", "sidebar klasik tersembunyi")
        check(c["chartInCard"], "chart tetap di dalam .chart-card (tanpa relokasi)", "chart tidak di .chart-card")
        check(c["chartCanvas"] > 0, f"chart classic merender ({c['chartCanvas']} canvas)",
              "chart classic tidak render", soft=True)
        check(any(k in (c["themeLabel"] or "") for k in ("Neon", "Yellow", "Earthy", "Slate")),
              f"label tema produksi berfungsi: '{c['themeLabel']}'", f"label tema aneh: {c['themeLabel']}")
        p2.screenshot(path="/tmp/fios_classic.png")
        print("  screenshot: /tmp/fios_classic.png")

        browser.close()

    # ==================== CONSOLE ERROR ====================
    print("\n=== CONSOLE ERROR ===")
    ignorable = ("favicon", "Failed to load resource", "net::ERR", "404",
                 # Kondisi data/jaringan yang dilaporkan produksi sendiri (bukan
                 # cacat layout): simbol tanpa data historis & fetch radar yang
                 # melewati batas 15 detik milik screener.js.
                 "No historical data found", "AbortError", "Scalper radar fetch error")
    real_err = [e for e in errors if not any(i in e for i in ignorable)]
    check(not real_err, f"tidak ada console error berarti ({len(errors)} pesan mentah)",
          f"{len(real_err)} console error: {real_err[:5]}")
    check(not page_errors, "tidak ada uncaught exception", f"{len(page_errors)} exception: {page_errors[:5]}")
    if errors:
        print(f"  (info) pesan konsol: {errors[:4]}")

    print("\n" + "=" * 62)
    print(f"HASIL: {checks - len(fails) - len(warns)} OK · {len(warns)} WARN · {len(fails)} FAIL")
    for f in fails:
        print("  FAIL " + f)
    for w in warns:
        print("  WARN " + w)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
