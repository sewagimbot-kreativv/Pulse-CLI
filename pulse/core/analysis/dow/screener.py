"""
Dow Theory Phase Screener — 4-Phase Detection Engine.

Menggabungkan BandarmologyEngine (broker flow EOD multi-day) dengan
TechnicalAnalyzer (CMF-20, RSI, MACD, Trend) untuk mengklasifikasikan
setiap saham ke dalam 4 fase Dow Theory.
"""

import asyncio
from typing import Optional

from pulse.core.analysis.dow.formatter import (
    days_label,
    format_phase_scan,
    format_report,
    format_result_line,
    format_single,
)
from pulse.core.analysis.dow.models import (
    DowPhase,
    DowScreenReport,
    DowScreenResult,
    PhaseGrade,
)
from pulse.core.analysis.dow.rules import (
    calculate_pams,
    classify_dow_phase_strict,
)
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class DowPhaseScreener:
    """
    Dow Theory 4-Phase Screener.

    Menggabungkan BandarmologyEngine (broker flow EOD multi-day) dengan
    TechnicalAnalyzer (CMF-20, RSI, MACD, Trend) untuk mengklasifikasikan
    setiap saham ke dalam 4 fase Dow Theory.
    """

    def __init__(self, days: int = 10):
        """
        Args:
            days: Jumlah hari EOD broker flow untuk analisis (default 10).
        """
        self.days = days

    async def analyze_ticker(
        self,
        ticker: str,
        stock: Any = None,
        tech: Any = None,
        df: Any = None,
    ) -> Optional[DowScreenResult]:
        """
        Analisis satu ticker dan klasifikasikan fase Dow Theory-nya secara presisi
        menggunakan kombinasi Price Action Market Structure (PAMS), CMF-20, RSI, MACD,
        dan Real Broker Flow (tanpa data palsu).
        Mendukung injeksi pre-calculated stock, tech, dan df (Calculate Once, Consume Everywhere).
        """
        ticker = ticker.upper().strip()

        try:
            from pulse.core.analysis.bandarmology import BandarmologyEngine
            from pulse.core.analysis.technical import TechnicalAnalyzer
            from pulse.core.data.yfinance import YFinanceFetcher

            fetcher = YFinanceFetcher()
            if stock is None:
                stock = await fetcher.fetch_stock(ticker)
            if not stock:
                log.debug(f"Could not fetch stock data for {ticker}")
                return None

            price = stock.current_price
            if price <= 0:
                log.debug(f"Invalid stock price ({price}) for {ticker}")
                return None

            change_pct = stock.change_percent
            name = stock.name or ticker
            mcap = float(stock.market_cap) if stock.market_cap else 0.0

            # Determine market cap category
            if mcap >= 15e12:
                cap_category = "[Big-Cap]"
            elif mcap >= 2e12:
                cap_category = "[Mid-Cap]"
            else:
                cap_category = "[Small-Cap]"

            # 1. Fetch Technical Indicators & Historical DataFrame (With Null-Safety Guardrails)
            if df is None:
                df = fetcher.get_history_df(ticker, period="6mo")
            if tech is None:
                tech_analyzer = TechnicalAnalyzer()
                tech = await tech_analyzer.analyze(ticker, df=df)

            if not tech or df is None or df.empty:
                log.debug(f"Insufficient technical/historical data for {ticker}")
                return None

            cmf_val = tech.cmf_20 if tech.cmf_20 is not None else 0.0
            cmf_sig = tech.cmf_signal or ""
            rsi_val = tech.rsi_14 if tech.rsi_14 is not None else 50.0
            macd_val = tech.macd if tech.macd is not None else 0.0
            macd_sig_val = tech.macd_signal if tech.macd_signal is not None else 0.0
            macd_bullish = macd_val > macd_sig_val
            trend_str = tech.trend.value if hasattr(tech.trend, "value") else "Neutral"

            sma_20_val = tech.sma_20 or price
            sma_50_val = tech.sma_50 or price

            # 2. Compute Price Action Market Structure (PAMS) from OHLCV
            pams = calculate_pams(df, price, sma_20_val, sma_50_val)
            breakout_price = pams.get("breakout_level", price * 1.03)
            support_price = pams.get("support_level", price * 0.97)
            vol_ratio_5d = pams.get("vol_ratio_5d", 1.0)

            # Calculate 20-day Average Daily Turnover (ADT) in IDR
            avg_turnover_20d = 0.0
            try:
                cols = {str(c).lower(): c for c in df.columns}
                if 'close' in cols and 'volume' in cols:
                    avg_turnover_20d = float((df[cols['close']] * df[cols['volume']]).tail(20).mean())
            except Exception:
                pass
            if avg_turnover_20d <= 0:
                avg_turnover_20d = price * 1_000_000

            # 3. Fetch Real Broker Flow (if authenticated & available)
            has_broker = False
            streak = 0
            sm_net = 0.0
            retail_net = 0.0
            foreign_net = 0.0
            local_inst_net = 0.0
            acc_days = 0
            dist_days = 0
            total_days = 0
            cr3_val = 0.0
            bandar_avg_val = 0.0
            price_diff_val = 0.0
            top_buyer = ""
            top_seller = ""
            top_buyers_list = []
            top_sellers_list = []
            flow_score = 50
            markup_score = 50

            try:
                engine = BandarmologyEngine()
                bm_result = await engine.analyze(ticker, days=self.days)
                if bm_result and bm_result.raw_summaries:
                    has_broker = True
                    cf = bm_result.cumulative_flow
                    streak = cf.current_streak if cf else 0
                    sm_net = cf.total_smart_money_net if cf else 0.0
                    retail_net = cf.total_retail_net if cf else 0.0
                    foreign_net = cf.total_foreign_net if cf else 0.0
                    local_inst_net = cf.total_local_inst_net if cf else 0.0
                    acc_days = cf.accumulation_days if cf else 0
                    dist_days = cf.distribution_days if cf else 0
                    total_days = cf.period_days if cf else 0
                    cr3_val = bm_result.cr3 or 0.0
                    bandar_avg_val = bm_result.bandar_avg or 0.0
                    price_diff_val = bm_result.price_diff_pct or 0.0
                    top_buyer = bm_result.most_consistent_buyer or ""
                    top_seller = bm_result.most_consistent_seller or ""
                    flow_score = bm_result.flow_momentum_score
                    markup_score = bm_result.markup_readiness_score

                    recent_bs = bm_result.raw_summaries[-1]
                    top_buyers_list = [b.broker_code for b in recent_bs.top_buyers[:5] if getattr(b, "broker_code", None)]
                    top_sellers_list = [s.broker_code for s in recent_bs.top_sellers[:5] if getattr(s, "broker_code", None)]
            except Exception as e:
                log.debug(f"Broker analysis skipped for {ticker}: {e}")

            # 4. Strict Non-Contradiction Dow Matrix Classification
            phase, grade, confidence, insights = classify_dow_phase_strict(
                price=price,
                sma20=sma_20_val,
                sma50=sma_50_val,
                pams=pams,
                cmf=cmf_val,
                rsi=rsi_val,
                macd_bullish=macd_bullish,
                trend=trend_str,
                has_broker=has_broker,
                streak=streak,
                sm_net=sm_net,
                retail_net=retail_net,
                foreign_net=foreign_net,
                acc_days=acc_days,
                dist_days=dist_days,
                total_days=total_days,
                cr3=cr3_val,
                bandar_avg=bandar_avg_val,
                flow_score=flow_score,
                markup_score=markup_score,
                cap_category=cap_category,
                ticker=ticker,
                avg_turnover_20d=avg_turnover_20d,
                local_inst_net=local_inst_net,
            )

            # Kalman Filter True State Context
            from pulse.core.analysis.kalman import calculate_kalman_atr_corridor
            kalman_ctx = calculate_kalman_atr_corridor(df, atr_val=tech.atr_14 if tech else None) if df is not None and not df.empty else {}
            k_est = kalman_ctx.get("kalman_fair_value", getattr(tech, "kalman_est", price) or price)
            k_upper = kalman_ctx.get("upper_stretch_band", getattr(tech, "kalman_upper", price * 1.05) or price * 1.05)
            k_lower = kalman_ctx.get("lower_stretch_band", getattr(tech, "kalman_lower", price * 0.95) or price * 0.95)
            k_stretch = kalman_ctx.get("stretch_pct", 0.0)
            k_regime = kalman_ctx.get("regime", "HEALTHY_CORRIDOR")
            k_churning = kalman_ctx.get("churning_warning", False)
            k_churn_rsn = kalman_ctx.get("churning_reason", "") or ""
            k_extreme_os = kalman_ctx.get("double_extreme_oversold", False)
            k_extreme_ob = kalman_ctx.get("double_extreme_overbought", False)
            reversal_alert = ""
            if k_extreme_os:
                reversal_alert = kalman_ctx.get("double_extreme_oversold_reason", "")
                insights.insert(0, "🔥 Double Extreme Reversal: Harga tembus Lower BB & meregang di bawah Kalman, selling climax exhaustion.")
                confidence = min(95, confidence + 10)
            elif k_extreme_ob:
                reversal_alert = kalman_ctx.get("double_extreme_overbought_reason", "")
                insights.insert(0, "⚠️ Double Extreme Overbought: Harga tembus Upper BB & meregang di atas Kalman, buying exhaustion.")
                confidence = max(20, confidence - 20)

            # Trailing Stop & Micro-Structure (Higher Low & Kalman)
            prev_hl = getattr(tech, "prev_higher_low", 0.0) or 0.0
            atr_val = getattr(tech, "atr_14", price * 0.02) or (price * 0.02)

            scalp_cands = []
            if prev_hl and 0 < prev_hl < price:
                scalp_cands.append(prev_hl)
            if k_est and 0 < (k_est - (atr_val * 0.5)) < price:
                scalp_cands.append(k_est - (atr_val * 0.5))
            scalp_cands.append(price * 0.985)
            valid_scalp = [s for s in scalp_cands if 0 < s < price]
            ts_scalp = max(valid_scalp) if valid_scalp else (support_price or price * 0.97)

            swing_cands = []
            if k_lower and 0 < k_lower < price:
                swing_cands.append(k_lower)
            if support_price and 0 < support_price < price:
                swing_cands.append(support_price)
            swing_cands.append(price * 0.95)
            valid_swing = [s for s in swing_cands if 0 < s < price]
            ts_swing = max(valid_swing) if valid_swing else (price * 0.95)

            pb_status = ""
            if phase in (DowPhase.DISTRIBUTION, DowPhase.MARKDOWN):
                pb_status = "TIDAK BERLAKU (Fase Distribusi / Markdown — Fokus Proteksi Modal)"
            elif k_extreme_os:
                pb_status = "DOUBLE EXTREME REVERSAL (Tembus Lower BB + Stretch Kalman)"
            elif pams.get("is_heavy_dump"):
                pb_status = "HEAVY DUMP (Tekanan Jual Masif — Dilarang Beli)"
            elif pams.get("is_red_candle") and not pams.get("is_pullback_confirmed"):
                pb_status = f"BELUM TERKONFIRMASI (Ada peluang beli jika bertahan > Rp {support_price:,.0f} & volume surut)"
            elif pams.get("has_rejection_wick"):
                pb_status = "TERKONFIRMASI (Rejection Support Terdeteksi)"

            return DowScreenResult(
                ticker=ticker,
                name=name,
                price=price,
                change_pct=change_pct,
                phase=phase,
                grade=grade,
                confidence=confidence,
                streak=streak,
                smart_money_net=sm_net,
                retail_net=retail_net,
                foreign_net=foreign_net,
                acc_days=acc_days,
                dist_days=dist_days,
                total_days=self.days if has_broker else 0,
                cr3=cr3_val,
                bandar_avg=bandar_avg_val,
                price_diff_pct=price_diff_val,
                cmf_20=cmf_val,
                cmf_signal=cmf_sig,
                rsi=rsi_val,
                macd_bullish=macd_bullish,
                trend=trend_str,
                flow_score=flow_score,
                markup_score=markup_score,
                top_buyer=top_buyer,
                top_seller=top_seller,
                top_buyers_list=top_buyers_list,
                top_sellers_list=top_sellers_list,
                cap_category=cap_category,
                breakout_price=breakout_price,
                support_price=support_price,
                vol_spike_ratio=vol_ratio_5d,
                insights=insights,
                kalman_est=k_est,
                kalman_release=bool(getattr(tech, "kalman_release", False)) if tech else False,
                kalman_upper=k_upper,
                kalman_lower=k_lower,
                kalman_stretch_pct=k_stretch,
                kalman_regime=k_regime,
                churning_warning=k_churning,
                churning_reason=k_churn_rsn,
                double_extreme_oversold=k_extreme_os,
                double_extreme_overbought=k_extreme_ob,
                reversal_alert=reversal_alert,
                prev_higher_low=prev_hl,
                trailing_stop_scalp=ts_scalp,
                trailing_stop_swing=ts_swing,
                pullback_status=pb_status,
            )

        except Exception as e:
            log.warning(f"Error analyzing {ticker} for Dow Phase: {e}")
            return None

    # ─── Batch Scanning ──────────────────────────────────────────

    async def scan(
        self,
        universe: str = "lq45",
        max_per_phase: int = 5,
    ) -> DowScreenReport:
        """
        Scan universe dan kelompokkan hasil ke 4 fase Dow.
        """
        from pulse.core.data.market_scanner import MarketUniverseScanner
        from pulse.core.screener import StockScreener, StockUniverse

        univ_lower = universe.lower().strip()

        # 1. Custom ticker list
        if "," in universe or (not univ_lower in ["lq45", "idx80", "popular", "all", "gems", "smallcap", "midcap", "semua", "trending", "stockbit", "hot", "movers", "anomali_val", "anomali_value", "anomali_freq", "anomali_vol", "anomali", "anomalies"] and len(universe.split()) > 1):
            custom_tickers = [t.strip().upper() for t in universe.replace(",", " ").split() if t.strip()]
            tickers = custom_tickers
            universe_label = f"CUSTOM ({len(tickers)} saham)"

        # 2. Trending Stocks (Stockbit / Top Turnover Market Heat)
        elif univ_lower in ["trending", "stockbit", "hot", "movers"]:
            tickers = await MarketUniverseScanner.fetch_trending_stocks(limit=40)
            universe_label = f"TRENDING STOCKBIT / LIVE MARKET HEAT ({len(tickers)} saham)"

        # 3. Anomaly Value vs 20-Day (> 1.5x Turnover Spike)
        elif univ_lower in ["anomali_val", "anomali_value", "val_spike", "valuespike"]:
            tickers = await MarketUniverseScanner.fetch_anomaly_value(limit=40)
            universe_label = f"ANOMALI VALUE vs 20-DAY SPIKE ({len(tickers)} saham)"

        # 4. Anomaly Frequency / Volume vs 20-Day (> 1.8x Activity Spike)
        elif univ_lower in ["anomali_freq", "anomali_vol", "freq_spike", "vol_spike"]:
            tickers = await MarketUniverseScanner.fetch_anomaly_frequency_volume(limit=40)
            universe_label = f"ANOMALI FREQ/VOL vs 20-DAY SPIKE ({len(tickers)} saham)"

        # 5. Combined Anomalies (Value + Frequency)
        elif univ_lower in ["anomali", "anomalies", "spikes"]:
            t_val = await MarketUniverseScanner.fetch_anomaly_value(limit=25)
            t_vol = await MarketUniverseScanner.fetch_anomaly_frequency_volume(limit=25)
            tickers = list(dict.fromkeys(t_val + t_vol))
            universe_label = f"MARKET ANOMALIES (Value + Freq 20-Day) ({len(tickers)} saham)"

        # 6. Hidden Gems / Small-Mid Cap
        elif univ_lower in ["gems", "smallcap", "midcap", "secondliner"]:
            screener = StockScreener(universe_type=StockUniverse.POPULAR)
            lq45_set = set(screener.LQ45)
            non_lq45 = [t for t in screener.universe if t not in lq45_set]
            extra_gems = ["PSAB", "DOID", "BREN", "CUAN", "AMMN", "AUTO", "DSNG", "TAPG", "MAPA", "MIDI", "HEAL", "KIJA", "BEST", "COIN", "DOOH", "KETR", "BWPT"]
            tickers = list(dict.fromkeys(non_lq45 + extra_gems))
            universe_label = f"HIDDEN GEMS / SMALL-MID CAP ({len(tickers)} saham)"

        # 7. Standard Universes
        else:
            universe_map = {
                "lq45": StockUniverse.LQ45,
                "idx80": StockUniverse.IDX80,
                "popular": StockUniverse.POPULAR,
                "all": StockUniverse.ALL,
                "semua": StockUniverse.ALL,
            }
            universe_type = universe_map.get(univ_lower, StockUniverse.LQ45)
            screener = StockScreener(universe_type=universe_type)
            tickers = screener.universe
            universe_label = universe.upper()

        report = DowScreenReport(
            universe_name=universe_label,
            total_scanned=len(tickers),
        )

        sem = asyncio.Semaphore(8)

        async def _bounded_analyze(ticker_symbol: str):
            async with sem:
                try:
                    return await self.analyze_ticker(ticker_symbol)
                except Exception as e:
                    log.debug(f"Skipping {ticker_symbol} in Dow scan: {e}")
                    return None

        results = await asyncio.gather(*[_bounded_analyze(t) for t in tickers], return_exceptions=False)

        for result in results:
            if not result:
                continue

            if result.phase == DowPhase.ACCUMULATION:
                report.accumulation.append(result)
            elif result.phase == DowPhase.MARKUP:
                report.markup.append(result)
            elif result.phase == DowPhase.DISTRIBUTION:
                report.distribution.append(result)
            elif result.phase == DowPhase.MARKDOWN:
                report.markdown.append(result)
            else:
                report.neutral.append(result)

        # Sort each bucket by confidence descending
        report.accumulation.sort(key=lambda r: r.confidence, reverse=True)
        report.markup.sort(key=lambda r: r.confidence, reverse=True)
        report.distribution.sort(key=lambda r: r.confidence, reverse=True)
        report.markdown.sort(key=lambda r: r.confidence, reverse=True)

        # Trim to max_per_phase
        report.accumulation = report.accumulation[:max_per_phase]
        report.markup = report.markup[:max_per_phase]
        report.distribution = report.distribution[:max_per_phase]
        report.markdown = report.markdown[:max_per_phase]

        return report

    async def scan_phase(
        self,
        universe: str = "lq45",
        phase: DowPhase = DowPhase.ACCUMULATION,
        max_results: int = 10,
    ) -> list[DowScreenResult]:
        """Scan hanya untuk fase tertentu."""
        report = await self.scan(universe, max_per_phase=max_results)

        phase_map = {
            DowPhase.ACCUMULATION: report.accumulation,
            DowPhase.MARKUP: report.markup,
            DowPhase.DISTRIBUTION: report.distribution,
            DowPhase.MARKDOWN: report.markdown,
            DowPhase.NEUTRAL: report.neutral,
        }

        return phase_map.get(phase, [])

    # ─── Formatting Delegation ───────────────────────────────────

    def format_report(self, report: DowScreenReport) -> str:
        return format_report(report)

    def format_single(self, result: DowScreenResult) -> str:
        return format_single(result)

    def format_phase_scan(self, results: list[DowScreenResult], phase: DowPhase) -> str:
        return format_phase_scan(results, phase)

    def _format_result_line(self, r: DowScreenResult) -> str:
        return format_result_line(r)

    @staticmethod
    def days_label(acc: int, dist: int, total: int) -> str:
        return days_label(acc, dist, total)
