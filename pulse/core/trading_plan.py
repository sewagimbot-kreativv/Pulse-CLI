"""
Trading Plan Generator - Calculate TP, SL, and Risk/Reward for trades.

Provides complete trading plans with:
- Entry price (current or suggested)
- Take Profit levels (TP1, TP2, TP3)
- Stop Loss with multiple calculation methods
- Risk/Reward ratio analysis
- Position sizing suggestions
- Execution strategy
"""

from datetime import datetime
from typing import Any

from pulse.core.analysis.confluence_levels import build_confluence_advisory
from pulse.core.analysis.structure_levels import select_entry_zone
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.models import (
    SignalType,
    TradeQuality,
    TradeValidity,
    TradingPlan,
    TrendType,
)
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class TradingPlanGenerator:
    """
    Generate complete trading plans with TP, SL, and RR calculations.
    
    Usage:
        generator = TradingPlanGenerator()
        plan = await generator.generate("BBCA")
        print(generator.format_plan(plan))
    """

    # Default settings
    DEFAULT_RISK_PERCENT = 2.0      # 2% risk per trade
    DEFAULT_ATR_SL_MULTIPLIER = 1.5  # SL = Entry - (ATR * 1.5)
    DEFAULT_ATR_TP_MULTIPLIER = 2.0  # TP1 = Entry + (ATR * 2.0)
    DEFAULT_ACCOUNT_SIZE = 100_000_000  # Rp 100 juta default

    def __init__(self):
        self.fetcher = YFinanceFetcher()
        self.analyzer = TechnicalAnalyzer()

    async def generate(
        self,
        ticker: str,
        entry_price: float | None = None,
        risk_percent: float = DEFAULT_RISK_PERCENT,
        sl_method: str = "hybrid",
        stock: Any = None,
        technical: Any = None,
        bandar_avg_cost: float | None = None,
        kalman_atr: dict | None = None,
        smc_context: dict | None = None,
        mtf_context: dict | None = None,
        confluence_mode: str = "override",
    ) -> TradingPlan | None:
        """
        Generate complete trading plan for a ticker.
        Mendukung injeksi objek pre-calculated (Calculate Once, Consume Everywhere).
        
        Args:
            ticker: Stock ticker (e.g., "BBCA")
            entry_price: Custom entry price (None = use current price)
            risk_percent: Risk percentage per trade (default 2%)
            sl_method: Stop loss method ("atr", "support", "percentage", "hybrid")
            stock: Pre-fetched Stock object
            technical: Pre-calculated TechnicalIndicators object
            bandar_avg_cost: Pre-calculated modal bandar
            kalman_atr: Pre-calculated Kalman-ATR stretch & churning context
            smc_context: Pre-calculated SMC/price-action execution context (single source)
            mtf_context: Pre-calculated multi-timeframe Kalman structure + entry zone
            confluence_mode: "override" (default) memakai zona MTF/SMC sebagai level,
                "advisory" memakai level teknikal sebagai headline dan menyimpan
                zona MTF/SMC hanya sebagai informasi (kebijakan FIOS Deepdive).
            
        Returns:
            TradingPlan object or None if data unavailable
        """
        log.info(f"Generating trading plan for {ticker}")

        try:
            # Fetch stock data if not provided
            if stock is None:
                stock = await self.fetcher.fetch_stock(ticker)
            if not stock:
                log.warning(f"No stock data for {ticker}")
                return None

            # Fetch technical indicators if not provided
            if technical is None:
                technical = await self.analyzer.analyze(ticker)
            if not technical:
                log.warning(f"No technical data for {ticker}")
                return None

            # Market price
            current_market_price = stock.current_price
            if not current_market_price or current_market_price <= 0:
                log.warning(f"Invalid stock price for {ticker}")
                return None

            # Check Bandar Avg Cost anchor confluence only if not provided
            if bandar_avg_cost is None:
                try:
                    from pulse.core.data.stockbit import StockbitClient
                    from pulse.core.analysis.bandarmology.bandarmology import BandarmologyAnalyzer, TradeData
                    bs_client = StockbitClient()
                    # Stockbit memakai kode emiten polos (MYOR), bukan suffix .JK.
                    # Normalisasi ini menyamakan anchor bandar untuk semua caller
                    # (chart MYOR.JK vs deepdive MYOR).
                    summary = await bs_client.fetch_broker_summary(
                        ticker.removesuffix(".JK")
                    )
                    if summary:
                        t_data = TradeData.from_broker_summary(summary, stock_info=stock)
                        bandar_avg_cost = BandarmologyAnalyzer().calculate_bandar_avg_cost(t_data)
                except Exception as e:
                    log.debug(f"Could not fetch bandar avg for trading plan: {e}")

            # Penentuan Entry Price & Entry Type (Optimal Pullback / Retest / Custom)
            entry_type = "market"
            entry_note = "Harga Pasar (Immediate Execution)"
            # Default eksplisit: jangan biarkan status MTF/SMC menempel saat
            # jalur entry_price (custom limit/breakout) dipakai.
            plan_basis = "technical"
            pb_status = "NORMAL"
            pb_condition = None

            if entry_price is not None and entry_price > 0:
                entry = self._round_to_idx_tick(entry_price)
                entry_type = "limit"
                if entry < current_market_price:
                    diff_pct = ((current_market_price - entry) / current_market_price) * 100
                    entry_note = f"Custom Limit Order (-{diff_pct:.1f}% di bawah market, Antrean Beli)"
                elif entry > current_market_price:
                    diff_pct = ((entry - current_market_price) / current_market_price) * 100
                    entry_note = f"Custom Breakout Target (+{diff_pct:.1f}% di atas market, Buy on Breakout)"
                else:
                    entry_note = "Custom Limit Order (Sesuai Harga Pasar)"
            else:
                # Kumpulkan kandidat level pullback/retest di bawah harga pasar
                candidates = []
                if technical.support_1 and 0.92 * current_market_price <= technical.support_1 < current_market_price:
                    candidates.append((technical.support_1, "Support 1 / FVG Retest"))
                if getattr(technical, "vwap", None) and 0.94 * current_market_price <= technical.vwap < current_market_price:
                    candidates.append((technical.vwap, "VWAP Retest"))
                if technical.sma_20 and 0.93 * current_market_price <= technical.sma_20 < current_market_price:
                    candidates.append((technical.sma_20, "Pullback SMA 20"))
                if bandar_avg_cost and 0.92 * current_market_price <= bandar_avg_cost < current_market_price:
                    candidates.append((bandar_avg_cost, "Modal Bandar Avg"))
                if getattr(technical, "fib_382", None) and 0.94 * current_market_price <= technical.fib_382 < current_market_price:
                    candidates.append((technical.fib_382, "Fibonacci 0.382"))
                if getattr(technical, "fib_500", None) and 0.93 * current_market_price <= technical.fib_500 < current_market_price:
                    candidates.append((technical.fib_500, "Fibonacci 0.500"))
                if kalman_atr and kalman_atr.get("lower_stretch_band") and 0.92 * current_market_price <= kalman_atr["lower_stretch_band"] < current_market_price:
                    candidates.append((kalman_atr["lower_stretch_band"], "Kalman-ATR Demand Band"))

                if candidates:
                    best_lvl, best_source = max(candidates, key=lambda x: x[0])
                    dist_to_demand = ((current_market_price - best_lvl) / current_market_price) * 100
                    if dist_to_demand >= 1.2:
                        entry = self._round_to_idx_tick(best_lvl)
                        entry_type = "pullback"
                        entry_note = f"Pullback {best_source} (-{dist_to_demand:.1f}% di bawah market, Hindari Chasing)"
                    else:
                        entry = current_market_price
                        entry_type = "market"
                        entry_note = f"Di Area Demand Zone ({best_source}) — Akumulasi Bertahap"
                else:
                    entry = current_market_price
                    entry_type = "market"
                    entry_note = "Harga Pasar (Immediate Execution)"

                # Evaluasi Status Konfirmasi Pullback & Anti-Falling Knife
                is_pb_confirmed = getattr(technical, "is_pullback_confirmed", True)
                is_heavy_dump = getattr(technical, "is_heavy_dump", False)
                is_healthy_pb = getattr(technical, "is_healthy_pullback", False)
                pb_condition = getattr(technical, "pullback_condition", None)
                pb_tier = getattr(technical, "pullback_tier", None)
                pb_status = pb_tier or "NORMAL"

                if is_heavy_dump:
                    pb_status = "HEAVY DUMP (Dilarang Entry)"
                    entry_note = f"⛔ WASPADA HEAVY DUMP: Volume buangan tinggi ({getattr(technical, 'volume_ratio', 1.0):.1f}x) & candle tutup di dasar. Dilarang menangkap pisau jatuh!"
                elif pb_tier and pb_tier.startswith("REJECTED"):
                    # Terima semua tier REJECTED (dulu hanya 1 string hardcoded,
                    # sehingga alasan deadcross/Kalman lolos sebagai "Kondisional").
                    # Tampilkan alasan aktual dari technical.py, jangan teks generik.
                    detail = pb_tier.removeprefix("REJECTED ").strip("()") or "STRUKTUR"
                    pb_status = f"DITOLAK ({detail})"
                    entry_note = pb_condition or "⛔ DITOLAK: Struktur harga belum valid untuk entry."
                elif entry_type == "pullback" and not is_pb_confirmed:
                    pb_status = "BELUM TERKONFIRMASI (WASPADA PISAU JATUH)"
                    entry_note = f"Kondisional (Waspada Pisau Jatuh): {pb_condition or f'Menunggu konfirmasi 1 candle New High di atas Rp {entry:,.0f}.'}"
                    if not pb_condition:
                        pb_condition = f"Ada peluang beli jika muncul konfirmasi 1 candle New High di atas Rp {entry:,.0f}."
                elif entry_type == "pullback" and is_pb_confirmed:
                    pb_status = pb_tier if pb_tier and "TIER" in pb_tier else "PULLBACK SEHAT (TERKONFIRMASI NEW HIGH)"
                    entry_note = pb_condition or f"🎯 Pullback Sehat Terkonfirmasi: Rebound valid dengan konfirmasi candle New High di area demand Rp {entry:,.0f}."

            # === ZONA ENTRY KONFLUENSI MTF ===
            # Menggantikan perilaku lama: level terdekat, lalu jika jarak < 1,2%
            # entry kembali ke last price (persis masalah "entry di pucuk").
            mtf_zone = None
            zone_sl = None
            zone_low = None
            zone_high = None
            if mtf_context and mtf_context.get("available") and entry_price is None:
                try:
                    mtf_zone = select_entry_zone(
                        mtf_context, technical, current_market_price,
                        style=mtf_context.get("style", "swing"),
                        kalman_atr=kalman_atr,
                    )
                except Exception as e:
                    log.debug(f"MTF entry zone skipped: {e}")
                if mtf_zone and mtf_zone.get("valid"):
                    # Zona tetap diekspos untuk garis ZONA di chart, apa pun mode-nya.
                    zone_low = float(mtf_zone["low"])
                    zone_high = float(mtf_zone["high"])
                    if confluence_mode != "advisory":
                        entry = int(mtf_zone["entry"])
                        zone_sl = float(mtf_zone["sl"])
                        # peak_guard = stretch/churning → WAJIB limit, bukan marketable pullback.
                        entry_type = (
                            "limit" if mtf_zone.get("peak_guard")
                            else ("pullback" if mtf_zone.get("retest") else "limit")
                        )
                        entry_note = mtf_zone["note"]
                        pb_status = ("MENUNGGU RETEST" if mtf_zone.get("peak_guard")
                                     else "KONFLUENSI MTF")

            # Deteksi Double Statistical Extremity (Kalman-ATR Stretch + Bollinger Bands Breach)
            reversal_alert = None
            if kalman_atr and kalman_atr.get("double_extreme_oversold"):
                reversal_alert = kalman_atr.get("double_extreme_oversold_reason")
                if entry_type == "pullback":
                    pb_status = "DOUBLE EXTREME REVERSAL (PELUANG REBOUND)"
                entry_note = f"🔥 DOUBLE EXTREME REVERSAL: Tembus Lower BB (Rp {kalman_atr.get('lower_bb', 0):,.0f}) & Stretch {kalman_atr.get('stretch_pct', 0):.1f}% di bawah Kalman. Probabilitas rebound 57%-60%!"
            elif kalman_atr and kalman_atr.get("double_extreme_overbought"):
                reversal_alert = kalman_atr.get("double_extreme_overbought_reason")
                entry_note = f"⚠️ DOUBLE EXTREME OVERBOUGHT (RISIKO REVERSAL): Tembus Upper BB & Stretch +{kalman_atr.get('stretch_pct', 0):.1f}% Kalman. Dilarang beli di pucuk (~59% drop risk)!"
            elif kalman_atr and kalman_atr.get("churning_warning"):
                entry_note = f"⚠️ WASPADA CHURNING INTRADAY (+{kalman_atr.get('stretch_pct', 0):.1f}% vs Fair Value)! Dilarang FOMO, tunggu retest demand."

            # Get key technical values
            atr = technical.atr_14 or (entry * 0.02)  # Fallback: 2% of price
            support_1 = technical.support_1 or (entry * 0.97)
            support_2 = technical.support_2 or (entry * 0.94)
            resistance_1 = technical.resistance_1 or (entry * 1.03)
            resistance_2 = technical.resistance_2 or (entry * 1.06)

            # Jika entry berada di bawah atau sangat dekat dengan support_1, sesuaikan support_1 agar SL tetap di bawah entry
            if support_1 >= entry * 0.99:
                support_1 = support_2 if (support_2 and support_2 < entry * 0.99) else (entry * 0.97)
            if bandar_avg_cost and bandar_avg_cost < entry and bandar_avg_cost > entry * 0.8:
                support_1 = max(support_1, bandar_avg_cost * 0.98)

            # Ambil level struktur mikro (Higher Low) dan Kalman State
            prev_hl_val = getattr(technical, "prev_higher_low", None)
            kalman_sl_val = getattr(technical, "kalman_sl", None)
            if not kalman_sl_val and kalman_atr and kalman_atr.get("kalman_fair_value"):
                k_est = kalman_atr["kalman_fair_value"]
                kalman_sl_val = k_est - (0.5 * atr)

            # Calculate Stop Loss: zona konfluensi MTF > kalkulasi generik.
            if zone_sl and zone_sl < entry:
                stop_loss = zone_sl
                sl_method_used = mtf_zone.get("sl_method", "mtf_confluence")
                plan_basis = mtf_zone.get("plan_basis", "mtf_confluence")
            else:
                stop_loss, sl_method_used = self._calculate_stop_loss(
                    entry=entry,
                    support_1=support_1,
                    support_2=support_2,
                    atr=atr,
                    method=sl_method,
                    kalman_sl=kalman_sl_val,
                    prev_higher_low=prev_hl_val,
                )

            # Hitung Trailing Stop Dinamis (LV Trailing Stop untuk Scalping & Swing)
            k_lower_band = getattr(technical, "kalman_lower_band", None) or (kalman_atr.get("lower_stretch_band") if kalman_atr else None)
            ts_scalp, ts_swing = self._calculate_trailing_stops(
                entry=entry,
                current_price=current_market_price,
                stop_loss=stop_loss,
                prev_higher_low=prev_hl_val,
                kalman_sl=kalman_sl_val,
                kalman_lower_band=k_lower_band,
                support_1=support_1,
                atr=atr,
            )

            # Calculate Take Profit levels grounded in technical analysis (Fibonacci, R1/R2, Swing Highs, BEI Ticks)
            tp1, tp2, tp3 = self._calculate_take_profits(
                entry=entry,
                stop_loss=stop_loss,
                technical=technical,
            )

            # ---------------------------------------------------------------
            # Harmonisasi SMC + Price Action: bila konteks SMC valid, pakai
            # level eksekusinya sebagai sumber kebenaran. Data dihitung sekali
            # di orchestrator dari DataFrame yang sama — tidak ada fetch baru.
            # ---------------------------------------------------------------
            if not zone_sl:
                plan_basis = "technical"
            net_rr_value = None
            smc_payload = None
            if (smc_context and smc_context.get("valid")
                    and confluence_mode != "advisory"):
                # SMC pada TF operasional mengambil alih level; jangan tampilkan
                # zona MTF lama yang sudah tidak relevan dengan entry ini.
                zone_sl = None
                zone_low = None
                zone_high = None
                # Status MTF sudah tidak relevan setelah level SMC mengambil alih.
                pb_status = "KONFLUENSI SMC"
                pb_condition = None
                zone_label = smc_context.get("zone") or "zona OB+FVG"
                is_retest = bool(smc_context.get("retesting"))
                bos_lvl = smc_context.get("bos_level")

                entry = self._round_to_idx_tick(smc_context["entry"])
                stop_loss = self._round_to_idx_tick(smc_context["sl"])
                tp1 = self._round_to_idx_tick(smc_context["tp"])
                sl_method_used = "smc_ob_fvg"
                entry_type = "pullback" if is_retest else "limit"
                entry_note = (
                    f"SMC {zone_label} — "
                    + ("retest berlangsung, entry di zona" if is_retest
                       else "limit order, tunggu retest zona")
                    + "; SL 1 tick di bawah OB/FVG"
                    + (f", TP ke likuiditas {bos_lvl:,.0f}".replace(",", ".") if bos_lvl
                       else ", TP ke likuiditas terdekat")
                )

                # TP2: likuiditas/ekstensi berikutnya di atas TP1 (tetap realistis).
                risk_now = max(1.0, entry - stop_loss)
                ext_candidates = [
                    t for t in (
                        getattr(technical, "resistance_2", None),
                        getattr(technical, "fib_127", None),
                        getattr(technical, "fib_161", None),
                    )
                    if t and t > tp1 * 1.01
                ]
                raw_tp2 = min(ext_candidates) if ext_candidates else tp1 + max(risk_now, entry * 0.02)
                tp2 = min(
                    self._round_to_idx_tick(raw_tp2),
                    self._round_to_idx_tick(entry * 1.12),
                )
                if tp2 <= tp1:
                    tp2 = self._round_to_idx_tick(tp1 + risk_now)
                tp3 = None  # hindari level usang dari kalkulasi teknikal sebelumnya

                plan_basis = "smc_ob_fvg"
                net_rr_value = smc_context.get("net_rr")
                smc_payload = {
                    "valid": True,
                    "zone": zone_label,
                    "retesting": is_retest,
                    "trend": smc_context.get("trend"),
                    "bos_level": bos_lvl,
                    "entry": entry,
                    "sl": stop_loss,
                    "tp": tp1,
                    "net_rr": net_rr_value,
                    "reason": smc_context.get("reason") or "",
                }

            if confluence_mode == "advisory" and smc_context and smc_context.get("valid"):
                # SMC tetap tampil sebagai info; tidak menimpa level teknikal.
                smc_payload = {
                    "valid": True,
                    "zone": smc_context.get("zone") or "zona OB+FVG",
                    "retesting": bool(smc_context.get("retesting")),
                    "trend": smc_context.get("trend"),
                    "bos_level": smc_context.get("bos_level"),
                    "entry": smc_context.get("entry"),
                    "sl": smc_context.get("sl"),
                    "tp": smc_context.get("tp"),
                    "net_rr": smc_context.get("net_rr"),
                    "reason": smc_context.get("reason") or "",
                }
            confluence = (
                build_confluence_advisory(mtf_zone, smc_context)
                if confluence_mode == "advisory" else None
            )

            # Calculate percentages
            sl_percent = ((stop_loss - entry) / entry) * 100
            tp1_percent = ((tp1 - entry) / entry) * 100
            tp2_percent = ((tp2 - entry) / entry) * 100 if tp2 else None
            tp3_percent = ((tp3 - entry) / entry) * 100 if tp3 else None

            # Calculate risk and reward
            risk_amount = entry - stop_loss
            reward_tp1 = tp1 - entry
            reward_tp2 = (tp2 - entry) if tp2 else None

            # Calculate R:R ratios
            rr_tp1 = reward_tp1 / risk_amount if risk_amount > 0 else 0
            rr_tp2 = reward_tp2 / risk_amount if reward_tp2 and risk_amount > 0 else None

            # Assess trade quality with technical money flow guardrail
            trade_quality = self._assess_trade_quality(rr_tp1, technical=technical)

            # Determine confidence based on multiple factors with pullback confirmation calibration
            confidence = self._calculate_confidence(
                technical=technical,
                rr_ratio=rr_tp1,
                trade_quality=trade_quality,
                entry_type=entry_type,
                is_pullback_confirmed=is_pb_confirmed,
                is_heavy_dump=is_heavy_dump,
            )

            # Determine validity/timeframe
            validity = self._determine_validity(atr, entry)

            # Generate notes
            notes = self._generate_notes(
                technical=technical,
                entry=entry,
                atr=atr,
            )
            if smc_payload and confluence_mode != "advisory":
                notes.insert(0, (
                    f"SMC {smc_payload['zone']}: entry pada zona, SL di bawah OB/FVG, "
                    f"TP ke likuiditas. Net R:R {net_rr_value} setelah fee IDX."
                ))

            # Generate execution strategy
            execution_strategy = self._generate_execution_strategy(
                entry=entry,
                tp1=tp1,
                tp2=tp2,
                stop_loss=stop_loss,
                technical=technical,
                entry_type=entry_type,
                current_market_price=current_market_price,
                entry_note=entry_note,
            )

            # Generate realistic tactical exit plan for Veto / Exit Mode
            exit_tactical = None
            if trade_quality in (TradeQuality.AVOID, TradeQuality.CAUTION):
                exit_tactical = self._calculate_exit_tactical_plan(
                    entry=entry,
                    stop_loss=stop_loss,
                    technical=technical,
                    bandar_avg=bandar_avg_cost,
                )

            return TradingPlan(
                ticker=ticker,
                generated_at=datetime.now(),
                entry_price=round(entry, 0),
                current_market_price=round(current_market_price, 0),
                entry_type=entry_type,
                entry_note=entry_note,
                entry_zone_low=round(zone_low, 2) if zone_low else None,
                entry_zone_high=round(zone_high, 2) if zone_high else None,
                tp1=round(tp1, 0),
                tp1_percent=round(tp1_percent, 2),
                tp2=round(tp2, 0) if tp2 else None,
                tp2_percent=round(tp2_percent, 2) if tp2_percent else None,
                tp3=round(tp3, 0) if tp3 else None,
                tp3_percent=round(tp3_percent, 2) if tp3_percent else None,
                stop_loss=round(stop_loss, 0),
                stop_loss_percent=round(sl_percent, 2),
                stop_loss_method=sl_method_used,
                plan_basis=plan_basis,
                net_rr=round(net_rr_value, 2) if net_rr_value is not None else None,
                smc_context=smc_payload,
                confluence=confluence,
                risk_amount=round(risk_amount, 0),
                reward_tp1=round(reward_tp1, 0),
                reward_tp2=round(reward_tp2, 0) if reward_tp2 else None,
                rr_ratio_tp1=round(rr_tp1, 2),
                rr_ratio_tp2=round(rr_tp2, 2) if rr_tp2 else None,
                trade_quality=trade_quality,
                confidence=confidence,
                validity=validity,
                suggested_risk_percent=risk_percent,
                trend=technical.trend,
                signal=technical.signal,
                rsi=round(technical.rsi_14, 1) if technical.rsi_14 else None,
                atr=round(atr, 0),
                support_1=round(support_1, 0),
                support_2=round(support_2, 0),
                resistance_1=round(resistance_1, 0),
                resistance_2=round(resistance_2, 0),
                trailing_stop_scalp=round(ts_scalp, 0) if ts_scalp else None,
                trailing_stop_swing=round(ts_swing, 0) if ts_swing else None,
                prev_higher_low=round(prev_hl_val, 0) if prev_hl_val else None,
                kalman_sl=round(kalman_sl_val, 0) if kalman_sl_val else None,
                pullback_status=pb_status,
                pullback_condition=pb_condition,
                reversal_alert=reversal_alert,
                notes=notes,
                execution_strategy=execution_strategy,
                exit_tactical=exit_tactical,
            )

        except Exception as e:
            log.error(f"Error generating trading plan for {ticker}: {e}")
            return None

    def _calculate_trailing_stops(
        self,
        entry: float,
        current_price: float,
        stop_loss: float,
        prev_higher_low: float | None,
        kalman_sl: float | None,
        kalman_lower_band: float | None,
        support_1: float,
        atr: float,
    ) -> tuple[float, float]:
        """
        Kalkulasi level Trailing Stop Dinamis (LV Trailing Stop):
        1. Trailing Stop Scalping (Tight / Fast Reaction):
           - Memprioritaskan Previous Higher Low (HL) mikro dan Kalman Equilibrium State.
           - Menjaga momentum scalper agar tidak terkena pembalikan arah instan.
        2. Trailing Stop Swing (Wide / Trend Corridor):
           - Memprioritaskan Kalman Lower Band & Support Struktural.
        """
        ref_p = max(entry, current_price)
        tick = self._get_idx_tick(ref_p)

        # 1. Trailing Stop Scalping (Micro Structure & Kalman Zero-Lag)
        scalp_candidates = []
        if prev_higher_low and 0 < prev_higher_low < ref_p:
            scalp_candidates.append(self._round_to_idx_tick(prev_higher_low - tick))
        if kalman_sl and 0 < kalman_sl < ref_p:
            scalp_candidates.append(self._round_to_idx_tick(kalman_sl))

        # Default scalp: entry - 1.5% atau ATR * 0.75
        scalp_candidates.append(self._round_to_idx_tick(ref_p - (atr * 0.75)))
        scalp_candidates.append(self._round_to_idx_tick(ref_p * 0.985))

        valid_scalp = [s for s in scalp_candidates if 0 < s < ref_p]
        ts_scalp = max(valid_scalp) if valid_scalp else self._round_to_idx_tick(stop_loss)

        # 2. Trailing Stop Swing (Corridor & Support)
        swing_candidates = []
        if kalman_lower_band and 0 < kalman_lower_band < ref_p:
            swing_candidates.append(self._round_to_idx_tick(kalman_lower_band))
        if support_1 and 0 < support_1 < ref_p:
            swing_candidates.append(self._round_to_idx_tick(support_1 - tick))
        swing_candidates.append(self._round_to_idx_tick(stop_loss))

        valid_swing = [s for s in swing_candidates if 0 < s < ref_p]
        ts_swing = max(valid_swing) if valid_swing else self._round_to_idx_tick(stop_loss)

        return ts_scalp, ts_swing

    def _calculate_stop_loss(
        self,
        entry: float,
        support_1: float,
        support_2: float,
        atr: float,
        method: str = "hybrid",
        kalman_sl: float | None = None,
        prev_higher_low: float | None = None,
    ) -> tuple[float, str]:
        """
        Calculate stop loss using multiple methods with Kalman & Higher Low support.
        
        Methods:
        - higher_low: Below previous swing higher low (Pure Dow Market Structure)
        - kalman: Below Kalman Equilibrium State (Zero-lag adaptive support)
        - atr: Entry - (ATR * 1.5) - adapts to volatility
        - support: Below support_1 with buffer - respects key levels
        - percentage: Fixed 3% stop - fallback baseline
        - hybrid: Prioritizes Higher Low / Kalman structural stops before falling back to ATR/pct
        """
        tick = self._get_idx_tick(entry)

        # ATR-based SL
        atr_sl = entry - (atr * self.DEFAULT_ATR_SL_MULTIPLIER)

        # Support-based SL (1% below support for buffer)
        support_sl = support_1 * 0.99

        # Percentage-based SL (3% stop)
        pct_sl = entry * 0.97

        # Higher Low SL (1 tick di bawah Higher Low sebelumnya)
        hl_sl = (prev_higher_low - tick) if prev_higher_low and 0 < prev_higher_low < entry else None

        # Kalman SL (1 tick di bawah level estimasi Kalman State)
        k_sl = (kalman_sl - tick) if kalman_sl and 0 < kalman_sl < entry else None

        if method == "higher_low" and hl_sl:
            return self._round_to_idx_tick(hl_sl), "higher_low"
        elif method == "kalman" and k_sl:
            return self._round_to_idx_tick(k_sl), "kalman"
        elif method == "atr":
            return self._round_to_idx_tick(atr_sl), "atr"
        elif method == "support":
            return self._round_to_idx_tick(support_sl), "support"
        elif method == "percentage":
            return self._round_to_idx_tick(pct_sl), "percentage"
        else:  # hybrid
            # Prioritaskan level struktural (Higher Low & Kalman) jika jaraknya wajar (-1% s/d -4.5%)
            if hl_sl and 0.955 * entry <= hl_sl < 0.995 * entry:
                return self._round_to_idx_tick(hl_sl), "higher_low"
            if k_sl and 0.955 * entry <= k_sl < 0.995 * entry:
                return self._round_to_idx_tick(k_sl), "kalman"

            candidates = [
                (atr_sl, "atr"),
                (support_sl, "support"),
                (pct_sl, "percentage"),
            ]
            if hl_sl and 0.93 * entry <= hl_sl < entry:
                candidates.append((hl_sl, "higher_low"))
            if k_sl and 0.93 * entry <= k_sl < entry:
                candidates.append((k_sl, "kalman"))

            # Filter out invalid SLs (above entry or negative)
            valid = [(sl, m) for sl, m in candidates if 0 < sl < entry]

            if not valid:
                return self._round_to_idx_tick(pct_sl), "percentage"

            # Pick the tightest (highest value = smallest loss)
            best = max(valid, key=lambda x: x[0])
            return self._round_to_idx_tick(best[0]), best[1]

    def _calculate_take_profits(
        self,
        entry: float,
        stop_loss: float,
        technical: Any,
    ) -> tuple[float, float | None, float | None]:
        """
        Calculate realistic Take Profit targets based on technical analysis structure:
        - Fibonacci Levels (0.618, 0.786, 1.000 swing high, 1.272 ext, 1.618 ext)
        - Pivot Resistance levels (R1, R2)
        - Psychological round numbers & BEI/IDX tick size alignment
        - Enforcing minimum R:R >= 1:2.0
        """
        risk_amount = max(1.0, entry - stop_loss)
        # Batas minimal reward TP1: minimal R:R 1:2.0 DAN minimal +2.5% di atas entry (anti-receh setelah fee)
        min_tp1_target = max(entry + (risk_amount * 2.0), entry * 1.025)

        # Collect realistic technical analysis resistance levels
        tech_targets = []
        if getattr(technical, "resistance_1", None):
            tech_targets.append(technical.resistance_1)
        if getattr(technical, "resistance_2", None):
            tech_targets.append(technical.resistance_2)
        if getattr(technical, "fib_618", None):
            tech_targets.append(technical.fib_618)
        if getattr(technical, "fib_786", None):
            tech_targets.append(technical.fib_786)
        if getattr(technical, "fib_100", None):  # Swing High
            tech_targets.append(technical.fib_100)
        if getattr(technical, "fib_127", None):  # Fib 1.272 Extension
            tech_targets.append(technical.fib_127)
        if getattr(technical, "fib_161", None):  # Fib 1.618 Extension
            tech_targets.append(technical.fib_161)

        # Filter valid targets above entry and sort ascending
        valid_targets = sorted([t for t in tech_targets if t >= min_tp1_target])

        # Find first technical target that satisfies R:R >= 1:2.0 and >= 2.0% floor
        if valid_targets:
            raw_tp1 = valid_targets[0]
        else:
            raw_tp1 = max(min_tp1_target, entry + (getattr(technical, "atr_14", entry * 0.02) * 2.5))

        # Plafon Realistis IHSG untuk TP1 (Sanity Cap agar tidak melayang di awang-awang)
        max_tp1_ceiling = entry * 1.07  # Maksimal +7% untuk swing target 1 di BEI
        if raw_tp1 > max_tp1_ceiling:
            raw_tp1 = max_tp1_ceiling

        tp1 = self._round_to_idx_tick(raw_tp1)
        if tp1 <= entry:
            tp1 = self._round_to_idx_tick(entry * 1.025)

        # TP2: Target next higher technical level (R:R >= 1:3.0)
        min_tp2_target = max(entry + (risk_amount * 3.0), tp1 * 1.02)
        tp2_candidates = [t for t in valid_targets if self._round_to_idx_tick(t) > tp1 and t >= min_tp2_target]
        if tp2_candidates:
            raw_tp2 = tp2_candidates[0]
        else:
            raw_tp2 = max(min_tp2_target, tp1 * 1.04)

        max_tp2_ceiling = entry * 1.12  # Maksimal +12% untuk TP2 swing realistis
        if raw_tp2 > max_tp2_ceiling:
            raw_tp2 = max_tp2_ceiling

        tp2 = self._round_to_idx_tick(raw_tp2)
        if tp2 <= tp1:
            tp2 = self._round_to_idx_tick(tp1 * 1.03 + self._get_idx_tick(tp1))

        # TP3: Extended technical target (Fib 1.618 or major psychological number, R:R >= 1:4.0)
        min_tp3_target = max(entry + (risk_amount * 4.0), tp2 * 1.02)
        tp3_candidates = [t for t in valid_targets if self._round_to_idx_tick(t) > tp2 and t >= min_tp3_target]
        if tp3_candidates:
            raw_tp3 = tp3_candidates[0]
        else:
            raw_tp3 = max(min_tp3_target, tp2 * 1.05)

        max_tp3_ceiling = entry * 1.20  # Maksimal +20% untuk TP3 (diselaraskan batas atas swing BEI)
        if raw_tp3 > max_tp3_ceiling:
            raw_tp3 = max_tp3_ceiling

        tp3 = self._round_to_idx_tick(raw_tp3)
        if tp3 <= tp2:
            tp3 = self._round_to_idx_tick(tp2 * 1.04 + self._get_idx_tick(tp2))

        return tp1, tp2, tp3

    def _calculate_exit_tactical_plan(
        self,
        entry: float,
        stop_loss: float,
        technical: Any,
        bandar_avg: float | None = None,
    ) -> dict[str, Any]:
        """
        Kalkulasi level exit realistis untuk mode proteksi modal / veto AVOID:
        - Exit 1 (Pullback Terdekat / FVG Retest): Retest SMA 20 atau R1 terdekat
        - Exit 2 (Optimal Premium Exit / Modal Bandar): Area modal bandar atau Fib 61.8%
        - Emergency SL (Anti-Sweep Stop): Support kunci - 2 tick resmi BEI
        - Catatan IHSG Blind Broker
        """
        tick_e = self._get_idx_tick(entry)

        # 1. Exit 1 (Pullback Terdekat / Retest)
        sma20 = getattr(technical, "sma_20", None)
        r1 = getattr(technical, "resistance_1", None)
        f_382 = getattr(technical, "fib_382", None)

        exit1_candidates = []
        if sma20 and sma20 > entry:
            exit1_candidates.append(sma20)
        if r1 and r1 > entry:
            exit1_candidates.append(r1)
        if f_382 and f_382 > entry:
            exit1_candidates.append(f_382)

        if exit1_candidates:
            raw_exit1 = min(exit1_candidates)
        else:
            raw_exit1 = entry * 1.025
        exit1 = self._round_to_idx_tick(raw_exit1)
        if exit1 <= entry:
            exit1 = entry + (2 * tick_e)
        exit1_pct = ((exit1 - entry) / entry) * 100.0

        # 2. Exit 2 (Optimal Premium Exit / Modal Bandar)
        r2 = getattr(technical, "resistance_2", None)
        f_618 = getattr(technical, "fib_618", None)
        exit2_candidates = []
        if bandar_avg and bandar_avg > exit1:
            exit2_candidates.append(bandar_avg)
        if r2 and r2 > exit1:
            exit2_candidates.append(r2)
        if f_618 and f_618 > exit1:
            exit2_candidates.append(f_618)

        if exit2_candidates:
            raw_exit2 = min(exit2_candidates)
        else:
            raw_exit2 = exit1 * 1.035
        exit2 = self._round_to_idx_tick(raw_exit2)
        if exit2 <= exit1:
            exit2 = exit1 + (3 * self._get_idx_tick(exit1))
        exit2_pct = ((exit2 - entry) / entry) * 100.0

        # 3. Emergency Cut Loss (Anti-Sweep Stop Loss)
        tick_sl = self._get_idx_tick(stop_loss)
        emergency_sl = self._round_to_idx_tick(stop_loss - (2 * tick_sl))
        if emergency_sl >= entry:
            emergency_sl = entry - (3 * tick_e)
        sl_pct = ((emergency_sl - entry) / entry) * 100.0

        return {
            "exit1": exit1,
            "exit1_pct": exit1_pct,
            "exit1_desc": "Pullback SMA20 / FVG Retest (Sell on Strength 50%)",
            "exit2": exit2,
            "exit2_pct": exit2_pct,
            "exit2_desc": "Optimal Premium / Area Modal Bandar (Likuidasi Sisa)",
            "emergency_sl": emergency_sl,
            "emergency_sl_pct": sl_pct,
            "emergency_desc": "Anti-Sweep SL (Support Kunci - 2 Tick BEI)",
        }

    @staticmethod
    def _get_idx_tick(price: float) -> float:
        """Get valid BEI/IDX tick size for price."""
        if price < 200:
            return 1.0
        elif price < 500:
            return 2.0
        elif price < 2000:
            return 5.0
        elif price < 5000:
            return 10.0
        else:
            return 25.0

    @staticmethod
    def _round_to_idx_tick(price: float) -> float:
        """Round price to valid IDX (BEI) tick size and psychological levels."""
        if price < 200:
            tick = 1
        elif price < 500:
            tick = 2
        elif price < 2000:
            tick = 5
        elif price < 5000:
            tick = 10
        else:
            tick = 25
        return float(round(round(price / tick) * tick))

    @staticmethod
    def _effective_veto(technical: Any) -> str:
        # Harga di atas garis Kalman mencabut VETO absolut -> turunkan ke WARNING.
        level = getattr(technical, "confluence_veto", "NONE") or "NONE"
        if getattr(technical, "kalman_release", False) and level == "AVOID":
            return "WARNING"
        return level

    def _assess_trade_quality(self, rr_ratio: float, technical: Any = None) -> TradeQuality:
        """
        Assess trade quality based on R:R ratio and money flow guardrails.
        - Avoid: Confluence Veto (>= 3 negative factors / Distribution)
        - Caution: CMF Outflow Warning (< 3 negative factors)
        - Excellent: RR >= 3.0
        - Good: RR >= 2.0
        - Fair: RR >= 1.5
        - Poor: RR < 1.5 (not recommended)
        """
        confluence_veto = self._effective_veto(technical)
        if confluence_veto == "AVOID":
            return TradeQuality.AVOID
        elif confluence_veto == "WARNING":
            return TradeQuality.CAUTION

        if rr_ratio >= 3.0:
            return TradeQuality.EXCELLENT
        elif rr_ratio >= 2.0:
            return TradeQuality.GOOD
        elif rr_ratio >= 1.5:
            return TradeQuality.FAIR
        else:
            return TradeQuality.POOR

    def _calculate_confidence(
        self,
        technical: Any,
        rr_ratio: float,
        trade_quality: TradeQuality,
        entry_type: str = "market",
        is_pullback_confirmed: bool = True,
        is_heavy_dump: bool = False,
    ) -> int:
        """Calculate confidence score (0-100) based on multiple factors with pullback confirmation calibration."""
        # Confluence Veto: Hard cap on confidence if 3+ negative factors active
        confluence_veto = self._effective_veto(technical)
        if confluence_veto == "AVOID":
            return 20

        score = 50  # Base score

        # R:R ratio contribution
        if rr_ratio >= 3.0:
            score += 15
        elif rr_ratio >= 2.0:
            score += 10
        elif rr_ratio >= 1.5:
            score += 5
        else:
            score -= 10

        # Trend alignment
        if technical.trend == TrendType.BULLISH:
            score += 10
        elif technical.trend == TrendType.BEARISH:
            score -= 10

        # Signal strength
        if technical.signal == SignalType.STRONG_BUY:
            score += 15
        elif technical.signal == SignalType.BUY:
            score += 10
        elif technical.signal in (SignalType.STRONG_SELL, SignalType.AVOID):
            score -= 20
        elif technical.signal == SignalType.SELL:
            score -= 10

        # RSI contribution
        if technical.rsi_14:
            if 40 <= technical.rsi_14 <= 60:
                score += 5  # Neutral is safe
            elif technical.rsi_14 < 30:
                score += 10  # Oversold - good for buy
            elif technical.rsi_14 > 70:
                score -= 10  # Overbought - risky

        # MACD alignment
        if technical.macd and technical.macd_signal:
            if technical.macd > technical.macd_signal:
                score += 5  # Bullish
            else:
                score -= 5  # Bearish

        # Caution penalty
        if confluence_veto == "WARNING":
            score -= 20

        # ─── PULLBACK & HEAVY DUMP CONFIDENCE RE-CALIBRATION ───
        if is_heavy_dump:
            # Tekanan jual masif bervolume tinggi -> Maksimal 25%
            return min(25, score - 50)

        if entry_type == "pullback" and not is_pullback_confirmed:
            # Pullback belum terkonfirmasi pantulan -> Diskon drastis ke 35-48%
            return min(48, max(30, score - 35))

        if getattr(technical, "volume_ratio", 1.0) and getattr(technical, "volume_ratio", 1.0) >= 1.3 and technical.trend == TrendType.BEARISH:
            score -= 20

        return max(0, min(100, score))

    def _determine_validity(self, atr: float, entry: float) -> TradeValidity:
        """
        Determine trade validity based on volatility.
        
        High volatility = shorter timeframe (intraday)
        Low volatility = longer timeframe (position)
        """
        atr_percent = (atr / entry) * 100

        if atr_percent > 3.0:
            return TradeValidity.INTRADAY
        elif atr_percent > 1.5:
            return TradeValidity.SWING
        else:
            return TradeValidity.POSITION

    def _generate_notes(
        self,
        technical: Any,
        entry: float,
        atr: float,
    ) -> list[str]:
        """Generate trading notes based on technical analysis."""
        notes = []

        # RSI note
        if technical.rsi_14:
            rsi = technical.rsi_14
            if rsi < 30:
                notes.append(f"RSI {rsi:.1f} - Oversold, potential reversal")
            elif rsi > 70:
                notes.append(f"RSI {rsi:.1f} - Overbought, caution advised")
            elif 45 <= rsi <= 55:
                notes.append(f"RSI {rsi:.1f} - Neutral, room to move either way")
            else:
                notes.append(f"RSI {rsi:.1f} - {'Bullish momentum' if rsi > 55 else 'Bearish pressure'}")

        # MACD note
        if technical.macd and technical.macd_signal:
            if technical.macd > technical.macd_signal:
                if technical.macd_histogram and technical.macd_histogram > 0:
                    notes.append("MACD bullish crossover, momentum increasing")
                else:
                    notes.append("MACD bullish but momentum weakening")
            else:
                notes.append("MACD bearish, wait for crossover confirmation")

        # Trend note
        notes.append(f"Trend: {technical.trend.value}")

        # ATR/Volatility note
        atr_percent = (atr / entry) * 100
        notes.append(f"ATR: Rp {atr:,.0f} ({atr_percent:.2f}% daily volatility)")

        # Signal note
        notes.append(f"Signal: {technical.signal.value}")

        # Money Flow / Confluence Note
        if getattr(technical, "cmf_20", None) is not None:
            notes.append(f"Money Flow: CMF {technical.cmf_20:+.2f} ({getattr(technical, 'cmf_signal', 'Neutral')})")

        if getattr(technical, "confluence_veto", "NONE") == "AVOID":
            neg_list = ", ".join(getattr(technical, "negative_factors", []))
            notes.append(f"🚨 CONFLUENCE VETO AKTIF: {neg_list} (Distribusi Smart Money)")

        return notes

    def _generate_execution_strategy(
        self,
        entry: float,
        tp1: float,
        tp2: float | None,
        stop_loss: float,
        technical: Any = None,
        entry_type: str = "market",
        current_market_price: float | None = None,
        entry_note: str | None = None,
    ) -> list[str]:
        """Generate step-by-step execution strategy with veto protection and pullback awareness."""
        if getattr(technical, "confluence_veto", "NONE") == "AVOID":
            return [
                "1. ⛔ MODE EXIT / PROTEKSI MODAL: Dilarang membuka posisi beli baru.",
                f"2. Bagi pemilik posisi: Manfaatkan pantulan ke Rp {tp1:,.0f} untuk Sell on Strength.",
                f"3. Pasang Stop Loss ketat di Rp {stop_loss:,.0f}. Segera cut loss jika support tertembus.",
                "4. Hindari akumulasi/averaging down sampai terkonfirmasi fase akumulasi baru.",
            ]

        strategy = []
        if entry_type == "pullback":
            mkt_str = f" (Running Rp {current_market_price:,.0f})" if current_market_price else ""
            note_str = f" · {entry_note}" if entry_note else " · Menunggu retest area demand / FVG"
            strategy.append(f"1. Entry Strategy: Pasang Limit Buy di area pullback Rp {entry:,.0f}{mkt_str}{note_str}")
            strategy.append("   ⚠️ Anti-Chasing: Jangan hajar kanan jika harga masih running jauh di atas support.")
        elif entry_type == "limit":
            mkt_str = f" (Running Rp {current_market_price:,.0f})" if current_market_price else ""
            strategy.append(f"1. Entry Strategy: Pasang Limit Order Rp {entry:,.0f}{mkt_str} (Custom Trading Plan)")
        else:
            strategy.append(f"1. Entry Strategy: Beli di kisaran Rp {entry:,.0f} (Market Order / Limit di area support terkonfirmasi)")

        strategy.extend([
            f"2. Set Stop Loss ketat di Rp {stop_loss:,.0f} (Wajib dipasang saat order tereksekusi)",
            f"3. TP1 Target: Amankan 50% posisi di Rp {tp1:,.0f}",
            f"4. Pasca TP1 tercapai: Geser Stop Loss ke Breakeven (Rp {entry:,.0f}) untuk posisi 'Risk-Free'",
        ])

        if tp2:
            strategy.append(f"5. TP2 Target: Lepas sisa 50% posisi di Rp {tp2:,.0f} (Biarkan profit berlari)")

        strategy.append("6. Disiplin SL: Jika terkena Stop Loss sebelum TP, exit seluruh posisi tanpa averaging down!")

        return strategy

    def calculate_position_size(
        self,
        plan: TradingPlan,
        account_size: float | None = None,
        risk_percent: float | None = None,
    ) -> dict[str, Any]:
        """
        Calculate position size based on risk management.
        """
        acc_size = account_size if account_size is not None else self.DEFAULT_ACCOUNT_SIZE
        if plan.trade_quality == TradeQuality.AVOID:
            return {
                "account_size": acc_size,
                "risk_percent": 0.0,
                "max_risk_amount": 0.0,
                "risk_per_share": plan.risk_amount,
                "shares": 0,
                "lots": 0,
                "position_value": 0.0,
                "position_percent": 0.0,
                "veto_note": "⛔ Alokasi 0 Lot (0%): Pembelian diblokir oleh Guardrail Confluence Veto (Distribusi Masif / High Risk).",
            }

        risk_pct = risk_percent or plan.suggested_risk_percent

        # Jika berstatus CAUTION (CMF warning sendirian), potong alokasi risiko 50%
        if plan.trade_quality == TradeQuality.CAUTION:
            risk_pct = round(risk_pct * 0.5, 2)

        # Risk amount based on account size
        max_risk_amount = acc_size * (risk_pct / 100)

        # Risk per share
        risk_per_share = plan.risk_amount

        if risk_per_share <= 0:
            return {
                "error": "Risk per share must be positive",
                "shares": 0,
                "lots": 0,
                "position_value": 0,
            }

        # Number of shares to buy
        shares = int(max_risk_amount / risk_per_share)

        # In IDX, shares are traded in lots (1 lot = 100 shares)
        lots = shares // 100
        shares = lots * 100

        # Actual position value and risk
        position_value = shares * plan.entry_price
        actual_risk_amount = shares * risk_per_share
        actual_risk_percent = (actual_risk_amount / acc_size) * 100 if acc_size > 0 else 0

        # Percentage of account in this position
        position_percent = (position_value / acc_size) * 100 if acc_size > 0 else 0

        res = {
            "account_size": acc_size,
            "risk_percent": risk_pct,
            "max_risk_amount": max_risk_amount,
            "risk_per_share": risk_per_share,
            "shares": shares,
            "lots": lots,
            "position_value": position_value,
            "position_percent": position_percent,
            "actual_risk_amount": actual_risk_amount,
            "actual_risk_percent": actual_risk_percent,
        }
        if plan.trade_quality == TradeQuality.CAUTION:
            res["caution_note"] = "⚠️ Alokasi risiko dipotong 50% (Peringatan Aliran Dana Keluar / CMF Divergensi)."
        return res

    def format_plan(
        self,
        plan: TradingPlan,
        account_size: float | None = None,
        include_position_sizing: bool = True,
    ) -> str:
        """Format trading plan as readable text string."""
        lines = []

        # Header
        lines.extend([
            f"=== TRADING PLAN: {plan.ticker} ===",
            f"Generated: {plan.generated_at.strftime('%Y-%m-%d %H:%M')}",
            "",
        ])

        # Double Statistical Extremity Reversal Alert Banner
        if getattr(plan, "reversal_alert", None):
            lines.extend([
                f"{plan.reversal_alert}",
                "",
            ])

        # Position sizing upfront if account_size provided or AVOID/CAUTION
        pos = self.calculate_position_size(plan, account_size or self.DEFAULT_ACCOUNT_SIZE) if include_position_sizing else None

        if plan.trade_quality == TradeQuality.AVOID:
            lines.extend([
                "🚨 KEPUTUSAN: AVOID (DILARANG ENTRY) — Confidence: 0%",
                "Alasan: Guardrail Confluence Veto Aktif (Distribusi Masif / Money Flow Outflow).",
                "",
                f"=== REKOMENDASI POSISI ===",
                "Alokasi  : 0 Lot (0 Lembar) — Rp 0 (0.0% of account)",
                f"Catatan  : {pos.get('veto_note', 'Pembelian diblokir oleh guardrail veto.') if pos else 'Pembelian diblokir.'}",
                "",
            ])
            if plan.exit_tactical:
                et = plan.exit_tactical
                e1 = et.get("exit1", 0)
                e1_pct = et.get("exit1_pct", 0)
                e1_desc = et.get("exit1_desc") or et.get("exit1_note", "")
                e2 = et.get("exit2", 0)
                e2_pct = et.get("exit2_pct", 0)
                e2_desc = et.get("exit2_desc") or et.get("exit2_note", "")
                esl = et.get("emergency_sl", 0)
                esl_pct = et.get("emergency_sl_pct", 0)
                esl_desc = et.get("emergency_desc") or et.get("emergency_sl_note", "")

                lines.extend([
                    "=== TACTICAL EXIT PLAN (BAGI PEMILIK BARANG) ===",
                    f"Exit 1 (Pullback/FVG) : Rp {e1:,.0f} ({e1_pct:+.1f}%)" + (f" · {e1_desc}" if e1_desc else ""),
                    f"Exit 2 (Bandar/R2)    : Rp {e2:,.0f} ({e2_pct:+.1f}%)" + (f" · {e2_desc}" if e2_desc else ""),
                    f"Emergency Cut Loss    : Rp {esl:,.0f} ({esl_pct:+.1f}%)" + (f" · {esl_desc}" if esl_desc else ""),
                    "",
                ])
        elif plan.trade_quality == TradeQuality.CAUTION:
            lines.extend([
                f"⚠️ KEPUTUSAN: CAUTION (Alokasi 50%) — Confidence: {plan.confidence}%",
                "Alasan: Peringatan Aliran Dana Keluar (CMF Divergensi / Money Flow Lemah).",
                "",
            ])
            if pos and "error" not in pos:
                lines.extend([
                    f"=== POSITION SIZING ({pos.get('risk_percent', plan.suggested_risk_percent)}% Risk) ===",
                    f"Alokasi  : {pos['lots']:,} lot ({pos['shares']:,} shares) — Rp {pos['position_value']:,.0f} ({pos['position_percent']:.1f}% of account)",
                    f"Account  : Rp {pos['account_size']:,.0f} | Max Risk: Rp {pos['max_risk_amount']:,.0f}",
                    f"Catatan  : {pos.get('caution_note', '')}",
                    "",
                ])
            else:
                lines.append("")
        else:
            tq_label = plan.trade_quality.value.upper()
            lines.extend([
                f"✅ KEPUTUSAN: {tq_label} (Confidence: {plan.confidence}%)",
            ])
            if pos and "error" not in pos:
                lines.extend([
                    f"💰 Alokasi: {pos['lots']:,} lot ({pos['shares']:,} shares) — Rp {pos['position_value']:,.0f} ({pos['position_percent']:.1f}% akun)",
                    "",
                ])
            else:
                lines.append("")

        # ─── ENTRY & TARGET LEVELS ───
        lines.append("=== ENTRY & TARGET LEVELS ===")
        if plan.current_market_price and abs(plan.current_market_price - plan.entry_price) > 0.5:
            diff_pct = ((plan.entry_price - plan.current_market_price) / plan.current_market_price) * 100
            lines.append(f"Market Price: Rp {plan.current_market_price:,.0f} (Running)")
            lines.append(f"Entry Target: Rp {plan.entry_price:,.0f} ({diff_pct:+.1f}% vs Running)")
            lines.append(f"Entry Type  : {plan.entry_type.title()} ({plan.entry_note or 'Pullback/Retest Demand'})")
        else:
            lines.append(f"Entry Price : Rp {plan.entry_price:,.0f} (Market / Support Level)")
            lines.append(f"Entry Type  : {plan.entry_type.title()}")

        if plan.pullback_status:
            lines.append(f"Konfirmasi  : {plan.pullback_status}")
        if plan.pullback_condition:
            lines.append(f"Peluang     : {plan.pullback_condition}")

        lines.extend([
            f"Trend/Signal: {plan.trend.value} | {plan.signal.value}",
            f"TP1 Target  : Rp {plan.tp1:,.0f} ({plan.tp1_percent:+.2f}%) - Conservative",
        ])

        if plan.tp2:
            lines.append(f"TP2 Target  : Rp {plan.tp2:,.0f} ({plan.tp2_percent:+.2f}%) - Moderate")
        if plan.tp3:
            lines.append(f"TP3 Target  : Rp {plan.tp3:,.0f} ({plan.tp3_percent:+.2f}%) - Aggressive")

        lines.extend([
            "",
            "=== STOP LOSS & TRAILING STOP ===",
            f"SL Level    : Rp {plan.stop_loss:,.0f} ({plan.stop_loss_percent:+.2f}%) [Method: {plan.stop_loss_method.title()}]",
        ])
        if plan.trailing_stop_scalp:
            sc_diff = ((plan.trailing_stop_scalp - plan.entry_price) / plan.entry_price) * 100
            lines.append(f"LV TS Scalp : Rp {plan.trailing_stop_scalp:,.0f} ({sc_diff:+.1f}%) · Higher Low / Kalman Mikro")
        if plan.trailing_stop_swing:
            sw_diff = ((plan.trailing_stop_swing - plan.entry_price) / plan.entry_price) * 100
            lines.append(f"LV TS Swing : Rp {plan.trailing_stop_swing:,.0f} ({sw_diff:+.1f}%) · Kalman Koridor / Support 1")

        lines.extend([
            "",
            "=== RISK/REWARD ===",
            f"Risk/Share  : Rp {plan.risk_amount:,.0f} ({abs(plan.stop_loss_percent):.2f}%)",
            f"Reward (TP1): Rp {plan.reward_tp1:,.0f} ({plan.tp1_percent:.2f}%)",
        ])

        if plan.reward_tp2:
            lines.append(f"Reward (TP2): Rp {plan.reward_tp2:,.0f} ({plan.tp2_percent:.2f}%)")

        rr1_quality = self._get_rr_quality_label(plan.rr_ratio_tp1)
        lines.append(f"R:R to TP1  : 1:{plan.rr_ratio_tp1:.1f} [{rr1_quality}]")

        if plan.rr_ratio_tp2:
            rr2_quality = self._get_rr_quality_label(plan.rr_ratio_tp2)
            lines.append(f"R:R to TP2  : 1:{plan.rr_ratio_tp2:.1f} [{rr2_quality}]")

        # Standard position sizing detail for non-AVOID if not already displayed
        if include_position_sizing and pos and "error" not in pos and plan.trade_quality not in (TradeQuality.AVOID, TradeQuality.CAUTION):
            lines.extend([
                "",
                f"=== POSITION SIZING DETAIL ({pos.get('risk_percent', plan.suggested_risk_percent)}% Risk) ===",
                f"Account     : Rp {pos['account_size']:,.0f}",
                f"Max Risk    : Rp {pos['max_risk_amount']:,.0f}",
                f"Risk/Share  : Rp {pos['risk_per_share']:,.0f}",
                f"Suggested   : {pos['lots']:,} lot ({pos['shares']:,} shares)",
                f"Position Val: Rp {pos['position_value']:,.0f} ({pos['position_percent']:.1f}% of account)",
            ])

        # Notes
        if plan.notes:
            lines.extend(["", "=== NOTES ==="])
            for note in plan.notes:
                lines.append(f"- {note}")

        # Execution strategy
        if plan.execution_strategy:
            lines.extend(["", "=== EXECUTION STRATEGY ==="])
            for step in plan.execution_strategy:
                lines.append(step)

        lines.extend([
            "",
            f"Validity: {plan.validity.value} Trade",
        ])

        return "\n".join(lines)

    def _get_rr_quality_label(self, rr_ratio: float) -> str:
        """Get quality label for R:R ratio."""
        if rr_ratio >= 3.0:
            return "EXCELLENT"
        elif rr_ratio >= 2.0:
            return "GOOD"
        elif rr_ratio >= 1.5:
            return "FAIR"
        else:
            return "POOR"
