"""Kontrak telemetri Dow/Flow: dihitung sekali, dikonsumsi UI + decision gate."""

from typing import Any


def _n(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def build_dow_telemetry(*, dow_res, bm_res, master_phase, unified_confidence,
                        eff_bandar, has_broker):
    """Bangun payload `dow`.

    - Tanpa broker EOD: nilai flow = None (bukan 0.0) agar UI menampilkan '—'.
    - smart_money_net TETAP agregat big fund asing (kontrak decision_gate).
    - institutional_net = big fund asing + institusi lokal (CC, NI, ...),
      sesuai label 'Agregat broker institusi besar'.
    """
    has_eod = bool(has_broker) or bool(getattr(dow_res, "total_days", 0))
    cf = getattr(bm_res, "cumulative_flow", None) if bm_res else None

    if has_eod:
        smart = _n(getattr(bm_res, "smart_money_net_total", None) if bm_res
                   else getattr(dow_res, "smart_money_net", None))
        foreign = _n(getattr(bm_res, "foreign_net_total", None) if bm_res
                     else getattr(dow_res, "foreign_net", None))
        retail = _n(getattr(bm_res, "retail_net_total", None) if bm_res
                    else getattr(dow_res, "retail_net", None))
        local_inst = _n(getattr(cf, "total_local_inst_net", None) if cf is not None
                        else getattr(dow_res, "local_inst_net", None))
        institutional = smart + local_inst
    else:
        smart = foreign = retail = local_inst = institutional = None

    grade = getattr(dow_res, "grade", None)
    grade = grade.value if hasattr(grade, "value") else (str(grade) if grade is not None else "")

    flows = getattr(cf, "daily_flows", None) if cf is not None else None
    latest = flows[-1] if flows else None
    latest_eod = None
    if latest is not None:
        l_sm = _n(getattr(latest, "smart_money_net", None))
        l_li = _n(getattr(latest, "local_inst_net", None))
        dt = getattr(latest, "date", None)
        latest_eod = {
            "date": dt.isoformat() if hasattr(dt, "isoformat") else None,
            "smart_money_net": l_sm,
            "local_inst_net": l_li,
            "institutional_net": l_sm + l_li,
            "foreign_net": _n(getattr(latest, "foreign_net_value", None)),
            "retail_net": _n(getattr(latest, "retail_net", None)),
        }

    return {
        "phase": master_phase,
        "grade": grade,
        "confidence": unified_confidence,
        "streak": getattr(dow_res, "streak", 0),
        "bandar_avg": eff_bandar,
        "cr3": getattr(bm_res, "cr3", None) if bm_res else getattr(dow_res, "cr3", None),
        "smart_money_net": smart,
        "retail_net": retail,
        "foreign_net": foreign,
        "local_inst_net": local_inst,
        "institutional_net": institutional,
        "latest_eod": latest_eod,
        "data_availability": "FULL" if has_eod else "TECHNICAL_ONLY",
    }
