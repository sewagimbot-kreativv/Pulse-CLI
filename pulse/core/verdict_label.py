"""Satu-satunya pemetaan rekomendasi Deepdive (Calculate Once, Consume Everywhere).

Dipakai oleh handler `/analyze` dan Verdict Screener supaya label "STRONG BUY"
di panel identik dengan label Deepdive. Modul ini murni: tanpa I/O, tanpa LLM,
tanpa fetch tambahan — semua sinyal sudah dihitung oleh orchestrator.
"""

from __future__ import annotations

from typing import Any


def deepdive_recommendation(
    *,
    trade_quality: str | None = None,
    confluence_veto: str | None = None,
    is_veto: bool = False,
    is_caution: bool = False,
    double_extreme_overbought: bool = False,
    double_extreme_oversold: bool = False,
    dow_phase: str | None = None,
    foreign_net: float | None = None,
    rr: float | None = None,
) -> dict[str, Any]:
    """Petakan sinyal yang sudah ada menjadi label + tier rekomendasi Deepdive.

    Urutan cabang sengaja identik dengan logika Deepdive lama di `ai_chat.py`
    supaya tidak ada perubahan verdict. Tier: STRONG_BUY | BUY | WAIT | AVOID.
    """
    quality = str(trade_quality or "").upper().strip()
    veto = str(confluence_veto or "").upper().strip()
    phase = str(dow_phase or "").lower()
    ff = float(foreign_net or 0.0)
    # rr=None berarti data belum tersedia → jangan mengklaim "R:R rendah".
    ratio = float(rr) if rr is not None else None

    hard_veto = is_veto or quality == "AVOID" or veto == "AVOID"

    if hard_veto:
        label, tier = "⛔ AVOID (CONFLUENCE VETO)", "AVOID"
    elif double_extreme_overbought:
        label, tier = "⛔ AVOID / TAKE PROFIT (DOUBLE EXTREME OVERBOUGHT)", "AVOID"
    elif double_extreme_oversold:
        label, tier = "🔥 BUY ON REVERSAL (DOUBLE EXTREME REBOUND)", "BUY"
    elif "distribusi" in phase or "distribution" in phase:
        label, tier = "⛔ AVOID (FASE DISTRIBUSI)", "AVOID"
    elif "markdown" in phase:
        label, tier = "⛔ AVOID (FASE MARKDOWN)", "AVOID"
    elif is_caution or quality == "CAUTION" or veto == "WARNING":
        if ratio is not None and ratio >= 2.0 and ff >= 0:
            label, tier = "🟡 SPECULATIVE BUY (ALOKASI 50%)", "WAIT"
        else:
            label, tier = "⏳ WAIT & SEE (PELEMAHAN FLOW)", "WAIT"
    elif quality == "POOR" or (ratio is not None and ratio < 1.3):
        label, tier = "⏳ WAIT & SEE (RISK-REWARD RENDAH)", "WAIT"
    elif ff >= 0 and ratio is not None and ratio >= 2.5:
        label, tier = "🟢 STRONG BUY (SWING)", "STRONG_BUY"
    elif ratio is not None and ratio >= 1.8:
        label, tier = "🟢 BUY (SWING DOW)", "BUY"
    elif ratio is not None and ratio >= 1.3:
        label, tier = "🟡 SPECULATIVE BUY (TIGHT SL)", "WAIT"
    else:
        label, tier = "⏳ WAIT & SEE", "WAIT"

    return {
        "recom": label,
        "deepdive_label": label,
        "tier": tier,
        "is_strong_buy": tier == "STRONG_BUY",
        "is_buy": tier in ("STRONG_BUY", "BUY"),
        "is_avoid": tier == "AVOID" or hard_veto,
    }


def deepdive_from_state(
    state: dict[str, Any], *, is_index: bool = False
) -> dict[str, Any]:
    """Bangun rekomendasi Deepdive langsung dari payload orchestrator.

    Semua input sudah ada di payload — tidak ada fetch atau komputasi ulang.
    Baris indeks sengaja diberi label netral (indeks bukan saham).
    """
    if is_index:
        return {
            "tier": "WAIT",
            "deepdive_label": None,
            "is_strong_buy": False,
            "is_buy": False,
        }

    verdict = state.get("verdict") or {}
    plan = state.get("plan") or {}
    broker = state.get("bandarmology") or {}
    kalman = state.get("kalman_atr") or {}
    return deepdive_recommendation(
        trade_quality=plan.get("trade_quality"),
        confluence_veto=plan.get("confluence_veto"),
        is_veto=bool((state.get("decision_gate") or {}).get("veto")),
        double_extreme_overbought=bool(kalman.get("double_extreme_overbought")),
        double_extreme_oversold=bool(kalman.get("double_extreme_oversold")),
        dow_phase=verdict.get("phase"),
        foreign_net=broker.get("foreign_net_total"),
        rr=plan.get("rr_ratio"),
    )
