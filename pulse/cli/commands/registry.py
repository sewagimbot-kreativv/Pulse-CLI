"""Command registry and handler."""

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pulse.cli.app import PulseApp

from pulse.utils.logger import get_logger

log = get_logger(__name__)


class Command:
    """Represents a slash command."""

    def __init__(
        self,
        name: str,
        handler: Callable,
        description: str = "",
        usage: str = "",
        aliases: list[str] | None = None,
    ):
        self.name = name
        self.handler = handler
        self.description = description
        self.usage = usage or f"/{name}"
        self.aliases = aliases or []


class CommandRegistry:
    """Registry for slash commands."""

    def __init__(self, app: "PulseApp"):
        self.app = app
        self._commands: dict[str, Command] = {}
        self._register_builtin_commands()

    def register(
        self,
        name: str,
        handler: Callable,
        description: str = "",
        usage: str = "",
        aliases: list[str] | None = None,
    ) -> None:
        """Register a command."""
        cmd = Command(name, handler, description, usage, aliases)
        self._commands[name.lower()] = cmd

        for alias in aliases or []:
            self._commands[alias.lower()] = cmd

    def get(self, name: str) -> Command | None:
        """Get a command by name."""
        return self._commands.get(name.lower())

    def list_commands(self) -> list[Command]:
        """List all unique commands (excluding aliases)."""
        seen = set()
        commands = []

        for cmd in self._commands.values():
            if cmd.name not in seen:
                seen.add(cmd.name)
                commands.append(cmd)

        return sorted(commands, key=lambda c: c.name)

    async def execute(self, command_str: str) -> str | None:
        """Execute a command string."""
        parts = command_str.strip().split(maxsplit=1)
        cmd_name = parts[0].lstrip("/").lower()
        args = parts[1] if len(parts) > 1 else ""

        cmd = self.get(cmd_name)

        if not cmd:
            return f"Unknown command: /{cmd_name}. Type /help for available commands."

        try:
            result = await cmd.handler(args)
            return result
        except Exception as e:
            log.error(f"Command {cmd_name} failed: {e}")
            raise

    def _register_builtin_commands(self) -> None:
        """Register built-in commands."""

        self.register(
            "help",
            self._cmd_help,
            "Show available commands",
            "/help [command]",
            aliases=["h", "?"],
        )

        self.register(
            "models",
            self._cmd_models,
            "List or switch AI models",
            "/models [model_id]",
            aliases=["model", "m"],
        )

        self.register(
            "analyze",
            self._cmd_analyze,
            "Analyze a stock",
            "/analyze <TICKER>",
            aliases=["a", "stock"],
        )

        self.register(
            "broker",
            self._cmd_broker,
            "View broker flow analysis",
            "/broker <TICKER>",
            aliases=["b", "flow"],
        )

        self.register(
            "technical",
            self._cmd_technical,
            "Technical analysis",
            "/technical <TICKER>",
            aliases=["ta", "tech"],
        )

        self.register(
            "fundamental",
            self._cmd_fundamental,
            "Fundamental analysis",
            "/fundamental <TICKER>",
            aliases=["fa", "fund"],
        )

        self.register(
            "screen",
            self._cmd_screen,
            "Screen stocks",
            "/screen <criteria>",
            aliases=["s", "filter"],
        )

        self.register(
            "sector",
            self._cmd_sector,
            "Sector analysis",
            "/sector <SECTOR>",
            aliases=["sec"],
        )

        self.register(
            "compare",
            self._cmd_compare,
            "Compare stocks",
            "/compare <TICKER1> <TICKER2>",
            aliases=["cmp", "vs"],
        )

        self.register(
            "chart",
            self._cmd_chart,
            "Show price chart",
            "/chart <TICKER> [period]",
            aliases=["c", "grafik"],
        )

        self.register(
            "forecast",
            self._cmd_forecast,
            "Price forecast",
            "/forecast <TICKER> [days]",
            aliases=["fc", "prediksi"],
        )

        self.register(
            "clear",
            self._cmd_clear,
            "Clear chat history",
            "/clear",
            aliases=["cls"],
        )

        self.register(
            "auth",
            self._cmd_auth,
            "Authenticate with Stockbit",
            "/auth",
            aliases=["login"],
        )

        self.register(
            "ihsg",
            self._cmd_ihsg,
            "Show IHSG/index status",
            "/ihsg [index]",
            aliases=["index", "market"],
        )

        self.register(
            "plan",
            self._cmd_plan,
            "Generate trading plan with TP/SL/RR",
            "/plan <TICKER> [account_size]",
            aliases=["tp", "sl", "tradingplan"],
        )

        self.register(
            "fios",
            self._cmd_sapta,
            "FIOS PRE-MARKUP detection engine",
            "/fios <TICKER> | /fios scan [universe]",
            aliases=["premarkup", "markup", "sapta"],
        )

        self.register(
            "bandar",
            self._cmd_bandar,
            "Bandarmology analysis (multi-day broker flow)",
            "/bandar <TICKER> [days] | /bandar scan [universe]",
            aliases=["bandarmology", "bm"],
        )

        self.register(
            "overview",
            self._cmd_overview,
            "Daily morning market overview (IHSG, global indices, commodities, and geopolitics)",
            "/overview",
            aliases=["pagi", "morning", "overview_pagi"],
        )

    async def _cmd_help(self, args: str) -> str:
        """Help command handler."""
        if args:
            cmd = self.get(args.strip())
            if cmd:
                aliases_str = ", ".join(f"/{a}" for a in cmd.aliases) if cmd.aliases else "None"
                return f"""/{cmd.name}

Description: {cmd.description}
Usage: {cmd.usage}
Aliases: {aliases_str}
"""
            else:
                return f"Unknown command: /{args}"

        lines = ["Available Commands\n"]

        for cmd in self.list_commands():
            aliases = f" ({', '.join(cmd.aliases)})" if cmd.aliases else ""
            lines.append(f"  /{cmd.name}{aliases} - {cmd.description}")

        lines.append("\nType /help <command> for detailed help.")

        return "\n".join(lines)

    async def _cmd_models(self, args: str) -> str | None:
        """Models command handler."""
        if args:
            model_id = args.strip()
            self.app.ai_client.set_model(model_id)

            model_info = self.app.ai_client.get_current_model()
            return f"Switched to model: {model_info['name']}"

        # No args - show modal
        self.app.show_models_modal()
        return None  # Don't output anything to chat

    async def _cmd_analyze(self, args: str) -> str:
        """Analyze command handler."""
        if not args:
            return "Please specify a ticker. Usage: /analyze BBCA"

        ticker = args.strip().upper()

        from pulse.core.analysis.broker_flow import BrokerFlowAnalyzer
        from pulse.core.analysis.technical import TechnicalAnalyzer
        from pulse.core.data.yfinance import YFinanceFetcher

        fetcher = YFinanceFetcher()
        stock = await fetcher.fetch_stock(ticker)

        if not stock:
            return f"Could not fetch data for {ticker}"

        tech_analyzer = TechnicalAnalyzer()
        technical = await tech_analyzer.analyze(ticker)

        try:
            broker_analyzer = BrokerFlowAnalyzer()
            broker = await broker_analyzer.analyze(ticker)
        except Exception as e:
            log.warning(f"Broker analysis failed for {ticker}: {e}")
            broker = None

        data = {
            "stock": {
                "ticker": stock.ticker,
                "name": stock.name,
                "price": stock.current_price,
                "change": stock.change,
                "change_percent": stock.change_percent,
                "volume": stock.volume,
                "market_cap": stock.market_cap,
            },
            "technical": technical.to_summary() if technical else None,
            "broker": broker if broker else None,
        }

        response = await self.app.ai_client.analyze_stock(ticker, data)

        return response

    async def _cmd_broker(self, args: str) -> str:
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

    async def _cmd_technical(self, args: str) -> str:
        """Technical analysis command handler."""
        if not args:
            return "Please specify a ticker. Usage: /technical BBCA"

        ticker = args.strip().upper()

        from pulse.core.analysis.technical import TechnicalAnalyzer

        analyzer = TechnicalAnalyzer()
        indicators = await analyzer.analyze(ticker)

        if not indicators:
            return f"Could not analyze {ticker}"

        summary = analyzer.get_indicator_summary(indicators)

        lines = [f"Technical Analysis: {ticker}\n"]

        for item in summary:
            status = f" ({item['status']})" if item.get("status") else ""
            lines.append(f"  {item['name']}: {item['value']}{status}")

        return "\n".join(lines)

    async def _cmd_fundamental(self, args: str) -> str:
        """Fundamental analysis command handler."""
        if not args:
            return "Please specify a ticker. Usage: /fundamental BBCA"

        ticker = args.strip().upper()

        from pulse.core.analysis.fundamental import FundamentalAnalyzer

        analyzer = FundamentalAnalyzer()
        data = await analyzer.analyze(ticker)

        if not data:
            return f"Could not fetch fundamental data for {ticker}"

        summary = analyzer.get_summary(data)
        score_data = analyzer.score_valuation(data)

        lines = [f"Fundamental Analysis: {ticker}\n"]
        lines.append(f"Valuation Score: {score_data['score']}/100\n")

        current_category = ""
        for item in summary:
            if item["category"] != current_category:
                current_category = item["category"]
                lines.append(f"\n{current_category}")

            status = f" ({item['status']})" if item.get("status") else ""
            lines.append(f"  {item['name']}: {item['value']}{status}")

        return "\n".join(lines)

    async def _cmd_screen(self, args: str) -> str:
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

        # Parse universe option
        universe_type = None
        criteria_str = args

        if "--universe=" in args.lower():
            import re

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

        # Check if it's a preset
        preset_names = [p.value for p in ScreenPreset]
        if args_lower in preset_names:
            results = await screener.screen_preset(ScreenPreset(args_lower))
            title = f"Screening: {args_lower.upper()} ({len(screener.universe)} stocks)"
        else:
            # Use flexible criteria
            results = await screener.screen_criteria(criteria_str)
            title = f"Screening: {criteria_str} ({len(screener.universe)} stocks)"

        if not results:
            return f"No stocks found matching: {criteria_str}"

        return screener.format_results(results, title=title, show_details=True)

    async def _cmd_sector(self, args: str) -> str:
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

    async def _cmd_compare(self, args: str) -> str:
        """Compare stocks command handler."""
        if not args:
            return "Please specify tickers. Usage: /compare BBCA BBRI"

        tickers = args.strip().upper().split()

        if len(tickers) < 2:
            return "Please specify at least 2 tickers to compare."

        from pulse.core.data.yfinance import YFinanceFetcher

        fetcher = YFinanceFetcher()
        results = []

        for ticker in tickers[:4]:  # Max 4 tickers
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

    async def _cmd_chart(self, args: str) -> str:
        """Chart command handler - generate and save price chart as PNG."""
        if not args:
            return "Please specify a ticker. Usage: /chart BBCA [1mo|3mo|6mo|1y]"

        parts = args.strip().upper().split()
        ticker = parts[0]
        period = parts[1].lower() if len(parts) > 1 else "3mo"

        # Validate period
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

        # Generate PNG chart
        generator = ChartGenerator()
        filepath = generator.price_chart(ticker, dates, prices, volumes, period)

        if not filepath:
            return f"Failed to generate chart for {ticker}"

        # Get current price info
        current = prices[-1]
        prev = prices[-2] if len(prices) > 1 else current
        change = current - prev
        change_pct = (change / prev * 100) if prev else 0

        interactive_url = f"http://localhost:8318/?ticker={ticker}&period={period}"
        return f"""{ticker}: Rp {current:,.0f} ({change:+,.0f}, {change_pct:+.2f}%)

Chart saved: {filepath}
Interactive Chart: {interactive_url}"""

    async def _cmd_forecast(self, args: str) -> str:
        """Forecast command handler - predict future prices and save chart as PNG."""
        if not args:
            return "Please specify a ticker. Usage: /forecast BBCA [7|14|30]"

        parts = args.strip().upper().split()
        ticker = parts[0]

        # Parse days
        days = 7
        if len(parts) > 1:
            try:
                days = int(parts[1])
                days = min(max(days, 1), 30)  # Clamp between 1-30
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

        # Generate PNG chart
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

        # Format summary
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

    async def _cmd_clear(self, args: str) -> str | None:
        """Clear chat history."""
        self.app.action_clear()
        return None

    async def _cmd_auth(self, args: str) -> str:
        """Authenticate with Stockbit."""
        from pulse.core.data.stockbit import StockbitClient

        client = StockbitClient()
        args_lower = args.strip().lower() if args else ""

        # Check subcommands
        if args_lower.startswith("set-token") or args_lower.startswith("token"):
            # Extract token from args
            parts = args.strip().split(maxsplit=1)
            if len(parts) < 2:
                return """Set Stockbit Token

Usage: /auth set-token <JWT_TOKEN>

How to get token:
1. Open https://stockbit.com in Chrome and login
2. Open DevTools (F12 or Cmd+Option+I)
3. Go to Network tab
4. Click any stock (e.g., BBCA)
5. Find request to exodus.stockbit.com
6. Copy the Authorization header value (without 'Bearer ')

Example:
/auth set-token eyJhbGciOiJSUzI1NiIs...

Note: Token is valid for ~24 hours. Update when expired."""

            token = parts[1].strip()
            # Remove "Bearer " prefix if present
            if token.lower().startswith("bearer "):
                token = token[7:]

            success = client.set_token(token, save=True)
            if success:
                status = client.get_token_status()
                hours = status.get("hours_remaining", 0)
                return f"""✅ Token saved successfully!

Token valid for: {hours:.1f} hours
Saved to: {client.secrets_file}

You can now use /broker command."""
            else:
                return "❌ Invalid token. Make sure you copied the full JWT token."

        if args_lower == "status":
            status = client.get_token_status()
            if not status["has_token"]:
                return """❌ No Stockbit token found.

Set token with: /auth set-token <JWT_TOKEN>
Or set STOCKBIT_TOKEN environment variable."""

            expires = (
                status["expires_at"].strftime("%Y-%m-%d %H:%M")
                if status["expires_at"]
                else "Unknown"
            )
            hours = status["hours_remaining"]
            valid_str = "✅ Valid" if status["is_valid"] else "❌ Expired"

            return f"""Stockbit Auth Status

Status: {valid_str}
Source: {status["source"]}
Expires: {expires}
Hours remaining: {hours:.1f if hours else 0}"""

        # Default - show auth info
        if client.is_authenticated:
            status = client.get_token_status()
            hours = status.get("hours_remaining", 0)
            if status["is_valid"]:
                return f"""✅ Authenticated with Stockbit

Token source: {status["source"]}
Valid for: {hours:.1f} hours

Commands:
  /auth status     - Check token status
  /auth set-token  - Set new token"""
            else:
                return f"""⚠️ Stockbit token expired!

Please update your token:
  /auth set-token <NEW_TOKEN>

How to get token:
1. Login to stockbit.com in browser
2. Open DevTools > Network tab
3. Copy Authorization header from any exodus.stockbit.com request"""

        return """Stockbit Authentication

You need a Stockbit token to use broker flow features.

Commands:
  /auth set-token <TOKEN>  - Set token manually (recommended)
  /auth status             - Check token status

How to get token:
1. Open https://stockbit.com in Chrome and login
2. Open DevTools (F12 or Cmd+Option+I)
3. Go to Network tab
4. Click any stock page
5. Find request to exodus.stockbit.com
6. Copy the Authorization header (after 'Bearer ')

Alternative: Set STOCKBIT_TOKEN environment variable in .env file.

Note: Token is valid for ~24 hours."""

    async def _cmd_ihsg(self, args: str) -> str:
        """Show IHSG or other index status."""
        # Determine which index to show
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

        # Format response
        change_sign = "+" if index_data.change >= 0 else ""

        result = f"""{index_data.name} ({index_name})

Value: {index_data.current_price:,.2f}
Change: {change_sign}{index_data.change:,.2f} ({change_sign}{index_data.change_percent:.2f}%)
Range: {index_data.day_low:,.2f} - {index_data.day_high:,.2f}
52W Range: {index_data.week_52_low:,.2f} - {index_data.week_52_high:,.2f}"""

        if chart_path:
            result += f"\n\nChart saved: {chart_path}"

        return result

    async def _cmd_plan(self, args: str) -> str:
        """Trading plan command handler."""
        if not args:
            return """Trading Plan - Generate TP/SL/RR analysis

Usage: /plan <TICKER> [account_size]

Examples:
  /plan BBCA              - Trading plan with default account size
  /plan BBRI 50000000     - Trading plan with Rp 50 juta account

Output includes:
  - Entry price (current market)
  - Take Profit levels (TP1, TP2, TP3)
  - Stop Loss with method used
  - Risk/Reward ratio analysis
  - Position sizing suggestion
  - Execution strategy"""

        parts = args.strip().split()
        ticker = parts[0].upper()

        # Parse optional account size
        account_size = None
        if len(parts) > 1:
            try:
                account_size = float(parts[1].replace(",", "").replace(".", ""))
            except ValueError:
                return f"Invalid account size: {parts[1]}"

        from pulse.core.trading_plan import TradingPlanGenerator

        generator = TradingPlanGenerator()
        plan = await generator.generate(ticker)

        if not plan:
            return f"Could not generate trading plan for {ticker}. Make sure the ticker is valid."

        # Format with optional account size
        return generator.format_plan(plan, account_size=account_size)

    async def _cmd_sapta(self, args: str) -> str:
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

Natural Language (via chat):
  "carikan saham pre-markup"   - Scan LQ45
  "carikan saham pre-markup semua" - Scan all 955 stocks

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

        from pulse.core.sapta import SaptaEngine, SaptaStatus
        from pulse.core.screener import StockScreener, StockUniverse

        engine = SaptaEngine()
        args_lower = args.lower().strip()
        detailed = "--detailed" in args_lower
        args_clean = args_lower.replace("--detailed", "").strip()

        # Check if it's a scan command
        if args_clean.startswith("scan"):
            parts = args_clean.split()
            universe = parts[1] if len(parts) > 1 else "lq45"

            # Check for "all" universe - scan all stocks from tickers.json
            if universe in ["all", "semua", "955"]:
                try:
                    from pulse.core.sapta.ml.data_loader import SaptaDataLoader

                    loader = SaptaDataLoader()
                    tickers = loader.get_all_tickers()
                    universe_name = f"ALL ({len(tickers)} stocks)"
                    min_status = SaptaStatus.SIAP  # Higher threshold for large scan
                except Exception as e:
                    return f"Could not load tickers: {e}"
            else:
                # Select universe using screener's universe logic
                universe_map = {
                    "lq45": StockUniverse.LQ45,
                    "idx80": StockUniverse.IDX80,
                    "popular": StockUniverse.POPULAR,
                }
                universe_type = universe_map.get(universe, StockUniverse.LQ45)
                screener = StockScreener(universe_type=universe_type)
                tickers = screener.universe
                universe_name = universe.upper()
                min_status = SaptaStatus.WATCHLIST

            # Scan
            results = await engine.scan(tickers, min_status=min_status)

            if not results:
                return f"No stocks found in {universe_name} matching FIOS criteria."

            return engine.format_scan_results(
                results, title=f"FIOS Scan: {universe_name} ({len(results)} found)"
            )

        # Single stock analysis
        ticker = args_clean.split()[0].upper()

        result = await engine.analyze(ticker)

        if not result:
            return f"Could not analyze {ticker}. Make sure the ticker is valid."

        return engine.format_result(result, detailed=detailed)

    async def _cmd_bandar(self, args: str) -> str:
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

Options:
  --detailed                    - Show daily timeline

Examples:
  /bandar BBCA                  - Analyze BBCA (10 days)
  /bandar BBRI 20               - Analyze BBRI (20 days / ~1 month)
  /bandar ANTM --detailed       - Detailed with daily breakdown
  /bandar scan lq45             - Scan LQ45 for markup candidates

Analysis Includes:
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
            universe = parts[1] if len(parts) > 1 else "lq45"

            # Select universe
            universe_map = {
                "lq45": StockUniverse.LQ45,
                "idx80": StockUniverse.IDX80,
                "popular": StockUniverse.POPULAR,
            }
            universe_type = universe_map.get(universe, StockUniverse.LQ45)
            screener = StockScreener(universe_type=universe_type)
            tickers = screener.universe
            universe_name = universe.upper()

            # Scan for markup-ready candidates
            from pulse.core.data.stockbit import StockbitClient
            sb_client = StockbitClient()
            sb_client._load_token()
            token_status = sb_client.get_token_status()
            
            # Reset status code before scanning
            StockbitClient._last_status_code = 200

            results = await engine.scan_markup_ready(tickers, min_score=60, days=10)

            token_warning = ""
            if (not token_status.get("has_token", False) or 
                not token_status.get("is_valid", False) or 
                StockbitClient._last_status_code == 401):
                token_warning = " (Note: Stockbit API token has expired or is invalid. Please update it in Settings.)"

            if not results:
                return f"No markup-ready stocks found in {universe_name}.{token_warning}"

            return engine.format_scan_results(
                results, title=f"Bandarmology Scan: {universe_name} ({len(results)} found)"
            )

        # Single stock analysis
        parts = args_clean.split()
        ticker = parts[0].upper()

        # Parse optional days parameter
        days = 10  # Default
        if len(parts) > 1:
            try:
                days = int(parts[1])
                days = min(max(days, 3), 60)  # Clamp between 3-60 days
            except ValueError:
                pass  # Keep default

        # Reset status code before analysis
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

    async def _cmd_overview(self, args: str) -> str:
        """Daily morning market overview — FIOS Morning Brew v2.

        Fetches real-time market data + SMA 20/50/200 + RSI from yfinance,
        then uses morningbrew_guide.md as the authoritative voice/
        decision-rules reference to build a structured AI-generated brief.

        Output skeleton (strict):
          ☕ 01 — The Taste    (Trend + Momentum + RSI + 1-line kopi)
          ☕ 02 — The Cup      (R/S/Pivot IHSG + global snapshot table)
          ☕ 03 — The Roast    (SMA 20/50/200 real data)
          ☕ Today's Special Beans  (multi-factor filter Section 10)
          ☕ Barista's Call    (one-liner + tagline)
        """
        log.info("Generating FIOS Morning Brew...")

        from datetime import datetime
        from pathlib import Path
        from pulse.core.data.yfinance import YFinanceFetcher

        fetcher = YFinanceFetcher()
        today_str = datetime.now().strftime("%-d %B %Y")

        # ── 1. Indices & FX ─────────────────────────────────────────────
        indices = {
            "IHSG":      "^JKSE",
            "Dow Jones": "^DJI",
            "S&P 500":   "^GSPC",
            "Nasdaq":    "^IXIC",
            "USD/IDR":   "USDIDR=X",
        }

        # ── 2. Commodities ───────────────────────────────────────────────
        commodities = {
            "Emas (Gold)":        "GC=F",
            "Minyak Nymex Crude": "CL=F",
            "Minyak Brent":       "BZ=F",
            "Tembaga (Copper)":   "HG=F",
            "Timah (Tin)":        "TIN.L",
            "Platinum":           "PL=F",
        }

        fetched_data: dict = {}
        ihsg_price   = 0.0
        ihsg_change  = 0.0
        ihsg_chg_pct = 0.0
        ihsg_high    = 0.0
        ihsg_low     = 0.0
        ihsg_close   = 0.0

        # Fetch indices
        for name, ticker in indices.items():
            try:
                sd = await fetcher.fetch_stock(ticker, period="5d")
                if sd:
                    fetched_data[name] = {
                        "price":          sd.current_price,
                        "change":         sd.change,
                        "change_percent": sd.change_percent,
                    }
                    if name == "IHSG":
                        ihsg_price   = sd.current_price
                        ihsg_change  = sd.change
                        ihsg_chg_pct = sd.change_percent
                        ihsg_close   = sd.current_price
                        ihsg_high    = sd.day_high
                        ihsg_low     = sd.day_low
            except Exception as e:
                log.warning(f"Failed to fetch {name}: {e}")

        # Fetch commodities
        for name, ticker in commodities.items():
            try:
                sd = await fetcher.fetch_stock(ticker, period="5d")
                if sd:
                    fetched_data[name] = {
                        "price":          sd.current_price,
                        "change":         sd.change,
                        "change_percent": sd.change_percent,
                    }
            except Exception as e:
                log.warning(f"Failed to fetch {name}: {e}")

        # ── 3. Market snapshot string ────────────────────────────────────
        snap_lines: list[str] = []
        for name, val in fetched_data.items():
            sign = "+" if val["change"] >= 0 else ""
            snap_lines.append(
                f"- {name}: {val['price']:,.2f} "
                f"({sign}{val['change']:,.2f} / {sign}{val['change_percent']:.2f}%)"
            )
        market_snapshot = "\n".join(snap_lines)

        # ── 4. Pivot Points IHSG ─────────────────────────────────────────
        r1 = r2 = s1 = s2 = pivot = 0.0
        pivot_str = ""
        if ihsg_high > 0 and ihsg_low > 0 and ihsg_close > 0:
            pivot = (ihsg_high + ihsg_low + ihsg_close) / 3
            r1 = 2 * pivot - ihsg_low
            s1 = 2 * pivot - ihsg_high
            r2 = pivot + (ihsg_high - ihsg_low)
            s2 = pivot - (ihsg_high - ihsg_low)
            pivot_str = (
                f"Pivot (P): {pivot:,.2f} | "
                f"R1: {r1:,.2f} | R2: {r2:,.2f} | "
                f"S1: {s1:,.2f} | S2: {s2:,.2f}"
            )

        # ── 5. SMA 20/50/200 & RSI-14 from yfinance history ─────────────
        sma_str      = "SMA data tidak tersedia."
        ihsg_rsi_val = "N/A"
        try:
            hist = await fetcher.fetch_history("^JKSE", period="1y")
            if hist is not None and not hist.empty and len(hist) >= 20:
                close = hist["close"]

                sma20  = close.rolling(20).mean().iloc[-1]
                sma50  = close.rolling(50).mean().iloc[-1]  if len(hist) >= 50  else None
                sma200 = close.rolling(200).mean().iloc[-1] if len(hist) >= 200 else None

                # RSI-14 (manual, no external ta library needed)
                delta = close.diff()
                gain  = delta.clip(lower=0).rolling(14).mean()
                loss  = (-delta.clip(upper=0)).rolling(14).mean()
                rs    = gain / loss.replace(0, float("nan"))
                rsi   = 100 - (100 / (1 + rs))
                ihsg_rsi_val = f"{rsi.iloc[-1]:.2f}" if not rsi.empty else "N/A"

                parts = [f"SMA 20: {sma20:,.2f}"]
                if sma50  is not None: parts.append(f"SMA 50: {sma50:,.2f}")
                if sma200 is not None: parts.append(f"SMA 200: {sma200:,.2f}")
                sma_str = " | ".join(parts)

                log.info(f"IHSG SMA: {sma_str} | RSI-14: {ihsg_rsi_val}")
        except Exception as e:
            log.warning(f"Failed to compute IHSG SMA/RSI: {e}")

        # ── 6. Load Morning Brew style guide from disk ───────────────────
        guide_path = (
            Path(__file__).resolve().parent.parent.parent
            / "ai" / "prompts" / "morningbrew_guide.md"
        )
        brew_guide = ""
        try:
            brew_guide = guide_path.read_text(encoding="utf-8")
            log.info(f"Loaded Morning Brew guide ({len(brew_guide)} chars)")
        except FileNotFoundError:
            log.warning(f"Morning Brew guide not found at {guide_path}")

        # ── 7. System prompt ─────────────────────────────────────────────
        system_prompt = (
            "Anda adalah **FIOS**, analis pasar modal Indonesia dengan gaya bicara "
            "seorang barista yang tenang, observasional, dan berbasis data.\n\n"
            "===== PANDUAN WAJIB: FIOS Morning Brew Style & Decision Rules =====\n"
            + brew_guide +
            "\n===== AKHIR PANDUAN =====\n\n"
            "GOLDEN RULES (tidak boleh dilanggar):\n"
            "- Angka selalu lebih menonjol dari narasi (Rule 01).\n"
            "- Indikator bukan prediksi pasti. Oversold bukan pasti naik. Overbought bukan pasti turun (Rule 02).\n"
            "- Analogi kopi hanya PELENGKAP, bukan pengganti data (Rule 06).\n"
            "- Dilarang gunakan: TO THE MOON, Pasti naik, Gas!, Siap meledak, Cuan besar, Kopinya mengalir naik.\n"
            "- MINIMALKAN TANDA ASTERISK (*). Dilarang membungkus angka, nilai RSI, level Support/Resistance, atau tanggal dengan tanda miring *.\n"
            "- Special Beans HANYA muncul jika lolos SEMUA mandatory filter Section 10. JANGAN dipaksakan.\n\n"
            "OUTPUT FORMAT WAJIB — ikuti PERSIS skeleton ini (Gunakan formatting bersih tanpa tanda * berlebihan):\n\n"
            "---\n"
            "# ☕ FIOS Morning Brew\n\n"
            "### IHSG — Today, [TANGGAL HARI INI]\n\n"
            "**[HARGA IHSG]** · **[±X.XX%]**\n\n"
            "[Satu kalimat teaser analogi kopi. Maksimum 20 kata. Tidak dramatis.]\n\n"
            "---\n\n"
            "### ☕ 01 — The Taste\n\n"
            "**Trend:** [🟢 Uptrend / 🔴 Downtrend / 🟡 Neutral / ⚪ Wait & See]\n"
            "**Momentum:** [🟢 Oversold / 🟡 Neutral / 🟠 Overbought]\n"
            "**RSI:** [nilai RSI tanpa tanda miring]\n\n"
            "[Bahasa standar combination rule Section 4. 1-2 kalimat kopi. Tidak lebih. Dilarang gunakan 'Kopinya mengalir naik']\n\n"
            "---\n\n"
            "### ☕ 02 — The Cup\n\n"
            "**Resistance:** [R1] → [R2]\n"
            "**Support:** [S1] → [S2]\n\n"
            "[1 kalimat posisi harga terhadap R/S.]\n\n"
            "**[Likely]** [Skenario paling logis — maksimum 1 kalimat taktis.]\n\n"
            "---\n\n"
            "### ☕ 03 — The Roast\n\n"
            "**SMA 20:** [nilai]\n"
            "**SMA 50:** [nilai]\n"
            "**SMA 200:** [nilai]\n\n"
            "Short term: [baca relasi harga vs SMA 20]\n"
            "Long term: [baca relasi harga vs SMA 200]\n\n"
            "Data Pasar Global & Komoditas:\n"
            "[list ringkas 1 baris per item tanpa tanda miring]\n\n"
            "---\n\n"
            "# ☕ Today's Special Beans\n\n"
            "[JIKA ada saham lolos SEMUA filter Section 10:]\n\n"
            "### 🌱 BEAN #01 — [TICKER]\n\n"
            "**Confidence:** 🟢 [XX%]\n"
            "**Setup:** [nama setup]\n\n"
            "**Local:** 🔴 [Sell / Supply]\n"
            "**Foreign:** 🟢 [Buy]\n"
            "**Volume:** [X.X×] Avg 20D\n\n"
            "**Pivot:** [level]\n"
            "**Support:** [level]\n"
            "**TP:** [level]\n"
            "**Stop:** [level]\n\n"
            "> [1-line quote kopi. Deskriptif, tidak dramatis.]\n\n"
            "[Ulangi untuk BEAN #02 dst, jika lolos filter]\n\n"
            "[JIKA tidak ada:]\n"
            "**Today's Special Beans:** None\n"
            "No bean passed the FIOS filter today.\n\n"
            "---\n\n"
            "### ☕ Barista's Call\n\n"
            "**IHSG:** 🟢 [HOLD / BUY ON WEAKNESS / WAIT / REDUCE]\n"
            "**Special Beans:** [TICKER1 · TICKER2 atau None today]\n\n"
            "[Satu kalimat penutup padat. Tidak dramatis.]\n\n"
            "FIOS — Market intelligence, without the noise.\n\n"
            "---\n\n"
            "CATATAN Special Beans:\n"
            "- Gunakan pengetahuan saham LQ45 dan blue-chip IDX terkini.\n"
            "- Confidence mencerminkan kualitas setup, bukan janji return.\n"
            "- Satu filter gagal → Watchlist, bukan Bean.\n"
            "- Qualification Sequence Section 10: Confidence>70% → Foreign Buy → "
            "Local Sell/Supply → Volume>Avg20D → Harga dekat Support → Pivot terdefinisi "
            "→ R/R>=1:2 → Stop berbasis struktur → QUALIFIED."
        )

        # ── 8. User message ──────────────────────────────────────────────
        ihsg_sign = "+" if ihsg_change >= 0 else ""
        user_message = (
            f"Data real-time Yahoo Finance ({today_str}):\n\n"
            f"IHSG: {ihsg_price:,.2f} ({ihsg_sign}{ihsg_change:,.2f} / {ihsg_sign}{ihsg_chg_pct:.2f}%)\n"
            f"RSI-14 IHSG: {ihsg_rsi_val}\n\n"
            f"Pivot Points IHSG:\n{pivot_str}\n\n"
            f"Moving Averages IHSG (real data rolling 1 tahun):\n{sma_str}\n\n"
            f"Data Pasar Global & Komoditas:\n{market_snapshot}\n\n"
            "---\n"
            "Buatkan FIOS Morning Brew pagi ini. "
            "Ikuti OUTPUT FORMAT WAJIB dalam system prompt secara PERSIS. "
            "Untuk Special Beans, jalankan Qualification Sequence Section 10 "
            "sebelum memutuskan saham yang masuk."
        )

        # ── 9. Call AI ───────────────────────────────────────────────────
        try:
            response = await self.app.ai_client.chat(
                message=user_message,
                system_prompt=system_prompt,
                use_history=False,
            )
            return response
        except Exception as e:
            log.error(f"Failed to generate FIOS Morning Brew: {e}")
            return f"Gagal menghasilkan FIOS Morning Brew: {str(e)}"
