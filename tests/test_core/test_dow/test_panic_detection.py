"""Tests for pure-technical PANIC / CAPITULATION detection in Dow phase classification.

Verifies Framework §8: panic/markdown must be detectable from price action
alone (Tier A: OHLCV + RSI + volume), independent of broker EOD data.
"""

from pulse.core.analysis.dow.models import DowPhase, PhaseGrade
from pulse.core.analysis.dow.rules import classify_dow_phase_strict


def _classify(**overrides):
    """Call classify_dow_phase_strict with sane defaults, overridable per test."""
    args = {
        "price": 1000.0,
        "sma20": 1000.0,
        "sma50": 1000.0,
        "pams": {},
        "cmf": 0.0,
        "rsi": 50.0,
        "macd_bullish": False,
        "trend": "Neutral",
        "has_broker": False,
        "streak": 0,
        "sm_net": 0.0,
        "retail_net": 0.0,
        "foreign_net": 0.0,
        "acc_days": 0,
        "dist_days": 0,
        "total_days": 0,
        "cr3": 0.0,
        "bandar_avg": 0.0,
        "flow_score": 0,
        "markup_score": 0,
    }
    args.update(overrides)
    return classify_dow_phase_strict(**args)


def test_technical_panic_without_broker_data():
    """Crash (breakdown + RSI<30) without broker data -> MARKDOWN/CAPITULATION."""
    phase, grade, confidence, insights = _classify(
        price=700.0,
        sma20=1000.0,
        sma50=1000.0,
        rsi=22.0,
        trend="Strongly Bearish",
        has_broker=False,
        pams={"rel_vol_today": 2.5, "is_breakdown": True, "is_heavy_dump": True},
    )
    assert phase == DowPhase.MARKDOWN
    assert grade == PhaseGrade.CAPITULATION
    assert confidence >= 70
    assert any("Capitulation" in i or "Panic" in i for i in insights)
    assert any("Tier A" in i for i in insights)


def test_technical_breakdown_grade_when_less_extreme():
    """Breakdown + moderately low RSI -> MARKDOWN with BREAKDOWN grade."""
    phase, grade, _, _ = _classify(
        price=900.0,
        sma20=1000.0,
        sma50=1000.0,
        rsi=28.0,
        trend="Bearish",
        has_broker=False,
        pams={"rel_vol_today": 1.0, "is_downtrend_structure": True},
    )
    assert phase == DowPhase.MARKDOWN
    assert grade in (PhaseGrade.BREAKDOWN, PhaseGrade.CAPITULATION)


def test_volume_climax_gap_down_triggers_panic():
    """Volume climax + large gap below SMA20 + weak RSI -> panic."""
    phase, _, _, _ = _classify(
        price=850.0,
        sma20=1000.0,
        sma50=1000.0,
        rsi=35.0,
        trend="Neutral",
        has_broker=False,
        pams={"rel_vol_today": 3.0},
    )
    assert phase == DowPhase.MARKDOWN


def test_low_rsi_alone_does_not_trigger_panic():
    """Low RSI with healthy structure must NOT be labelled panic (no false positives)."""
    phase, _, _, _ = _classify(
        price=1200.0,
        sma20=1000.0,
        sma50=950.0,
        rsi=45.0,
        trend="Bullish",
        has_broker=False,
        pams={"rel_vol_today": 1.0},
    )
    assert phase != DowPhase.MARKDOWN


def test_rsi_extreme_without_breakdown_is_not_panic():
    """RSI<25 but price above SMAs and no breakdown -> not panic."""
    phase, _, _, _ = _classify(
        price=1100.0,
        sma20=1000.0,
        sma50=1000.0,
        rsi=20.0,
        trend="Neutral",
        has_broker=False,
        pams={"rel_vol_today": 1.0},
    )
    assert phase != DowPhase.MARKDOWN
