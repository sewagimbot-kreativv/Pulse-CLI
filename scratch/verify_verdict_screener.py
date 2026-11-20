"""Verifikasi visual Verdict Screener di 8402 (Playwright, Chromium headless).

Memeriksa apa yang benar-benar dilihat pengguna: panel ada di dalam dock
screener, terisi baris BUY/WAIT/AVOID, tidak ada error JS, dan screenshot
disimpan untuk ditinjau.
"""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8402/"
OUT = Path("/tmp/verdict_screener_check.png")


def main() -> int:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.error: {m.text}")
                if m.type == "error" else None)

        page.goto(BASE, wait_until="load", timeout=60_000)
        # Slot ada di DOM sejak awal, tetapi dock default ke mode DECISION
        # (slot screener disembunyikan). Tutup drawer pengaturan yang menghalangi,
        # lalu buka mode SCREENER lewat tombol yang sama seperti pengguna.
        page.wait_for_selector("#arch-screener-btn", state="attached", timeout=20_000)
        page.evaluate("""() => {
            const b = document.getElementById('settings-backdrop');
            if (b) b.classList.remove('active');
            const btn = document.getElementById('arch-screener-btn');
            if (btn) btn.click();
        }""")
        page.wait_for_selector("#arch-screener-slot", state="visible", timeout=20_000)
        try:
            page.wait_for_selector("#arch-verdict-screener .vs-row", timeout=120_000)
        except Exception:
            pass

        info = page.evaluate("""() => {
            const host = document.getElementById('arch-verdict-screener');
            const slot = document.getElementById('arch-screener-slot');
            const rows = host ? host.querySelectorAll('.vs-row') : [];
            const badges = [...rows].map(r => ({
                ticker: r.querySelector('.vs-ticker')?.textContent,
                verdict: r.querySelector('.vs-badge')?.textContent.trim(),
            }));
            const r = host ? host.getBoundingClientRect() : null;
            return {
                panel_exists: !!host,
                panel_inside_slot: !!(host && slot && slot.contains(host)),
                panel_visible: !!(r && r.width > 0 && r.height > 0),
                panel_box: r ? {x: Math.round(r.x), y: Math.round(r.y),
                                w: Math.round(r.width), h: Math.round(r.height)} : null,
                progress: document.getElementById('vs-progress')?.textContent,
                row_count: rows.length,
                sample: badges.slice(0, 8),
                dock_is_screener: !!document.querySelector('.arch-dock.is-screener'),
            };
        }""")

        host = page.query_selector("#arch-verdict-screener")
        if host:
            host.scroll_into_view_if_needed()
            host.screenshot(path=str(OUT))

        browser.close()

    print(json.dumps({"info": info, "screenshot": str(OUT), "errors": errors[:10]},
                     ensure_ascii=False, indent=2))

    ok = info.get("panel_exists") and info.get("panel_inside_slot") \
        and info.get("panel_visible") and info.get("row_count", 0) > 0
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
