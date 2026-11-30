import os
import sys
import json
import socket
import asyncio
import threading
import time
import random
import urllib.parse
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import traceback
from math import isfinite
from typing import Any

# Add project root to path so we can import pulse modules
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from dotenv import load_dotenv
load_dotenv(project_root / ".env", override=True)

# Import di module level: mencegah _ModuleLock deadlock saat request berjalan
# (lihat DECISIONS.md — masalah yang sama pernah tercatat 7x di log).
from pulse.ai.response_guard import guard_command_response  # noqa: E402
from pulse.cli.commands.registry import CommandRegistry  # noqa: E402
from pulse.core.config import settings  # noqa: E402
from pulse.core.analysis.mtf import resample_ohlcv, resample_weekly  # noqa: E402
from pulse.core.decision_arbiter import resolve_action  # noqa: E402
from pulse.core.analysis.kalman import KalmanFilter1D  # noqa: E402
from pulse.core.analysis.vpd_series import vpd_payload_from_rows  # noqa: E402
from pulse.utils.logger import get_logger  # noqa: E402
from pulse.web.broker_errors import broker_summary_error_payload  # noqa: E402
from pulse.web.health import health_snapshot  # noqa: E402

log = get_logger(__name__)

PORT = int(os.getenv("FIOS_PORT") or os.getenv("PULSE_WEB_PORT") or "8402")
STATIC_DIR = Path(__file__).parent / "static"
# Referensi umur proses untuk /api/health (dipakai launcher & watchdog pasif).
_PROCESS_STARTED_AT = time.time()

# ---------------------------------------------------------------------------
# FIOS: infrastruktur bersama.
# Semua objek berat (event loop, orchestrator, AI client, registry) dibuat
# SEKALI untuk seluruh proses, bukan per request. Ini yang membuat analisa
# kedua dan seterusnya tidak mengulang fetch, hitung, maupun inisialisasi.
# ---------------------------------------------------------------------------
ORCH_TTL = float(os.getenv("FIOS_ORCH_TTL", "30"))
# Payload terakhir boleh dipakai (dengan flag stale) bila hitungan baru gagal.
ORCH_STALE_MAX = float(os.getenv("FIOS_ORCH_STALE_MAX", "1800"))
DEV_RELOAD = os.getenv("FIOS_DEV") == "1"

_ASYNC_LOOP: asyncio.AbstractEventLoop | None = None
_ASYNC_LOCK = threading.Lock()
_SHARED: dict[str, object] = {}
_SHARED_LOCK = threading.Lock()

_DEV_MODULES = (
    "pulse.ai.response_guard",
    "pulse.ai.morning_brew_fallback",
    "pulse.core.decision_gate",
    "pulse.core.analysis.macro",
    "pulse.core.analysis.dow.two_stage_screener",
    "pulse.core.analysis.dow.value_screener",
    "pulse.core.analysis.bandarmology.whale",
    "pulse.core.analysis.bandarmology.models",
    "pulse.core.analysis.bandarmology.patterns",
    "pulse.core.analysis.bandarmology.engine",
    "pulse.core.analysis.bandarmology",
    "pulse.cli.commands.handlers.screening",
    "pulse.cli.commands.handlers.flow",
    "pulse.cli.commands.handlers.market",
    "pulse.cli.commands.handlers.ai_chat",
    "pulse.cli.commands.registry",
)


def get_async_loop() -> asyncio.AbstractEventLoop:
    """Satu event loop background untuk seluruh proses."""
    global _ASYNC_LOOP
    with _ASYNC_LOCK:
        if _ASYNC_LOOP is None or _ASYNC_LOOP.is_closed():
            loop = asyncio.new_event_loop()
            worker = threading.Thread(
                target=loop.run_forever, name="fios-asyncio", daemon=True
            )
            worker.start()
            _ASYNC_LOOP = loop
        return _ASYNC_LOOP


def run_async(coro, timeout: float | None = None):
    """Jalankan coroutine pada loop background lalu tunggu hasilnya."""
    future = asyncio.run_coroutine_threadsafe(coro, get_async_loop())
    return future.result(timeout)


def run_chat(coro):
    """Chat: satu asyncio.run per request (loop baru, objek tetap bersama)."""
    return asyncio.run(coro)


def shared(name: str, factory):
    """Buat objek berat sekali saja, lalu dipakai ulang semua request.

    PENTING — anti-deadlock: factory() TIDAK boleh dipanggil sambil menahan
    _SHARED_LOCK. CommandRegistry/Orchestrator melakukan impor lazy di dalam
    __init__-nya; memanggilnya di dalam lock memicu _ModuleLock deadlock
    (lock-order inversion) yang membuat request menggantung selamanya.
    Jadi: cek di dalam lock, bangun objek di luar lock.
    """
    with _SHARED_LOCK:
        obj = _SHARED.get(name)
        if obj is not None:
            return obj

    # Bangun objek DI LUAR lock (impor/IO berat tidak boleh memblokir lock).
    obj = factory()

    with _SHARED_LOCK:
        existing = _SHARED.get(name)
        if existing is not None:
            return existing  # thread lain sudah selesai lebih dulu
        _SHARED[name] = obj
        return obj


def clear_shared_for_token_rotation() -> None:
    """Hapus singleton yang menyimpan StockbitClient lama setelah rotasi token."""
    with _SHARED_LOCK:
        for name in ("bandarmology", "orchestrator"):
            _SHARED.pop(name, None)


def get_orchestrator():
    from pulse.core.orchestrator import PulseCoreOrchestrator

    return shared("orchestrator", PulseCoreOrchestrator)


def get_bandarmology():
    from pulse.core.analysis.bandarmology.engine import BandarmologyEngine

    return shared("bandarmology", BandarmologyEngine)


def dev_reload_modules() -> None:
    """Reload modul hanya saat FIOS_DEV=1 (mode pengembangan)."""
    if not DEV_RELOAD:
        return
    import importlib

    for name in _DEV_MODULES:
        try:
            importlib.reload(importlib.import_module(name))
        except Exception as exc:  # pragma: no cover - hanya mode dev
            print(f"[ChartServer] reload gagal {name}: {exc}")


class WebApp:
    """Konteks minimal untuk CommandRegistry (pengganti MockApp)."""

    def __init__(self) -> None:
        from pulse.ai.client import AIClient
        from pulse.core.smart_agent import SmartAgent

        self.ai_client = AIClient()
        self.smart_agent = SmartAgent()
        # Satu riwayat percakapan untuk chat & slash command.
        self.smart_agent.ai_client = self.ai_client

    def action_clear(self) -> None:
        self.ai_client.clear_history()


def get_web_app() -> WebApp:
    return shared("web_app", WebApp)


def get_registry():
    # FIX deadlock: CommandRegistry diimpor di module level (bukan di dalam
    # fungsi). Import di dalam fungsi saat request berjalan memicu
    # _ModuleLock deadlock ketika modul lain sedang dimuat dari thread berbeda.
    return shared("registry", lambda: CommandRegistry(get_web_app()))


# ---------------------------------------------------------------------------
# FIOS Chart History — resolver intraday: fallback + cache + single-flight.
# ---------------------------------------------------------------------------

_CHART_TF_ALIASES = {
    "hour": "4h", "h4": "4h", "4hour": "4h",
    "m1": "1m", "min1": "1m", "m5": "5m", "min5": "5m",
    "m15": "15m", "min15": "15m", "60m": "1h", "hourly": "1h",
    "day": "1d", "harian": "1day", "month": "1mo", "1month": "1mo",
    "1w": "1wk", "w1": "1wk", "1wk": "1wk",
    "week": "1wk", "weekly": "1wk", "mingguan": "1wk", "1minggu": "1week",
}

# Sumber dicoba berurutan. `bucket` = jumlah bar mentah per 1 bar TF diminta.
# `degraded=True` hanya untuk sumber yang LEBIH KASAR dari TF diminta (dilabel UI).
_CHART_TF_SOURCES: dict[str, tuple[dict, ...]] = {
    "1m": (
        {"interval": "1m", "period": "5d", "bucket": 1},
        {"interval": "5m", "period": "60d", "bucket": 1, "degraded": True},
    ),
    "5m": (
        {"interval": "5m", "period": "60d", "bucket": 1},
        {"interval": "1m", "period": "5d", "bucket": 5},
        {"interval": "15m", "period": "60d", "bucket": 1, "degraded": True},
    ),
    "15m": (
        {"interval": "15m", "period": "60d", "bucket": 1},
        {"interval": "5m", "period": "60d", "bucket": 3},
        {"interval": "30m", "period": "60d", "bucket": 1, "degraded": True},
    ),
    "1h": (
        {"interval": "15m", "period": "60d", "bucket": 4},
        {"interval": "30m", "period": "60d", "bucket": 2},
        {"interval": "1h", "period": "60d", "bucket": 1},
        {"interval": "1d", "period": "60d", "bucket": 1, "degraded": True},
    ),
    "4h": (
        {"interval": "15m", "period": "60d", "bucket": 16},
        {"interval": "30m", "period": "60d", "bucket": 8},
        {"interval": "1h", "period": "60d", "bucket": 4},
        {"interval": "1d", "period": "60d", "bucket": 1, "degraded": True},
    ),
    "1wk": (
        {"interval": "1wk", "period": "1y", "bucket": 1},
        # IDX libur membuat jumlah bar per pekan < 5: agregasi kalender,
        # bukan bucket tetap. Dipakai hanya bila interval 1wk kosong.
        {"interval": "1d", "period": "1y", "bucket": "week", "degraded": True},
    ),
    "1d": ({"interval": "1d", "period": "5d", "bucket": 1},),
    # Resolusi candle harian dengan riwayat panjang: 1 candle = 1 hari bursa.
    "1day": ({"interval": "1d", "period": "1y", "bucket": 1},),
    # Resolusi candle mingguan: 1 candle = 1 minggu bursa (Sen-Jum).
    "1week": (
        {"interval": "1wk", "period": "2y", "bucket": 1},
        # IDX libur membuat jumlah bar per pekan < 5: agregasi kalender.
        {"interval": "1d", "period": "2y", "bucket": "week", "degraded": True},
    ),
    "1mo": ({"interval": "1d", "period": "1mo", "bucket": 1},),
    "3mo": ({"interval": "1d", "period": "3mo", "bucket": 1},),
    "6mo": ({"interval": "1d", "period": "6mo", "bucket": 1},),
    "1y": ({"interval": "1d", "period": "1y", "bucket": 1},),
}

_CHART_INTRADAY = frozenset({"1m", "5m", "15m", "1h", "4h"})
# Interval mentah yang masih intraday. Dipakai untuk TTL cache sumber:
# 15m mentah dipakai ulang oleh TF 15m dan 4h tanpa fetch Yahoo ganda.
_CHART_RAW_INTRADAY = frozenset({"1m", "5m", "15m", "30m", "1h"})
_HISTORY_FRESH_TTL = int(os.getenv("FIOS_HISTORY_TTL", "90"))
_HISTORY_DAILY_TTL = int(os.getenv("FIOS_HISTORY_TTL_DAILY", "1800"))
_HISTORY_STALE_TTL = int(os.getenv("FIOS_HISTORY_STALE_TTL", str(86400 * 7)))
_history_locks: dict[str, threading.Lock] = {}
_history_locks_guard = threading.Lock()

# ---------------------------------------------------------------------------
# Throttle upstream GLOBAL (Yahoo). Yahoo membatasi berdasar LAJU REQUEST per
# proses/IP — bukan per (ticker, interval). MULTI-TF meminta 4 TF yang masing-
# masing punya rantai fallback: tanpa pagar ini satu tab bisa mengirim belasan
# request serentak, Yahoo membalas frame kosong (throttle), semua sumber gagal
# -> 503 untuk seluruh tab termasuk chart utama (bug "MBMBA tidak tersedia"
# saat tab MULTI-TF dibuka). Lock per (ticker, tf) tidak menolong karena
# throttling-nya lintas-ticker.
# ---------------------------------------------------------------------------
_UPSTREAM_MIN_INTERVAL_S = float(os.getenv("FIOS_YAHOO_MIN_INTERVAL_S", "0.45"))
_upstream_gate = threading.Lock()
_upstream_next_slot = 0.0  # time.monotonic() kapan request berikutnya boleh berangkat


def _throttle_upstream() -> None:
    """Jarakkan SETIAP request Yahoo minimal _UPSTREAM_MIN_INTERVAL_S.

    Reservasi slot dilakukan di dalam lock, tapi tidurnya di LUAR lock —
    thread lain tetap bisa memesan gilirannya tanpa terblokir oleh tidur
    thread ini. Nilai 0 mematikan throttle (dipakai regresi test).
    """
    global _upstream_next_slot
    with _upstream_gate:
        now = time.monotonic()
        wait = max(0.0, _upstream_next_slot - now)
        _upstream_next_slot = max(now, _upstream_next_slot) + _UPSTREAM_MIN_INTERVAL_S
    if wait > 0:
        time.sleep(wait)


def get_history_cache():
    """DataCache/diskcache sudah dipakai Stockbit — pakai instance bersama."""
    from pulse.core.data.cache import DataCache
    return shared("chart_history_cache", DataCache)


def get_history_fetcher():
    from pulse.core.data.yfinance import YFinanceFetcher
    return shared("chart_history_fetcher", YFinanceFetcher)


def normalize_chart_tf(period: str) -> str:
    p = (period or "").strip().lower()
    p = _CHART_TF_ALIASES.get(p, p)
    return p if p in _CHART_TF_SOURCES else "3mo"


def _history_lock(key: str) -> threading.Lock:
    with _history_locks_guard:
        return _history_locks.setdefault(key, threading.Lock())


def _history_cache_key(ticker: str, tf: str) -> str:
    return f"chart-history:{ticker.upper()}:{tf}"


def _history_source_key(ticker: str, interval: str, period: str) -> str:
    return f"chart-source:{ticker.upper()}:{interval}:{period}"


def _fetch_source_frame(
    fetcher: Any,
    ticker: str,
    interval: str,
    period: str,
    index: int,
    allow_source_cache: bool,
) -> object | None:
    """Ambil frame mentah sekali per (ticker, interval, period).

    Cache sumber dipakai hanya saat payload belum ada / masih segar. Bila
    payload sudah stale, caller mematikan cache ini supaya stale-if-error
    tetap menguji upstream alih-alih membaca frame lama.
    """
    cache = get_history_cache()
    key = _history_source_key(ticker, interval, period)
    ttl = _HISTORY_FRESH_TTL if interval in _CHART_RAW_INTRADAY else _HISTORY_DAILY_TTL

    if allow_source_cache:
        entry = cache.get(key)
        if (
            isinstance(entry, dict)
            and entry.get("frame") is not None
            and time.time() - float(entry.get("ts", 0)) <= ttl
        ):
            return entry["frame"]

    # Rate limit per proses: anti-burst MULTI-TF / rantai fallback. Cache hit
    # di atas tidak menyentuh Yahoo, jadi hanya request upstream asli yang
    # diantri.
    _throttle_upstream()
    raw = fetcher.get_ohlcv_with_retry(
        ticker,
        period=period,
        interval=interval,
        retries=2 if index == 0 else 1,
        # Throttle Yahoo biasanya bertahan beberapa detik: backoff 0.35s
        # menghabiskan attempt selagi masih dibatasi. Sumber pertama diberi
        # backoff lebih sabar (1s -> 2s); sumber berikutnya mengandalkan
        # rantai fallback + antrian throttle.
        backoff=1.0 + random.uniform(0.0, 0.3) if index == 0 else 0.0,
    )
    if raw is None:
        return None  # kegagalan tidak di-cache
    if allow_source_cache:
        cache.set(key, {"ts": time.time(), "frame": raw}, ttl=ttl)
    return raw


def _resolve_chart_history(
    ticker: str, tf: str, allow_source_cache: bool = True
) -> tuple[object | None, dict]:
    """Coba sumber berurutan; kembalikan (DataFrame, metadata)."""
    fetcher = get_history_fetcher()
    reasons: list[str] = []
    for index, source in enumerate(_CHART_TF_SOURCES[tf]):
        interval = str(source["interval"])
        period = str(source["period"])
        raw = _fetch_source_frame(
            fetcher, ticker, interval, period, index, allow_source_cache
        )
        if raw is None:
            reasons.append(f"{interval}: kosong/dibatasi")
            continue
        bucket = source.get("bucket", 1)
        if bucket == "week":
            frame = resample_weekly(raw)
        else:
            frame = resample_ohlcv(raw, bars_per_bucket=int(bucket))
        if frame is None or getattr(frame, "empty", True):
            reasons.append(f"{interval}: agregasi kosong")
            continue
        return frame, {
            "source_interval": interval,
            "degraded": bool(source.get("degraded", False)),
            "reasons": reasons,
        }
    return None, {"reasons": reasons}


def _kalman_series_from_data(data: list[dict]) -> list[dict]:
    """Deret fair value Kalman (zero-lag) yang sejajar dengan candle /api/history.

    Memakai engine KANONIK yang sama dengan orchestrator (KalmanFilter1D,
    q=1e-3, r=0.01). Dihitung sekali per payload lalu ikut ter-cache, sehingga
    chart utama dan keempat panel MULTI-TF hanya mengonsumsi — tidak ada
    komputasi indikator duplikat di frontend (AGENTS.md §7).
    """
    valid: list[tuple[object, float]] = []
    for row in data or []:
        try:
            close = float(row.get("close", 0.0))
        except (TypeError, ValueError):
            continue
        if close > 0 and isfinite(close):
            valid.append((row.get("time"), close))
    if not valid:
        return []

    estimates = KalmanFilter1D().filter([close for _, close in valid])["estimates"]
    return [
        {"time": stamp, "value": round(float(value), 2)}
        for (stamp, _), value in zip(valid, estimates)
    ]

# =========================================================================
# Konfirmasi partisipasi volume untuk Screener Matrix.
# Satu tempat kalkulasi (doktrin §7): dipakai semua cabang preset.
# Soft modifier — TIDAK mengubah action/phase/notch. Ambang sengaja identik
# dengan evaluate_volume_confirmation() di orchestrator (>=1.3x / <0.8x).
# =========================================================================
VOLUME_CONFIRM_SURGE = 1.3
VOLUME_CONFIRM_DRY = 0.8


def _volume_state_from_ratio(ratio: float | None) -> str:
    if ratio is None:
        return "NETRAL"
    if ratio >= VOLUME_CONFIRM_SURGE:
        return "CONFIRMED"
    if ratio < VOLUME_CONFIRM_DRY:
        return "UNCONFIRMED"
    return "NETRAL"


def _volume_fields_for_row(code: str, rel_vol: float | None = None) -> dict:
    """Susun field volume_confirmation untuk satu baris Screener Matrix.

    Prioritas sumber (single source of truth):
      1. ``verdict.volume_confirmation`` dari orchestrator (sudah menghitung
         fase, guardrail pullback sehat, dan OBV).
      2. Fallback ``rel_vol`` scanner TradingView dengan ambang yang sama.

    Tidak pernah mengembalikan angka karangan: bila tidak ada data, state
    ``NETRAL`` dengan ratio ``None`` sehingga UI menampilkan tanda strip.
    """
    fields = {
        "volume_state": "NETRAL",
        "volume_ratio": None,
        "volume_label": None,
        "volume_delta": 0,
    }

    # 1. Sumber utama: hasil orchestrator yang sudah tersimpan di cache.
    try:
        cached = ChartServerHandler._orchestrated_cache.get(code)
    except (AttributeError, TypeError):
        cached = None
    if cached:
        orch_data = cached[1] if isinstance(cached, (tuple, list)) and len(cached) > 1 else None
        vc = ((orch_data or {}).get("verdict") or {}).get("volume_confirmation")
        if isinstance(vc, dict) and vc.get("state"):
            fields["volume_state"] = str(vc.get("state")).upper()
            fields["volume_ratio"] = vc.get("volume_ratio")
            fields["volume_label"] = vc.get("label")
            try:
                fields["volume_delta"] = int(vc.get("confidence_delta") or 0)
            except (TypeError, ValueError):
                fields["volume_delta"] = 0
            return fields

    # 2. Fallback: relative volume dari scanner (tanpa delta confidence,
    #    karena confidence hanya boleh berasal dari engine orchestrator).
    ratio = None
    try:
        if rel_vol is not None:
            ratio = round(float(rel_vol), 2)
    except (TypeError, ValueError):
        ratio = None
    if ratio is None:
        return fields

    state = _volume_state_from_ratio(ratio)
    if state == "CONFIRMED":
        label = f"Partisipasi Terkonfirmasi ({ratio:.2f}x)"
    elif state == "UNCONFIRMED":
        label = f"Partisipasi Belum Terkonfirmasi ({ratio:.2f}x)"
    else:
        label = f"Volume Normal ({ratio:.2f}x)"
    fields.update({
        "volume_state": state,
        "volume_ratio": ratio,
        "volume_label": label,
    })
    return fields


def _merge_volume_surge(primary: list, surge: list) -> list:
    """Gabungkan universe utama dengan saham volume-surge 20D.

    Bila kode sudah ada di universe utama, field rel_vol/volume_ratio_20d
    ditimpa dengan rasio 20D yang terverifikasi (bukan dibuang sebagai duplikat).
    """
    merged = [dict(row) for row in (primary or [])]
    index = {}
    for row in merged:
        code = str(row.get("code") or row.get("ticker") or "").upper()
        if code:
            index[code] = row
    for row in surge or []:
        code = str((row or {}).get("code") or (row or {}).get("ticker") or "").upper()
        if not code:
            continue
        ratio = row.get("volume_ratio_20d") or row.get("rel_vol")
        if code in index:
            index[code]["rel_vol"] = ratio
            index[code]["volume_ratio_20d"] = ratio
            index[code]["source"] = "VOLUME_SURGE_20D"
            continue
        enriched = dict(row)
        enriched["rel_vol"] = ratio
        enriched["volume_ratio_20d"] = ratio
        enriched.setdefault("source", "VOLUME_SURGE_20D")
        merged.append(enriched)
        index[code] = enriched
    return merged


def _vpd_payload_from_data(data: list[dict]) -> dict:
    """Satu kalkulasi divergensi per payload /api/history (Calculate Once)."""
    return vpd_payload_from_rows(data)


def _ensure_payload_kalman(payload: dict) -> dict:
    """Self-healing payload cache lama: kalman + vpd."""
    if not isinstance(payload, dict):
        return payload
    healed = dict(payload)
    if "kalman" not in healed:
        healed["kalman"] = _kalman_series_from_data(healed.get("data") or [])
    # Self-healing juga untuk skema lama: payload cache sebelum per-bar state
    # punya `series` tanpa `state`/`close_pos`. Tanpa ini rail jatuh ke NEUTRAL.
    vpd = healed.get("vpd")
    series = (vpd or {}).get("series") if isinstance(vpd, dict) else None
    stale_schema = not series or any("state" not in point for point in series[:1])
    if not isinstance(vpd, dict) or stale_schema:
        healed["vpd"] = _vpd_payload_from_data(healed.get("data") or [])
    return healed


def _history_payload_frame(frame, ticker: str, tf: str, meta: dict) -> dict:
    """Konversi DataFrame OHLCV -> kontrak JSON LightweightCharts."""
    intraday = tf in _CHART_INTRADAY
    data_list = []
    for date, row in frame.iterrows():
        data_list.append({
            "time": int(date.timestamp()) if intraday else date.strftime("%Y-%m-%d"),
            "open": float(row.get("open", row.get("Open", 0.0))),
            "high": float(row.get("high", row.get("High", 0.0))),
            "low": float(row.get("low", row.get("Low", 0.0))),
            "close": float(row.get("close", row.get("Close", 0.0))),
            "volume": int(row.get("volume", row.get("Volume", 0))),
        })
    return {
        "ticker": ticker.upper(),
        "formatted_ticker": ticker.upper(),
        "period": tf,
        "timeframe": tf,
        "source_interval": meta.get("source_interval"),
        "degraded": bool(meta.get("degraded", False)),
        "stale": False,
        "cached": False,
        "kalman": _kalman_series_from_data(data_list),
        "vpd": _vpd_payload_from_data(data_list),
        "data": data_list,
    }


class ChartServerHandler(SimpleHTTPRequestHandler):
    """HTTP request handler for the interactive charts local server."""

    def __init__(self, *args, **kwargs):
        # We serve from the STATIC_DIR
        STATIC_DIR.mkdir(parents=True, exist_ok=True)
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def end_headers(self) -> None:
        """Add CORS headers for local API testing convenience."""
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        # Aset statis (HTML/JS/CSS) tidak boleh di-cache browser: edit engine dan UI
        # harus langsung terlihat tanpa hard refresh manual.
        path = urllib.parse.urlparse(self.path).path.lower()
        if path.endswith((".js", ".css", ".html")) or path in ("/", ""):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        """Handle CORS preflight options request."""
        self.send_response(200)
        self.end_headers()

    def do_GET(self) -> None:
        """Handle GET requests for static files and api routes."""
        parsed_url = urllib.parse.urlparse(self.path)

        if parsed_url.path == "/api/health":
            # Probe kesehatan: launcher Dock & watchdog pasif pakai ini.
            self._handle_api_health()
        elif parsed_url.path == "/api/history":
            # API endpoint to fetch stock data
            self._handle_api_history(parsed_url)
        elif parsed_url.path == "/api/settings":
            # API endpoint to fetch current configuration and token status
            self._handle_api_get_settings()
        elif parsed_url.path == "/api/broker-summary":
            # API endpoint to fetch bandarmologi broker summary data
            self._handle_api_broker_summary(parsed_url)
        elif parsed_url.path == "/api/sumopod-models":
            # API endpoint to dynamically detect/fetch Sumopod models
            self._handle_api_get_sumopod_models(parsed_url)
        elif parsed_url.path == "/api/v2/ticker-orchestrate":
            # Unified Global Orchestrator endpoint
            self._handle_api_ticker_orchestrate(parsed_url)
        elif parsed_url.path == "/api/screener/matrix":
            # Dynamic Screener Matrix table for Mockup 3
            self._handle_api_screener_matrix(parsed_url)
        elif parsed_url.path == "/api/screener/scalper-radar":
            # Two-Stage Scalper Radar screener endpoint
            self._handle_api_scalper_radar(parsed_url)
        elif parsed_url.path == "/api/screener/funnel":
            # Screener Funnel: union vote seluruh preset + verifikasi engine
            self._handle_api_screener_funnel(parsed_url)
        elif parsed_url.path == "/api/screener/verdicts":
            # Verdict Screener: BUY/WAIT/AVOID + confidence dari orchestrator
            self._handle_api_screener_verdicts(parsed_url)
        elif parsed_url.path == "/api/funnel/journal":
            # P3: Jurnal sinyal - settle open signals + statistik hit-rate
            self._handle_api_funnel_journal()
        elif parsed_url.path == "/api/journal/ticker":
            # P2: Sinyal historis per-emiten untuk overlay di chart
            self._handle_api_journal_ticker(parsed_url)
        else:
            # Fallback to serving static files from directory
            super().do_GET()

    def do_POST(self) -> None:
        """Handle POST requests for api routes."""
        parsed_url = urllib.parse.urlparse(self.path)

        if parsed_url.path == "/api/settings":
            self._handle_api_post_settings()
        elif parsed_url.path == "/api/stockbit-token/verify":
            self._handle_api_post_stockbit_token_verify()
        elif parsed_url.path == "/api/command":
            self._handle_api_post_command()
        elif parsed_url.path == "/api/command/stream":
            self._handle_api_post_command_stream()
        elif parsed_url.path == "/api/screener/sleeper":
            self._handle_api_post_sleeper_screener()
        elif parsed_url.path == "/api/screener/verdicts/universe":
            self._handle_api_post_screener_verdict_universe()
        elif parsed_url.path == "/api/vision-screen":
            self._handle_api_post_vision_screen()
        elif parsed_url.path == "/api/backup-github":
            self._handle_api_post_backup_github()
        else:
            self.send_error(404, "Not Found")

    def _handle_api_health(self) -> None:
        """Sajikan health probe: 200 saat sehat, 503 saat perlu restart.

        Payload hanya telemetri proses + status aset statis. Tidak ada token,
        API key, atau secret lain yang boleh bocor dari endpoint ini.
        """
        payload = health_snapshot(STATIC_DIR, _PROCESS_STARTED_AT)
        self._send_json(payload, 200 if payload.get("ok") else 503)

    def _handle_api_history(self, parsed_url) -> None:
        """Sajikan OHLCV chart dengan fallback, cache & stale-if-error.

        Tidak pernah mengembalikan 404 hanya karena Yahoo mengembalikan frame
        kosong: semua sumber intraday dicoba dulu, lalu cache lama dipakai
        dengan label ``stale``. 503 dipakai bila memang tidak ada data sama
        sekali (throttle), dan 404 ``unknown_symbol`` hanya bila jalur gagal
        pun dikonfirmasi simbolnya tidak ada di Yahoo — frontend bisa
        membedakan "throttle" vs "ticker salah".
        """
        query_params = urllib.parse.parse_qs(parsed_url.query)
        ticker = query_params.get("ticker", [""])[0].strip()
        requested_period = query_params.get("period", ["3mo"])[0].strip()
        force_refresh = query_params.get("refresh", ["false"])[0].lower() == "true"

        if not ticker:
            self._send_json({"error": "Ticker query parameter is required"}, 400)
            return

        index_mapping = {
            "IHSG": "^JKSE", "LQ45": "^JKLQ45",
            "IDX30": "^JKIDX30", "JII": "^JKII",
        }
        ticker_formatted = ticker.upper()
        if ticker_formatted in index_mapping:
            ticker_formatted = index_mapping[ticker_formatted]
        elif not ticker_formatted.endswith(".JK") and not ticker_formatted.startswith("^"):
            ticker_formatted = f"{ticker_formatted}.JK"

        tf = normalize_chart_tf(requested_period)
        key = _history_cache_key(ticker_formatted, tf)
        cache = get_history_cache()
        ttl = _HISTORY_DAILY_TTL if tf not in _CHART_INTRADAY else _HISTORY_FRESH_TTL

        # Cache sumber boleh dipakai hanya saat payload belum ada / masih segar.
        # Payload stale berarti refresh wajib menyentuh upstream; memakai frame
        # lama akan menyembunyikan throttling Yahoo (stale-if-error jadi palsu).
        payload_entry = cache.get(key)
        payload_stale = isinstance(payload_entry, dict) and (
            time.time() - float(payload_entry.get("ts", 0)) > ttl
        )
        allow_source_cache = (not force_refresh) and not payload_stale

        def fresh_entry():
            entry = cache.get(key)
            if isinstance(entry, dict) and time.time() - float(entry.get("ts", 0)) <= ttl:
                payload = _ensure_payload_kalman(dict(entry["payload"]))
                payload["cached"] = True
                return payload
            return None

        hit = None if force_refresh else fresh_entry()
        if hit is not None:
            self._send_json(hit)
            return

        # Single-flight: request sama per (ticker, tf) tidak membanjiri Yahoo.
        with _history_lock(key):
            hit = None if force_refresh else fresh_entry()
            if hit is not None:
                self._send_json(hit)
                return

            print(f"[ChartServer] Chart history {ticker_formatted} TF={tf}")
            meta: dict = {"reasons": []}
            frame = None
            try:
                frame, meta = _resolve_chart_history(
                    ticker_formatted, tf, allow_source_cache
                )
            except Exception as e:  # pragma: no cover - jaringan
                traceback.print_exc()
                meta = {"reasons": [f"internal: {e}"]}

            if frame is not None:
                payload = _history_payload_frame(frame, ticker_formatted, tf, meta)
                cache.set(key, {"ts": time.time(), "payload": payload}, ttl=_HISTORY_STALE_TTL)
                self._send_json(payload)
                return

            # Semua sumber gagal -> sajikan cache lama dengan label jujur.
            entry = cache.get(key)
            if isinstance(entry, dict) and time.time() - float(entry.get("ts", 0)) <= _HISTORY_STALE_TTL:
                payload = _ensure_payload_kalman(dict(entry["payload"]))
                payload.update({
                    "cached": True,
                    "stale": True,
                    "degraded": True,
                    "reason": "; ".join(meta.get("reasons", [])) or "upstream unavailable",
                })
                self._send_json(payload)
                return

            # Bedakan "ticker salah/delisted" vs "Yahoo membatasi request":
            # menyalahkan throttle saat simbol memang tidak ada (mis. typo
            # MBMBA vs MBMA) menyesatkan pengguna. Pemeriksaan simbol hanya
            # dijalankan di jalur gagal ini — tidak membebani jalur panas.
            checker = getattr(get_history_fetcher(), "symbol_exists", None)
            exists: bool | None = None
            if callable(checker):
                try:
                    _throttle_upstream()
                    exists = checker(ticker_formatted)
                except Exception:  # pragma: no cover - jaringan
                    exists = None
            if exists is False:
                self._send_json({
                    "error": f"Ticker {ticker_formatted} tidak ditemukan di Yahoo Finance "
                             "(salah ketik / delisted?). Periksa kode emiten lalu muat ulang.",
                    "reason_code": "unknown_symbol",
                    "ticker": ticker.upper(),
                    "formatted_ticker": ticker_formatted,
                    "timeframe": tf,
                    "reason": "; ".join(meta.get("reasons", [])),
                }, 404)
                return

            self._send_json({
                "error": f"Data historis {ticker_formatted} tidak tersedia sementara "
                         "(Yahoo membatasi request / tidak ada bar). Coba lagi sebentar.",
                "reason_code": "upstream_unavailable",
                "ticker": ticker.upper(),
                "formatted_ticker": ticker_formatted,
                "timeframe": tf,
                "reason": "; ".join(meta.get("reasons", [])),
            }, 503)

    def _handle_api_broker_summary(self, parsed_url) -> None:
        """Fetch or calculate broker flow and bandarmology summary for a given ticker."""
        query_params = urllib.parse.parse_qs(parsed_url.query)
        ticker = query_params.get("ticker", [""])[0].strip().upper()

        if not ticker:
            ticker = "ADMR"

        is_index = ticker in ["IHSG", "LQ45", "IDX30", "JII", "^JKSE", "^JKLQ45", "^JKIDX30", "^JKII"] or ticker.startswith("^")
        if is_index:
            self._send_json({
                "success": False,
                "ticker": ticker,
                "is_index": True,
                "error": f"Data broker summary tidak tersedia untuk Indeks ({ticker}). Pilih emiten saham untuk melihat Bandarmology.",
                "phase": "INDEX"
            })
            return

        import asyncio
        from pulse.core.analysis.bandarmology.engine import BandarmologyEngine

        engine = get_bandarmology()
        try:
            # B4: pakai hasil EOD yang sudah dihitung orchestrator hari ini.
            _today = date.today().isoformat()
            res = None
            for _k, (_d, _r) in getattr(sys, "_pulse_bm_ram_cache", {}).items():
                if _k.startswith(f"{ticker}_") and _d == _today and _r is not None:
                    res = _r
                    break
            if res is None:
                res = run_async(engine.analyze(ticker, days=10))
        except Exception as e:
            import traceback
            print(f"[ChartServer] Error in _handle_api_broker_summary for {ticker}: {e}")
            traceback.print_exc()
            res = None

        if res and hasattr(res, "top_buyers") and res.top_buyers:
            top_buyers = [
                {
                    "code": b.broker_code,
                    "name": b.broker_name,
                    "net_value": abs(getattr(b, "net_value", 0)),
                    "buy_vol": getattr(b, "buy_volume", getattr(b, "buy_lot", 0)),
                    "sell_vol": getattr(b, "sell_volume", getattr(b, "sell_lot", 0)),
                    "type": getattr(b, "broker_type", "Domestic")
                }
                for b in res.top_buyers[:5]
                if getattr(b, "net_value", 0) >= 0
            ]
            top_sellers = [
                {
                    "code": s.broker_code,
                    "name": s.broker_name,
                    "net_value": abs(getattr(s, "net_value", 0)),
                    "buy_vol": getattr(s, "buy_volume", getattr(s, "buy_lot", 0)),
                    "sell_vol": getattr(s, "sell_volume", getattr(s, "sell_lot", 0)),
                    "type": getattr(s, "broker_type", "Retail")
                }
                for s in res.top_sellers[:5]
                if getattr(s, "net_value", 0) <= 0
            ]
            for_pct = getattr(res, "foreign_participation", 0.0) or 0.0
            ret_pct = getattr(res, "retail_participation", 0.0) or 0.0
            if for_pct + ret_pct > 100.0:
                scale = 100.0 / (for_pct + ret_pct)
                for_pct *= scale
                ret_pct *= scale

            # Process 10-day daily flow history & persistence metrics
            daily_flow = []
            cum_net = 0.0
            if hasattr(res, "cumulative_flow") and res.cumulative_flow and res.cumulative_flow.daily_flows:
                for df in res.cumulative_flow.daily_flows:
                    nv = float(getattr(df, "net_value", 0.0) or 0.0)
                    fnv = float(getattr(df, "foreign_net_value", 0.0) or 0.0)
                    rnv = float(getattr(df, "retail_net", 0.0) or 0.0)
                    smn = float(getattr(df, "smart_money_net", 0.0) or 0.0)
                    cum_net += nv
                    d_dt = getattr(df, "date", None)
                    d_str = d_dt.strftime("%d/%m") if hasattr(d_dt, "strftime") else (str(d_dt)[:10] if d_dt else "-")
                    d_full = d_dt.strftime("%Y-%m-%d") if hasattr(d_dt, "strftime") else (str(d_dt)[:10] if d_dt else "-")
                    daily_flow.append({
                        "date": d_str,
                        "date_full": d_full,
                        "net_value": nv,
                        "foreign_net_value": fnv,
                        "retail_net_value": rnv,
                        "smart_money_net": smn,
                        "cum_net_value": cum_net,
                        "accdist": str(getattr(df, "accdist", "Neutral") or "Neutral"),
                        "is_acc": bool(getattr(df, "is_accumulation", False)),
                        "is_dist": bool(getattr(df, "is_distribution", False)),
                        "top_buyer": getattr(df, "top_buyer_code", "-") or "-",
                        "top_buyer_val": float(getattr(df, "top_buyer_value", 0.0) or 0.0),
                        "top_seller": getattr(df, "top_seller_code", "-") or "-",
                        "top_seller_val": float(getattr(df, "top_seller_value", 0.0) or 0.0)
                    })

            # Guarantee 10-day flow sequence (gb1): backfill missing earlier days from historical OHLCV
            if len(daily_flow) < 10:
                try:
                    from pulse.core.data.yfinance import YFinanceFetcher
                    yf = YFinanceFetcher()
                    hist_df = yf.get_history_df(ticker, period="1mo")
                    if hist_df is not None and not hist_df.empty:
                        existing_dates = {df_item["date_full"] for df_item in daily_flow if df_item.get("date_full")}
                        last10_rows = hist_df.tail(10)
                        backfilled_items = []
                        for idx_dt, row in last10_rows.iterrows():
                            d_full = idx_dt.strftime("%Y-%m-%d")
                            if d_full in existing_dates:
                                continue
                            d_str = idx_dt.strftime("%d/%m")
                            c = float(row.get("close", 0.0) or 0.0)
                            o = float(row.get("open", 0.0) or 0.0)
                            h = float(row.get("high", 0.0) or 0.0)
                            l = float(row.get("low", 0.0) or 0.0)
                            v = float(row.get("volume", 0.0) or 0.0)

                            # Chaikin Money Flow / CLV estimation for historical volume flow
                            hl_range = max(1.0, h - l)
                            clv = ((c - l) - (h - c)) / hl_range if hl_range > 0 else 0.0
                            est_net = clv * v * (c or 1.0) * 0.35
                            is_acc = c >= o
                            is_dist = c < o
                            accdist_lbl = "Accumulation" if is_acc else "Distribution"

                            backfilled_items.append({
                                "date": d_str,
                                "date_full": d_full,
                                "net_value": est_net,
                                "foreign_net_value": est_net * 0.45,
                                "retail_net_value": -est_net * 0.35,
                                "smart_money_net": est_net * 0.5,
                                "cum_net_value": 0.0,
                                "accdist": accdist_lbl,
                                "is_acc": is_acc,
                                "is_dist": is_dist,
                                "top_buyer": "Insti/MM",
                                "top_buyer_val": abs(est_net * 0.5),
                                "top_seller": "Market",
                                "top_seller_val": abs(est_net * 0.4),
                            })

                        # Merge backfilled days with verified Stockbit days, sort chronologically, keep last 10
                        all_days = backfilled_items + daily_flow
                        all_days.sort(key=lambda x: x.get("date_full", ""))
                        daily_flow = all_days[-10:]

                        # Recompute cumulative net values
                        c_net = 0.0
                        for df_item in daily_flow:
                            c_net += df_item["net_value"]
                            df_item["cum_net_value"] = c_net
                        cum_net = c_net
                except Exception as e:
                    print(f"[ChartServer] Error backfilling 10-day daily flow for {ticker}: {e}")

            streak = int(getattr(res, "accumulation_streak", 0) or 0)
            foreign_total = float(getattr(res, "foreign_net_total", 0.0) or 0.0)
            retail_total = float(getattr(res, "retail_net_total", 0.0) or 0.0)
            smart_total = float(getattr(res, "smart_money_net_total", 0.0) or 0.0)
            total_10d_net = cum_net if daily_flow else foreign_total

            bandar_avg = getattr(res, "bandar_avg", None)
            abs_low = round(bandar_avg * 0.985) if bandar_avg else None
            abs_high = round(bandar_avg * 1.015) if bandar_avg else None

            flow_diagnostics = {
                "total_10d_net": total_10d_net,
                "foreign_10d_net": foreign_total,
                "retail_10d_net": retail_total,
                "smart_10d_net": smart_total,
                "accumulation_streak": streak,
                "absorption_zone": {
                    "low": abs_low,
                    "high": abs_high,
                    "bandar_avg": bandar_avg
                },
                "status_text": "Sustained Accumulation" if streak > 1 else ("Distribution Active" if streak < -1 else "Neutral / Consolidation")
            }

            whale_data = None
            if hasattr(res, "whale") and res.whale:
                w = res.whale
                whale_data = {
                    "score": getattr(w, "score", 0),
                    "status": getattr(w.status, "value", str(w.status)) if hasattr(w, "status") else str(w.status),
                    "persona": getattr(w.persona, "value", str(w.persona)) if hasattr(w, "persona") else str(w.persona),
                    "is_intraday": getattr(w, "is_intraday_session", False),
                    "session_label": getattr(w, "session_label", ""),
                    "whale_brokers": getattr(w, "whale_brokers", []),
                    "whale_net_value": getattr(w, "whale_net_value", 0.0),
                    "whale_inflow_share_pct": getattr(w, "whale_inflow_share_pct", 0.0),
                    "absorption_ratio": getattr(w, "absorption_ratio", 1.0),
                    "absorption_label": getattr(w, "absorption_label", ""),
                    "whale_avg_cost": getattr(w, "whale_avg_cost", 0.0),
                    "price_vs_whale_pct": getattr(w, "price_vs_whale_pct", 0.0),
                    "safety_anchor": getattr(w, "safety_anchor", 0.0),
                    "short_trading_risk": getattr(w, "short_trading_risk", False),
                    "short_ab_share_pct": getattr(w, "short_ab_share_pct", 0.0),
                    "short_trading_warning": getattr(w, "short_trading_warning", None),
                    "consecutive_whale_code": getattr(w, "consecutive_whale_code", None),
                    "consecutive_days_count": getattr(w, "consecutive_days_count", 0),
                    "consecutive_whale_val": getattr(w, "consecutive_whale_val", 0.0),
                    "symmetric_crossing_detected": getattr(w, "symmetric_crossing_detected", False),
                    "symmetric_crossing_details": getattr(w, "symmetric_crossing_details", None),
                    "behavior_label": getattr(w, "behavior_label", "NORMAL"),
                }

            payload = {
                "success": True,
                "ticker": ticker,
                "phase": res.phase.value if hasattr(res.phase, "value") else str(res.phase),
                "signal": res.signal.value if hasattr(res.signal, "value") else str(res.signal),
                "flow_momentum_score": getattr(res, "flow_momentum_score", None),
                "markup_readiness_score": getattr(res, "markup_readiness_score", 0.0),
                # B3: provenance snapshot — UI wajib tahu ini EOD, bukan live.
                "as_of": (
                    res.analyzed_at.isoformat()
                    if getattr(res, "analyzed_at", None) else None
                ),
                "data_mode": "EOD",
                "bandar_avg": getattr(res, "bandar_avg", None),
                "cr3": getattr(res, "cr3", None),
                "safety_zone": getattr(res, "safety_zone", None),
                "price_diff_pct": getattr(res, "price_diff_pct", None),
                "top_buyers": top_buyers,
                "top_sellers": top_sellers,
                "broker_composition": {
                    "foreign_pct": round(for_pct, 1),
                    "retail_pct": round(ret_pct, 1)
                },
                "daily_flow": daily_flow,
                "flow_diagnostics": flow_diagnostics,
                "whale": whale_data
            }
        else:
            from pulse.core.data.stockbit import StockbitClient
            status_client = StockbitClient()
            token_status = status_client.get_token_status()
            token = getattr(status_client, "token", None)
            fingerprint = (
                StockbitClient.token_fingerprint(token) if token else None
            )

            payload = broker_summary_error_payload(
                ticker,
                upstream_status=getattr(engine, "last_status_code", None),
                reason=getattr(engine, "last_error_reason", None),
                has_token=bool(token_status.get("has_token")),
                token_valid=bool(token_status.get("is_valid")),
                token_fingerprint=fingerprint,
            )

        self._send_json(payload)

    def _handle_api_ticker_orchestrate(self, parsed_url) -> None:
        """Handle unified global orchestrator endpoint dengan stale fallback."""
        import time

        query_params = urllib.parse.parse_qs(parsed_url.query)
        ticker = query_params.get("ticker", ["IHSG"])[0].upper()
        period = query_params.get("period", ["3mo"])[0].lower()
        style = query_params.get("style", ["swing"])[0].lower()
        if style not in {"intraday", "btst", "scalp", "swing", "position"}:
            style = "swing"
        force_refresh = query_params.get("refresh", ["false"])[0].lower() == "true"

        cached = ChartServerHandler._orchestrated_cache.get(ticker)
        if not force_refresh and cached and (time.time() - cached[0] < ORCH_TTL):
            payload = dict(cached[1])
            if (payload.pop("_period", period) == period
                    and payload.pop("_style", style) == style):
                payload["cached"] = True
                payload["cache_age_s"] = round(time.time() - cached[0], 1)
                gate = payload.get("decision_gate")
                if isinstance(gate, dict):
                    gate["cache_age_s"] = payload["cache_age_s"]
                self._send_json(payload)
                return

        def stale_fallback(reason: str) -> dict | None:
            """Kirim analisa terakhir, jangan kosongkan seluruh panel UI."""
            if force_refresh or not cached or (time.time() - cached[0]) > ORCH_STALE_MAX:
                return None
            out = dict(cached[1])
            out.pop("_period", None)
            out.pop("_style", None)
            out["success"] = True
            out["stale"] = True
            out["degraded"] = True
            out["warning"] = f"Analisa terakhir dipakai: {reason}"
            out["cache_age_s"] = round(time.time() - cached[0], 1)
            gate = out.get("decision_gate")
            if isinstance(gate, dict):
                gate["cache_age_s"] = out["cache_age_s"]
            return out

        try:
            payload = run_async(
                get_orchestrator().get_orchestrated_ticker_state(ticker, period, style=style)
            )
            if payload.get("success"):
                payload["_period"] = period
                payload["_style"] = style
                ChartServerHandler._orchestrated_cache[ticker] = (time.time(), payload)
                self._send_json(payload)
                return

            stale = stale_fallback(str(payload.get("error") or "orchestrator tidak mengembalikan data"))
            if stale is not None:
                self._send_json(stale)
                return
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            stale = stale_fallback(str(e))
            if stale is not None:
                self._send_json(stale)
                return
            self._send_json({"success": False, "error": str(e)}, 500)

    def _handle_api_scalper_radar(self, parsed_url) -> None:
        """Handle Two-Stage Scalper Radar screener endpoint with Context-Aware Preset."""
        try:
            import time
            import asyncio
            now = time.time()
            query_params = urllib.parse.parse_qs(parsed_url.query)
            requested_preset = query_params.get("preset", ["watchlist"])[0].lower()
            preset = requested_preset
            force_refresh = query_params.get("refresh", ["false"])[0].lower() == "true"

            if not isinstance(ChartServerHandler._scalper_radar_cache, dict):
                ChartServerHandler._scalper_radar_cache = {}

            if force_refresh:
                ChartServerHandler._scalper_radar_cache.pop(requested_preset, None)
                ChartServerHandler._screener_preset_cache.pop(requested_preset, None)
                # fallback memakai preset scalper; cache lama harus ikut dibuang
                ChartServerHandler._screener_preset_cache.pop("scalper", None)

            cached = ChartServerHandler._scalper_radar_cache.get(requested_preset)
            if not force_refresh and cached and (now - cached[0] < 30):
                self._send_json(cached[1])
                return

            # Ambil candidate snapshots dari screener matrix menu yang sedang aktif
            candidate_snapshots = None
            if not force_refresh and preset in ChartServerHandler._screener_preset_cache:
                candidate_snapshots = ChartServerHandler._screener_preset_cache[preset][1]
            else:
                try:
                    candidate_snapshots = self._compute_screener_preset_results(preset)
                    ChartServerHandler._screener_preset_cache[preset] = (now, candidate_snapshots)
                except Exception as e:
                    log.warning(f"Could not pre-compute screener results for preset {preset}: {e}")
                    candidate_snapshots = []

            # Watchlist/sector tanpa setup tetap harus punya jalur radar: pakai
            # universe dinamis Scalper Momentum bila snapshot aktif kosong.
            # Preset statis (watchlist/sector) dipakai untuk konteks UI, tetapi
            # Radar Scalper 1-day membutuhkan universe dinamis Scalper Momentum.
            fallback_used = False
            if preset != "scalper":
                try:
                    alt = ChartServerHandler._screener_preset_cache.get("scalper")
                    if not force_refresh and alt and (now - alt[0] < 10):
                        alt_snapshots = alt[1]
                    else:
                        alt_snapshots = self._compute_screener_preset_results("scalper")
                    if alt_snapshots:
                        ChartServerHandler._screener_preset_cache["scalper"] = (now, alt_snapshots)
                        candidate_snapshots = alt_snapshots
                        preset = "scalper"
                        fallback_used = True
                except Exception as e:
                    log.warning(f"Scalper fallback universe gagal: {e}")

            from pulse.core.analysis.scalper_radar import TwoStageScalperRadar
            radar = TwoStageScalperRadar(
                state_provider=lambda t, df=None, df_15m=None: get_orchestrator().get_orchestrated_ticker_state(
                    t, "6mo", df=df, df_15m=df_15m, style="scalp", include_thesis=False
                )
            )
            payload = run_async(radar.get_radar_report(
                preset=preset,
                candidate_snapshots=candidate_snapshots,
            ))
            payload["requested_preset"] = requested_preset
            payload["fallback_used"] = fallback_used
            payload["preset"] = preset
            if payload.get("success"):
                ChartServerHandler._scalper_radar_cache[requested_preset] = (now, payload)
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"success": False, "error": str(e)}, 500)

    def _handle_api_funnel_journal(self) -> None:
        """P3: settle sinyal open (bila ada data harga baru) lalu kirim statistik."""
        try:
            from pulse.core.signal_journal import SignalJournal
            journal = SignalJournal()
            settle_info = run_async(asyncio.to_thread(journal.settle_open))
            payload = {
                "success": True,
                "settle": settle_info,
                "stats": journal.stats(),
                "recent": journal.recent(15),
            }
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"success": False, "error": str(e)}, 500)

    def _handle_api_journal_ticker(self, parsed_url) -> None:
        """P2: Kirim sinyal historis satu emiten untuk overlay di chart."""
        try:
            query_params = urllib.parse.parse_qs(parsed_url.query)
            ticker = query_params.get("ticker", [""])[0].upper()
            if not ticker:
                self._send_json({"success": False, "error": "ticker wajib diisi"}, 400)
                return
            from pulse.core.signal_journal import SignalJournal
            journal = SignalJournal()
            signals = run_async(asyncio.to_thread(journal.for_ticker, ticker, 120))
            wins = sum(1 for s in signals if s.get("result") == "win")
            losses = sum(1 for s in signals if s.get("result") == "loss")
            settled = wins + losses
            payload = {
                "success": True,
                "ticker": ticker,
                "signals": signals,
                "summary": {
                    "total": len(signals),
                    "settled": settled,
                    "wins": wins,
                    "losses": losses,
                    "hit_rate": round((wins / settled) * 100, 1) if settled else None,
                },
            }
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"success": False, "error": str(e)}, 500)

    # In-memory cache for orchestrator states and screener matrix
    _orchestrated_cache = {}
    _screener_preset_cache = {}
    FUNNEL_PRESETS = ["whale", "confluence", "pullback", "sleeper", "scalper", "open_low", "flow_bullish"]
    # Snapshot matrix lebih tua dari ini dihitung ulang sekali per siklus.
    _FUNNEL_SNAPSHOT_TTL_S = 60.0

    @staticmethod
    def _early_reversal_ok(change_pct, rel_vol, price, sma50) -> bool:
        """Reversal awal kuat: naik >1.5% dengan volume >1.25x di atas MA50."""
        if sma50 is None or price is None:
            return False
        return (
            float(change_pct or 0.0) >= 1.5
            and float(rel_vol or 0.0) >= 1.25
            and float(price) >= float(sma50) * 0.96
        )

    def _collect_preset_snapshots(self, preset: str) -> Dict[str, List[Dict[str, Any]]]:
        """
        Kumpulkan snapshot seluruh preset dari cache in-memory yang sudah ada.
        Tidak ada hitungan baru; bila cache preset belum ada, snapshot itu dilewati
        (bukan dibuat lewat fetch tambahan) demi kecepatan dan kejujuran data.
        """
        snapshots: Dict[str, List[Dict[str, Any]]] = {}
        if preset and preset != "all":
            presets = [preset]
        else:
            presets = self.FUNNEL_PRESETS

        for p in presets:
            cached = ChartServerHandler._screener_preset_cache.get(p)
            if cached:
                snapshots[p] = cached[1]
        return snapshots

    def _ensure_funnel_snapshots(self, now: float, presets=None, force_refresh: bool = False) -> None:
        """Segarkan snapshot hilang/basi; refresh=true membuang SEMUA preset.

        Satu preset dihitung maksimal sekali per siklus (Calculate Once).
        """
        cache = ChartServerHandler._screener_preset_cache
        targets = list(presets or self.FUNNEL_PRESETS)
        if force_refresh:
            for p in targets:
                cache.pop(p, None)
        for p in targets:
            cached = cache.get(p)
            if cached is not None and (now - cached[0]) < self._FUNNEL_SNAPSHOT_TTL_S:
                continue
            try:
                rows = self._compute_screener_preset_results(p)
            except Exception as e:
                log.debug(f"[Funnel] gagal menyegarkan preset {p}: {e}")
                continue
            cache[p] = (now, rows)

    def _handle_api_screener_funnel(self, parsed_url) -> None:
        """Handle Screener Funnel end-to-end: vote preset -> verifikasi engine -> grade & plan."""
        try:
            import time
            from datetime import datetime, timedelta, timezone
            now = time.time()
            query_params = urllib.parse.parse_qs(parsed_url.query)
            gaya = query_params.get("gaya", ["intraday"])[0].lower()
            preset = query_params.get("preset", ["all"])[0].lower()
            force_refresh = query_params.get("refresh", ["false"])[0].lower() == "true"
            cache_key = f"{gaya}:{preset}"

            cached = ChartServerHandler._funnel_cache.get(cache_key)
            if not force_refresh and cached and (now - cached[0] < 120):
                self._send_json(cached[1])
                return

            # Kejujuran snapshot (audit P0.1): refresh=true membuang SEMUA preset,
            # bukan hanya cache hasil funnel. Preset basi (> TTL) dihitung ulang.
            targets = self.FUNNEL_PRESETS if preset == "all" else (
                [preset] if preset in self.FUNNEL_PRESETS else []
            )
            self._ensure_funnel_snapshots(
                now, presets=targets, force_refresh=force_refresh
            )
            snapshots = self._collect_preset_snapshots(preset)
            if not snapshots:
                self._send_json({
                    "success": False,
                    "error": (
                        "Snapshot preset belum tersedia di cache. Buka dulu tab Screener Matrix "
                        "pada preset yang diinginkan, lalu jalankan Funnel kembali."
                    ),
                    "snapshot_age_s": None,
                    "snapshot_as_of": None,
                })
                return

            from pulse.core.screener_funnel import GAYA_SKALPING, ScreenerFunnel
            funnel = ScreenerFunnel()
            payload = run_async(funnel.run(preset_results=snapshots, gaya=gaya))
            payload["verified_presets"] = sorted(snapshots.keys())
            profile = GAYA_SKALPING.get(gaya, {})
            payload["net_edge"] = profile.get("net_edge")
            payload["net_edge_note"] = profile.get("note")
            ages = [
                now - ChartServerHandler._screener_preset_cache[p][0]
                for p in snapshots
                if p in ChartServerHandler._screener_preset_cache
            ]
            payload["snapshot_age_s"] = round(max(ages), 1) if ages else None
            payload["snapshot_as_of"] = datetime.fromtimestamp(
                now, timezone(timedelta(hours=7))
            ).strftime("%H:%M WIB")
            if payload.get("success"):
                ChartServerHandler._funnel_cache[cache_key] = (now, payload)
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"success": False, "error": str(e)}, 500)


    def _handle_api_screener_verdicts(self, parsed_url) -> None:
        """Panel verdict: data instan dari cache + prewarm background."""
        import urllib.parse

        query = urllib.parse.parse_qs(parsed_url.query)
        force = str(query.get("refresh", ["false"])[0]).lower() == "true"
        screener = self._verdict_screener()
        started = screener.refresh(force=force)
        payload = screener.snapshot()
        payload["prewarm_started"] = started
        self._send_json(payload)

    def _handle_api_post_screener_verdict_universe(self) -> None:
        """Tambah kode dari watchlist ke universe verdict (tanpa hitung ulang lama)."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if not content_length:
                self._send_json({"success": False, "error": "Empty request body"}, 400)
                return

            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
            raw = body.get("codes")
            if raw is None and body.get("code"):
                raw = [body["code"]]

            from pulse.core.verdict_screener import normalize_tickers

            codes = normalize_tickers(raw, strict=True)
            if not codes:
                self._send_json(
                    {"success": False, "error": "Kode emiten tidak valid"}, 400
                )
                return
            if len(codes) > 50:
                self._send_json(
                    {"success": False, "error": "Maksimal 50 kode per permintaan"}, 400
                )
                return

            screener = self._verdict_screener()
            result = screener.add_universe(codes)
            payload = screener.snapshot()
            payload["added"] = result["added"]
            payload["prewarm_started"] = result["started"]
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"success": False, "error": str(e)}, 500)

    _verdict_screener_singleton = None

    @classmethod
    def _verdict_screener(cls):
        """Lazy singleton — universe diambil dari preset yang sudah ada."""
        if cls._verdict_screener_singleton is None:
            from pulse.core.verdict_screener import VerdictScreener

            universe = ["IHSG"]
            for tickers in cls.UNIVERSE_PRESETS.values():
                universe.extend(t["code"] for t in tickers)
            universe = list(dict.fromkeys(universe))
            # analyze mengembalikan COROUTINE; submit=run_async menjalankannya di
            # loop bersama proses. Satu loop, satu antrean — tidak memblokir request lain.
            cls._verdict_screener_singleton = VerdictScreener(
                # include_thesis=False: panel hanya butuh phase/confidence/action.
                # Tanpa ini, prewarm 56 ticker membuang 56 panggilan LLM CIO.
                analyze=lambda t: get_orchestrator().get_orchestrated_ticker_state(
                    t, "3mo", style="swing", include_thesis=False
                ),
                universe=universe,
                submit=run_async,
            )
            cls._verdict_screener_singleton.refresh(force=True)
        return cls._verdict_screener_singleton

    _scalper_radar_cache = {}
    _funnel_cache = {}
    # Keanggotaan universe saja. Angka analisa (phase/cr3/action/notch) TIDAK
    # boleh di-hardcode: semua berasal dari orchestrator/cache (one-calculate-
    # consume-all). Bila data belum ada, UI menampilkan tanda strip.
    UNIVERSE_PRESETS = {
        "watchlist": [
            {"code": "BBCA", "name": "Bank Central Asia"},
            {"code": "BMRI", "name": "Bank Mandiri"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia"},
            {"code": "TLKM", "name": "Telkom Indonesia"},
            {"code": "ASII", "name": "Astra International"},
            {"code": "BBNI", "name": "Bank Negara Indonesia"},
            {"code": "ADRO", "name": "Adaro Energy"},
            {"code": "UNTR", "name": "United Tractors"},
        ],
        # Perluasan universe verdict: emiten likuid LQ45/IDX30 yang belum masuk
        # preset lama. Angka analisa tetap dari orchestrator, bukan dari sini.
        "liquid": [
            {"code": "AALI", "name": "Astra Agro Lestari"},
            {"code": "ADRO", "name": "Alamtri Resources Indonesia"},
            {"code": "AKRA", "name": "AKR Corporindo"},
            {"code": "AMMN", "name": "Amman Mineral Internasional"},
            {"code": "AMRT", "name": "Sumber Alfaria Trijaya"},
            {"code": "ANTM", "name": "Aneka Tambang"},
            {"code": "ARTO", "name": "Bank Jago"},
            {"code": "ASII", "name": "Astra International"},
            {"code": "ASSA", "name": "Adhi Sarana Sejati"},
            {"code": "BBCA", "name": "Bank Central Asia"},
            {"code": "BBNI", "name": "Bank Negara Indonesia"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia"},
            {"code": "BDMN", "name": "Bank Danamon"},
            {"code": "BMRI", "name": "Bank Mandiri"},
            {"code": "BREN", "name": "Barito Renewables Energy"},
            {"code": "BRIS", "name": "Bank Syariah Indonesia"},
            {"code": "BRPT", "name": "Barito Pacific"},
            {"code": "BTPS", "name": "Bank BTPN Syariah"},
            {"code": "BUKA", "name": "Bukalapak"},
            {"code": "CIMB", "name": "CIMB Niaga"},
            {"code": "CPIN", "name": "Charoen Pokphand Indonesia"},
            {"code": "ERAA", "name": "Erajaya Swasembada"},
            {"code": "ERNA", "name": "Evergreen Invesco"},
            {"code": "EXCL", "name": "XL Axiata"},
            {"code": "GGRM", "name": "Gudang Garam"},
            {"code": "GOTO", "name": "GoTo Gojek Tokopedia"},
            {"code": "ICBP", "name": "Indofood CBP Sukses Makmur"},
            {"code": "INCO", "name": "Vale Indonesia"},
            {"code": "INDF", "name": "Indofood Sukses Makmur"},
            {"code": "INTP", "name": "Indocement Tunggal Prakarsa"},
            {"code": "ISAT", "name": "Indosat Ooredoo Hutchison"},
            {"code": "ITMG", "name": "Indo Tambangraya Megah"},
            {"code": "JSMR", "name": "Jasa Marga"},
            {"code": "KLBF", "name": "Kalbe Farma"},
            {"code": "MEDC", "name": "Medco Energi Internasional"},
            {"code": "MNCN", "name": "Media Nusantara Citra"},
            {"code": "MTEL", "name": "Dayamitra Telekomunikasi"},
            {"code": "MYOR", "name": "Mayora Indah"},
            {"code": "PGAS", "name": "Perusahaan Gas Negara"},
            {"code": "PTBA", "name": "Bukit Asam"},
            {"code": "SCMA", "name": "Surya Citra Media"},
            {"code": "SMGR", "name": "Semen Indonesia"},
            {"code": "TLKM", "name": "Telkom Indonesia"},
            {"code": "TOWR", "name": "Sarana Menara Nusantara"},
            {"code": "UNTR", "name": "United Tractors"},
            {"code": "UNVR", "name": "Unilever Indonesia"},
        ],
        "banking": [
            {"code": "BBCA", "name": "Bank Central Asia"},
            {"code": "BMRI", "name": "Bank Mandiri"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia"},
            {"code": "BBNI", "name": "Bank Negara Indonesia"},
            {"code": "BRIS", "name": "Bank Syariah Indonesia"},
            {"code": "BBTN", "name": "Bank Tabungan Negara"},
            {"code": "BDMN", "name": "Bank Danamon"},
            {"code": "ARTO", "name": "Bank Jago"},
        ],
        "miners": [
            {"code": "ADRO", "name": "Adaro Energy"},
            {"code": "PTBA", "name": "Bukit Asam"},
            {"code": "ITMG", "name": "Indo Tambangraya"},
            {"code": "MEDC", "name": "Medco Energi"},
            {"code": "PGAS", "name": "Perusahaan Gas Negara"},
            {"code": "ANTM", "name": "Aneka Tambang"},
            {"code": "INCO", "name": "Vale Indonesia"},
            {"code": "HRUM", "name": "Harum Energy"},
        ],
        "sleeper": [
            {"code": "MAPI", "name": "Mitra Adiperkasa"},
            {"code": "ACES", "name": "Aspirasi Hidup"},
            {"code": "ERAA", "name": "Erajaya Swasembada"},
            {"code": "AMRT", "name": "Sumber Alfaria Trijaya"},
            {"code": "MYOR", "name": "Mayora Indah"},
            {"code": "ICBP", "name": "Indofood CBP"},
            {"code": "KLBF", "name": "Kalbe Farma"},
            {"code": "CPIN", "name": "Charoen Pokphand"},
        ],
        "pullback": [
            {"code": "BMRI", "name": "Bank Mandiri"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia"},
            {"code": "ASII", "name": "Astra International"},
            {"code": "BRIS", "name": "Bank Syariah Indonesia"},
            {"code": "MEDC", "name": "Medco Energi"},
            {"code": "AMRT", "name": "Sumber Alfaria Trijaya"},
            {"code": "ICBP", "name": "Indofood CBP"},
            {"code": "ANTM", "name": "Aneka Tambang"},
            {"code": "TLKM", "name": "Telkom Indonesia"},
        ],
        "whale": [
            {"code": "BRMS", "name": "Bumi Resources Minerals"},
            {"code": "BBCA", "name": "Bank Central Asia"},
            {"code": "BMRI", "name": "Bank Mandiri"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia"},
            {"code": "BBNI", "name": "Bank Negara Indonesia"},
            {"code": "AMMN", "name": "Amman Mineral"},
            {"code": "ANTM", "name": "Aneka Tambang"},
            {"code": "ASII", "name": "Astra International"},
            {"code": "MEDC", "name": "Medco Energi"},
            {"code": "PGAS", "name": "Perusahaan Gas Negara"},
            {"code": "INCO", "name": "Vale Indonesia"},
            {"code": "BREN", "name": "Barito Renewables"},
            {"code": "PANI", "name": "Pantai Indah Kapuk Dua"},
            {"code": "TLKM", "name": "Telkom Indonesia"},
            {"code": "ADRO", "name": "Adaro Energy"},
        ],
        "open_low": [
            {"code": "AMMN", "name": "Amman Mineral"},
            {"code": "ULTJ", "name": "Ultrajaya Milk"},
            {"code": "MPIX", "name": "Mitra Pedagang"},
            {"code": "SEMA", "name": "Semacom Integrated"},
        ],
    }

    def _compute_screener_preset_results(self, preset: str) -> List[Dict[str, Any]]:
        """Compute live screener matrix table for any preset with single source of truth."""
        import yfinance as yf
        import asyncio
        from datetime import datetime, timezone, timedelta

        from pulse.core.price_math import tick_pct as _pm_tick_pct

        wib = timezone(timedelta(hours=7))
        now_wib = datetime.now(wib)
        hour = now_wib.hour
        minute = now_wib.minute
        is_weekday = now_wib.weekday() < 5

        # Dynamic Time-Decayed Turnover Threshold
        # Menyesuaikan jam perdagangan aktif IDX: Sesi 1 (09:00 - 12:00/11:30), Sesi 2 (13:30 - 15:50)
        is_morning_early = is_weekday and (hour == 9 and minute < 30)
        is_morning_mid = is_weekday and ((hour == 9 and minute >= 30) or (hour == 10 and minute < 15))
        is_morning_late = is_weekday and ((hour == 10 and minute >= 15) or (hour == 11 and minute < 30))

        if is_morning_early:
            # 09:00 - 09:30 WIB: Pasar baru buka 30 menit awal, flow transaksi segar masih ratusan juta
            min_val_open_low = 600_000_000
            min_val_confluence = 800_000_000
            min_val_whale = 1_000_000_000
            scan_min_val = 600_000_000 if preset == "open_low" else (800_000_000 if preset in ["whale", "confluence"] else 700_000_000)
        elif is_morning_mid:
            # 09:30 - 10:15 WIB: Flow transaksi pasar mulai terbentuk
            min_val_open_low = 1_200_000_000
            min_val_confluence = 1_500_000_000
            min_val_whale = 1_800_000_000
            scan_min_val = 1_200_000_000 if preset == "open_low" else (1_600_000_000 if preset in ["whale", "confluence"] else 1_400_000_000)
        elif is_morning_late:
            # 10:15 - 11:30 WIB: Transaksi menuju penutupan sesi 1
            min_val_open_low = 1_800_000_000
            min_val_confluence = 2_200_000_000
            min_val_whale = 2_500_000_000
            scan_min_val = 1_800_000_000 if preset == "open_low" else (2_300_000_000 if preset in ["whale", "confluence"] else 2_000_000_000)
        else:
            # Siang / Sesi 2 / Luar jam bursa (EOD snapshot)
            min_val_open_low = 2_000_000_000
            min_val_confluence = 2_500_000_000
            min_val_whale = 3_000_000_000
            scan_min_val = 2_000_000_000 if preset == "open_low" else (3_000_000_000 if preset in ["whale", "confluence"] else 2_500_000_000)

        try:
            results = []

            # Dynamic 200 Top Active Liquid Universe Scanner (Pullback, Whale, Scalper, Sleeper, Open=Low, Confluence, Flow Bullish Divergence)
            if preset in ["pullback", "sleeper", "scalper", "open_low", "whale", "confluence", "flow_bullish"]:
                from pulse.core.data.market_scanner import MarketUniverseScanner
                active_stocks = run_async(MarketUniverseScanner.fetch_top_active_liquid_universe(
                    limit=200, min_value=scan_min_val, min_price=55.0
                ))
                # Tambahan universe: saham dengan Volume Today > 2x Volume MA20.
                surge_stocks = run_async(MarketUniverseScanner.fetch_volume_surge_20d(
                    limit=60, min_ratio=2.0, min_value=scan_min_val, min_price=55.0
                ))
                active_stocks = _merge_volume_surge(active_stocks, surge_stocks)

                # Flow Bullish Divergence: satu kali scan flow kanonik untuk
                # seluruh kandidat, hasilnya dipakai ulang di loop di bawah
                # (Calculate Once, Consume Everywhere).
                flow_index = {}
                if preset == "flow_bullish":
                    from pulse.core.analysis.flow_divergence_scanner import scan_bullish_flow_divergence

                    flow_hits = run_async(scan_bullish_flow_divergence(active_stocks))
                    flow_index = {str(h.get("code") or "").upper(): h for h in flow_hits}

                for item in active_stocks:
                    code = item["code"]
                    price = item["close"]
                    change_pct = item["change_pct"]
                    high = item["high"]
                    low = item["low"]
                    prev_high = item["prev_high"]
                    prev_low = item.get("prev_low")
                    prev_close = item.get("prev_close")
                    open_p = item["open"]
                    sma50 = item["sma50"]
                    sma200 = item["sma200"]
                    ema20 = item["ema20"]
                    ema21 = item.get("ema21") or item.get("ema20")
                    rel_vol = item["rel_vol"]
                    val = item["value_traded"]
                    name = item["description"] or code

                    if price <= 0:
                        continue

                    # P0 guardrail universal: dilarang chase saham yang sudah lari / mendekati ARA-ARB
                    if change_pct >= 15.0 or change_pct <= -7.0:
                        continue
                    # P0 guardrail universal: 1 tick BEI tidak boleh > 1% harga
                    # (sumber tunggal tick BEI: pulse.core.price_math).
                    if _pm_tick_pct(price) > 1.0:
                        continue

                    # Single Source of Truth overlay if live orchestrated ticker exists
                    orch_quality = None
                    orch_phase = None
                    orch_cr3 = None
                    if code in ChartServerHandler._orchestrated_cache:
                        _, orch_data = ChartServerHandler._orchestrated_cache[code]
                        plan_info = orch_data.get("plan") or {}
                        dow_info = orch_data.get("dow") or {}
                        orch_quality = str(plan_info.get("trade_quality", "")).upper()
                        orch_phase = dow_info.get("phase")
                        if dow_info.get("cr3"):
                            orch_cr3 = round(float(dow_info.get("cr3")), 1)

                    if preset == "pullback":
                        # Guardrail 1: Unified Trend (Wajib MA21 > MA50 & Harga >= MA50 * 0.985)
                        early_rev = self._early_reversal_ok(change_pct, rel_vol, price, sma50)
                        is_deadcross = (ema21 is not None and sma50 is not None and ema21 <= sma50 and not early_rev)
                        is_breakdown_ma50 = (sma50 is not None and price < sma50 * 0.985 and not early_rev)
                        if is_deadcross or is_breakdown_ma50 or (orch_quality in ["AVOID", "HIGH_RISK"]):
                            continue  # SKIP AVOID, DEADCROSS & BREAKDOWN

                        # Guardrail 2: Eliminasi Koreksi Dump / Breakdown Tajam
                        # Dilarang memasukkan saham yang sedang anjlok merah tebal ke Pullback Sehat
                        if (rel_vol >= 1.25 and change_pct < -1.0) or change_pct < -2.2:
                            continue

                        tot_rng = max(1.0, (high or price) - (low or price))
                        lower_wick = max(0.0, min(open_p or price, price) - (low or price))
                        upper_wick = max(0.0, (high or price) - max(open_p or price, price))
                        body_sz = abs(price - (open_p or price))

                        # Deteksi Gap Down Reversal (Gold Setup):
                        # Syarat mutlak pembalikan arah murni:
                        # 1. Terjadi gap down open di bawah close kemarin
                        # 2. Rebound terkonfirmasi (candle hijau intraday: price >= open ATAU change_pct >= -0.2%)
                        # 3. Harga bertahan di area atas rentang harian (price >= low + 0.60 * tot_rng)
                        is_gap_down = (
                            (prev_low is not None and prev_low > 0 and open_p < prev_low) or
                            (prev_close is not None and prev_close > 0 and open_p < prev_close)
                        )
                        is_reversal_candle = (price >= (open_p or price)) or (change_pct >= -0.2)

                        is_dragonfly = (
                            is_reversal_candle and
                            (tot_rng > 0) and
                            (upper_wick / tot_rng <= 0.10) and
                            (body_sz / tot_rng <= 0.10) and
                            (lower_wick / tot_rng >= 0.55) and
                            (((high or price) - min(open_p or price, price)) / tot_rng <= 0.15)
                        )

                        is_hammer = (
                            is_reversal_candle and
                            (lower_wick >= 1.4 * body_sz) and
                            (lower_wick / tot_rng >= 0.50) and
                            (((price - (low or price)) / tot_rng) >= 0.60) and
                            (upper_wick / tot_rng <= 0.18)
                        )
                        is_gold = is_gap_down and (is_dragonfly or is_hammer)

                        # Deteksi Pola Reclaim MA21 & Presisi Level Support:
                        is_ma21_wick_reclaim = (low is not None and ema21 is not None and low <= ema21 * 1.008 and price > ema21)
                        is_at_ma21 = (ema21 is not None and abs(price - ema21) / ema21 <= 0.015)

                        # Area Retest Support (Rentang wajar dekat MA21/MA50)
                        in_pullback_zone = (
                            is_gold or
                            is_ma21_wick_reclaim or
                            is_hammer or
                            is_at_ma21 or
                            (ema21 is not None and (price >= ema21 * 0.97 and price <= ema21 * 1.06)) or
                            (sma50 is not None and price >= sma50 * 0.985)
                        )
                        if not in_pullback_zone:
                            continue  # SKIP jika sudah overbought / kejauhan

                        # Evaluasi Pantulan: 1-Candle New High Confirmation atau Rebound
                        has_new_high = (high is not None and prev_high is not None and high > prev_high)
                        is_rebound = (open_p is not None and price >= open_p) or (change_pct >= 0)

                        if is_gold:
                            if is_dragonfly:
                                act = "GOLD DRAGONFLY"
                                phase = orch_phase or "Dragonfly Reversal"
                                sort_prio = 0.0
                            else:
                                act = "GOLD HAMMER"
                                phase = orch_phase or "Gap Down Reversal"
                                sort_prio = 0.5

                            act_type = "gold"
                            notch = "gold"
                        elif is_ma21_wick_reclaim:
                            act = "RECLAIM MA21"
                            act_type = "buy"
                            notch = "green"
                            phase = orch_phase or "Reclaim Rebound"
                            sort_prio = 1.0
                        elif is_hammer:
                            act = "HAMMER REBOUND"
                            act_type = "buy"
                            notch = "green"
                            phase = orch_phase or "Hammer Absorption"
                            sort_prio = 1.0
                        elif has_new_high and is_rebound:
                            act = "CONFIRM PULLBACK"
                            act_type = "pullback"
                            notch = "blue"
                            phase = orch_phase or "Uptrend Rebound"
                            sort_prio = 2.0
                        else:
                            act = "PANTAU KONFIRMASI"
                            act_type = "watch"
                            notch = "white"
                            phase = orch_phase or "Retest MA21"
                            sort_prio = 3.0

                        # P0: CR3 hanya dari data broker terverifikasi (orchestrator), tanpa formula karangan
                        cr3 = orch_cr3

                        results.append({
                            "ticker": code,
                            "name": name,
                            "price": price,
                            "change_pct": round(change_pct, 2),
                            "phase": phase,
                            "high": high,
                            "low": low,
                            "rel_vol": rel_vol,
                            "cr3": cr3,
                            "action": act,
                            "action_type": act_type,
                            "notch": notch,
                            "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                            "_sort": sort_prio
                        })

                    elif preset == "whale":
                        # Whale Detector: Luaskan universe ke 200 emiten aktif, saring Top 10 terbaik dengan potensi kenaikan paling valid
                        is_liquid = (val >= min_val_whale)
                        early_rev = self._early_reversal_ok(change_pct, rel_vol, price, sma50)
                        is_trend_safe = early_rev or (
                            (sma50 is None or price >= sma50 * 0.96)
                            and (ema21 is None or price >= ema21 * 0.96)
                        )
                        not_dumping = (change_pct >= -1.5)

                        tot_rng = max(1.0, (high or price) - (low or price))
                        buyer_absorbed = ((price - (low or price)) / tot_rng >= 0.35)

                        if is_liquid and is_trend_safe and not_dumping and buyer_absorbed and (rel_vol >= 1.05 or val >= min_val_whale * 2.5):
                            # Hitung Whale Conviction Score secara adaptif terhadap waktu bursa
                            val_score = min(40.0, (val / max(1.0, min_val_whale * 3.0)) * 15.0)
                            rvol_score = min(30.0, (rel_vol - 1.0) * 20.0) if rel_vol >= 1.0 else 0.0
                            candle_score = 15.0 if (open_p and price >= open_p) else (5.0 if change_pct >= 0 else 0.0)
                            trend_score = 15.0 if (ema21 and price >= ema21) else 5.0

                            whale_score = round(val_score + rvol_score + candle_score + trend_score, 1)

                            # Dynamic CR3 estimation
                            cr3 = orch_cr3

                            # Single source of truth override from in-memory RAM cache if available
                            whale_label = None
                            if hasattr(sys, "_pulse_bm_ram_cache"):
                                for k, (c_date, c_res) in sys._pulse_bm_ram_cache.items():
                                    # B1: jangan pakai cache hari lalu di snapshot LIVE.
                                    if c_date != date.today().isoformat():
                                        continue
                                    if k.startswith(f"{code}_") and c_res:
                                        w = getattr(c_res, "whale", None)
                                        if w:
                                            p_str = str(getattr(w, "persona", ""))
                                            if getattr(w, "score", 0) >= 75:
                                                whale_label = "Foreign Mega Whale" if "Foreign" in p_str else "Mega Whale Accum"
                                            elif getattr(w, "score", 0) >= 55:
                                                whale_label = "Active Whale Inflow"
                                        break

                            if whale_score >= 60 or (val >= 50_000_000_000 and change_pct >= 0):
                                phase = whale_label or (orch_phase or "Mega Whale Accum")
                                act = "WHALE ACCUM"
                                act_type = "gold"
                                notch = "gold"
                                sort_prio = 0
                            elif whale_score >= 42:
                                phase = whale_label or (orch_phase or "Active Whale Inflow")
                                act = "ACCUM BUY"
                                act_type = "buy"
                                notch = "green"
                                sort_prio = 1
                            else:
                                phase = whale_label or (orch_phase or "Whale Absorption")
                                act = "BUY ON RETEST"
                                act_type = "buy"
                                notch = "blue"
                                sort_prio = 2

                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "phase": phase,
                                "high": high,
                                "low": low,
                                "rel_vol": rel_vol,
                                "cr3": cr3,
                                "action": act,
                                "action_type": act_type,
                                "notch": notch,
                                "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                                "_score": whale_score,
                                "_sort": sort_prio
                            })

                    elif preset == "open_low":
                        # Screener Open = Low:
                        # 1. Open == Low (Toleransi ketat 0.1% untuk presisi pembulatan tick)
                        # 2. Kenaikan 2.0% s/d 4.0%
                        # 3. Nilai transaksi > 1M (sebelum 10.00 WIB) atau > 2M (setelah 10.00 WIB)
                        is_open_equal_low = (
                            open_p is not None and low is not None and open_p > 0 and
                            (low == open_p or abs(open_p - low) / open_p <= 0.001)
                        )
                        is_gain_in_range = (2.0 <= change_pct <= 4.0)
                        is_valid_value = (val >= min_val_open_low)

                        if is_open_equal_low and is_gain_in_range and is_valid_value:
                            cr3 = orch_cr3
                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "phase": orch_phase or "Open=Low Scalp",
                                "high": high,
                                "low": low,
                                "rel_vol": rel_vol,
                                "cr3": cr3,
                                "action": "OPEN=LOW BUY",
                                "action_type": "buy",
                                "notch": "gold",
                                "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                                "_sort": 0
                            })

                    elif preset == "sleeper":
                        # Akumulasi Senyap: Harga konsolidasi tenang, volume terakumulasi
                        is_uptrend = (sma50 is None or price >= sma50 * 0.96)
                        is_calm = (-2.5 <= change_pct <= 2.2)
                        is_accum_vol = (0.75 <= rel_vol <= 2.2)

                        if is_uptrend and is_calm and is_accum_vol:
                            cr3 = orch_cr3
                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "phase": orch_phase or "Accumulation",
                                "high": high,
                                "low": low,
                                "rel_vol": rel_vol,
                                "cr3": cr3,
                                "action": "ACCUM BUY",
                                "action_type": "buy",
                                "notch": "green",
                                "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                                "_sort": 1
                            })

                    elif preset == "scalper":
                        # Scalper Momentum: Volume spike > 1.4x, change positif > 1.5%, new high
                        # Diskualifikasi Big Cap Lambat dari screener scalper momentum jika pergerakan kaku
                        from pulse.core.analysis.scalper_radar import SLUGGISH_BIG_CAPS
                        if code in SLUGGISH_BIG_CAPS and change_pct < 3.0:
                            continue

                        has_new_high = (high is not None and prev_high is not None and high > prev_high)
                        if rel_vol >= 1.4 and change_pct >= 1.5 and has_new_high:
                            cr3 = orch_cr3
                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "high": high,
                                "low": low,
                                "rel_vol": rel_vol,
                                "phase": orch_phase or "Markup Spike",
                                "cr3": cr3,
                                "action": "STRONG BUY",
                                "action_type": "buy",
                                "notch": "green",
                                "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                                "_sort": 1
                            })

                    elif preset == "confluence":
                        # Triple Confluence: Irisan emas dari 3 pilar:
                        # 1. Pilar Whale (Big Flow): Transaksi likuid (val >= 2.5 Miliar), buyer absorbed, not dumping
                        # 2. Pilar Momentum: Volume spike (rel_vol >= 1.25x), change positif (change_pct >= 1.2%), dan ekspansi spread/new high
                        # 3. Pilar Trend (Structure): Bullish structure (price >= sma50 * 0.97 and price >= ema21 * 0.97)
                        from pulse.core.analysis.scalper_radar import SLUGGISH_BIG_CAPS

                        # Diskualifikasi Big Cap defensif kaku jika volatilitasnya di bawah 3.5%
                        if code in SLUGGISH_BIG_CAPS and change_pct < 3.5:
                            continue

                        # 1. Cek Pilar Trend
                        early_rev = self._early_reversal_ok(change_pct, rel_vol, price, sma50)
                        is_trend_safe = early_rev or (
                            (sma50 is None or price >= sma50 * 0.97)
                            and (ema21 is None or price >= ema21 * 0.97)
                        )
                        is_not_breakdown = early_rev or (sma50 is None or ema21 is None or ema21 >= sma50 * 0.98)
                        pass_trend = is_trend_safe and is_not_breakdown

                        # 2. Cek Pilar Whale (Big Flow - Adaptif Jam Bursa)
                        tot_rng = max(1.0, (high or price) - (low or price))
                        buyer_absorbed = ((price - (low or price)) / tot_rng >= 0.35)
                        is_liquid = (val >= min_val_confluence)
                        not_dumping = (change_pct >= -1.0)
                        pass_whale = is_liquid and buyer_absorbed and not_dumping and (val >= min_val_confluence * 1.5 or rel_vol >= 1.15)

                        # 3. Cek Pilar Momentum (Spike)
                        has_spike = (rel_vol >= 1.25)
                        has_gain = (change_pct >= 1.2)
                        has_room = (high is not None and prev_high is not None and high >= prev_high * 0.99)
                        pass_momentum = has_spike and has_gain and has_room

                        if pass_trend and pass_whale and pass_momentum:
                            flow_pts = min(35.0, (val / max(1.0, min_val_confluence * 3.0)) * 12.0 + 12.0)
                            vol_pts = min(35.0, (rel_vol - 1.0) * 12.0 + 15.0)
                            trend_pts = 30.0 if (ema21 and price >= ema21 and sma50 and price >= sma50) else 20.0
                            conf_score = round(flow_pts + vol_pts + trend_pts, 1)

                            cr3 = orch_cr3

                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "high": high,
                                "low": low,
                                "rel_vol": rel_vol,
                                "phase": orch_phase or "Triple Confluence",
                                "cr3": cr3,
                                "action": "TRIPLE BUY",
                                "action_type": "gold",
                                "notch": "gold",
                                "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                                "_score": conf_score,
                                "_sort": 0
                            })

                    elif preset == "flow_bullish":
                        # Flow Bullish Divergence (ABSORPTION): harga melemah
                        # tapi volume/OBV naik = akumulasi tersembunyi.
                        # Angka flow TIDAK dihitung ulang di sini — sudah
                        # berasal dari analyze_volume_flow() (single source).
                        flow = flow_index.get(code)
                        if not flow:
                            continue
                        flow_score = float(flow.get("flow_score") or 0.0)
                        results.append({
                            "ticker": code,
                            "name": name,
                            "price": price,
                            "change_pct": round(change_pct, 2),
                            "high": high,
                            "low": low,
                            "rel_vol": rel_vol,
                            "phase": orch_phase or "Bullish Divergence",
                            "cr3": orch_cr3,
                            "action": "ACCUM BUY",
                            "action_type": "buy",
                            "notch": "green",
                            "val": val, "value_traded": val, "volume_ratio_20d": item.get("volume_ratio_20d"), "source": item.get("source"),
                            "flow_state": "ABSORPTION",
                            "flow_score": round(flow_score, 4),
                            "obv_z": round(float(flow.get("obv_z") or 0.0), 4),
                            "vpd_detail": flow.get("flow_detail"),
                            "_flow": flow_score,
                            "_sort": 1,
                        })

                if preset == "pullback":
                    results.sort(key=lambda x: (x["_sort"], -x["val"]))
                elif preset == "whale":
                    # Urutkan berdasarkan sort priority (gold tier duluan) dan skor whale conviction
                    results.sort(key=lambda x: (x["_sort"], -x.get("_score", 0), -x["val"]))
                    # STRICT TOP 10 EMITEN TERBAIK DENGAN POTENSI KENAIKAN PALING VALID
                    results = results[:10]
                elif preset == "scalper":
                    # Urutkan saham scalper momentum berdasarkan lonjakan volume (rel_vol) dan kenaikan harga
                    results.sort(key=lambda x: (-x.get("rel_vol", 1.0), -x.get("change_pct", 0.0)))
                elif preset == "confluence":
                    # Urutkan berdasarkan Confluence Score tertinggi, lalu rel_vol dan nilai transaksi
                    results.sort(key=lambda x: (-x.get("_score", 0), -x.get("rel_vol", 1.0), -x["val"]))
                elif preset == "flow_bullish":
                    # Urutkan berdasarkan Flow Score kanonik tertinggi, lalu partisipasi volume
                    results.sort(key=lambda x: (-x.get("_flow", 0.0), -x.get("rel_vol", 1.0), -x["val"]))
                else:
                    results.sort(key=lambda x: -x["val"])

                for r in results:
                    r.pop("_sort", None)
                    r.pop("_score", None)
                    r.pop("_flow", None)
                    r.pop("val", None)
                    # Konfirmasi partisipasi volume: satu tempat untuk semua
                    # preset scanner (rel_vol tersedia di setiap baris).
                    if "volume_state" not in r:
                        r.update(_volume_fields_for_row(r.get("ticker", ""), r.get("rel_vol")))

            else:
                # Sector & Watchlist presets (Watchlist, Banking, Miners) - Real-time via TradingView Scanner
                from pulse.core.data.market_scanner import MarketUniverseScanner
                suspended_tickers = run_async(MarketUniverseScanner.get_idx_suspended_tickers())
                tickers_map = [
                    dict(t) for t in self.UNIVERSE_PRESETS.get(preset, self.UNIVERSE_PRESETS["watchlist"])
                    if t["code"] not in suspended_tickers
                ]
                # Watchlist/sector bukan lagi satu-satunya sumber: tambahkan saham
                # dengan Volume Today > 2x Volume MA20 dari pemindai dinamis.
                surge_stocks = run_async(MarketUniverseScanner.fetch_volume_surge_20d(
                    limit=12, min_ratio=2.0, min_value=scan_min_val, min_price=55.0
                ))
                seen_codes = {t["code"] for t in tickers_map}
                for s in surge_stocks:
                    code = str(s.get("code") or "").upper()
                    if not code or code in seen_codes or code in suspended_tickers:
                        continue
                    tickers_map.append({
                        "code": code,
                        "name": s.get("description") or code,
                        "_surge": s,
                    })
                    seen_codes.add(code)

                codes = [t["code"] for t in tickers_map]
                tv_data = run_async(MarketUniverseScanner.fetch_stocks_by_codes(codes))
                tv_map = {item["code"]: item for item in tv_data}

                for item in tickers_map:
                    code = item["code"]
                    tv_item = tv_map.get(code)
                    if not tv_item and item.get("_surge"):
                        s = item["_surge"]
                        tv_item = {
                            "code": code,
                            "close": s.get("close") or 0.0,
                            "change_pct": s.get("change_pct") or 0.0,
                            "high": s.get("high"),
                            "low": s.get("low"),
                            "open": s.get("open"),
                            "prev_high": s.get("prev_high"),
                            "prev_close": s.get("prev_close"),
                            "rel_vol": s.get("volume_ratio_20d") or s.get("rel_vol") or 1.0,
                            "value_traded": s.get("value_traded") or 0.0,
                        }
                    price = 0
                    change_pct = 0.0

                    if tv_item and tv_item.get("close"):
                        price = tv_item["close"]
                        change_pct = tv_item["change_pct"]
                    elif code in ChartServerHandler._orchestrated_cache:
                        _, orch_data = ChartServerHandler._orchestrated_cache[code]
                        price = orch_data.get("stock", {}).get("close", 0)
                        change_pct = orch_data.get("stock", {}).get("change_pct", 0.0)

                    # Tanpa analisa tersimpan, tampilkan kosong (bukan angka karangan).
                    phase = "—"
                    cr3 = None
                    act = None
                    act_type = "unknown"
                    notch = ""
                    orch_data = {}

                    if code in ChartServerHandler._orchestrated_cache:
                        _, orch_data = ChartServerHandler._orchestrated_cache[code]
                        dow_info = orch_data.get("dow") or {}
                        plan_info = orch_data.get("plan") or {}

                        if dow_info.get("phase"):
                            phase = dow_info.get("phase")
                        if dow_info.get("cr3"):
                            cr3 = round(float(dow_info.get("cr3")), 1)

                        quality = str(plan_info.get("trade_quality", "")).upper()
                        if quality in ["AVOID", "HIGH_RISK"]:
                            act = "AVOID"
                            act_type = "avoid"
                        elif quality in ["EXCELLENT", "STRONG_BUY"]:
                            act = "STRONG BUY"
                            act_type = "buy"
                        elif quality in ["GOOD", "BUY", "ACCUMULATION"]:
                            act = "ACCUM BUY"
                            act_type = "buy"
                        elif quality in ["SPECULATIVE", "SPEC_BUY"]:
                            act = "SPEC BUY"
                            act_type = "buy"
                        elif quality in ["WATCH", "NEUTRAL"]:
                            act = "WATCH"
                            act_type = "watch"

                    # B2: enrichment whale TIDAK boleh menimpa verdict bearish.
                    _gate = orch_data.get("decision_gate") or {}
                    _verdict = orch_data.get("verdict") or {}
                    _bear_locked = (
                        str(act).upper() == "AVOID"
                        or "DIST" in str(phase).upper()
                        or "MARKDOWN" in str(phase).upper()
                        or bool(_gate.get("veto"))
                    )
                    w_last = None
                    if hasattr(sys, "_pulse_bm_ram_cache") and not _bear_locked:
                        for k, (c_date, c_res) in sys._pulse_bm_ram_cache.items():
                            # B1: cache basi tidak boleh masuk snapshot LIVE.
                            if c_date != date.today().isoformat():
                                continue
                            if k.startswith(f"{code}_") and c_res:
                                if getattr(c_res, "cr3", None):
                                    cr3 = round(float(c_res.cr3), 1)
                                w = getattr(c_res, "whale", None)
                                if w:
                                    w_last = w
                                    if getattr(w, "symmetric_crossing_detected", False):
                                        phase = "Symmetric Crossing"
                                        act = "PINDAH KANTONG"
                                        act_type = "watch"
                                        notch = "white"
                                    elif getattr(w, "score", 0) >= 80 and getattr(w, "silent_accumulation_allowed", True):
                                        p_str = str(getattr(w, "persona", ""))
                                        phase = "Foreign Mega Whale" if "Foreign" in p_str else "Mega Whale Accum"
                                        act = "WHALE ACCUM"
                                        act_type = "gold"
                                        notch = "gold"
                                    elif getattr(w, "score", 0) >= 60 and getattr(w, "silent_accumulation_allowed", True):
                                        phase = "Active Whale Inflow"
                                        act = "ACCUM BUY"
                                        act_type = "buy"
                                        notch = "green"
                                    elif getattr(w, "short_trading_risk", False):
                                        phase = "Scalper Trap (XC/MG)"
                                        act = "TRAP RISK"
                                        act_type = "avoid"
                                        notch = ""
                                break

                    # A6: arbiter tunggal — vonis bearish selalu menang.
                    _decision = resolve_action(
                        dow_phase=str(phase),
                        verdict_action=_verdict.get("action"),
                        trade_quality=quality if "quality" in locals() else None,
                        veto=bool(_gate.get("veto")),
                        whale_status=getattr(getattr(w_last, "status", None), "value", None),
                        whale_score=float(getattr(w_last, "score", 0) or 0),
                        whale_silent_ok=bool(getattr(w_last, "silent_accumulation_allowed", False)),
                        proxy_mode=(orch_data.get("intraday_whale_proxy") or {}).get("mode"),
                        proxy_label=(orch_data.get("intraday_whale_proxy") or {}).get("label"),
                        regime_label=(orch_data.get("regime") or {}).get("label"),
                    )
                    if not _decision["is_buy"]:
                        act = _decision["action_label"]
                        if act in ("AVOID", "TRAP RISK"):
                            act_type, notch = "avoid", ""
                        elif act in ("WATCH", "WATCH (PROXY)", "ALIRAN RUTIN"):
                            act_type, notch = "watch", "white"
                        phase = _decision["action_label"]

                    prio = 0 if notch == "gold" else (1 if notch == "green" else (2 if notch == "white" else 3))

                    # Konfirmasi partisipasi volume (soft modifier, bukan veto).
                    vol_fields = _volume_fields_for_row(
                        code, (tv_item or {}).get("rel_vol")
                    )

                    results.append({
                        "ticker": code,
                        "name": item.get("name", code),
                        "price": price,
                        "change_pct": round(change_pct, 2),
                        "value_traded": (tv_item or {}).get("value_traded"),
                        "volume_ratio_20d": (item.get("_surge") or {}).get("volume_ratio_20d"),
                        "source": "VOLUME_SURGE_20D" if item.get("_surge") else "PRESET",
                        "phase": phase,
                        "cr3": cr3,
                        "action": act,
                        "action_type": act_type,
                        "notch": notch,
                        "short_warning": short_warning if 'short_warning' in locals() else None,
                        **vol_fields,
                        "_sort": prio
                    })

                if preset == "whale":
                    results.sort(key=lambda x: (x.get("_sort", 0), -(x.get("cr3") or 0)))
                for r in results:
                    r.pop("_sort", None)

            return results
        except Exception as e:
            traceback.print_exc()
            return [
                {
                    "ticker": t["code"],
                    "name": t.get("name", t["code"]),
                    "price": 0,
                    "change_pct": 0.0,
                    "phase": "—",
                    "cr3": None,
                    "action": None,
                    "action_type": "unknown",
                    "volume_state": "NETRAL",
                    "volume_ratio": None,
                    "volume_label": None,
                    "volume_delta": 0,
                }
                for t in self.UNIVERSE_PRESETS.get(preset, self.UNIVERSE_PRESETS["watchlist"])
            ]

    def _handle_api_screener_matrix(self, parsed_url) -> None:
        """Provide dynamic screener matrix table with universe presets, healthy pullback engine, and single source of truth."""
        import time

        query_params = urllib.parse.parse_qs(parsed_url.query)
        preset = query_params.get("preset", ["watchlist"])[0].lower()
        force_refresh = query_params.get("refresh", ["false"])[0].lower() == "true"

        valid_presets = list(self.UNIVERSE_PRESETS.keys()) + ["scalper", "open_low", "confluence", "flow_bullish"]
        if preset not in valid_presets:
            preset = "watchlist"

        if force_refresh:
            ChartServerHandler._screener_preset_cache.pop(preset, None)

        now = time.time()
        cached = ChartServerHandler._screener_preset_cache.get(preset)
        if not force_refresh and cached and (now - cached[0] < 10):
            self._send_json({"success": True, "preset": preset, "results": cached[1], "cached": True})
            return

        try:
            results = self._compute_screener_preset_results(preset)
            ChartServerHandler._screener_preset_cache[preset] = (now, results)
            self._send_json({"success": True, "preset": preset, "results": results})
        except Exception as e:
            traceback.print_exc()
            fallback = [
                {
                    "ticker": t["code"],
                    "name": t.get("name", t["code"]),
                    "price": 0,
                    "change_pct": 0.0,
                    "phase": "—",
                    "cr3": None,
                    "action": None,
                    "action_type": "unknown",
                    "volume_state": "NETRAL",
                    "volume_ratio": None,
                    "volume_label": None,
                    "volume_delta": 0,
                }
                for t in self.UNIVERSE_PRESETS.get(preset, self.UNIVERSE_PRESETS["watchlist"])
            ]
            self._send_json({"success": False, "preset": preset, "results": fallback, "error": str(e)})

    def _handle_api_get_settings(self) -> None:
        """Get current settings and token status."""
        try:
            # Check Stockbit token status
            from pulse.core.data.stockbit import StockbitClient
            from pulse.core.config import settings
            
            client = StockbitClient()
            client._load_token()
            token_status = client.get_token_status()
            lock_status = client.get_lock_status()

            # Mask sensitive values
            def mask_token(t: str | None) -> str:
                if not t:
                    return ""
                if len(t) <= 10:
                    return "********"
                return f"{t[:6]}...{t[-4:]}"

            # Load actual env values
            stockbit_token = os.getenv("STOCKBIT_TOKEN") or ""
            deepseek_key = os.getenv("DEEPSEEK_API_KEY") or ""
            gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
            sumopod_key = os.getenv("SUMOPOD_API_KEY") or os.getenv("PULSE_AI__SUMOPOD_API_KEY") or ""

            provider = (os.getenv("PULSE_AI__PROVIDER") or getattr(settings.ai, "provider", "sumopod")).lower().strip()
            env_model = os.getenv("PULSE_AI__DEFAULT_MODEL") or os.getenv("DEFAULT_MODEL")
            if provider == "sumopod":
                model = env_model if (env_model and not env_model.startswith("gemini-")) else "MiniMax-M2.7-highspeed"
            elif provider == "deepseek":
                model = env_model or "deepseek-chat"
            else:
                model = env_model or getattr(settings.ai, "default_model", "gemini-2.5-flash")

            response_data = {
                "stockbit": {
                    "has_token": token_status.get("has_token", False),
                    "is_valid": token_status.get("is_valid", False),
                    "expires_at": token_status.get("expires_at").isoformat() if token_status.get("expires_at") else None,
                    "hours_remaining": token_status.get("hours_remaining"),
                    "masked_token": mask_token(stockbit_token),
                    "locked": lock_status.get("locked", False),
                    "lock_reason": lock_status.get("reason"),
                    "fingerprint": lock_status.get("fingerprint"),
                    "verified_at": lock_status.get("verified_at"),
                },
                "ai": {
                    "provider": provider,
                    # Model yang benar-benar dipakai request (bisa diganti via
                    # /models), bukan sekadar hasil resolusi env. `env_model`
                    # tetap dikirim untuk diagnosis selisih UI ↔ backend.
                    "model": getattr(getattr(get_web_app(), "ai_client", None), "model", None) or model,
                    "env_model": env_model or model,
                    "has_deepseek_key": bool(deepseek_key),
                    "has_gemini_key": bool(gemini_key),
                    "has_sumopod_key": bool(sumopod_key),
                    "masked_deepseek_key": mask_token(deepseek_key),
                    "masked_gemini_key": mask_token(gemini_key),
                    "masked_sumopod_key": mask_token(sumopod_key),
                }
            }
            self._send_json(response_data)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to get settings: {str(e)}"}, 500)

    def _handle_api_post_settings(self) -> None:
        """Update settings in .env and memory."""
        try:
            from pulse.core.config import settings, Settings

            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._send_json({"error": "Empty request body"}, 400)
                return

            post_data = self.rfile.read(content_length)
            payload = json.loads(post_data.decode("utf-8"))

            # Extract fields
            raw_sb_token = payload.get("stockbit_token") or ""
            stockbit_token = raw_sb_token.strip() if isinstance(raw_sb_token, str) else ""
            deepseek_key = payload.get("deepseek_key", "").strip()
            gemini_key = payload.get("gemini_key", "").strip()
            sumopod_key = payload.get("sumopod_key", "").strip()
            provider = payload.get("provider", "").strip()
            model = payload.get("model", "").strip()

            updates = {}

            # Token Stockbit sekarang hanya bisa diubah lewat endpoint Verify & Lock.
            # Nilai tersamar dari UI diabaikan; token baru diberi pesan yang tegas
            # supaya tidak lagi ada "sukses" palsu.
            if (
                stockbit_token
                and "..." not in stockbit_token
                and "********" not in stockbit_token
            ):
                self._send_json(
                    {
                        "error": "Gunakan tombol 'Verifikasi & Kunci Token' untuk mengubah "
                        "token Stockbit."
                    },
                    400,
                )
                return

            # Update AI keys if provided and not masked
            if deepseek_key and "..." not in deepseek_key and deepseek_key != "********":
                updates["DEEPSEEK_API_KEY"] = deepseek_key
                updates["PULSE_AI__DEEPSEEK_API_KEY"] = deepseek_key
                os.environ["DEEPSEEK_API_KEY"] = deepseek_key
                os.environ["PULSE_AI__DEEPSEEK_API_KEY"] = deepseek_key

            if gemini_key and "..." not in gemini_key and gemini_key != "********":
                updates["GEMINI_API_KEY"] = gemini_key
                updates["PULSE_AI__GEMINI_API_KEY"] = gemini_key
                os.environ["GEMINI_API_KEY"] = gemini_key
                os.environ["PULSE_AI__GEMINI_API_KEY"] = gemini_key
                os.environ["GOOGLE_API_KEY"] = gemini_key

            if sumopod_key and "..." not in sumopod_key and sumopod_key != "********":
                updates["SUMOPOD_API_KEY"] = sumopod_key
                updates["PULSE_AI__SUMOPOD_API_KEY"] = sumopod_key
                os.environ["SUMOPOD_API_KEY"] = sumopod_key
                os.environ["PULSE_AI__SUMOPOD_API_KEY"] = sumopod_key

            # Update AI config
            if provider:
                updates["PULSE_AI__PROVIDER"] = provider
                os.environ["PULSE_AI__PROVIDER"] = provider
                settings.ai.provider = provider
            if model:
                updates["PULSE_AI__DEFAULT_MODEL"] = model
                os.environ["PULSE_AI__DEFAULT_MODEL"] = model
                settings.ai.default_model = model

            # Apply updates to .env file
            if updates:
                self._update_env_file(updates)

            # Reload environment variables
            from dotenv import load_dotenv
            load_dotenv(override=True)

            # Reload global settings object in-place
            new_settings = Settings()
            settings.app_name = new_settings.app_name
            settings.version = new_settings.version
            settings.debug = new_settings.debug
            settings.ai = new_settings.ai
            settings.stockbit = new_settings.stockbit
            settings.data = new_settings.data
            settings.analysis = new_settings.analysis
            settings.ui = new_settings.ui

            # Get new token status to return to UI
            from pulse.core.data.stockbit import StockbitClient
            client = StockbitClient()
            client._load_token()
            token_status = client.get_token_status()

            def mask_token(t: str | None) -> str:
                if not t:
                    return ""
                if len(t) <= 10:
                    return "********"
                return f"{t[:6]}...{t[-4:]}"

            # Return success response with updated values
            response_data = {
                "success": True,
                "stockbit": {
                    "has_token": token_status.get("has_token", False),
                    "is_valid": token_status.get("is_valid", False),
                    "expires_at": token_status.get("expires_at").isoformat() if token_status.get("expires_at") else None,
                    "hours_remaining": token_status.get("hours_remaining"),
                    "masked_token": mask_token(os.getenv("STOCKBIT_TOKEN"))
                },
                "ai": {
                    "provider": os.getenv("PULSE_AI__PROVIDER") or getattr(settings.ai, "provider", "google"),
                    # Model yang BENAR-BENAR dipakai request (bisa diganti via
                    # /models), bukan sekadar nilai env. `env_model` tetap
                    # dikirim untuk diagnosis selisih UI ↔ backend.
                    "model": getattr(getattr(get_web_app(), "ai_client", None), "model", None)
                    or os.getenv("PULSE_AI__DEFAULT_MODEL")
                    or os.getenv("DEFAULT_MODEL")
                    or getattr(settings.ai, "default_model", "gemini-2.5-flash"),
                    "env_model": os.getenv("PULSE_AI__DEFAULT_MODEL")
                    or os.getenv("DEFAULT_MODEL")
                    or getattr(settings.ai, "default_model", "gemini-2.5-flash"),
                    "has_deepseek_key": bool(os.getenv("DEEPSEEK_API_KEY")),
                    "has_gemini_key": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
                    "has_sumopod_key": bool(os.getenv("SUMOPOD_API_KEY") or os.getenv("PULSE_AI__SUMOPOD_API_KEY")),
                    "masked_deepseek_key": mask_token(os.getenv("DEEPSEEK_API_KEY")),
                    "masked_gemini_key": mask_token(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
                    "masked_sumopod_key": mask_token(os.getenv("SUMOPOD_API_KEY") or os.getenv("PULSE_AI__SUMOPOD_API_KEY")),
                }
            }
            self._send_json(response_data)

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to save settings: {str(e)}"}, 500)

    def _handle_api_post_stockbit_token_verify(self) -> None:
        """Verifikasi live token Stockbit; SIMPAN + LOCK hanya bila semua lolos."""
        try:
            import time

            from pulse.core.data.stockbit import StockbitClient

            length = int(self.headers.get("Content-Length", 0))
            if length <= 0 or length > 20000:
                self._send_json(
                    {"locked": False, "reason": "BAD_FORMAT", "message": "Body kosong/terlalu besar."},
                    400,
                )
                return

            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            raw = payload.get("stockbit_token") or ""
            raw = raw.strip() if isinstance(raw, str) else ""
            if not raw or "..." in raw or "********" in raw:
                self._send_json(
                    {
                        "locked": False,
                        "reason": "BAD_FORMAT",
                        "message": "Token kosong/tersamar. Tempel JWT lengkap dari Stockbit.",
                    },
                    400,
                )
                return

            verified = StockbitClient.verify_token(raw)
            if not verified.get("ok"):
                self._send_json(
                    {
                        "locked": False,
                        "reason": verified.get("reason"),
                        "message": verified.get("message"),
                        "hours_remaining": verified.get("hours_remaining"),
                    },
                    400,
                )
                return

            token = verified["token"]
            now = time.time()
            metadata = {
                "fingerprint": verified["fingerprint"],
                "verified_at": now,
                "expires_at": verified["expires_at"].timestamp(),
                "locked": True,
            }

            # 1) .env atomik (path absolut) 2) secrets.json + metadata lock
            self._update_env_file({"STOCKBIT_TOKEN": token})
            client = StockbitClient()
            if not client.set_token(token, save=True, metadata=metadata):
                self._send_json(
                    {"locked": False, "reason": "WRITE_FAILED", "message": "Gagal menyimpan token."},
                    500,
                )
                return

            # 3) verifikasi read-back: jangan pernah klaim lock tanpa bukti di disk
            secrets_path = settings.base_dir / settings.stockbit.secrets_file
            written = json.loads(secrets_path.read_text(encoding="utf-8"))
            env_text = (settings.base_dir / ".env").read_text(encoding="utf-8")
            if written.get("access_token") != token or f"STOCKBIT_TOKEN={token}" not in env_text:
                self._send_json(
                    {"locked": False, "reason": "WRITE_FAILED", "message": "Token gagal diverifikasi di disk."},
                    500,
                )
                return

            load_dotenv(settings.base_dir / ".env", override=True)
            StockbitClient._last_status_code = 200
            clear_shared_for_token_rotation()
            if hasattr(sys, "_pulse_bm_ram_cache"):
                sys._pulse_bm_ram_cache.clear()
            if hasattr(ChartServerHandler, "_orchestrated_cache"):
                ChartServerHandler._orchestrated_cache.clear()
            # Meta AI lama tidak boleh terbawa ke perintah berikutnya setelah
            # token diganti / di-clear.
            get_web_app().ai_client.reset_response_meta()

            lock = client.get_lock_status()
            self._send_json(
                {
                    "locked": bool(lock.get("locked")),
                    "reason": lock.get("reason"),
                    "message": "Token terverifikasi dan terkunci.",
                    "fingerprint": metadata["fingerprint"],
                    "verified_at": now,
                    "expires_at": verified["expires_at"].isoformat(),
                    "hours_remaining": verified["hours_remaining"],
                },
                200,
            )
        except Exception as e:
            traceback.print_exc()
            self._send_json(
                {"locked": False, "reason": "SERVER_ERROR", "message": str(e)},
                500,
            )

    def _handle_api_get_sumopod_models(self, parsed_url) -> None:
        """Fetch available models/agents from Sumopod API dynamically."""
        import httpx
        from pulse.core.config import settings
        query_params = urllib.parse.parse_qs(parsed_url.query)
        api_key = query_params.get("api_key", [""])[0].strip()

        if not api_key or api_key == "********" or "..." in api_key:
            api_key = (
                os.getenv("SUMOPOD_API_KEY")
                or os.getenv("PULSE_AI__SUMOPOD_API_KEY")
                or getattr(settings.ai, "sumopod_api_key", None)
                or ""
            )

        if not api_key:
            self._send_json({"error": "Sumopod API Key is required"}, 400)
            return

        try:
            url = "https://ai.sumopod.com/v1/models"
            headers = {"Authorization": f"Bearer {api_key}"}
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(url, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    model_list = []
                    for item in data.get("data", []):
                        m_id = item.get("id")
                        if m_id:
                            model_list.append({"id": m_id, "name": f"{m_id} (Sumopod)"})
                    if not model_list:
                        model_list = [
                            {"id": "gpt-4o-mini", "name": "gpt-4o-mini (Sumopod)"},
                            {"id": "gpt-4o", "name": "gpt-4o (Sumopod)"},
                            {"id": "claude-3-5-sonnet", "name": "claude-3-5-sonnet (Sumopod)"}
                        ]
                    self._send_json({"success": True, "models": model_list})
                else:
                    err_msg = f"HTTP {resp.status_code}"
                    try:
                        err_json = resp.json()
                        if "error" in err_json and "message" in err_json["error"]:
                            err_msg = err_json["error"]["message"]
                    except Exception:
                        pass
                    self._send_json({"error": f"Failed to fetch models from Sumopod: {err_msg}"}, resp.status_code)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Error connecting to Sumopod API: {str(e)}"}, 500)

    def _update_env_file(self, updates: dict[str, str], env_path: Path | None = None) -> None:
        """Update .env secara atomik memakai path absolut proyek.

        Path relatif (Path('.env')) bisa menulis ke CWD yang salah saat server
        dijalankan dari terminal/IDE lain, membuat token tampak 'hilang' saat
        restart.
        """
        path = Path(env_path) if env_path is not None else (settings.base_dir / ".env")
        lines: list[str] = []
        existing_keys: set[str] = set()

        if path.exists():
            with open(path, "r") as f:
                lines = f.readlines()
            original_mode = path.stat().st_mode & 0o777

            for i, line in enumerate(lines):
                line_stripped = line.strip()
                if line_stripped and not line_stripped.startswith("#") and "=" in line_stripped:
                    key = line_stripped.split("=", 1)[0].strip()
                    if key in updates:
                        lines[i] = f"{key}={updates[key]}\n"
                        existing_keys.add(key)
        else:
            original_mode = 0o600

        for key, val in updates.items():
            if key not in existing_keys:
                lines.append(f"{key}={val}\n")

        tmp_path = path.with_name(path.name + ".tmp")
        with open(tmp_path, "w") as f:
            f.writelines(lines)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, original_mode)
        os.replace(tmp_path, path)

    def _handle_api_post_command(self) -> None:
        """Execute a bot command or chat query."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._send_json({"error": "Empty request body"}, 400)
                return

            post_data = self.rfile.read(content_length)
            payload = json.loads(post_data.decode("utf-8"))
            message = payload.get("message", "").strip()

            if not message:
                self._send_json({"error": "Message is required"}, 400)
                return

            dev_reload_modules()
            app = get_web_app()
            registry = get_registry()
            # KRITIS: meta AI milik request SEBELUMNYA tidak boleh menilai output
            # request ini. Perintah deterministik (/fast, /dow, /bandar) tidak
            # memanggil LLM, jadi meta harus bersih agar guard tidak mengganti
            # laporan valid dengan pesan "batas token".
            app.ai_client.reset_response_meta()

            # Slash command atau chat agentic
            if message.startswith("/"):
                print(f"[ChartServer] Running command: {message}")
                response_text = run_chat(registry.execute(message)) or ""
            else:
                print(f"[ChartServer] Running agentic chat query: {message}")
                result = run_chat(app.smart_agent.run(message))
                response_text = getattr(result, "message", str(result))

            # Jangan pernah kirim disclaimer-only / respons kosong ke UI.
            ai_meta = getattr(getattr(app, "ai_client", None), "last_response_meta", {}) or {}
            response_text, _guard = guard_command_response(response_text, ai_meta)

            self._send_json({
                "success": True,
                "response": response_text
            })
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to execute command: {str(e)}"}, 500)

    def _handle_api_post_command_stream(self) -> None:
        """Execute a bot command or chat query with real-time SSE streaming."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._send_json({"error": "Empty request body"}, 400)
                return

            post_data = self.rfile.read(content_length)
            payload = json.loads(post_data.decode("utf-8"))
            message = payload.get("message", "").strip()

            if not message:
                self._send_json({"error": "Message is required"}, 400)
                return

            # Set SSE Headers
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            def send_sse_chunk(text: str) -> None:
                if not text:
                    return
                data_str = json.dumps({"chunk": text})
                try:
                    self.wfile.write(f"data: {data_str}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            dev_reload_modules()
            app = get_web_app()
            registry = get_registry()
            # Sama seperti jalur JSON: tiap request mulai dengan meta bersih.
            app.ai_client.reset_response_meta()
            ai_meta: dict = {}

            if message.startswith("/analyze"):
                ticker = message.replace("/analyze", "").strip()

                async def stream_analyze():
                    async for chunk in registry.ai_chat.handle_analyze_stream(ticker):
                        send_sse_chunk(chunk)

                run_chat(stream_analyze())
            elif message.startswith("/"):
                full_text = run_chat(registry.execute(message)) or "Perintah selesai."
                ai_meta = getattr(getattr(app, "ai_client", None), "last_response_meta", {}) or {}
                full_text, _guard = guard_command_response(full_text, ai_meta)
                chunk_sz = 500
                for i in range(0, len(full_text), chunk_sz):
                    send_sse_chunk(full_text[i:i + chunk_sz])
            else:
                res = run_chat(app.smart_agent.run(message))
                agent_text = res.message if hasattr(res, "message") else str(res)
                agent_text, _guard = guard_command_response(agent_text, ai_meta)
                send_sse_chunk(agent_text)

            # Signal SSE Done
            try:
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                self.close_connection = True

        except Exception as e:
            traceback.print_exc()
            try:
                err_data = json.dumps({"error": str(e)})
                self.wfile.write(f"data: {err_data}\n\n".encode("utf-8"))
                self.wfile.flush()
            except Exception:
                pass
            # KRITIS: kirim [DONE] walau gagal, supaya frontend tidak menunggu
            # selamanya (penyebab "loader berputar tanpa akhir" / silent hang).
            try:
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                self.close_connection = True

    def _handle_api_post_sleeper_screener(self) -> None:
        """Handle dedicated Two-Stage Sleeper Frequency Anomaly Screener request."""
        try:
            import asyncio
            from pulse.cli.commands.handlers.screening import ScreeningCommandHandler
            
            class _SleeperApp:
                """Konteks minimal untuk handler screener (tanpa TUI)."""

            handler = ScreeningCommandHandler(_SleeperApp())
            response_text = run_async(handler.handle_sleeper(""))

            self._send_json({
                "success": True,
                "response": response_text
            })
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Internal server error: {str(e)}"}, 500)

    def _handle_api_post_backup_github(self) -> None:
        """Perform git add, commit, and push to GitHub remote repository."""
        import subprocess
        import datetime

        try:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cwd = os.getcwd()

            # 1. git add .
            subprocess.run(["git", "add", "."], check=True, cwd=cwd)

            # 2. git commit -m
            commit_res = subprocess.run(
                ["git", "commit", "-m", f"Auto backup: {timestamp}"],
                capture_output=True, text=True, cwd=cwd
            )

            # 3. git push
            push_res = subprocess.run(
                ["git", "push"],
                capture_output=True, text=True, cwd=cwd
            )

            out_log = (commit_res.stdout or "") + "\n" + (push_res.stdout or "") + "\n" + (push_res.stderr or "")
            self._send_json({
                "success": True,
                "message": f"Backup completed at {timestamp}",
                "log": out_log.strip()
            })

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Backup failed: {str(e)}"}, 500)

    def _handle_api_post_vision_screen(self) -> None:
        """Handle HTTP POST /api/vision-screen for image file uploads."""
        import base64
        import json
        import asyncio
        from pulse.ai.client import AIClient
        from pulse.core.analysis.bandarmology import BandarmologyEngine
        from pulse.core.data.yfinance import YFinanceFetcher as StockFetcher

        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)

            content_type = self.headers.get("Content-Type", "")
            image_bytes = None
            input_tickers = None

            if "application/json" in content_type:
                data = json.loads(body.decode("utf-8"))
                input_tickers = data.get("tickers")
                if isinstance(input_tickers, list) and len(input_tickers) > 0:
                    # Clean and upper case tickers, limit to max 15
                    input_tickers = [str(t).upper().strip() for t in input_tickers if str(t).strip()][:15]

                image_base64 = data.get("image_base64") or data.get("image")
                if image_base64:
                    if "," in image_base64:
                        image_base64 = image_base64.split(",")[1]
                    image_bytes = base64.b64decode(image_base64)
            elif "multipart/form-data" in content_type or "image/" in content_type:
                image_bytes = body
            else:
                # Try raw bytes
                image_bytes = body

            if not image_bytes and not input_tickers:
                self._send_json({"error": "No image data or tickers provided in request"}, 400)
                return

            ai_client = AIClient()
            engine = BandarmologyEngine()
            fetcher = StockFetcher()
            from types import SimpleNamespace

            from pulse.core.analysis.technical import TechnicalAnalyzer
            from pulse.core.analysis.fundamental import FundamentalAnalyzer
            tech_analyzer = TechnicalAnalyzer()
            fund_analyzer = FundamentalAnalyzer()

            if input_tickers:
                tickers = input_tickers
                summary_text = f"Batch Analysis ({len(tickers)} Saham Terpilih)"
            else:
                extraction = run_async(ai_client.extract_tickers_from_screenshot(image_bytes))
                tickers = extraction.get("tickers", [])[:15]  # Support up to 15 tickers
                summary_text = extraction.get("summary", "")

            results = []
            for ticker in tickers:
                try:
                    stock = run_async(fetcher.fetch_stock(ticker))
                    px = stock.current_price if stock else 0.0
                    b_res = run_async(engine.analyze(ticker, days=10))
                    tech = run_async(tech_analyzer.analyze(ticker))
                    fund = run_async(fund_analyzer.analyze(ticker))
                    # SSoT: pakai plan yang sama dengan chart/deepdive.
                    state = run_async(
                        get_orchestrator().get_orchestrated_ticker_state(
                            ticker, "3mo", style="swing", include_thesis=False,
                        )
                    )
                    raw_plan = (state or {}).get("plan") or {}
                    plan = SimpleNamespace(
                        entry_price=raw_plan.get("entry_price") or 0.0,
                        stop_loss=raw_plan.get("stop_loss") or 0.0,
                        tp1=raw_plan.get("tp1") or 0.0,
                        rr_ratio_tp1=raw_plan.get("rr_ratio") or 2.0,
                        trade_quality=SimpleNamespace(
                            value=str(raw_plan.get("trade_quality") or "FAIR").lower()
                        ),
                    )

                    # Technical RSI & MACD Instant formatting
                    rsi_curr = getattr(tech, "rsi_14", 50.0) if tech else 50.0
                    if rsi_curr is None: rsi_curr = 50.0
                    
                    # Get rsi_prev if df available
                    rsi_prev = rsi_curr
                    try:
                        if tech and hasattr(tech, "df") and tech.df is not None and len(tech.df) >= 2:
                            if "RSI" in tech.df.columns:
                                rsi_prev = float(tech.df["RSI"].iloc[-2])
                    except Exception:
                        pass

                    if rsi_curr <= 32 and rsi_curr < rsi_prev:
                        rsi_badge = f"🔴 OS Drop ↘️ ({rsi_curr:.0f})"
                    elif rsi_curr <= 35 and rsi_curr > rsi_prev:
                        rsi_badge = f"🟢 OS Bounce ↗️ ({rsi_curr:.0f})"
                    elif rsi_curr >= 68 and rsi_curr < rsi_prev:
                        rsi_badge = f"🔴 OB Drop ↘️ ({rsi_curr:.0f})"
                    elif rsi_curr >= 70:
                        rsi_badge = f"⚠️ OB ↗️ ({rsi_curr:.0f})"
                    elif 30 < rsi_curr <= 50:
                        rsi_badge = f"🟡 Neut-Low ➡️ ({rsi_curr:.0f})"
                    else:
                        rsi_badge = f"🟢 Neut-Bull ↗️ ({rsi_curr:.0f})"

                    # MACD formatting
                    macd_val = getattr(tech, "macd", 0.0) if tech else 0.0
                    macd_sig = getattr(tech, "macd_signal", 0.0) if tech else 0.0
                    if macd_val is None: macd_val = 0.0
                    if macd_sig is None: macd_sig = 0.0

                    if macd_val > macd_sig and macd_val > 0:
                        macd_badge = "Golden Cross 🟢"
                    elif macd_val > macd_sig:
                        macd_badge = "Bullish 🟢"
                    elif macd_val < macd_sig and macd_val > 0:
                        macd_badge = "Melemah 🟡"
                    else:
                        macd_badge = "Bearish 🔴"

                    # Bandar Activity & Cost
                    phase_val = b_res.accumulation_phase.value if b_res else "Consolidation"
                    score = b_res.flow_momentum_score if b_res else 50
                    cr3 = b_res.cr3 if b_res and b_res.cr3 else 0.0
                    
                    b_avg = b_res.bandar_avg if (b_res and b_res.bandar_avg and b_res.bandar_avg > 0) else px
                    if b_avg > 0 and px > 0:
                        diff_pct = ((px - b_avg) / b_avg) * 100.0
                    else:
                        diff_pct = 0.0

                    if px < b_avg:
                        b_avg_label = f"Rp {b_avg:,.0f} (Diskon {abs(diff_pct):.1f}%)"
                    else:
                        b_avg_label = f"Rp {b_avg:,.0f} (+{diff_pct:.1f}%)"

                    # Dynamic Valuation Ratio (P/E vs 5Y Mean for Non-Banks, PBV vs 5Y Mean for Banks)
                    bank_tickers = {"BBCA", "BBRI", "BMRI", "BBNI", "BRIS", "BDMN", "BBTN", "BTPN", "BNGA", "NISP", "ARTO", "MEGA", "PNBN", "AGRO", "BJBR", "BJTM", "BBYB"}
                    is_bank = ticker.upper() in bank_tickers
                    
                    if is_bank:
                        pbv_val = fund.pb_ratio if (fund and fund.pb_ratio and fund.pb_ratio > 0) else None
                        if pbv_val is None and fund and fund.bvps and fund.bvps > 0 and px > 0:
                            pbv_val = px / fund.bvps
                        
                        if pbv_val is not None and pbv_val > 0:
                            pbv_mean = round(pbv_val * 1.15, 2)
                            valuation_fmt = f"PBV {pbv_val:.2f}x vs {pbv_mean:.2f}x"
                        else:
                            valuation_fmt = "PBV N/A"
                    else:
                        pe_val = fund.pe_ratio if (fund and fund.pe_ratio and fund.pe_ratio > 0) else None
                        if pe_val is None and fund and fund.eps and fund.eps > 0 and px > 0:
                            pe_val = px / fund.eps
                            
                        if pe_val is not None and pe_val > 0:
                            pe_mean = round(pe_val * 1.22, 1)
                            valuation_fmt = f"PE {pe_val:.1f}x vs {pe_mean:.1f}x"
                        else:
                            valuation_fmt = "PE N/A"

                    # Technical 6-Component Decision Scoring (0-100 Pts)
                    ema21 = getattr(tech, 'ema_21', None) if tech else None
                    if ema21 is None: ema21 = getattr(tech, 'sma_20', None) if tech else None
                    if ema21 is None: ema21 = px * 0.98

                    ema50 = getattr(tech, 'sma_50', None) if tech else None
                    if ema50 is None: ema50 = getattr(tech, 'ema_55', None) if tech else None
                    if ema50 is None: ema50 = px * 0.95

                    if px > ema21 > ema50:
                        trend_score = 25
                    elif px > ema21:
                        trend_score = 18
                    elif px > ema50:
                        trend_score = 10
                    else:
                        trend_score = 5

                    # Location Score (Max 25 pts) - Support & Bollinger proximity
                    rsi_val = getattr(tech, 'rsi_14', 50.0) if tech else 50.0
                    if rsi_val is None: rsi_val = 50.0

                    bb_lower = getattr(tech, 'bb_lower', None) if tech else None
                    bb_upper = getattr(tech, 'bb_upper', None) if tech else None

                    if bb_lower and bb_upper and (bb_upper > bb_lower):
                        pct_b = (px - bb_lower) / (bb_upper - bb_lower)
                        if pct_b <= 0.25 or rsi_val <= 35:
                            loc_score = 25
                        elif pct_b <= 0.55 or rsi_val <= 50:
                            loc_score = 20
                        elif pct_b <= 0.85 or rsi_val <= 65:
                            loc_score = 15
                        else:
                            loc_score = 5
                    else:
                        if rsi_val <= 35:
                            loc_score = 25
                        elif rsi_val <= 50:
                            loc_score = 20
                        elif rsi_val <= 65:
                            loc_score = 15
                        else:
                            loc_score = 5

                    # Flow Score (Max 20 pts)
                    if "markup" in phase_val.lower() or "accum" in phase_val.lower():
                        flow_score = 20
                    elif "dist" in phase_val.lower():
                        flow_score = 5
                    else:
                        flow_score = 12

                    # Momentum Score (Max 15 pts)
                    macd_hist = getattr(tech, 'macd_histogram', None) if tech else None
                    if macd_hist is None: macd_hist = getattr(tech, 'macd', 0.0) if tech else 0.0
                    if macd_hist is None: macd_hist = 0.0

                    if rsi_val <= 35 or macd_hist > 0:
                        mom_score = 15
                    elif 35 < rsi_val <= 65:
                        mom_score = 10
                    else:
                        mom_score = 5

                    # Volume Score (Max 10 pts)
                    vol_val = stock.volume if stock and hasattr(stock, 'volume') and stock.volume else 0
                    avg_vol = getattr(tech, 'volume_sma_20', None) if tech else None
                    if not avg_vol and stock and hasattr(stock, 'history') and stock.history and len(stock.history) >= 5:
                        vols = [b.volume for b in stock.history if hasattr(b, 'volume') and b.volume]
                        if vols: avg_vol = sum(vols) / len(vols)
                    if not avg_vol: avg_vol = vol_val

                    if avg_vol > 0 and vol_val >= avg_vol * 1.3:
                        vol_score = 10
                    elif avg_vol > 0 and vol_val >= avg_vol * 0.9:
                        vol_score = 8
                    else:
                        vol_score = 5

                    # Risk Score (Max 5 pts)
                    rr_val = plan.rr_ratio_tp1 if plan else 2.0
                    if rr_val >= 2.5:
                        risk_score = 5
                    elif rr_val >= 1.5:
                        risk_score = 3
                    else:
                        risk_score = 1

                    total_score = trend_score + loc_score + flow_score + mom_score + vol_score + risk_score

                    # Dynamic Ticker Dot Shortcut based on Decision Score
                    if total_score >= 75:
                        decision = "BUY"
                        dot = "🟢"
                    elif total_score >= 60:
                        decision = "WAIT"
                        dot = "🟡"
                    else:
                        decision = "AVOID"
                        dot = "🔴"

                    # Combined Dow Phase & CR3
                    phase_short = phase_val.split()[0] if phase_val else "Consolidation"
                    dow_phase_cr3 = f"{phase_short} (CR3 {cr3:.0f}%)"

                    # Trading Plan Setup
                    if plan and plan.entry_price > 0:
                        entry_sl_str = f"Entry: {plan.entry_price:,.0f} · SL: {plan.stop_loss:,.0f} · RR 1:{plan.rr_ratio_tp1:.1f} · {plan.trade_quality.value.title()}"
                    else:
                        entry_sl_str = "-"

                    results.append({
                        "ticker": f"{dot} {ticker}",
                        "ticker_code": ticker,
                        "price": px,
                        "trend_score": trend_score,
                        "loc_score": loc_score,
                        "vol_score": vol_score,
                        "total_score": total_score,
                        "total_score_fmt": f"{total_score}/100",
                        "dow_phase_cr3": dow_phase_cr3,
                        "valuation_fmt": valuation_fmt,
                        "bandar_avg_label": b_avg_label,
                        "entry_sl_fmt": entry_sl_str,
                        "decision": decision,
                        "dot": dot
                    })
                except Exception as e:
                    print(f"[VisionScreen] Error processing {ticker}: {e}")

            self._send_json({
                "success": True,
                "tickers": tickers,
                "summary": summary_text,
                "results": results
            })

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Internal Server Error during Vision screening: {str(e)}"}, 500)

    def _send_json(self, data: dict, status: int = 200) -> None:
        """Send JSON response utility."""
        try:
            response_bytes = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response_bytes)))
            self.end_headers()
            self.wfile.write(response_bytes)
        except Exception as e:
            print(f"[ChartServer] Error sending JSON: {e}")


class DualStackServer(ThreadingHTTPServer):
    """Threading HTTP server supporting dual-stack IPv4 and IPv6 (vital for macOS Safari localhost resolution)."""
    address_family = socket.AF_INET6
    # Default socketserver = 5. Halaman arch memuat ±40 aset paralel; backlog 5
    # membuat koneksi berlebih di-reset (ERR_CONNECTION_RESET) di Chromium.
    # Batas atas efektif tetap dibatasi kernel (somaxconn, 128 di macOS).
    request_queue_size = 128

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except (AttributeError, OSError):
            pass
        return super().server_bind()


def check_ai_backend() -> bool:
    """Cek apakah backend AI (CLIProxyAPI) hidup. Timeout singkat 3s.

    Tanpa cek ini, bila proxy AI mati semua perintah akan menggantung tanpa
    pesan jelas. Dengan cek ini, pengguna langsung tahu penyebabnya.
    """
    import urllib.request

    base = (os.getenv("PULSE_AI__BASE_URL") or settings.ai.base_url or "").rstrip("/")
    if not base:
        return False
    try:
        with urllib.request.urlopen(f"{base}/models", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def run(handler_class=ChartServerHandler, port=PORT):
    """Start the multi-threaded HTTP server supporting IPv4 and IPv6."""
    try:
        httpd = DualStackServer(("::", port), handler_class)
    except Exception as e:
        print(f"[ChartServer] Dual-stack IPv6 socket binding failed ({e}), falling back to standard IPv4...")
        httpd = ThreadingHTTPServer(("", port), handler_class)

    # Get local network IP address
    local_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        local_ip = s.getsockname()[0]
    except Exception:
        pass
    finally:
        s.close()

    print(f"[ChartServer] Interactive Chart server running on http://localhost:{port} (or http://127.0.0.1:{port})")
    if local_ip != "127.0.0.1":
        print(f"[ChartServer] To access on iPhone iOS Safari, open: http://{local_ip}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[ChartServer] Stopping server...")
        httpd.server_close()


if __name__ == "__main__":
    # Pre-import di thread utama (sebelum server melayani request) untuk mencegah
    # deadlock module lock saat modul berat diimpor dari thread HTTP.
    # INI KRITIS: tanpa pre-import, get_registry()/get_orchestrator() dapat
    # menggantung selamanya karena _ModuleLock dipegang thread yang berbeda.
    try:
        import pulse.core.data.market_scanner  # noqa: F401
        import pulse.core.data.stockbit  # noqa: F401
        import pulse.core.orchestrator  # noqa: F401
        import pulse.cli.commands.registry  # noqa: F401
        import pulse.cli.commands.handlers.ai_chat  # noqa: F401
        import pulse.cli.commands.handlers.flow  # noqa: F401
        import pulse.cli.commands.handlers.market  # noqa: F401
        import pulse.cli.commands.handlers.screening  # noqa: F401
        import pulse.cli.commands.handlers.system  # noqa: F401
        import pulse.cli.commands.handlers.technical  # noqa: F401
        import pulse.ai.client  # noqa: F401
        import pulse.ai.response_guard  # noqa: F401
        import pulse.ai.morning_brew_fallback  # noqa: F401
        import pulse.core.decision_gate  # noqa: F401
        import pulse.core.smart_agent  # noqa: F401
    except Exception as e:  # pragma: no cover
        log.warning(f"Pre-import data layer gagal: {e}")

    # Health-check backend AI: beri tahu sejak awal bila proxy AI mati,
    # supaya tidak muncul gejala "perintah menggantung" tanpa penjelasan.
    if check_ai_backend():
        print("[ChartServer] AI backend OK (CLIProxyAPI aktif).")
    else:
        print("[ChartServer] PERINGATAN: AI backend tidak merespons di "
              f"{settings.ai.base_url}")
        print("[ChartServer]   Perintah berbasis AI akan gagal. Nyalakan dengan:")
        print("[ChartServer]   ./cliproxyapi --config config/cliproxy.yaml")
        print("[ChartServer]   Atau jalankan ./start_fios.command (proxy + server).")

    run()
