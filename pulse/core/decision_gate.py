"""3-Gate Decision Strip — ringkasan keputusan 5 detik.

Mengonsumsi state orchestrator yang sudah ada. Tidak ada fetch, indikator,
atau perhitungan ulang level TP/SL di sini; semua angka tetap berasal dari
chart/decision dock.
"""

from __future__ import annotations

import re
from typing import Any

TOTAL_GATES = 3
_VETO_WORDS = ("AVOID", "EXIT", "CASH", "CUT LOSS", "SELL", "STOP")


def _num(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _compact(value: Any, limit: int = 96) -> str:
    """Teks kondisi tanpa angka level (level tetap jadi milik chart)."""
    text = _text(value)
    text = re.split(r";\s*(?:SL|TP|Stop Loss|Take Profit)\b", text, maxsplit=1, flags=re.I)[0]
    text = re.sub(r"Rp\s*[\d.,\s\-–—]+", "", text, flags=re.I)
    text = re.sub(r"\b\d[\d.,]*\s*(?:tick|lot|persen|%)\b", "", text, flags=re.I)
    text = re.sub(r"\b\d[\d.,]*\s*(?:-|–|—|s/d|to)\s*\d[\d.,]*\b", "", text, flags=re.I)
    text = re.sub(r"\b\d[\d.,]*\b", "", text)
    text = re.sub(r"\(\s*[<>]\s*\)", "", text)
    text = re.sub(r"[<>]\s*(?=[,.;]|$)", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ;,-\u2013\u2014")
    if len(text) > limit:
        text = text[:limit].rstrip() + "\u2026"
    return text


_VETO_LEVELS = {"AVOID", "WARNING", "NONE"}


def _veto_level(value: Any) -> str:
    # Normalisasi kontrak confluence_veto.
    # orchestrator mengirim STRING; bool("NONE") == True
    # pernah membuat VETO aktif untuk semua ticker.
    if isinstance(value, bool):
        return "AVOID" if value else "NONE"
    level = _text(value).upper()
    return level if level in _VETO_LEVELS else "NONE"


def _has_veto(verdict: dict, plan: dict) -> bool:
    action = f"{_text(verdict.get('action'))} {_text(plan.get('action'))}".upper()
    return _veto_level(plan.get("confluence_veto")) == "AVOID" or any(
        word in action for word in _VETO_WORDS
    )


def build_decision_gate(state: dict) -> dict:
    """Buat kontrak decision_gate dari payload orchestrator."""
    state = state or {}
    verdict = state.get("verdict") or {}
    plan = state.get("plan") or {}
    dow = state.get("dow") or {}
    pullback = state.get("pullback") or {}
    kalman = state.get("kalman_atr") or {}
    whale = state.get("whale") or {}
    bandarmology = state.get("bandarmology") or {}
    mtf_dec = (state.get("mtf") or {}).get("decision") or {}
    mtf_hard_veto = bool(mtf_dec.get("hard_veto"))

    veto = _has_veto(verdict, plan) or mtf_hard_veto
    kalman_release = bool(
        verdict.get("kalman_release") or plan.get("kalman_release") or pullback.get("kalman_release")
        or mtf_dec.get("kalman_release")
    )
    # Reclaim Kalman di TF harian tidak boleh mencabut veto TF operasional.
    if kalman_release and not mtf_hard_veto:
        veto = False

    structure_ok = bool(
        pullback.get("is_healthy_pullback") or pullback.get("is_healthy")
        or pullback.get("confirmed_new_high")
    ) and (_veto_level(plan.get("confluence_veto")) == "NONE" or kalman_release)

    smart_net = _num(dow.get("smart_money_net"))
    foreign_net = _num(dow.get("foreign_net"))
    flow_ok = (
        smart_net is not None
        and foreign_net is not None
        and smart_net > 0
        and foreign_net > 0
        and (_num(plan.get("volume_ratio")) or 0) >= 1.0
    )

    provenance = _text(dow.get("data_availability")) or "UNKNOWN"
    data_ok = provenance.upper() == "FULL" and state.get("data_verified", True) is not False

    gates = [structure_ok, flow_ok, data_ok]
    passed = sum(bool(gate) for gate in gates)

    missing: list[str] = []
    if veto:
        missing.append(
            f"Tren {mtf_dec.get('tf_operational')} bearish (Kalman)"
            if mtf_hard_veto else "Veto distribusi/struktural aktif"
        )
    if not structure_ok:
        missing.append(_compact(pullback.get("condition")) or "Pullback belum terkonfirmasi")
    if not flow_ok:
        missing.append("Konfirmasi flow (smart money + asing) belum solid")
    if not data_ok:
        missing.append("Data broker belum FULL/terverifikasi")

    trigger = (
        _compact(plan.get("entry_note"))
        or _compact(pullback.get("condition"))
        or "Tunggu konfirmasi struktur, volume, dan aliran dana"
    )

    status = "VETO" if veto else ("READY" if passed == TOTAL_GATES else "WAIT")

    reasons: list[str] = []
    candidates = (
        _text(plan.get("entry_note")),
        _text(pullback.get("condition")),
        _text(kalman.get("churning_reason")),
        _text(kalman.get("climax_reason")),
        _text(kalman.get("double_extreme_overbought_reason")),
        _text(whale.get("short_trading_warning")),
        *(_text(r) for r in (bandarmology.get("risks") or [])[:2]),
    )
    for candidate in candidates:
        if candidate and candidate not in reasons:
            reasons.append(candidate)
        if len(reasons) >= 3:
            break

    return {
        "status": status,
        "passed": passed,
        "total": TOTAL_GATES,
        "missing": "; ".join(missing) if missing else "Semua gate terpenuhi",
        "trigger": trigger,
        "veto": bool(veto),
        "kalman_release": kalman_release,
        "tf_operational": mtf_dec.get("tf_operational"),
        "mtf_trend": mtf_dec.get("trend"),
        "mtf_reason": mtf_dec.get("reason"),
        "provenance": provenance,
        "cache_age_s": None,
        "reasons": reasons,
    }
