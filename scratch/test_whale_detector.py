"""Test script to thoroughly verify WhaleDetector, Symmetric Crossing, Short-Trading Trap, and scanning pipeline."""

import asyncio
from datetime import datetime
from pulse.core.models import BrokerSummary, BrokerTransaction, BrokerType, BandarDetector, AccDistType
from pulse.core.analysis.bandarmology.whale import WhaleDetector, WhaleStatus, WhalePersona
from pulse.core.analysis.bandarmology.patterns import PatternDetector
from pulse.core.analysis.bandarmology.engine import BandarmologyEngine


def test_whale_detector_unit():
    print("\n--- TEST 1: Mega Whale Accumulation ---")
    detector = WhaleDetector()

    # Scenario 1: Mega Whale (AK & BK buying heavily, 30 sellers vs 5 buyers)
    summary_whale = BrokerSummary(
        ticker="BBCA",
        date=datetime.now(),
        top_buyers=[
            BrokerTransaction(broker_code="AK", buy_lot=150000, buy_value=150_000_000_000, buy_avg_price=10000, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="BK", buy_lot=100000, buy_value=100_000_000_000, buy_avg_price=10000, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="CC", buy_lot=30000, buy_value=30_000_000_000, buy_avg_price=10000, broker_type=BrokerType.LOKAL),
        ],
        top_sellers=[
            BrokerTransaction(broker_code="YP", sell_lot=50000, sell_value=50_000_000_000, sell_avg_price=10000, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="PD", sell_lot=40000, sell_value=40_000_000_000, sell_avg_price=10000, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="XC", sell_lot=30000, sell_value=30_000_000_000, sell_avg_price=10000, broker_type=BrokerType.LOKAL),
        ],
        bandar=BandarDetector(
            total_buyer=8,
            total_seller=36,
            broker_accdist=AccDistType.ACCUMULATION,
        ),
        total_buy_value=280_000_000_000,
        total_sell_value=120_000_000_000,
    )

    act1 = detector.analyze([summary_whale], current_price=10050, market_cap=1200_000_000_000_000)
    print(f"Status: {act1.status.value}")
    print(f"Score: {act1.score}/100")
    print(f"Persona: {act1.persona.value}")
    print(f"Whale Brokers: {act1.whale_brokers}")
    print(f"Absorption: {act1.absorption_label}")
    print(f"Whale Avg: Rp {act1.whale_avg_cost:,.0f} (diff: {act1.price_vs_whale_pct:+.1f}%)")
    assert act1.status in [WhaleStatus.MEGA_WHALE_ACCUMULATION, WhaleStatus.AKUMULASI_SENYAP, WhaleStatus.BALIK_ARAH_NYATA]
    assert act1.persona == WhalePersona.FOREIGN_MEGA_WHALE
    assert "AK" in act1.whale_brokers

    print("\n--- TEST 2: Inter-Whale Symmetric Crossing (Pindah Kantong) ---")
    # Scenario 2: Broker CC buys 50,000 lot, Broker AK sells 49,800 lot (0.4% delta)
    summary_crossing = BrokerSummary(
        ticker="DEWA",
        date=datetime.now(),
        top_buyers=[
            BrokerTransaction(broker_code="CC", buy_lot=50000, buy_value=5_000_000_000, buy_avg_price=100, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="PD", buy_lot=2000, buy_value=200_000_000, buy_avg_price=100, broker_type=BrokerType.LOKAL),
        ],
        top_sellers=[
            BrokerTransaction(broker_code="AK", sell_lot=49800, sell_value=4_980_000_000, sell_avg_price=100, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="YP", sell_lot=3000, sell_value=300_000_000, sell_avg_price=100, broker_type=BrokerType.LOKAL),
        ],
        bandar=BandarDetector(total_buyer=10, total_seller=12),
        total_buy_value=5_200_000_000,
        total_sell_value=5_280_000_000,
    )

    act2 = detector.analyze([summary_crossing], current_price=100, market_cap=5_000_000_000_000)
    print(f"Status: {act2.status.value}")
    print(f"Symmetric Crossing Detected: {act2.symmetric_crossing_detected}")
    print(f"Crossing Details: {act2.symmetric_crossing_details}")
    assert act2.symmetric_crossing_detected is True
    assert act2.status == WhaleStatus.SYMMETRIC_CROSSING

    print("\n--- TEST 3: Short-Trading Trap (XC & MG Domination) ---")
    # Scenario 3: XC and MG dominate buy side (> 40%)
    summary_short_trap = BrokerSummary(
        ticker="GOTO",
        date=datetime.now(),
        top_buyers=[
            BrokerTransaction(broker_code="XC", buy_lot=200000, buy_value=12_000_000_000, buy_avg_price=60, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="MG", buy_lot=150000, buy_value=9_000_000_000, buy_avg_price=60, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="YP", buy_lot=50000, buy_value=3_000_000_000, buy_avg_price=60, broker_type=BrokerType.LOKAL),
        ],
        top_sellers=[
            BrokerTransaction(broker_code="BK", sell_lot=300000, sell_value=18_000_000_000, sell_avg_price=60, broker_type=BrokerType.ASING),
        ],
        bandar=BandarDetector(total_buyer=15, total_seller=10),
        total_buy_value=24_000_000_000,
        total_sell_value=18_000_000_000,
    )

    act3 = detector.analyze([summary_short_trap], current_price=60, market_cap=70_000_000_000_000)
    print(f"Status: {act3.status.value}")
    print(f"Short Trading Risk: {act3.short_trading_risk}")
    print(f"Short AB Share: {act3.short_ab_share_pct:.1f}%")
    print(f"Warning: {act3.short_trading_warning}")
    assert act3.short_trading_risk is True
    assert act3.status == WhaleStatus.SHORT_TRADING_TRAP

    print("\n--- TEST 4: PatternDetector Integration ---")
    pat_detector = PatternDetector()
    alerts = pat_detector.detect_all_patterns([summary_crossing], None)
    alert_names = [a.pattern.value for a in alerts]
    print(f"Detected patterns for crossing: {alert_names}")
    assert any("Crossing" in p for p in alert_names)

    alerts_trap = pat_detector.detect_all_patterns([summary_short_trap], None)
    alert_trap_names = [a.pattern.value for a in alerts_trap]
    print(f"Detected patterns for short trap: {alert_trap_names}")
    assert "Short Trading Trap" in alert_trap_names

    print("\n--- TEST 5: Dominant Institutional Absorption (BRMS Case: AK +27.3B, XC +4.8B, MG +4.8B) ---")
    summary_brms = BrokerSummary(
        ticker="BRMS",
        date=datetime.now(),
        top_buyers=[
            BrokerTransaction(broker_code="AK", buy_lot=374093, buy_value=27_284_314_500, buy_avg_price=730, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="XC", buy_lot=66438, buy_value=4_850_000_000, buy_avg_price=730, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="MG", buy_lot=66301, buy_value=4_840_000_000, buy_avg_price=730, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="CP", buy_lot=41232, buy_value=3_010_000_000, buy_avg_price=730, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="KK", buy_lot=36301, buy_value=2_650_000_000, buy_avg_price=730, broker_type=BrokerType.LOKAL),
        ],
        top_sellers=[
            BrokerTransaction(broker_code="TP", sell_lot=148904, sell_value=10_870_000_000, sell_avg_price=730, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="YU", sell_lot=143698, sell_value=10_490_000_000, sell_avg_price=730, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="ZP", sell_lot=110273, sell_value=8_050_000_000, sell_avg_price=730, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="SQ", sell_lot=86712, sell_value=6_330_000_000, sell_avg_price=730, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="CC", sell_lot=79589, sell_value=5_810_000_000, sell_avg_price=730, broker_type=BrokerType.LOKAL),
        ],
        bandar=BandarDetector(total_buyer=29, total_seller=45),
        total_buy_value=42_634_314_500,
        total_sell_value=41_550_000_000,
    )

    act5 = detector.analyze([summary_brms], current_price=730, market_cap=20_000_000_000_000)
    print(f"Status: {act5.status.value}")
    print(f"Score: {act5.score}")
    print(f"Persona: {act5.persona.value}")
    print(f"Short Trading Risk: {act5.short_trading_risk}")
    print(f"Short Warning: {act5.short_trading_warning}")
    # MUST NOT VETO!
    assert act5.short_trading_risk is False, "AK dominant volume must prevent short_trading_risk veto!"
    assert act5.persona == WhalePersona.FOREIGN_MEGA_WHALE
    assert act5.score >= 80
    assert "AK" in act5.whale_brokers
    assert act5.short_trading_warning is not None, "Advisory warning must be provided!"

    # Also PatternDetector must not alert as trap
    alerts_brms = pat_detector.detect_all_patterns([summary_brms], None)
    alert_brms_names = [a.pattern.value for a in alerts_brms]
    print(f"Patterns detected for BRMS: {alert_brms_names}")
    assert "Short Trading Trap" not in alert_brms_names, "PatternDetector must not flag trap when AK dominates!"

    print("\n✅ ALL 5 UNIT TESTS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    test_whale_detector_unit()
