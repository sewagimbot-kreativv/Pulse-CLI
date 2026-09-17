"""System and configuration command handlers (/help, /models, /clear, /auth)."""

from typing import TYPE_CHECKING
from pulse.cli.commands.base import BaseCommandHandler
from pulse.utils.logger import get_logger

if TYPE_CHECKING:
    from pulse.cli.commands.registry import CommandRegistry

log = get_logger(__name__)


class SystemCommandHandler(BaseCommandHandler):
    """Handles system, authentication, model switching, and help commands."""

    def __init__(self, app, registry: "CommandRegistry"):
        super().__init__(app)
        self.registry = registry

    async def handle_help(self, args: str) -> str:
        """Help command handler."""
        if args:
            cmd = self.registry.get(args.strip())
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

        for cmd in self.registry.list_commands():
            aliases = f" ({', '.join(cmd.aliases)})" if cmd.aliases else ""
            lines.append(f"  /{cmd.name}{aliases} - {cmd.description}")

        lines.append("\nType /help <command> for detailed help.")
        return "\n".join(lines)

    async def handle_models(self, args: str) -> str | None:
        """Models command handler."""
        if args:
            model_id = args.strip()
            self.app.ai_client.set_model(model_id)
            model_info = self.app.ai_client.get_current_model()
            return f"Switched to model: {model_info['name']}"

        # No args - show modal
        self.app.show_models_modal()
        return None

    async def handle_clear(self, args: str) -> str | None:
        """Clear chat history."""
        self.app.action_clear()
        return None

    async def handle_auth(self, args: str) -> str:
        """Authenticate with Stockbit."""
        from pulse.core.data.stockbit import StockbitClient

        client = StockbitClient()
        args_lower = args.strip().lower() if args else ""

        if args_lower.startswith("set-token") or args_lower.startswith("token"):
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
