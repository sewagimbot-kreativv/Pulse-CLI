"""Diagnosa tombol Sumopod 'Detecting...': apakah settings.js termuat & apa yang terjadi saat diklik."""

import json
import sys

from playwright.sync_api import sync_playwright


def main() -> int:
    out: dict = {}
    fails: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("requestfailed", lambda r: fails.append(f"{r.url} {r.failure}"))
        page.on("pageerror", lambda e: fails.append(f"pageerror: {e}"))

        page.goto("http://127.0.0.1:8402/", wait_until="load", timeout=90_000)
        page.wait_for_timeout(3000)

        out["fetchSumopodModels_defined"] = page.evaluate(
            "typeof window.fetchSumopodModels === 'function'"
        )
        out["settings_script_loaded"] = page.evaluate(
            "[...document.scripts].some(s => (s.src||'').includes('settings.js'))"
        )

        # Klik tombol Detect seperti pengguna (lewat DOM agar tidak terhalang overlay).
        page.evaluate("document.getElementById('settings-backdrop')?.classList.remove('active')")
        page.evaluate("document.getElementById('detect-sumopod-btn')?.click()")
        page.wait_for_timeout(4000)
        out["btn_text_after_4s"] = page.evaluate(
            "document.getElementById('detect-sumopod-btn')?.textContent.trim()"
        )
        out["btn_disabled_after_4s"] = page.evaluate(
            "document.getElementById('detect-sumopod-btn')?.disabled"
        )
        out["failures"] = fails[:8]
        browser.close()

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
