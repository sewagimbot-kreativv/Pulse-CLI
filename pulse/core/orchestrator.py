"""
Pulse Core Global Orchestrator
Market Intelligence Without The Noise

Mengintegrasikan berbagai engine analitis (Technical, Bandarmology, Dow Phase, Trading Plan,
serta Kalman-ATR Dynamic Corridor) ke dalam satu pipeline orkestrasi global yang cepat,
bebas noise, hemat network I/O, dan terpadu.

DOKTRIN ARSITEKTUR: "Calculate Once, Consume Everywhere" (Single Source of Truth)
- Fetch network (Stock info & Historical DataFrame) dieksekusi tepat 1x.
- Indikator Teknikal & Kalman-ATR dihitung tepat 1x di level Orchestrator.
- Objek hasil kalkulasi dibagikan ke seluruh modul downstream (DowPhaseScreener, TradingPlanGenerator).
"""

import asyncio
from typing import Any

from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.core.analysis.dow.screener import DowPhaseScreener
from pulse.core.trading_plan import TradingPlanGenerator
from pulse.core.analysis.kalman import calculate_kalman_atr_corridor
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class PulseCoreOrchestrator:
    """
    Central Backend Orchestrator for unified market intelligence.
    Menerapkan doktrin Single Source of Truth & Zero Redundant Compute.
    """

    def __init__(self):
        self.fetcher = YFinanceFetcher()
        self.tech_analyzer = TechnicalAnalyzer()
        self.dow_screener = DowPhaseScreener()
        self.plan_generator = TradingPlanGenerator()

    async def get_orchestrated_ticker_state(
        self, ticker: str, period: str = "6mo"
    ) -> dict[str, Any]:
        """
        Orkestrasi terpadu saham, teknikal, Kalman-ATR corridor, dow phase, dan trading plan
        dalam satu payload ramping tanpa noise (Calculate Once, Consume Everywhere).
        """
        ticker = ticker.upper().strip()

        # =========================================================================
        # 1. FETCH ONCE: Ambil Stock Info dan Historical DataFrame OHLCV (1x I/O)
        # =========================================================================
        stock = await self.fetcher.fetch_stock(ticker)
        if not stock:
            return {"success": False, "error": f"Saham {ticker} tidak ditemukan"}

        df = self.fetcher.get_history_df(ticker, period=period)
        if df is None or df.empty:
            return {"success": False, "error": f"Data historis untuk {ticker} tidak tersedia"}

        # =========================================================================
        # 2. CALCULATE ONCE: Technical Indicators & Kalman-ATR Dynamic Corridor
        # =========================================================================
        # Hitung Technical Indicators menggunakan DataFrame yang sudah diambil
        technical = await self.tech_analyzer.analyze(ticker, df=df)
        atr_val = technical.atr_14 if technical else None

        # Hitung Kalman-ATR Corridor & Early Warning Churning / Climax
        kalman_atr = calculate_kalman_atr_corridor(df, atr_val=atr_val, multiplier=2.0)

        # =========================================================================
        # 3. CONSUME EVERYWHERE: Downstream Dow Phase & Trading Plan
        #    (Menggunakan data yang sudah di-fetch & dihitung tanpa duplikasi)
        # =========================================================================
        # Analisis Dow Phase dengan injeksi pre-calculated stock, tech, dan df
        dow_res = None
        try:
            dow_res = await self.dow_screener.analyze_ticker(
                ticker, stock=stock, tech=technical, df=df
            )
        except Exception as e:
            log.warning(f"Dow phase error in orchestrator: {e}")

        # Ambil anchor modal bandar jika tersedia dari dow_res
        bandar_avg = dow_res.bandar_avg if dow_res else None

        # Analisis Trading Plan dengan injeksi pre-calculated objects & Kalman-ATR
        plan = None
        try:
            plan = await self.plan_generator.generate(
                ticker,
                stock=stock,
                technical=technical,
                bandar_avg_cost=bandar_avg,
                kalman_atr=kalman_atr,
            )
        except Exception as e:
            log.warning(f"Trading plan error in orchestrator: {e}")

        # =========================================================================
        # 4. BUILD UNIFIED ZERO-NOISE PAYLOAD
        # =========================================================================
        result: dict[str, Any] = {
            "success": True,
            "ticker": ticker,
            "name": stock.name or ticker,
            "price": stock.current_price,
            "change": stock.change,
            "change_pct": stock.change_percent,
            "volume": stock.volume,
            "market_cap": stock.market_cap,
        }

        # Kalman-ATR Dynamic Corridor & Intraday Warning / Double Extremity
        if kalman_atr:
            result["kalman_atr"] = kalman_atr
            # Angkat flag double extreme / churning / climax ke root warning secara dinamis
            if kalman_atr.get("double_extreme_oversold"):
                result["reversal_opportunity"] = kalman_atr.get("double_extreme_oversold_reason")
            if kalman_atr.get("double_extreme_overbought"):
                result["warning"] = kalman_atr.get("double_extreme_overbought_reason")
            elif kalman_atr.get("churning_warning"):
                result["warning"] = kalman_atr.get("churning_reason")
            elif kalman_atr.get("climax_oversold_warning"):
                result["climax_note"] = kalman_atr.get("climax_reason")

        # Dow Phase Summary
        if dow_res:
            result["dow"] = {
                "phase": dow_res.phase.value if hasattr(dow_res.phase, "value") else str(dow_res.phase),
                "grade": dow_res.grade.value if hasattr(dow_res.grade, "value") else str(dow_res.grade),
                "confidence": dow_res.confidence,
                "streak": dow_res.streak,
                "bandar_avg": dow_res.bandar_avg,
                "cr3": dow_res.cr3,
                "smart_money_net": dow_res.smart_money_net,
                "retail_net": dow_res.retail_net,
                "foreign_net": dow_res.foreign_net,
            }

        # Healthy Pullback Unified Intelligence (Calculate Once, Consume Everywhere)
        if technical:
            result["pullback"] = {
                "is_healthy": technical.is_healthy_pullback,
                "confirmed_new_high": technical.pullback_new_high_confirmed,
                "confidence": technical.pullback_confidence,
                "tier": technical.pullback_tier,
                "divergence": technical.pullback_divergence,
                "pattern": technical.pullback_pattern,
                "condition": technical.pullback_condition,
            }

        # Trading Plan & Tactical Exit
        if plan:
            tq_val = plan.trade_quality.value.upper() if hasattr(plan.trade_quality, "value") else str(plan.trade_quality).upper()
            result["plan"] = {
                "trade_quality": tq_val,
                "confidence": plan.confidence,
                "entry_price": plan.entry_price,
                "tp1": plan.tp1,
                "tp1_pct": plan.tp1_percent,
                "tp2": plan.tp2,
                "tp2_pct": plan.tp2_percent,
                "stop_loss": plan.stop_loss,
                "stop_loss_pct": plan.stop_loss_percent,
                "rr_ratio": plan.rr_ratio_tp1,
                "entry_note": getattr(plan, "entry_note", None),
            }
            if plan.exit_tactical:
                result["plan"]["exit_tactical"] = plan.exit_tactical

        return result
