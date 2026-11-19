#!/usr/bin/env python3
"""Uji default baru: layout ARCH + tema SLATE otomatis, tanpa parameter URL.

Skenario:
  1. Buka "/" apa adanya (seperti FIOS.app) → harus Arch + Slate.
  2. Klik tombol TEMA (pilihan eksplisit) → tema berpindah & ditandai eksplisit.
  3. Pindah ke classic → pilihan eksplisit pengguna DIHORMATI (tidak ditimpa).
  4. clearExplicit() → default per-layout kembali berlaku (classic→Neon, arch→Slate).
"""
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8402"
fails = []


def check(cond, ok, bad):
    print(("  OK   " if cond else "  FAIL ") + (ok if cond else bad))
    if not cond:
        fails.append(bad)


def goto_ready(pg, url, selector, timeout=25000):
    """Muat halaman; bila koneksi server FIOS ter-reset sesaat, coba sekali lagi.

    Server FIOS (launchd/ThreadingHTTPServer) sesekali menutup koneksi di tengah
    muat ketika sedang sibuk memproses orchestrator/screener — itu kondisi
    lingkungan, bukan cacat kode, jadi uji tidak boleh langsung menyimpulkan gagal.
    """
    for attempt in (1, 2):
        try:
            pg.goto(url, wait_until="load", timeout=60000)
            pg.wait_for_selector(selector, timeout=timeout)
            return True
        except Exception as e:
            print(f"  (info) muat ulang {attempt} untuk {url}: {str(e)[:70]}")
    return False


with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    ctx = b.new_context(viewport={"width": 1512, "height": 950})
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    def snap():
        return pg.evaluate("""() => ({
            layout: document.documentElement.getAttribute('data-layout'),
            theme: document.documentElement.getAttribute('data-theme'),
            archRoot: !!document.getElementById('arch-root'),
            explicit: (() => { try { return localStorage.getItem('fios_theme_explicit'); } catch (e) { return null; } })(),
            storedTheme: (() => { try { return localStorage.getItem('fios_theme'); } catch (e) { return null; } })(),
            storedLayout: (() => { try { return localStorage.getItem('fios_layout'); } catch (e) { return null; } })()
        })""")

    print("=== 1. BUKA \"/\" APA ADANYA (seperti FIOS.app) ===")
    goto_ready(pg, BASE + "/", "#arch-root")
    pg.wait_for_timeout(6000)
    s1 = snap()
    check(s1["layout"] == "arch", "layout default = ARCH tanpa parameter apa pun", f"layout = {s1['layout']}")
    check(s1["theme"] == "slate", "tema default = SLATE (otomatis mengikuti layout Arch)", f"tema = {s1['theme']}")
    check(s1["archRoot"], "#arch-root terbangun (design baru benar-benar tampil)", "#arch-root tidak ada")
    check(s1["explicit"] is None, "belum ada pilihan tema eksplisit (murni default)", f"flag eksplisit = {s1['explicit']}")
    pg.screenshot(path="/tmp/fios_default_arch.png")

    print("\n=== 2. KLIK TOMBOL TEMA (pilihan eksplisit) ===")
    pg.click("#arch-theme-btn")
    pg.wait_for_timeout(800)
    s2 = snap()
    check(s2["theme"] != "slate", f"tema berpindah setelah klik TEMA ({s2['theme']})", f"tema tidak berubah ({s2['theme']})")
    check(s2["explicit"] == "1", "pilihan ditandai eksplisit (fios_theme_explicit=1)", f"flag = {s2['explicit']}")

    print("\n=== 3. PIDAH KE CLASSIC: pilihan eksplisit HARUS dihormati ===")
    goto_ready(pg, BASE + "/?layout=classic", "#arch-layout-switch")
    pg.wait_for_timeout(5000)
    s3 = snap()
    check(s3["layout"] == "classic", "layout classic (via ?layout=classic)", f"layout = {s3['layout']}")
    check(s3["theme"] == s2["theme"], f"tema eksplisit '{s2['theme']}' tetap dipakai di classic",
          f"tema berubah dari '{s2['theme']}' menjadi '{s3['theme']}'")
    check(not s3["archRoot"], "classic tampil tanpa #arch-root", "#arch-root masih ada")
    check(pg.evaluate("() => !!document.querySelector('.fios-sidebar-footer #arch-layout-switch')"),
          "tombol ▦ ARCH tersedia di classic untuk kembali", "tombol ARCH tidak ada di classic")

    print("\n=== 4. clearExplicit() → default per-layout berlaku lagi ===")
    pg.evaluate("() => window.PulseTheme.clearExplicit()")
    goto_ready(pg, BASE + "/?layout=classic", "#arch-layout-switch")
    pg.wait_for_timeout(2500)
    s4 = snap()
    check(s4["theme"] == "neon", f"classic → default NEON ('{s4['theme']}')", f"tema = {s4['theme']}")
    goto_ready(pg, BASE + "/?layout=arch", "#arch-root")
    pg.wait_for_timeout(2500)
    s5 = snap()
    check(s5["theme"] == "slate", f"arch → default SLATE kembali ('{s5['theme']}')", f"tema = {s5['theme']}")

    check(not errs, "tanpa uncaught exception", f"exception: {errs[:3]}")
    b.close()

print("\n" + "=" * 58)
print(f"HASIL: {'SEMUA OK' if not fails else str(len(fails)) + ' GAGAL'}")
for f in fails:
    print("  FAIL " + f)
