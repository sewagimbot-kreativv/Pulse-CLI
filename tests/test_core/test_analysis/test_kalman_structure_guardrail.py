# Regresi: veto struktur = posisi harga vs garis Kalman (bukan MA21<=MA50).
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pulse.core.analysis.dow.value_screener import classify_flow_status
from pulse.core.analysis.kalman import KALMAN_STRUCTURE_TOL, evaluate_kalman_structure
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.core.decision_gate import build_decision_gate
from pulse.core.orchestrator import apply_kalman_veto_release
from pulse.core.trading_plan import TradingPlanGenerator


def _df(closes, last_open=None):
    rows = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c * 0.99
        if last_open is not None and i == len(closes) - 1:
            o = last_open
        rows.append(dict(open=float(o), high=float(max(o, c) * 1.004),
                         low=float(min(o, c) * 0.996), close=float(c),
                         volume=2.5e7))
    return pd.DataFrame(rows)


def _eraa():
    return _df(list(np.linspace(650, 500, 70)) + [520.0, 555.0], 520.0)


def test_evaluate_kalman_structure():
    up = evaluate_kalman_structure(555.0, {"estimate": 520.0})
    assert up["available"] and up["price_above"] and up["position"] == "ABOVE"
    assert up["stretch_pct"] == pytest.approx(6.73, abs=0.02)
    down = evaluate_kalman_structure(500.0, {"estimate": 520.0})
    assert down["price_above"] is False and down["position"] == "BELOW"
    assert evaluate_kalman_structure(555.0, None)["available"] is False
    fv = 520.0
    near = fv * (1 - KALMAN_STRUCTURE_TOL / 2)
    far = fv * (1 - KALMAN_STRUCTURE_TOL * 3)
    assert evaluate_kalman_structure(near, {"estimate": fv})["price_above"] is True
    assert evaluate_kalman_structure(far, {"estimate": fv})["price_above"] is False


def test_eraa_tidak_diveto_walaupun_deadcross():
    t = TechnicalAnalyzer()._calculate_indicators("ERAA", _eraa())
    assert t.ema_21 < t.sma_50
    assert t.structure_guardrail == "KALMAN" and t.kalman_structure_ok is True
    assert t.kalman_stretch_pct > 0
    assert not t.pullback_tier.startswith("REJECTED")
    assert "MA21 <= MA50" not in t.pullback_condition
    assert "Kalman" in t.pullback_condition


def test_harga_di_bawah_kalman_diveto():
    closes = list(np.linspace(500, 650, 70)) + [640.0, 560.0]
    t = TechnicalAnalyzer()._calculate_indicators("DUMP", _df(closes, 640.0))
    assert t.kalman_structure_ok is False
    assert t.pullback_tier == "REJECTED (BELOW KALMAN EQUILIBRIUM)"
    assert "Kalman" in t.pullback_condition


def test_fallback_ma_saat_kalman_gagal(monkeypatch):
    monkeypatch.setattr("pulse.core.analysis.technical.calculate_kalman_corridor",
                        lambda prices: {})
    t = TechnicalAnalyzer()._calculate_indicators("ERAA", _eraa())
    assert t.structure_guardrail == "MA_FALLBACK"
    assert t.pullback_tier == "REJECTED (DOWNTREND/BREAKDOWN)"
    assert "Fallback" in t.pullback_condition


def test_classify_flow_status_pakai_kalman():
    kw = dict(price=555.0, vwap=530.0, change=6.7,
              kalman_info={"estimate": 520.0}, sma50=550.0, ema21=524.0)
    r = classify_flow_status(**kw)
    assert r[0] != "MARKDOWN" and "MA21 <= MA50" not in r[3]
    r2 = classify_flow_status(price=500.0, vwap=530.0, change=-6.0,
                              kalman_info={"estimate": 520.0},
                              sma50=550.0, ema21=524.0)
    assert r2[0] == "MARKDOWN" and "Kalman" in r2[3]
    kw["kalman_info"] = None
    r3 = classify_flow_status(**kw)
    assert r3[0] == "MARKDOWN" and "Fallback" in r3[3]


def test_confluence_veto_none_bukan_veto():
    state = dict(verdict=dict(action="RIDE THE TREND", confidence=74),
                 plan=dict(volume_ratio=1.4, entry_note="Tunggu retest",
                           confluence_veto="NONE"),
                 dow=dict(data_availability="FULL", smart_money_net=9.5e9,
                          foreign_net=9.5e9),
                 pullback=dict(is_healthy_pullback=True, confirmed_new_high=True,
                               condition="Pantulan terkonfirmasi"),
                 kalman_atr=dict(), whale=dict(), bandarmology=dict(),
                 data_verified=True)
    g = build_decision_gate(state)
    assert g["status"] == "READY" and g["veto"] is False and g["passed"] == 3





def test_kalman_release_aktif_saat_harga_di_atas():
    t = TechnicalAnalyzer()._calculate_indicators("ERAA", _eraa())
    assert t.kalman_release is True


def test_kalman_release_mati_saat_harga_di_bawah():
    closes = list(np.linspace(500, 650, 70)) + [640.0, 560.0]
    t = TechnicalAnalyzer()._calculate_indicators("DUMP", _df(closes, 640.0))
    assert t.kalman_release is False


def test_effective_veto_turun_ke_warning():
    t = SimpleNamespace(confluence_veto="AVOID", kalman_release=True)
    assert TradingPlanGenerator._effective_veto(t) == "WARNING"
    t2 = SimpleNamespace(confluence_veto="AVOID", kalman_release=False)
    assert TradingPlanGenerator._effective_veto(t2) == "AVOID"



def test_orchestrator_tidak_melepas_veto_struktural():
    """Koreksi §15: reclaim Kalman hanya mencabut warning regime."""
    ph, ac = apply_kalman_veto_release("DISTRIBUTION", "AVOID / EXIT", True)
    assert (ph, ac) == ("DISTRIBUTION", "AVOID / EXIT")
    ph2, ac2 = apply_kalman_veto_release("DISTRIBUTION", "AVOID / EXIT", False)
    assert (ph2, ac2) == ("DISTRIBUTION", "AVOID / EXIT")


def test_decision_gate_veto_struktural_tetap_saat_kalman_release():
    state = dict(
        verdict=dict(action="AVOID / EXIT", confidence=75, kalman_release=True),
        plan=dict(confluence_veto="AVOID", volume_ratio=0.9, entry_note="Reversal"),
        dow=dict(data_availability="FULL", smart_money_net=9.5e9, foreign_net=9.5e9),
        pullback=dict(is_healthy_pullback=False, condition="Reclaim Kalman", kalman_release=True),
        kalman_atr=dict(), whale=dict(), bandarmology=dict(), data_verified=True,
    )
    g = build_decision_gate(state)
    # Veto struktural (AVOID / EXIT) tidak dilonggarkan oleh reclaim Kalman.
    assert g["veto"] is True
    assert g["status"] == "VETO"
    assert g["kalman_release"] is True  # tetap dibawa sebagai konteks UI
