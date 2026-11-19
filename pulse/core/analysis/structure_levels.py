"""Pemilihan zona entry berbasis konfluensi struktur (murni, tanpa I/O).

Menggantikan aturan lama "pilih satu level terdekat, lalu jika jarak < 1,2%
kembali ke harga pasar". Di sini level dikelompokkan per KELUARGA berbeda
(swing low, Kalman, SMC OB+FVG, Fibonacci, level dinamis), lalu cluster dengan
dukungan paling banyak yang dipilih. Semua level berasal dari konteks MTF yang
sudah dihitung sekali di orchestrator.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pulse.core.analysis.scalper_radar import idx_tick_size, tick_down, tick_nearest


@dataclass
class SupportLevel:
    family: str          # swing | kalman | smc | fib | dynamic
    kind: str
    low: float
    high: float
    mid: float


def _add(levels: list[SupportLevel], family: str, kind: str,
         value: float, price: float, width: float = 0.002) -> None:
    value = float(value or 0.0)
    if 0 < value < price:
        levels.append(SupportLevel(family, kind, value * (1 - width),
                                   value * (1 + width), value))


def collect_levels(mtf: dict[str, Any], technical: Any, price: float) -> list[SupportLevel]:
    """Kumpulkan kandidat support di bawah harga dari semua keluarga."""
    price = float(price)
    levels: list[SupportLevel] = []
    op_tf = (mtf.get("decision") or {}).get("tf_operational", "4h")
    state = (mtf.get("states") or {}).get(op_tf) or {}

    if state.get("available"):
        for low in state.get("swing_lows", []):
            _add(levels, "swing", f"Last Low {op_tf}", low, price)
        _add(levels, "kalman", f"Kalman Lower {op_tf}", state.get("lower_band"), price)
        _add(levels, "kalman", f"Kalman FV {op_tf}", state.get("estimate"), price)
        for zone in state.get("zones", []):
            low, high = float(zone.get("low") or 0), float(zone.get("high") or 0)
            if 0 < low < price and high > low:
                levels.append(SupportLevel("smc", f"{zone.get('kind')} {op_tf}",
                                           low, high, (low + high) / 2))
        hi, lo = state.get("swing_high"), state.get("swing_low")
        if hi and lo and hi > lo:
            for ratio in (0.382, 0.5, 0.618, 0.786):
                _add(levels, "fib", f"Fib {ratio:.3f} {op_tf}",
                     hi - (hi - lo) * ratio, price, width=0.003)

    if technical is not None:
        for label, field in (("Fib 0.382", "fib_382"), ("Fib 0.500", "fib_500"),
                             ("Fib 0.618", "fib_618")):
            _add(levels, "fib", label, getattr(technical, field, None), price, width=0.003)
        for label, field in (("VWAP", "vwap"), ("SMA20", "sma_20"),
                             ("Support 1", "support_1")):
            _add(levels, "dynamic", label, getattr(technical, field, None), price)

    return [lv for lv in levels if lv.mid >= price * 0.88]


def select_entry_zone(
    mtf: dict[str, Any] | None,
    technical: Any,
    price: float,
    style: str = "swing",
    kalman_atr: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pilih cluster support dengan konfluensi terbanyak di bawah harga."""
    invalid = {"valid": False, "reason": "Konfluensi belum memadai"}
    if not mtf or not mtf.get("available") or price <= 0:
        return invalid
    levels = collect_levels(mtf, technical, price)
    if not levels:
        return invalid

    tol = max(price * 0.006, 1.0)
    best: tuple[tuple[int, float], list[SupportLevel], float] | None = None
    for anchor in levels:
        cluster = [lv for lv in levels
                   if 0 < lv.mid <= price and abs(lv.mid - anchor.mid) <= tol]
        families = {lv.family for lv in cluster}
        dist = (price - anchor.mid) / price * 100.0
        if dist > 8.0:
            continue
        score = (len(families), -dist)
        if best is None or score > best[0]:
            best = (score, cluster, dist)
    if best is None:
        return invalid

    _, cluster, dist = best
    families = sorted({lv.family for lv in cluster})
    minimum = 3 if str(style).lower() == "swing" else 2
    if len(families) < minimum:
        return {**invalid, "reason": f"Konfluensi {len(families)} keluarga "
                                     f"(min {minimum}), tunggu konfirmasi"}

    tick = idx_tick_size(price)
    max_entry = tick_down(price - tick)
    low = min(lv.low for lv in cluster)
    # Zona SMC bisa melampaui harga pasar; clamp supaya plan tidak menawarkan
    # "pullback" di atas last price.
    high = min(max(lv.high for lv in cluster), max_entry)
    if high <= low:
        return invalid
    entry = int(tick_nearest((low + high) / 2))
    if entry >= price:
        entry = int(max_entry)
    sl = int(tick_down(low - tick))
    if entry - sl < 3 * tick:
        sl = int(tick_down(entry - 3 * tick))
    if sl <= 0 or sl >= entry:
        return invalid

    op_tf = (mtf.get("decision") or {}).get("tf_operational", "4h")
    state = (mtf.get("states") or {}).get(op_tf) or {}
    stretch = state.get("stretch_pct")
    peak_guard = bool(
        (stretch is not None and float(stretch) >= 4.0)
        or (kalman_atr or {}).get("churning_warning")
        or (kalman_atr or {}).get("double_extreme_overbought")
    )
    kinds = ", ".join(dict.fromkeys(lv.kind for lv in cluster))
    retest = price <= high * 1.005
    note = (f"Konfluensi {op_tf}: {kinds} ({len(families)} keluarga). "
            f"Entry limit di zona, hindari mengejar harga"
            + ("; tunggu retest pucuk (stretch/churning)" if peak_guard else ""))

    return {
        "valid": True, "entry": entry, "low": round(low, 2),
        "high": round(high, 2), "sl": sl, "sl_method": "mtf_confluence",
        "plan_basis": "mtf_confluence", "families": families,
        "distance_pct": round(dist, 2), "tf": op_tf, "retest": retest,
        "peak_guard": peak_guard, "note": note,
    }
