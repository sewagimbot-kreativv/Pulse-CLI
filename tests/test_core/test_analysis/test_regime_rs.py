"""Run 4: kontrak RegimeContext (konteks, bukan veto) & relative strength."""

import numpy as np
import pandas as pd

from pulse.core.analysis.regime import build_disclaimer, build_regime_context
from pulse.core.analysis.relative_strength import compute_relative_strength
from pulse.core.decision_gate import build_decision_gate


def _ohlcv(start, end, n=80):
    idx = pd.bdate_range("2026-01-05", periods=n)
    close = np.linspace(start, end, n)
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": [1_000_000.0] * n,
        },
        index=idx,
    )


def test_regime_bearish_dan_disclaimer_wajib():
    regime = build_regime_context(
        _ohlcv(120, 80), _ohlcv(7000, 6300), None, style="intraday"
    )
    assert regime.label == "BEAR"
    assert regime.below_kalman is True
    assert regime.playbook == "BOUNCE"
    assert regime.size_multiplier < 1.0
    disc = build_disclaimer(regime, "TEST")
    assert disc["must_show"] is True
    assert "TREN BESAR MASIH BEARISH" in disc["body"]
    assert "BUKAN pembalikan tren" in disc["body"]


def test_regime_bullish_disclaimer_informatif():
    regime = build_regime_context(
        _ohlcv(80, 140), _ohlcv(6300, 7200), None, style="swing"
    )
    assert regime.label == "BULL"
    assert regime.below_kalman is False
    disc = build_disclaimer(regime, "TEST")
    assert disc["must_show"] is False


def test_swing_diblokir_saat_bear_tapi_intraday_tidak():
    bear = _ohlcv(120, 80)
    bench = _ohlcv(7000, 6300)
    intraday = build_regime_context(bear, bench, None, style="intraday")
    swing = build_regime_context(bear, bench, None, style="swing")
    assert len(intraday.allowed_setups) > 0
    assert swing.allowed_setups == ()


def test_regime_bear_bukan_veto_struktural():
    state = {
        "verdict": {"action": "RIDE THE TREND", "confidence": 70},
        "plan": {"confluence_veto": "NONE", "action": "RIDE THE TREND", "volume_ratio": 1.2},
        "dow": {"data_availability": "FULL", "smart_money_net": 6e9, "foreign_net": 6e9},
        "pullback": {"is_healthy_pullback": True},
        "regime": {"label": "BEAR"},
        "data_verified": True,
    }
    gate = build_decision_gate(state)
    assert gate["veto"] is False
    assert gate["regime_label"] == "BEAR"


def test_relative_strength_positif_saat_saham_tahan_di_index_turun():
    rs = compute_relative_strength(_ohlcv(100, 130), _ohlcv(7000, 6300))
    assert rs["available"] is True
    assert rs["rs_z"] > 0
    assert rs["stock_return"] > 0
    assert rs["benchmark_return"] < 0


def test_relative_strength_negatif_saat_saham_lebih_lemah():
    rs = compute_relative_strength(_ohlcv(130, 95), _ohlcv(7000, 7000))
    assert rs["available"] is True
    assert rs["rs_z"] < 0


def test_relative_strength_tanpa_benchmark_tidak_mengarang():
    rs = compute_relative_strength(_ohlcv(100, 130), None)
    assert rs["available"] is False
    assert rs["rs_z"] == 0.0


def test_disclaimer_saham_di_atas_kalman_tetap_bear_karena_ihsg():
    """BEAR karena IHSG tidak boleh menulis saham di bawah Kalman."""
    regime = build_regime_context(
        _ohlcv(300, 328), _ohlcv(7000, 6300), None,
        style="intraday", ihsg_change_pct=-0.16,
    )
    disc = build_disclaimer(regime, "MPXL")
    assert regime.label == "BEAR"
    assert regime.below_kalman is False
    assert regime.kalman_stretch_pct > 0
    assert "IHSG -0.16% dan di bawah Kalman harian" in disc["body"]
    assert "MPXL di atas garis Kalman harian" in disc["body"]
    assert "MPXL di bawah" not in disc["body"]
    assert disc["must_show"] is True


def test_disclaimer_saham_di_bawah_kalman_tetap_jujur():
    regime = build_regime_context(
        _ohlcv(120, 80), _ohlcv(7000, 6300), None,
        style="intraday", ihsg_change_pct=-0.16,
    )
    disc = build_disclaimer(regime, "TEST")
    assert regime.below_kalman is True
    assert "TEST di bawah garis Kalman harian" in disc["body"]
    assert "TEST di atas" not in disc["body"]
