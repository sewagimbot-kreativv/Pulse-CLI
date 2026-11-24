"""
Smart Money Concepts (SMC) — Detektor Struktur Harga
====================================================

Modul murni (tanpa I/O) berisi detektor struktur harga ala SMC:
- Order Block (OB): candle lawan arah terakhir sebelum impuls.
- Fair Value Gap (FVG): celah imbalance dari 3 candle (wick c1 vs c3 tak bersentuh).
- Break of Structure (BOS) / Market Structure Shift (MSS): arah tren & level kunci.
- Zona konfluensi OB+FVG dan uji retest.

Prinsip: SELURUH fungsi deterministik dan menerima DataFrame OHLCV (kolom lowercase).
Rencana eksekusi (entry/SL/TP + net R:R) ada di ``smc_plan.py``; modul ini hanya
mendeteksi struktur. Konsumsi oleh screener funnel & trading plan
(Calculate Once, Consume Everywhere).
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from pulse.core.price_math import IDX_ROUNDTRIP_FEE, MIN_SL_TICKS

# Fee round-trip IDX dan ambang SL: sumber tunggal di price_math (Decimal).
# IDX_ROUNDTRIP_FEE dan MIN_SL_TICKS di-import di atas.
MIN_NET_RR = 1.5


@dataclass
class Zone:
    """Zona demand/supply dari OB dan/atau FVG."""

    kind: str                      # "OB" | "FVG" | "OB+FVG"
    direction: str                 # "bullish" | "bearish"
    low: float
    high: float
    mid: float
    age_bars: int
    ob_low: float | None = None    # batas bawah OB (untuk SL)
    filled: bool = False
    fill_pct: float = 0.0


def detect_swing_points(df: pd.DataFrame, left: int = 2, right: int = 2) -> dict[str, list[tuple[int, float]]]:
    """Deteksi swing high/low fraktal (pivot) memakai lookback kiri/kanan."""
    out: dict[str, list[tuple[int, float]]] = {"highs": [], "lows": []}
    if df is None or len(df) < (left + right + 1) or "high" not in df.columns:
        return out

    highs = df["high"].values.astype(float)
    lows = df["low"].values.astype(float)
    n = len(df)
    for i in range(left, n - right):
        hi_win = highs[i - left: i + right + 1]
        lo_win = lows[i - left: i + right + 1]
        if highs[i] >= hi_win.max():
            out["highs"].append((i, float(highs[i])))
        if lows[i] <= lo_win.min():
            out["lows"].append((i, float(lows[i])))
    return out


def detect_bos_mss(df: pd.DataFrame, left: int = 2, right: int = 2) -> dict[str, Any]:
    """
    Deteksi arah tren (Break of Structure / Market Structure Shift).

    Returns dict: trend ("bullish"/"bearish"/"ranging"), last_bos_level,
    mss (bool), swing_high, swing_low.
    """
    sw = detect_swing_points(df, left, right)
    highs = sw["highs"]
    lows = sw["lows"]
    if len(highs) < 2 or len(lows) < 2:
        # Fallback: struktur monoton / data pendek -> pakai rentang N bar terakhir.
        win = min(len(df), 20)
        if win < 3:
            return {"trend": "ranging", "last_bos_level": None, "mss": False,
                    "swing_high": None, "swing_low": None}
        prior = df.tail(win).iloc[:-1]
        r_hi = float(prior["high"].max())
        r_lo = float(prior["low"].min())
        lc = float(df["close"].iloc[-1])
        if lc > r_hi:
            tr = "bullish"
        elif lc < r_lo:
            tr = "bearish"
        else:
            tr = "ranging"
        return {"trend": tr, "last_bos_level": None, "mss": False,
                "swing_high": r_hi, "swing_low": r_lo}

    last_close = float(df["close"].iloc[-1])
    h1, h2 = highs[-2][1], highs[-1][1]
    l1, l2 = lows[-2][1], lows[-1][1]

    hh = h2 > h1
    hl = l2 > l1
    lh = h2 < h1
    ll = l2 < l1

    # BOS (break of structure) = harga menembus swing terakhir; arah break lebih
    # menentukan daripada sekadar pola HH/HL (sesuai spesifikasi BOS/MSS).
    was_bearish = lh and ll
    was_bullish = hh and hl
    last_bos_level = None
    mss = False
    if last_close > h2:
        trend = "bullish"
        last_bos_level = h2
        mss = was_bearish          # reversal bearish -> bullish
    elif last_close < l2:
        trend = "bearish"
        last_bos_level = l2
        mss = was_bullish          # reversal bullish -> bearish
    elif hh and hl:
        trend = "bullish"
    elif lh and ll:
        trend = "bearish"
    else:
        trend = "ranging"

    return {
        "trend": trend,
        "last_bos_level": last_bos_level,
        "mss": mss,
        "swing_high": h2,
        "swing_low": l2,
    }


def detect_fvg(df: pd.DataFrame, lookback: int = 30, max_age: int = 20) -> list[Zone]:
    """
    Deteksi Fair Value Gap (3-candle imbalance).

    Bullish FVG: low[c3] > high[c1]  -> celah di antara high[c1] & low[c3].
    Bearish FVG: high[c3] < low[c1]  -> celah di antara high[c3] & low[c1].
    Gap dianggap terisi bila harga kembali menyentuh area celah.
    """
    zones: list[Zone] = []
    if df is None or len(df) < 3:
        return zones

    n = len(df)
    highs = df["high"].values.astype(float)
    lows = df["low"].values.astype(float)
    closes = df["close"].values.astype(float)
    start = max(2, n - lookback)

    for i in range(start, n):
        c1, c3 = i - 2, i
        after = closes[i + 1:] if i + 1 < n else np.array([])
        if lows[c3] > highs[c1]:
            gap_low, gap_high = float(highs[c1]), float(lows[c3])
            filled = bool(len(after) and after.min() <= gap_low)
            zones.append(Zone("FVG", "bullish", gap_low, gap_high,
                              (gap_low + gap_high) / 2, n - 1 - i,
                              filled=filled, fill_pct=100.0 if filled else 0.0))
        elif highs[c3] < lows[c1]:
            gap_low, gap_high = float(highs[c3]), float(lows[c1])
            filled = bool(len(after) and after.max() >= gap_high)
            zones.append(Zone("FVG", "bearish", gap_low, gap_high,
                              (gap_low + gap_high) / 2, n - 1 - i,
                              filled=filled, fill_pct=100.0 if filled else 0.0))

    return sorted([z for z in zones if z.age_bars <= max_age and not z.filled],
                  key=lambda z: z.age_bars)


def detect_order_blocks(df: pd.DataFrame, lookback: int = 40, impulse_atr_mult: float = 1.5) -> list[Zone]:
    """
    Deteksi Order Block: candle lawan arah terakhir sebelum impuls.

    Bullish OB = candle bearish terakhir yang diikuti impuls naik kuat
    (rally > impulse_atr_mult x ATR). Bearish OB = kebalikannya.
    """
    zones: list[Zone] = []
    if df is None or len(df) < 15:
        return zones

    n = len(df)
    o = df["open"].values.astype(float)
    c = df["close"].values.astype(float)
    h = df["high"].values.astype(float)
    lo = df["low"].values.astype(float)
    tr = np.maximum(h[1:] - lo[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])))
    atr = float(np.mean(tr[-14:])) if len(tr) >= 14 else float(np.mean(tr))
    if atr <= 0:
        return zones

    start = max(1, n - lookback)
    for i in range(start, n - 1):
        body_low, body_high = min(o[i], c[i]), max(o[i], c[i])
        if c[i] < o[i]:
            move_up = (h[i + 1: min(i + 4, n)].max() - c[i]) if i + 1 < n else 0.0
            if move_up >= impulse_atr_mult * atr:
                zones.append(Zone("OB", "bullish", float(lo[i]), body_high,
                                  (float(lo[i]) + body_high) / 2, n - 1 - i,
                                  ob_low=float(lo[i])))
        elif c[i] > o[i]:
            move_dn = (c[i] - lo[i + 1: min(i + 4, n)].min()) if i + 1 < n else 0.0
            if move_dn >= impulse_atr_mult * atr:
                zones.append(Zone("OB", "bearish", body_low, float(h[i]),
                                  (body_low + float(h[i])) / 2, n - 1 - i,
                                  ob_low=None))
    return zones


def find_confluence(obs: list[Zone], fvgs: list[Zone], direction: str = "bullish") -> list[Zone]:
    """
    Cari zona konfluensi: FVG yang berada di dalam / berdekatan area Order Block.

    Mengembalikan zona gabungan (kind="OB+FVG") dengan batas SL dari OB.
    """
    result: list[Zone] = []
    for ob in obs:
        if ob.direction != direction:
            continue
        for fvg in fvgs:
            if fvg.direction != direction:
                continue
            # "Berdekatan": toleransi = sebesar tinggi OB (atau 0.3% harga mid),
            # agar FVG yang menempel/berimpit dengan area OB tetap terdeteksi.
            tol = max(ob.mid * 0.003, (ob.high - ob.low))
            overlap = not (fvg.high < ob.low - tol or fvg.low > ob.high + tol)
            if overlap:
                result.append(Zone(
                    "OB+FVG", direction,
                    min(ob.low, fvg.low), max(ob.high, fvg.high),
                    (min(ob.low, fvg.low) + max(ob.high, fvg.high)) / 2,
                    min(ob.age_bars, fvg.age_bars),
                    ob_low=ob.ob_low if direction == "bullish" else None,
                    fill_pct=fvg.fill_pct,
                ))
    # Urutkan: terbaru & terdekat dulu
    result.sort(key=lambda z: z.age_bars)
    return result


def is_retesting(price: float, zone: Zone, tol_pct: float = 0.004) -> bool:
    """True bila harga sudah masuk/dekat zona (retest) — bukan mengejar harga."""
    if price <= 0 or zone is None or zone.low <= 0:
        return False
    tol = zone.mid * tol_pct
    return (zone.low - tol) <= price <= (zone.high + tol)

