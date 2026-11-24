"""Regresi MTF: keputusan diambil di TF operasional, bukan deadcross harian."""

import numpy as np
import pandas as pd

from pulse.core.analysis.mtf import build_mtf_context, resample_4h, resample_ohlcv, resample_weekly
from pulse.core.decision_gate import build_decision_gate
from pulse.core.orchestrator import apply_kalman_veto_release


def _frame(values, freq):
    values = np.asarray(values, dtype=float)
    idx = pd.date_range("2026-01-01", periods=len(values), freq=freq)
    return pd.DataFrame({
        "open": values * 0.999, "high": values * 1.004,
        "low": values * 0.996, "close": values,
        "volume": np.full(len(values), 1e6),
    }, index=idx)


def _daily_bear():
    return _frame(np.linspace(600, 500, 80), "D")


def _m15_up():
    base = list(np.linspace(100, 92, 80))
    rise = [92 + i * 0.5 + (1.5 if i % 5 == 0 else 0) for i in range(1, 90)]
    return _frame(base + rise, "15min")


def _m15_down():
    base = list(np.linspace(92, 100, 80))
    fall = [100 - i * 0.5 - (1.5 if i % 5 == 0 else 0) for i in range(1, 90)]
    return _frame(base + fall, "15min")


def test_resample_4h_agregasi_ohlcv():
    values = np.arange(1, 16 * 12 + 1, dtype=float) + 100
    out = resample_4h(_frame(values, "15min"))
    assert out is not None and len(out) == 12
    assert out["open"].iloc[0] == values[0] * 0.999
    assert out["close"].iloc[-1] == values[-1]
    assert out["volume"].iloc[0] == 16 * 1e6


def test_resample_menjaga_timestamp_dan_kolom_title_case():
    """Regresi /api/history: index harus timestamp, bukan string."""
    values = np.arange(1, 4 * 12 + 1, dtype=float) + 100
    hourly = _frame(values, "1h").rename(columns=str.capitalize)
    out = resample_4h(hourly, bars_per_4h=4)
    assert out is not None and len(out) == 12
    assert isinstance(out.index, pd.DatetimeIndex)
    assert int(out.index[0].timestamp()) > 0
    assert out["close"].iloc[-1] == values[-1]
    assert out["volume"].iloc[0] == 4 * 1e6


def test_daily_bearish_15m_bullish_tidak_veto():
    ctx = build_mtf_context(_daily_bear(), _m15_up(), style="intraday")
    assert ctx["states"]["1d"]["trend"] == "BEAR"
    assert ctx["states"]["15m"]["trend"] == "BULL"
    assert ctx["decision"]["tf_operational"] == "15m"
    assert ctx["decision"]["hard_veto"] is False
    assert ctx["decision"]["kalman_release"] is True


def test_operasional_bearish_jadi_warning_bukan_veto():
    """Regime BEAR TF operasional hanya WARNING; veto struktural tetap penuh."""
    ctx = build_mtf_context(_daily_bear(), _m15_down(), style="intraday")
    assert ctx["states"]["15m"]["trend"] == "BEAR"
    assert ctx["decision"]["bear_regime"] is True
    assert ctx["decision"]["hard_veto"] is True  # kompatibilitas kontrak lama
    phase, action = apply_kalman_veto_release(
        "DISTRIBUTION", "AVOID / EXIT", True, ctx["decision"]["hard_veto"]
    )
    # §15: reclaim Kalman tidak boleh mengubah fase/aksi struktural.
    assert (phase, action) == ("DISTRIBUTION", "AVOID / EXIT")


def _gate_state(mtf_decision):
    return {
        "verdict": {"action": "AVOID / EXIT", "confidence": 70},
        "plan": {"confluence_veto": "AVOID", "volume_ratio": 1.4,
                 "entry_note": "Tunggu retest"},
        "dow": {"data_availability": "FULL", "smart_money_net": 2e9,
                "foreign_net": 1e9},
        "pullback": {"is_healthy": True, "confirmed_new_high": True,
                     "condition": "Pantulan terkonfirmasi"},
        "mtf": {"decision": mtf_decision},
        "data_verified": True,
    }


def test_gate_mengikuti_tren_tf_operasional():
    bull = _gate_state({"tf_operational": "15m", "trend": "BULL",
                        "hard_veto": False, "kalman_release": True,
                        "reason": "Kalman 15m bullish"})
    # Struktur dibersihkan agar yang diuji murni pengaruh tren TF operasional;
    # veto struktural tetap berlaku penuh terlepas dari reclaim Kalman.
    bull["verdict"]["action"] = "RIDE THE TREND"
    bull["plan"]["confluence_veto"] = "NONE"
    gate = build_decision_gate(bull)
    assert gate["veto"] is False
    assert gate["tf_operational"] == "15m"

    bear = _gate_state({"tf_operational": "15m", "trend": "BEAR",
                        "hard_veto": True, "bear_regime": True,
                        "kalman_release": False,
                        "reason": "Kalman 15m bearish"})
    gate = build_decision_gate(bear)
    # Veto tetap dari struktural (confluence AVOID), regime BEAR hanya WARNING
    assert gate["veto"] is True
    assert gate["status"] == "VETO"
    assert gate["bear_regime"] is True
    assert "WARNING: BEAR REGIME" in gate["missing"]
    assert gate["regime_warning"] == "WARNING: BEAR REGIME"


def test_summary_veto_mengikuti_tf_operasional(monkeypatch):
    import asyncio

    from pulse.core.orchestrator import PulseCoreOrchestrator

    orch = PulseCoreOrchestrator()

    async def fake_state(ticker, **kwargs):
        return {
            "success": True, "price": 1000, "stock": {"change_pct": 1.0},
            "verdict": {"phase": "ACCUMULATION", "action": "ACCUMULATE"},
            "plan": {"trade_quality": "GOOD"}, "dow": {}, "bandarmology": {},
            "whale": {}, "data_verified": True,
            "mtf": {"decision": {"tf_operational": "15m", "trend": "BULL",
                                 "hard_veto": False, "context_penalty": 1}},
        }
    monkeypatch.setattr(orch, "get_orchestrated_ticker_state", fake_state)
    summary = asyncio.run(orch.get_orchestrated_summary("TEST", style="intraday"))
    assert summary["veto"] is False
    assert summary["mtf_trend"] == "BULL"

    async def fake_state_bear(ticker, **kwargs):
        state = await fake_state(ticker, **kwargs)
        state["mtf"]["decision"].update({"trend": "BEAR", "hard_veto": True})
        return state
    monkeypatch.setattr(orch, "get_orchestrated_ticker_state", fake_state_bear)
    summary = asyncio.run(orch.get_orchestrated_summary("TEST", style="intraday"))
    # Regime BEAR bukan lagi veto keras: hanya WARNING gradasi risiko.
    assert summary["veto"] is False
    assert summary["mtf_bear_regime"] is True
    assert summary["regime_warning"] == "WARNING: BEAR REGIME"


def test_resample_ohlcv_bucket_partial_tidak_dibuang():
    """Bar pertama emiten baru tetap tampil walau belum genap 1 bucket."""
    out = resample_ohlcv(_frame(np.arange(1, 4), "1min"), bars_per_bucket=5)
    assert out is not None and len(out) == 1
    assert out["volume"].iloc[0] == 3e6
    assert out["close"].iloc[0] == 3.0


def test_resample_ohlcv_duplikat_dibersihkan_dan_waktu_menaik():
    frame = _frame(np.arange(1, 9), "1min")
    dup = pd.concat([frame, frame.iloc[[2]]]).sort_index()
    out = resample_ohlcv(dup, bars_per_bucket=4)
    assert out is not None
    assert out.index.is_unique
    assert out.index.is_monotonic_increasing
    assert len(out) == 2
    assert list(out["close"]) == [4.0, 8.0]


def test_resample_weekly_agregasi_kalender_dan_volume():
    """Pekan kerja 5 bar jadi SATU candle mingguan dengan OHLCV benar."""
    idx = pd.bdate_range("2026-01-05", periods=7)  # 2 pekan: 5 + 2 bar
    values = np.arange(1, len(idx) + 1, dtype=float) + 100.0
    frame = pd.DataFrame({
        "Open": values * 0.999, "High": values * 1.004,
        "Low": values * 0.996, "Close": values,
        "Volume": np.full(len(idx), 1e6),
    }, index=idx)

    out = resample_weekly(frame)

    assert out is not None and len(out) == 2
    assert out["open"].iloc[0] == values[0] * 0.999
    assert out["high"].iloc[0] == max(values[:5]) * 1.004
    assert out["low"].iloc[1] == min(values[5:]) * 0.996
    assert out["close"].iloc[-1] == values[-1]
    assert out["volume"].iloc[0] == 5e6
    assert out.index[0] == idx[0]
    assert out.index.is_monotonic_increasing


def test_resample_weekly_libur_tetap_satu_bar():
    """Pekan yang cuma 3 hari perdagangan tidak bergeser jadi 1 bar/hari."""
    idx = pd.to_datetime([
        "2026-01-05", "2026-01-06", "2026-01-07",
        "2026-01-12", "2026-01-13",
    ])
    values = np.arange(1, len(idx) + 1, dtype=float) + 100.0
    frame = pd.DataFrame({
        "open": values * 0.999, "high": values * 1.004,
        "low": values * 0.996, "close": values,
        "volume": np.full(len(idx), 1e6),
    }, index=idx)

    out = resample_weekly(frame)

    assert out is not None and len(out) == 2
    assert out["volume"].tolist() == [3e6, 2e6]
    assert out["close"].tolist() == [values[2], values[-1]]


def test_resample_weekly_timezone_duplikat_dan_title_case():
    idx = pd.date_range("2026-01-05", periods=10, freq="D", tz="Asia/Jakarta")
    frame = _frame(np.arange(1, 11), "D").set_axis(idx)
    dup = pd.concat([frame, frame.iloc[[2]]]).sort_index()

    out = resample_weekly(dup.rename(columns=str.capitalize))

    assert out is not None
    assert len(out) == 2
    assert out.index.is_unique and out.index.is_monotonic_increasing
    assert str(out.index.tz) == "Asia/Jakarta"


def test_resample_weekly_tanpa_index_waktu_kembali_none():
    frame = pd.DataFrame({
        "open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0],
    })
    assert resample_weekly(frame) is None

