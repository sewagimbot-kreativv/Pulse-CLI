"""Kontrak 2026-11-30: RSI tinggi = INFO, bukan veto/climax risk."""
import asyncio

from pulse.core.analysis.rsi_warning import RSI_HIGH_THRESHOLD, build_rsi_high_warning
from pulse.core.decision_gate import build_decision_gate
from pulse.core.orchestrator import PulseCoreOrchestrator


def test_rsi_tinggi_menghasilkan_info_bukan_veto():
    w = build_rsi_high_warning(75.0)
    assert w and "RSI" in w and "BUKAN veto" in w
    assert build_rsi_high_warning(RSI_HIGH_THRESHOLD - 0.1) is None
    assert build_rsi_high_warning(None) is None


def _state(rsi, heavy_dump=False, phase="MARKUP"):
    return {"success": True, "ticker": "TEST", "price": 1000.0,
            "change_pct": 4.0, "data_verified": True,
            "rsi_high_warning": build_rsi_high_warning(rsi),
            "verdict": {"phase": phase, "action": "RIDE THE TREND"},
            "plan": {"rsi": rsi, "trade_quality": "GOOD",
                     "is_heavy_dump": heavy_dump, "rr_ratio": 2.0},
            "dow": {"phase": phase},
            "bandarmology": {"foreign_net_total": 1e9, "smart_money_net_total": 1e9},
            "volume_flow": {"flow_score": 0.4}, "whale": {"status": "Netral"},
            "relative_strength": {"rs_z": 1.0}, "regime": {"label": "BULL"},
            "mtf": {"decision": {}}}


def _summary(state, monkeypatch):
    orch = PulseCoreOrchestrator.__new__(PulseCoreOrchestrator)
    async def fake(*a, **k):
        return state
    monkeypatch.setattr(orch, "get_orchestrated_ticker_state", fake)
    return asyncio.run(orch.get_orchestrated_summary("TEST"))


def test_summary_rsi_tinggi_tanpa_distribusi_tidak_diveto(monkeypatch):
    s = _summary(_state(75.0), monkeypatch)
    assert s["veto"] is False and s["is_extended_peak"] is False
    assert s["rsi_high_warning"] and "BUKAN veto" in s["rsi_high_warning"]


def test_summary_veto_struktural_tetap_hidup(monkeypatch):
    s = _summary(_state(75.0, heavy_dump=True), monkeypatch)
    assert s["veto"] is True and s["is_extended_peak"] is True


def test_decision_gate_meneruskan_info_rsi():
    st = _state(75.0)
    st["plan"].update({"volume_ratio": 1.4, "entry_note": "Tunggu retest"})
    st["dow"] = {"data_availability": "FULL", "smart_money_net": 2e9, "foreign_net": 1e9}
    st["pullback"] = {"is_healthy_pullback": True, "confirmed_new_high": True}
    st["kalman_atr"] = {}
    st["bandarmology"] = {"risks": []}
    st["whale"] = {}
    g = build_decision_gate(st)
    assert g["veto"] is False
    assert g["rsi_high_warning"] is not None
    assert any("RSI" in r for r in g["reasons"])
