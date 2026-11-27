"""Run 3: kebenaran matematis modul volume_flow kanonik (tanpa I/O)."""

import numpy as np
import pandas as pd
import pytest

from pulse.core.analysis.volume_flow import (
    analyze_volume_flow,
    compute_obv,
    vpd_state,
)
from pulse.core.analysis.vpd_series import (
    no_participation_high,
    vpd_payload_from_rows,
    vpd_series_from_rows,
)


def _df(close, volume, upper=0.01, lower=0.10):
    close = np.asarray(close, dtype=float)
    volume = np.asarray(volume, dtype=float)
    return pd.DataFrame(
        {
            "open": close,
            "high": close + upper,
            "low": close - lower,
            "close": close,
            "volume": volume,
        }
    )


def test_obv_flat_bar_dan_bar_pertama_adalah_nol():
    df = _df([100, 100, 101, 101, 99], [10, 10, 10, 10, 10])
    assert compute_obv(df).tolist() == [0, 0, 10, 10, 0]


def test_obv_z_independen_dari_skala_volume():
    close = list(np.linspace(100, 120, 30))
    small = _df(close, [1000] * 30)
    large = _df(close, [100000] * 30)
    assert analyze_volume_flow(small)["obv_z"] == analyze_volume_flow(large)["obv_z"]


def test_vpd_confirm_absorpsi_dan_exhaustion():
    up = _df(list(np.linspace(100, 130, 30)), list(np.linspace(1000, 3000, 30)))
    assert vpd_state(up)["signal"] == "CONFIRM"

    down = _df(list(np.linspace(130, 100, 30)), list(np.linspace(1000, 3000, 30)))
    assert vpd_state(down)["signal"] == "ABSORPTION"

    exhausted = _df(list(np.linspace(100, 130, 30)), list(np.linspace(3000, 1000, 30)))
    assert vpd_state(exhausted)["signal"] == "EXHAUSTION"


def test_absorpsi_dibatalkan_oleh_heavy_dump():
    down = _df(list(np.linspace(130, 100, 30)), list(np.linspace(1000, 3000, 30)))
    assert vpd_state(down, is_heavy_dump=True)["signal"] == "NEUTRAL"


def test_exhaustion_dikecualikan_saat_pullback_sehat():
    exhausted = _df(list(np.linspace(100, 130, 30)), list(np.linspace(3000, 1000, 30)))
    assert vpd_state(exhausted, is_healthy_pullback=True)["signal"] == "NEUTRAL"


def test_kontrak_analyze_volume_flow_numerik_dan_terbatas():
    df = _df(list(np.linspace(100, 130, 30)), list(np.linspace(1000, 3000, 30)))
    result = analyze_volume_flow(df)
    for key in (
        "obv", "obv_z", "obv_trend", "vpd_state", "vpd_detail", "p_pct",
        "v_pct", "close_pos", "rel_vol_z", "cmf", "flow_score",
    ):
        assert key in result
    for key in ("obv_z", "close_pos", "rel_vol_z", "cmf", "flow_score"):
        assert isinstance(result[key], float) and np.isfinite(result[key])
    assert -1.001 <= result["flow_score"] <= 1.001
    assert 0.0 <= result["close_pos"] <= 1.0


def test_data_kurang_tidak_mengarang_sinyal():
    short = _df([100, 101], [10, 20])
    result = analyze_volume_flow(short)
    assert result["vpd_state"] == "NEUTRAL"
    assert result["flow_score"] == 0.0


def test_vpd_series_sebaris_dan_konsisten_dengan_state():
    close = list(np.linspace(100, 130, 30))
    volume = list(np.linspace(1000, 3000, 30))
    rows = [
        {
            "time": f"2026-11-{i + 1:02d}",
            "high": float(c) + 0.01,
            "close": float(c),
            "volume": float(v),
        }
        for i, (c, v) in enumerate(zip(close, volume))
    ]
    series = vpd_series_from_rows(rows)
    assert series, "deret tidak boleh kosong"
    assert [point["time"] for point in series] == [row["time"] for row in rows[19:]]
    last = series[-1]
    assert last["spread"] == round(last["p_pct"] - last["v_pct"], 4)
    state = vpd_state(_df(close, volume, upper=0.01, lower=0.10))
    assert last["p_pct"] == pytest.approx(state["p_pct"], abs=0.001)
    assert last["v_pct"] == pytest.approx(state["v_pct"], abs=0.001)


def test_no_participation_high_menangkap_high_dengan_volume_kering():
    rows = [
        {
            "time": i,
            "high": float(100 + i),
            "close": float(100 + i),
            "volume": float(3000 - 50 * i),
        }
        for i in range(30)
    ]
    events = no_participation_high(rows, window=20)
    assert events and events[-1]["time"] == 29
    assert events[-1]["rel_vol"] < 1.0
    assert not no_participation_high([], window=20)


def test_vpd_payload_membawa_skala_robust_dan_streak():
    rows = [
        {
            "time": i,
            "high": float(100 - i * 0.5),
            "close": float(100 - i * 0.5),
            "volume": float(1000 + i * 100),
        }
        for i in range(30)
    ]
    payload = vpd_payload_from_rows(rows)
    assert set(payload) == {"series", "np_high", "scale", "streak"}
    assert payload["scale"] > 0
    assert payload["streak"] >= 1
    assert vpd_payload_from_rows([])["streak"] == 0


def test_state_per_bar_satu_definisi_dengan_vpd_state():
    close = list(np.linspace(100, 130, 30))
    volume = list(np.linspace(1000, 3000, 30))
    rows = [
        {
            "time": i,
            "high": float(c) + 0.01,
            "low": float(c) - 0.10,
            "close": float(c),
            "volume": float(v),
        }
        for i, (c, v) in enumerate(zip(close, volume))
    ]
    last = vpd_series_from_rows(rows)[-1]
    assert 0.0 <= last["close_pos"] <= 1.0
    assert last["state"] == vpd_state(_df(close, volume))["signal"] == "CONFIRM"


def test_turun_volume_jangan_dilabeli_confirm():
    """Bug lama frontend: p<0 & v<0 disebut KONFIRMASI INFLOW, padahal outflow."""
    close = list(np.linspace(130, 100, 30))
    volume = list(np.linspace(3000, 1000, 30))
    rows = [
        {
            "time": i,
            "high": float(c),
            "low": float(c),
            "close": float(c),
            "volume": float(v),
        }
        for i, (c, v) in enumerate(zip(close, volume))
    ]
    last = vpd_series_from_rows(rows)[-1]
    assert last["p_pct"] < 0 and last["v_pct"] < 0
    assert last["state"] == "NEUTRAL"
