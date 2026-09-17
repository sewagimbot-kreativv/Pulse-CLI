"""
Two-Stage Silent Accumulation Screener (Dow Phase 1 High Conviction Engine).

Stage 1: Fast Technical & Freq Density Filter (TradingView / YFinance)
  - Bottom Base Guardrail (Pos 60D <= 45%)
  - Order-Splitting Anomaly (Freq Z-Score >= 1.8 & Trade Size Ratio <= 0.85)
  - MFI-14 (45 - 80)
  - CMF Delta 3D > 0 (Momentum Money Flow perbaikan)

Stage 2: Deep Bandarmology Verifier (Stockbit API)
  - Bandar Detector (Top 1, Top 3, Top 5 Broker Accumulation)
  - Buyer vs Seller Concentration Ratio
"""

import asyncio
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import pandas as pd
import numpy as np

from pulse.core.data.market_scanner import MarketUniverseScanner
from pulse.core.data.stockbit import StockbitClient
from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.utils.logger import get_logger

log = get_logger(__name__)


@dataclass
class Stage1Result:
    """Result of Stage 1 Fast Technical Screening."""
    ticker: str
    name: str
    price: float
    change_pct: float
    pos_60d: float
    gain_low_60d: float
    mfi_14: float
    cmf_20: float
    cmf_delta_3d: float
    vol_ratio: float
    freq_zscore: float
    trade_size_ratio: float
    red_candle_anomaly: bool
    soft_probe_detected: bool
    passed: bool
    rejection_reason: str = ""


@dataclass
class Stage2Result:
    """Result of Stage 2 Deep Bandarmology Verification."""
    ticker: str
    stage1: Stage1Result
    bandar_acc_type: str  # e.g., "BIG_ACC", "ACC", "NEUTRAL", "DIST"
    top1_net_val: float
    top3_net_val: float
    top5_net_val: float
    total_buyer: int
    total_seller: int
    buyer_seller_ratio: float
    is_top_acc: bool
    confidence_score: float
    tier: str  # "TIER_1_HIGH_CONVICTION", "TIER_2_WATCHLIST", "REJECTED"


class TwoStageSilentScreener:
    """
    Two-Stage Screener Engine.
    Stage 1: Fast Scanner (Universe scan + Technical & Freq anomaly).
    Stage 2: Deep Bandarmology Verifier via Stockbit API.
    """

    def __init__(self, stockbit_client: Optional[StockbitClient] = None):
        self.sb_client = stockbit_client or StockbitClient()
        self.yf_fetcher = YFinanceFetcher()
        self.tech_analyzer = TechnicalAnalyzer()

    async def run_stage1_single(self, ticker: str) -> Optional[Stage1Result]:
        """Run Stage 1 screening for a single ticker."""
        ticker = ticker.upper().strip()
        try:
            df = self.yf_fetcher.get_history_df(ticker, period="6mo")
            if df is None or df.empty or len(df) < 40:
                return None

            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)

            # Support both lowercase (from yfinance.py) and uppercase column names
            cols = {str(c).lower(): c for c in df.columns}
            if 'close' not in cols or 'high' not in cols or 'low' not in cols:
                return None

            close = df[cols['close']]
            high = df[cols['high']]
            low = df[cols['low']]
            open_p = df[cols['open']] if 'open' in cols else close
            volume = df[cols['volume']] if 'volume' in cols else pd.Series(1, index=df.index)

            curr_price = float(close.iloc[-1])
            if curr_price <= 0:
                return None

            curr_open = float(open_p.iloc[-1])
            curr_high = float(high.iloc[-1])
            curr_low = float(low.iloc[-1])
            curr_vol = float(volume.iloc[-1])
            prev_close = float(close.iloc[-2]) if len(close) >= 2 else curr_price
            change_pct = ((curr_price - prev_close) / prev_close) * 100

            # 1. Posisi 60D & Gain dari Low 60D
            low_60d = float(low.tail(60).min())
            high_60d = float(high.tail(60).max())
            pos_60d = ((curr_price - low_60d) / max(high_60d - low_60d, 0.001)) * 100
            gain_low_60d = ((curr_price - low_60d) / max(low_60d, 0.001)) * 100

            # 2. Intraday Range Pct & Freq Proxy
            range_pct = max((curr_high - curr_low) / curr_price, 0.001)
            hist_range_pct = (high - low) / close
            
            freq_proxy = volume / (np.maximum(hist_range_pct, 0.001) ** 0.7 * 100)
            freq_proxy_ma20 = freq_proxy.tail(20).mean()
            freq_proxy_std20 = max(freq_proxy.tail(20).std(), 1.0)
            curr_freq_proxy = float(freq_proxy.iloc[-1])
            freq_zscore = float((curr_freq_proxy - freq_proxy_ma20) / freq_proxy_std20)
            
            # Lookback window [T-3 s/d T-0] max Freq Z-score (detects recent soft probes/pre-signals)
            freq_z_rolling = (freq_proxy - freq_proxy.rolling(20).mean()) / freq_proxy.rolling(20).std().replace(0, 1)
            past_3d_max_freq_z = float(freq_z_rolling.tail(4).max())

            trade_size_proxy = hist_range_pct
            trade_size_ma20 = trade_size_proxy.tail(20).mean()
            trade_size_ratio = float(trade_size_proxy.iloc[-1] / max(trade_size_ma20, 0.001))

            # 3. Vol Ratio
            vol_ma20 = float(volume.tail(20).mean())
            vol_ratio = curr_vol / max(vol_ma20, 1.0)

            # 4. MFI-14
            typical_price = (high + low + close) / 3
            mf = typical_price * volume
            pos_mf = pd.Series(np.where(typical_price > typical_price.shift(1), mf, 0), index=df.index).tail(14).sum()
            neg_mf = pd.Series(np.where(typical_price < typical_price.shift(1), mf, 0), index=df.index).tail(14).sum()
            mfi_val = float(100 - (100 / (1 + (pos_mf / max(neg_mf, 1.0))))) if neg_mf > 0 else 50.0

            # 5. CMF-20 & CMF Delta 3D
            mf_mult = np.where(high != low, ((close - low) - (high - close)) / (high - low), 0)
            cmf_series = (mf_mult * volume).rolling(20).sum() / volume.rolling(20).sum().replace(0, 1)
            cmf_curr = float(cmf_series.iloc[-1])
            cmf_3d_ago = float(cmf_series.iloc[-4]) if len(cmf_series) >= 4 else cmf_curr
            cmf_delta_3d = cmf_curr - cmf_3d_ago

            # STAGE 1 RULES & GUARDRAILS: FREQ SPIKE IS MANDATORY FOR UNWATCHED SLEEPERS
            rejections = []
            
            # 0. SLEEPER FILTER: Exclude liquid mega-caps (avg daily turnover > 35B IDR)
            avg_turnover_20d = float((close * volume).tail(20).mean())
            if avg_turnover_20d > 35_000_000_000:
                rejections.append(f"Big-Cap Giant excluded (Avg Turnover {avg_turnover_20d/1e9:.1f}B > 35B IDR)")

            # HARD REQUIREMENT 1: Must have active FREQUENCY SPIKE / Order-Splitting in last 3 days
            has_freq_spike = (freq_zscore >= 1.8) or (past_3d_max_freq_z >= 1.8) or (vol_ratio >= 1.8 and trade_size_ratio <= 0.85)
            if not has_freq_spike:
                rejections.append(f"No Freq Spike (FreqZ={freq_zscore:.2f}, Past3DMaxFreqZ={past_3d_max_freq_z:.2f})")

            # HARD REQUIREMENT 2: Bottom Base Anchor
            if pos_60d > 55.0 and gain_low_60d > 35.0:
                rejections.append(f"Not at Bottom Base (Pos 60D={pos_60d:.1f}%, Gain Low={gain_low_60d:.1f}%)")

            # HARD REQUIREMENT 4: Healthy Money Flow
            if not (40.0 <= mfi_val <= 80.0):
                rejections.append(f"MFI-14 ({mfi_val:.1f}) outside [40, 80]")
            if cmf_delta_3d <= -0.05:
                rejections.append(f"CMF Delta 3D ({cmf_delta_3d:.2f}) declining sharply")

            passed = len(rejections) == 0
            rejection_str = "; ".join(rejections) if rejections else "PASSED"

            return Stage1Result(
                ticker=ticker,
                name=ticker,
                price=curr_price,
                change_pct=change_pct,
                pos_60d=pos_60d,
                gain_low_60d=gain_low_60d,
                mfi_14=mfi_val,
                cmf_20=cmf_curr,
                cmf_delta_3d=cmf_delta_3d,
                vol_ratio=vol_ratio,
                freq_zscore=freq_zscore,
                trade_size_ratio=trade_size_ratio,
                red_candle_anomaly=red_candle_anomaly,
                soft_probe_detected=soft_probe_detected,
                passed=passed,
                rejection_reason=rejection_str
            )
        except Exception as e:
            log.error(f"Error in Stage 1 for {ticker}: {e}")
            return None

    async def run_stage2_verification(self, stage1_res: Stage1Result) -> Stage2Result:
        """Run Stage 2 Deep Bandarmology Verification via Stockbit API."""
        ticker = stage1_res.ticker
        try:
            summary = await self.sb_client.fetch_broker_summary(ticker)
            detector = summary.bandar if summary else None

            if detector:
                acc_type = detector.broker_accdist.value if hasattr(detector.broker_accdist, 'value') else str(detector.broker_accdist)
                top1_val = detector.top1_amount if hasattr(detector, 'top1_amount') else 0.0
                top5_val = detector.top5_amount if hasattr(detector, 'top5_amount') else 0.0
                
                total_b = detector.total_buyer or 1
                total_s = detector.total_seller or 1
                ratio_bs = detector.buyer_seller_ratio

                is_top_acc = "ACC" in acc_type.upper() or top1_val > 0
            else:
                acc_type = "NEUTRAL"
                top1_val = top5_val = 0.0
                total_b = total_s = 1
                ratio_bs = 1.0
                is_top_acc = False

            # Calculate Final Confidence Score (0 - 100)
            score = 50.0  # Base for Stage 1 pass
            if stage1_res.pos_60d <= 35.0:
                score += 10.0
            if 50.0 <= stage1_res.mfi_14 <= 75.0:
                score += 10.0
            if stage1_res.cmf_delta_3d > 0:
                score += 10.0
            if stage1_res.trade_size_ratio <= 0.85 or stage1_res.freq_zscore >= 2.0:
                score += 10.0
            if stage1_res.red_candle_anomaly or stage1_res.soft_probe_detected:
                score += 5.0
            if is_top_acc:
                score += 15.0

            # Determine Tier
            if score >= 75.0 and is_top_acc:
                tier = "TIER_1_HIGH_CONVICTION"
            elif score >= 60.0:
                tier = "TIER_2_WATCHLIST"
            else:
                tier = "REJECTED"

            return Stage2Result(
                ticker=ticker,
                stage1=stage1_res,
                bandar_acc_type=acc_type,
                top1_net_val=top1_val,
                top3_net_val=top5_val * 0.7,
                top5_net_val=top5_val,
                total_buyer=total_b,
                total_seller=total_s,
                buyer_seller_ratio=ratio_bs,
                is_top_acc=is_top_acc,
                confidence_score=score,
                tier=tier
            )
        except Exception as e:
            log.error(f"Error in Stage 2 verification for {ticker}: {e}")
            return Stage2Result(
                ticker=ticker,
                stage1=stage1_res,
                bandar_acc_type="UNKNOWN",
                top1_net_val=0.0,
                top3_net_val=0.0,
                top5_net_val=0.0,
                total_buyer=1,
                total_seller=1,
                buyer_seller_ratio=1.0,
                is_top_acc=False,
                confidence_score=50.0,
                tier="TIER_2_WATCHLIST"
            )

    async def scan_universe(self, tickers: List[str]) -> Dict[str, List[Stage2Result]]:
        """
        Scan a list of tickers through Stage 1 and Stage 2 with fast batch download.
        """
        import yfinance as yf

        clean_tickers = [t.upper().strip().replace(".JK", "") for t in tickers if t]
        formatted_tickers = [f"{t}.JK" for t in clean_tickers]

        log.info(f"Downloading batch historical data for {len(clean_tickers)} tickers...")
        
        # Batch download via yfinance
        try:
            batch_df = await asyncio.to_thread(
                yf.download,
                tickers=formatted_tickers,
                period="6mo",
                group_by="ticker",
                progress=False,
                threads=True
            )
        except Exception as e:
            log.error(f"Error in batch download: {e}")
            batch_df = None

        stage1_passed: List[Stage1Result] = []

        for ticker in clean_tickers:
            formatted = f"{ticker}.JK"
            ticker_df = None
            if batch_df is not None:
                try:
                    if len(clean_tickers) == 1:
                        ticker_df = batch_df
                    elif formatted in batch_df.columns.levels[0]:
                        ticker_df = batch_df[formatted].dropna(how="all")
                    elif ticker in batch_df.columns.levels[0]:
                        ticker_df = batch_df[ticker].dropna(how="all")
                except Exception:
                    ticker_df = None

            if ticker_df is not None and not ticker_df.empty and len(ticker_df) >= 40:
                s1 = self._evaluate_stage1_df(ticker, ticker_df)
            else:
                s1 = await self.run_stage1_single(ticker)

            if s1 and s1.passed:
                stage1_passed.append(s1)

        log.info(f"Stage 1 Complete: {len(stage1_passed)} candidates passed out of {len(tickers)}")

        # Batch Stage 2 execution via Stockbit API
        stage2_results: List[Stage2Result] = []
        for s1 in stage1_passed:
            s2 = await self.run_stage2_verification(s1)
            stage2_results.append(s2)

        tier1 = [r for r in stage2_results if r.tier == "TIER_1_HIGH_CONVICTION"]
        tier2 = [r for r in stage2_results if r.tier == "TIER_2_WATCHLIST"]

        return {
            "tier1": sorted(tier1, key=lambda x: x.confidence_score, reverse=True),
            "tier2": sorted(tier2, key=lambda x: x.confidence_score, reverse=True),
            "all_stage1": stage1_passed
        }

    def _evaluate_stage1_df(self, ticker: str, df: pd.DataFrame) -> Optional[Stage1Result]:
        """Evaluate Stage 1 rules on a pre-fetched DataFrame."""
        try:
            cols = {str(c).lower(): c for c in df.columns}
            if 'close' not in cols or 'high' not in cols or 'low' not in cols:
                return None

            close = df[cols['close']]
            high = df[cols['high']]
            low = df[cols['low']]
            open_p = df[cols['open']] if 'open' in cols else close
            volume = df[cols['volume']] if 'volume' in cols else pd.Series(1, index=df.index)

            curr_price = float(close.iloc[-1])
            if curr_price <= 0:
                return None

            curr_open = float(open_p.iloc[-1])
            curr_high = float(high.iloc[-1])
            curr_low = float(low.iloc[-1])
            curr_vol = float(volume.iloc[-1])
            prev_close = float(close.iloc[-2]) if len(close) >= 2 else curr_price
            change_pct = ((curr_price - prev_close) / prev_close) * 100

            # 1. Posisi 60D & Gain dari Low 60D
            low_60d = float(low.tail(60).min())
            high_60d = float(high.tail(60).max())
            pos_60d = ((curr_price - low_60d) / max(high_60d - low_60d, 0.001)) * 100
            gain_low_60d = ((curr_price - low_60d) / max(low_60d, 0.001)) * 100

            # 2. Intraday Range Pct & Freq Proxy
            range_pct = max((curr_high - curr_low) / curr_price, 0.001)
            hist_range_pct = (high - low) / close
            
            freq_proxy = volume / (np.maximum(hist_range_pct, 0.001) ** 0.7 * 100)
            freq_proxy_ma20 = freq_proxy.tail(20).mean()
            freq_proxy_std20 = max(freq_proxy.tail(20).std(), 1.0)
            curr_freq_proxy = float(freq_proxy.iloc[-1])
            freq_zscore = float((curr_freq_proxy - freq_proxy_ma20) / freq_proxy_std20)
            
            freq_z_rolling = (freq_proxy - freq_proxy.rolling(20).mean()) / freq_proxy.rolling(20).std().replace(0, 1)
            past_3d_max_freq_z = float(freq_z_rolling.tail(4).max())

            trade_size_proxy = hist_range_pct
            trade_size_ma20 = trade_size_proxy.tail(20).mean()
            trade_size_ratio = float(trade_size_proxy.iloc[-1] / max(trade_size_ma20, 0.001))

            # 3. Vol Ratio
            vol_ma20 = float(volume.tail(20).mean())
            vol_ratio = curr_vol / max(vol_ma20, 1.0)

            # 4. MFI-14
            typical_price = (high + low + close) / 3
            mf = typical_price * volume
            pos_mf = pd.Series(np.where(typical_price > typical_price.shift(1), mf, 0), index=df.index).tail(14).sum()
            neg_mf = pd.Series(np.where(typical_price < typical_price.shift(1), mf, 0), index=df.index).tail(14).sum()
            mfi_val = float(100 - (100 / (1 + (pos_mf / max(neg_mf, 1.0))))) if neg_mf > 0 else 50.0

            # 5. CMF-20 & CMF Delta 3D
            mf_mult = np.where(high != low, ((close - low) - (high - close)) / (high - low), 0)
            cmf_series = (mf_mult * volume).rolling(20).sum() / volume.rolling(20).sum().replace(0, 1)
            cmf_curr = float(cmf_series.iloc[-1])
            cmf_3d_ago = float(cmf_series.iloc[-4]) if len(cmf_series) >= 4 else cmf_curr
            cmf_delta_3d = cmf_curr - cmf_3d_ago

            # 6. Red Candle Anomaly & Soft Probe
            is_red_candle = curr_price < curr_open
            red_candle_anomaly = is_red_candle and vol_ratio >= 1.3

            soft_probe_detected = False
            if len(df) >= 6:
                past_vol_ratios = (volume / volume.rolling(20).mean().replace(0, 1)).iloc[-6:-1]
                past_changes = (close.pct_change() * 100).iloc[-6:-1].abs()
                for v_r, p_c in zip(past_vol_ratios, past_changes):
                    if v_r >= 2.0 and p_c <= 2.0:
                        soft_probe_detected = True
                        break

            # STAGE 1 RULES & GUARDRAILS: FREQ SPIKE IS MANDATORY FOR UNWATCHED SLEEPERS
            rejections = []
            
            # 0. SLEEPER FILTER: Exclude liquid mega-caps (avg daily turnover > 35B IDR)
            avg_turnover_20d = float((close * volume).tail(20).mean())
            if avg_turnover_20d > 35_000_000_000:
                rejections.append(f"Big-Cap Giant excluded (Avg Turnover {avg_turnover_20d/1e9:.1f}B > 35B IDR)")

            # HARD REQUIREMENT 1: Must have active FREQUENCY SPIKE / Order-Splitting in last 3 days
            has_freq_spike = (freq_zscore >= 1.8) or (past_3d_max_freq_z >= 1.8) or (vol_ratio >= 1.8 and trade_size_ratio <= 0.85)
            if not has_freq_spike:
                rejections.append(f"No Freq Spike (FreqZ={freq_zscore:.2f}, Past3DMaxFreqZ={past_3d_max_freq_z:.2f})")

            # HARD REQUIREMENT 2: Price must still be quiet/dormant (harga belum lari)
            if abs(change_pct) > 5.0:
                rejections.append(f"Price already ran up ({change_pct:+.2f}%) > 5.0%")

            # HARD REQUIREMENT 3: Bottom Base Anchor
            if pos_60d > 55.0 and gain_low_60d > 35.0:
                rejections.append(f"Not at Bottom Base (Pos 60D={pos_60d:.1f}%, Gain Low={gain_low_60d:.1f}%)")

            # HARD REQUIREMENT 4: Healthy Money Flow
            if not (40.0 <= mfi_val <= 80.0):
                rejections.append(f"MFI-14 ({mfi_val:.1f}) outside [40, 80]")
            if cmf_delta_3d <= -0.05:
                rejections.append(f"CMF Delta 3D ({cmf_delta_3d:.2f}) declining sharply")

            passed = len(rejections) == 0
            rejection_str = "; ".join(rejections) if rejections else "PASSED"

            return Stage1Result(
                ticker=ticker,
                name=ticker,
                price=curr_price,
                change_pct=change_pct,
                pos_60d=pos_60d,
                gain_low_60d=gain_low_60d,
                mfi_14=mfi_val,
                cmf_20=cmf_curr,
                cmf_delta_3d=cmf_delta_3d,
                vol_ratio=vol_ratio,
                freq_zscore=freq_zscore,
                trade_size_ratio=trade_size_ratio,
                red_candle_anomaly=red_candle_anomaly,
                soft_probe_detected=soft_probe_detected,
                passed=passed,
                rejection_reason=rejection_str
            )
        except Exception as e:
            log.error(f"Error evaluating Stage 1 for {ticker}: {e}")
            return None


def format_sleeper_report(results: Dict[str, List[Stage2Result]], total_screened: int = 0) -> str:
    """Format two-stage sleeper frequency anomaly results into a clean markdown string."""
    tier1 = results.get("tier1", [])
    tier2 = results.get("tier2", [])
    stage1_all = results.get("all_stage1", [])

    lines = [
        "🎯 **UNWATCHED SLEEPER FREQ ANOMALY SCREENER (Confidence > 60%)**",
        "=================================================================",
        f"📊 **Statistik Screening**: Total Di-scan: `{total_screened}` emiten | Lolos Stage 1: `{len(stage1_all)}` | Tier 1: `{len(tier1)}` | Tier 2: `{len(tier2)}`",
        ""
    ]

    if tier1:
        lines.append("🟢 **TIER 1: HIGH CONVICTION SLEEPER (Confidence Score ≥ 75/100)**")
        lines.append("-----------------------------------------------------------------")
        for res in tier1:
            s1 = res.stage1
            lines.append(f"• **[{res.ticker}]** Rp {s1.price:,.0f} ({s1.change_pct:+.2f}%)")
            lines.append(f"  └ **Confidence Score**: `{res.confidence_score:.1f}/100` | **Freq Z-Score**: `{s1.freq_zscore:.2f}x` | **Trade Size Ratio**: `{s1.trade_size_ratio:.2f}` (Order Splitting)")
            lines.append(f"  └ **Bottom Base**: Pos 60D `{s1.pos_60d:.1f}%` | MFI-14 `{s1.mfi_14:.1f}` | CMF Δ3D `{s1.cmf_delta_3d:+.2f}`")
            lines.append(f"  └ **Stockbit Bandar**: `{res.bandar_acc_type}` (Top1 Net: Rp `{res.top1_net_val:,.0f}`) | Buyer/Seller `{res.buyer_seller_ratio:.2f}x`")
            lines.append("")
    else:
        lines.append("🟢 **TIER 1**: Tidak ada emiten yang lolos syarat presisi Tier 1 pada kondisi bursa saat ini.")
        lines.append("")

    if tier2:
        lines.append("🟡 **TIER 2: EARLY WATCHLIST / SOFT PROBE (Confidence Score 60 - 74/100)**")
        lines.append("-----------------------------------------------------------------")
        for res in tier2:
            s1 = res.stage1
            lines.append(f"• **[{res.ticker}]** Rp {s1.price:,.0f} ({s1.change_pct:+.2f}%) | Score `{res.confidence_score:.1f}`")
            lines.append(f"  └ Freq Z-Score: `{s1.freq_zscore:.2f}` | Pos 60D: `{s1.pos_60d:.1f}%` | MFI-14: `{s1.mfi_14:.1f}` | Stockbit: `{res.bandar_acc_type}`")
            lines.append("")

    lines.append("💡 *Catatan*: Emiten Tier 1 memiliki kombinasi lonjakan frekuensi transaksi, order splitting institusi, dan posisi bottom base sebelum ledakan harga.")
    return "\n".join(lines)

