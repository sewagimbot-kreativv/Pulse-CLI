"""Flow, Bandarmology, and Dow Theory command handlers (/bandar, /broker, /dow)."""

from pulse.cli.commands.base import BaseCommandHandler
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class FlowCommandHandler(BaseCommandHandler):
    """Handles Broker Flow, Bandarmology Engine, and Dow Theory Market Phase screening."""

    async def handle_broker(self, args: str) -> str:
        """Broker flow command handler."""
        if not args:
            return "Please specify a ticker. Usage: /broker BBCA"

        ticker = args.strip().upper()

        from pulse.core.analysis.broker_flow import BrokerFlowAnalyzer

        analyzer = BrokerFlowAnalyzer()

        if not analyzer.client.is_authenticated:
            return "Not authenticated with Stockbit. Run /auth first."

        result = await analyzer.analyze(ticker)

        if not result:
            return f"Could not fetch broker data for {ticker}"

        return analyzer.format_summary_table(result)

    async def handle_bandar(self, args: str) -> str:
        """Bandarmology analysis command handler."""
        if not args:
            return """BANDARMOLOGY - Advanced Broker Flow Analysis

Usage:
  /bandar <TICKER>              - Analyze single stock (default 10 days)
  /bandar <TICKER> <days>       - Analyze with custom period
  /bandar scan [universe]       - Scan for markup-ready candidates

Period Options:
  /bandar BBCA                  - Last 10 trading days
  /bandar BBCA 5                - Last 5 trading days
  /bandar BBCA 20               - Last 20 trading days (1 month)

Scan Options:
  /bandar scan                  - Scan LQ45 (default)
  /bandar scan lq45             - Scan LQ45 (45 stocks)
  /bandar scan idx80            - Scan IDX80 (80 stocks)
  /bandar scan popular          - Scan popular stocks
  /bandar scan whale [universe] - 🐋 Scan saham dengan akumulasi Mega Whale aktif

Options:
  --detailed                    - Show daily timeline

Examples:
  /bandar BBCA                  - Analyze BBCA (10 days)
  /bandar BBRI 20               - Analyze BBRI (20 days / ~1 month)
  /bandar ANTM --detailed       - Detailed with daily breakdown
  /bandar scan lq45             - Scan LQ45 for markup candidates
  /bandar scan whale lq45       - Scan LQ45 for active Whale Accumulation

Analysis Includes:
  - Whale Detector (Persona, Inflow Share, Absorption Ratio)
  - Short-Trading Trap Risk (XC - Ajaib & MG - Semesta Indovest)
  - Inter-Whale Symmetric Crossing (Pindah Kantong / Wash Trade)
  - Flow Momentum Score (0-100)
  - Markup Readiness Score (0-100)
  - Accumulation Phase Detection
  - Smart Money vs Retail Flow
  - Broker Composition by Profile
  - Pattern Detection (Crossing, Dominasi, Retail Trap, etc.)
  - Top Broker Consistency Tracking
  - Daily Timeline (with --detailed)

Broker Profiles:
  - Smart Money Foreign: AK, BK, MS, GR, LG, KZ, CS, DX
  - Bandar/Gorengan: SQ, MG, EP, DR, BZ
  - Retail: XA, AZ, KI, YO, ZP
  - Local Institutional: CC, NI, OD, TP, IF
"""

        from pulse.core.analysis.bandarmology import BandarmologyEngine
        from pulse.core.screener import StockScreener, StockUniverse

        engine = BandarmologyEngine()
        args_lower = args.lower().strip()
        detailed = "--detailed" in args_lower
        args_clean = args_lower.replace("--detailed", "").strip()

        # Check if it's a scan command
        if args_clean.startswith("scan"):
            parts = args_clean.split()
            is_whale_scan = False
            preset = None
            universe = "lq45"

            if len(parts) > 1:
                if parts[1] == "whale":
                    is_whale_scan = True
                    universe = parts[2] if len(parts) > 2 else "lq45"
                elif parts[1] in ("top_flow", "top_accum", "cr3_high", "foreign_shift"):
                    # Preset khusus dari Command Palette (bukan universe).
                    preset = parts[1]
                    universe = parts[2] if len(parts) > 2 else "lq45"
                else:
                    universe = parts[1]

            universe_map = {
                "lq45": StockUniverse.LQ45,
                "idx80": StockUniverse.IDX80,
                "popular": StockUniverse.POPULAR,
            }

            # Preset yang BELUM diimplementasikan -> beri pesan jelas
            # (jangan diam-diam scan LQ45 markup-ready yang membingungkan + lambat).
            unimplemented = {"top_flow", "top_accum", "cr3_high"}
            if preset in unimplemented:
                return (
                    f"⚠️ Preset '{preset}' belum tersedia.\n\n"
                    "Preset yang saat ini didukung:\n"
                    "  /bandar scan foreign_shift   - Deteksi turnaround aliran dana asing\n"
                    "  /bandar scan whale [universe] - Akumulasi Mega Whale\n"
                    "  /bandar scan lq45|idx80|popular - Kandidat markup-ready\n"
                )

            universe_type = universe_map.get(universe, StockUniverse.LQ45)
            screener = StockScreener(universe_type=universe_type)
            tickers = screener.universe
            universe_name = universe.upper()

            from pulse.core.data.stockbit import StockbitClient
            sb_client = StockbitClient()
            sb_client._load_token()
            token_status = sb_client.get_token_status()
            StockbitClient._last_status_code = 200

            # Batas waktu keras: cegah loader web menggantung tanpa akhir saat
            # Stockbit lambat / token stale ("Mengolah kalkulasi batch bursa...").
            SCAN_TIMEOUT_S = 90
            timed_out = False

            try:
                if preset == "foreign_shift":
                    results = await asyncio.wait_for(
                        engine.scan_foreign_shift(tickers, days=10),
                        timeout=SCAN_TIMEOUT_S,
                    )
                    scan_title = f"🔄 Foreign Shift Scan: {universe_name} ({len(results)} found)"
                elif is_whale_scan:
                    results = await asyncio.wait_for(
                        engine.scan_whale_ready(tickers, min_score=60, days=10),
                        timeout=SCAN_TIMEOUT_S,
                    )
                    scan_title = f"🐋 Whale Detector Scan: {universe_name} ({len(results)} found)"
                else:
                    results = await asyncio.wait_for(
                        engine.scan_markup_ready(tickers, min_score=60, days=10),
                        timeout=SCAN_TIMEOUT_S,
                    )
                    scan_title = f"Bandarmology Scan: {universe_name} ({len(results)} found)"
            except asyncio.TimeoutError:
                timed_out = True
                results = []

            token_warning = ""
            if (not token_status.get("has_token", False) or
                not token_status.get("is_valid", False) or
                StockbitClient._last_status_code == 401):
                token_warning = " (Note: Stockbit API token has expired or is invalid. Please update it in Settings.)"

            if timed_out:
                return (
                    f"⏱️ Scan {universe_name} melebihi batas waktu {SCAN_TIMEOUT_S}s — dihentikan.\n"
                    "Penyebab umum: token Stockbit lambat/expired, atau koneksi lambat.\n"
                    "Coba: perbarui token Stockbit di Settings, atau pindai universe lebih kecil "
                    "(lq45)." + token_warning
                )

            if not results:
                if preset == "foreign_shift":
                    target_desc = "foreign-shift (net inflow asing)"
                elif is_whale_scan:
                    target_desc = "whale-accumulated"
                else:
                    target_desc = "markup-ready"
                return f"No {target_desc} stocks found in {universe_name}.{token_warning}"

            if preset == "foreign_shift":
                return engine.format_foreign_shift_results(results, title=scan_title)

            return engine.format_scan_results(results, title=scan_title)

        # Single stock analysis
        parts = args_clean.split()
        ticker = parts[0].upper()

        days = 10
        if len(parts) > 1:
            try:
                days = int(parts[1])
                days = min(max(days, 3), 60)
            except ValueError:
                pass

        from pulse.core.data.stockbit import StockbitClient
        StockbitClient._last_status_code = 200

        result = await engine.analyze(ticker, days=days)

        if not result:
            from pulse.core.data.stockbit import StockbitClient
            sb_client = StockbitClient()
            sb_client._load_token()
            token_status = sb_client.get_token_status()
            token_warning = ""
            if (not token_status.get("has_token", False) or 
                not token_status.get("is_valid", False) or 
                StockbitClient._last_status_code == 401):
                token_warning = "\n(Note: Stockbit API token has expired or is invalid. Please update it in Settings.)"
            return f"Could not analyze {ticker}. Make sure the ticker is valid and you have a valid Stockbit token.{token_warning}"

        return engine.format_report(result, detailed=detailed)

    async def handle_dow(self, args: str) -> str:
        """Dow Theory 4-phase screener & single stock analysis command handler."""
        if not args:
            return """DOW THEORY 4-PHASE SCREENER & FLOW ANALYZER

Usage:
  /dow <TICKER>                 - Analisis fase Dow saham tunggal
  /dow value                    - 🔥 Real-Time Momentum & Swing Screener (Dual-Mode, SMC Reversal, Val ≥ 10B)
  /dow copy <TICKER/NO>         - 📋 Salin kartu analisis saham ke clipboard macOS (pbcopy)
  /dow scan [universe]          - Scan 4 fase Dow di universe (LQ45/IDX80/Popular/All)
  /dow scan value               - Scan anomali volume spike vs rata-rata 20 hari
  /dow akumulasi [universe]     - Filter hanya saham Fase 1 (Akumulasi / Stealth Inflow)
  /dow markup [universe]        - Filter hanya saham Fase 2 (Markup / Public Participation)
  /dow distribusi [universe]    - Filter hanya saham Fase 3 (Distribusi / Smart Money Out)
  /dow markdown [universe]      - Filter hanya saham Fase 4 (Markdown / Panic Selling)

Universe Options:
  /dow scan                     - Scan LQ45 (default, 45 saham)
  /dow scan idx80               - Scan IDX80 (80 saham)
  /dow scan popular             - Scan saham populer
  /dow scan all                 - Scan seluruh IHSG (lambat)

Examples:
  /dow value                    - Scan real-time momentum, SMC sweep & breakout bursa saat ini
  /dow copy DEWA                - Salin cepat hasil analisa DEWA ke clipboard Mac
  /dow BBCA                     - Analisis fase Dow BBCA lengkap
  /dow scan lq45                - Scan pemetaan 4 fase seluruh LQ45
  /dow markup lq45              - Cari saham siap / sedang markup di LQ45

4 Fase Dow Theory:
  🟡 Fase 1 · Accumulation      : Sideways, CMF stealth positif, Smart Money Net Buy, Retail Net Sell
  🟢 Fase 2 · Markup            : Breakout, CMF massive positif, momentum kuat, trend bullish
  🔴 Fase 3 · Distribution      : Harga tinggi/sideways, CMF negatif, Smart Money mulai keluar
  ⚫ Fase 4 · Markdown          : Breakdown, CMF outflow berat, panic selling, trend bearish
"""

        parts = args.strip().split()
        first_arg = parts[0].lower()

        # Real-Time Value & SMC Screener (/dow value)
        if first_arg in ["value", "val"]:
            from pulse.core.analysis.dow.value_screener import DowValueScreener
            screener = DowValueScreener()
            return await screener.run()

        # Shortcut Copy (/dow copy <TICKER> or /dow copy <INDEX>)
        if first_arg == "copy":
            from pulse.core.analysis.dow.value_screener import DowValueScreener
            target = parts[1] if len(parts) > 1 else ""
            if not target:
                return "Format: /dow copy <TICKER> atau /dow copy <NOMOR>\nContoh: /dow copy DEWA atau /dow copy 1"
            _, msg = await DowValueScreener.copy_stock_to_clipboard(target)
            return msg

        from pulse.core.analysis.dow_screener import DowPhaseScreener, DowPhase
        screener = DowPhaseScreener(days=10)

        # Phase-specific filter
        phase_keywords = {
            "akumulasi": DowPhase.ACCUMULATION,
            "acc": DowPhase.ACCUMULATION,
            "accumulation": DowPhase.ACCUMULATION,
            "markup": DowPhase.MARKUP,
            "distribusi": DowPhase.DISTRIBUTION,
            "dist": DowPhase.DISTRIBUTION,
            "distribution": DowPhase.DISTRIBUTION,
            "markdown": DowPhase.MARKDOWN,
            "panic": DowPhase.MARKDOWN,
        }

        if first_arg in phase_keywords:
            target_phase = phase_keywords[first_arg]
            target_universe = " ".join(parts[1:]) if len(parts) > 1 else "gems"
            results = await screener.scan_phase(universe=target_universe, phase=target_phase, max_results=10)
            return screener.format_phase_scan(results, target_phase)

        # Full 4-phase scan
        if first_arg == "scan":
            target_universe = " ".join(parts[1:]) if len(parts) > 1 else "gems"
            report = await screener.scan(universe=target_universe, max_per_phase=5)
            return screener.format_report(report)

        # Custom multi-ticker list directly
        if "," in args or len(parts) > 1:
            report = await screener.scan(universe=args, max_per_phase=10)
            return screener.format_report(report)

        # Single ticker analysis
        ticker = first_arg.upper()
        result = await screener.analyze_ticker(ticker)
        if not result:
            return f"Tidak dapat menganalisis fase Dow untuk {ticker}. Pastikan kode saham valid."

        # Generate Kesimpulan Investasi Manajer Investasi (CIO View, Suhu 0.75)
        try:
            from pulse.ai.cio import generate_cio_investment_verdict
            cio_ctx = {
                "price": result.price,
                "dow_phase": result.phase.value if hasattr(result.phase, "value") else str(result.phase),
                "dow_grade": result.grade.value if hasattr(result.grade, "value") else str(result.grade),
                "trend": result.trend,
                "rsi": result.rsi,
                "macd": "Bullish" if result.macd_bullish else "Bearish",
                "cmf_20": result.cmf_20,
                "bandar_avg": result.bandar_avg,
                "cr3": result.cr3,
                "smart_money_net": result.smart_money_net,
                "foreign_net": result.foreign_net,
                "kalman_fair_value": getattr(result, "kalman_est", 0.0),
                "kalman_stretch_pct": getattr(result, "kalman_stretch_pct", 0.0),
                "kalman_regime": getattr(result, "kalman_regime", "HEALTHY_CORRIDOR"),
                "churning_warning": getattr(result, "churning_warning", False),
                "is_veto": not getattr(result, "kalman_release", False) and result.phase in (DowPhase.DISTRIBUTION, DowPhase.MARKDOWN),
            }
            result.ai_cio_summary = await generate_cio_investment_verdict(ticker, cio_ctx, getattr(self, "app", None))
        except Exception as e:
            log.warning(f"Error generating CIO verdict for /dow {ticker}: {e}")

        return screener.format_single(result)

    async def handle_fast_radar(self, args: str) -> str:
        """One-click high-velocity radar for scalping and 1-day swing (< 2.5s)."""
        import importlib
        import pulse.core.analysis.dow.value_screener
        importlib.reload(pulse.core.analysis.dow.value_screener)
        from pulse.core.analysis.dow.value_screener import DowValueScreener
        screener = DowValueScreener()
        return await screener.run()
