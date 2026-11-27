"""Regresi label Deepdive — sumber tunggal untuk /analyze dan Verdict Screener."""

import pytest

from pulse.core.verdict_label import deepdive_recommendation


@pytest.mark.parametrize(
    "kwargs, label, tier",
    [
        ({}, "⏳ WAIT & SEE", "WAIT"),
        (
            {"foreign_net": 5e9, "rr": 2.6},
            "🟢 STRONG BUY (SWING)",
            "STRONG_BUY",
        ),
        ({"foreign_net": -1e9, "rr": 2.6}, "🟢 BUY (SWING DOW)", "BUY"),
        ({"rr": 1.9}, "🟢 BUY (SWING DOW)", "BUY"),
        ({"rr": 1.5}, "🟡 SPECULATIVE BUY (TIGHT SL)", "WAIT"),
        ({"trade_quality": "AVOID"}, "⛔ AVOID (CONFLUENCE VETO)", "AVOID"),
        ({"confluence_veto": "AVOID"}, "⛔ AVOID (CONFLUENCE VETO)", "AVOID"),
        ({"is_veto": True}, "⛔ AVOID (CONFLUENCE VETO)", "AVOID"),
        (
            {"dow_phase": "DISTRIBUTION"},
            "⛔ AVOID (FASE DISTRIBUSI)",
            "AVOID",
        ),
        ({"dow_phase": "Fase 3 - Markdown"}, "⛔ AVOID (FASE MARKDOWN)", "AVOID"),
        (
            {"double_extreme_oversold": True},
            "🔥 BUY ON REVERSAL (DOUBLE EXTREME REBOUND)",
            "BUY",
        ),
        (
            {"double_extreme_overbought": True},
            "⛔ AVOID / TAKE PROFIT (DOUBLE EXTREME OVERBOUGHT)",
            "AVOID",
        ),
        (
            {"trade_quality": "CAUTION", "rr": 2.2, "foreign_net": 1e9},
            "🟡 SPECULATIVE BUY (ALOKASI 50%)",
            "WAIT",
        ),
    ],
)
def test_rekomendasi_deepdive(kwargs, label, tier):
    out = deepdive_recommendation(**kwargs)
    assert out["recom"] == label
    assert out["deepdive_label"] == label
    assert out["tier"] == tier
    assert out["is_strong_buy"] == (tier == "STRONG_BUY")
    assert out["is_avoid"] == (tier == "AVOID")


def test_panel_dan_deepdive_memakai_fungsi_yang_sama():
    """STRONG BUY di panel harus sama persis dengan keluaran /analyze."""
    from pulse.core.verdict_label import deepdive_recommendation as fn

    state = {
        "verdict": {"action": "STRONG BUY / RIDE", "confidence": 88},
        "plan": {"trade_quality": "EXCELLENT", "rr_ratio": 2.7},
        "bandarmology": {"foreign_net_total": 4.2e9},
    }
    panel = fn(
        trade_quality=state["plan"]["trade_quality"],
        rr=state["plan"]["rr_ratio"],
        foreign_net=state["bandarmology"]["foreign_net_total"],
        dow_phase=state["verdict"]["action"],
    )
    deepdive = fn(
        trade_quality="EXCELLENT", rr=2.7, foreign_net=4.2e9, dow_phase="MARKUP"
    )
    assert panel["recom"] == deepdive["recom"] == "🟢 STRONG BUY (SWING)"
