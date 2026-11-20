"""Diagnosa mount Verdict Screener: apa yang dijalankan browser di 8402."""

import json
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8402/"


def main() -> int:
    logs: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: logs.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: logs.append(f"[pageerror] {e}"))
        page.on("requestfailed", lambda r: logs.append(f"[reqfail] {r.url} {r.failure}"))

        page.goto(BASE, wait_until="load", timeout=90_000)
        page.wait_for_timeout(4000)

        state = page.evaluate("""() => ({
            arch_ready: !!(window.PulseArch && window.PulseArch.isReady && window.PulseArch.isReady()),
            has_shell: !!window.PulseArchShell,
            has_adapter: !!window.PulseArchAdapter,
            has_vs_global: typeof window.PulseVerdictScreener,
            vs_init_type: window.PulseVerdictScreener ? typeof window.PulseVerdictScreener.init : null,
            slot_exists: !!document.getElementById('arch-screener-slot'),
            panel_exists: !!document.getElementById('arch-verdict-screener'),
            layout: document.documentElement.getAttribute('data-layout'),
            scripts: [...document.querySelectorAll('script[src]')]
                .map(s => s.getAttribute('src'))
                .filter(s => /verdict|bootstrap|arch\\//.test(s)),
        })""")
        browser.close()

    print(json.dumps({"state": state, "logs": logs[:25]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
