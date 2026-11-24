"""Technical analysis engine."""

from datetime import datetime
from typing import Any

import pandas as pd

try:
    from ta.momentum import RSIIndicator, StochasticOscillator
    from ta.trend import MACD, EMAIndicator, SMAIndicator
    from ta.volatility import AverageTrueRange, BollingerBands
    from ta.volume import MFIIndicator

    HAS_TA = True
except ImportError:
    HAS_TA = False

from pulse.core.analysis.kalman import calculate_kalman_corridor, evaluate_kalman_structure
from pulse.core.analysis.volume_flow import analyze_volume_flow
from pulse.core.config import settings
from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.models import SignalType, TechnicalIndicators, TrendType
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class TechnicalAnalyzer:
    """Technical analysis engine using ta library."""

    def __init__(self):
        """Initialize technical analyzer."""
        self.fetcher = YFinanceFetcher()
        self.settings = settings.analysis
        # E9: memo per analyzer — technical dipanggil ulang oleh bandarmology,
        # scalper radar, dan orchestrator. Satu instance ⇒ satu hitung per df.
        self._analyze_memo: dict[tuple, Any] = {}

    async def analyze(
        self,
        ticker: str,
        period: str = "1y",
        df: Any = None,
    ) -> TechnicalIndicators | None:
        """
        Perform full technical analysis on a stock.

        Args:
            ticker: Stock ticker
            period: Historical data period
            df: Pre-fetched historical DataFrame (Calculate Once, Consume Everywhere)

        Returns:
            TechnicalIndicators object or None
        """
        if not HAS_TA:
            log.error("ta library not installed. Run: pip install ta")
            return None

        # E9: memo kunci identitas df (atau period bila fetch sendiri).
        memo_key = (ticker, period, id(df) if df is not None else None)
        if memo_key in self._analyze_memo:
            return self._analyze_memo[memo_key]

        # Get historical data only if not provided
        if df is None:
            df = self.fetcher.get_history_df(ticker, period)

        if df is None or df.empty or len(df) < 14:
            log.warning(f"Insufficient data available for {ticker} (minimum 14 bars required)")
            self._analyze_memo[memo_key] = None
            return None

        try:
            result = self._calculate_indicators(ticker, df)
        except Exception as e:
            log.error(f"Error calculating indicators for {ticker}: {e}")
            result = None
        if len(self._analyze_memo) > 200:
            self._analyze_memo.clear()
        self._analyze_memo[memo_key] = result
        return result

    def _calculate_indicators(
        self,
        ticker: str,
        df: pd.DataFrame,
    ) -> TechnicalIndicators:
        """Calculate all technical indicators."""
        # Ensure we have the required columns
        df = df.copy()

        # Get latest values
        close = df["close"]
        high = df["high"]
        low = df["low"]
        volume = df["volume"]

        latest_close = float(close.iloc[-1])

        # === Trend Indicators ===

        # SMA
        sma_20 = SMAIndicator(close, window=20).sma_indicator().iloc[-1]
        sma_50 = SMAIndicator(close, window=50).sma_indicator().iloc[-1]
        sma_200 = (
            SMAIndicator(close, window=200).sma_indicator().iloc[-1] if len(df) >= 200 else None
        )

        # EMA
        ema_9 = EMAIndicator(close, window=9).ema_indicator().iloc[-1]
        ema_21 = EMAIndicator(close, window=21).ema_indicator().iloc[-1]
        ema_55 = EMAIndicator(close, window=55).ema_indicator().iloc[-1] if len(df) >= 55 else None

        # === Momentum Indicators ===

        # RSI
        rsi = RSIIndicator(close, window=14)
        rsi_14 = float(rsi.rsi().iloc[-1])

        # MACD
        macd_indicator = MACD(close)
        macd_val = float(macd_indicator.macd().iloc[-1])
        macd_signal = float(macd_indicator.macd_signal().iloc[-1])
        macd_histogram = float(macd_indicator.macd_diff().iloc[-1])

        # Stochastic
        stoch = StochasticOscillator(high, low, close)
        stoch_k = float(stoch.stoch().iloc[-1])
        stoch_d = float(stoch.stoch_signal().iloc[-1])

        # === Volatility Indicators ===

        # Bollinger Bands
        bb = BollingerBands(close, window=20, window_dev=2)
        bb_upper = float(bb.bollinger_hband().iloc[-1])
        bb_middle = float(bb.bollinger_mavg().iloc[-1])
        bb_lower = float(bb.bollinger_lband().iloc[-1])
        bb_width = float(bb.bollinger_wband().iloc[-1])

        # ATR
        atr = AverageTrueRange(high, low, close, window=14)
        atr_14 = float(atr.average_true_range().iloc[-1])

        # === Volume Indicators ===

        # Run 3: OBV/VPD bersumber dari modul kanonik volume_flow.
        # Label obv_trend dipertahankan agar kontrak verdict lama tetap hijau.
        vf = analyze_volume_flow(df)
        obv_val = float(vf["obv"])
        obv_trend = str(vf["obv_trend"])

        price_5d = float(close.iloc[-6]) if len(close) >= 6 else float(close.iloc[0])
        price_up_5d = latest_close > price_5d

        # MFI
        mfi = MFIIndicator(high, low, close, volume, window=14)
        mfi_14 = float(mfi.money_flow_index().iloc[-1])

        # CMF (Chaikin Money Flow 20-period)
        cmf_20 = None
        cmf_signal = "Neutral"
        try:
            from ta.volume import ChaikinMoneyFlowIndicator
            cmf_ind = ChaikinMoneyFlowIndicator(high, low, close, volume, window=20)
            cmf_val = cmf_ind.chaikin_money_flow().iloc[-1]
            if pd.notna(cmf_val):
                cmf_20 = round(float(cmf_val), 4)
        except Exception:
            try:
                high_low = (high - low).replace(0, 1e-6)
                mf_multiplier = ((close - low) - (high - close)) / high_low
                mf_volume = mf_multiplier * volume
                cmf_series = mf_volume.rolling(window=20).sum() / volume.rolling(window=20).sum()
                if pd.notna(cmf_series.iloc[-1]):
                    cmf_20 = round(float(cmf_series.iloc[-1]), 4)
            except Exception:
                pass

        if cmf_20 is not None:
            if cmf_20 > 0.15:
                cmf_signal = "Massive Inflow"
            elif cmf_20 > 0:
                cmf_signal = "Stealth Inflow"
            elif cmf_20 < -0.15:
                cmf_signal = "Massive Outflow"
            else:
                cmf_signal = "Outflow"

        # Volume SMA & Dynamic Volume Ratio
        volume_sma = float(SMAIndicator(volume.astype(float), window=20).sma_indicator().iloc[-1])
        latest_vol = float(volume.iloc[-1])
        volume_ratio = round(latest_vol / volume_sma, 2) if volume_sma > 0 else 1.0

        # === VWAP (Rolling 20-sesi, anchored) ===
        # Typical price × volume / total volume. Dipakai untuk SL struktural &
        # filter intraday (sebelumnya field `vwap` kosong → bug laten).
        try:
            window = min(20, len(df))
            tp_series = (high.tail(window) + low.tail(window) + close.tail(window)) / 3.0
            vol_window = volume.tail(window).astype(float)
            total_vol = float(vol_window.sum())
            vwap = float((tp_series * vol_window).sum() / total_vol) if total_vol > 0 else None
        except Exception:
            vwap = None

        if volume_ratio >= 2.0:
            volume_spike = f"Spike Masif ({volume_ratio:.1f}x)"
        elif volume_ratio >= 1.3:
            volume_spike = f"Volume Tinggi ({volume_ratio:.1f}x)"
        elif volume_ratio >= 0.8:
            volume_spike = f"Volume Normal ({volume_ratio:.1f}x)"
        else:
            volume_spike = f"Volume Kering ({volume_ratio:.1f}x)"

        # === Negative Factors Confluence (Anti-Retail Trap Guardrail) ===
        negative_factors = []
        if cmf_20 is not None and cmf_20 < -0.05:
            negative_factors.append(f"CMF Outflow ({cmf_20:+.2f})")
        if "Bearish Divergence" in obv_trend or "Outflow" in obv_trend:
            negative_factors.append("OBV Bearish Divergence")
        if mfi_14 is not None and (mfi_14 < 45 or (price_up_5d and mfi_14 < 50)):
            negative_factors.append(f"MFI Weak ({mfi_14:.1f})")
        if macd_val is not None and macd_signal is not None and macd_val < macd_signal:
            negative_factors.append("MACD Bearish Cross")
        if sma_20 and latest_close < sma_20:
            negative_factors.append("Price Below SMA20")
        if rsi_14 and rsi_14 >= 72:
            negative_factors.append(f"RSI Overbought ({rsi_14:.1f})")

        # Tiered Veto Logic:
        # >= 3 faktor negatif aktif bersamaan -> VETO AVOID mutlak
        # Jika hanya CMF negatif sendirian -> WARNING (Caution)
        if len(negative_factors) >= 3:
            confluence_veto = "AVOID"
        elif cmf_20 is not None and cmf_20 < -0.05:
            confluence_veto = "WARNING"
        else:
            confluence_veto = "NONE"

        # === Support/Resistance & Micro Structure (Previous Higher Low) ===
        support_1, support_2, resistance_1, resistance_2 = self._calculate_support_resistance(df)
        prev_higher_low = self._calculate_higher_low(df)

        # === Fibonacci Retracement & Extension (60-day swing) ===
        swing_window = min(len(df), 60)
        swing_df = df.tail(swing_window)
        swing_high = float(swing_df["high"].max())
        swing_low = float(swing_df["low"].min())
        swing_range = max(1.0, swing_high - swing_low)

        fib_382 = swing_low + (swing_range * 0.382)
        fib_500 = swing_low + (swing_range * 0.500)
        fib_618 = swing_low + (swing_range * 0.618)
        fib_786 = swing_low + (swing_range * 0.786)
        fib_100 = swing_high
        fib_127 = swing_low + (swing_range * 1.272)
        fib_161 = swing_low + (swing_range * 1.618)

        # === Kalman Filter Zero-Lag State & Dynamic Corridor ===
        kalman_info = None
        kalman_sl = None
        try:
            if "close" in df.columns:
                kalman_info = calculate_kalman_corridor(df["close"].values)
                if kalman_info and kalman_info.get("estimate"):
                    k_est = kalman_info["estimate"]
                    k_buffer = (atr_14 or (k_est * 0.02)) * 0.5
                    kalman_sl = round(k_est - k_buffer, 1)
        except Exception as e:
            log.debug(f"Kalman calculation skipped: {e}")

        # === Guardrail struktur: harga vs garis Kalman
        # (pengganti deadcross MA21<=MA50 yang lagging) ===
        k_struct = evaluate_kalman_structure(latest_close, kalman_info)
        kalman_fv = k_struct["fair_value"]
        kalman_stretch_pct = k_struct["stretch_pct"]
        kalman_structure_ok = k_struct["price_above"]
        structure_guardrail = "KALMAN" if k_struct["available"] else "MA_FALLBACK"

        # === Candlestick Micro-Structure & Pullback Confirmation ===
        is_pullback_confirmed = False
        is_heavy_dump = False
        is_healthy_pullback = False
        # === Determine Trend and Signal with Confluence Veto ===
        # Kalman reclaim: veto absolut diturunkan untuk trend/sinyal;
        # field confluence_veto mentah tetap dipertahankan untuk audit.
        effective_veto = (
            "WARNING" if (confluence_veto == "AVOID" and kalman_structure_ok) else confluence_veto
        )
        trend = self._determine_trend(
            latest_close, sma_20, sma_50, sma_200, ema_9, ema_21, confluence_veto=effective_veto, kalman_info=kalman_info
        )
        signal = self._determine_signal(
            rsi_14, macd_val, macd_signal, stoch_k, stoch_d, latest_close, bb_upper, bb_lower, trend,
            confluence_veto=effective_veto, cmf_20=cmf_20
        )

        # =========================================================================
        # PULLBACK ENGINE (V3 - Anti-Sideways, Anti-Downtrend, Volume-Flow Triad)
        # =========================================================================
        is_healthy_pullback = False
        is_pullback_confirmed = False
        is_heavy_dump = False
        pullback_new_high_confirmed = False
        pullback_condition = None
        pullback_confidence = 0
        pullback_tier = "REJECTED"
        pullback_divergence = None

        if len(df) >= 2 and "open" in df.columns:
            c_open = float(df["open"].iloc[-1])
            c_high = float(df["high"].iloc[-1])
            c_low = float(df["low"].iloc[-1])
            c_close = latest_close
            c_range = max(1.0, c_high - c_low)

            prev_high = float(df["high"].iloc[-2])
            prev_low = float(df["low"].iloc[-2])
            prev_close = float(df["close"].iloc[-2])

            lower_wick = max(0.0, min(c_open, c_close) - c_low)
            is_close_near_low = ((c_close - c_low) / c_range) <= 0.30
            is_red = c_close < c_open

            v_ratio = volume_ratio if volume_ratio is not None else 1.0
            if is_red and v_ratio >= 1.25 and is_close_near_low:
                is_heavy_dump = True
                negative_factors.append(f"Heavy Sell-off (Volume buangan {v_ratio:.1f}x & tutup di dasar)")

            # 1. Konfirmasi New High (Mikro-Struktur Rebound)
            has_new_high = c_high > prev_high
            pullback_new_high_confirmed = has_new_high

            # 2. Deteksi Overbought Trap
            had_extreme_overbought = False
            if rsi_14 and rsi_14 > 68:
                had_extreme_overbought = True
            elif bb_upper and prev_high >= bb_upper:
                had_extreme_overbought = True
            elif "rsi" in df.columns:
                recent_rsi = df["rsi"].tail(10).dropna()
                if not recent_rsi.empty and float(recent_rsi.max()) >= 70.0:
                    had_extreme_overbought = True

            # 3. Kriteria Reversal Candle
            is_rebound_candle = (c_close >= c_open or c_close > prev_close) and not is_close_near_low

            # 4. Deteksi Pola Prioritas Pullback Khusus
            # 0) GOLD SETUP: Gap Down Reversal (Dragonfly Doji T-Shape atau Bullish Hammer)
            # The Opening Drop: Asset opens lower than previous close or low, creating visible price gap
            upper_wick = max(0.0, c_high - max(c_open, c_close))
            is_gap_down = (
                (prev_low is not None and prev_low > 0 and c_open < prev_low) or
                (prev_close is not None and prev_close > 0 and c_open < prev_close)
            )
            body_size = abs(c_close - c_open)

            # Dragonfly Doji (Murni Huruf "T"):
            # 1. Bentuk menyerupai huruf T: letak badan berada di 15% paling atas
            # 2. Harga open, close, dan high berada pada level yang sama atau sangat dekat
            # 3. Badan (body) sangat tipis atau tidak ada (<= 10% range)
            # 4. Ekor bawah (lower shadow) sangat panjang (>= 55% range)
            # 5. Tanpa ekor atas (upper shadow <= 10% range toleransi tick)
            is_dragonfly = (
                (c_range > 0) and
                (upper_wick / c_range <= 0.10) and
                (body_size / c_range <= 0.10) and
                (lower_wick / c_range >= 0.55) and
                ((c_high - min(c_open, c_close)) / c_range <= 0.15)
            )

            # Bullish Hammer Reversal (Alternatif T-Shape dengan Smart Body):
            is_hammer_reversal = (
                (lower_wick >= 1.4 * body_size) and
                (lower_wick / c_range >= 0.50) and
                (((c_close - c_low) / c_range) >= 0.55) and
                (upper_wick / c_range <= 0.18)
            )
            is_gold_gap_down_hammer = is_gap_down and (is_dragonfly or is_hammer_reversal)

            # a) Wick Retest & Reclaim MA21: Low menguji/menusuk MA21 namun ditutup mantul di atas MA21
            is_ma21_wick_reclaim = False
            if ema_21 and c_low <= ema_21 * 1.008 and c_close > ema_21:
                is_ma21_wick_reclaim = True

            # b) Bullish Hammer / Pin Bar dengan Long Lower Tail & Smart Body:
            is_hammer_pattern = False
            if (lower_wick >= 1.5 * body_size) and ((lower_wick / c_range) >= 0.45) and not is_close_near_low:
                is_hammer_pattern = True

            # c) Presisi Ekuilibrium di Level MA21:
            is_at_ma21_level = False
            if ema_21 and (abs(c_close - ema_21) / ema_21 <= 0.015 or abs(c_low - ema_21) / ema_21 <= 0.01):
                is_at_ma21_level = True

            # 5. Validasi Support Zone (MA21, MA50, atau Support Struktural)
            is_at_support = False
            if is_gold_gap_down_hammer or is_ma21_wick_reclaim or is_at_ma21_level:
                is_at_support = True
            elif ema_21 and c_close >= ema_21 * 0.985:
                is_at_support = True
            elif sma_50 and c_close >= sma_50 * 0.985:
                is_at_support = True
            elif support_1 and c_close >= support_1 * 0.985:
                is_at_support = True

            # 6. Deteksi Positif Divergen (Bullish Divergence MFI / OBV / CMF)
            divergence_types = []
            if "Bullish Divergence" in str(obv_trend):
                divergence_types.append("OBV Positif Divergen")

            mfi_series = mfi.money_flow_index() if mfi is not None else None
            if mfi_series is not None and len(mfi_series) >= 6:
                mfi_5d = float(mfi_series.iloc[-6])
                if not price_up_5d and mfi_14 is not None and mfi_14 > mfi_5d:
                    divergence_types.append("MFI Positif Divergen")

            if cmf_20 is not None and cmf_20 > 0.05 and not price_up_5d:
                divergence_types.append("CMF Smart Accumulation")

            if divergence_types:
                pullback_divergence = " + ".join(divergence_types)

            # 7. GUARDRAIL STRUKTUR: POSISI HARGA TERHADAP GARIS KALMAN
            # LAMA: wajib Golden Cross EMA21 > SMA50. MA bersifat LAGGING,
            # sehingga breakout hari PERTAMA dari downtrend pendek (persis
            # kasus ERAA: candle hijau penuh + asing net buy) selalu ditolak
            # karena MA cepat belum sempat menyalip MA lambat.
            # BARU: ekuilibrium zero-lag Kalman yang tidak punya lag tersebut.
            #   price >= Kalman*(1-tol) -> struktur boleh dinilai (reversal valid)
            #   price <  Kalman*(1-tol) -> VETO (ekuilibrium masih bearish)
            # Bila Kalman gagal dihitung -> fallback ke aturan MA lama.
            ma_mid_bullish = False
            if ema_21 and sma_50 and ema_21 > sma_50:
                ma_mid_bullish = True
            elif sma_20 and sma_50 and sma_20 > sma_50:
                ma_mid_bullish = True

            is_breakdown_ma50 = (sma_50 is not None and c_close < sma_50 * 0.985)

            if structure_guardrail == "KALMAN":
                structure_ok = bool(kalman_structure_ok)
            else:
                # Fallback: Kalman gagal -> golden cross + lantai MA50
                structure_ok = ma_mid_bullish and not is_breakdown_ma50

            # Pattern Labeling
            if is_gold_gap_down_hammer:
                pullback_pattern = f"👑 Gold Setup: Gap Down Reversal ({'Dragonfly Doji' if is_dragonfly else 'Bullish Hammer'})"
            elif is_ma21_wick_reclaim:
                pullback_pattern = "🔥 Reclaim MA21 Post-Wick Sweep"
            elif is_hammer_pattern:
                pullback_pattern = "🔨 Bullish Hammer with Long Lower Tail"
            elif is_at_ma21_level:
                pullback_pattern = "🎯 Presisi Support MA21"
            else:
                pullback_pattern = None

            rsi_cooled_down = (rsi_14 is None) or (38.0 <= rsi_14 <= 65.0)

            # Evaluasi Hierarki Pullback Sehat
            if not structure_ok:
                is_healthy_pullback = False
                is_pullback_confirmed = False
                pullback_tier = (
                    "REJECTED (BELOW KALMAN EQUILIBRIUM)"
                    if structure_guardrail == "KALMAN"
                    else "REJECTED (DOWNTREND/BREAKDOWN)"
                )
                pullback_confidence = 15 if has_new_high else 0
                if structure_guardrail == "KALMAN":
                    pullback_condition = (
                        f"Ditolak: Harga (Rp {c_close:,.0f}) di bawah garis Kalman Fair Value "
                        f"(Rp {kalman_fv:,.0f}, stretch {kalman_stretch_pct:+.1f}%). "
                        "Ekuilibrium harga masih bearish, tunggu reclaim garis Kalman."
                    )
                elif not ma_mid_bullish:
                    pullback_condition = (
                        "Ditolak: Garis MA21 <= MA50 (Struktur Deadcross). "
                        "[Fallback: Kalman tidak tersedia]"
                    )
                elif is_breakdown_ma50:
                    pullback_condition = (
                        f"Ditolak: Harga (Rp {c_close:,.0f}) breakdown di bawah lantai MA50 "
                        f"(Rp {sma_50:,.0f}). [Fallback: Kalman tidak tersedia]"
                    )
                else:
                    pullback_condition = "Ditolak: Struktur MA belum valid. [Fallback: Kalman tidak tersedia]"
            elif is_heavy_dump:
                is_healthy_pullback = False
                is_pullback_confirmed = False
                pullback_tier = "REJECTED (HEAVY DUMP)"
                pullback_confidence = 10
                pullback_condition = f"Waspada Heavy Dump: Volume buangan tinggi ({v_ratio:.1f}x) & tutup di dasar."
            elif not has_new_high and not (is_gold_gap_down_hammer or is_ma21_wick_reclaim or is_hammer_pattern):
                is_healthy_pullback = False
                is_pullback_confirmed = False
                pullback_tier = "WAITING NEW HIGH"
                pullback_confidence = 35
                pullback_condition = f"Waspada Pisau Jatuh: Belum ada konfirmasi candle New High (> Rp {prev_high:,.0f}). Hindari entry prematur."
            elif not is_at_support:
                is_healthy_pullback = False
                is_pullback_confirmed = False
                pullback_tier = "WEAK SUPPORT"
                pullback_confidence = 40
                pullback_condition = f"Pullback rapuh: Harga belum bertumpu di area support dinamis MA21 / MA50 / garis Kalman."
            elif had_extreme_overbought and not rsi_cooled_down:
                is_healthy_pullback = False
                is_pullback_confirmed = False
                pullback_tier = "OVERBOUGHT TRAP"
                pullback_confidence = 45
                pullback_condition = f"Waspada Overbought Trap: RSI ({rsi_14:.1f}) belum mendingin ke zona sehat (38-65)."
            elif (has_new_high or is_gold_gap_down_hammer or is_ma21_wick_reclaim or is_hammer_pattern) and (is_rebound_candle or is_hammer_pattern or is_gold_gap_down_hammer) and is_at_support:
                cmf_strong = (cmf_20 is not None and cmf_20 > 0.04)
                cmf_neutral = (cmf_20 is not None and cmf_20 >= -0.02)
                mfi_solid = (mfi_14 is not None and 36.0 <= mfi_14 <= 64.0)

                if is_gold_gap_down_hammer:
                    # TIER 0: GOLD SETUP (Gap Down Reversal to Hammer/Dragonfly Doji)
                    is_healthy_pullback = True
                    is_pullback_confirmed = True
                    pullback_tier = "TIER 0 (GOLD SETUP)"
                    pullback_confidence = 98
                    patt_str = pullback_pattern or "Gold Setup: Gap Down Reversal"
                    pullback_condition = f"{patt_str}: Panic sell terserap tuntas, pantulan V-Shape rebound solid."
                elif is_ma21_wick_reclaim or is_hammer_pattern:
                    # SUPER TIER 1: HIGH CONFIDENCE PRIORITY (Wick Reclaim / Bullish Hammer)
                    is_healthy_pullback = True
                    is_pullback_confirmed = True
                    pullback_tier = "TIER 1 (SUPER PRIORITY)"
                    pullback_confidence = 94 if is_ma21_wick_reclaim else 90
                    patt_str = pullback_pattern or "Reclaim Rebound MA21"
                    pullback_condition = f"{patt_str}: Buyer aktif menyerap suplai di area MA21. Rebound solid, struktur dikonfirmasi garis Kalman."
                elif pullback_divergence and cmf_strong:
                    # TIER 1: HIGH CONFIDENCE (Golden Pullback Setup)
                    is_healthy_pullback = True
                    is_pullback_confirmed = True
                    pullback_tier = "TIER 1 (HIGH CONFIDENCE)"
                    pullback_confidence = 88
                    pullback_condition = f"🔥 Pullback Sehat Terkonfirmasi (Tier 1): Harga di atas garis Kalman + 1-Candle New High + {pullback_divergence}."
                elif cmf_neutral and mfi_solid:
                    # TIER 2: MEDIUM CONFIDENCE (Standard Healthy Pullback)
                    is_healthy_pullback = True
                    is_pullback_confirmed = True
                    pullback_tier = "TIER 2 (MEDIUM)"
                    pullback_confidence = 78
                    cmf_str = f"+{cmf_20:.2f}" if (cmf_20 and cmf_20 > 0) else (f"{cmf_20:.2f}" if cmf_20 else "0.00")
                    patt_note = f" [{pullback_pattern}]" if pullback_pattern else ""
                    pullback_condition = f"🟢 Pullback Sehat Terkonfirmasi (Tier 2): Rebound di zona MA21-MA50 / ekuilibrium Kalman{patt_note} dengan CMF {cmf_str} & MFI stabil ({mfi_14:.1f})."
                else:
                    # TIER 3: SPECULATIVE
                    is_healthy_pullback = False
                    is_pullback_confirmed = False
                    pullback_tier = "SPECULATIVE"
                    pullback_confidence = 55
                    pullback_condition = "⚠️ Pullback Spekulatif: Pantulan terbentuk namun konfirmasi volume-flow CMF/MFI belum solid."
            else:
                is_healthy_pullback = False
                is_pullback_confirmed = False
                pullback_tier = "NEUTRAL"
                pullback_confidence = 30
                pullback_condition = "Ada peluang beli jika harga bertahan di atas garis Kalman & muncul candle New High / Rebound."

            # Trend MA masih bearish BUKAN lagi veto mutlak: selama harga
            # berada di ATAS garis Kalman, reversal awal tetap dinilai namun
            # diturunkan ke tier konservatif agar tidak mengejar harga.
            if (is_healthy_pullback and trend == TrendType.BEARISH
                    and structure_guardrail == "KALMAN"):
                pullback_tier = "TIER 3 (EARLY REVERSAL)"
                pullback_confidence = min(pullback_confidence or 55, 60)
                pullback_condition = (
                    f"Early Reversal: {pullback_condition} "
                    f"Harga di atas Kalman (Rp {kalman_fv:,.0f}, "
                    f"{kalman_stretch_pct:+.1f}%) namun MA menengah belum "
                    "golden cross - sizing konservatif."
                )


        return TechnicalIndicators(
            ticker=ticker,
            calculated_at=datetime.now(),
            sma_20=float(sma_20) if pd.notna(sma_20) else None,
            sma_50=float(sma_50) if pd.notna(sma_50) else None,
            sma_200=float(sma_200) if sma_200 and pd.notna(sma_200) else None,
            ema_9=float(ema_9) if pd.notna(ema_9) else None,
            ema_21=float(ema_21) if pd.notna(ema_21) else None,
            ema_55=float(ema_55) if ema_55 and pd.notna(ema_55) else None,
            rsi_14=rsi_14,
            macd=macd_val,
            macd_signal=macd_signal,
            macd_histogram=macd_histogram,
            stoch_k=stoch_k,
            stoch_d=stoch_d,
            bb_upper=bb_upper,
            bb_middle=bb_middle,
            bb_lower=bb_lower,
            bb_width=bb_width,
            atr_14=atr_14,
            obv=obv_val,
            obv_trend=obv_trend,
            mfi_14=mfi_14,
            cmf_20=cmf_20,
            cmf_signal=cmf_signal,
            volume_sma_20=float(volume_sma) if pd.notna(volume_sma) else None,
            volume_ratio=volume_ratio,
            volume_spike=volume_spike,
            vwap=vwap,
            confluence_veto=confluence_veto,
            negative_factors=negative_factors,
            support_1=support_1,
            support_2=support_2,
            resistance_1=resistance_1,
            resistance_2=resistance_2,
            prev_higher_low=prev_higher_low,
            is_pullback_confirmed=is_pullback_confirmed,
            is_heavy_dump=is_heavy_dump,
            pullback_condition=pullback_condition,
            is_healthy_pullback=is_healthy_pullback,
            pullback_new_high_confirmed=pullback_new_high_confirmed,
            pullback_confidence=pullback_confidence,
            pullback_tier=pullback_tier,
            pullback_divergence=pullback_divergence,
            pullback_pattern=pullback_pattern,
            kalman_estimate=kalman_info.get("estimate") if kalman_info else None,
            kalman_velocity=kalman_info.get("velocity") if kalman_info else None,
            kalman_lower_band=kalman_info.get("lower_band") if kalman_info else None,
            kalman_upper_band=kalman_info.get("upper_band") if kalman_info else None,
            kalman_in_corridor=kalman_info.get("in_corridor") if kalman_info else None,
            kalman_sl=kalman_sl,
            kalman_stretch_pct=kalman_stretch_pct,
            kalman_structure_ok=kalman_structure_ok,
            kalman_release=bool(kalman_structure_ok) and not bool(is_heavy_dump),
            structure_guardrail=structure_guardrail,
            fib_382=round(fib_382, 1),
            fib_500=round(fib_500, 1),
            fib_618=round(fib_618, 1),
            fib_786=round(fib_786, 1),
            fib_100=round(fib_100, 1),
            fib_127=round(fib_127, 1),
            fib_161=round(fib_161, 1),
            trend=trend,
            signal=signal,
        )

    def _calculate_higher_low(self, df: pd.DataFrame) -> float | None:
        """
        Hitung level Previous Higher Low (HL) / Swing Low fraktal mikro.
        Penting untuk penentuan Trailing Stop Scalping & Stop Loss PAMS Dow Theory.
        """
        if len(df) < 5 or "low" not in df.columns:
            return None

        close = float(df["close"].iloc[-1])
        lows = df["low"].values

        # Cari titik swing low lokal (i <= i-1 dan i <= i+1) dari 25 bar terakhir
        swing_lows = []
        n = len(lows)
        start_idx = max(1, n - 25)
        for i in range(start_idx, n - 1):
            if lows[i] <= lows[i - 1] and lows[i] <= lows[i + 1]:
                swing_lows.append(float(lows[i]))

        # Filter swing lows yang berada di bawah close saat ini
        valid_hls = [l for l in swing_lows if 0 < l < close]
        if valid_hls:
            return round(valid_hls[-1], 1)

        # Fallback: Low 3 hari terakhir yang di bawah close
        recent_low = float(df["low"].tail(min(len(df), 3)).min())
        if 0 < recent_low < close:
            return round(recent_low, 1)

        # Low H-1
        if len(df) >= 2:
            prev_low = float(df["low"].iloc[-2])
            if 0 < prev_low < close:
                return round(prev_low, 1)

        return None

    def _calculate_support_resistance(
        self,
        df: pd.DataFrame,
        window: int = 20,
    ) -> tuple:
        """Calculate dynamic structural support and resistance levels using swing pivots and Fibonacci retracements."""
        recent = df.tail(min(len(df), window))
        close = float(recent["close"].iloc[-1])

        swing_low_5 = float(df.tail(min(len(df), 5))["low"].min())
        swing_low_10 = float(df.tail(min(len(df), 10))["low"].min())
        swing_high_10 = float(df.tail(min(len(df), 10))["high"].max())
        swing_range = max(1.0, swing_high_10 - swing_low_10)

        fib_382_pullback = swing_high_10 - (swing_range * 0.382)
        fib_500_pullback = swing_high_10 - (swing_range * 0.500)

        # Primary Support (Support 1): Nearest key structure / pullback floor
        if close > swing_low_5:
            support_1 = max(swing_low_5, fib_382_pullback, close * 0.94)
        else:
            support_1 = max(swing_low_10, fib_500_pullback, close * 0.90)

        # Secondary Support (Support 2): Deeper structural floor
        support_2 = min(support_1 * 0.96, max(swing_low_10, fib_500_pullback, close * 0.88))

        # Primary Resistance (Resistance 1):
        if close >= swing_high_10 * 0.98:
            # Breaking 10-day high -> Target Fibonacci 1.272 / +5% expansion
            resistance_1 = max(swing_high_10, close * 1.05, swing_low_10 + swing_range * 1.272)
        else:
            resistance_1 = swing_high_10

        # Secondary Resistance (Resistance 2):
        resistance_2 = max(resistance_1 * 1.05, swing_low_10 + swing_range * 1.618)

        return (
            float(round(support_1, 1)),
            float(round(support_2, 1)),
            float(round(resistance_1, 1)),
            float(round(resistance_2, 1)),
        )

    def _determine_trend(
        self,
        price: float,
        sma_20: float,
        sma_50: float,
        sma_200: float | None,
        ema_9: float,
        ema_21: float,
        confluence_veto: str = "NONE",
        kalman_info: dict | None = None,
    ) -> TrendType:
        """Determine overall trend direction with money flow guardrail and Kalman Filter confirmation."""
        bullish_signals = 0
        bearish_signals = 0

        # Price vs SMAs
        if price > sma_20:
            bullish_signals += 1
        else:
            bearish_signals += 1

        if price > sma_50:
            bullish_signals += 1
        else:
            bearish_signals += 1

        if sma_200 and price > sma_200:
            bullish_signals += 2  # More weight
        elif sma_200:
            bearish_signals += 2

        # EMA crossover
        if ema_9 > ema_21:
            bullish_signals += 1
        else:
            bearish_signals += 1

        # SMA alignment
        if sma_20 > sma_50:
            bullish_signals += 1
        else:
            bearish_signals += 1

        # Kalman Filter Zero-Lag Confirmation
        if kalman_info:
            if price >= kalman_info.get("estimate", price) or kalman_info.get("is_uptrend_velocity"):
                bullish_signals += 1
            elif price < kalman_info.get("lower_band", price * 0.98):
                bearish_signals += 1

        # Confluence Veto Influence: Jika ada 3+ indikator negatif (AVOID), trend tidak boleh Bullish murni
        if confluence_veto == "AVOID":
            return TrendType.SIDEWAYS if bullish_signals >= bearish_signals else TrendType.BEARISH

        if bullish_signals >= bearish_signals + 2:
            return TrendType.BULLISH
        elif bearish_signals >= bullish_signals + 2:
            return TrendType.BEARISH
        else:
            return TrendType.SIDEWAYS

    def _determine_signal(
        self,
        rsi: float,
        macd: float,
        macd_signal: float,
        stoch_k: float,
        stoch_d: float,
        price: float,
        bb_upper: float,
        bb_lower: float,
        trend: TrendType,
        confluence_veto: str = "NONE",
        cmf_20: float | None = None,
    ) -> SignalType:
        """Determine trading signal with tiered multi-indicator confluence veto."""
        # 1. HARD VETO: Jika 3 atau lebih indikator negatif bersamaan (AVOID) -> Sinyal langsung AVOID
        if confluence_veto == "AVOID":
            return SignalType.AVOID

        buy_signals = 0
        sell_signals = 0

        # RSI
        if rsi < 30:
            buy_signals += 2  # Oversold
        elif rsi < 40:
            buy_signals += 1
        elif rsi > 70:
            sell_signals += 2  # Overbought
        elif rsi > 60:
            sell_signals += 1

        # MACD
        if macd > macd_signal:
            buy_signals += 1
        else:
            sell_signals += 1

        # Stochastic
        if stoch_k < 20 and stoch_k > stoch_d:
            buy_signals += 1
        elif stoch_k > 80 and stoch_k < stoch_d:
            sell_signals += 1

        # Bollinger Bands
        if price < bb_lower:
            buy_signals += 1
        elif price > bb_upper:
            sell_signals += 1

        # Trend influence
        if trend == TrendType.BULLISH:
            buy_signals += 1
        elif trend == TrendType.BEARISH:
            sell_signals += 1

        # 2. CMF WARNING: Jika hanya CMF sendirian yang negatif -> berikan penalti, cegah Strong Buy
        if confluence_veto == "WARNING" or (cmf_20 is not None and cmf_20 < -0.05):
            sell_signals += 2  # Penalty for outflow divergence

        # Determine final signal
        diff = buy_signals - sell_signals

        if diff >= 4:
            return SignalType.BUY if confluence_veto == "WARNING" else SignalType.STRONG_BUY
        elif diff >= 2:
            return SignalType.NEUTRAL if confluence_veto == "WARNING" else SignalType.BUY
        elif diff <= -4:
            return SignalType.STRONG_SELL
        elif diff <= -2:
            return SignalType.SELL
        else:
            return SignalType.NEUTRAL

    def get_indicator_summary(
        self,
        indicators: TechnicalIndicators,
    ) -> list[dict]:
        """
        Generate human-readable indicator summary.

        Args:
            indicators: TechnicalIndicators object

        Returns:
            List of indicator summaries
        """
        summary = []

        # RSI
        if indicators.rsi_14:
            rsi_status = (
                "Oversold"
                if indicators.rsi_14 < 30
                else "Overbought"
                if indicators.rsi_14 > 70
                else "Neutral"
            )
            summary.append(
                {
                    "name": "RSI (14)",
                    "value": f"{indicators.rsi_14:.2f}",
                    "status": rsi_status,
                }
            )

        # MACD
        if indicators.macd is not None and indicators.macd_signal is not None:
            macd_status = "Bullish" if indicators.macd > indicators.macd_signal else "Bearish"
            summary.append(
                {
                    "name": "MACD",
                    "value": f"{indicators.macd:.2f}",
                    "status": macd_status,
                }
            )

        # Moving Averages
        if indicators.sma_20:
            summary.append(
                {
                    "name": "SMA 20",
                    "value": f"{indicators.sma_20:,.0f}",
                    "status": "",
                }
            )

        if indicators.sma_50:
            summary.append(
                {
                    "name": "SMA 50",
                    "value": f"{indicators.sma_50:,.0f}",
                    "status": "",
                }
            )

        # Bollinger Bands
        if indicators.bb_upper and indicators.bb_lower:
            summary.append(
                {
                    "name": "BB Upper",
                    "value": f"{indicators.bb_upper:,.0f}",
                    "status": "",
                }
            )
            summary.append(
                {
                    "name": "BB Lower",
                    "value": f"{indicators.bb_lower:,.0f}",
                    "status": "",
                }
            )

        # Trend & Signal
        summary.append(
            {
                "name": "Trend",
                "value": indicators.trend.value,
                "status": "",
            }
        )
        summary.append(
            {
                "name": "Signal",
                "value": indicators.signal.value,
                "status": "",
            }
        )

        return summary
