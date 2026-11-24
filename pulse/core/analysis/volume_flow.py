"""Volume-flow kanonik (Tier-A): OBV, OBV-Z, dan VPD berbasis slope.

Run 3 audit 2026-11: sebelumnya OBV/VPD punya 4 implementasi dengan 3 definisi
berbeda (termasuk `ta.OnBalanceVolumeIndicator` yang menghitung flat bar sebagai
volume BELI), VPD hanya hidup di browser, dan tidak satupun memengaruhi seleksi.

Modul ini murni: tanpa I/O, tanpa indikator eksternal, hanya pandas/numpy.
Dipanggil SATU kali per ticker di orchestrator lalu dikonsumsi semua lapisan
(Calculate Once, Consume Everywhere).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

ADV_WINDOW = 20
VPD_LOOKBACK = 20
VPD_PRICE_TH = 0.02  # %/bar
VPD_VOL_TH = 0.05    # %/bar

# E13: memo kecil — technical/anti_distribution/orchestrator memanggil fungsi
# ini pada df yang sama. Kunci memakai identitas + nilai bar terakhir + flag.
_FLOW_CACHE: dict[tuple, dict[str, object]] = {}

# Label lama dipertahankan agar kontrak verdict/volume_confirmation tidak rusak.
TREND_LABELS = {
    "CONFIRM": "Confirmation Inflow (Volume Naik 🟢)",
    "ABSORPTION": "Bullish Divergence (Hidden Acc 🟢)",
    "EXHAUSTION": "Bearish Divergence (Volume Drop 🔴)",
    "NEUTRAL": "Outflow / Volume Melemah 🔴",
}


def _series(df: pd.DataFrame, column: str) -> pd.Series:
    return df[column].astype(float) if column in df.columns else pd.Series(0.0, index=df.index)


def compute_obv(df: pd.DataFrame) -> pd.Series:
    """OBV klasik: +volume saat close naik, −volume saat turun, 0 saat flat.

    Bar pertama = 0 (tidak ada `close` sebelumnya). Ini memperbaiki bug
    `ta.OnBalanceVolumeIndicator` yang menjadikan flat bar sebagai beli.
    """
    close = _series(df, "close")
    volume = _series(df, "volume")
    direction = np.sign(close.diff()).fillna(0.0)
    return (direction * volume).cumsum()


def _slope_pct(values) -> float:
    """Kemiringan regresi linier, dinormalisasi terhadap rata-rata (%/bar)."""
    arr = np.asarray(values, dtype=float)
    n = len(arr)
    if n < 2:
        return 0.0
    x = np.arange(n, dtype=float)
    denom = n * float(np.sum(x * x)) - float(np.sum(x)) ** 2
    if denom == 0:
        return 0.0
    slope = (n * float(np.sum(x * arr)) - float(np.sum(x)) * float(np.sum(arr))) / denom
    mean = float(np.mean(arr))
    return float(slope / mean * 100.0) if mean else 0.0


def _close_position(df: pd.DataFrame) -> float:
    """Posisi close dalam rentang high-low harian (0 = low, 1 = high)."""
    close = _series(df, "close")
    high = _series(df, "high")
    low = _series(df, "low")
    rng = (high - low).replace(0, np.nan)
    value = ((close - low) / rng).iloc[-1] if len(df) else np.nan
    return float(value) if np.isfinite(value) else 0.5


def _cmf(df: pd.DataFrame, window: int = ADV_WINDOW) -> float:
    """Chaikin Money Flow sederhana, bounded [-1, 1]."""
    close = _series(df, "close")
    high = _series(df, "high")
    low = _series(df, "low")
    volume = _series(df, "volume")
    rng = (high - low).replace(0, np.nan)
    mfm = (((close - low) - (high - close)) / rng).fillna(0.0)
    mf_volume = mfm * volume
    denom = volume.rolling(window, min_periods=1).sum().iloc[-1]
    if not np.isfinite(denom) or denom <= 0:
        return 0.0
    value = mf_volume.rolling(window, min_periods=1).sum().iloc[-1] / denom
    return float(np.clip(value, -1.0, 1.0)) if np.isfinite(value) else 0.0


def vpd_state(
    df: pd.DataFrame,
    lookback: int = VPD_LOOKBACK,
    is_heavy_dump: bool = False,
    is_healthy_pullback: bool = False,
) -> dict[str, object]:
    """Volume-Price Divergence berbasis slope, dengan guardrail doktrin FIOS.

    - CONFIRM     : harga naik + volume naik + close kuat → kandidat BTST.
    - ABSORPTION  : harga turun + volume naik + close tidak di dasar & bukan dump.
    - EXHAUSTION  : harga naik + volume turun & bukan pullback sehat kering.
    - NEUTRAL     : sisanya (tidak ada klaim berlebih).
    """
    result: dict[str, object] = {
        "signal": "NEUTRAL", "p_pct": 0.0, "v_pct": 0.0, "detail": "Data kurang",
    }
    if df is None or len(df) < 10:
        return result

    segment = df.tail(min(lookback, len(df)))
    # Smoothing pada DERET PENUH sebelum slice — hindari artefak tepi yang
    # dulu menggeser slope regresi pada 2 bar pertama segmen.
    smooth_volume = _series(df, "volume").rolling(3, min_periods=1).mean().tail(len(segment))

    p_pct = _slope_pct(_series(segment, "close"))
    v_pct = _slope_pct(smooth_volume)
    p_up, p_down = p_pct > VPD_PRICE_TH, p_pct < -VPD_PRICE_TH
    v_up, v_down = v_pct > VPD_VOL_TH, v_pct < -VPD_VOL_TH
    close_pos = _close_position(df)

    if p_down and v_up and close_pos >= 0.35 and not is_heavy_dump:
        signal = "ABSORPTION"
        detail = f"Harga {p_pct:+.2f}%/bar, volume {v_pct:+.2f}%/bar (absorpsi di bawah)"
    elif p_up and v_down and not is_healthy_pullback:
        signal = "EXHAUSTION"
        detail = f"Harga {p_pct:+.2f}%/bar, volume {v_pct:+.2f}%/bar (tanpa partisipasi)"
    elif p_up and v_up and close_pos >= 0.70:
        signal = "CONFIRM"
        detail = f"Harga {p_pct:+.2f}%/bar & volume {v_pct:+.2f}%/bar searah, close kuat"
    else:
        signal = "NEUTRAL"
        detail = f"Slope lemah (harga {p_pct:+.2f}%, volume {v_pct:+.2f}%)/bar"

    result.update({"signal": signal, "p_pct": p_pct, "v_pct": v_pct, "detail": detail})
    return result


def analyze_volume_flow(
    df: pd.DataFrame,
    window: int = 20,
    is_heavy_dump: bool = False,
    is_healthy_pullback: bool = False,
) -> dict[str, object]:
    """Satu kontrak volume-flow untuk dikonsumsi orchestrator & funnel."""
    empty: dict[str, object] = {
        "obv": 0.0, "obv_z": 0.0, "obv_trend": TREND_LABELS["NEUTRAL"],
        "vpd_state": "NEUTRAL", "vpd_detail": "Data kurang", "p_pct": 0.0, "v_pct": 0.0,
        "close_pos": 0.5, "rel_vol_z": 0.0, "cmf": 0.0, "flow_score": 0.0,
    }
    if df is None or len(df) < 10:
        return empty

    cache_key = (
        id(df), len(df),
        float(_series(df, "close").iloc[-1]),
        float(_series(df, "volume").iloc[-1]),
        window, bool(is_heavy_dump), bool(is_healthy_pullback),
    )
    cached = _FLOW_CACHE.get(cache_key)
    if cached is not None:
        return cached

    obv = compute_obv(df)
    volume = _series(df, "volume")
    adv = volume.rolling(ADV_WINDOW, min_periods=1).mean().iloc[-1]
    signed = np.sign(_series(df, "close").diff()).fillna(0.0) * volume
    obv_z = float(signed.tail(window).sum() / (adv * window)) if np.isfinite(adv) and adv > 0 else 0.0
    rel_vol_z = float(volume.iloc[-1] / adv - 1.0) if np.isfinite(adv) and adv > 0 else 0.0

    vpd = vpd_state(df, is_heavy_dump=is_heavy_dump, is_healthy_pullback=is_healthy_pullback)
    state = str(vpd["signal"])
    close_pos = _close_position(df)
    cmf = _cmf(df)

    flow_score = (
        0.30 * float(np.clip(obv_z, -1.0, 1.0))
        + 0.30 * cmf
        + 0.20 * (close_pos - 0.5) * 2.0
        + 0.20 * float(np.clip(rel_vol_z, -1.0, 1.0))
    )

    result: dict[str, object] = {
        "obv": float(obv.iloc[-1]),
        "obv_z": round(obv_z, 4),
        "obv_trend": TREND_LABELS.get(state, TREND_LABELS["NEUTRAL"]),
        "vpd_state": state,
        "vpd_detail": vpd["detail"],
        "p_pct": round(float(vpd["p_pct"]), 4),
        "v_pct": round(float(vpd["v_pct"]), 4),
        "close_pos": round(close_pos, 4),
        "rel_vol_z": round(rel_vol_z, 4),
        "cmf": round(cmf, 4),
        "flow_score": round(float(flow_score), 4),
    }
    if len(_FLOW_CACHE) > 64:
        _FLOW_CACHE.clear()
    _FLOW_CACHE[cache_key] = result
    return result
