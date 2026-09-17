"""
Screener Composer Engine - FIOS Engine (v2)

Mesin penyaring modular cerdas yang menggabungkan:
1. SAPTA Engine (VSA, Absorption, Squeeze, Compression, Anti-Distribution)
2. Live Market Universe Scanner (Trending Stockbit, Anomali Value/Freq, Gems, LQ45)
3. Technical & Money Flow Filters (CMF, RSI, SMA, Volume Ratio, PE Ratio)
"""

import asyncio
from dataclasses import dataclass
from enum import Enum
from typing import List, Dict, Any, Optional

from pulse.core.sapta import SaptaEngine, SaptaStatus
from pulse.core.sapta.models import ConfidenceLevel
from pulse.core.screener import StockScreener, StockUniverse, ScreenResult
from pulse.core.data.market_scanner import MarketUniverseScanner
from pulse.utils.logger import get_logger

log = get_logger(__name__)


# ─────────────────────────────────────────────────────────────
# ENUM & MODEL DEFINITIONS
# ─────────────────────────────────────────────────────────────

class UniverseType(str, Enum):
    ALL = "ALL"
    LQ45 = "LQ45"
    IDX80 = "IDX80"
    POPULAR = "POPULAR"
    TRENDING = "TRENDING"
    ANOMALI_VAL = "ANOMALI_VAL"
    ANOMALI_FREQ = "ANOMALI_FREQ"
    GEMS = "GEMS"


class AbsorptionFilter(str, Enum):
    ANY = "Any"
    STRONG = "Strong"
    MODERATE = "Moderate"


class CompressionFilter(str, Enum):
    ANY = "Any"
    HIGH = "High"
    MEDIUM = "Medium"


class SqueezeFilter(str, Enum):
    ANY = "Any"
    YES = "Yes"
    NO = "No"


class AntiDistFilter(str, Enum):
    PASS = "Pass"
    FAIL = "Fail"
    ANY = "Any"


class MoneyFlowFilter(str, Enum):
    ANY = "Any"
    POSITIVE = "Positive (CMF > 0)"
    STRONG_INFLOW = "Strong Inflow (CMF > 0.15)"


class LiquidityTierFilter(str, Enum):
    ALL = "All"
    BIG_CAP = "Big-Cap (>= 15T)"
    MID_CAP = "Mid-Cap (2T - 15T)"
    SMALL_CAP = "Small-Cap (< 2T)"


class RankByOption(str, Enum):
    SETUP_SCORE = "Setup Score"
    VOLUME = "Volume"
    RSI = "RSI"
    CMF = "CMF"
    MARKET_CAP = "Market Cap"


@dataclass
class ScreenerComposerQuery:
    universe: UniverseType = UniverseType.TRENDING
    style: Optional[SaptaStatus] = SaptaStatus.PRE_MARKUP
    trend: str = "Bullish"
    absorption: AbsorptionFilter = AbsorptionFilter.STRONG
    compression: CompressionFilter = CompressionFilter.HIGH
    bb_squeeze: SqueezeFilter = SqueezeFilter.YES
    anti_distribution: AntiDistFilter = AntiDistFilter.PASS
    money_flow: MoneyFlowFilter = MoneyFlowFilter.ANY
    liquidity_tier: LiquidityTierFilter = LiquidityTierFilter.ALL
    max_pe: Optional[float] = 25.0
    min_rsi: Optional[float] = None
    max_rsi: Optional[float] = 70.0
    rank_by: RankByOption = RankByOption.SETUP_SCORE
    limit: int = 20


@dataclass
class ScreenerComposerResult:
    ticker: str
    price: float
    score: float
    setup: str
    risk: str
    liquidity_tier: str
    cmf: Optional[float] = None
    rsi: Optional[float] = None
    volume_ratio: float = 1.0
    pe_ratio: Optional[float] = None
    breakout_price: Optional[float] = None
    support_price: Optional[float] = None
    reason: str = ""


# ─────────────────────────────────────────────────────────────
# COMPOSER ENGINE
# ─────────────────────────────────────────────────────────────

class ScreenerComposer:
    def __init__(self):
        self.sapta_engine = SaptaEngine(auto_load_model=True)
        self.market_scanner = MarketUniverseScanner()

    async def _resolve_tickers(self, universe: UniverseType) -> List[str]:
        """Menyelesaikan daftar ticker dari static universe atau live market scanner."""
        if universe == UniverseType.TRENDING:
            return await self.market_scanner.fetch_trending_stocks(limit=40)
        elif universe == UniverseType.ANOMALI_VAL:
            return await self.market_scanner.fetch_anomaly_value(limit=40)
        elif universe == UniverseType.ANOMALI_FREQ:
            return await self.market_scanner.fetch_anomaly_frequency_volume(limit=40)
        elif universe == UniverseType.GEMS:
            return await self.market_scanner.fetch_hidden_gems_universe(limit=40)
        elif universe == UniverseType.LQ45:
            return StockScreener(universe_type=StockUniverse.LQ45).universe
        elif universe == UniverseType.IDX80:
            return StockScreener(universe_type=StockUniverse.IDX80).universe
        elif universe == UniverseType.POPULAR:
            return StockScreener(universe_type=StockUniverse.POPULAR).universe
        return StockScreener(universe_type=StockUniverse.ALL).universe

    @staticmethod
    def _determine_liquidity_tier(market_cap: Optional[float], price: float, volume: float) -> str:
        mcap = market_cap or (price * volume * 100)
        if mcap >= 15e12:
            return "[Big-Cap]"
        elif mcap >= 2e12:
            return "[Mid-Cap]"
        return "[Small-Cap]"

    @staticmethod
    def _determine_risk_level(score: float, confidence: Optional[ConfidenceLevel] = None) -> str:
        if score >= 85 and confidence == ConfidenceLevel.HIGH:
            return "Low"
        elif score >= 65:
            return "Medium"
        return "High"

    async def execute(self, query: ScreenerComposerQuery) -> List[ScreenerComposerResult]:
        """Menjalankan filter komposer multi-dimensi."""
        tickers = await self._resolve_tickers(query.universe)
        log.info(f"Screener Composer scanning {len(tickers)} tickers for universe {query.universe.value}...")

        stock_screener = StockScreener(universe_type=StockUniverse.POPULAR)
        filtered_results: List[ScreenerComposerResult] = []

        # Batch fetch via asyncio gather untuk kecepatan tinggi
        tasks = []
        for ticker in tickers[:query.limit * 2]:
            sapta_task = self.sapta_engine.analyze(ticker)
            screen_task = stock_screener._fetch_stock_data(ticker)
            tasks.append((ticker, asyncio.gather(sapta_task, screen_task, return_exceptions=True)))

        for ticker, task in tasks:
            try:
                res_tuple = await task
                if isinstance(res_tuple, Exception) or not res_tuple:
                    continue
                sapta_res, screen_res = res_tuple
                if not sapta_res or not screen_res or isinstance(sapta_res, Exception) or isinstance(screen_res, Exception):
                    continue

                # 1. Filter Style / Target Status
                if query.style and sapta_res.status != query.style:
                    # Allow SIAP if style is PRE_MARKUP
                    if query.style == SaptaStatus.PRE_MARKUP and sapta_res.status not in [SaptaStatus.PRE_MARKUP, SaptaStatus.SIAP]:
                        continue
                    elif query.style != SaptaStatus.PRE_MARKUP:
                        continue

                # 2. Filter Absorption
                has_abs = bool(sapta_res.absorption and sapta_res.absorption.get("status"))
                if query.absorption == AbsorptionFilter.STRONG and not has_abs:
                    continue

                # 3. Filter BB Squeeze
                has_sqz = bool(sapta_res.bb_squeeze and sapta_res.bb_squeeze.get("status"))
                if query.bb_squeeze == SqueezeFilter.YES and not has_sqz:
                    continue
                elif query.bb_squeeze == SqueezeFilter.NO and has_sqz:
                    continue

                # 4. Filter Anti-Distribution (Reject if penalty present)
                if query.anti_distribution == AntiDistFilter.PASS:
                    if sapta_res.penalty_score > 1.0 or (sapta_res.anti_distribution and not sapta_res.anti_distribution.get("status", True)):
                        continue

                # 5. Filter RSI
                rsi = screen_res.rsi_14 or 50.0
                if query.min_rsi is not None and rsi < query.min_rsi:
                    continue
                if query.max_rsi is not None and rsi > query.max_rsi:
                    continue

                # 6. Filter PE Ratio
                pe = screen_res.pe_ratio
                if query.max_pe is not None and pe is not None and pe > query.max_pe:
                    continue

                # 7. Liquidity Tier
                liq_tier = self._determine_liquidity_tier(screen_res.market_cap, screen_res.price, screen_res.volume)
                if query.liquidity_tier == LiquidityTierFilter.BIG_CAP and liq_tier != "[Big-Cap]":
                    continue
                elif query.liquidity_tier == LiquidityTierFilter.MID_CAP and liq_tier != "[Mid-Cap]":
                    continue
                elif query.liquidity_tier == LiquidityTierFilter.SMALL_CAP and liq_tier != "[Small-Cap]":
                    continue

                # Calculate Levels
                price = screen_res.price
                breakout_p = screen_res.resistance or (price * 1.03)
                support_p = screen_res.support or (price * 0.95)
                risk_lvl = self._determine_risk_level(sapta_res.final_score, sapta_res.confidence)

                # Reason builder
                reason = f"SAPTA Score {sapta_res.final_score:.0f} · Vol {screen_res.volume_ratio:.1f}x · RSI {rsi:.0f}"

                filtered_results.append(
                    ScreenerComposerResult(
                        ticker=ticker,
                        price=price,
                        score=round(sapta_res.final_score, 1),
                        setup=sapta_res.status.value.upper(),
                        risk=risk_lvl,
                        liquidity_tier=liq_tier,
                        cmf=getattr(screen_res, "cmf_20", 0.0),
                        rsi=rsi,
                        volume_ratio=screen_res.volume_ratio,
                        pe_ratio=pe,
                        breakout_price=round(breakout_p, 0),
                        support_price=round(support_p, 0),
                        reason=reason
                    )
                )

            except Exception as e:
                log.debug(f"Error processing {ticker} in ScreenerComposer: {e}")
                continue

        # 8. Sorting / Ranking
        if query.rank_by == RankByOption.SETUP_SCORE:
            filtered_results.sort(key=lambda x: x.score, reverse=True)
        elif query.rank_by == RankByOption.VOLUME:
            filtered_results.sort(key=lambda x: x.volume_ratio, reverse=True)
        elif query.rank_by == RankByOption.RSI:
            filtered_results.sort(key=lambda x: x.rsi or 0, reverse=True)

        return filtered_results[:query.limit]

    def format_cli_output(self, results: List[ScreenerComposerResult], query: ScreenerComposerQuery) -> str:
        """Format 2-baris actionable output konsisten dengan FIOS standard."""
        if not results:
            return f"Tidak ada saham yang lolos seluruh filter komposer untuk universe {query.universe.value}."

        lines = [
            f"─── FIOS SCREENER COMPOSER REPORT ───",
            f"Universe: {query.universe.value} · Style: {query.style.value if query.style else 'ANY'} · Squeeze: {query.bb_squeeze.value} · Anti-Dist: {query.anti_distribution.value}",
            f"Ditemukan {len(results)} saham potensial:\n"
        ]

        for i, item in enumerate(results, 1):
            dot = "🟢" if item.risk == "Low" else ("🟡" if item.risk == "Medium" else "🔴")
            pe_str = f"P/E {item.pe_ratio:.1f}x" if item.pe_ratio else "P/E N/A"
            bo_str = f"🎯 Breakout: > Rp {item.breakout_price:,.0f}" if item.breakout_price else ""
            sup_str = f"Support: Rp {item.support_price:,.0f}" if item.support_price else ""

            # Line 1: Header metrics
            line1 = f"{i:>2}. {dot} {item.ticker:<5} Rp {item.price:>7,.0f} · {item.setup:<10} · Score {item.score:>3.0f} · {item.liquidity_tier} · RSI {item.rsi:>2.0f} · {pe_str}"
            # Line 2: Actionable levels & trigger
            line2 = f"     └─ 📊 Vol: {item.volume_ratio:.1f}x avg · {bo_str} · {sup_str}".rstrip()

            lines.append(f"{line1}\n{line2}")

        lines.append("\n─── fios · custom modular market screener ───")
        return "\n".join(lines)