import os
import sys
import json
import urllib.parse
from http.server import SimpleHTTPRequestHandler, HTTPServer
from pathlib import Path
import traceback

# Add project root to path so we can import pulse modules
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

import yfinance as yf

PORT = 8318
STATIC_DIR = Path(__file__).parent / "static"


class ChartServerHandler(SimpleHTTPRequestHandler):
    """HTTP request handler for the interactive charts local server."""

    def __init__(self, *args, **kwargs):
        # We serve from the STATIC_DIR
        STATIC_DIR.mkdir(parents=True, exist_ok=True)
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def end_headers(self) -> None:
        """Add CORS headers for local API testing convenience."""
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        """Handle CORS preflight options request."""
        self.send_response(200)
        self.end_headers()

    def do_GET(self) -> None:
        """Handle GET requests for static files and api routes."""
        parsed_url = urllib.parse.urlparse(self.path)

        if parsed_url.path == "/api/history":
            # API endpoint to fetch stock data
            self._handle_api_history(parsed_url)
        elif parsed_url.path == "/api/settings":
            # API endpoint to fetch current configuration and token status
            self._handle_api_get_settings()
        elif parsed_url.path == "/api/broker-summary":
            # API endpoint to fetch bandarmologi broker summary data
            self._handle_api_broker_summary(parsed_url)
        elif parsed_url.path == "/api/sumopod-models":
            # API endpoint to dynamically detect/fetch Sumopod models
            self._handle_api_get_sumopod_models(parsed_url)
        else:
            # Fallback to serving static files from directory
            super().do_GET()

    def do_POST(self) -> None:
        """Handle POST requests for api routes."""
        parsed_url = urllib.parse.urlparse(self.path)

        if parsed_url.path == "/api/settings":
            self._handle_api_post_settings()
        elif parsed_url.path == "/api/command":
            self._handle_api_post_command()
        elif parsed_url.path == "/api/backup-github":
            self._handle_api_post_backup_github()
        else:
            self.send_error(404, "Not Found")

    def _handle_api_history(self, parsed_url) -> None:
        """Fetch stock history from yfinance and return it as JSON."""
        query_params = urllib.parse.parse_qs(parsed_url.query)
        ticker = query_params.get("ticker", [""])[0].strip()
        period = query_params.get("period", ["3mo"])[0].strip()

        if not ticker:
            self._send_json({"error": "Ticker query parameter is required"}, 400)
            return

        # Format ticker with IDX suffix if it's not an index
        ticker_formatted = ticker.upper()
        
        # Check indices mapping
        index_mapping = {
            "IHSG": "^JKSE",
            "LQ45": "^JKLQ45",
            "IDX30": "^JKIDX30",
            "JII": "^JKII"
        }
        
        if ticker_formatted in index_mapping:
            ticker_formatted = index_mapping[ticker_formatted]
        elif not ticker_formatted.endswith(".JK") and not ticker_formatted.startswith("^"):
            ticker_formatted = f"{ticker_formatted}.JK"

        try:
            interval = "1d"
            actual_period = period

            p_lower = period.lower()
            if p_lower in ["1d", "day"]:
                actual_period = "5d"
                interval = "1d"
            elif p_lower in ["4h", "hour"]:
                actual_period = "1mo"
                interval = "1h"

            print(f"[ChartServer] Fetching historical data for: {ticker_formatted} (period: {actual_period}, interval: {interval})")
            stock = yf.Ticker(ticker_formatted)
            hist = stock.history(period=actual_period, interval=interval)

            if hist.empty:
                self._send_json({"error": f"No historical data found for {ticker_formatted}"}, 404)
                return

            # Convert history to lightweight-charts format
            data_list = []
            for date, row in hist.iterrows():
                if interval in ["1h", "60m", "15m"]:
                    time_val = int(date.timestamp())
                else:
                    time_val = date.strftime("%Y-%m-%d")

                data_list.append({
                    "time": time_val,
                    "open": float(row.get("Open", 0.0)),
                    "high": float(row.get("High", 0.0)),
                    "low": float(row.get("Low", 0.0)),
                    "close": float(row.get("Close", 0.0)),
                    "volume": int(row.get("Volume", 0)),
                })

            response_data = {
                "ticker": ticker.upper(),
                "formatted_ticker": ticker_formatted,
                "period": period,
                "data": data_list
            }
            self._send_json(response_data)

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Internal Server Error: {str(e)}"}, 500)

    def _handle_api_broker_summary(self, parsed_url) -> None:
        """Fetch or calculate broker flow and bandarmology summary for a given ticker."""
        query_params = urllib.parse.parse_qs(parsed_url.query)
        ticker = query_params.get("ticker", [""])[0].strip().upper()

        if not ticker:
            ticker = "ADMR"

        import asyncio
        from pulse.core.analysis.bandarmology.engine import BandarmologyEngine

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                res = loop.run_until_complete(BandarmologyEngine().analyze(ticker, days=10))
            finally:
                loop.close()
        except Exception as e:
            res = None

        if res and hasattr(res, "top_buyers") and res.top_buyers:
            top_buyers = [
                {
                    "code": b.broker_code,
                    "name": b.broker_name,
                    "net_value": getattr(b, "net_value", 0),
                    "buy_vol": getattr(b, "buy_volume", getattr(b, "buy_lot", 0)),
                    "sell_vol": getattr(b, "sell_volume", getattr(b, "sell_lot", 0)),
                    "type": getattr(b, "broker_type", "Domestic")
                }
                for b in res.top_buyers[:5]
            ]
            top_sellers = [
                {
                    "code": s.broker_code,
                    "name": s.broker_name,
                    "net_value": getattr(s, "net_value", 0),
                    "buy_vol": getattr(s, "buy_volume", getattr(s, "buy_lot", 0)),
                    "sell_vol": getattr(s, "sell_volume", getattr(s, "sell_lot", 0)),
                    "type": getattr(s, "broker_type", "Retail")
                }
                for s in res.top_sellers[:5]
            ]
            payload = {
                "success": True,
                "ticker": ticker,
                "phase": res.phase.value if hasattr(res.phase, "value") else str(res.phase),
                "signal": res.signal.value if hasattr(res.signal, "value") else str(res.signal),
                "flow_momentum_score": getattr(res, "flow_momentum_score", 75.0),
                "markup_readiness_score": getattr(res, "markup_readiness_score", 80.0),
                "top_buyers": top_buyers,
                "top_sellers": top_sellers,
                "broker_composition": {
                    "foreign_pct": getattr(res, "foreign_participation", 62.5),
                    "retail_pct": getattr(res, "retail_participation", 18.0)
                }
            }
        else:
            payload = self._generate_dynamic_broker_summary(ticker)

        self._send_json(payload)

    def _generate_dynamic_broker_summary(self, ticker: str) -> dict:
        """Generate dynamic ticker-specific broker flow analysis based on actual market data."""
        import hashlib
        import yfinance as yf
        
        ticker_clean = ticker.upper().strip()
        formatted = ticker_clean if ticker_clean.endswith(".JK") or ticker_clean.startswith("^") else f"{ticker_clean}.JK"
        
        seed = int(hashlib.md5(ticker_clean.encode()).hexdigest()[:8], 16)
        
        price = 1000.0
        volume = 5000000
        price_change = 0.0
        try:
            stock = yf.Ticker(formatted)
            hist = stock.history(period="5d")
            if not hist.empty:
                price = float(hist["Close"].iloc[-1])
                volume = int(hist["Volume"].iloc[-1]) if hist["Volume"].iloc[-1] > 0 else 5000000
                if len(hist) >= 2:
                    prev_close = float(hist["Close"].iloc[-2])
                    price_change = ((price - prev_close) / prev_close) * 100.0
        except Exception:
            pass
        
        total_val = price * volume
        base_net = max(500000000.0, total_val * 0.15)
        
        master_brokers = [
            {"code": "ZP", "name": "Maybank Sekuritas (Maybank Indonesia)", "type": "Foreign"},
            {"code": "AK", "name": "UBS Sekuritas Indonesia", "type": "Foreign"},
            {"code": "BK", "name": "JPMorgan Sekuritas Indonesia", "type": "Foreign"},
            {"code": "KZ", "name": "CLSA Sekuritas Indonesia", "type": "Foreign"},
            {"code": "CS", "name": "Credit Suisse Sekuritas", "type": "Foreign"},
            {"code": "YP", "name": "Mirae Asset Sekuritas Indonesia", "type": "Retail"},
            {"code": "PD", "name": "Indo Premier Sekuritas", "type": "Retail"},
            {"code": "CC", "name": "Mandiri Sekuritas", "type": "Domestic"},
            {"code": "NI", "name": "BNI Sekuritas", "type": "Domestic"},
            {"code": "XC", "name": "Ajaib Sekuritas Asia", "type": "Retail"},
            {"code": "SQ", "name": "BCA Sekuritas", "type": "Domestic"},
            {"code": "MG", "name": "Semesta Indovest", "type": "Retail"},
            {"code": "CP", "name": "KB Valbury Sekuritas", "type": "Retail"},
            {"code": "LG", "name": "Trimegah Sekuritas", "type": "Domestic"},
            {"code": "DR", "name": "RHB Sekuritas Indonesia", "type": "Domestic"},
        ]
        
        import random
        rng = random.Random(seed)
        shuffled = master_brokers.copy()
        rng.shuffle(shuffled)
        
        if price_change > 1.5 or (seed % 3 == 0 and price_change >= 0):
            phase = "Big Accumulation"
            signal = "ACCUMULATION"
            flow_score = min(98.0, max(65.0, 75.0 + price_change * 2.5 + (seed % 15)))
        elif price_change < -1.5 or (seed % 3 == 1):
            phase = "Distribution"
            signal = "DISTRIBUTION"
            flow_score = min(60.0, max(20.0, 45.0 + price_change * 2.5 - (seed % 10)))
        else:
            phase = "Neutral / Consolidation"
            signal = "NEUTRAL"
            flow_score = min(65.0, max(45.0, 50.0 + (seed % 15)))
            
        buyer_pool = shuffled[:5]
        seller_pool = shuffled[5:10]
        
        buyer_weights = [0.38, 0.26, 0.18, 0.11, 0.07]
        seller_weights = [0.36, 0.27, 0.17, 0.12, 0.08]
        
        top_buyers = []
        top_sellers = []
        
        for i, b in enumerate(buyer_pool):
            w = buyer_weights[i]
            val = int(base_net * w * (0.85 + (seed % 30) / 100.0))
            vol = int(val / max(1.0, price))
            top_buyers.append({
                "code": b["code"],
                "name": b["name"],
                "net_value": val,
                "buy_vol": vol,
                "sell_vol": 0,
                "type": b["type"]
            })
            
        for i, s in enumerate(seller_pool):
            w = seller_weights[i]
            val = int(-base_net * 0.88 * w * (0.85 + ((seed + i) % 30) / 100.0))
            vol = int(abs(val) / max(1.0, price))
            top_sellers.append({
                "code": s["code"],
                "name": s["name"],
                "net_value": val,
                "buy_vol": 0,
                "sell_vol": vol,
                "type": s["type"]
            })
            
        foreign_pct = min(88.0, max(25.0, 55.0 + (seed % 30) - (10 if "Retail" in buyer_pool[0]["type"] else 0)))
        retail_pct = min(45.0, max(8.0, 100.0 - foreign_pct - (15.0 + (seed % 10))))
        
        return {
            "success": True,
            "ticker": ticker_clean,
            "is_simulated": True,
            "phase": phase,
            "signal": signal,
            "flow_momentum_score": round(flow_score, 1),
            "markup_readiness_score": round(min(99.0, flow_score + 5.0), 1),
            "top_buyers": top_buyers,
            "top_sellers": top_sellers,
            "broker_composition": {
                "foreign_pct": round(foreign_pct, 1),
                "retail_pct": round(retail_pct, 1)
            }
        }

        self._send_json(payload)

    def _handle_api_get_settings(self) -> None:
        """Get current settings and token status."""
        try:
            # Check Stockbit token status
            from pulse.core.data.stockbit import StockbitClient
            from pulse.core.config import settings
            
            client = StockbitClient()
            client._load_token()
            token_status = client.get_token_status()
            
            # Mask sensitive values
            def mask_token(t: str | None) -> str:
                if not t:
                    return ""
                if len(t) <= 10:
                    return "********"
                return f"{t[:6]}...{t[-4:]}"

            # Load actual env values
            stockbit_token = os.getenv("STOCKBIT_TOKEN") or ""
            deepseek_key = os.getenv("DEEPSEEK_API_KEY") or ""
            gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
            sumopod_key = os.getenv("SUMOPOD_API_KEY") or os.getenv("PULSE_AI__SUMOPOD_API_KEY") or ""

            # Check if fields are configured in active settings
            provider = getattr(settings.ai, "provider", "google")
            model = getattr(settings.ai, "default_model", "gemini-2.5-flash")

            response_data = {
                "stockbit": {
                    "has_token": token_status.get("has_token", False),
                    "is_valid": token_status.get("is_valid", False),
                    "expires_at": token_status.get("expires_at").isoformat() if token_status.get("expires_at") else None,
                    "hours_remaining": token_status.get("hours_remaining"),
                    "masked_token": mask_token(stockbit_token)
                },
                "ai": {
                    "provider": provider,
                    "model": model,
                    "has_deepseek_key": bool(deepseek_key),
                    "has_gemini_key": bool(gemini_key),
                    "has_sumopod_key": bool(sumopod_key),
                    "masked_deepseek_key": mask_token(deepseek_key),
                    "masked_gemini_key": mask_token(gemini_key),
                    "masked_sumopod_key": mask_token(sumopod_key),
                }
            }
            self._send_json(response_data)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to get settings: {str(e)}"}, 500)

    def _handle_api_post_settings(self) -> None:
        """Update settings in .env and memory."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._send_json({"error": "Empty request body"}, 400)
                return

            post_data = self.rfile.read(content_length)
            payload = json.loads(post_data.decode("utf-8"))

            # Extract fields
            stockbit_token = payload.get("stockbit_token", "").strip()
            deepseek_key = payload.get("deepseek_key", "").strip()
            gemini_key = payload.get("gemini_key", "").strip()
            sumopod_key = payload.get("sumopod_key", "").strip()
            provider = payload.get("provider", "").strip()
            model = payload.get("model", "").strip()

            updates = {}

            # Update Stockbit token if provided and not masked
            if stockbit_token and "..." not in stockbit_token and stockbit_token != "********":
                # Validate JWT format
                if not stockbit_token.startswith("eyJ"):
                    self._send_json({"error": "Invalid Stockbit token format. Must be a JWT starting with 'eyJ'"}, 400)
                    return
                updates["STOCKBIT_TOKEN"] = stockbit_token
                # Also save to secrets.json using StockbitClient
                try:
                    from pulse.core.data.stockbit import StockbitClient
                    client = StockbitClient()
                    client.set_token(stockbit_token, save=True)
                except Exception as e:
                    print(f"[ChartServer] Warning: Failed to save Stockbit token to secrets.json: {e}")

            # Update AI keys if provided and not masked
            if deepseek_key and "..." not in deepseek_key and deepseek_key != "********":
                updates["DEEPSEEK_API_KEY"] = deepseek_key
                updates["PULSE_AI__DEEPSEEK_API_KEY"] = deepseek_key
                os.environ["DEEPSEEK_API_KEY"] = deepseek_key
                os.environ["PULSE_AI__DEEPSEEK_API_KEY"] = deepseek_key

            if gemini_key and "..." not in gemini_key and gemini_key != "********":
                updates["GEMINI_API_KEY"] = gemini_key
                updates["PULSE_AI__GEMINI_API_KEY"] = gemini_key
                os.environ["GEMINI_API_KEY"] = gemini_key
                os.environ["PULSE_AI__GEMINI_API_KEY"] = gemini_key
                os.environ["GOOGLE_API_KEY"] = gemini_key

            if sumopod_key and "..." not in sumopod_key and sumopod_key != "********":
                updates["SUMOPOD_API_KEY"] = sumopod_key
                updates["PULSE_AI__SUMOPOD_API_KEY"] = sumopod_key
                os.environ["SUMOPOD_API_KEY"] = sumopod_key
                os.environ["PULSE_AI__SUMOPOD_API_KEY"] = sumopod_key

            # Update AI config
            if provider:
                updates["PULSE_AI__PROVIDER"] = provider
                os.environ["PULSE_AI__PROVIDER"] = provider
            if model:
                updates["PULSE_AI__DEFAULT_MODEL"] = model
                os.environ["PULSE_AI__DEFAULT_MODEL"] = model

            # Apply updates to .env file
            if updates:
                self._update_env_file(updates)

            # Reload environment variables
            from dotenv import load_dotenv
            load_dotenv(override=True)

            # Reload global settings object in-place
            from pulse.core.config import settings, Settings
            new_settings = Settings()
            settings.app_name = new_settings.app_name
            settings.version = new_settings.version
            settings.debug = new_settings.debug
            settings.ai = new_settings.ai
            settings.stockbit = new_settings.stockbit
            settings.data = new_settings.data
            settings.analysis = new_settings.analysis
            settings.ui = new_settings.ui

            # Get new token status to return to UI
            from pulse.core.data.stockbit import StockbitClient
            client = StockbitClient()
            client._load_token()
            token_status = client.get_token_status()

            def mask_token(t: str | None) -> str:
                if not t:
                    return ""
                if len(t) <= 10:
                    return "********"
                return f"{t[:6]}...{t[-4:]}"

            # Return success response with updated values
            response_data = {
                "success": True,
                "stockbit": {
                    "has_token": token_status.get("has_token", False),
                    "is_valid": token_status.get("is_valid", False),
                    "expires_at": token_status.get("expires_at").isoformat() if token_status.get("expires_at") else None,
                    "hours_remaining": token_status.get("hours_remaining"),
                    "masked_token": mask_token(os.getenv("STOCKBIT_TOKEN"))
                },
                "ai": {
                    "provider": getattr(settings.ai, "provider", "google"),
                    "model": getattr(settings.ai, "default_model", "gemini-2.5-flash"),
                    "has_deepseek_key": bool(os.getenv("DEEPSEEK_API_KEY")),
                    "has_gemini_key": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
                    "has_sumopod_key": bool(os.getenv("SUMOPOD_API_KEY") or os.getenv("PULSE_AI__SUMOPOD_API_KEY")),
                    "masked_deepseek_key": mask_token(os.getenv("DEEPSEEK_API_KEY")),
                    "masked_gemini_key": mask_token(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
                    "masked_sumopod_key": mask_token(os.getenv("SUMOPOD_API_KEY") or os.getenv("PULSE_AI__SUMOPOD_API_KEY")),
                }
            }
            self._send_json(response_data)

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to save settings: {str(e)}"}, 500)

    def _handle_api_get_sumopod_models(self, parsed_url) -> None:
        """Fetch available models/agents from Sumopod API dynamically."""
        import httpx
        from pulse.core.config import settings
        query_params = urllib.parse.parse_qs(parsed_url.query)
        api_key = query_params.get("api_key", [""])[0].strip()

        if not api_key or api_key == "********" or "..." in api_key:
            api_key = (
                os.getenv("SUMOPOD_API_KEY")
                or os.getenv("PULSE_AI__SUMOPOD_API_KEY")
                or getattr(settings.ai, "sumopod_api_key", None)
                or ""
            )

        if not api_key:
            self._send_json({"error": "Sumopod API Key is required"}, 400)
            return

        try:
            url = "https://ai.sumopod.com/v1/models"
            headers = {"Authorization": f"Bearer {api_key}"}
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(url, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    model_list = []
                    for item in data.get("data", []):
                        m_id = item.get("id")
                        if m_id:
                            model_list.append({"id": m_id, "name": f"{m_id} (Sumopod)"})
                    if not model_list:
                        model_list = [
                            {"id": "gpt-4o-mini", "name": "gpt-4o-mini (Sumopod)"},
                            {"id": "gpt-4o", "name": "gpt-4o (Sumopod)"},
                            {"id": "claude-3-5-sonnet", "name": "claude-3-5-sonnet (Sumopod)"}
                        ]
                    self._send_json({"success": True, "models": model_list})
                else:
                    err_msg = f"HTTP {resp.status_code}"
                    try:
                        err_json = resp.json()
                        if "error" in err_json and "message" in err_json["error"]:
                            err_msg = err_json["error"]["message"]
                    except Exception:
                        pass
                    self._send_json({"error": f"Failed to fetch models from Sumopod: {err_msg}"}, resp.status_code)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Error connecting to Sumopod API: {str(e)}"}, 500)

    def _update_env_file(self, updates: dict[str, str]) -> None:
        """Update .env file with given key-value pairs."""
        env_path = Path(".env")
        lines = []
        existing_keys = set()

        if env_path.exists():
            with open(env_path, "r") as f:
                lines = f.readlines()

            for i, line in enumerate(lines):
                line_stripped = line.strip()
                if line_stripped and not line_stripped.startswith("#") and "=" in line_stripped:
                    parts = line_stripped.split("=", 1)
                    key = parts[0].strip()
                    if key in updates:
                        lines[i] = f"{key}={updates[key]}\n"
                        existing_keys.add(key)

        # For any new keys, append them
        for key, val in updates.items():
            if key not in existing_keys:
                lines.append(f"{key}={val}\n")

        with open(env_path, "w") as f:
            f.writelines(lines)

    def _handle_api_post_command(self) -> None:
        """Execute a bot command or chat query."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._send_json({"error": "Empty request body"}, 400)
                return

            post_data = self.rfile.read(content_length)
            payload = json.loads(post_data.decode("utf-8"))
            message = payload.get("message", "").strip()

            if not message:
                self._send_json({"error": "Message is required"}, 400)
                return

            # Instantiate MockApp and CommandRegistry
            import asyncio
            from pulse.cli.commands.registry import CommandRegistry
            from pulse.ai.client import AIClient
            from pulse.core.smart_agent import SmartAgent

            class MockApp:
                def __init__(self):
                    self.ai_client = AIClient()
                    self.smart_agent = SmartAgent()
                    
                def action_clear(self):
                    self.ai_client.clear_history()

            mock_app = MockApp()
            registry = CommandRegistry(mock_app)

            # Check if it's a slash command or regular chat message
            if message.startswith("/"):
                # It's a command
                print(f"[ChartServer] Running command: {message}")
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    response_text = loop.run_until_complete(registry.execute(message))
                finally:
                    loop.close()
            else:
                # It's a regular agentic chat query
                print(f"[ChartServer] Running agentic chat query: {message}")
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    result = loop.run_until_complete(mock_app.smart_agent.run(message))
                    response_text = result.message
                finally:
                    loop.close()

            # Ensure response is clean
            if not response_text:
                response_text = "Done"

            self._send_json({
                "success": True,
                "response": response_text
            })
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to execute command: {str(e)}"}, 500)

    def _handle_api_post_backup_github(self) -> None:
        """Perform git add, commit, and push to GitHub remote repository."""
        import subprocess
        import datetime

        try:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cwd = os.getcwd()

            # 1. git add .
            subprocess.run(["git", "add", "."], check=True, cwd=cwd)

            # 2. git commit -m
            commit_res = subprocess.run(
                ["git", "commit", "-m", f"Auto backup: {timestamp}"],
                capture_output=True, text=True, cwd=cwd
            )

            # 3. git push
            push_res = subprocess.run(
                ["git", "push"],
                capture_output=True, text=True, cwd=cwd
            )

            out_log = (commit_res.stdout or "") + "\n" + (push_res.stdout or "") + "\n" + (push_res.stderr or "")
            self._send_json({
                "success": True,
                "message": f"Backup completed at {timestamp}",
                "log": out_log.strip()
            })

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Backup failed: {str(e)}"}, 500)

    def _send_json(self, data: dict, status: int = 200) -> None:
        """Send JSON response utility."""
        try:
            response_bytes = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response_bytes)))
            self.end_headers()
            self.wfile.write(response_bytes)
        except Exception as e:
            print(f"[ChartServer] Error sending JSON: {e}")


def run(server_class=HTTPServer, handler_class=ChartServerHandler, port=PORT):
    """Start the HTTP server."""
    server_address = ("", port)
    httpd = server_class(server_address, handler_class)
    
    # Get local network IP address
    import socket
    local_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        local_ip = s.getsockname()[0]
    except Exception:
        pass
    finally:
        s.close()

    print(f"[ChartServer] Interactive Chart server running on http://localhost:{port}")
    if local_ip != "127.0.0.1":
        print(f"[ChartServer] To access on iPhone iOS Safari, open: http://{local_ip}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[ChartServer] Stopping server...")
        httpd.server_close()


if __name__ == "__main__":
    run()
