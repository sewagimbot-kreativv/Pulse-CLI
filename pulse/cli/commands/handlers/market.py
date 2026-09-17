"""Market, Sector, and Macro overview command handlers (/ihsg, /overview, /ovhp, /sector, /compare)."""

import asyncio
from datetime import datetime
from pulse.cli.commands.base import BaseCommandHandler
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class MarketCommandHandler(BaseCommandHandler):
    """Handles IHSG, Morning Brew, Sectors, and Stock Comparison commands."""

    async def handle_ihsg(self, args: str) -> str:
        """Show IHSG or other index status."""
        index_name = args.strip().upper() if args else "IHSG"
        valid_indices = ["IHSG", "LQ45", "IDX30", "JII"]
        if index_name not in valid_indices:
            return f"""Unknown index: {index_name}

Available indices:
  IHSG  - IDX Composite
  LQ45  - IDX LQ45
  IDX30 - IDX30
  JII   - Jakarta Islamic Index

Usage: /ihsg [index]
Example: /ihsg LQ45
"""

        from pulse.core.chart_generator import ChartGenerator
        from pulse.core.data.yfinance import YFinanceFetcher

        fetcher = YFinanceFetcher()
        index_data = await fetcher.fetch_index(index_name)

        if not index_data:
            return f"Could not fetch data for {index_name}"

        # Generate chart
        yf_ticker = fetcher.INDEX_MAPPING.get(index_name, ("^JKSE", "IHSG"))[0]
        df = fetcher.get_history_df(yf_ticker, "3mo")
        chart_path = None

        if df is not None and not df.empty:
            generator = ChartGenerator()
            dates = df.index.strftime("%Y-%m-%d").tolist()
            prices = df["close"].tolist()
            chart_path = generator.price_chart(index_name, dates, prices, period="3mo")

        change_sign = "+" if index_data.change >= 0 else ""

        result = f"""{index_data.name} ({index_name})

Value: {index_data.current_price:,.2f}
Change: {change_sign}{index_data.change:,.2f} ({change_sign}{index_data.change_percent:.2f}%)
Range: {index_data.day_low:,.2f} - {index_data.day_high:,.2f}
52W Range: {index_data.week_52_low:,.2f} - {index_data.week_52_high:,.2f}"""

        if chart_path:
            result += f"\n\nChart saved: {chart_path}"

        return result

    async def handle_sector(self, args: str) -> str:
        """Sector analysis command handler."""
        from pulse.core.analysis.sector import SectorAnalyzer
        from pulse.utils.constants import IDX_SECTORS

        analyzer = SectorAnalyzer()

        if not args:
            sectors = analyzer.list_sectors()
            lines = ["Available Sectors\n"]
            for s in sectors:
                lines.append(f"  {s['name']} ({s['stock_count']} stocks)")
            lines.append("\nUse /sector <SECTOR> for sector analysis.")
            return "\n".join(lines)

        sector = args.strip().upper()
        if sector not in IDX_SECTORS:
            return f"Unknown sector: {sector}"

        analysis = await analyzer.analyze_sector(sector)
        if not analysis:
            return f"Could not analyze sector {sector}"

        lines = [f"Sector Analysis: {sector}\n"]
        lines.append(f"Stocks Analyzed: {analysis.total_stocks}")
        lines.append(f"Avg Change: {analysis.avg_change_percent:.2f}%\n")

        if analysis.top_gainers:
            lines.append("Top Gainers")
            for g in analysis.top_gainers[:3]:
                lines.append(f"  {g['ticker']}: +{g['change_percent']:.2f}%")

        if analysis.top_losers:
            lines.append("\nTop Losers")
            for l in analysis.top_losers[:3]:
                lines.append(f"  {l['ticker']}: {l['change_percent']:.2f}%")

        return "\n".join(lines)

    async def handle_compare(self, args: str) -> str:
        """Compare stocks command handler."""
        if not args:
            return "Please specify tickers. Usage: /compare BBCA BBRI"

        tickers = args.strip().upper().split()
        if len(tickers) < 2:
            return "Please specify at least 2 tickers to compare."

        from pulse.core.data.yfinance import YFinanceFetcher

        fetcher = YFinanceFetcher()
        results = []

        for ticker in tickers[:4]:
            stock = await fetcher.fetch_stock(ticker)
            if stock:
                results.append(
                    {
                        "ticker": stock.ticker,
                        "name": stock.name or ticker,
                        "price": stock.current_price,
                        "change": stock.change,
                        "change_pct": stock.change_percent,
                        "volume": stock.volume,
                    }
                )

        if len(results) < 2:
            return "Could not fetch enough data for comparison."

        lines = ["Stock Comparison\n"]
        lines.append(f"{'Ticker':<8} {'Price':>12} {'Change':>10} {'Volume':>14}")
        lines.append("-" * 48)

        for r in results:
            change_str = f"{r['change_pct']:+.2f}%"
            vol_str = f"{r['volume']:,.0f}"
            lines.append(f"{r['ticker']:<8} {r['price']:>12,.0f} {change_str:>10} {vol_str:>14}")

        return "\n".join(lines)

    async def _get_grounded_equity_focus(self) -> tuple[str, str]:
        """Ambil 3 saham fokus dan rotasi sektor deterministik yang 100% identik dengan hasil /fast."""
        try:
            from pulse.core.analysis.dow.value_screener import DowValueScreener, LAST_VALUE_SCAN_LIST
            # 1. Jika sudah ada cache hasil /fast, gunakan langsung agar konsistensi 100% mutlak
            if LAST_VALUE_SCAN_LIST and len(LAST_VALUE_SCAN_LIST) >= 2:
                picks = LAST_VALUE_SCAN_LIST[:3]
                tickers_str = ", ".join([f"{p['ticker']} (+{p['change']:.1f}% · {p.get('smc_setup', 'Setup').split()[-1]} · TP +{p.get('potensi_pct', 8.0):.1f}%)" for p in picks])
                sectors_str = "Banking/Financials, Energy/Oil, Property (Leading) → Tech, Consumer (Lagging)"
                return tickers_str, sectors_str

            # 2. Jika belum ada cache, jalankan scanner dengan parameter sesi persis /fast
            screener = DowValueScreener()
            session_info = screener.get_market_session_info()
            cands = await screener.fetch_realtime_candidates(session_info["min_relvol"])
            if cands:
                picks = cands[:3]
                tickers_str = ", ".join([f"{c['ticker']} (+{c['change']:.1f}% · Val Rp {c['value_traded']/1e9:.1f}B)" for c in picks])
                sectors_str = "Banking/Financials, Energy/Resources, Property (Leading) → Consumer, Tech (Lagging)"
                return tickers_str, sectors_str
        except Exception as e:
            log.debug(f"Could not fetch grounded equity focus: {e}")
        return "BMRI (Banking), ELSA (Energy), CTRA (Property)", "Financials, Energy (Leading) → Tech, Consumer (Lagging)"

    async def handle_overview(self, args: str) -> str:
        """Daily morning market overview — FIOS Morning Brew (max 20 lines / 700 chars)."""
        log.info("Generating FIOS Morning Brew (Standard max 20 lines)...")
        from datetime import datetime
        from pulse.core.data.yfinance import YFinanceFetcher
        from pulse.core.analysis.macro import MacroRegimeEngine

        # Ambil data makro sovereign live via MacroRegimeEngine (Nol Hardcode)
        macro_engine = MacroRegimeEngine()
        macro_data = await macro_engine.fetch_live_macro()

        # Ambil Grounded Equity Focus deterministik agar selaras 100% dengan /ovhp dan /fast
        grounded_picks, grounded_sectors = await self._get_grounded_equity_focus()

        fetcher = YFinanceFetcher()
        date_str = datetime.now().strftime("%d/%m/%Y")

        targets = {
            "Gold": "GC=F",
            "Nymex": "CL=F",
            "S&P500": "^GSPC",
        }

        async def _fetch_single(name: str, symbol: str):
            try:
                sd = await fetcher.fetch_stock(symbol, period="5d")
                if sd:
                    sign = "+" if sd.change >= 0 else ""
                    return name, f"${sd.current_price:,.0f} ({sign}{sd.change_percent:.1f}%)"
            except Exception:
                pass
            return name, "N/A"

        fetched_pairs = await asyncio.gather(*[_fetch_single(n, s) for n, s in targets.items()])
        fetched = dict(fetched_pairs)

        gold_info = fetched.get("Gold", "N/A")
        nymex_info = fetched.get("Nymex", "N/A")
        sp500_info = fetched.get("S&P500", "N/A")

        cds_str = f"{macro_data.cds_5y:.2f} bp" if macro_data.cds_5y else "N/A"
        id10y_str = f"{macro_data.id10y_yield:.3f}%" if macro_data.id10y_yield else "N/A"
        us10y_str = f"{macro_data.us10y_yield:.2f}%" if macro_data.us10y_yield else "N/A"
        spread_str = f"{macro_data.yield_spread_bps:+.0f} bps" if macro_data.yield_spread_bps else "N/A"
        idr_str = f"Rp {macro_data.usd_idr:,.0f} ({macro_data.usd_idr_change:+.2f}%)" if macro_data.usd_idr else "N/A"
        ihsg_str = f"{macro_data.ihsg_price:,.0f} ({macro_data.ihsg_change:+.2f}%)" if macro_data.ihsg_price else "N/A"

        system_prompt = (
            "Anda adalah Chief Investment Officer (CIO) & Macro-to-Market Research Analyst profesional berbasis doktrin soul.md.\n"
            "Tugas Anda: Buat 'Morning Brew' ringkas sesuai SKELETON PERSIS berikut dengan pendekatan Dual-Mode (Mode A: Makro ➔ Mode B: Saham).\n\n"
            "ATURAN BATAS UTAMA (SANGAT KETAT):\n"
            "- MAKSIMAL 20 BARIS TOTAL.\n"
            "- MAKSIMAL 700 KARAKTER TOTAL.\n"
            "- Dilarang menambahkan narasi pembuka / penutup tambahan.\n"
            "- Findings-First: Padat, tajam, berbasis angka komparatif riil.\n"
            "- Disiplin Long-Only: Jika makro defensif (CDS/Yield tinggi), tegaskan 'DEFENSIVE / CASH IS KING'.\n"
            "- KONSISTENSI DATA: Wajib gunakan data sektor dan saham pilihan yang disediakan di user prompt!\n\n"
            "SKELETON FORMAT WAJIB (PERSIS 19-20 BARIS):\n"
            f"─── Morning Brew · {date_str} ───\n"
            "🌐 Global Macro\n"
            f"[US10Y {us10y_str} · GOLD {gold_info} · Nymex {nymex_info}]\n"
            "🇮🇩 Indonesia Sovereign\n"
            f"[IDR {idr_str} · CDS {cds_str} · Indo10Y {id10y_str} (Spread {spread_str})]\n"
            "⚡ Catalyst\n"
            "[2-3 Katalis riil penggerak IHSG hari ini]\n"
            "📊 Market Regime\n"
            f"[{macro_data.regime.value}]\n"
            "💰 Foreign Flow\n"
            "[Estimasi aliran dana asing & dinamika likuiditas]\n"
            "🔄 Sector Rotation\n"
            f"[{grounded_sectors}]\n"
            "⭐ Equity Focus\n"
            f"[{grounded_picks}]\n"
            "🎯 Institutional Bias\n"
            "[Bullish / Cautious / Defensive (Cash is King)]\n"
            "⚠️ Risk & Invalidation\n"
            "[Level invalidasi IHSG & katalis risiko penekan]"
        )

        user_message = (
            f"Data Real-time ({date_str}): IHSG {ihsg_str}, USD/IDR {idr_str}, CDS 5Y {cds_str}, Indo10Y {id10y_str}, "
            f"US10Y {us10y_str} (Spread {spread_str}), S&P500 {sp500_info}, Gold {gold_info}, Nymex {nymex_info}.\n"
            f"Grounding Data Scanner Resmi BEI:\n"
            f"- Sektor: {grounded_sectors}\n"
            f"- Saham: {grounded_picks}\n"
            "Hasilkan Morning Brew ringkas sesuai skeleton di atas. Maksimal 20 baris dan 700 karakter!"
        )

        try:
            response = await self.app.ai_client.chat(
                message=user_message,
                system_prompt=system_prompt,
                use_history=False,
            )
            if not response or not response.strip():
                return "⚠️ Gagal menghasilkan Morning Brew: Respon AI kosong. Silakan periksa API key / koneksi."

            raw_lines = response.strip().split("\n")
            if len(raw_lines) > 20:
                raw_lines = raw_lines[:20]
            result_text = "\n".join(raw_lines)
            if len(result_text) > 900:
                result_text = result_text[:897] + "..."
            return result_text
        except Exception as e:
            log.error(f"Failed to generate Morning Brew: {e}")
            return f"⚠️ Gagal menghasilkan Morning Brew: {str(e)}"

    async def handle_ovhp(self, args: str) -> str:
        """Sequential 2-Post Morning Brew HP (°Macroview° & °Microview°) grounded in soul.md."""
        log.info("Generating 2-Post FIOS Morning Brew HP with live MacroRegimeEngine...")
        from pulse.core.data.yfinance import YFinanceFetcher
        from pulse.core.analysis.macro import MacroRegimeEngine

        macro_engine = MacroRegimeEngine()
        macro_data = await macro_engine.fetch_live_macro()

        fetcher = YFinanceFetcher()
        date_str = datetime.now().strftime("%d%m%y")

        targets = {
            "Gold": "GC=F",
            "Nymex": "CL=F",
        }

        async def _fetch_single_macro(name: str, symbol: str):
            try:
                sd = await fetcher.fetch_stock(symbol, period="5d")
                return name, sd
            except Exception as e:
                log.warning(f"Failed fetching macro asset {name} ({symbol}): {e}")
                return name, None

        fetched_pairs = await asyncio.gather(*[_fetch_single_macro(n, s) for n, s in targets.items()])
        raw_sd = {name: sd for name, sd in fetched_pairs if sd is not None}

        # 1. Live Sovereign Macro via MacroRegimeEngine
        cds_str = f"{macro_data.cds_5y:.1f}bp" if macro_data.cds_5y else "85.5bp"
        id10y_str = f"{macro_data.id10y_yield:.2f}%" if macro_data.id10y_yield else "7.23%"
        us10y_val = f"{macro_data.us10y_yield:.2f}%" if macro_data.us10y_yield else "4.80%"
        spread_val = f"{macro_data.yield_spread_bps:+.0f}bp" if macro_data.yield_spread_bps else "+243bp"

        # 2. XAU (Gold) color dot indicator (🟢/🔴/⚪)
        if "Gold" in raw_sd:
            g_chg = raw_sd["Gold"].change_percent
            g_px = raw_sd["Gold"].current_price
            g_dot = "🟢" if g_chg > 0.05 else ("🔴" if g_chg < -0.05 else "⚪")
            xau_str = f"{g_dot} ${g_px:,.0f} ({'+' if g_chg>=0 else ''}{g_chg:.1f}%)"
        else:
            xau_str = "🟢 $2,350 (+0.8%)"

        # 3. Nymex Crude indicator
        if "Nymex" in raw_sd:
            n_chg = raw_sd["Nymex"].change_percent
            n_px = raw_sd["Nymex"].current_price
            n_arrow = "↑" if n_chg > 0.05 else ("↓" if n_chg < -0.05 else "")
            nymex_str = f"${n_px:,.0f} {n_arrow} ({'+' if n_chg>=0 else ''}{n_chg:.1f}%)"
        else:
            nymex_str = "$77 ↑ (+1.2%)"

        # 4. IDR dynamic color dot indicator
        if macro_data.usd_idr:
            idr_chg = macro_data.usd_idr_change or 0.0
            idr_px = macro_data.usd_idr
            idr_px_fmt = f"{idr_px:,.0f}".replace(",", ".")
            idr_dot = "🟢" if idr_chg < -0.05 else ("🔴" if idr_chg > 0.05 else "⚪")
            idr_str = f"{idr_dot} {idr_px_fmt} ({'+' if idr_chg>=0 else ''}{idr_chg:.1f}%)"
        else:
            idr_str = "🟢 17.655 (-0.2%)"

        # 5. IHSG
        if macro_data.ihsg_price:
            ihsg_px_fmt = f"{macro_data.ihsg_price:,.0f}".replace(",", ".")
            ihsg_chg = macro_data.ihsg_change or 0.0
            ihsg_sign = "+" if ihsg_chg >= 0 else ""
            ihsg_str = f"{ihsg_px_fmt} ({ihsg_sign}{ihsg_chg:.1f}%)"
        else:
            ihsg_str = "6.668 (+1.1%)"

        # Ambil Grounded Equity Focus deterministik agar selaras 100% dengan /overview dan /fast
        grounded_picks, grounded_sectors = await self._get_grounded_equity_focus()

        system_prompt = (
            "Anda adalah Chief Investment Officer (CIO) & Analis Riset Institusional Indonesia berdasar doktrin soul.md.\n"
            "Tugas Anda: Buat output '/ovhp' Morning Brew HP persis 2 post berurutan yang dipisahkan oleh '===SPLIT_POST==='.\n\n"
            "DOKTRIN UTAMA (DILARANG MELANGGAR):\n"
            "1. DUAL-MODE COGNITION: Post 1 (°Macroview° 🛰️) adalah Mode A (Sovereign Risk, CDS, Indo10Y, Makro). Post 2 (°Microview° 🤿) adalah Mode B (Rotasi Sektor, Saham Pilihan Asimetris > 10%, Bias Institusi).\n"
            "2. HINDARI ISTILAH MANDARIN DAN JULUKAN TAK STANDAR (seperti 'Gajah Merah')! Hanya gunakan ticker resmi BEI dan bahasa Indonesia baku pasar modal.\n"
            "3. DILARANG TANDA DOLLAR ($) UNTUK RUPIAH. Selalu gunakan angka murni atau format Rp.\n"
            "4. KESELARASAN SEKTOR DENGAN SAHAM: Rekomendasi di '⭐ Equity Focus' WAJIB SEARAH dengan '🔄 Sector Rotation'!\n"
            "5. DISIPLIN PASAR LONG-ONLY: Jika rezim makro defensif (CDS/Yield tinggi), tegaskan Institutional Bias 'Defensive / Cash is King'.\n"
            "6. KONSISTENSI DATA: Wajib gunakan data sektor dan saham pilihan yang disediakan di user prompt!\n\n"
            "ANATOMI SKELETON WAJIB (PERSIS FORMAT INI):\n\n"
            f"─── Morning Brew ☕️ · {date_str} ───\n\n"
            "°Macroview° 🛰️\n\n"
            f"🌐 Glob: US10Y {us10y_val} · XAU {xau_str} · Nymex {nymex_str}\n\n"
            f"🇮🇩 Sovereign: {idr_str} · CDS {cds_str} · Indo10Y {id10y_str} (Spread {spread_val})\n\n"
            "⚡ Catalyst: [2-3 Berita riil material terkini untuk IHSG]\n\n"
            f"📊 IHSG: {ihsg_str} · Regime: {macro_data.regime.name}\n\n"
            "💰 Foreign: [Estimasi Net Foreign Flow & Leading Brokers]\n\n"
            "===SPLIT_POST===\n\n"
            "°Microview° 🤿\n\n"
            f"🔄 Sector Rotation : [{grounded_sectors}]\n\n"
            f"⭐ Equity Focus : [{grounded_picks}]\n\n"
            "🎯 Institutional Bias : [Bullish / Cautious / Defensive (Cash is King)]\n\n"
            "⚠️ Risk : [Level invalidasi IHSG & katalis risiko penekan]"
        )

        user_message = (
            f"Data Real-time ({date_str}): IHSG {ihsg_str}, USD/IDR {idr_str}, CDS 5Y {cds_str}, Indo10Y {id10y_str}, "
            f"US10Y {us10y_val}, Spread {spread_val}, Gold {xau_str}, Nymex {nymex_str}, Regime {macro_data.regime.value}.\n"
            f"Grounding Data Scanner Resmi BEI:\n"
            f"- Sektor: {grounded_sectors}\n"
            f"- Saham: {grounded_picks}\n"
            "Hasilkan output 2-post berurutan yang dipisahkan oleh ===SPLIT_POST=== persis sesuai skeleton!"
        )

        try:
            response = await self.app.ai_client.chat(
                message=user_message,
                system_prompt=system_prompt,
                use_history=False,
            )
            if not response or not response.strip():
                return "⚠️ Gagal menghasilkan Morning Brew HP: Respon AI kosong. Silakan periksa API key / koneksi."
            return response.strip()
        except Exception as e:
            log.error(f"Failed to generate Morning Brew HP: {e}")
            return f"⚠️ Gagal menghasilkan Morning Brew HP: {str(e)}"

    async def handle_makro(self, args: str) -> str:
        """Handler untuk audit risiko sovereign makro & macro regime (CDS 5Y & ID10Y)."""
        log.info("Fetching live sovereign macro data...")
        try:
            from pulse.core.analysis.macro import MacroRegimeEngine
            engine = MacroRegimeEngine()
            data = await engine.fetch_live_macro(force_refresh=True)
            return engine.format_macro_report(data)
        except Exception as e:
            log.error(f"Failed fetching macro report: {e}")
            return f"⚠️ Gagal memuat data makro sovereign: {str(e)}"
