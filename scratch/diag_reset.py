"""Bedakan masalah server vs klien: muat 1 aset kecil berulang di Chromium."""

import json
import sys

from playwright.sync_api import sync_playwright


def main() -> int:
    out = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        fails: list[str] = []
        page.on("requestfailed", lambda r: fails.append(f"{r.url} {r.failure}"))
        page.goto("http://127.0.0.1:8402/css/arch/shell.css", wait_until="load", timeout=30_000)
        out["single_css_ok"] = page.evaluate("document.body !== null")

        # Muat 30 aset yang sama secara paralel dari halaman kosong.
        page.set_content(
            "<html><body>" + "".join(
                f'<img src="/css/arch/shell.css?n={i}">' for i in range(30)
            ) + "</body></html>"
        )
        page.wait_for_timeout(3000)
        out["parallel30_fails"] = len(fails)
        out["fail_sample"] = fails[:3]
        browser.close()
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
