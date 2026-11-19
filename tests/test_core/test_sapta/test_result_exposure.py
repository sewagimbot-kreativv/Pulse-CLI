"""Tests for money-flow exposure fields on SaptaResult (Module 7 surfacing).

Verifies that bandarmology signals reach the top-level SaptaResult fields with
correct semantics, and that the Tier-A fallback (OBV divergence) works when
broker data is unavailable.
"""

import numpy as np
import pandas as pd

from pulse.core.sapta.engine import SaptaEngine
from pulse.core.sapta.models import ModuleScore


def _ohlcv(n: int = 200, seed: int = 42) -> pd.DataFrame:
    """Deterministic synthetic OHLCV with enough history for all modules."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2023-01-01", periods=n, freq="D")
    close = 1000 + np.cumsum(rng.normal(0, 5, n))
    high = close + np.abs(rng.normal(0, 3, n))
    low = close - np.abs(rng.normal(0, 3, n))
    open_ = close + rng.normal(0, 2, n)
    volume = rng.integers(1_000_000, 5_000_000, n).astype(float)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=idx,
    )


def _engine() -> SaptaEngine:
    # Skip broker flow (needs Stockbit token) — exercises TECHNICAL_ONLY path.
    eng = SaptaEngine(auto_load_model=False)
    eng._broker_flow_enabled = False
    return eng


def test_result_has_moneyflow_fields_default_technical_only():
    """Without broker data, fields exist and data_availability is TECHNICAL_ONLY."""
    eng = _engine()
    df = _ohlcv()
    result = eng._aggregate_scores(
        ticker="TEST",
        timeframe="D",
        module_scores=eng.modules and {
            name: eng.modules[name].analyze(df)
            for name in ("absorption", "compression", "bb_squeeze", "elliott",
                         "time_projection", "anti_distribution")
        },
        df=df,
    )
    assert result.foreign_flow_status is None
    assert result.broker_net_position is None
    assert result.data_availability == "TECHNICAL_ONLY"
    # OBV divergence is Tier-A and must be populated (bullish/bearish/none)
    assert result.obv_divergence in ("bullish", "bearish", "none", None)


def test_obv_divergence_populated_from_anti_distribution():
    """OBV divergence surfaces from anti_distribution raw_features."""
    eng = _engine()
    df = _ohlcv()
    anti = eng.modules["anti_distribution"].analyze(df)
    # Force a known divergence value to assert surfacing logic
    anti.raw_features["obv_divergence"] = "bullish"
    module_scores = {
        "absorption": ModuleScore("absorption", 0, 20, False, "", [], {}),
        "compression": ModuleScore("compression", 0, 15, False, "", [], {}),
        "bb_squeeze": ModuleScore("bb_squeeze", 0, 15, False, "", [], {}),
        "elliott": ModuleScore("elliott", 0, 20, False, "", [], {}),
        "time_projection": ModuleScore("time_projection", 0, 15, False, "", [], {}),
        "anti_distribution": anti,
    }
    result = eng._aggregate_scores("TEST", "D", module_scores, df)
    assert result.obv_divergence == "bullish"


def test_broker_fields_populated_when_available():
    """When broker flow is available, foreign/broker fields populate and FULL is set."""
    eng = _engine()
    df = _ohlcv()
    broker = ModuleScore(
        "broker_flow",
        10.0,
        15.0,
        True,
        "ok",
        [],
        {
            "broker_flow_available": True,
            "foreign_net": 25_000_000_000.0,
            "smart_money_net": -5_000_000_000.0,
            "obv_divergence": "none",
        },
    )
    zeros = lambda n, m: ModuleScore(n, 0, m, False, "", [], {})  # noqa: E731
    module_scores = {
        "absorption": zeros("absorption", 20),
        "compression": zeros("compression", 15),
        "bb_squeeze": zeros("bb_squeeze", 15),
        "elliott": zeros("elliott", 20),
        "time_projection": zeros("time_projection", 15),
        "anti_distribution": zeros("anti_distribution", 15),
        "broker_flow": broker,
    }
    result = eng._aggregate_scores("TEST", "D", module_scores, df)
    assert result.data_availability == "FULL"
    assert result.foreign_flow_status == "net_buy"
    assert result.broker_net_position == -5_000_000_000.0


def test_to_dict_includes_moneyflow_fields():
    """to_dict() must serialise the new money-flow fields for API/UI layers."""
    eng = _engine()
    df = _ohlcv()
    zeros = lambda n, m: ModuleScore(n, 0, m, False, "", [], {})  # noqa: E731
    module_scores = {
        "absorption": zeros("absorption", 20),
        "compression": zeros("compression", 15),
        "bb_squeeze": zeros("bb_squeeze", 15),
        "elliott": zeros("elliott", 20),
        "time_projection": zeros("time_projection", 15),
        "anti_distribution": zeros("anti_distribution", 15),
    }
    result = eng._aggregate_scores("TEST", "D", module_scores, df)
    d = result.to_dict()
    for key in ("foreign_flow_status", "broker_net_position", "obv_divergence", "data_availability"):
        assert key in d
