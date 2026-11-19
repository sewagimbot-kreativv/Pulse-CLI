"""Unit tests for SMC price-action detectors (OB, FVG, BOS/MSS, plan)."""
import pandas as pd

from pulse.core.analysis.smc import (
    MIN_NET_RR,
    Zone,
    build_smc_execution_context,
    build_smc_plan,
    detect_bos_mss,
    detect_fvg,
    detect_order_blocks,
    evaluate_smc_gate,
    find_confluence,
    invalidate_zone,
    is_retesting,
)


def _df(rows):
    idx = pd.date_range("2024-01-01", periods=len(rows), freq="D")
    return pd.DataFrame(
        [{"open": o, "high": h, "low": lo, "close": c, "volume": v} for o, h, lo, c, v in rows],
        index=idx,
    )


def test_bullish_fvg_detected():
    # c1 high=100, c3 low=105 -> bullish FVG 100..105
    d = _df([
        (98, 100, 97, 99, 1000),
        (99, 102, 98, 101, 1000),
        (101, 110, 105, 109, 1000),   # c3 low 105 > c1 high 100
    ])
    zones = detect_fvg(d, lookback=5, max_age=20)
    assert len(zones) == 1
    z = zones[0]
    assert z.direction == "bullish"
    assert z.low == 100.0 and z.high == 105.0
    assert z.mid == 102.5


def test_bearish_fvg_detected():
    d = _df([
        (110, 112, 109, 111, 1000),   # c1 low = 109
        (108, 109, 100, 101, 1000),
        (100, 104, 103, 103, 1000),   # c3 high 104 < c1 low 109
    ])
    zones = detect_fvg(d, lookback=5, max_age=20)
    bears = [z for z in zones if z.direction == "bearish"]
    assert len(bears) == 1
    assert bears[0].low == 104.0 and bears[0].high == 109.0


def test_fvg_filled_is_excluded():
    d = _df([
        (98, 100, 97, 99, 1000),
        (99, 102, 98, 101, 1000),
        (101, 110, 105, 109, 1000),   # bullish FVG 100..105
        (109, 109, 99, 100, 1000),    # harga turun isi gap (low 99 <= 100)
    ])
    zones = detect_fvg(d, lookback=5, max_age=20)
    assert zones == []  # gap terisi -> dikecualikan


def test_bullish_order_block_detected():
    # 14 bar dasar (stabil) + candle bearish OB + impuls naik kuat
    base = [(100, 101, 99, 100, 1000)] * 14
    d = _df(base + [
        (100, 100.5, 97, 97.5, 1000),   # bearish OB
        (98, 108, 97.8, 107, 3000),     # impuls naik
        (107, 110, 106, 109, 2000),
    ])
    obs = detect_order_blocks(d, lookback=20, impulse_atr_mult=1.0)
    bulls = [z for z in obs if z.direction == "bullish"]
    assert len(bulls) >= 1
    assert bulls[0].ob_low is not None


def test_bos_bullish_trend():
    # OHLC eksplisit dengan pivot high/low bergantian (HH + HL)
    highs = [104, 110, 107, 113, 108, 116, 110, 118, 112]
    lows = [100, 103, 101, 106, 102, 109, 104, 111, 106]
    closes = [102, 108, 105, 111, 106, 114, 108, 116, 110]
    opens = [c - 1 for c in closes]
    d = _df([(o, h, lo, c, 1000) for o, h, lo, c in zip(opens, highs, lows, closes)])
    r = detect_bos_mss(d, left=1, right=1)
    assert r["swing_high"] is not None
    assert r["swing_low"] is not None
    assert r["trend"] in ("bullish", "ranging")


def test_confluence_overlap():
    ob = Zone("OB", "bullish", 100, 106, 103, 3, ob_low=100)
    fvg = Zone("FVG", "bullish", 102, 105, 103.5, 2)
    conf = find_confluence([ob], [fvg], "bullish")
    assert len(conf) == 1
    assert conf[0].kind == "OB+FVG"


def test_is_retesting():
    z = Zone("OB+FVG", "bullish", 100, 104, 102, 1, ob_low=100)
    assert is_retesting(102.0, z) is True
    assert is_retesting(120.0, z) is False


def test_build_smc_plan_long_only_and_sl():
    z = Zone("OB+FVG", "bullish", 2180, 2200, 2190, 2, ob_low=2180)
    plan = build_smc_plan(z, price=2190, resistance=2265)
    assert plan["entry"] > plan["sl"], "SL harus di bawah entry"
    assert plan["sl"] < z.low, "SL harus di luar (bawah) zona OB"
    assert plan["tp"] >= z.mid * 1.02 - 1, "TP minimal +2%"
    assert plan["net_rr"] > 0
    assert "fee" in plan


def test_build_smc_plan_rejects_bearish():
    z = Zone("OB", "bearish", 100, 106, 103, 1)
    plan = build_smc_plan(z, price=103, resistance=90)
    assert plan["valid"] is False


def test_invalidate_zone_structure_break():
    z = Zone("OB+FVG", "bullish", 2180, 2200, 2190, 1, ob_low=2180)
    assert invalidate_zone(z, last_close=2175, bos_level=None) is True
    assert invalidate_zone(z, last_close=2210, bos_level=2200) is False


def test_zones_sorted_by_age():
    d = _df([
        (98, 100, 97, 99, 1000),
        (99, 102, 98, 101, 1000),
        (101, 110, 105, 109, 1000),   # FVG lama
        (109, 112, 108, 111, 1000),
        (111, 120, 115, 119, 1000),   # FVG baru
    ])
    zones = detect_fvg(d, lookback=6, max_age=20)
    assert len(zones) >= 1
    ages = [z.age_bars for z in zones]
    assert ages == sorted(ages)


def test_evaluate_smc_gate_structure():
    """Gate mengembalikan kontrak lengkap & menolak data kurang."""
    high = [100, 103, 101, 106, 102, 109, 104, 112, 106, 115, 108, 118]
    low = [99, 100, 98, 103, 99, 106, 101, 108, 103, 111, 105, 114]
    close = [100, 102, 99, 105, 100, 108, 102, 111, 104, 114, 106, 117]
    d = _df([(c - 1, h, lo, c, 1000) for h, lo, c in zip(high, low, close)])
    g = evaluate_smc_gate(d, price=close[-1])
    for key in ("enabled", "pass", "trend", "has_zone", "retesting", "reason"):
        assert key in g
    assert isinstance(g["pass"], bool)

    g2 = evaluate_smc_gate(_df([(1, 2, 0.5, 1.5, 100)]), price=1.5)
    assert g2["pass"] is False and g2["reason"]


def test_evaluate_smc_gate_rejects_bearish_trend():
    # 22 bar struktur turun jelas (monoton menurun) -> gate harus menolak.
    close = [140, 138, 139, 136, 137, 134, 135, 132, 133, 130, 131, 128,
             129, 126, 127, 124, 125, 122, 123, 120, 116, 110]
    high = [c + 2 for c in close]
    low = [c - 2 for c in close]
    d = _df([(c + 1, h, lo, c, 1000) for h, lo, c in zip(high, low, close)])
    g = evaluate_smc_gate(d, price=close[-1])
    assert g["pass"] is False
    assert g["trend"] == "bearish"


def test_build_smc_execution_context_uses_ob_fvg_levels():
    """Konteks eksekusi harus menghasilkan entry/SL dari zona OB+FVG."""
    base = [(100, 101, 99, 100, 1000)] * 20
    d = _df(base + [
        (100, 100.5, 97, 97.5, 1000),    # bearish OB
        (98, 108, 97.8, 107, 3000),      # impuls naik
        (107, 112, 105, 111, 2000),      # FVG 100.5..105
    ])
    ctx = build_smc_execution_context(d, price=103, resistance=130)

    assert ctx["available"] is True
    assert ctx["valid"] is True
    assert "OB+FVG" in ctx["zone"]
    assert ctx["entry"] > ctx["sl"]
    assert ctx["sl"] < 100, "SL harus di bawah batas bawah OB/FVG"
    assert ctx["tp"] > ctx["entry"]
    assert ctx["net_rr"] >= MIN_NET_RR
