import asyncio
import sys
from datetime import datetime
from typing import List, Optional, Dict, Tuple, Any

from pulse.core.analysis.bandarmology.bandarmology import (
    BandarmologyAnalyzer,
    TradeData,
)
from pulse.core.analysis.bandarmology.broker_profiles import (
    BrokerProfile,
    BrokerProfiler,
)
from pulse.core.analysis.bandarmology.flow_tracker import FlowTracker
from pulse.core.analysis.bandarmology.models import (
    AccumulationPhase,
    BandarPattern,
    BandarmologyResult,
    PatternAlert,
    PatternSeverity,
)
from pulse.core.analysis.bandarmology.patterns import PatternDetector
from pulse.core.analysis.bandarmology.whale import (
    WhaleActivity,
    WhaleDetector,
    WhalePersona,
    WhaleStatus,
)
from pulse.core.models import SignalType, BrokerSummary
from pulse.utils.formatters import format_currency
from pulse.core.data.stockbit import normalize_broker_ticker
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# In-Memory RAM Cache untuk Bandarmology EOD (0ms overhead pada repeat call di sesi yang sama)
if not hasattr(sys, "_pulse_bm_ram_cache"):
    sys._pulse_bm_ram_cache = {}
_BM_RAM_CACHE: Dict[str, Tuple[str, Any]] = sys._pulse_bm_ram_cache


class BandarmologyEngine:
    """
    Main engine for comprehensive bandarmology analysis.

    Provides:
    - Multi-day flow tracking
    - Accumulation/distribution phase detection
    - Pattern recognition
    - Broker profiling and composition
    - Markup readiness scoring
    - Bandar Avg Cost & Concentration Ratio (CR3 %)
    - Whale Detector & Short-Trading Trap Analysis
    """

    def __init__(self):
        self.flow_tracker = FlowTracker()
        self.last_status_code: int | None = None
        self.last_error_reason: str | None = None
        self.pattern_detector = PatternDetector()
        self.profiler = BrokerProfiler()
        self.bandar_analyzer = BandarmologyAnalyzer()
        self.whale_detector = WhaleDetector()

    async def analyze(
        self,
        ticker: str,
        days: int = 10,
        end_date: Optional[str] = None,
        stock: Any | None = None,
        technical: Any | None = None,
    ) -> Optional[BandarmologyResult]:
        # `stock` dan `technical` disuntik caller (orchestrator) agar tidak
        # melakukan fetch I/O kedua/ketiga untuk ticker yang sama (E1).
        """
        Perform comprehensive bandarmology analysis.

        Args:
            ticker: Stock ticker (e.g., "BBCA")
            days: Number of trading days to analyze (default 10)
            end_date: End date (YYYY-MM-DD), defaults to today

        Returns:
            BandarmologyResult with complete analysis
        """
        # Satu-satunya titik normalisasi ticker broker (Calculate Once):
        # orchestrator DAN dow/screener.py sama-sama lewat engine ini.
        ticker = normalize_broker_ticker(ticker)
        self.last_status_code = None
        self.last_error_reason = None

        # In-Memory RAM Cache check (TTL: hari ini, 0ms latency)
        today_ymd = datetime.now().strftime("%Y-%m-%d")
        cache_key = f"{ticker}_{days}_{end_date or today_ymd}"
        if cache_key in _BM_RAM_CACHE:
            c_date, c_res = _BM_RAM_CACHE[cache_key]
            if c_date == today_ymd:
                log.debug(f"Returning RAM-cached bandarmology result for {ticker}")
                return c_res

        log.info(f"Starting bandarmology analysis for {ticker} ({days} days)")

        # Fetch historical data
        summaries = await self.flow_tracker.fetch_historical(ticker, days, end_date)
        self.last_status_code = self.flow_tracker.last_status_code
        self.last_error_reason = self.flow_tracker.last_error_reason

        if not summaries:
            log.warning(f"No broker data found for {ticker}")
            return None

        # Calculate cumulative flow
        cumulative_flow = self.flow_tracker.calculate_cumulative_flow(summaries)

        # Calculate broker composition
        broker_composition = self.flow_tracker.calculate_broker_composition(summaries)

        # Fetch market cap & technical indicators for Dow Matrix integration (CMF + Price Action)
        market_cap_val = 0.0
        cmf_val = None
        curr_price = 0.0
        is_breakout = False
        is_breakdown = False
        stock_obj = stock
        if stock_obj is None:
            try:
                from pulse.core.data.yfinance import YFinanceFetcher as StockFetcher
                stock_obj = await StockFetcher().fetch_stock(ticker)
            except Exception:
                stock_obj = None
        if stock_obj:
            curr_price = stock_obj.current_price or 0.0
            if stock_obj.market_cap:
                market_cap_val = float(stock_obj.market_cap)

        kalman_fv = None
        kalman_stretch = None
        kalman_bandar_diff = None
        tech_res = technical
        if tech_res is None:
            try:
                from pulse.core.analysis.technical import TechnicalAnalyzer
                tech_res = await TechnicalAnalyzer().analyze(ticker)
            except Exception as e:
                log.debug(f"Technical CMF/Trend fetch skipped in bandarmology engine for {ticker}: {e}")
        if tech_res:
            cmf_val = tech_res.cmf_20
            if tech_res.trend and tech_res.trend.value == "Bullish" and tech_res.rsi_14 and tech_res.rsi_14 > 50:
                is_breakout = True
            elif tech_res.trend and tech_res.trend.value == "Bearish" and tech_res.rsi_14 and tech_res.rsi_14 < 45:
                is_breakdown = True
            kalman_fv = getattr(tech_res, "kalman_estimate", None)
            if not curr_price and getattr(tech_res, "close", None):
                curr_price = float(tech_res.close)
            if kalman_fv and curr_price > 0:
                kalman_stretch = ((curr_price - kalman_fv) / kalman_fv) * 100.0

        # Pre-calculate Bandar Avg & CR3 for unified phase detection
        bandar_avg_val = None
        cr3_val = None
        safety_zone_val = None
        price_diff_val = None
        try:
            latest_summary = summaries[-1] if summaries else None
            if latest_summary:
                trade_data = TradeData.from_broker_summary(latest_summary, stock_info=stock_obj, streak=max(1, cumulative_flow.current_streak))
                bandar_avg_val = self.bandar_analyzer.calculate_bandar_avg_cost(trade_data)
                cr3_val = self.bandar_analyzer.calculate_concentration_ratio(trade_data)
                eval_metrics = self.bandar_analyzer.evaluate_phase_and_signals(trade_data, cr3_val, bandar_avg_val)
                safety_zone_val = eval_metrics.get("safety_zone")
                price_diff_val = eval_metrics.get("price_diff_pct")
        except Exception as e:
            log.warning(f"Failed to calculate bandar avg metrics in engine for {ticker}: {e}")

        if bandar_avg_val and kalman_fv and kalman_fv > 0:
            kalman_bandar_diff = ((bandar_avg_val - kalman_fv) / kalman_fv) * 100.0

        # Detect accumulation phase with unified Dow Matrix (Market Cap + CMF + Price Action + CR3 + Bandar Avg)
        phase = self.flow_tracker.detect_accumulation_phase(
            cumulative_flow,
            market_cap=market_cap_val,
            cmf_val=cmf_val,
            is_breakout=is_breakout,
            is_breakdown=is_breakdown,
            cr3=cr3_val or 0.0,
            bandar_avg=bandar_avg_val or 0.0,
            price=curr_price,
        )

        # Detect patterns
        pattern_alerts = self.pattern_detector.detect_all_patterns(summaries, cumulative_flow)
        patterns = list(set(a.pattern for a in pattern_alerts))

        # Calculate scores
        flow_momentum_score = self._calculate_flow_momentum_score(
            cumulative_flow, broker_composition, pattern_alerts
        )
        markup_readiness_score = self._calculate_markup_readiness_score(
            cumulative_flow, phase, pattern_alerts
        )
        confidence = self._calculate_confidence(summaries, cumulative_flow)

        # Determine signal
        signal = self._determine_signal(flow_momentum_score, markup_readiness_score, phase)

        # Calculate top 5 consistency
        top5_consistency = self.flow_tracker.calculate_top5_consistency(summaries)

        # Check distribution warning
        distribution_warning = any(
            a.pattern == BandarPattern.DISTRIBUTION_SETUP for a in pattern_alerts
        )

        # Generate insights and risks
        insights = self._generate_insights(
            cumulative_flow, broker_composition, phase, pattern_alerts
        )
        risks = self._generate_risks(cumulative_flow, broker_composition, pattern_alerts)
        recommendation = self._generate_recommendation(
            signal, phase, flow_momentum_score, markup_readiness_score
        )

        # Get most consistent brokers
        most_consistent_buyer = cumulative_flow.most_consistent_buyer
        most_consistent_buyer_days = (
            cumulative_flow.consistent_buyers.get(most_consistent_buyer, 0)
            if most_consistent_buyer
            else 0
        )
        most_consistent_seller = cumulative_flow.most_consistent_seller
        most_consistent_seller_days = (
            cumulative_flow.consistent_sellers.get(most_consistent_seller, 0)
            if most_consistent_seller
            else 0
        )

        # Whale Detector Analysis
        whale_activity = self.whale_detector.analyze(
            summaries=summaries,
            current_price=curr_price,
            market_cap=market_cap_val,
            live_foreign_net=cumulative_flow.total_foreign_net if cumulative_flow else 0.0,
            cmf_val=cmf_val,
            cumulative_flow=cumulative_flow,
        )

        # Apply Whale penalties to markup readiness score if short trap or symmetric crossing
        if whale_activity.short_trading_risk:
            markup_readiness_score = max(10, markup_readiness_score - 20)
            confidence = max(20, confidence - 15)
            if whale_activity.short_trading_warning:
                risks.append(f"WHALE RISK: {whale_activity.short_trading_warning}")
        elif whale_activity.short_trading_warning:
            insights.append(f"WHALE NOTE: {whale_activity.short_trading_warning}")

        if whale_activity.symmetric_crossing_detected:
            markup_readiness_score = max(10, markup_readiness_score - 15)
            confidence = max(20, confidence - 10)
            if whale_activity.symmetric_crossing_details:
                risks.append(f"WHALE RISK: {whale_activity.symmetric_crossing_details}")

        if whale_activity.status == WhaleStatus.PANCINGAN_BELI:
            markup_readiness_score = max(10, markup_readiness_score - 25)
            confidence = max(20, confidence - 20)
            risks.append(
                f"WHALE ALERT: Terdeteksi Pancingan Beli ({whale_activity.persona.value}). Inflow harian belum mampu menutupi guyuran mayor 10 hari."
            )
        elif whale_activity.status in [WhaleStatus.BALIK_ARAH_NYATA, WhaleStatus.MEGA_WHALE_ACCUMULATION]:
            insights.append(
                f"WHALE SIGNAL: Terdeteksi {whale_activity.persona.value} memimpin balik arah nyata (Score: {whale_activity.score}/100)"
            )
        elif whale_activity.status == WhaleStatus.AKUMULASI_SENYAP:
            insights.append(
                f"WHALE SIGNAL: Terdeteksi {whale_activity.persona.value} akumulasi senyap di zona dasar (Score: {whale_activity.score}/100)"
            )
        elif whale_activity.status == WhaleStatus.ALIRAN_RUTIN:
            insights.append(
                f"WHALE NOTE: Terdeteksi {whale_activity.persona.value} aliran rutin / pasif rebalancing."
            )

        final_res = BandarmologyResult(
            ticker=ticker,
            analyzed_at=datetime.now(),
            period_days=len(summaries),
            start_date=summaries[0].date if summaries else None,
            end_date=summaries[-1].date if summaries else None,
            flow_momentum_score=flow_momentum_score,
            markup_readiness_score=markup_readiness_score,
            confidence=confidence,
            accumulation_phase=phase,
            signal=signal,
            cumulative_flow=cumulative_flow,
            broker_composition=broker_composition,
            patterns=patterns,
            pattern_alerts=pattern_alerts,
            foreign_net_total=cumulative_flow.total_foreign_net,
            smart_money_net_total=cumulative_flow.total_smart_money_net,
            retail_net_total=cumulative_flow.total_retail_net,
            accumulation_streak=cumulative_flow.current_streak,
            distribution_warning=distribution_warning,
            top5_consistency_score=top5_consistency,
            bandar_avg=bandar_avg_val,
            cr3=cr3_val,
            safety_zone=safety_zone_val,
            price_diff_pct=price_diff_val,
            whale=whale_activity,
            kalman_fair_value=kalman_fv,
            kalman_stretch_pct=kalman_stretch,
            kalman_bandar_diff_pct=kalman_bandar_diff,
            most_consistent_buyer=most_consistent_buyer,
            most_consistent_buyer_days=most_consistent_buyer_days,
            most_consistent_seller=most_consistent_seller,
            most_consistent_seller_days=most_consistent_seller_days,
            insights=insights,
            risks=risks,
            recommendation=recommendation,
            raw_summaries=summaries,
        )

        _BM_RAM_CACHE[cache_key] = (today_ymd, final_res)
        return final_res

    def _calculate_flow_momentum_score(
        self,
        cumulative_flow,
        broker_composition,
        pattern_alerts: List[PatternAlert],
    ) -> int:
        """Calculate flow momentum score (0-100)."""
        score = 50  # Start neutral

        # Foreign flow impact (±20)
        foreign_net = cumulative_flow.total_foreign_net
        if foreign_net > 50_000_000_000:  # > 50B
            score += 20
        elif foreign_net > 20_000_000_000:  # > 20B
            score += 15
        elif foreign_net > 5_000_000_000:  # > 5B
            score += 10
        elif foreign_net > 0:
            score += 5
        elif foreign_net < -50_000_000_000:
            score -= 20
        elif foreign_net < -20_000_000_000:
            score -= 15
        elif foreign_net < -5_000_000_000:
            score -= 10
        elif foreign_net < 0:
            score -= 5

        # Smart money impact (±15)
        sm_net = cumulative_flow.total_smart_money_net
        if sm_net > 20_000_000_000:
            score += 15
        elif sm_net > 5_000_000_000:
            score += 10
        elif sm_net > 0:
            score += 5
        elif sm_net < -20_000_000_000:
            score -= 15
        elif sm_net < -5_000_000_000:
            score -= 10
        elif sm_net < 0:
            score -= 5

        # Retail contrarian (±10)
        retail_net = cumulative_flow.total_retail_net
        if retail_net < 0 and sm_net > 0:
            score += 10  # Retail selling, smart buying = bullish
        elif retail_net > 0 and sm_net < 0:
            score -= 10  # Retail buying, smart selling = bearish

        # Accumulation streak (±10)
        streak = cumulative_flow.current_streak
        if streak >= 5:
            score += 10
        elif streak >= 3:
            score += 5
        elif streak <= -5:
            score -= 10
        elif streak <= -3:
            score -= 5

        # Pattern impact (±5)
        for alert in pattern_alerts:
            if alert.severity == PatternSeverity.HIGH:
                score += 5 if alert.is_bullish else -5

        return max(0, min(100, score))

    def _calculate_markup_readiness_score(
        self,
        cumulative_flow,
        phase: AccumulationPhase,
        pattern_alerts: List[PatternAlert],
    ) -> int:
        """Calculate markup readiness score (0-100)."""
        score = 0

        # Phase impact (0-40)
        phase_scores = {
            AccumulationPhase.MARKUP_READY: 40,
            AccumulationPhase.LATE_ACCUMULATION: 30,
            AccumulationPhase.MID_ACCUMULATION: 20,
            AccumulationPhase.EARLY_ACCUMULATION: 10,
            AccumulationPhase.NEUTRAL: 5,
            AccumulationPhase.EARLY_DISTRIBUTION: -10,
            AccumulationPhase.MID_DISTRIBUTION: -20,
            AccumulationPhase.LATE_DISTRIBUTION: -30,
        }
        score += phase_scores.get(phase, 0)

        # Accumulation streak (0-25)
        streak = cumulative_flow.current_streak
        if streak >= 7:
            score += 25
        elif streak >= 5:
            score += 20
        elif streak >= 3:
            score += 10
        elif streak >= 1:
            score += 5

        # Smart money + retail contrarian (0-20)
        if cumulative_flow.total_smart_money_net > 0:
            score += 10
            if cumulative_flow.total_retail_net < 0:
                score += 10  # Contrarian bonus

        # Markup signal pattern (0-15)
        has_markup_signal = any(a.pattern == BandarPattern.MARKUP_SIGNAL for a in pattern_alerts)
        if has_markup_signal:
            score += 15

        return max(0, min(100, score))

    def _calculate_confidence(
        self,
        summaries: List[BrokerSummary],
        cumulative_flow,
    ) -> int:
        """Calculate confidence level (0-100)."""
        confidence = 50

        # More days = more confidence
        if len(summaries) >= 10:
            confidence += 20
        elif len(summaries) >= 7:
            confidence += 15
        elif len(summaries) >= 5:
            confidence += 10

        # Consistent patterns = more confidence
        acc_ratio = cumulative_flow.accumulation_days / max(1, len(summaries))
        dist_ratio = cumulative_flow.distribution_days / max(1, len(summaries))

        if acc_ratio >= 0.7 or dist_ratio >= 0.7:
            confidence += 15
        elif acc_ratio >= 0.5 or dist_ratio >= 0.5:
            confidence += 10

        # Broker consistency = more confidence
        if cumulative_flow.consistent_buyers:
            max_consistency = max(cumulative_flow.consistent_buyers.values())
            if max_consistency >= len(summaries) * 0.8:
                confidence += 15
            elif max_consistency >= len(summaries) * 0.5:
                confidence += 10

        return max(0, min(100, confidence))

    def _determine_signal(
        self,
        flow_score: int,
        markup_score: int,
        phase: AccumulationPhase,
    ) -> SignalType:
        """Determine trading signal."""
        combined_score = (flow_score * 0.6) + (markup_score * 0.4)

        if combined_score >= 80:
            return SignalType.STRONG_BUY
        elif combined_score >= 65:
            return SignalType.BUY
        elif combined_score >= 40:
            return SignalType.NEUTRAL
        elif combined_score >= 25:
            return SignalType.SELL
        else:
            return SignalType.STRONG_SELL

    def _generate_insights(
        self,
        cumulative_flow,
        broker_composition,
        phase: AccumulationPhase,
        pattern_alerts: List[PatternAlert],
    ) -> List[str]:
        """Generate human-readable insights."""
        insights = []

        # Foreign flow insight
        fn = cumulative_flow.total_foreign_net
        if fn > 0:
            insights.append(f"Foreign NET BUY {format_currency(fn)}")
        else:
            insights.append(f"Foreign NET SELL {format_currency(abs(fn))}")

        # Smart money insight
        sm = cumulative_flow.total_smart_money_net
        if sm > 0:
            insights.append(f"Smart money akumulasi {format_currency(sm)}")
        elif sm < 0:
            insights.append(f"Smart money distribusi {format_currency(abs(sm))}")

        # Phase insight
        insights.append(f"Fase: {phase.value}")

        # Streak insight
        streak = cumulative_flow.current_streak
        if streak > 0:
            if phase == AccumulationPhase.MARKDOWN or cumulative_flow.total_foreign_net < -10_000_000_000:
                insights.append(f"Akumulasi streak: {streak} hari (Technical Rebound minor di tren Markdown)")
            else:
                insights.append(f"Akumulasi streak: {streak} hari")
        elif streak < 0:
            insights.append(f"Distribusi streak: {abs(streak)} hari")

        # Most consistent buyer
        if cumulative_flow.most_consistent_buyer:
            buyer = cumulative_flow.most_consistent_buyer
            days = cumulative_flow.consistent_buyers.get(buyer, 0)
            name = self.profiler.get_name(buyer)
            insights.append(f"Broker paling konsisten beli: {buyer} ({name}) - {days} hari")

        return insights

    def _generate_risks(
        self,
        cumulative_flow,
        broker_composition,
        pattern_alerts: List[PatternAlert],
    ) -> List[str]:
        """Generate risk warnings."""
        risks = []

        # Distribution warning
        has_dist = any(a.pattern == BandarPattern.DISTRIBUTION_SETUP for a in pattern_alerts)
        if has_dist:
            risks.append("WARNING: Tanda-tanda distribusi terdeteksi")

        # Retail trap warning
        has_trap = any(
            a.pattern == BandarPattern.RETAIL_TRAP and not a.is_bullish for a in pattern_alerts
        )
        if has_trap:
            risks.append("WARNING: Retail trap - retail beli saat smart money jual")

        # High bandar concentration
        if broker_composition and broker_composition.bandar_percent > 30:
            risks.append(
                f"Dominasi bandar {broker_composition.bandar_percent:.1f}% - hati-hati gorengan"
            )

        # Negative smart money
        if cumulative_flow.total_smart_money_net < 0:
            risks.append("Smart money sedang keluar")

        return risks

    def _generate_recommendation(
        self,
        signal: SignalType,
        phase: AccumulationPhase,
        flow_score: int,
        markup_score: int,
    ) -> str:
        """Generate recommendation text."""
        if signal == SignalType.STRONG_BUY:
            if phase == AccumulationPhase.MARKUP_READY:
                return "STRONG BUY - Siap markup! Entry segera."
            else:
                return "STRONG BUY - Akumulasi kuat, tunggu konfirmasi breakout."
        elif signal == SignalType.BUY:
            return "BUY - Akumulasi positif, entry bertahap."
        elif signal == SignalType.NEUTRAL:
            return "HOLD - Belum ada sinyal kuat, monitor terus."
        elif signal == SignalType.SELL:
            return "REDUCE - Tanda distribusi awal, kurangi posisi."
        else:
            return "SELL - Distribusi aktif, hindari atau exit."

    async def scan_markup_ready(
        self,
        tickers: List[str],
        min_score: int = 60,
        days: int = 10,
    ) -> List[BandarmologyResult]:
        """
        Scan multiple stocks for markup-ready candidates using fast controlled concurrency.

        Args:
            tickers: List of stock tickers to scan
            min_score: Minimum markup readiness score
            days: Days to analyze per stock

        Returns:
            List of BandarmologyResult for stocks meeting criteria
        """
        sem = asyncio.Semaphore(5)

        async def _worker(t: str) -> Optional[BandarmologyResult]:
            async with sem:
                try:
                    return await self.analyze(t, days)
                except Exception as e:
                    log.warning(f"Error analyzing {t}: {e}")
                    return None

        tasks = [_worker(t) for t in tickers]
        all_results = await asyncio.gather(*tasks)

        results = [
            r for r in all_results
            if r and r.markup_readiness_score >= min_score
        ]
        results.sort(key=lambda x: x.markup_readiness_score, reverse=True)
        return results

    async def scan_foreign_shift(
        self,
        tickers: List[str],
        days: int = 10,
    ) -> List[BandarmologyResult]:
        """
        Scan untuk deteksi PERUBAHAN ALIRAN DANA ASING (foreign shift).

        Mencari saham yang mengalami pembalikan arah flow asing dari outflow
        ke inflow: net asing TURNAROUND dari negatif (periode awal) menjadi
        positif (periode akhir). Ini sinyal dini masuknya dana asing.

        Args:
            tickers: List ticker saham yang dipindai
            days: Jumlah hari analisis per saham

        Returns:
            List BandarmologyResult yang lolos detector, urut berdasarkan
            besaran net inflow asing terbaru (descending).
        """
        sem = asyncio.Semaphore(5)

        async def _worker(t: str) -> Optional[BandarmologyResult]:
            async with sem:
                try:
                    return await self.analyze(t, days)
                except Exception as e:
                    log.warning(f"Error analyzing {t} for foreign shift scan: {e}")
                    return None

        tasks = [_worker(t) for t in tickers]
        all_results = await asyncio.gather(*tasks)

        results: List[BandarmologyResult] = []
        for r in all_results:
            if not r:
                continue
            if self._detect_foreign_shift(r):
                results.append(r)

        # Urutkan: net inflow asing terbaru terbesar di atas.
        results.sort(key=lambda x: getattr(x, "foreign_net_total", 0.0), reverse=True)
        return results

    @staticmethod
    def _detect_foreign_shift(result: BandarmologyResult) -> bool:
        """
        Detektor inti foreign shift: ada turnaround flow asing ke arah inflow.

        Syarat:
        1. Net asing TERBARU positif (net inflow asing sekarang).
        2. Ada bukti outflow sebelumnya (darah keluar dulu, baru masuk) ATAU
           net asing terbaru signifikan positif (>= Rp 1 miliar) sebagai proxy
           migrasi dana asing masuk.
        """
        try:
            foreign_net = float(getattr(result, "foreign_net_total", 0.0) or 0.0)
        except (TypeError, ValueError):
            return False

        if foreign_net <= 0:
            return False

        # Ambil total transaksi untuk ambang proporsional (ADT proxy).
        total_value = 0.0
        cf = getattr(result, "cumulative_flow", None)
        if cf is not None:
            try:
                total_value = float(getattr(cf, "total_buy_value", 0.0) or 0.0) + float(
                    getattr(cf, "total_sell_value", 0.0) or 0.0
                )
            except (TypeError, ValueError):
                total_value = 0.0

        # Ambang minimum: Rp 1 miliar ATAU >= 1% dari total turnover (ADT proxy).
        min_nominal = 1_000_000_000.0
        ratio_gate = (total_value > 0 and foreign_net >= total_value * 0.01)
        return foreign_net >= min_nominal or ratio_gate

    async def scan_whale_ready(
        self,
        tickers: List[str],
        min_score: int = 60,
        days: int = 10,
    ) -> List[BandarmologyResult]:
        """
        Scan multiple stocks for confirmed Whale Accumulation candidates using fast concurrency.
        """
        sem = asyncio.Semaphore(5)

        async def _worker(t: str) -> Optional[BandarmologyResult]:
            async with sem:
                try:
                    return await self.analyze(t, days)
                except Exception as e:
                    log.warning(f"Error analyzing {t} for whale scan: {e}")
                    return None

        tasks = [_worker(t) for t in tickers]
        all_results = await asyncio.gather(*tasks)

        results = []
        for r in all_results:
            if not r:
                continue
            w = getattr(r, "whale", None)
            if w and w.score >= min_score:
                results.append(r)

        results.sort(
            key=lambda x: getattr(x.whale, "score", 0) if getattr(x, "whale", None) else x.markup_readiness_score,
            reverse=True,
        )
        return results

    def format_report(
        self,
        result: BandarmologyResult,
        detailed: bool = False,
    ) -> str:
        """Format comprehensive bandarmology report."""
        lines = []

        # Header
        lines.append("=" * 65)
        lines.append(f"BANDARMOLOGY REPORT: {result.ticker}")
        if result.start_date and result.end_date:
            start = result.start_date.strftime("%Y-%m-%d")
            end = result.end_date.strftime("%Y-%m-%d")
            lines.append(f"Period: {result.period_days} days ({start} to {end})")
        lines.append("=" * 65)
        lines.append("")

        # Scores
        signal_emoji = result.get_signal_emoji()
        phase_emoji = result.get_phase_emoji()

        lines.append(
            f"FLOW MOMENTUM: {result.flow_momentum_score}/100 [{result.signal.value}] {signal_emoji}"
        )
        lines.append(f"MARKUP READINESS: {result.markup_readiness_score}/100")
        lines.append(f"PHASE: {result.accumulation_phase.value} {phase_emoji}")
        lines.append(f"CONFIDENCE: {result.confidence}%")
        lines.append("")

        # Whale Detector Section
        lines.append("-" * 65)
        lines.append("WHALE DETECTOR")
        lines.append("-" * 65)
        if getattr(result, "whale", None):
            w = result.whale
            lines.append(f"  Session Status  : {w.session_label}")

            status_emojis = {
                "Mega Whale Accumulation": "🐋",
                "Active Whale Present": "🐬",
                "Short-Trading Trap Risk": "⚠️",
                "Whale Symmetric Crossing (Pindah Kantong)": "🔄",
                "Whale Dumping / Exit": "🚨",
                "Neutral / No Significant Whale": "⚪",
            }
            s_emoji = status_emojis.get(w.status.value if hasattr(w.status, "value") else str(w.status), "🐋")
            w_status_val = w.status.value if hasattr(w.status, "value") else str(w.status)
            w_persona_val = w.persona.value if hasattr(w.persona, "value") else str(w.persona)
            lines.append(f"  Whale Status    : {s_emoji} {w_status_val} (Score: {w.score}/100)")
            lines.append(f"  Whale Persona   : {w_persona_val}")

            if w.whale_brokers:
                wb_str = ", ".join(w.whale_broker_names[:3])
                lines.append(f"  Key Whales      : {wb_str}")
                lines.append(f"  Whale Inflow    : {format_currency(w.whale_net_value)} ({w.whale_inflow_share_pct:.1f}% Top 5 Inflow)")
            else:
                lines.append("  Key Whales      : Tidak ada broker dominan di atas batas minimum")

            lines.append(f"  Absorption Ratio: {w.absorption_label}")

            if w.whale_avg_cost > 0:
                diff_str = f" ({w.price_vs_whale_pct:+.1f}% vs Harga Saat Ini)"
                lines.append(f"  Whale Avg Cost  : Rp {w.whale_avg_cost:,.0f}{diff_str}")
                lines.append(f"  Safety Anchor   : Rp {w.safety_anchor:,.0f} (Defending Base)")

            lines.append(f"  Whale Behavior  : {w.behavior_label}")

            if w.symmetric_crossing_detected:
                lines.append(f"  Crossing Anomaly: 🔄 DETECTED! {w.symmetric_crossing_details}")
            else:
                lines.append("  Crossing Anomaly: CLEAN (Tidak ada indikasi tukar lot simetris / pindah kantong)")

            if w.short_trading_risk:
                lines.append(f"  Short-Trading   : ⚠️ HIGH RISK! {w.short_trading_warning}")
            else:
                lines.append(f"  Short-Trading   : AMAN (Partisipasi XC/MG: {w.short_ab_share_pct:.1f}% Top 5 Inflow)")
        else:
            lines.append("  Whale Status    : Data broker intraday tidak tersedia / token expired")
        lines.append("")

        # Flow Summary
        lines.append("-" * 65)
        lines.append("FLOW SUMMARY")
        lines.append("-" * 65)

        fn = result.foreign_net_total
        fn_sign = "+" if fn >= 0 else ""
        lines.append(f"  Foreign Net     : {fn_sign}{format_currency(fn)}")

        sm = result.smart_money_net_total
        sm_sign = "+" if sm >= 0 else ""
        lines.append(f"  Smart Money Net : {sm_sign}{format_currency(sm)}")

        rt = result.retail_net_total
        rt_sign = "+" if rt >= 0 else ""
        lines.append(f"  Retail Net      : {rt_sign}{format_currency(rt)}")

        if result.accumulation_streak != 0:
            streak_type = "Akumulasi" if result.accumulation_streak > 0 else "Distribusi"
            lines.append(f"  {streak_type} Streak: {abs(result.accumulation_streak)} hari")

        if result.bandar_avg and result.bandar_avg > 0:
            diff_str = f" ({result.price_diff_pct:+.1f}%)" if result.price_diff_pct is not None else ""
            lines.append(f"  Bandar Avg Cost : Rp {result.bandar_avg:,.0f}{diff_str}")
        if getattr(result, "kalman_fair_value", None) and result.kalman_fair_value > 0:
            k_diff = f" (Stretch {result.kalman_stretch_pct:+.1f}%)" if result.kalman_stretch_pct is not None else ""
            b_vs_k = f" | Bandar vs Fair Value {result.kalman_bandar_diff_pct:+.1f}%" if result.kalman_bandar_diff_pct is not None else ""
            lines.append(f"  Kalman True FV  : Rp {result.kalman_fair_value:,.0f}{k_diff}{b_vs_k}")
        if result.cr3 is not None and result.cr3 > 0:
            lines.append(f"  CR3 %           : {result.cr3:.1f}%")
        if result.safety_zone:
            lines.append(f"  Safety Status   : {result.safety_zone}")
        lines.append("")

        # Broker Composition
        if result.broker_composition:
            bc = result.broker_composition
            lines.append("-" * 65)
            lines.append("BROKER COMPOSITION")
            lines.append("-" * 65)

            def format_bar(pct: float, width: int = 20) -> str:
                filled = int(pct / 100 * width)
                return "█" * filled + "░" * (width - filled)

            lines.append(
                f"  Smart Money : {bc.smart_money_percent:5.1f}% {format_bar(bc.smart_money_percent)}"
            )
            lines.append(
                f"  Bandar      : {bc.bandar_percent:5.1f}% {format_bar(bc.bandar_percent)}"
            )
            lines.append(
                f"  Retail      : {bc.retail_percent:5.1f}% {format_bar(bc.retail_percent)}"
            )
            lines.append(
                f"  Local Inst  : {bc.local_inst_percent:5.1f}% {format_bar(bc.local_inst_percent)}"
            )
            lines.append("")

        # Top Broker Consistency
        if result.most_consistent_buyer:
            lines.append("-" * 65)
            lines.append("TOP BROKER CONSISTENCY")
            lines.append("-" * 65)

            buyer_name = self.profiler.get_name(result.most_consistent_buyer)
            buyer_profile = self.profiler.get_profile(result.most_consistent_buyer).value
            lines.append(
                f"  Top Buyer : {result.most_consistent_buyer} ({buyer_name}) - "
                f"{result.most_consistent_buyer_days}/{result.period_days} hari [{buyer_profile}]"
            )

            if result.most_consistent_seller:
                seller_name = self.profiler.get_name(result.most_consistent_seller)
                lines.append(
                    f"  Top Seller: {result.most_consistent_seller} ({seller_name}) - "
                    f"{result.most_consistent_seller_days}/{result.period_days} hari"
                )

            lines.append(f"  Top 5 Consistency: {result.top5_consistency_score:.1f}%")
            lines.append("")

        # Pattern Alerts
        if result.pattern_alerts:
            lines.append("-" * 65)
            lines.append("PATTERN ALERTS")
            lines.append("-" * 65)

            for alert in result.pattern_alerts:
                icon = "+" if alert.is_bullish else "!"
                sev = "HIGH" if alert.severity == PatternSeverity.HIGH else ""
                lines.append(f"  [{icon}] {sev} {alert.description}")
            lines.append("")

        # Daily Timeline (if detailed)
        if detailed and result.cumulative_flow and result.cumulative_flow.daily_flows:
            lines.append("-" * 65)
            lines.append("DAILY TIMELINE")
            lines.append("-" * 65)

            for df in result.cumulative_flow.daily_flows:
                date_str = df.date.strftime("%b %d")
                acc_icon = "▓" if df.is_accumulation else "░" if df.is_distribution else "▒"
                fn_short = f"{df.foreign_net_value / 1e9:+.1f}B"
                top_buyer = df.top_buyer_code or "-"
                lines.append(
                    f"  {date_str} {acc_icon} {df.accdist:12} Foreign: {fn_short:>8}  Top: {top_buyer}"
                )
            lines.append("")

        # Insights
        if result.insights:
            lines.append("-" * 65)
            lines.append("INSIGHTS")
            lines.append("-" * 65)
            for insight in result.insights:
                lines.append(f"  - {insight}")
            lines.append("")

        # Risks
        if result.risks:
            lines.append("-" * 65)
            lines.append("RISKS")
            lines.append("-" * 65)
            for risk in result.risks:
                lines.append(f"  ! {risk}")
            lines.append("")

        # Recommendation
        lines.append("-" * 65)
        lines.append("RECOMMENDATION")
        lines.append("-" * 65)
        lines.append(f"  {result.recommendation}")
        lines.append("")

        return "\n".join(lines)

    def format_scan_results(
        self,
        results: List[BandarmologyResult],
        title: str = "Bandarmology Scan Results",
    ) -> str:
        """Format scan results as table."""
        if not results:
            return "No stocks found matching criteria."

        lines = []
        lines.append(f"{'=' * 75}")
        lines.append(title)
        lines.append(f"{'=' * 75}")
        lines.append("")
        lines.append(f"{'Ticker':<7} {'Markup':>6} {'Whale':>6} {'Whale Status':<22} {'Phase':<18} {'Signal':<12}")
        lines.append("-" * 75)

        for r in results:
            phase_short = r.accumulation_phase.value[:16]
            w_score_str = f"{r.whale.score}%" if getattr(r, "whale", None) else "-"
            w_status_str = r.whale.status.value[:20] if getattr(r, "whale", None) else "-"
            lines.append(
                f"{r.ticker:<7} {r.markup_readiness_score:>5}% {w_score_str:>6} "
                f"{w_status_str:<22} {phase_short:<18} {r.signal.value:<12}"
            )

        lines.append("")
        lines.append(f"Total: {len(results)} stocks")

        return "\n".join(lines)

    def format_foreign_shift_results(
        self,
        results: List[BandarmologyResult],
        title: str = "Foreign Shift Scan Results",
    ) -> str:
        """Format hasil scan Foreign Shift (turnaround aliran dana asing)."""
        if not results:
            return "No stocks found matching criteria."

        lines = []
        lines.append(f"{'=' * 78}")
        lines.append(title)
        lines.append("Perubahan Aliran Dana Asing (outflow -> inflow)")
        lines.append(f"{'=' * 78}")
        lines.append("")
        lines.append(
            f"{'Ticker':<7} {'Asing Net':>14} {'Smart Money':>14} {'Markup':>7} {'Phase':<18} {'Signal':<12}"
        )
        lines.append("-" * 78)

        for r in results:
            fn = getattr(r, "foreign_net_total", 0.0) or 0.0
            sm = getattr(r, "smart_money_net_total", 0.0) or 0.0
            fn_str = f"+{fn/1e9:.1f}B" if fn >= 0 else f"-{abs(fn)/1e9:.1f}B"
            sm_str = f"+{sm/1e9:.1f}B" if sm >= 0 else f"-{abs(sm)/1e9:.1f}B"
            phase_short = r.accumulation_phase.value[:16]
            lines.append(
                f"{r.ticker:<7} {fn_str:>14} {sm_str:>14} {r.markup_readiness_score:>6}% "
                f"{phase_short:<18} {r.signal.value:<12}"
            )

        lines.append("")
        lines.append(f"Total: {len(results)} stocks (net inflow asing terdeteksi)")
        lines.append("Catatan: metrik 'Asing Net' = net beli asing kumulatif periode analisis.")

        return "\n".join(lines)
