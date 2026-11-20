"""Verdict Screener — agregat verdict BUY/WAIT/AVOID untuk panel screener baru.

Doktrin:
- Semua angka berasal dari orchestrator (single source of truth). Tidak ada
  angka karangan dan tidak ada engine paralel.
- Prewarm berjalan di background dengan konkurensi terbatas; endpoint selalu
  membalas instan dari cache (stale-while-revalidate).
- ``volume_confirmation`` tidak mengubah verdict di sini — ia sudah menjadi
  soft modifier di dalam orchestrator.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from typing import Any

# Ambang klasifikasi hanya dipakai untuk cabang ACCUMULATE yang ambigu.
ACCUMULATE_BUY_MIN_CONFIDENCE = 70

VERDICT_CACHE_TTL = 180.0
PREWARM_CONCURRENCY = 3

# Baris indeks tidak punya fundamental company → ditandai eksplisit.
INDEX_TICKERS = {"IHSG", "IDX:COMPOSITE"}


def classify_verdict(action: str | None, confidence: int | float | None) -> str:
    """Petakan ``verdict.action`` orchestrator ke BUY / WAIT / AVOID.

    Urutan matter: kata kunci AVOID/EXIT/CASH lebih dulu (guardrail akhir),
    baru sinyal arah, terakhir fall-back berbasis keyakinan.
    """
    text = str(action or "").upper().strip()
    if not text:
        return "WAIT"

    if any(word in text for word in ("AVOID", "EXIT", "CASH", "SELL", "STOP")):
        return "AVOID"
    if any(word in text for word in ("TAKE PROFIT", "REDUCE", "TRIM")):
        return "WAIT"
    if any(word in text for word in ("STRONG BUY", "RIDE THE TREND", "MARKUP")):
        return "BUY"
    if "ACCUMULATE" in text or "BUY ON WEAKNESS" in text:
        try:
            conf = float(confidence) if confidence is not None else 0.0
        except (TypeError, ValueError):
            conf = 0.0
        return "BUY" if conf >= ACCUMULATE_BUY_MIN_CONFIDENCE else "WAIT"

    return "WAIT"


def _confidence(value: Any) -> int | None:
    try:
        if value is None:
            return None
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return None


def _company_from_state(ticker: str, state: dict[str, Any]) -> dict[str, Any]:
    """Ambil field tampilan dari payload orchestrator, jangan hitung ulang."""
    name = str(state.get("name") or state.get("companyName") or ticker)
    sector = state.get("sector") or "—"
    price = state.get("price")
    try:
        price = float(price) if price is not None else None
    except (TypeError, ValueError):
        price = None
    try:
        change = round(float(state.get("change_pct")), 2) if state.get("change_pct") is not None else None
    except (TypeError, ValueError):
        change = None
    return {"name": name, "sector": str(sector), "price": price, "change_pct": change}


def build_row(ticker: str, state: dict[str, Any]) -> dict[str, Any]:
    """Bangun satu baris panel verdict dari state orchestrator."""
    ticker = str(ticker or "").upper().strip()
    verdict = state.get("verdict") or {}
    company = _company_from_state(ticker, state)
    confidence = _confidence(verdict.get("confidence"))
    action = str(verdict.get("action") or "").strip() or None
    is_index = ticker in INDEX_TICKERS
    verdict_label = classify_verdict(action, confidence)

    return {
        "ticker": ticker,
        "name": company["name"],
        "sector": company["sector"],
        "price": company["price"],
        "change_pct": company["change_pct"],
        "verdict": verdict_label,
        "confidence": confidence,
        "action": action,
        "phase": verdict.get("phase"),
        "volume_confirmation": verdict.get("volume_confirmation"),
        "is_index": is_index,
        "status": "ready",
    }


class VerdictScreener:
    """Cache + background prewarm untuk panel Verdict Screener."""

    def __init__(
        self,
        analyze: Callable[[str], Any],
        universe: list[str],
        submit: Callable[[Any], Any],
    ) -> None:
        """
        analyze : ticker -> coroutine yang menghasilkan payload orchestrator.
        submit  : menjalankan coroutine di loop bersama proses (run_async di server).
                  Wajib loop yang sama dengan request lain agar tidak ada loop kedua.
        """
        self._analyze = analyze
        self._submit = submit
        self._universe = list(dict.fromkeys(str(t).upper().strip() for t in universe if t))
        self._lock = threading.RLock()
        self._rows: dict[str, dict[str, Any]] = {}
        self._pending: set[str] = set()
        self._updated_at = 0.0
        self._thread: threading.Thread | None = None

    def universe(self) -> list[str]:
        return list(self._universe)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            rows = [dict(r) for r in self._rows.values()]
            pending = sorted(self._pending)
            updated = self._updated_at
        rows.sort(key=lambda r: (not r.get("is_index"), r.get("status") != "ready", r["ticker"]))
        return {
            "success": True,
            "results": rows,
            "pending": pending,
            "total": len(self._universe),
            "ready": len(rows),
            "updated_at": updated,
            "cache_age_s": round(time.time() - updated, 1) if updated else None,
        }

    def refresh(self, force: bool = False) -> bool:
        """Mulai prewarm di background. Return True bila thread baru dimulai."""
        now = time.time()
        with self._lock:
            if not force and self._updated_at and (now - self._updated_at < VERDICT_CACHE_TTL):
                return False
            if self._thread and self._thread.is_alive():
                return False
            targets = list(self._universe)
            self._pending.update(targets)
            self._thread = threading.Thread(
                target=self._run_prewarm,
                args=(targets,),
                daemon=True,
                name="fios-verdict-screener",
            )
            self._thread.start()
            return True

    def _record_error(self, ticker: str, exc: Exception) -> None:
        with self._lock:
            self._pending.discard(ticker)
            self._rows[ticker] = {
                "ticker": ticker,
                "name": ticker,
                "sector": "—",
                "price": None,
                "change_pct": None,
                "verdict": "WAIT",
                "confidence": None,
                "action": None,
                "phase": None,
                "volume_confirmation": None,
                "is_index": ticker in INDEX_TICKERS,
                "status": "error",
                "error": str(exc)[:180],
            }
            self._updated_at = time.time()

    def _record_ready(self, ticker: str, row: dict[str, Any]) -> None:
        with self._lock:
            self._rows[ticker] = row
            self._pending.discard(ticker)
            self._updated_at = time.time()

    async def _prewarm_batch(self, targets: list[str]) -> None:
        """Satu coroutine untuk seluruh batch, berjalan di loop bersama.

        Konkurensi dibatasi semaphore di loop yang sama dengan request lain,
        sehingga tidak ada loop kedua dan tidak ada ratusan
        run_coroutine_threadsafe yang saling berebut.
        """
        sem = asyncio.Semaphore(PREWARM_CONCURRENCY)

        async def one(ticker: str) -> None:
            async with sem:
                try:
                    result = await self._analyze(ticker)
                    if not isinstance(result, dict) or not result.get("success"):
                        raise ValueError("payload orchestrator tidak valid")
                    self._record_ready(ticker, build_row(ticker, result))
                except Exception as exc:  # prewarm harus tetap lanjut
                    self._record_error(ticker, exc)

        await asyncio.gather(*(one(t) for t in targets))

    def _run_prewarm(self, targets: list[str]) -> None:
        try:
            # `_analyze` harus mengembalikan coroutine; dijalankan di loop bersama
            # lewat `_submit` (run_async di server).
            self._submit(self._prewarm_batch(targets))
        except Exception as exc:  # pragma: no cover — jaga thread tetap hidup
            for ticker in targets:
                self._record_error(ticker, exc)
