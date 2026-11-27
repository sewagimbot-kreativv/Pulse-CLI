"""Technical analysis and trading plan command handlers (/teknikal, /tahp, /plan, /chart, /forecast)."""

from pulse.cli.commands.base import BaseCommandHandler
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class TechnicalCommandHandler(BaseCommandHandler):
    """Handles technical analysis, trading plans, chart generation, and forecasting."""

    async def handle_teknikal_hp(self, args: str) -> str:
        """Ultra-concise high-priority technical analysis & trading plan (/tahp)."""
        if not args:
            return "Silakan tentukan kode saham. Penggunaan: /tahp ERAA"
        return await self.handle_teknikal(f"hp {args.strip()}")

    async def handle_teknikal(self, args: str) -> str:
        """Technical analysis and realistic trading plan command handler (/teknikal, /ta, /ta hp, /tahp)."""
        if not args:
            return "Silakan tentukan kode saham. Penggunaan: /teknikal ERAA atau /ta hp ERAA"

        parts = args.strip().split()
        is_hp_mode = False

        if parts and parts[0].lower() in ["hp", "-hp", "mini", "short"]:
            is_hp_mode = True
            parts.pop(0)

        if not parts:
            return "Silakan tentukan kode saham. Penggunaan: /ta hp ERAA"

        ticker = parts[0].upper()

        from pulse.core.analysis.technical import TechnicalAnalyzer
        from pulse.core.data.yfinance import YFinanceFetcher
        from pulse.core.trading_plan import TradingPlanGenerator
        from pulse.core.analysis.kalman import calculate_kalman_atr_corridor
        from pulse.ai.cio import generate_cio_investment_verdict

        fetcher = YFinanceFetcher()
        stock = await fetcher.fetch_stock(ticker)

        if not stock:
            return f"Tidak dapat mengambil data harga untuk {ticker}."

        # Fetch DataFrame OHLCV 1x (Doktrin Calculate Once, Consume Everywhere)
        df = fetcher.get_history_df(ticker, period="6mo")

        tech_analyzer = TechnicalAnalyzer()
        technical = await tech_analyzer.analyze(ticker, df=df)

        if not technical:
            return f"Tidak dapat menganalisis indikator teknikal untuk {ticker}."

        # Hitung Kalman-ATR Corridor Tepat 1x
        atr_val = technical.atr_14 if technical else None
        kalman_atr = calculate_kalman_atr_corridor(df, atr_val=atr_val, multiplier=2.0) if df is not None and not df.empty else {}

        # Single Source of Truth: Dow Phase Screener dengan injeksi pre-calculated
        dow_phase = "Fase 1 - Accumulation (Watchlist Senyap)"
        dow_icon = "🟡"
        dow_res = None
        try:
            from pulse.core.analysis.dow_screener import DowPhaseScreener
            dow_screener = DowPhaseScreener(days=10)
            dow_res = await dow_screener.analyze_ticker(ticker, stock=stock, tech=technical, df=df)
            if dow_res and dow_res.phase:
                p_val = dow_res.phase.value if hasattr(dow_res.phase, "value") else str(dow_res.phase)
                g_val = dow_res.grade.value if hasattr(dow_res.grade, "value") else str(dow_res.grade)
                p_upper = p_val.upper()

                if "ACCUMULATION" in p_upper:
                    dow_phase = f"Fase 1 - Accumulation ({g_val})"
                    dow_icon = "🟢"
                elif "MARKUP" in p_upper:
                    dow_phase = f"Fase 2 - Markup ({g_val})"
                    dow_icon = "🟢"
                elif "DISTRIBUTION" in p_upper:
                    dow_phase = f"Fase 3 - Distribution ({g_val})"
                    dow_icon = "🔴"
                elif "MARKDOWN" in p_upper:
                    dow_phase = f"Fase 4 - Markdown ({g_val})"
                    dow_icon = "🔴"
                else:
                    dow_phase = f"Fase Netral ({g_val})"
                    dow_icon = "🟡"
        except Exception as e:
            log.warning(f"Dow phase check failed in /teknikal for {ticker}: {e}")

        # Trading Plan dengan injeksi pre-calculated objects
        bandar_avg = dow_res.bandar_avg if dow_res else None
        tp_gen = TradingPlanGenerator()
        plan = await tp_gen.generate(
            ticker,
            stock=stock,
            technical=technical,
            # Anchor bandar kanonik milik generator = sama dengan chart & deepdive.
            bandar_avg_cost=None,
            kalman_atr=kalman_atr,
            confluence_mode="advisory",
        )

        # Dynamic Alert Evaluation
        alert_tag, alert_short, alert_long = self._evaluate_dynamic_alert(stock, technical, dow_phase, plan)

        # Dynamic 3-Session Dot Signal Sequences
        dots_trend, dots_momentum = self._get_3_session_dots(stock, technical)

        from pulse.core.models import TradeQuality
        is_veto = plan and (plan.trade_quality == TradeQuality.AVOID or getattr(technical, "confluence_veto", "NONE") == "AVOID")
        is_caution = plan and plan.trade_quality == TradeQuality.CAUTION

        # Generate Kesimpulan Investasi AI (Suhu 0.75 / CIO View)
        cio_ctx = {
            "price": stock.current_price,
            "dow_phase": dow_phase,
            "dow_grade": dow_res.grade.value if (dow_res and hasattr(dow_res.grade, "value")) else "",
            "trend": technical.trend.value.title() if hasattr(technical.trend, "value") else "Bullish",
            "rsi": technical.rsi_14 or 50.0,
            "macd": "Bullish" if (technical.macd or 0) > (technical.macd_signal or 0) else "Bearish",
            "cmf_20": technical.cmf_20 or 0.0,
            "bandar_avg": bandar_avg or 0.0,
            "cr3": dow_res.cr3 if dow_res else 0.0,
            "smart_money_net": dow_res.smart_money_net if dow_res else 0.0,
            "foreign_net": dow_res.foreign_net if dow_res else 0.0,
            "stop_loss": plan.stop_loss if plan else 0.0,
            "tp1": plan.tp1 if plan else 0.0,
            "rr_ratio": plan.rr_ratio_tp1 if plan else 0.0,
            "kalman_fair_value": kalman_atr.get("kalman_fair_value", 0.0),
            "kalman_stretch_pct": kalman_atr.get("stretch_pct", 0.0),
            "kalman_regime": kalman_atr.get("regime", "HEALTHY_CORRIDOR"),
            "churning_warning": kalman_atr.get("churning_warning", False),
            "is_veto": is_veto,
            "is_heavy_dump": getattr(technical, "is_heavy_dump", False),
            "is_pullback_confirmed": getattr(technical, "is_pullback_confirmed", True),
            "pullback_condition": getattr(technical, "pullback_condition", None),
            "pullback_status": getattr(plan, "pullback_status", None) if plan else None,
        }
        cio_verdict = await generate_cio_investment_verdict(ticker, cio_ctx, getattr(self, "app", None))

        # High-Priority / Ultra-Concise mode output (/ta hp)
        if is_hp_mode:
            lines = []
            lines.append(f"— · {ticker} · TRADING PLAN · —")

            rr_part = f" · ⚖️ R:R 1:{plan.rr_ratio_tp1:.2f} ({plan.trade_quality.value.upper()})" if plan else ""
            lines.append(f"Last Rp{stock.current_price:,.0f}{rr_part}")
            lines.append(f"🧠 CIO: \"{cio_verdict}\"")

            lines.append(f"{dow_icon} {dow_phase}")
            if is_veto:
                lines.append("⛔ Alokasi 0 Lot (0%): Pembelian diblokir Guardrail Veto!")
            elif is_caution:
                lines.append("⚠️ Alokasi Dipotong 50%: Pelemahan Aliran Dana")

            trend_status = technical.trend.value.title() if hasattr(technical.trend, "value") else "Bullish"
            rsi_val = technical.rsi_14 or 50.0
            rsi_short = "OB" if rsi_val >= 70 else ("OS" if rsi_val <= 30 else "Sehat")

            macd_val = technical.macd or 0.0
            macd_sig = technical.macd_signal or 0.0
            if macd_val > 0 and macd_val > macd_sig:
                macd_short = "Bullish"
            elif macd_val <= 0 and macd_val > macd_sig:
                macd_short = "Bullish Cross"
            elif macd_val > 0 and macd_val <= macd_sig:
                macd_short = "Melemah"
            else:
                macd_short = "Bearish"

            # Kalman Stretch info di mode HP
            k_stretch = kalman_atr.get("stretch_pct", 0.0)
            k_str_mini = f" · Kalman {k_stretch:+.1f}%" if k_stretch != 0 else ""
            lines.append(f"{dots_trend} {trend_status}{k_str_mini} · RSI {rsi_val:.1f} ({rsi_short}) · MACD {macd_short}")

            # Money Flow Line in HP Mode
            if technical.cmf_20 is not None or getattr(technical, "obv_trend", None):
                cmf_hp = f"CMF {technical.cmf_20:+.2f}" if technical.cmf_20 is not None else ""
                obv_hp = technical.obv_trend.split()[0] if getattr(technical, "obv_trend", None) else ""
                lines.append(f"🌊 Flow: {cmf_hp} · OBV: {obv_hp}")

            # Trade Plan Section
            lines.append("─── Trade Plan ───")
            if plan:
                if is_veto and plan.exit_tactical:
                    et = plan.exit_tactical
                    lines.append(f"⛔ Mode Exit · Exit1 Rp{et.get('exit1', 0):,.0f} · Emergency SL Rp{et.get('emergency_sl', 0):,.0f}")
                else:
                    sl_str = f"SL {plan.stop_loss:,.0f} ({plan.stop_loss_percent:.0f}%)"
                    tp1_str = f"TP1 {plan.tp1:,.0f} ({plan.tp1_percent:+.2f}%)"
                    tp2_str = f" · TP2 {plan.tp2:,.0f} ({plan.tp2_percent:+.2f}%)" if plan.tp2 else ""
                    entry_lbl = f"Entry {plan.entry_price:,.0f}" if getattr(plan, "entry_type", "market") == "market" else f"Limit {plan.entry_price:,.0f}"
                    lines.append(f"{entry_lbl} · {sl_str} · {tp1_str}{tp2_str}")

            lines.append(f"{alert_tag} {alert_short}")

            # Smart Money Section
            lines.append("─── Smart Money ───")
            top_b_codes = []
            top_s_codes = []
            b_avg_str = ""
            try:
                from pulse.core.data.stockbit import StockbitClient
                from pulse.core.analysis.bandarmology.bandarmology import BandarmologyAnalyzer, TradeData
                sb_client = StockbitClient()
                sb_summary = await sb_client.fetch_broker_summary(ticker)
                if sb_summary:
                    top_b_codes = [b.broker_code for b in sb_summary.top_buyers[:5] if getattr(b, "broker_code", None)]
                    top_s_codes = [s.broker_code for s in sb_summary.top_sellers[:5] if getattr(s, "broker_code", None)]
                    
                    t_data = TradeData.from_broker_summary(sb_summary, stock_info=stock)
                    b_analyzer = BandarmologyAnalyzer()
                    b_avg = b_analyzer.calculate_bandar_avg_cost(t_data)
                    cr3 = b_analyzer.calculate_concentration_ratio(t_data)
                    eval_res = b_analyzer.evaluate_phase_and_signals(t_data, cr3, b_avg)
                    diff_pct = eval_res.get("price_diff_pct", 0.0)
                    b_avg_str = f"🏷️ Avg Bandar: Rp {b_avg:,.0f} ({diff_pct:+.1f}%) · CR3: {cr3:.1f}%"
            except Exception:
                pass

            if top_b_codes and top_s_codes:
                b_str = "·".join(top_b_codes)
                s_str = "·".join(top_s_codes)
                lines.append(f"🕵️‍♂️ B {b_str} | S {s_str}")
                if b_avg_str:
                    lines.append(b_avg_str)
            else:
                lines.append("🕵️‍♂️ Broker Flow: Belum tersedia (Token Stockbit expired / belum login)")

            lines.append("· fios · market intelligence, without the noise")
            return "\n".join(lines)

        # Standard mode output
        lines = []
        lines.append(f"─── TECHNICAL ANALYSIS & PLAN: {ticker} ───")
        lines.append(f"{stock.name or ticker} · {ticker}")
        vol_str = f"{stock.volume / 100:,.0f}" if stock.volume else "-"
        mkt_cap_str = f"Rp {stock.market_cap / 1e12:.2f} T" if stock.market_cap else "-"
        lines.append(f"Harga: Rp {stock.current_price:,.0f} | Market Cap: {mkt_cap_str} | Vol: {vol_str} lot")
        lines.append("")

        # Kesimpulan Manajer Investasi (CIO View) di Header
        lines.append("🧠 KESIMPULAN MANAJER INVESTASI (CIO VIEW):")
        lines.append(f"> \"{cio_verdict}\"")
        lines.append("")

        lines.append(f"{dow_icon} Dow Phase: {dow_phase}")

        # Verdict & Veto Alert First
        if is_veto:
            lines.append("⛔ Alokasi 0 Lot (0%): Pembelian diblokir oleh Guardrail Confluence Veto !")
        elif is_caution:
            lines.append("⚠️ Alokasi Dipotong 50%: Peringatan Aliran Dana Keluar / CMF Divergensi!")
        lines.append("")

        lines.append("─── Trend & Momentum Indicators ───")
        sma20_str = f"Rp {technical.sma_20:,.0f}" if technical.sma_20 else "-"
        sma50_str = f"Rp {technical.sma_50:,.0f}" if technical.sma_50 else "-"
        trend_status = technical.trend.value.title() if hasattr(technical.trend, "value") else "Bullish"
        lines.append(f"{dots_trend} Trend: {trend_status} (SMA 20: {sma20_str} | SMA 50: {sma50_str})")

        # Kalman Filter True State & Adaptive Corridor
        if kalman_atr:
            k_fv = kalman_atr.get("kalman_fair_value", 0.0)
            k_upper = kalman_atr.get("upper_stretch_band", 0.0)
            k_lower = kalman_atr.get("lower_stretch_band", 0.0)
            k_stretch = kalman_atr.get("stretch_pct", 0.0)
            k_regime = kalman_atr.get("regime", "HEALTHY_CORRIDOR")
            lines.append(f"🟢 Kalman True State: Fair Value Rp {k_fv:,.0f} (Stretch {k_stretch:+.1f}%) | Koridor [Rp {k_lower:,.0f} – Rp {k_upper:,.0f}]")
            if kalman_atr.get("double_extreme_oversold"):
                lines.append(f"  {kalman_atr.get('double_extreme_oversold_reason')}")
            elif kalman_atr.get("double_extreme_overbought"):
                lines.append(f"  {kalman_atr.get('double_extreme_overbought_reason')}")
            elif kalman_atr.get("churning_warning"):
                lines.append(f"  ⚠️ ALERT CHURNING: {kalman_atr.get('churning_reason')}")
            elif kalman_atr.get("climax_oversold_warning"):
                lines.append(f"  💡 CLIMAX ABSORPTION: {kalman_atr.get('climax_reason')}")

        rsi_val = technical.rsi_14 or 50.0
        rsi_zone = "Overbought Zone" if rsi_val >= 70 else ("Oversold Zone" if rsi_val <= 30 else "Bullish Zone Sehat")
        macd_signal_str = "Bullish Crossover" if (technical.macd or 0) > (technical.macd_signal or 0) else "Melemah / Bearish"
        lines.append(f"{dots_momentum} Momentum: RSI {rsi_val:.1f} ({rsi_zone}) | MACD {macd_signal_str}")

        # Aliran Dana & Volume (Money Flow)
        cmf_str = f"CMF-20: {technical.cmf_20:+.3f} ({technical.cmf_signal})" if technical.cmf_20 is not None else "CMF: Netral"
        obv_str = f"OBV: {technical.obv_trend}" if getattr(technical, "obv_trend", None) else "OBV: Netral"
        mfi_str = f"MFI-14: {technical.mfi_14:.1f}" if technical.mfi_14 is not None else ""
        vol_info = f"Vol: {technical.volume_spike}" if getattr(technical, "volume_spike", None) else ""

        flow_parts = [cmf_str, obv_str]
        if mfi_str:
            flow_parts.append(mfi_str)
        if vol_info:
            flow_parts.append(vol_info)
        lines.append(f"🌊 Aliran Dana: {' | '.join(flow_parts)}")

        # Volatilitas Dinamis (Bollinger Bands & ATR)
        atr_val = technical.atr_14 or (stock.current_price * 0.02)
        atr_pct = (atr_val / stock.current_price) * 100
        bb_w = technical.bb_width or 0.10
        if bb_w <= 0.08:
            bb_state = "Bollinger Bands Squeeze (Kompresi Volatilitas Rendah)"
        elif bb_w <= 0.18:
            bb_state = "Bollinger Bands Normal (Volatilitas Sehat)"
        else:
            bb_state = "Bollinger Bands Expansion (Volatilitas Tinggi / Fluktuatif)"
        lines.append(f"📊 Volatilitas: {bb_state} | ATR-14: Rp {atr_val:,.1f} (~{atr_pct:.1f}%)")
        lines.append("")

        if plan:
            if is_veto:
                lines.append("─── Tactical Exit Plan (Bagi Pemilik Barang) ───")
                lines.append("⛔ Keputusan Beli: BLOKIR TOTAL (0 Lot) — Dilarang Buka Posisi / Averaging Down.")
                lines.append("🛡️ Mode Proteksi Modal: Manfaatkan area pantulan retest untuk keluar posisi.")
                lines.append("")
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

                    lines.append(f"🎯 Exit 1 (Pullback / FVG)   : Rp {e1:,.0f} ({e1_pct:+.1f}%)" + (f" · {e1_desc}" if e1_desc else ""))
                    lines.append(f"🎯 Exit 2 (Bandar Avg / R2)  : Rp {e2:,.0f} ({e2_pct:+.1f}%)" + (f" · {e2_desc}" if e2_desc else ""))
                    lines.append(f"🛑 Emergency SL (Anti-Sweep) : Rp {esl:,.0f} ({esl_pct:+.1f}%)" + (f" · {esl_desc}" if esl_desc else ""))
                else:
                    lines.append(f"Exit Pullback: Rp {plan.tp1:,.0f} ({plan.tp1_percent:+.2f}%)")
                    lines.append(f"Cut Loss Mutlak: Rp {plan.stop_loss:,.0f} ({plan.stop_loss_percent:.2f}%)")
                lines.append("")
                lines.append("Quality: AVOID — Dilarang membuka posisi beli baru (Distribusi Masif / Veto Aktif).")
                lines.append("")
            else:
                lines.append("─── Trading Plan Realistis ───")
                if getattr(plan, "entry_type", "market") in ("pullback", "limit"):
                    diff_mkt = ((plan.entry_price - plan.current_market_price) / plan.current_market_price) * 100 if plan.current_market_price else 0
                    lines.append(f"Market Running: Rp {plan.current_market_price:,.0f}")
                    lines.append(f"Entry Target  : Rp {plan.entry_price:,.0f} ({diff_mkt:+.1f}% · {plan.entry_note or 'Pullback Demand'})")
                else:
                    lines.append(f"Entry: Rp {plan.entry_price:,.0f} (Harga Pasar / Support Terdekat)")

                if plan.pullback_status:
                    lines.append(f"Konfirmasi    : {plan.pullback_status}")
                if plan.pullback_condition:
                    lines.append(f"Peluang Masuk : {plan.pullback_condition}")

                lines.append(f"Stop Loss: Rp {plan.stop_loss:,.0f} ({plan.stop_loss_percent:.2f}%) · [Metode: {plan.stop_loss_method.title()}]")
                if plan.trailing_stop_scalp:
                    sc_diff = ((plan.trailing_stop_scalp - plan.entry_price) / plan.entry_price) * 100
                    lines.append(f"🛡️ LV Trailing Stop (Scalp): Rp {plan.trailing_stop_scalp:,.0f} ({sc_diff:+.1f}%) · Higher Low / Kalman Mikro")
                if plan.trailing_stop_swing:
                    sw_diff = ((plan.trailing_stop_swing - plan.entry_price) / plan.entry_price) * 100
                    lines.append(f"🛡️ LV Trailing Stop (Swing): Rp {plan.trailing_stop_swing:,.0f} ({sw_diff:+.1f}%) · Kalman Koridor / Support 1")
                hl_info = f" | Prev Higher Low: Rp {plan.prev_higher_low:,.0f}" if plan.prev_higher_low else ""
                lines.append(f"Justifikasi SL: Proteksi berbasis struktur {plan.stop_loss_method.title()} dengan buffer volatilitas ATR {atr_val:.1f}{hl_info}.")
                lines.append("")

                lines.append(f"TP1 Target: Rp {plan.tp1:,.0f} ({plan.tp1_percent:+.2f}%)")
                lines.append(f"Justifikasi TP1: Target konfluensi resistensi teknikal R1 / Swing High & angka genap psikologis.")
                lines.append("")

                if plan.tp2:
                    lines.append(f"TP2 Target: Rp {plan.tp2:,.0f} ({plan.tp2_percent:+.2f}%)")
                    lines.append(f"Justifikasi TP2: Target extension Fibonacci 161.8% & batas resistensi psikologis R2.")
                    lines.append("")

                lines.append(f"Risk:Reward Ratio: 1 : {plan.rr_ratio_tp1:.2f}")
                tq_val = plan.trade_quality.value.upper() if hasattr(plan.trade_quality, "value") else str(plan.trade_quality).upper()
                if tq_val == "CAUTION":
                    tq_desc = "Risiko tinggi / aliran dana keluar, pangkas ukuran lot 50% dan perketat SL."
                elif tq_val == "EXCELLENT":
                    tq_desc = "Setup R:R prima dengan konfluensi tren dan volume positif."
                elif tq_val == "GOOD":
                    tq_desc = "Setup R:R di atas 1:2.0 memenuhi kriteria high-probability trade."
                elif tq_val == "FAIR":
                    tq_desc = "Setup R:R memadai namun momentum moderat."
                else:
                    tq_desc = "Rasio Risk:Reward kurang menarik (di bawah 1:1.5)."
                lines.append(f"Quality: {tq_val} (Confidence: {plan.confidence}%) — {tq_desc}")
                lines.append("")

            # Dynamic Condition Alert
            lines.append(f"{alert_tag} Condition Alert")
            lines.append(alert_long)
            lines.append("")

        lines.append("Disclaimer: Bukan rekomendasi jual/beli. DYOR & selalu gunakan manajemen risiko.")
        lines.append("─── fios · market intelligence, without the noise ───")
        return "\n".join(lines)

    async def handle_plan(self, args: str) -> str:
        """Trading plan command handler with smart entry level and account size parsing."""
        if not args:
            return """Trading Plan - Generate TP/SL/RR analysis

Usage: /plan <TICKER> [entry_price] [account_size]

Examples:
  /plan BBCA                  - Auto detect entry (pullback / support retest)
  /plan BBCA 6600             - Custom limit entry at Rp 6,600
  /plan BBCA 6600 50jt        - Custom entry Rp 6,600 + Modal Rp 50 Juta
  /plan BBCA 50jt             - Auto entry + Modal Rp 50 Juta

Output includes:
  - Smart Entry Level (Pullback/Retest Demand vs Market Running)
  - Take Profit levels (TP1, TP2, TP3)
  - Stop Loss & Risk/Reward ratio
  - Position sizing & Lot recommendation
  - Actionable execution strategy"""

        parts = args.strip().split()
        ticker = parts[0].upper()

        entry_price: float | None = None
        account_size: float | None = None

        def _parse_num(token: str) -> tuple[float | None, str]:
            """Parse number string, returning (value, type_hint)."""
            t = token.lower().strip()
            is_explicit_entry = False
            if t.startswith("@"):
                is_explicit_entry = True
                t = t[1:]

            mult = 1.0
            if t.endswith("jt") or t.endswith("juta"):
                mult = 1_000_000.0
                t = t.replace("jt", "").replace("juta", "")
                return float(t.replace(",", "").replace(".", "")) * mult, "account"
            elif t.endswith("m") or t.endswith("miliar") or t.endswith("b"):
                mult = 1_000_000_000.0
                t = t.replace("miliar", "").replace("m", "").replace("b", "")
                return float(t.replace(",", "").replace(".", "")) * mult, "account"
            elif t.endswith("k") or t.endswith("rb"):
                mult = 1_000.0
                t = t.replace("rb", "").replace("k", "")

            cleaned = t.replace(",", "").replace(".", "").replace("rp", "")
            val = float(cleaned) * mult
            if is_explicit_entry:
                return val, "entry"
            if val >= 500_000:
                return val, "account"
            return val, "entry"

        for p in parts[1:]:
            try:
                val, hint = _parse_num(p)
                if hint == "account" and account_size is None:
                    account_size = val
                elif hint == "entry" and entry_price is None:
                    entry_price = val
                elif account_size is None:
                    account_size = val
                elif entry_price is None:
                    entry_price = val
            except Exception:
                pass

        from pulse.core.trading_plan import TradingPlanGenerator

        generator = TradingPlanGenerator()
        plan = await generator.generate(ticker, entry_price=entry_price)

        if not plan:
            return f"Could not generate trading plan for {ticker}. Make sure the ticker is valid."

        return generator.format_plan(plan, account_size=account_size)

    async def handle_chart(self, args: str) -> str:
        """Chart command handler - generate and save price chart as PNG."""
        if not args:
            return "Please specify a ticker. Usage: /chart BBCA [1mo|3mo|6mo|1y]"

        parts = args.strip().upper().split()
        ticker = parts[0]
        period = parts[1].lower() if len(parts) > 1 else "3mo"

        valid_periods = ["1mo", "3mo", "6mo", "1y", "2y"]
        if period not in valid_periods:
            period = "3mo"

        from pulse.core.chart_generator import ChartGenerator
        from pulse.core.data.yfinance import YFinanceFetcher

        fetcher = YFinanceFetcher()
        df = fetcher.get_history_df(ticker, period)

        if df is None or df.empty:
            return f"Could not fetch historical data for {ticker}"

        dates = df.index.strftime("%Y-%m-%d").tolist()
        prices = df["close"].tolist()
        volumes = df["volume"].tolist() if "volume" in df.columns else None

        generator = ChartGenerator()
        filepath = generator.price_chart(ticker, dates, prices, volumes, period)

        if not filepath:
            return f"Failed to generate chart for {ticker}"

        current = prices[-1]
        prev = prices[-2] if len(prices) > 1 else current
        change = current - prev
        change_pct = (change / prev * 100) if prev else 0

        interactive_url = f"http://localhost:8402/?ticker={ticker}&period={period}"
        return f"""{ticker}: Rp {current:,.0f} ({change:+,.0f}, {change_pct:+.2f}%)

Chart saved: {filepath}
Interactive Chart: {interactive_url}"""

    async def handle_forecast(self, args: str) -> str:
        """Forecast command handler - predict future prices and save chart as PNG."""
        if not args:
            return "Please specify a ticker. Usage: /forecast BBCA [7|14|30]"

        parts = args.strip().upper().split()
        ticker = parts[0]

        days = 7
        if len(parts) > 1:
            try:
                days = int(parts[1])
                days = min(max(days, 1), 30)
            except ValueError:
                days = 7

        from pulse.core.chart_generator import ChartGenerator
        from pulse.core.data.yfinance import YFinanceFetcher
        from pulse.core.forecasting import PriceForecaster

        fetcher = YFinanceFetcher()
        df = fetcher.get_history_df(ticker, "6mo")

        if df is None or df.empty:
            return f"Not enough data for forecasting {ticker}"

        prices = df["close"].tolist()
        dates = df.index.strftime("%Y-%m-%d").tolist()

        forecaster = PriceForecaster()
        result = await forecaster.forecast(ticker, prices, dates, days)

        if not result:
            return f"Forecast failed for {ticker}"

        generator = ChartGenerator()
        filepath = generator.forecast_chart(
            ticker=ticker,
            dates=dates,
            historical=prices,
            forecast=result.predictions,
            lower_bound=result.lower_bound,
            upper_bound=result.upper_bound,
            forecast_days=days,
        )

        current = prices[-1]
        target = result.target_price
        change_pct = (target - current) / current * 100
        trend_icon = "UP" if change_pct > 0 else "DOWN" if change_pct < 0 else "SIDEWAYS"

        summary = f"""Forecast: {ticker} ({days} days)

Current: Rp {current:,.0f}
Target: Rp {target:,.0f} ({change_pct:+.2f}%)
Trend: {trend_icon}
Support: Rp {result.support:,.0f}
Resistance: Rp {result.resistance:,.0f}
Confidence: {result.confidence:.0f}%"""

        if filepath:
            summary += f"\n\nChart saved: {filepath}"

        return summary
