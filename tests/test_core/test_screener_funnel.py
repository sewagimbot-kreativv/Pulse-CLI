"""Tes geometri eksekusi Screener Funnel (invariant tick-valid & R:R per gaya)."""

import pytest

from pulse.core.screener_funnel import GAYA_SKALPING, MIN_RR, ScreenerFunnel


@pytest.fixture()
def funnel():
    # build_execution_plan tidak menyentuh I/O -> aman dibuat tanpa __init__.
    return ScreenerFunnel.__new__(ScreenerFunnel)


def test_gaya_profiles_define_evidence_based_rr():
    """Setiap gaya punya min_rr, sl_pct, dan label riset (net_edge)."""
    for gaya in ("intraday", "btst", "swing"):
        conf = GAYA_SKALPING[gaya]
        assert conf["min_rr"] > 0
        assert 0 < conf["sl_pct"] <= 5
        assert conf["net_edge"], f"{gaya} harus menyatakan status edge terukur"
    # Riset: R:R < 2.0 tidak pernah net-positif -> default global 2.0.
    assert MIN_RR == 2.0
    assert GAYA_SKALPING["swing"]["min_rr"] == 2.0


@pytest.mark.parametrize("gaya", ["intraday", "btst", "swing"])
def test_execution_plan_tick_valid_and_sl_below_entry(funnel, gaya):
    plan = funnel.build_execution_plan({"price": 1500, "atr": 40, "vwap": 1450}, gaya=gaya)
    assert plan["valid"] is True, plan.get("invalid_reason")
    assert plan["cut_loss"] < plan["entry"] < plan["target"]
    assert plan["rr_ratio"] >= plan["min_rr"] - 0.05
    assert plan["rr_ok"] is True
    # SL minimal 3 tick di bawah entry (bug lama: SL menempel/lebih tinggi dari pasar).
    tick = max(1.0, plan["entry"] * 0.0001) if plan["entry"] < 200 else 1.0
    assert plan["entry"] - plan["cut_loss"] >= 3 * tick


def test_swing_profile_uses_asymmetric_target(funnel):
    plan = funnel.build_execution_plan({"price": 1500, "atr": 40, "vwap": 1450}, gaya="swing")
    assert plan["hold_days"] == 10
    assert plan["tp_pct"] >= 8.0          # target absolut 8%
    assert plan["rr_ratio"] >= 2.0


def test_execution_plan_rejects_invalid_price(funnel):
    plan = funnel.build_execution_plan({"price": 0}, gaya="swing")
    assert plan["valid"] is False
    assert plan["invalid_reason"]
    assert "net_edge" in plan


def test_smc_scoring_only_when_evaluated(funnel):
    """Gate yang tidak bisa dinilai (data kurang/error) TIDAK boleh memberi penalti."""
    import copy

    base = {
        "ticker": "X", "name": "X", "price": 1000, "change_pct": 1.0,
        "rel_vol": 1.0, "vote_count": 2, "votes": ["a", "b"],
        "orch": {"verified": True, "quality": "GOOD", "rr_ratio": 2.0,
                 "dow_phase": "MARKUP", "net_smart_money": 0, "rsi": 55,
                 "atr": 10, "vwap": 990},
        "sapta": {"status": "SIAP", "total_score": 50},
    }
    unavail = funnel.grade({**copy.deepcopy(base),
                            "smc": {"enabled": True, "evaluated": False,
                                    "pass": False, "reason": "Data kurang"}})
    failed = funnel.grade({**copy.deepcopy(base),
                           "smc": {"enabled": True, "evaluated": True,
                                   "pass": False, "reason": "Harga belum retest zona"}})
    passed = funnel.grade({**copy.deepcopy(base),
                           "smc": {"enabled": True, "evaluated": True, "pass": True,
                                   "zone": "OB+FVG 990-1000", "net_rr": 1.8}})

    assert unavail["signal_score"] >= failed["signal_score"]
    assert passed["signal_score"] > failed["signal_score"]
    assert unavail["smc_evaluated"] is False
    assert failed["smc_reason"] == "Harga belum retest zona"


def test_expected_net_mengikuti_flow_score_dan_rs_z(funnel):
    """Run 5: p_hit digeser konfirmasi volume & relative strength."""
    base = {
        "ticker": "X", "name": "X", "price": 1000, "change_pct": 1.0,
        "rel_vol": 1.0, "vote_count": 2, "votes": ["a", "b"],
        "orch": {
            "verified": True, "quality": "GOOD", "rr_ratio": 2.0,
            "dow_phase": "MARKUP", "net_smart_money": 0, "rsi": 55,
            "atr": 10, "vwap": 990,
        },
        "sapta": {"status": "SIAP", "final_score": 50},
    }
    weak = funnel.grade(
        {**base, "orch": {**base["orch"], "flow_score": -1.0, "rs_z": -2.0}},
        gaya="swing",
    )
    strong = funnel.grade(
        {**base, "orch": {**base["orch"], "flow_score": 1.0, "rs_z": 2.0}},
        gaya="swing",
    )
    assert strong["p_hit"] > weak["p_hit"]
    assert strong["expected_net"] > weak["expected_net"]


def test_rsi_tinggi_tidak_lagi_menjadi_penalti(funnel):
    """RSI tinggi SAJA = INFO, bukan penalti/veto (kontrak 2026-11-30)."""
    import copy

    base = {
        "ticker": "X", "name": "X", "price": 1000, "change_pct": 1.0,
        "rel_vol": 1.0, "vote_count": 2, "votes": ["a", "b"],
        "orch": {"verified": True, "quality": "GOOD", "rr_ratio": 2.0,
                 "dow_phase": "MARKUP", "net_smart_money": 0, "rsi": 55,
                 "atr": 10, "vwap": 990},
        "sapta": {"status": "SIAP", "final_score": 50},
    }
    normal = funnel.grade(copy.deepcopy(base), gaya="swing")
    high = funnel.grade(
        {**copy.deepcopy(base),
         "orch": {**base["orch"], "rsi": 75,
                  "rsi_high_warning": "INFO RSI: RSI(14) 75.0 sudah tinggi."}},
        gaya="swing",
    )
    assert high["signal_score"] == normal["signal_score"]
    assert high["rsi_high_warning"] is not None
    assert high["rejection_penalized"] is False


def test_select_verify_pool_memberi_kuota_reversal(funnel):
    """Leader reversal (scalper/flow_bullish) tetap diverifikasi walau 1 vote."""
    union = [
        {"ticker": f"OLD{i}", "votes": ["pullback", "whale", "sleeper"]}
        for i in range(10)
    ] + [
        {"ticker": "NEW1", "votes": ["scalper"]},
        {"ticker": "NEW2", "votes": ["flow_bullish"]},
    ]
    pool = funnel._select_verify_pool(union)
    tickers = [c["ticker"] for c in pool]
    assert len(pool) == 10
    assert "NEW1" in tickers
    assert "NEW2" in tickers
