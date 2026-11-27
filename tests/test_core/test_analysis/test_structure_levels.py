"""Regresi zona entry: konfluensi struktur, bukan entry di last price."""

import asyncio
from types import SimpleNamespace

from pulse.core.analysis.scalper_radar import idx_tick_size
from pulse.core.analysis.structure_levels import select_entry_zone
from pulse.core.models import SignalType, TrendType
from pulse.core.trading_plan import TradingPlanGenerator


def _mtf(stretch=1.0):
    return {
        "available": True, "style": "intraday",
        "decision": {"tf_operational": "15m"},
        "states": {"15m": {
            "available": True, "swing_lows": [980.0],
            "lower_band": 985.0, "estimate": 990.0, "upper_band": 1010.0,
            "zones": [{"kind": "OB+FVG", "low": 978.0, "high": 985.0, "mid": 981.5}],
            "swing_high": 1050.0, "swing_low": 970.0, "stretch_pct": stretch,
        }},
    }


def _technical():
    return SimpleNamespace(
        sma_20=980.0, vwap=985.0, support_1=975.0, support_2=950.0,
        resistance_1=1020.0, resistance_2=1040.0,
        fib_382=1005.0, fib_500=995.0, fib_618=980.0, fib_786=965.0,
        fib_100=940.0, fib_127=930.0, fib_161=920.0,
        sma_50=950.0, sma_200=900.0, ema_9=995.0, ema_21=988.0,
        rsi_14=55.0, macd=5.0, macd_signal=3.0, macd_histogram=2.0,
        stoch_k=55.0, stoch_d=52.0, atr_14=15.0, volume_ratio=1.2,
        cmf_20=0.05, cmf_signal="Netral", prev_higher_low=970.0,
        kalman_estimate=990.0, kalman_velocity=1.0, kalman_sl=975.0,
        kalman_lower_band=980.0, kalman_upper_band=1010.0,
        kalman_in_corridor=True, trend=TrendType.BULLISH,
        signal=SignalType.BUY, confluence_veto="NONE", negative_factors=[],
        is_pullback_confirmed=True, is_heavy_dump=False,
        is_healthy_pullback=True, pullback_condition="Pantulan valid",
        pullback_tier="TIER 2 (MEDIUM)", pullback_pattern=None,
        pullback_new_high_confirmed=True, pullback_confidence=70,
    )


def test_zona_konfluensi_tidak_buka_di_last_price():
    zone = select_entry_zone(_mtf(), _technical(), 1000.0, style="intraday")
    assert zone["valid"] is True
    assert zone["entry"] < 1000.0
    assert zone["sl"] < zone["entry"]
    assert zone["entry"] - zone["sl"] >= 3 * idx_tick_size(zone["entry"])
    assert len(zone["families"]) >= 2
    assert set(zone["families"]) >= {"swing", "kalman", "smc"}


def test_peak_guard_memaksa_limit_dan_retest():
    zone = select_entry_zone(
        _mtf(stretch=6.0), _technical(), 1000.0, style="intraday",
        kalman_atr={"churning_warning": True},
    )
    assert zone["valid"] is True
    assert zone["peak_guard"] is True
    assert "tunggu retest" in zone["note"]
    assert zone["entry"] < 1000.0


def test_konfluensi_satu_keluarga_ditolak():
    mtf = _mtf()
    mtf["states"]["15m"].update({
        "swing_lows": [], "zones": [], "estimate": None,
        "swing_high": None, "swing_low": None,
    })
    zone = select_entry_zone(mtf, None, 1000.0, style="intraday")
    assert zone["valid"] is False


def test_trading_plan_memakai_zona_mtf():
    async def run():
        return await TradingPlanGenerator().generate(
            "TEST", stock=SimpleNamespace(current_price=1000.0),
            technical=_technical(), bandar_avg_cost=0.0,
            mtf_context=_mtf(),
        )
    plan = asyncio.run(run())
    assert plan is not None
    assert plan.entry_price < 1000.0
    assert plan.stop_loss < plan.entry_price
    assert plan.plan_basis == "mtf_confluence"
    assert plan.entry_zone_low is not None and plan.entry_zone_high is not None


def test_mode_advisory_level_headline_tetap_teknikal():
    """Kebijakan FIOS Deepdive: MTF hanya info, ENTRY/SL/TP dari teknikal."""
    async def run():
        return await TradingPlanGenerator().generate(
            "TEST", stock=SimpleNamespace(current_price=1000.0),
            technical=_technical(), bandar_avg_cost=0.0,
            mtf_context=_mtf(), confluence_mode="advisory",
        )
    plan = asyncio.run(run())
    assert plan is not None
    assert plan.plan_basis == "technical"
    assert plan.stop_loss_method != "mtf_confluence"
    assert plan.entry_zone_low is not None and plan.entry_zone_high is not None
    assert plan.confluence is not None
    assert plan.confluence["basis"] == "mtf_confluence"
    assert plan.confluence["entry"] < plan.entry_price


def test_mode_advisory_smc_tidak_menimpa_level():
    smc_context = {
        "valid": True, "entry": 990.0, "sl": 985.0, "tp": 1010.0,
        "zone": "OB+FVG", "retesting": False, "bos_level": 1015.0,
        "net_rr": 1.5, "trend": "bullish",
    }
    plan = asyncio.run(
        TradingPlanGenerator().generate(
            "TEST", stock=SimpleNamespace(current_price=1000.0),
            technical=_technical(), bandar_avg_cost=0.0,
            mtf_context=_mtf(), smc_context=smc_context,
            confluence_mode="advisory",
        )
    )
    assert plan is not None
    assert plan.plan_basis == "technical"
    assert plan.entry_price != 990.0
    assert plan.stop_loss != 985.0
    assert plan.net_rr is None
    assert plan.confluence["basis"] == "smc_ob_fvg"
    assert plan.confluence["net_rr"] == 1.5


def test_zona_diclamp_di_bawah_harga_pasar():
    mtf = _mtf()
    # OB+FVG mentok di atas harga: jangan sampai entry "pullback" di last price.
    mtf["states"]["15m"]["zones"] = [
        {"kind": "OB+FVG", "low": 990.0, "high": 1010.0, "mid": 1000.0}
    ]
    zone = select_entry_zone(mtf, _technical(), 1000.0, style="intraday")
    assert zone["valid"] is True
    assert zone["high"] <= 995.0  # tick 5, maksimal entry 995
    assert zone["entry"] < 1000.0


def test_peak_guard_memaksa_entry_limit():
    plan = asyncio.run(
        TradingPlanGenerator().generate(
            "TEST",
            stock=SimpleNamespace(current_price=1000.0),
            technical=_technical(),
            bandar_avg_cost=0.0,
            mtf_context=_mtf(stretch=6.0),
        )
    )
    assert plan is not None
    assert plan.entry_type == "limit"
    assert "MENUNGGU RETEST" in (plan.pullback_status or "")


def test_smc_override_menghapus_status_mtf():
    smc_context = {
        "valid": True,
        "entry": 990.0,
        "sl": 985.0,
        "tp": 1010.0,
        "zone": "OB+FVG",
        "retesting": False,
        "bos_level": 1015.0,
        "net_rr": 1.5,
        "trend": "bullish",
    }
    plan = asyncio.run(
        TradingPlanGenerator().generate(
            "TEST",
            stock=SimpleNamespace(current_price=1000.0),
            technical=_technical(),
            bandar_avg_cost=0.0,
            mtf_context=_mtf(),
            smc_context=smc_context,
        )
    )
    assert plan is not None
    assert plan.plan_basis == "smc_ob_fvg"
    assert plan.pullback_status == "KONFLUENSI SMC"
    assert plan.entry_zone_low is None and plan.entry_zone_high is None

