"""
Smart Money Concepts (SMC) — Rencana Eksekusi & Gate
====================================================

Berisi rencana eksekusi dari zona SMC (entry/SL/TP + **net R:R setelah fee**) dan
gerbang keputusan ``evaluate_smc_gate`` yang dipakai Screener Funnel.

Detektor struktur (OB/FVG/BOS, ``Zone``) ada di ``smc_detectors.py``.
"""

from typing import Any

import pandas as pd

from pulse.core.analysis.scalper_radar import idx_tick_size, tick_down, tick_nearest
from pulse.core.analysis.smc_detectors import (
    IDX_ROUNDTRIP_FEE,
    MIN_NET_RR,
    MIN_SL_TICKS,
    Zone,
    detect_bos_mss,
    detect_fvg,
    detect_order_blocks,
    find_confluence,
    is_retesting,
)


def build_smc_plan(
    zone: Zone,
    price: float,
    resistance: float | None = None,
    fee: float = IDX_ROUNDTRIP_FEE,
    min_rr: float = MIN_NET_RR,
) -> dict[str, Any]:
    """
    Rencana eksekusi SMC: entry di midpoint FVG-zona, SL di luar OB,
    TP ke likuiditas (resistance) dengan net R:R setelah fee.

    Long-only (IDX retail). Menolak zona bearish & plan tanpa SL valid.
    """
    invalid: dict[str, Any] = {"valid": False, "reason": "", "zone": zone,
                               "entry": 0, "sl": 0, "tp": 0,
                               "net_rr": 0.0, "fee": fee}
    if zone is None or zone.direction != "bullish":
        invalid["reason"] = "Zona bukan demand bullish"
        return invalid
    if price <= 0:
        invalid["reason"] = "Harga tidak valid"
        return invalid

    entry = tick_nearest(zone.mid)
    tick = idx_tick_size(entry)
    # SL = 1 tick di bawah batas bawah OB (atau bawah zona bila OB tak tersedia).
    sl_base = zone.ob_low if zone.ob_low else zone.low
    sl = tick_down(sl_base - tick)
    min_gap = MIN_SL_TICKS * tick
    if (entry - sl) < min_gap:
        sl = tick_down(entry - min_gap)
    risk = entry - sl
    if sl <= 0 or sl >= entry or risk <= 0:
        invalid["reason"] = "SL tidak valid (di atas/entry)"
        return invalid

    # TP: resistance terdekat yang layak, minimal +2% (anti-receh setelah fee).
    floor_tp = entry * 1.02
    raw_tp = max(resistance, floor_tp) if resistance and resistance > entry else floor_tp
    tp = tick_nearest(raw_tp)
    if tp <= entry:
        tp = tick_nearest(floor_tp)

    # R:R bersih (fee dikurangi dari reward, ditambah ke risk).
    reward = (tp - entry) / entry - fee
    risk_pct = (entry - sl) / entry + fee
    net_rr = round(reward / risk_pct, 2) if risk_pct > 0 else 0.0

    valid = net_rr >= min_rr
    return {
        "valid": valid,
        "reason": "" if valid else f"net R:R {net_rr} < {min_rr}",
        "zone": zone,
        "entry": entry,
        "sl": sl,
        "tp": tp,
        "tp_pct": round((tp - entry) / entry * 100, 2),
        "sl_pct": round((entry - sl) / entry * 100, 2),
        "net_rr": net_rr,
        "fee": fee,
    }


def build_smc_execution_context(
    df: pd.DataFrame,
    price: float,
    resistance: float | None = None,
) -> dict[str, Any]:
    """
    Konteks eksekusi SMC/price-action dari DataFrame yang SUDAH di-fetch caller.

    Fungsi ini satu-satunya tempat menghitung zona OB+FVG, BOS, dan rencana SMC
    untuk keperluan trading plan. Tidak melakukan I/O sehingga mematuhi doktrin
    Calculate Once, Consume Everywhere.
    """
    ctx: dict[str, Any] = {
        "available": False,
        "valid": False,
        "trend": None,
        "zone": None,
        "retesting": False,
        "entry": None,
        "sl": None,
        "tp": None,
        "net_rr": None,
        "bos_level": None,
        "reason": "data SMC tidak tersedia",
    }
    if df is None or len(df) < 20 or price <= 0:
        return ctx

    bos = detect_bos_mss(df)
    resistance = resistance or bos.get("swing_high")
    ctx["trend"] = bos.get("trend")
    ctx["bos_level"] = bos.get("last_bos_level")

    if bos.get("trend") == "bearish":
        ctx["reason"] = "struktur bearish (BOS turun) — hindari entry long"
        return ctx

    zones = find_confluence(
        detect_order_blocks(df, lookback=60),
        detect_fvg(df, lookback=40, max_age=15),
        "bullish",
    )
    if not zones:
        ctx["reason"] = "tidak ada konfluensi OB+FVG bullish"
        return ctx

    target = next((z for z in zones if is_retesting(price, z)), None)
    if target is None:
        below = [z for z in zones if z.mid <= price]
        if not below:
            ctx["reason"] = "zona demand di atas harga — hindari mengejar harga"
            return ctx
        target = max(below, key=lambda z: z.mid)

    ctx["available"] = True
    ctx["retesting"] = bool(is_retesting(price, target))
    ctx["zone"] = f"{target.kind} {target.low:,.0f}-{target.high:,.0f}".replace(",", ".")

    plan = build_smc_plan(target, price, resistance=resistance)
    ctx.update({
        "valid": bool(plan.get("valid")),
        "entry": plan.get("entry"),
        "sl": plan.get("sl"),
        "tp": plan.get("tp"),
        "net_rr": plan.get("net_rr"),
        "sl_pct": plan.get("sl_pct"),
        "tp_pct": plan.get("tp_pct"),
        "reason": plan.get("reason") or "",
    })
    return ctx


def invalidate_zone(zone: Zone, last_close: float, bos_level: float | None) -> bool:
    """
    Akui analisis salah: zona batal bila harga tembus batas bawah zona
    ATAU menembus level BOS berlawanan arah (structure break).
    """
    if zone is None:
        return True
    if zone.direction == "bullish":
        if last_close < zone.low:
            return True
        if bos_level is not None and last_close < bos_level:
            return True
    return False


def evaluate_smc_gate(
    df: pd.DataFrame,
    price: float,
    resistance: float | None = None,
    require_retest: bool = True,
    min_net_rr: float = MIN_NET_RR,
) -> dict[str, Any]:
    """
    Gerbang SMC terpadu (dipanggil sekali per kandidat).

    Hanya lolos bila: tren bullish + ada zona konfluensi OB+FVG + harga
    sedang retest + plan valid (net R:R >= min_net_rr setelah fee).

    ``evaluated=False`` berarti gate TIDAK bisa dinilai (data kurang); konsumen
    (mis. ``ScreenerFunnel.grade``) tidak boleh memberi penalti pada kondisi ini.

    Return dict ringkas untuk dikonsumsi funnel/UI.
    """
    res: dict[str, Any] = {
        "enabled": True, "evaluated": False, "pass": False, "trend": None,
        "has_zone": False, "retesting": False, "zone": None,
        "entry": 0, "sl": 0, "tp": 0, "net_rr": 0.0, "reason": "",
    }
    if df is None or len(df) < 20 or price <= 0:
        res["reason"] = "Data kurang"
        return res
    # Sampai sini gate benar-benar dinilai; penalti skor hanya berlaku bila True.
    res["evaluated"] = True

    bos = detect_bos_mss(df)
    res["trend"] = bos["trend"]
    if bos["trend"] == "bearish":
        res["reason"] = "Tren bearish (struktur turun)"
        return res

    fvgs = detect_fvg(df, lookback=40, max_age=15)
    obs = detect_order_blocks(df, lookback=60)
    conf = find_confluence(obs, fvgs, "bullish")
    if not conf:
        res["reason"] = "Tidak ada zona konfluensi OB+FVG"
        return res
    res["has_zone"] = True

    # Pilih zona bullish terbaru, utamakan yang sedang di-retest.
    target = None
    for z in conf:
        if is_retesting(price, z):
            target = z
            break
    if target is None:
        res["retesting"] = False
        if require_retest:
            res["reason"] = "Harga belum retest zona (hindari chasing)"
            return res
        target = conf[0]
    res["retesting"] = bool(is_retesting(price, target))
    res["zone"] = f"{target.kind} {target.low:,.0f}-{target.high:,.0f}".replace(",", ".")

    # Default resistance: swing high dari struktur jika tidak disuplai.
    if resistance is None:
        resistance = bos.get("swing_high")

    plan = build_smc_plan(target, price, resistance=resistance, min_rr=min_net_rr)
    res.update({"entry": plan["entry"], "sl": plan["sl"], "tp": plan["tp"],
                "net_rr": plan["net_rr"]})
    if not plan["valid"]:
        res["reason"] = plan["reason"] or "Plan SMC tidak valid"
        return res

    # Akui analisis salah bila struktur ter-break.
    if invalidate_zone(target, price, bos.get("last_bos_level")):
        res["reason"] = "Struktur ter-break (invalidasi zona)"
        return res

    res["pass"] = True
    res["reason"] = "Retest zona OB+FVG dengan plan valid"
    return res

