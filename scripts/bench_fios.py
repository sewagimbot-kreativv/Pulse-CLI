#!/usr/bin/env python
"""Baseline / benchmark endpoint FIOS web.

Menjalankan server pada port terpisah (default 8401) dengan instrumentasi
`sitecustomize`, sehingga dapat menghitung:
  - panggilan yfinance (`Ticker.history`, `Ticker.get_info`)
  - panggilan Stockbit (broker summary / historical / keystats)
  - panggilan LLM (`AIClient.chat`) beserta ukuran prompt (karakter)

Pemakaian:
    .venv/bin/python scripts/bench_fios.py --label baseline
    .venv/bin/python scripts/bench_fios.py --label run2 --port 8402
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROBE_DIR = Path("/tmp/fios_probe")
PROBE_LOG = Path("/tmp/fios_probe_calls.log")
REPORT_DIR = ROOT / "data" / "reports"

SITECUSTOMIZE = r'''
import os

_LOG = os.environ.get("FIOS_PROBE_LOG")


def _note(line):
    if not _LOG:
        return
    try:
        with open(_LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


if _LOG:
    try:
        import yfinance as _yf

        _orig_history = _yf.Ticker.history

        def _history(self, *a, **k):
            _note("yf.history")
            return _orig_history(self, *a, **k)

        _yf.Ticker.history = _history

        _orig_info = _yf.Ticker.get_info

        def _get_info(self, *a, **k):
            _note("yf.info")
            return _orig_info(self, *a, **k)

        _yf.Ticker.get_info = _get_info
    except Exception:
        pass

    try:
        from pulse.core.data.stockbit import StockbitClient

        for _name in ("fetch_broker_summary", "fetch_historical", "get_company_keystats"):
            _orig = getattr(StockbitClient, _name, None)
            if _orig is None:
                continue

            def _wrap(orig=_orig, name=_name):
                def _inner(self, *a, **k):
                    _note("stockbit." + name)
                    return orig(self, *a, **k)

                return _inner

            setattr(StockbitClient, _name, _wrap())
    except Exception:
        pass

    try:
        from pulse.ai.client import AIClient

        _orig_chat = AIClient.chat

        async def _chat(self, message, system_prompt=None, use_history=True, **k):
            chars = len(message or "") + len(system_prompt or "")
            hist = len(getattr(self, "_conversation_history", []) or [])
            _note(f"llm.chat chars={chars} history_msgs={hist}")
            return await _orig_chat(
                self, message, system_prompt=system_prompt,
                use_history=use_history, **k,
            )

        AIClient.chat = _chat
    except Exception:
        pass
'''


def build_probe() -> None:
    PROBE_DIR.mkdir(parents=True, exist_ok=True)
    (PROBE_DIR / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    PROBE_LOG.write_text("", encoding="utf-8")


def wait_ready(port: int, timeout: float = 90.0) -> float:
    started = time.perf_counter()
    deadline = started + timeout
    url = f"http://127.0.0.1:{port}/"
    while time.perf_counter() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return (time.perf_counter() - started) * 1000
        except Exception:
            time.sleep(0.2)
    raise SystemExit(f"Server tidak siap dalam {timeout}s")


def call(port: int, path: str, payload: dict | None = None, timeout: float = 240.0):
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = exc.code
    except Exception as exc:
        return {"status": 0, "error": str(exc), "ms": (time.perf_counter() - start) * 1000}
    elapsed = (time.perf_counter() - start) * 1000
    parsed = None
    try:
        parsed = json.loads(body.decode("utf-8"))
    except Exception:
        parsed = None
    return {"status": status, "ms": elapsed, "json": parsed, "bytes": len(body)}


def probe_slice(offset: int) -> dict:
    text = PROBE_LOG.read_text(encoding="utf-8", errors="ignore")[offset:]
    counts: dict[str, int] = {}
    llm_chars = 0
    llm_hist = 0
    for line in text.splitlines():
        key = line.split(" ")[0]
        counts[key] = counts.get(key, 0) + 1
        if key == "llm.chat":
            try:
                llm_chars += int(line.split("chars=")[1].split()[0])
            except Exception:
                pass
            try:
                llm_hist += int(line.split("history_msgs=")[1].split()[0])
            except Exception:
                pass
    return {"calls": counts, "llm_chars": llm_chars, "llm_history_msgs": llm_hist}


def measure(port: int, name: str, path: str, payload: dict | None = None) -> dict:
    offset = PROBE_LOG.stat().st_size
    res = call(port, path, payload)
    res["name"] = name
    res["probe"] = probe_slice(offset)
    body = res.get("json")
    ok = res.get("status") == 200 and (not isinstance(body, dict) or body.get("success", True))
    res["ok"] = bool(ok)
    if not ok and isinstance(body, dict):
        res["error_detail"] = body.get("error")
    elif not ok:
        res["error_detail"] = res.get("error")
    return res


def fmt(res: dict) -> str:
    calls = res["probe"]["calls"]
    detail = ", ".join(f"{k}={v}" for k, v in sorted(calls.items())) or "-"
    llm = res["probe"].get("llm_chars") or 0
    extra = f" llm_chars={llm}" if llm else ""
    status = "" if res["ok"] else f"  <-- GAGAL ({res.get('error_detail')})"
    return f"{res['ms']:8.0f} ms  {res['name']:<46} [{detail}{extra}]{status}"


def chat_text(res: dict) -> str:
    body = res.get("json") or {}
    text = (body.get("response") or "").strip().replace("\n", " ")
    return text[:160]


def run_suite(port: int) -> dict:
    results: list[dict] = []

    def add(name: str, path: str, payload: dict | None = None) -> dict:
        res = measure(port, name, path, payload)
        results.append(res)
        print(fmt(res), flush=True)
        return res

    add("orchestrate IHSG #1", "/api/v2/ticker-orchestrate?ticker=IHSG&period=3mo")
    add("orchestrate IHSG #2", "/api/v2/ticker-orchestrate?ticker=IHSG&period=3mo")
    add("orchestrate BBCA #1", "/api/v2/ticker-orchestrate?ticker=BBCA&period=3mo")
    add("orchestrate BBCA #2", "/api/v2/ticker-orchestrate?ticker=BBCA&period=3mo")
    add("orchestrate TLKM #1", "/api/v2/ticker-orchestrate?ticker=TLKM&period=3mo")
    add("orchestrate TLKM #2", "/api/v2/ticker-orchestrate?ticker=TLKM&period=3mo")
    add("broker-summary BBCA #1", "/api/broker-summary?ticker=BBCA")
    add("broker-summary BBCA #2", "/api/broker-summary?ticker=BBCA")
    add("history IHSG #1", "/api/history?ticker=IHSG&period=3mo")
    add("history IHSG #2", "/api/history?ticker=IHSG&period=3mo")
    add("screener matrix watchlist #1", "/api/screener/matrix?preset=watchlist")
    add("screener matrix watchlist #2", "/api/screener/matrix?preset=watchlist")
    add("screener matrix banking", "/api/screener/matrix?preset=banking")
    add("scalper radar watchlist", "/api/screener/scalper-radar?preset=watchlist")

    chat1 = add(
        "chat: ingat kode 42",
        "/api/command",
        {"message": "Ingat kode rahasia saya: 42. Jawab singkat 'siap'."},
    )
    chat2 = add(
        "chat: kode tadi?",
        "/api/command",
        {"message": "Kode rahasia yang tadi saya sebutkan berapa? Jawab satu angka saja."},
    )
    return {
        "results": results,
        "chat1_text": chat_text(chat1),
        "chat2_text": chat_text(chat2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--port", type=int, default=8401)
    args = parser.parse_args()

    build_probe()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    server_log = REPORT_DIR / f"server_{args.label}_{stamp}.log"

    env = dict(os.environ)
    env["FIOS_PORT"] = str(args.port)
    env["FIOS_NO_OPEN"] = "1"
    env["PYTHONPATH"] = str(PROBE_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    env["FIOS_PROBE_LOG"] = str(PROBE_LOG)

    startup_ms = 0.0
    print(f"Menjalankan server benchmark di port {args.port} ...", flush=True)
    with server_log.open("wb") as log_fh:
        proc = subprocess.Popen(
            [sys.executable, "-m", "pulse.web.server"],
            cwd=str(ROOT),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            startup_ms = wait_ready(args.port)
            print(f"Server siap dalam {startup_ms:.0f} ms\n", flush=True)
            suite = run_suite(args.port)
        finally:
            try:
                os.killpg(os.getpgid(proc.pid), 15)
            except Exception:
                proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()

    payload = {
        "label": args.label,
        "port": args.port,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "startup_ms": startup_ms,
        **suite,
    }
    out = REPORT_DIR / f"run2_{args.label}.json"
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    print("\n=== RINGKASAN ===")
    print(f"startup: {startup_ms:.0f} ms")
    ok = sum(1 for r in suite["results"] if r["ok"])
    print(f"endpoint sukses: {ok}/{len(suite['results'])}")
    print(f"chat#1: {suite['chat1_text']}")
    print(f"chat#2: {suite['chat2_text']}")
    print(f"Laporan: {out}")
    print(f"Log server: {server_log}")


if __name__ == "__main__":
    main()