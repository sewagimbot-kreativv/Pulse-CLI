"""Deret divergensi VPD (Tier-A) — kanonik, murni, tanpa I/O.

Dipisah dari `volume_flow.py` untuk menjaga file tetap modular. Memakai
`_slope_pct` dan konstanta yang sama dengan `vpd_state`, sehingga state
skalar dan deret overlay tidak punya definisi ganda.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pulse.core.analysis.volume_flow import (
    ADV_WINDOW,
    VPD_LOOKBACK,
    VPD_PRICE_TH,
    VPD_VOL_TH,
    _slope_pct,
)


def _as_float(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if np.isfinite(number) else 0.0


def _rolling3(values: list[float]) -> list[float]:
    """Rolling mean 3-bar, min_periods=1 — sama dengan vpd_state."""
    out: list[float] = []
    for i in range(len(values)):
        window = values[max(0, i - 2): i + 1]
        out.append(sum(window) / len(window))
    return out


def _bar_close_pos(row: dict[str, object]) -> float:
    """Posisi close dalam rentang high-low bar (0=low, 1=high)."""
    close = _as_float(row.get("close", 0.0))
    high = _as_float(row.get("high", close))
    low = _as_float(row.get("low", close))
    rng = high - low
    if rng <= 0:
        return 0.5
    return float(min(1.0, max(0.0, (close - low) / rng)))


def _bar_state(p_pct: float, v_pct: float, close_pos: float) -> str:
    """State 4-state per bar — satu definisi dengan volume_flow.vpd_state.

    Flag orkestrasi `is_heavy_dump` / `is_healthy_pullback` tidak tersedia
    per-bar, jadi tidak dipakai di sini. Ambang & urutan aturan identik.
    """
    p_up, p_down = p_pct > VPD_PRICE_TH, p_pct < -VPD_PRICE_TH
    v_up, v_down = v_pct > VPD_VOL_TH, v_pct < -VPD_VOL_TH
    if p_down and v_up and close_pos >= 0.35:
        return "ABSORPTION"
    if p_up and v_down:
        return "EXHAUSTION"
    if p_up and v_up and close_pos >= 0.70:
        return "CONFIRM"
    return "NEUTRAL"


def _rows_from_df(df: pd.DataFrame) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for stamp, row in df.iterrows():
        try:
            time_value: object = int(stamp.timestamp()) if hasattr(stamp, "timestamp") else str(stamp)
        except (TypeError, ValueError, OverflowError):
            time_value = str(stamp)
        rows.append({
            "time": time_value,
            "high": _as_float(row.get("high", row.get("High", 0.0))),
            "low": _as_float(row.get("low", row.get("Low", 0.0))),
            "close": _as_float(row.get("close", row.get("Close", 0.0))),
            "volume": _as_float(row.get("volume", row.get("Volume", 0.0))),
        })
    return rows


def vpd_series_from_rows(
    rows: list[dict[str, object]],
    lookback: int = VPD_LOOKBACK,
    count: int = 120,
) -> list[dict[str, object]]:
    """Deret spread slope harga vs volume per bar untuk overlay chart.

    `time` diteruskan apa adanya (epoch saat intraday, YYYY-MM-DD saat harian)
    supaya sebaris dengan sumbu waktu chart. Smoothing pada deret penuh
    sebelum slice, identik dengan `vpd_state` (tanpa artefak tepi).
    """
    if not rows or len(rows) < max(10, lookback):
        return []
    times = [row.get("time") for row in rows]
    closes = [_as_float(row.get("close", 0.0)) for row in rows]
    volumes = [_as_float(row.get("volume", 0.0)) for row in rows]
    smooth = _rolling3(volumes)
    n = len(rows)
    start = max(lookback - 1, n - max(1, count))
    series: list[dict[str, object]] = []
    for i in range(start, n):
        p = float(_slope_pct(closes[i - lookback + 1: i + 1]))
        v = float(_slope_pct(smooth[i - lookback + 1: i + 1]))
        close_pos = _bar_close_pos(rows[i])
        series.append({
            "time": times[i],
            "p_pct": round(p, 4),
            "v_pct": round(v, 4),
            "spread": round(p - v, 4),
            "close_pos": round(close_pos, 4),
            "state": _bar_state(p, v, close_pos),
        })
    return series


def vpd_series_from_df(
    df: pd.DataFrame,
    lookback: int = VPD_LOOKBACK,
    count: int = 120,
) -> list[dict[str, object]]:
    return vpd_series_from_rows(_rows_from_df(df), lookback=lookback, count=count)


def no_participation_high(
    rows: list[dict[str, object]],
    window: int = ADV_WINDOW,
) -> list[dict[str, object]]:
    """High baru dalam `window` bar dengan volume di bawah rata-rata."""
    events: list[dict[str, object]] = []
    if not rows or len(rows) < window:
        return events
    highs = [_as_float(row.get("high", 0.0)) for row in rows]
    volumes = [_as_float(row.get("volume", 0.0)) for row in rows]
    for i in range(window - 1, len(rows)):
        avg = sum(volumes[i - window + 1: i + 1]) / window
        if avg <= 0 or highs[i] <= 0:
            continue
        if highs[i] >= max(highs[i - window + 1: i + 1]) and volumes[i] < avg:
            events.append({
                "time": rows[i].get("time"),
                "price": round(highs[i], 4),
                "volume": round(volumes[i], 4),
                "rel_vol": round(volumes[i] / avg, 4),
            })
    return events


def no_participation_high_from_df(
    df: pd.DataFrame,
    window: int = ADV_WINDOW,
) -> list[dict[str, object]]:
    return no_participation_high(_rows_from_df(df), window=window)


def _series_summary(series: list[dict[str, object]]) -> tuple[float, int]:
    """Skala robust (p90 |spread|) + streak divergensi pada bar terakhir."""
    if not series:
        return 0.0, 0
    magnitudes = sorted(abs(float(point["spread"])) for point in series)
    scale = magnitudes[min(len(magnitudes) - 1, int((len(magnitudes) - 1) * 0.9))]
    streak = 0
    for point in reversed(series):
        p = float(point["p_pct"])
        v = float(point["v_pct"])
        diverging = ((p > VPD_PRICE_TH and v < -VPD_VOL_TH)
                     or (p < -VPD_PRICE_TH and v > VPD_VOL_TH))
        if not diverging:
            break
        streak += 1
    return round(scale, 4), streak


def vpd_payload_from_rows(
    rows: list[dict[str, object]],
    lookback: int = VPD_LOOKBACK,
    count: int = 120,
    window: int = ADV_WINDOW,
) -> dict[str, object]:
    """Satu kontrak VPD: deret + event + skala + streak (Calculate Once)."""
    series = vpd_series_from_rows(rows, lookback=lookback, count=count)
    scale, streak = _series_summary(series)
    return {
        "series": series,
        "np_high": no_participation_high(rows, window=window),
        "scale": scale,
        "streak": streak,
    }


def vpd_payload_from_df(
    df: pd.DataFrame,
    lookback: int = VPD_LOOKBACK,
    count: int = 120,
) -> dict[str, object]:
    return vpd_payload_from_rows(_rows_from_df(df), lookback=lookback, count=count)
