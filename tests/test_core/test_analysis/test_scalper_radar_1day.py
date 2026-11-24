"""Regresi Radar Scalper 1-day: setup awal + engine MTF + anti-churning."""

import numpy as np
import pandas as pd
import pytest

from pulse.core.analysis.scalper_radar import TwoStageScalperRadar


def _frame(closes, volumes=None, freq="15min"):
    closes = np.asarray(closes, dtype=float)
    vols = np.asarray(volumes if volumes is not None else np.full(len(closes), 1e6), dtype=float)
    idx = pd.date_range("2026-01-01", periods=len(closes), freq=freq)
    return pd.DataFrame({
        "open": closes * 0.999,
        "high": closes * 1.004,
        "low": closes * 0.996,
        "close": closes,
        "volume": vols,
    }, index=idx)


def _daily():
    closes = list(np.linspace(800, 1000, 79)) + [1030.0]
    frame = _frame(closes, freq="D")
    frame.iloc[-1, frame.columns.get_loc("high")] = 1100.0
    frame.iloc[-1, frame.columns.get_loc("low")] = 1000.0
    return frame


def _m15(flat=False):
    closes = list(np.linspace(900, 980, 60))
    if flat:
        closes += [1000.0] * 12
    else:
        closes += [990 + i * 1.5 for i in range(12)]
    vols = [1e6] * len(closes)
    if flat:
        vols[-6:] = [3e6] * 6
    return _frame(closes, vols)


def _state(**overrides):
    state = {
        "success": True,
        "plan": {
            "volume_ratio": 2.31,
            "vwap": 970.0,
            "entry_price": 1005,
            "tp1": 1040,
            "stop_loss": 985,
            "rr_ratio": 2.3,
        },
        "pullback": {"is_healthy": True},
        "mtf": {
            "decision": {"trend": "BULL", "context_penalty": 0, "tf_operational": "15m"},
            "states": {"15m": {"trend": "BULL"}, "4h": {"trend": "BULL"}},
        },
        "kalman_atr": {},
        "whale": {"status": "Akumulasi", "persona": "Lokal", "absorption_ratio": 1.5},
        "bandarmology": {"cr3": 71.0, "bandar_avg": 990.0},
        "regime": {"ihsg_below_kalman": False, "size_multiplier": 1.0, "tp_cap_pct": 8.0},
        "dow": {"phase": "MARKUP"},
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(state.get(key), dict):
            state[key] = {**state[key], **value}
        else:
            state[key] = value
    return state


def _radar(monkeypatch, state):
    radar = TwoStageScalperRadar(state_provider=lambda t, df=None, df_15m=None: state)
    monkeypatch.setattr(radar.fetcher, "get_history_df", lambda t, period="1y": _daily())
    monkeypatch.setattr(
        radar.fetcher, "get_intraday_df",
        lambda t, period="60d", interval="15m": _m15(),
    )

    async def _fail_chat(*args, **kwargs):
        raise RuntimeError("LLM disabled in test")

    monkeypatch.setattr(radar.ai_client, "chat", _fail_chat)
    return radar


def _snapshot(**overrides):
    row = {
        "ticker": "TEST", "name": "Test Co", "price": 1000.0,
        "change_pct": 2.0, "high": 1030.0, "low": 1000.0,
        "rel_vol": 2.5, "value_traded": 500_000_000.0,
        "action": "STRONG BUY", "phase": "Markup Spike",
        "anomaly_score": 80.0,
    }
    row.update(overrides)
    return row


async def _run(monkeypatch, state, snapshots=None, universe=None):
    radar = _radar(monkeypatch, state)
    return await radar.scan_top_anomalies(
        universe=universe,
        candidate_snapshots=snapshots if snapshots is not None else [_snapshot()],
        preset="scalper",
    )


async def test_setup_lolos_memakai_engine(monkeypatch):
    results, meta = await _run(monkeypatch, _state())
    assert len(results) == 1
    row = results[0]
    assert row["signal_type"] == "PULLBACK_15M"
    assert row["engine"]["volume_ratio"] == 2.31
    assert row["execution"]["source"] == "engine"
    assert meta["funnel"]["engine_pass"] == 1


async def test_volume_di_bawah_2x_gugur(monkeypatch):
    results, meta = await _run(monkeypatch, _state(plan={"volume_ratio": 1.9}))
    assert results == []
    assert meta["funnel"]["rejected"]["volume_lt_2x_ma20"] == 1


async def test_volume_ratio_20d_snapshot_menang_atas_engine(monkeypatch):
    state = _state(plan={"volume_ratio": 1.9})
    row = _snapshot(volume_ratio_20d=2.4)
    results, meta = await _run(monkeypatch, state, [row])
    assert len(results) == 1
    assert results[0]["engine"]["volume_ratio"] == 2.4
    assert meta["funnel"]["rejected"].get("volume_lt_2x_ma20", 0) == 0


async def test_harga_di_bawah_vwap_gugur(monkeypatch):
    results, meta = await _run(monkeypatch, _state(plan={"vwap": 1010.0}))
    assert results == []
    assert meta["funnel"]["rejected"]["price_le_vwap"] == 1


async def test_value_di_bawah_100m_gugur(monkeypatch):
    results, meta = await _run(monkeypatch, _state(), [_snapshot(value_traded=99_000_000)])
    assert results == []
    assert meta["funnel"]["rejected"]["value_lt_100m"] == 1


async def test_ihsg_below_kalman_saham_kuat_tetap_lolos_dengan_warning(monkeypatch):
    state = _state(regime={"ihsg_below_kalman": True, "size_multiplier": 0.30, "tp_cap_pct": 2.5})
    results, meta = await _run(monkeypatch, state)
    assert len(results) == 1
    assert "REGIME WARNING" in results[0]["regime_warning"]
    assert results[0]["size_multiplier"] == 0.30
    assert results[0]["tp_cap_pct"] == 2.5
    assert meta["funnel"]["rejected"].get("ihsg_bear_stock_weak", 0) == 0


async def test_ihsg_below_kalman_saham_lemah_gugur(monkeypatch):
    state = _state(regime={"ihsg_below_kalman": True})
    results, meta = await _run(monkeypatch, state, [_snapshot(change_pct=0.5)])
    assert results == []
    assert meta["funnel"]["rejected"]["ihsg_bear_stock_weak"] == 1


async def test_symmetric_crossing_gugur(monkeypatch):
    state = _state(whale={"status": "Belum terverifikasi", "symmetric_crossing_detected": True})
    results, meta = await _run(monkeypatch, state)
    assert results == []
    assert meta["funnel"]["rejected"]["symmetric_crossing"] == 1


async def test_churning_no_progress_gugur(monkeypatch):
    radar = _radar(monkeypatch, _state())
    monkeypatch.setattr(
        radar.fetcher, "get_intraday_df",
        lambda t, period="60d", interval="15m": _m15(flat=True),
    )
    results, meta = await radar.scan_top_anomalies(
        candidate_snapshots=[_snapshot()], preset="scalper",
    )
    assert results == []
    assert meta["funnel"]["rejected"]["churning_no_progress"] == 1


async def test_snapshot_kosong_masih_pakai_fallback_universe(monkeypatch):
    import yfinance as yf

    monkeypatch.setattr(yf, "download", lambda *args, **kwargs: None)
    results, meta = await _run(monkeypatch, _state(), snapshots=[], universe=["TEST"])
    assert len(results) == 1
    assert meta["funnel"]["engine_pass"] == 1


async def test_snapshot_semua_gugur_juga_pakai_fallback(monkeypatch):
    import yfinance as yf

    monkeypatch.setattr(yf, "download", lambda *args, **kwargs: None)
    slow = _snapshot(ticker="BBCA", change_pct=1.0, high=1005.0, low=1000.0)
    results, meta = await _run(monkeypatch, _state(), snapshots=[slow], universe=["TEST"])
    assert len(results) == 1
    assert meta["universe_fallback"] is True


async def test_warning_regime_tetap_muncul_tanpa_kandidat(monkeypatch):
    radar = _radar(monkeypatch, _state(regime={"ihsg_below_kalman": True}))

    class _Regime:
        def __init__(self):
            self.ihsg_below_kalman = True
            self.size_multiplier = 0.30
            self.tp_cap_pct = 2.5

    async def _regime():
        return _Regime()

    monkeypatch.setattr(radar, "_ihsg_regime", _regime)
    payload = await radar.get_radar_report(
        preset="scalper", candidate_snapshots=[_snapshot(change_pct=0.5)],
    )
    assert payload["count"] == 0
    assert "REGIME WARNING" in payload["regime_warning"]
    assert payload["ihsg_below_kalman"] is True


def test_golden_cross_15m_terdeteksi():
    closes = [100.0] * 45 + [110.0, 112.0, 114.0]
    assert TwoStageScalperRadar._detect_short_golden_cross(_frame(closes)) is True


def test_volume_naik_harga_datar_terdeteksi_churning():
    assert TwoStageScalperRadar._volume_no_progress(_m15(flat=True)) is True

