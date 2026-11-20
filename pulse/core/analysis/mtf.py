"""Resolver struktur multi-timeframe berbasis Kalman (murni, tanpa I/O).

Doktrin: keputusan diambil pada TIMEFRAME OPERASIONAL sesuai gaya trading.
- scalp / intraday / btst -> 15m (konfirmasi 4H, konteks 1D)
- swing                  -> 4H  (konfirmasi 1D)
- position               -> 1D

Guardrail lama ``MA21 <= MA50`` sudah digantikan posisi harga terhadap garis
Kalman (``evaluate_kalman_structure``). Modul ini melanjutkan prinsip itu ke
setiap timeframe: tren = ekuilibrium Kalman + velocity ternormalisasi + BOS.
Semua fungsi deterministik dan menerima DataFrame yang SUDAH di-fetch caller.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from pulse.core.analysis.kalman import calculate_kalman_corridor, evaluate_kalman_structure
from pulse.core.analysis.smc_detectors import (
    detect_bos_mss,
    detect_fvg,
    detect_order_blocks,
    detect_swing_points,
    find_confluence,
)

# yfinance tidak menyediakan interval "4h" (valid: 1m..1h, 1d, ...). Karena itu
# 4H dibentuk dari 16 bar 15m pada sumber data yang SAMA (nol fetch tambahan).
BARS_PER_4H = 16

# Ambang velocity (% per bar) perlu dikalibrasi ulang dari jurnal sinyal.
TF_EPS_PCT = {"15m": 0.02, "4h": 0.06, "1d": 0.12}
TF_OPERATIONAL = {
    "intraday": "15m", "scalp": "15m", "btst": "15m",
    "swing": "4h", "position": "1d",
}
TF_ORDER = ("15m", "4h", "1d")


def resample_ohlcv(
    df: Any,
    bars_per_bucket: int = BARS_PER_4H,
    allow_partial: bool = True,
) -> pd.DataFrame | None:
    """Agregasi N bar -> 1 bar timeframe lebih tinggi (murni, tanpa I/O).

    Dipakai oleh engine MTF (lewat ``resample_4h``) dan endpoint
    ``/api/history``. Menerima kolom lowercase (YFinanceFetcher) maupun Title
    Case (yfinance.history). Index hasil TETAP DatetimeIndex berisi timestamp
    bar pertama, unik & menaik — syarat ``setData()`` LightweightCharts.

    ``allow_partial=True`` memperbolehkan bucket terakhir yang belum penuh
    (misal 3 bar 1m pertama untuk 5m), sehingga emiten baru / sesi setengah
    hari tidak dibuang menjadi "no data".
    """
    if df is None or not hasattr(df, "columns"):
        return None
    lower = {str(c).lower(): c for c in df.columns}
    if not all(k in lower for k in ("open", "high", "low", "close")):
        return None
    frame = df.rename(columns={v: k for k, v in lower.items()})
    frame = frame.dropna(subset=["close"]).copy()
    if frame.empty:
        return None
    if isinstance(frame.index, pd.DatetimeIndex):
        frame = frame[~frame.index.duplicated(keep="last")].sort_index()

    bucket = max(1, int(bars_per_bucket))
    if bucket == 1:
        return frame
    if not allow_partial and len(frame) < bucket:
        return None

    if isinstance(frame.index, pd.DatetimeIndex):
        dates = pd.Series(frame.index.date, index=frame.index)
        seq = dates.groupby(dates).cumcount().to_numpy() // bucket
        keys = [f"{d}-{int(s)}" for d, s in zip(frame.index.date, seq)]
    else:
        keys = (np.arange(len(frame)) // bucket).tolist()

    agg = {
        "open": ("open", "first"), "high": ("high", "max"),
        "low": ("low", "min"), "close": ("close", "last"),
    }
    if "volume" in frame.columns:
        agg["volume"] = ("volume", "sum")
    grouped = frame.groupby(keys, sort=False).agg(**agg).dropna(subset=["close"])
    if grouped.empty:
        return None
    if isinstance(frame.index, pd.DatetimeIndex):
        first_ts: dict[Any, Any] = {}
        for key, ts in zip(keys, frame.index):
            first_ts.setdefault(key, ts)
        grouped.index = pd.DatetimeIndex([first_ts[k] for k in grouped.index])
    return grouped[~grouped.index.duplicated(keep="last")].sort_index()


def resample_weekly(df: Any) -> pd.DataFrame | None:
    """Agregasi harian -> 1 bar mingguan (Senin–Minggu), murni tanpa I/O.

    Fallback untuk TF ``1wk`` pada ``/api/history`` bila interval mingguan
    upstream kosong. Berbeda dengan ``resample_ohlcv(bucket=5)``, pekan yang
    terpotong libur tetap menjadi SATU bar, bukan ikut bergeser ke pekan
    berikutnya.

    Index hasil = timestamp bar pertama di pekan itu, unik & menaik, supaya
    formatter ``/api/history`` tetap menghasilkan tanggal valid untuk
    LightweightCharts. Timezone indeks dipertahankan: pekan IDX mengikuti
    kalender lokal, bukan UTC.
    """
    if df is None or not hasattr(df, "columns"):
        return None
    lower = {str(c).lower(): c for c in df.columns}
    if not all(k in lower for k in ("open", "high", "low", "close")):
        return None
    frame = df.rename(columns={v: k for k, v in lower.items()})
    frame = frame.dropna(subset=["close"]).copy()
    if frame.empty or not isinstance(frame.index, pd.DatetimeIndex):
        return None

    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    idx = frame.index
    week_start = idx.normalize() - pd.to_timedelta(idx.dayofweek, unit="D")
    keys = pd.Series(week_start, index=frame.index)

    agg = {
        "open": ("open", "first"), "high": ("high", "max"),
        "low": ("low", "min"), "close": ("close", "last"),
    }
    if "volume" in frame.columns:
        agg["volume"] = ("volume", "sum")
    grouped = frame.groupby(keys, sort=True).agg(**agg).dropna(subset=["close"])
    if grouped.empty:
        return None

    first_ts: dict[Any, Any] = {}
    for key, ts in zip(keys, frame.index):
        first_ts.setdefault(key, ts)
    grouped.index = pd.DatetimeIndex([first_ts[k] for k in grouped.index])
    return grouped[~grouped.index.duplicated(keep="last")].sort_index()


def resample_4h(df: Any, bars_per_4h: int = BARS_PER_4H) -> pd.DataFrame | None:
    """Kompatibilitas engine MTF: 16 bar 15m (atau N bar kustom) -> 4H.

    Menolak frame yang lebih pendek dari ``bars_per_4h`` agar engine memakai
    fallback harian seperti semula; endpoint chart memakai ``resample_ohlcv``
    dengan ``allow_partial=True``.
    """
    return resample_ohlcv(df, bars_per_bucket=bars_per_4h, allow_partial=False)


def _unknown(tf: str) -> dict[str, Any]:
    return {
        "available": False, "tf": tf, "trend": "UNKNOWN", "bars": 0,
        "price": None, "estimate": None, "velocity_pct": None,
        "lower_band": None, "upper_band": None, "stretch_pct": None,
        "price_above": None, "bos_trend": None, "swing_lows": [],
        "swing_high": None, "swing_low": None, "zones": [], "reason": "Data kurang",
    }


def resolve_trend_state(
    df: Any, tf: str = "1d", previous_trend: str | None = None
) -> dict[str, Any]:
    """Tren Kalman pada satu timeframe: BULL / BEAR / NEUTRAL."""
    if df is None or not hasattr(df, "columns"):
        return _unknown(tf)
    if not {"open", "high", "low", "close"}.issubset(set(df.columns)):
        return _unknown(tf)
    closes = df["close"].dropna().astype(float).to_numpy()
    if len(closes) < 25:
        return _unknown(tf)

    price = float(closes[-1])
    kinfo = calculate_kalman_corridor(closes)
    kstruct = evaluate_kalman_structure(price, kinfo)
    if not kstruct["available"]:
        return _unknown(tf)

    eps = TF_EPS_PCT.get(tf, 0.06)
    velocity = float(kinfo.get("velocity_pct") or 0.0)
    bos = detect_bos_mss(df.tail(60))
    bos_trend = str(bos.get("trend") or "ranging")
    above = bool(kstruct["price_above"])

    trend = "NEUTRAL"
    if above and velocity >= eps and bos_trend in ("bullish", "ranging"):
        trend = "BULL"
    elif not above and velocity <= -eps:
        trend = "BEAR"
    # Histeresis: tidak membalik status hanya karena satu bar mendatar.
    elif previous_trend == "BULL" and above and velocity >= -eps:
        trend = "BULL"
    elif previous_trend == "BEAR" and not above and velocity <= eps:
        trend = "BEAR"

    pivots = detect_swing_points(df.tail(80), left=2, right=2)
    swing_lows = [round(float(v), 2) for _, v in pivots["lows"][-3:]]
    swing_high = (float(pivots["highs"][-1][1]) if pivots["highs"]
                  else float(df["high"].tail(20).max()))
    swing_low = (float(pivots["lows"][-1][1]) if pivots["lows"]
                 else float(df["low"].tail(20).min()))

    zones: list[dict[str, float]] = []
    try:
        conf = find_confluence(
            detect_order_blocks(df.tail(90), lookback=60),
            detect_fvg(df.tail(60), lookback=40, max_age=15),
            "bullish",
        )
        zones = [
            {"kind": z.kind, "low": round(z.low, 2),
             "high": round(z.high, 2), "mid": round(z.mid, 2)}
            for z in conf[-3:]
        ]
    except Exception:  # detektor butuh bar lebih banyak -> zona opsional
        pass

    return {
        "available": True, "tf": tf, "trend": trend, "bars": len(closes),
        "price": price, "estimate": float(kinfo["estimate"]),
        "velocity_pct": round(velocity, 4),
        "lower_band": float(kinfo["lower_band"]),
        "upper_band": float(kinfo["upper_band"]),
        "stretch_pct": kstruct["stretch_pct"], "price_above": above,
        "bos_trend": bos_trend, "swing_lows": swing_lows,
        "swing_high": swing_high, "swing_low": swing_low, "zones": zones,
        "reason": f"Kalman {tf}: {trend}, velocity {velocity:+.3f}%/bar",
    }


def build_mtf_context(
    df_daily: Any, df_15m: Any = None, style: str = "swing"
) -> dict[str, Any]:
    """Satu kontrak MTF untuk orchestrator, decision gate, dan trading plan."""
    style_key = str(style or "swing").lower()
    op_tf = TF_OPERATIONAL.get(style_key, "4h")
    frames = {"1d": df_daily, "4h": resample_4h(df_15m), "15m": df_15m}
    states = {
        tf: resolve_trend_state(frames[tf], tf)
        for tf in TF_ORDER if frames.get(tf) is not None
    }
    op = states.get(op_tf) or _unknown(op_tf)
    idx = TF_ORDER.index(op_tf)
    confirm_tf = TF_ORDER[idx + 1] if idx + 1 < len(TF_ORDER) else None
    confirm = states.get(confirm_tf) or {} if confirm_tf else {}
    daily_bear = states.get("1d", {}).get("trend") == "BEAR"

    # BEAR regime TF operasional bukan lagi veto keras: hanya WARNING
    # (WARNING: BEAR REGIME) - analisa lanjutan tetap dijalankan.
    bear_regime = bool(op["available"] and op["trend"] == "BEAR")
    penalty = (1 if confirm.get("trend") == "BEAR" else 0) + (
        1 if daily_bear and op_tf != "1d" else 0
    )
    decision = {
        "tf_operational": op_tf,
        "trend": op["trend"],
        "bear_regime": bear_regime,
        # hard_veto dipertahankan untuk kompatibilitas kontrak lama:
        # kini hanya penanda regime BEAR, bukan sinyal veto keras.
        "hard_veto": bear_regime,
        "confirm_tf": confirm_tf,
        "confirm_trend": confirm.get("trend"),
        "context_penalty": penalty,
        "kalman_release": bool(op.get("price_above")),
        "available": bool(op["available"]),
        "reason": op["reason"],
    }
    return {
        "available": bool(op["available"]), "style": style_key,
        "states": states, "decision": decision,
    }

