"""M5: field kalibrasi sampai ke grade()/summary untuk jurnal sinyal."""

import asyncio

from pulse.core.orchestrator import PulseCoreOrchestrator
from pulse.core.screener_funnel import ScreenerFunnel


def test_grade_meneruskan_field_kalibrasi():
    orch = {
        "verified": True, "quality": "GOOD", "rr_ratio": 2.0,
        "dow_phase": "MARKUP", "net_smart_money": 0, "rsi": 60,
        "atr": 10, "vwap": 990,
        "regime_label": "BULL", "setup_id": "MOMENTUM_BREAKOUT",
        "flow_score": 0.4, "vpd_state": "CONFIRM", "rs_z": 1.2,
        "below_kalman": False, "ihsg_change_pct": 0.8,
    }
    item = {
        "ticker": "X", "name": "X", "price": 1000, "change_pct": 2.0,
        "rel_vol": 1.5, "vote_count": 2, "votes": ["scalper", "flow_bullish"],
        "orch": orch, "sapta": {"status": "SIAP", "final_score": 50},
    }
    out = ScreenerFunnel.__new__(ScreenerFunnel).grade(item, gaya="swing")
    expected = {
        "regime_label": "BULL", "setup_id": "MOMENTUM_BREAKOUT",
        "flow_score": 0.4, "vpd_state": "CONFIRM", "rs_z": 1.2,
        "below_kalman": False, "ihsg_change_pct": 0.8,
    }
    for key, value in expected.items():
        assert out[key] == value, key


def test_summary_meneruskan_field_regime(monkeypatch):
    orch = PulseCoreOrchestrator.__new__(PulseCoreOrchestrator)
    state = {
        "success": True, "ticker": "X", "price": 1000, "change_pct": 2.0,
        "data_verified": True,
        "verdict": {"phase": "MARKUP", "action": "RIDE THE TREND"},
        "plan": {"rsi": 60, "trade_quality": "GOOD", "rr_ratio": 2.0},
        "dow": {"phase": "MARKUP"},
        "bandarmology": {"foreign_net_total": 1e9, "smart_money_net_total": 1e9},
        "volume_flow": {"flow_score": 0.4, "vpd_state": "CONFIRM"},
        "whale": {"status": "Netral"},
        "relative_strength": {"rs_z": 1.2},
        "regime": {"label": "BULL", "below_kalman": False, "ihsg_change_pct": 0.8},
        "setup_id": "MOMENTUM_BREAKOUT",
        "mtf": {"decision": {}},
    }

    async def _fake(*args, **kwargs):
        return state

    monkeypatch.setattr(orch, "get_orchestrated_ticker_state", _fake)
    out = asyncio.run(orch.get_orchestrated_summary("X"))
    assert out["regime_label"] == "BULL"
    assert out["setup_id"] == "MOMENTUM_BREAKOUT"
    assert out["below_kalman"] is False
    assert out["ihsg_change_pct"] == 0.8
