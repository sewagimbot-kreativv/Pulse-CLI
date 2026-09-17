"""Test script to verify BandarmologyEngine integration with WhaleDetector and fast concurrency."""

import asyncio
from datetime import datetime
from pulse.core.models import BrokerSummary, BrokerTransaction, BrokerType, BandarDetector, AccDistType
from pulse.core.analysis.bandarmology.engine import BandarmologyEngine


def test_engine_whale_integration():
    print("\n--- TEST: BandarmologyEngine formatting with WhaleDetector ---")
    engine = BandarmologyEngine()

    summary = BrokerSummary(
        ticker="BBCA",
        date=datetime.now(),
        top_buyers=[
            BrokerTransaction(broker_code="AK", buy_lot=200000, buy_value=200_000_000_000, buy_avg_price=10100, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="BK", buy_lot=120000, buy_value=120_000_000_000, buy_avg_price=10120, broker_type=BrokerType.ASING),
            BrokerTransaction(broker_code="ZP", buy_lot=50000, buy_value=50_000_000_000, buy_avg_price=10150, broker_type=BrokerType.ASING),
        ],
        top_sellers=[
            BrokerTransaction(broker_code="YP", sell_lot=60000, sell_value=60_000_000_000, sell_avg_price=10100, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="PD", sell_lot=40000, sell_value=40_000_000_000, sell_avg_price=10100, broker_type=BrokerType.LOKAL),
            BrokerTransaction(broker_code="XC", sell_lot=35000, sell_value=35_000_000_000, sell_avg_price=10100, broker_type=BrokerType.LOKAL),
        ],
        bandar=BandarDetector(
            total_buyer=10,
            total_seller=45,
            broker_accdist=AccDistType.ACCUMULATION,
        ),
        total_buy_value=370_000_000_000,
        total_sell_value=135_000_000_000,
    )

    whale_res = engine.whale_detector.analyze([summary], current_price=10200, market_cap=1200_000_000_000_000)

    from pulse.core.analysis.bandarmology.models import BandarmologyResult, AccumulationPhase
    from pulse.core.models import SignalType

    res = BandarmologyResult(
        ticker="BBCA",
        period_days=10,
        markup_readiness_score=85,
        flow_momentum_score=82,
        accumulation_phase=AccumulationPhase.LATE_ACCUMULATION,
        signal=SignalType.STRONG_BUY,
        bandar_avg=10120,
        price_diff_pct=0.8,
        foreign_net_total=250_000_000_000,
        smart_money_net_total=320_000_000_000,
        retail_net_total=-135_000_000_000,
        accumulation_streak=4,
        whale=whale_res,
        raw_summaries=[summary],
    )

    # Format single stock report
    report_txt = engine.format_report(res)
    print("=== FORMATTED REPORT SNIPPET ===")
    print(report_txt[:800])
    assert "WHALE DETECTOR" in report_txt
    assert "Whale Status" in report_txt
    assert "Whale Persona" in report_txt
    assert "Foreign Mega Whale" in report_txt

    # Format scan results table
    table_txt = engine.format_scan_results([res], title="Whale Detector Scan: LQ45 (1 found)")
    print("\n=== FORMATTED SCAN RESULTS ===")
    print(table_txt)
    assert "Whale Status" in table_txt
    assert "BBCA" in table_txt

    print("\n✅ ENGINE WHALE INTEGRATION TEST PASSED!")


if __name__ == "__main__":
    test_engine_whale_integration()
