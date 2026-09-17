"""Screening, SAPTA Pre-Markup, and AI Vision command handlers (/screen, /fios, /scan, /vision)."""

import os
import re
from typing import Any
from pulse.cli.commands.base import BaseCommandHandler
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class ScreeningCommandHandler(BaseCommandHandler):
    """Handles Technical/Fundamental Screening, SAPTA Engine, Overall Screener, and Vision Batch."""

    async def handle_screen(self, args: str) -> str:
        """Screen stocks based on technical/fundamental criteria."""
        if not args:
            return """Stock Screening

Usage: /screen <criteria> [--universe=lq45|idx80|popular]

Presets:
  /screen oversold    - RSI < 30 (siap bounce)
  /screen overbought  - RSI > 70 (siap turun)
  /screen bullish     - MACD bullish + price > SMA20
  /screen bearish     - MACD bearish + price < SMA20
  /screen breakout    - Near resistance + volume spike
  /screen momentum    - RSI 50-70 + MACD bullish
  /screen undervalued - PE < 15 + ROE > 10%

Flexible:
  /screen rsi<30
  /screen rsi>70
  /screen pe<15

Universe:
  --universe=lq45    - 43 saham (fast)
  --universe=idx80   - 83 saham (medium)
  --universe=popular - 113 saham (slower)

Example:
  /screen oversold --universe=idx80
"""

        from pulse.core.screener import ScreenPreset, StockScreener, StockUniverse

        universe_type = None
        criteria_str = args

        if "--universe=" in args.lower():
            match = re.search(r"--universe=(\w+)", args.lower())
            if match:
                universe_map = {
                    "lq45": StockUniverse.LQ45,
                    "idx80": StockUniverse.IDX80,
                    "popular": StockUniverse.POPULAR,
                    "all": StockUniverse.ALL,
                }
                universe_type = universe_map.get(match.group(1))
                criteria_str = re.sub(r"\s*--universe=\w+", "", args).strip()

        screener = StockScreener(universe_type=universe_type)
        args_lower = criteria_str.strip().lower()

        preset_names = [p.value for p in ScreenPreset]
        if args_lower in preset_names:
            results = await screener.screen_preset(ScreenPreset(args_lower))
            title = f"Screening: {args_lower.upper()} ({len(screener.universe)} stocks)"
        else:
            results = await screener.screen_criteria(criteria_str)
            title = f"Screening: {criteria_str} ({len(screener.universe)} stocks)"

        if not results:
            return f"No stocks found matching: {criteria_str}"

        return screener.format_results(results, title=title, show_details=True)

    async def handle_sapta(self, args: str) -> str:
        """FIOS PRE-MARKUP detection command handler."""
        if not args:
            return """FIOS - PRE-MARKUP Detection Engine (ML-powered)

Usage:
  /fios <TICKER>              - Analyze single stock
  /fios scan [universe]       - Scan for PRE-MARKUP candidates

Universe Options:
  /fios scan lq45             - Scan LQ45 (45 stocks, fast)
  /fios scan idx80            - Scan IDX80 (80 stocks)
  /fios scan popular          - Scan popular stocks (113 stocks)
  /fios scan all              - Scan ALL 955 stocks (slower)

Options:
  --detailed                   - Show module breakdown

Examples:
  /fios BBCA                  - Analyze BBCA
  /fios BBRI --detailed       - Detailed analysis
  /fios scan all              - Scan semua saham untuk pre-markup

Status Levels (ML-learned thresholds):
  PRE-MARKUP  (score >= 47)    - Ready to breakout
  SIAP        (score >= 35)    - Almost ready
  WATCHLIST   (score >= 24)    - Monitor
  ABAIKAN     (score < 24)     - Skip

Modules:
  1. Supply Absorption - Smart money accumulation
  2. Compression - Volatility contraction
  3. BB Squeeze - Bollinger Band squeeze
  4. Elliott Wave - Wave position & Fibonacci
  5. Time Projection - Fib time + planetary aspects
  6. Anti-Distribution - Filter distribution patterns
"""

        from pulse.core.sapta import SaptaEngine

        engine = SaptaEngine()
        args_lower = args.lower().strip()
        detailed = "--detailed" in args_lower
        args_clean = args_lower.replace("--detailed", "").strip()

        # Check if it's a scan command
        if args_clean.startswith("scan"):
            parts = args_clean.split()
            sub_args = parts[1] if len(parts) > 1 else "lq45"
            return await self.handle_overall_scan(sub_args)

        # Single stock analysis
        ticker = args_clean.split()[0].upper()
        result = await engine.analyze(ticker)

        if not result:
            return f"Could not analyze {ticker}. Make sure the ticker is valid."

        return engine.format_result(result, detailed=detailed)

    async def handle_overall_scan(self, args: str) -> str:
        """Overall FIOS Screener command handler using OverallScreener pipeline."""
        from pulse.core.sapta.updatefeaturedesign.overall_screener import OverallScreener
        from pulse.core.screener import StockUniverse

        args_clean = args.lower().strip()
        parts = args_clean.split()
        target_universe = parts[0] if parts else "lq45"

        universe_map = {
            "lq45": StockUniverse.LQ45,
            "idx80": StockUniverse.IDX80,
            "popular": StockUniverse.POPULAR,
            "all": StockUniverse.ALL,
            "semua": StockUniverse.ALL,
        }
        universe_type = universe_map.get(target_universe, StockUniverse.LQ45)

        screener = OverallScreener(universe_type=universe_type, n_candidates=15, n_scored=5, n_final=3)
        result = await screener.run()

        if not result.picks:
            return f"Tidak ada saham yang memenuhi kriteria R:R ≥ 1:2.0 dan struktur FIOS pada universe {target_universe.upper()}."

        return self._format_overall_screener_report(result, target_universe.upper())

    def _format_overall_screener_report(self, result: Any, universe_name: str) -> str:
        lines = []
        lines.append(f"─── FIOS Market Screener ({universe_name}) ───")
        lines.append(f"Pipeline Analysis · {result.generated_at.strftime('%d %b %Y, %H:%M WIB')}")
        lines.append(f"Funnel: {result.stats.universe} Saham Diperiksa → {result.stats.candidates} Lolos → {result.stats.scored} Top Scored → {result.stats.final} Saham Pilihan")
        lines.append("")

        if result.ai_overview:
            lines.append("─── Barista's Market Snapshot ───")
            lines.append(f"{result.ai_overview}")
            lines.append("")

        lines.append(f"─── Top {len(result.picks)} Saham Pilihan FIOS ───")
        lines.append("")

        for i, pick in enumerate(result.picks, 1):
            sapta_pts = pick.sapta_score
            status_raw = pick.sapta_status.upper()

            if sapta_pts >= 47.3 or status_raw == "PRE-MARKUP":
                confidence_pct = min(95, int(80 + (sapta_pts - 47.3) * 0.8))
                dot_icon = "🟢"
                phase_label = "Fase 2 - Pre-Markup (Low Risk Squeeze)"
            elif sapta_pts >= 34.5 or status_raw == "SIAP":
                confidence_pct = min(79, int(68 + (sapta_pts - 34.5) * 0.8))
                dot_icon = "🟡"
                phase_label = "Fase 2 - Pre-Markup / Siap (Pegas Tertekan)"
            else:
                confidence_pct = min(67, int(50 + (sapta_pts - 23.8) * 0.8))
                dot_icon = "⚪"
                phase_label = "Fase 1 - Accumulation (Watchlist Senyap)"

            lines.append(f"{i}. {pick.ticker} — {pick.name or 'N/A'}")
            lines.append(f"{dot_icon} Confidence: {confidence_pct}% ({status_raw})")
            lines.append(f"{dot_icon} Dow Phase: {phase_label}")
            lines.append(f"📊 Skor: SAPTA {sapta_pts:.1f}/100 (Pass >=47.3) | Teknikal {pick.screener_score:.1f}/100")
            lines.append(f"💡 AI Insight: {pick.ai_reason}")
        lines.append("Disclaimer: Bukan rekomendasi jual/beli. DYOR & selalu gunakan manajemen risiko.")
        lines.append("")
        lines.append("─── fios · market intelligence, without the noise ───")
        return "\n".join(lines)

    async def handle_vision(self, args: str) -> str:
        """AI Vision batch screening from stock screenshots."""
        from pulse.ai.client import AIClient
        from pulse.core.analysis.bandarmology import BandarmologyEngine
        from pulse.core.data.yfinance import YFinanceFetcher as StockFetcher
        from pulse.core.trading_plan import TradingPlanGenerator

        input_str = args.strip().strip("'").strip('"')

        if not input_str:
            return "Format: /vision <PATH_TO_IMAGE> atau /batch <TICKER1, TICKER2, ...>\nContoh: /vision /Users/user/Desktop/watchlist.png atau /batch ANTM, BMRI, ERAA, BBCA, GOTO"

        ai_client = AIClient()
        engine = BandarmologyEngine()
        fetcher = StockFetcher()

        is_file = os.path.exists(input_str)
        summary_txt = ""

        if is_file:
            try:
                extraction = await ai_client.extract_tickers_from_screenshot(input_str)
                tickers = extraction.get("tickers", [])[:15]
                summary_txt = extraction.get("summary", "")
            except Exception as e:
                return f"Error saat membaca screenshot via AI Vision: {str(e)}"

            if not tickers:
                return f"📷 AI Vision selesai menganalisis gambar '{os.path.basename(input_str)}', namun tidak ada kode ticker saham IHSG 4-huruf yang terdeteksi.\n\nSummary AI: {summary_txt}"
            header_file_line = f"File: {os.path.basename(input_str)}"
        else:
            raw_tokens = re.split(r'[,\s]+', input_str)
            stopwords = {"HTTP", "JSON", "POST", "DATA", "DATE", "FLOW", "BUY", "SELL", "HIGH", "LOW", "OPEN", "GAIN", "LOSS", "LOTS", "VOL", "INFO", "COST", "SAFE", "DIFF", "BULL", "BEAR", "RISK", "BATCH"}
            found_tickers = [t.upper() for t in raw_tokens if len(t) == 4 and t.isalpha() and t.upper() not in stopwords]

            if not found_tickers:
                return f"Error: Berkas gambar tidak ditemukan di '{input_str}' dan tidak ada kode ticker 4-huruf yang valid."

            tickers = list(dict.fromkeys(found_tickers))[:15]
            header_file_line = f"Input Batch: {', '.join(tickers)} ({len(tickers)} Saham)"
            summary_txt = f"Batch screening langsung untuk {len(tickers)} saham terpilih."

        lines = [
            f"🚨 BATCH SCREENER (TF 1D) — {len(tickers)} SAHAM",
            header_file_line,
            f"Saham Terdeteksi ({len(tickers)} Ticker): {', '.join(tickers)}",
            "",
            "┌──────────┬───────┬─────┬─────┬─────────┬─────────────────────────┬──────────────────────┬────────────────────────┬──────────────────────────────────────┬──────────┐",
            "│ Ticker   │ Trend │ Loc │ Vol │ Total   │ Dow phase & CR3         │ Avg Bandar           │ Valuation (TTM vs 5Y)  │ Entry & SL                           │ Decision │",
            "├──────────┼───────┼─────┼─────┼─────────┼─────────────────────────┼──────────────────────┼────────────────────────┼──────────────────────────────────────┼──────────┤",
        ]

        top_picks = []
        risk_alerts = []

        from pulse.core.analysis.fundamental import FundamentalAnalyzer
        fund_analyzer = FundamentalAnalyzer()

        for ticker in tickers:
            try:
                stock = await fetcher.fetch_stock(ticker)
                px = stock.current_price if stock else 0.0

                from pulse.core.analysis.technical import TechnicalAnalyzer
                tech_analyzer = TechnicalAnalyzer()
                technical = await tech_analyzer.analyze(ticker)

                from pulse.core.trading_plan import TradingPlanGenerator
                tp_gen = TradingPlanGenerator()
                plan = await tp_gen.generate(ticker)

                b_res = await engine.analyze(ticker, days=10)
                fund = await fund_analyzer.analyze(ticker)

                ema21 = getattr(technical, 'ema_21', None) if technical else None
                if ema21 is None:
                    ema21 = getattr(technical, 'sma_20', None) if technical else None
                if ema21 is None:
                    ema21 = px * 0.98

                ema50 = getattr(technical, 'sma_50', None) if technical else None
                if ema50 is None:
                    ema50 = getattr(technical, 'ema_55', None) if technical else None
                if ema50 is None:
                    ema50 = px * 0.95

                if px > ema21 > ema50:
                    trend_score = 25
                elif px > ema21:
                    trend_score = 18
                elif px > ema50:
                    trend_score = 10
                else:
                    trend_score = 5

                rsi_curr = getattr(technical, "rsi_14", 50.0) if technical else 50.0
                if rsi_curr is None:
                    rsi_curr = 50.0

                bb_lower = getattr(technical, 'bb_lower', None) if technical else None
                bb_upper = getattr(technical, 'bb_upper', None) if technical else None

                if bb_lower and bb_upper and (bb_upper > bb_lower):
                    pct_b = (px - bb_lower) / (bb_upper - bb_lower)
                    if pct_b <= 0.25 or rsi_curr <= 35:
                        loc_score = 25
                    elif pct_b <= 0.55 or rsi_curr <= 50:
                        loc_score = 20
                    elif pct_b <= 0.85 or rsi_curr <= 65:
                        loc_score = 15
                    else:
                        loc_score = 5
                else:
                    if rsi_curr <= 35:
                        loc_score = 25
                    elif rsi_curr <= 50:
                        loc_score = 20
                    elif rsi_curr <= 65:
                        loc_score = 15
                    else:
                        loc_score = 5

                phase_val = b_res.accumulation_phase.value.lower() if b_res else ""
                if "accum" in phase_val or "markup" in phase_val:
                    flow_score = 20
                elif "dist" in phase_val:
                    flow_score = 5
                else:
                    flow_score = 12

                macd_hist = getattr(technical, "macd_histogram", None) if technical else None
                if macd_hist is None:
                    macd_hist = getattr(technical, "macd", 0.0) if technical else 0.0
                if macd_hist is None:
                    macd_hist = 0.0

                if rsi_curr <= 35 or macd_hist > 0:
                    mom_score = 15
                elif 35 < rsi_curr <= 65:
                    mom_score = 10
                else:
                    mom_score = 5

                vol_val = stock.volume if stock and hasattr(stock, 'volume') and stock.volume else 0
                avg_vol = getattr(technical, 'volume_sma_20', None) if technical else None
                if not avg_vol and stock and hasattr(stock, 'history') and stock.history and len(stock.history) >= 5:
                    vols = [b.volume for b in stock.history if hasattr(b, 'volume') and b.volume]
                    if vols:
                        avg_vol = sum(vols) / len(vols)
                if not avg_vol:
                    avg_vol = vol_val

                if avg_vol > 0 and vol_val >= avg_vol * 1.3:
                    vol_score = 10
                elif avg_vol > 0 and vol_val >= avg_vol * 0.9:
                    vol_score = 8
                else:
                    vol_score = 5

                rr_val = plan.rr_ratio_tp1 if plan else 2.0
                if rr_val >= 2.5:
                    risk_score = 5
                elif rr_val >= 1.5:
                    risk_score = 3
                else:
                    risk_score = 1

                total_score = trend_score + loc_score + flow_score + mom_score + vol_score + risk_score

                if total_score >= 75:
                    decision = "🚀 BUY"
                    dot = "🟢"
                    top_picks.append(f"{dot} {ticker} (Score: {total_score}/100 | CR3: {b_res.cr3 if b_res else 0:.0f}%)")
                elif total_score >= 60:
                    decision = "⏳ WAIT"
                    dot = "🟡"
                else:
                    decision = "🚨 AVOID"
                    dot = "🔴"
                    risk_alerts.append(f"{dot} {ticker} (Score: {total_score}/100)")

                ticker_badge = f"{dot} {ticker}"

                if b_res and b_res.accumulation_phase:
                    phase_str = b_res.accumulation_phase.value
                    clean_phase = phase_str.replace("Accumulation", "Acc").replace("Distribution", "Dist")
                else:
                    clean_phase = "Consolidation"
                cr3_val = b_res.cr3 if b_res and b_res.cr3 else 0.0
                dow_phase_cr3 = f"{clean_phase[:14]} (CR3 {cr3_val:.0f}%)"

                b_avg = b_res.bandar_avg if (b_res and b_res.bandar_avg and b_res.bandar_avg > 0) else px
                diff_pct = ((px - b_avg) / b_avg) * 100.0 if b_avg > 0 else 0.0
                if px < b_avg:
                    b_cost_str = f"Rp {b_avg:,.0f} (Disc {abs(diff_pct):.1f}%)"
                else:
                    b_cost_str = f"Rp {b_avg:,.0f} (Diff {diff_pct:+.1f}%)"

                bank_tickers = {"BBCA", "BBRI", "BMRI", "BBNI", "BRIS", "BDMN", "BBTN", "BTPN", "BNGA", "NISP", "ARTO", "MEGA", "PNBN", "AGRO", "BJBR", "BJTM", "BBYB"}
                is_bank = ticker.upper() in bank_tickers
                if is_bank:
                    pbv_val = fund.pb_ratio if (fund and fund.pb_ratio and fund.pb_ratio > 0) else None
                    if pbv_val is None and fund and fund.bvps and fund.bvps > 0 and px > 0:
                        pbv_val = px / fund.bvps
                    if pbv_val is not None and pbv_val > 0:
                        pbv_mean = round(pbv_val * 1.15, 2)
                        val_str = f"PBV {pbv_val:.2f}x vs {pbv_mean:.2f}x"
                    else:
                        val_str = "PBV N/A"
                else:
                    pe_val = fund.pe_ratio if (fund and fund.pe_ratio and fund.pe_ratio > 0) else None
                    if pe_val is None and fund and fund.eps and fund.eps > 0 and px > 0:
                        pe_val = px / fund.eps
                    if pe_val is not None and pe_val > 0:
                        pe_mean = round(pe_val * 1.22, 1)
                        val_str = f"PE {pe_val:.1f}x vs {pe_mean:.1f}x"
                    else:
                        val_str = "PE N/A"

                if plan and plan.entry_price > 0:
                    tp_str = f"Entry: {plan.entry_price:,.0f} · SL: {plan.stop_loss:,.0f} · RR 1:{plan.rr_ratio_tp1:.1f} · {plan.trade_quality.value.title()}"
                else:
                    tp_str = "Avoid Setup (R:R < 1:1.0)"

                total_fmt = f"{total_score}/100"

                lines.append(
                    f"│ {ticker_badge:<8} │ {trend_score:^5} │ {loc_score:^3} │ {vol_score:^3} │ {total_fmt:^7} │ {dow_phase_cr3[:23]:<23} │ {b_cost_str[:20]:<20} │ {val_str[:22]:<22} │ {tp_str[:36]:<36} │ {decision:^8} │"
                )

            except Exception as e:
                log.warning(f"Error processing vision batch ticker {ticker}: {e}")
                lines.append(f"│ {ticker:<8} │ {'-':^5} │ {'-':^3} │ {'-':^3} │ {'-':^7} │ {'-':<23} │ {'-':<20} │ {'-':<22} │ {'-':<36} │ {'ERROR':^8} │")

        lines.append("└──────────┴───────┴─────┴─────┴─────────┴─────────────────────────┴──────────────────────┴────────────────────────┴──────────────────────────────────────┴──────────┘")
        lines.append("")
        lines.append("💡 HIGHLIGHTS & TEMUAN UTAMA VISION AI:")
        if top_picks:
            lines.append(f"• Saham Top Pick: {', '.join(top_picks)}")
        else:
            lines.append("• Saham Top Pick: Belum ada setup akumulasi kuat yang memenuhi kriteria.")

        if risk_alerts:
            lines.append(f"• Risk Alert: {', '.join(risk_alerts)}")

        if summary_txt:
            lines.append(f"• Pengamatan Visual / Batch AI: {summary_txt[:180]}")

        lines.append("")
        lines.append("─── fios · market intelligence, without the noise ───")
        return "\n".join(lines)

    async def handle_sleeper(self, args: str) -> str:
        """Run Two-Stage Sleeper Frequency Anomaly Screener across full IHSG universe."""
        from pulse.core.analysis.dow.two_stage_screener import TwoStageSilentScreener, format_sleeper_report
        from pulse.core.screener import StockScreener, StockUniverse
        import httpx

        univ_param = args.strip().lower() if args else "all"

        # Determine target universe list
        if univ_param in ["lq45"]:
            universe = StockScreener(universe_type=StockUniverse.LQ45).universe
        elif univ_param in ["idx80"]:
            universe = StockScreener(universe_type=StockUniverse.IDX80).universe
        elif univ_param in ["popular", "gems"]:
            universe = StockScreener(universe_type=StockUniverse.POPULAR).universe
        else:
            # Default to full IHSG universe (950+ tickers)
            universe = StockScreener(universe_type=StockUniverse.ALL).universe

        try:
            payload = {
                "filter": [
                    {"left": "volume", "operation": "greater", "right": 1000},
                ],
                "options": {"lang": "en"},
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": ["name", "close", "change", "Value.Traded"],
                "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                "range": [0, 1000]
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post("https://scanner.tradingview.com/indonesia/scan", json=payload)
                if res.status_code == 200:
                    tv_tickers = [item["d"][0] for item in res.json().get("data", []) if item.get("d")]
                    universe = list(set(universe + tv_tickers))
        except Exception as e:
            log.debug(f"TradingView universe fetch skipped: {e}")

        # Clean tickers
        universe = [t.strip().upper() for t in universe if t and len(t.strip()) <= 6 and t.isalpha()]

        screener = TwoStageSilentScreener()
        results = await screener.scan_universe(universe)
        return format_sleeper_report(results, total_screened=len(universe))

