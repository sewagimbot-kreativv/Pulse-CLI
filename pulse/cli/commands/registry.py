"""Command registry and lightweight router for Pulse CLI."""

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pulse.cli.app import PulseApp

from pulse.cli.commands.base import Command
from pulse.cli.commands.handlers.ai_chat import AIChatCommandHandler
from pulse.cli.commands.handlers.flow import FlowCommandHandler
from pulse.cli.commands.handlers.market import MarketCommandHandler
from pulse.cli.commands.handlers.screening import ScreeningCommandHandler
from pulse.cli.commands.handlers.system import SystemCommandHandler
from pulse.cli.commands.handlers.technical import TechnicalCommandHandler
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class CommandRegistry:
    """Registry and router for slash commands."""

    def __init__(self, app: "PulseApp"):
        self.app = app
        self._commands: dict[str, Command] = {}

        # Instantiate Domain Handlers
        self.system = SystemCommandHandler(app, self)
        self.market = MarketCommandHandler(app)
        self.technical = TechnicalCommandHandler(app)
        self.flow = FlowCommandHandler(app)
        self.screening = ScreeningCommandHandler(app)
        self.ai_chat = AIChatCommandHandler(app)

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
        """Register built-in commands grouped by domain."""

        # ─── System & Config ──────────────────────────────────────────
        self.register(
            "help",
            self.system.handle_help,
            "Show available commands",
            "/help [command]",
            aliases=["h", "?"],
        )
        self.register(
            "models",
            self.system.handle_models,
            "List or switch AI models",
            "/models [model_id]",
            aliases=["model", "m"],
        )
        self.register(
            "clear",
            self.system.handle_clear,
            "Clear chat history",
            "/clear",
            aliases=["cls"],
        )
        self.register(
            "auth",
            self.system.handle_auth,
            "Authenticate with Stockbit",
            "/auth",
            aliases=["login"],
        )

        # ─── AI Chat & Fundamentals ──────────────────────────────────
        self.register(
            "analyze",
            self.ai_chat.handle_analyze,
            "Analyze a stock",
            "/analyze <TICKER>",
            aliases=["a", "stock"],
        )
        self.register(
            "fundamental",
            self.ai_chat.handle_fundamental,
            "Fundamental analysis",
            "/fundamental <TICKER>",
            aliases=["fa", "fund"],
        )

        # ─── Technical & Plans ────────────────────────────────────────
        self.register(
            "teknikal",
            self.technical.handle_teknikal,
            "Technical analysis & realistic trading plan",
            "/teknikal <TICKER>",
            aliases=["ta", "technical", "tech"],
        )
        self.register(
            "tahp",
            self.technical.handle_teknikal_hp,
            "Ultra-concise technical & trading plan",
            "/tahp <TICKER>",
            aliases=["tah"],
        )
        self.register(
            "plan",
            self.technical.handle_plan,
            "Generate trading plan with TP/SL/RR",
            "/plan <TICKER> [account_size]",
            aliases=["tp", "sl", "tradingplan"],
        )
        self.register(
            "chart",
            self.technical.handle_chart,
            "Show price chart",
            "/chart <TICKER> [period]",
            aliases=["c", "grafik"],
        )
        self.register(
            "forecast",
            self.technical.handle_forecast,
            "Price forecast",
            "/forecast <TICKER> [days]",
            aliases=["fc", "prediksi"],
        )

        # ─── Flow, Bandarmology, Dow ─────────────────────────────────
        self.register(
            "broker",
            self.flow.handle_broker,
            "View broker flow analysis",
            "/broker <TICKER>",
            aliases=["b", "flow"],
        )
        self.register(
            "bandar",
            self.flow.handle_bandar,
            "Bandarmology analysis (multi-day broker flow)",
            "/bandar <TICKER> [days] | /bandar scan [universe]",
            aliases=["bandarmology", "bm"],
        )
        self.register(
            "dow",
            self.flow.handle_dow,
            "Dow Theory 4-phase screener & single stock analysis (Akumulasi, Markup, Distribusi, Markdown)",
            "/dow <TICKER> | /dow scan [universe] | /dow [akumulasi|markup|distribusi|markdown]",
            aliases=["dowscan", "fase", "phase"],
        )
        self.register(
            "fast",
            self.flow.handle_fast_radar,
            "⚡ Fast Radar: One-click screener for scalping & 1-day swing (< 2.5s)",
            "/fast",
            aliases=["scalp", "quickscan", "radar"],
        )
        self.register(
            "sleeper",
            self.screening.handle_sleeper,
            "Two-Stage Sleeper Frequency Anomaly Screener (Confidence > 60%)",
            "/sleeper",
            aliases=["anomalifreq", "freqspike", "anomali_freq"],
        )

        # ─── Market & Overview ────────────────────────────────────────
        self.register(
            "makro",
            self.market.handle_makro,
            "🌐 Live Sovereign Risk & Macro Regime (CDS 5Y, ID10Y Yield, Yield Spread)",
            "/makro",
            aliases=["macro", "sovereign", "risk"],
        )
        self.register(
            "ihsg",
            self.market.handle_ihsg,
            "Show IHSG/index status",
            "/ihsg [index]",
            aliases=["index", "market"],
        )
        self.register(
            "sector",
            self.market.handle_sector,
            "Sector analysis",
            "/sector <SECTOR>",
            aliases=["sec"],
        )
        self.register(
            "compare",
            self.market.handle_compare,
            "Compare stocks",
            "/compare <TICKER1> <TICKER2>",
            aliases=["cmp", "vs"],
        )
        self.register(
            "overview",
            self.market.handle_overview,
            "Daily morning market overview (max 20 lines / 700 chars)",
            "/overview",
            aliases=["pagi", "morning", "overview_pagi"],
        )
        self.register(
            "ovhp",
            self.market.handle_ovhp,
            "Ultra-short morning brew brief (max 10 lines / 500 chars)",
            "/ovhp",
            aliases=["morning_hp", "ov_hp"],
        )

        # ─── Screening & Vision ───────────────────────────────────────
        self.register(
            "screen",
            self.screening.handle_screen,
            "Screen stocks",
            "/screen <criteria>",
            aliases=["s", "filter"],
        )
        self.register(
            "fios",
            self.screening.handle_sapta,
            "FIOS PRE-MARKUP detection engine",
            "/fios <TICKER> | /fios scan [universe]",
            aliases=["premarkup", "markup", "sapta"],
        )
        self.register(
            "scan",
            self.screening.handle_overall_scan,
            "Overall FIOS Screener (5-stage funnel, Dow Market Phase, & Realistic Trading Plan)",
            "/scan [lq45|idx80|popular|all]",
            aliases=["screener", "overall", "find"],
        )
        self.register(
            "vision",
            self.screening.handle_vision,
            "AI Vision batch screening from stock screenshots or ticker lists (max 15)",
            "/vision <PATH_TO_IMAGE> or /batch ANTM, BMRI, ERAA",
            aliases=["screen-img", "ocr", "batch"],
        )
