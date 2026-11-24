# Baseline contract registry (Run 0) - audit engine FIOS, sesi 2026-11.
#
# Setiap test menyatakan KONTRAK TARGET (perilaku yang diharapkan SETELAH
# perbaikan) dan diberi marker xfail(strict=False) karena implementasi saat
# ini masih melanggar kontrak tersebut. Ketika perbaikan pada Run terkait
# masuk, marker xfail dihapus dan test menjadi PASS biasa (terlihat sebagai
# XPASS via pytest -rX). Granularitas marker = per kelompok temuan, sehingga
# satu test menjadi definisi selesai (definition of done) untuk run itu.
#
# Sumber temuan : docs/AUDIT_2026-11.md
# Kontrak regime: DECISIONS.md section 12 (BEAR = WARNING, bukan veto keras)
#                 dan section 15 (registry baseline audit ini).
# Aturan        : .clinerules (Calculate Once, No Jumbo, Decimal, pulse.cli utuh)

import inspect
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pulse.core import verdict_screener as _vs
from pulse.core.decision_gate import build_decision_gate
from pulse.core.forecasting import PriceForecaster
from pulse.core.orchestrator import PulseCoreOrchestrator, apply_kalman_veto_release
from pulse.core.sapta.engine import SaptaEngine
from pulse.core.sapta.ml import train_model as _tm
from pulse.core.sapta.ml.labeling import SaptaLabeler
from pulse.core.sapta.ml.trainer import SaptaTrainer
from pulse.core.sapta.models import ModuleScore
from pulse.core.sapta.modules.anti_distribution import AntiDistributionModule
from pulse.core.sapta.modules.time_projection import TimeProjectionModule
from pulse.core.screener import ScreenPreset, ScreenResult, StockScreener
from pulse.core.screener_funnel import ScreenerFunnel

REPO = Path(__file__).resolve().parents[2]
XF = dict(strict=False, reason="Kontrak audit belum dipenuhi (docs/AUDIT_2026-11.md)")


def _flat_ohlcv(n=80, close=100.0):
    idx = pd.date_range("2026-01-01", periods=n, freq="D")
    return pd.DataFrame(
        {
            "open": [close] * n,
            "high": [round(close * 1.02, 2)] * n,
            "low": [round(close * 0.99, 2)] * n,
            "close": [close] * n,
            "volume": [1000000.0] * n,
        },
        index=idx,
    )


def _false_breakout_ohlcv(n=80):
    # Breakout di bar -6 yang gagal bertahan (tutup kembali di bawah resistance).
    df = _flat_ohlcv(n)
    spike = df.index[-6]
    df.loc[spike, "high"] = 110.0
    df.loc[spike, "open"] = 101.0
    df.loc[spike, "low"] = 104.0
    df.loc[spike, "close"] = 108.0
    for pos in range(-5, 0):
        df.iloc[pos, df.columns.get_loc("close")] = 100.0
    return df


def _bday_rising_ohlcv(n=55):
    # 55 hari bursa naik monotonic sehingga lowest low ada di bar pertama.
    idx = pd.bdate_range("2026-01-05", periods=n)
    close = np.linspace(100.0, 200.0, n)
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": [1000000.0] * n,
        },
        index=idx,
    )


def _random_ohlcv(n=200, seed=42):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2023-01-01", periods=n, freq="D")
    close = 1000 + np.cumsum(rng.normal(0, 5, n))
    return pd.DataFrame(
        {
            "open": close + rng.normal(0, 2, n),
            "high": close + np.abs(rng.normal(0, 3, n)),
            "low": close - np.abs(rng.normal(0, 3, n)),
            "close": close,
            "volume": rng.integers(1000000, 5000000, n).astype(float),
        },
        index=idx,
    )


def _engine():
    eng = SaptaEngine(auto_load_model=False)
    eng._broker_flow_enabled = False
    return eng


def _score(name, s, m, raw=None):
    return ModuleScore(name, s, m, True, "ok", [], raw or {})


PERFECT = {
    "absorption": _score("absorption", 20.0, 20.0),
    "compression": _score("compression", 15.0, 15.0),
    "bb_squeeze": _score("bb_squeeze", 15.0, 15.0),
    "elliott": _score("elliott", 20.0, 20.0),
    "time_projection": _score("time_projection", 15.0, 15.0),
    "anti_distribution": _score("anti_distribution", 15.0, 15.0),
}


# --- RUN 1: kejujuran data dan kontrak orchestrator -> summary -> funnel ----


def test_run1_kontrak_summary_orchestrator_lengkap():
    src = inspect.getsource(PulseCoreOrchestrator.get_orchestrated_summary)
    assert "plan.get(\"rr_ratio\")" in src
    assert "state.get(\"stock\")" not in src
    tsrc = inspect.getsource(PulseCoreOrchestrator.get_orchestrated_ticker_state)
    assert "\"data_verified\"" in tsrc


def test_run1_funnel_memakai_final_score_dan_gaya_aktif():
    assert "final_score" in inspect.getsource(ScreenerFunnel._verify_and_enrich)
    assert "gaya=gaya" in inspect.getsource(ScreenerFunnel.grade)


def test_run1_sapta_skor_dan_kontrak_modul_lengkap():
    eng = _engine()
    res = eng._aggregate_scores("TEST", "D", dict(PERFECT), _random_ohlcv(200))
    assert res.weighted_score == pytest.approx(100.0)
    ms = dict(PERFECT)
    ms["broker_flow"] = _score(
        "broker_flow", 10.0, 15.0,
        {"broker_flow_available": True, "foreign_net": 25e9, "smart_money_net": -5e9},
    )
    res2 = eng._aggregate_scores("TEST", "D", ms, _random_ohlcv(200))
    assert res2.broker_flow is not None
    ms["time_projection"] = _score(
        "time_projection", 15.0, 15.0,
        {"projected_window": "01 Jan - 07 Jan 2026", "days_since_significant_low": 54, "nearest_fib": 55},
    )
    res3 = eng._aggregate_scores("TEST", "D", ms, _random_ohlcv(200))
    assert res3.projected_dates is not None
    assert "/7 modules confirm pattern" in inspect.getsource(SaptaEngine._determine_status)


# --- RUN 2: logika mati, veto terbalik, astrologi, ML -----------------------


def test_run2_false_breakout_terdeteksi_dan_dipenalti():
    df = _false_breakout_ohlcv(80)
    assert AntiDistributionModule().analyze(df).raw_features.get("false_breakout") == 1.0
    eng = _engine()
    ms = {n: eng.modules[n].analyze(df) for n in PERFECT}
    assert eng._aggregate_scores("TEST", "D", ms, df).penalty_score > 0.0


def test_run2_kalman_release_tidak_melonggarkan_veto_struktural():
    assert apply_kalman_veto_release("MARKDOWN", "AVOID / CASH", True, False) == (
        "MARKDOWN", "AVOID / CASH",
    )
    state = {
        "verdict": {"action": "AVOID / CASH", "kalman_release": True, "confidence": 90},
        "plan": {"confluence_veto": "AVOID", "action": "AVOID / CASH", "kalman_release": True},
        "pullback": {"is_healthy_pullback": False, "kalman_release": True},
        "dow": {"data_availability": "FULL"},
        "mtf": {"decision": {"hard_veto": False, "bear_regime": False}},
    }
    assert build_decision_gate(state)["veto"] is True


def test_run2_swing_menghormati_atr_di_atas_floor():
    funnel = ScreenerFunnel.__new__(ScreenerFunnel)
    plan = funnel.build_execution_plan({"price": 10000.0, "atr": 600.0}, gaya="swing")
    assert plan["sl_pct"] > 4.0


def test_run2_fib_hari_bursa_dan_astrologi_dimatikan():
    res = TimeProjectionModule().analyze(_bday_rising_ohlcv(55))
    assert res.raw_features.get("days_since_significant_low") == 54
    assert res.raw_features.get("in_fib_window") == 1.0
    p = inspect.signature(TimeProjectionModule.analyze).parameters["include_planetary"]
    assert p.default is False


def test_run2_ml_vektor_dan_threshold_tidak_rusak():
    assert "FEATURE_ORDER" in inspect.getsource(SaptaEngine._extract_feature_vector)
    eng = _engine()
    vec = eng._extract_feature_vector({"teks": "abc", "angka": 1.0, "kosong": None})
    assert all(isinstance(v, (int, float)) for v in vec)
    assert SaptaEngine().config.threshold_pre_markup == pytest.approx(80.0)


async def test_run2_forecast_dan_training_tidak_hardcode():
    f = PriceForecaster()
    dates = [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-01-01", periods=60)]
    r1 = await f._forecast_simple("X", list(np.linspace(100.0, 101.0, 60)), dates, 7)
    r2 = await f._forecast_simple("X", list(np.linspace(100.0, 130.0, 60)), dates, 7)
    assert r1.confidence != 50.0 and r2.confidence != 50.0
    assert "shuffle=False" in inspect.getsource(SaptaTrainer.train)
    assert "low" in inspect.getsource(SaptaLabeler.label_price_series)
    assert "SaptaDataLoader(args.db)" not in inspect.getsource(_tm)


# --- RUN 3: volume flow kanonik (OBV/VPD) -----------------------------------


def test_run3_volume_flow_kanonik_dan_kontrak_summary():
    from pulse.core.analysis import technical as _tech
    assert "OnBalanceVolumeIndicator" not in inspect.getsource(_tech)
    ssrc = inspect.getsource(PulseCoreOrchestrator.get_orchestrated_summary)
    assert "vpd_state" in ssrc
    assert "flow_score" in ssrc


# --- RUN 4: regime, relative strength, disclaimer ---------------------------


def test_run4_regime_dan_disclaimer_tersedia_di_kontrak():
    tsrc = inspect.getsource(PulseCoreOrchestrator.get_orchestrated_ticker_state)
    assert "\"regime\"" in tsrc
    assert "regime_disclaimer" in tsrc
    assert "regime_label" in inspect.getsource(build_decision_gate)


# --- RUN 5: seleksi dan eksekusi berbasis biaya -----------------------------


def test_run5_screener_tidak_mengarang_data():
    s = StockScreener(universe=["AAA"])
    ok, _ = s._matches_criteria(ScreenResult(ticker="AAA", price=100.0), {"rsi_14": ("<", 30)})
    assert ok is False
    assert "analyze(ticker, df=" in inspect.getsource(StockScreener._fetch_stock_data)
    assert hasattr(ScreenResult, StockScreener.PRESETS[ScreenPreset.SQUEEZE]["sort_by"])
    u = StockScreener().default_universe
    assert len(u) == len(set(u))


def test_run5_default_swing_tanpa_rejeksi_momentum_dan_skor_kalibrasi():
    assert inspect.signature(ScreenerFunnel.run).parameters["gaya"].default == "swing"
    assert "rsi_v >= 75" not in inspect.getsource(ScreenerFunnel.run)
    assert "expected_net" in inspect.getsource(ScreenerFunnel.grade)
    assert "ACCUMULATE_BUY_MIN_CONFIDENCE = 70" not in inspect.getsource(_vs)


# --- RUN 6: kalibrasi dan riset ---------------------------------------------


def test_run6_riset_horizon_h1_terdokumentasi():
    assert "H+1" in (REPO / "docs" / "edge_calibration.md").read_text(encoding="utf-8")
