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
import re
import threading
import time
from collections.abc import Callable
from typing import Any

from pulse.core.verdict_label import deepdive_from_state

# Ambang sementara untuk cabang ACCUMULATE yang ambigu. Bukan probabilitas
# terkalibrasi — akan diganti oleh p_hit/expected_net dari funnel (Run 5+).
ACCUMULATE_CONF_FLOOR = 70
# Alias kompatibilitas untuk konsumen lama; bukan lagi konstanta hardcode.
ACCUMULATE_BUY_MIN_CONFIDENCE = ACCUMULATE_CONF_FLOOR

VERDICT_CACHE_TTL = 180.0
PREWARM_CONCURRENCY = 3

# Baris indeks tidak punya fundamental company → ditandai eksplisit.
INDEX_TICKERS = {"IHSG", "IDX:COMPOSITE"}
TICKER_RE = re.compile(r"^[A-Z]{4}$")


def normalize_tickers(values: Any, strict: bool = False) -> list[str]:
    """Normalisasi kode emiten menjadi ticker unik.

    Menerima string tunggal, string dipisah koma, maupun iterable.

    * ``strict=True`` (input watchlist/API): hanya kode 4 huruf yang diterima.
    * ``strict=False`` (universe internal): tetap menerima alias lama & ticker
      sintetis non-4-huruf yang dipakai test/regresi, tanpa mengubah perilaku
      prewarm yang sudah ada.
    """
    if isinstance(values, str):
        raw_items: list[Any] = re.split(r"[,\s]+", values)
    else:
        try:
            raw_items = list(values or [])
        except TypeError:
            raw_items = [values]

    result: list[str] = []
    for raw in raw_items:
        original = str(raw or "").upper().strip()
        if original in INDEX_TICKERS:
            if original not in result:
                result.append(original)
            continue
        text = original
        if text.startswith("IDX:"):
            text = text[4:]
        if text.endswith(".JK"):
            text = text[:-3]
        text = re.sub(r"[^A-Z]", "", text)
        valid = bool(TICKER_RE.fullmatch(text)) if strict else (len(text) >= 3 and text.isalpha())
        if valid and text not in result:
            result.append(text)
    return result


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
        return "BUY" if conf >= ACCUMULATE_CONF_FLOOR else "WAIT"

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

    # Label Deepdive berasal dari fungsi yang SAMA dengan /analyze. Ekstraksi
    # input ada di modul bersama — tanpa fetch Stockbit/LLM tambahan.
    deepdive = deepdive_from_state(state, is_index=is_index)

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
        "tier": deepdive["tier"],
        "deepdive_label": deepdive["deepdive_label"],
        "is_strong_buy": deepdive["is_strong_buy"],
        "is_buy": deepdive["is_buy"],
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
        self._universe = normalize_tickers(universe)
        self._lock = threading.RLock()
        self._rows: dict[str, dict[str, Any]] = {}
        self._pending: set[str] = set()
        self._updated_at = 0.0
        self._thread: threading.Thread | None = None
        self._rerun_requested = False

    def universe(self) -> list[str]:
        with self._lock:
            return list(self._universe)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            rows = [dict(r) for r in self._rows.values()]
            pending = sorted(self._pending)
            updated = self._updated_at
            universe = list(self._universe)
        rows.sort(key=lambda r: (not r.get("is_index"), r.get("status") != "ready", r["ticker"]))
        # Ringkasan murni dari baris yang sudah ada — nol I/O, nol token LLM.
        summary = {
            "strong_buy": sum(1 for r in rows if r.get("is_strong_buy")),
            "buy": sum(1 for r in rows if r.get("tier") == "BUY"),
            "wait": sum(1 for r in rows if r.get("tier") == "WAIT"),
            "avoid": sum(1 for r in rows if r.get("tier") == "AVOID"),
            "pending": len(pending),
        }
        return {
            "success": True,
            "results": rows,
            "pending": pending,
            "universe": universe,
            "total": len(universe),
            "ready": len(rows),
            "updated_at": updated,
            "cache_age_s": round(time.time() - updated, 1) if updated else None,
            "summary": summary,
        }

    def _start_prewarm_locked(self, targets: list[str], ignore_busy: bool = False) -> bool:
        """Mulai thread prewarm. Dipanggil dengan ``_lock`` sudah dipegang."""
        targets = list(dict.fromkeys(t for t in targets if t))
        if not targets:
            return False
        if not ignore_busy and self._thread and self._thread.is_alive():
            return False
        self._pending.update(targets)
        self._thread = threading.Thread(
            target=self._run_prewarm,
            args=(targets,),
            daemon=True,
            name="fios-verdict-screener",
        )
        self._thread.start()
        return True

    def refresh(self, force: bool = False) -> bool:
        """Mulai prewarm di background. Return True bila thread baru dimulai."""
        now = time.time()
        with self._lock:
            if not force and self._updated_at and (now - self._updated_at < VERDICT_CACHE_TTL):
                return False
            if force:
                targets = list(self._universe)
            else:
                targets = [
                    t for t in self._universe if t not in self._rows or t in self._pending
                ]
            return self._start_prewarm_locked(targets)

    def add_universe(self, tickers: Any) -> dict[str, Any]:
        """Tambah ticker manual (dari watchlist) tanpa menghitung ulang yang lama.

        Hanya ticker baru yang masuk antrean prewarm; baris yang sudah ``ready``
        tetap memakai hasil orchestrator/cache yang sama (Calculate Once).
        """
        candidates = normalize_tickers(tickers, strict=True)
        with self._lock:
            existing = set(self._universe)
            added = [t for t in candidates if t not in existing]
            self._universe.extend(added)
            self._pending.update(added)
            started = self._start_prewarm_locked(added)
            if added and not started:
                # Prewarm lain masih berjalan; current thread akan menyelesaikan
                # antrean ini di `finally` sebelum thread mogok/ditinggalkan.
                self._rerun_requested = True
            universe = list(self._universe)
        return {
            "success": True,
            "added": added,
            "started": started,
            "total": len(universe),
            "universe": universe,
        }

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
                "tier": "WAIT",
                "deepdive_label": None,
                "is_strong_buy": False,
                "is_buy": False,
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
        finally:
            # Ticker yang ditambahkan saat batch masih berjalan tidak boleh
            # dibiarkan pending selamanya. Jalankan satu batch lanjutan sebelum
            # thread ini benar-benar selesai.
            with self._lock:
                rerun = bool(self._rerun_requested and self._pending)
                self._rerun_requested = False
                if rerun:
                    self._start_prewarm_locked(sorted(self._pending), ignore_busy=True)
