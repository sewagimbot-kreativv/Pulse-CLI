"""Run 3: kebenaran matematis modul volume_flow kanonik (tanpa I/O)."""

import numpy as np
import pandas as pd

from pulse.core.analysis.volume_flow import (
    analyze_volume_flow,
    compute_obv,
    vpd_state,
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
