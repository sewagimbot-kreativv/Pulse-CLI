#!/usr/bin/env python3
"""Uji tombol ganti layout: classic → ARCH (satu klik, tersimpan, lalu reload)."""
from playwright.sync_api import sync_playwright
import os

# Default 8402 = port yang dipakai FIOS.app (launchd com.fios.web).
BASE = os.getenv("FIOS_TEST_BASE", "http://127.0.0.1:8402")


def goto_ready(pg, url, selector, timeout=25000):
    """Muat halaman dengan satu percobaan ulang bila koneksi server ter-reset."""
    for attempt in (1, 2):
        try:
            pg.goto(url, wait_until="load", timeout=60000)
            pg.wait_for_selector(selector, timeout=timeout)
            return True
        except Exception as e:
            print(f"  (info) muat ulang {attempt} untuk {url}: {str(e)[:70]}")
    return False
fails = []


def check(cond, ok, bad):
    print(("  OK   " if cond else "  FAIL ") + (ok if cond else bad))
    if not cond:
        fails.append(bad)


with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    ctx = b.new_context(viewport={"width": 1512, "height": 950})
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    print("=== LAYOUT CLASSIC (dibuka seperti launcher: tanpa parameter) ===")
    goto_ready(pg, BASE + "/?layout=classic", "#arch-layout-switch")
    pg.wait_for_timeout(2500)
    st = pg.evaluate("""() => {
        const btn = document.getElementById('arch-layout-switch');
        const r = btn ? btn.getBoundingClientRect() : null;
        return {
            exists: !!btn,
            text: btn ? btn.textContent.trim() : '',
            visible: !!(r && r.width > 20 && r.height > 10),
            layout: document.documentElement.getAttribute('data-layout'),
            inSidebar: !!document.querySelector('.fios-sidebar-footer #arch-layout-switch')
        };
    }""")
    check(st["exists"], f"tombol ganti layout disuntikkan ke sidebar classic ('{st['text']}')", "tombol tidak ada")
    check(st["inSidebar"], "tombol berada di .fios-sidebar-footer (dekat tombol tema)", "tombol tidak di footer sidebar")
    check(st["visible"], "tombol terlihat (ukuran wajar)", "tombol tidak terlihat")
    check(st["layout"] == "classic", "layout awal = classic", f"layout awal = {st['layout']}")

    print("\n=== KLIK TOMBOL → LAYOUT ARCH ===")
    pg.click("#arch-layout-switch")
    # switchTo() melakukan location.replace() — tunggu kondisi, bukan sleep tetap.
    pg.wait_for_selector("#arch-root", timeout=25000)
    pg.wait_for_function("() => document.documentElement.getAttribute('data-layout') === 'arch'", timeout=25000)
    pg.wait_for_timeout(1500)
    after = pg.evaluate("""() => ({
        layout: document.documentElement.getAttribute('data-layout'),
        stored: (() => { try { return localStorage.getItem('fios_layout'); } catch (e) { return 'n/a'; } })(),
        archRoot: !!document.getElementById('arch-root'),
        classicBtn: !!document.getElementById('arch-classic-btn')
    })""")
    check(after["layout"] == "arch", "setelah klik, data-layout = arch", f"data-layout = {after['layout']}")
    check(after["stored"] == "arch", f"pilihan tersimpan di localStorage ('{after['stored']}')", f"localStorage = {after['stored']}")
    check(after["archRoot"], "#arch-root terbangun (layout arch benar-benar dimuat)", "#arch-root tidak ada")
    check(after["classicBtn"], "tombol CLASSIC tersedia di command bar arch sebagai jalan balik", "tombol CLASSIC tidak ada")
    pg.screenshot(path="/tmp/fios_switch_arch.png")

    print("\n=== KEMBALI KE CLASSIC LEWAT TOMBOL BAR ===")
    pg.click("#arch-classic-btn")
    pg.wait_for_selector("#arch-layout-switch", timeout=25000)
    pg.wait_for_function("() => document.documentElement.getAttribute('data-layout') === 'classic'", timeout=25000)
    pg.wait_for_timeout(1500)
    back = pg.evaluate("""() => ({
        layout: document.documentElement.getAttribute('data-layout'),
        archRoot: !!document.getElementById('arch-root'),
        pill: !!document.getElementById('arch-layout-switch')
    })""")
    check(back["layout"] == "classic", "kembali ke classic", f"data-layout = {back['layout']}")
    check(not back["archRoot"], "layout classic pulih tanpa #arch-root", "#arch-root masih ada")
    check(back["pill"], "tombol ARCH muncul lagi di classic", "tombol ARCH tidak muncul kembali")
    pg.screenshot(path="/tmp/fios_switch_back.png")

    check(not errs, "tanpa uncaught exception", f"exception: {errs[:3]}")
    b.close()

print("\n" + "=" * 58)
print(f"HASIL: {'SEMUA OK' if not fails else str(len(fails)) + ' GAGAL'}")
for f in fails:
    print("  FAIL " + f)
