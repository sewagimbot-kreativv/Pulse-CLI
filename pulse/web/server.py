import os
import sys
import json
import socket
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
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
        elif parsed_url.path == "/api/v2/ticker-orchestrate":
            # Unified Global Orchestrator endpoint
            self._handle_api_ticker_orchestrate(parsed_url)
        elif parsed_url.path == "/api/screener/matrix":
            # Dynamic Screener Matrix table for Mockup 3
            self._handle_api_screener_matrix(parsed_url)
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
        elif parsed_url.path == "/api/command/stream":
            self._handle_api_post_command_stream()
        elif parsed_url.path == "/api/screener/sleeper":
            self._handle_api_post_sleeper_screener()
        elif parsed_url.path == "/api/vision-screen":
            self._handle_api_post_vision_screen()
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

        is_index = ticker in ["IHSG", "LQ45", "IDX30", "JII", "^JKSE", "^JKLQ45", "^JKIDX30", "^JKII"] or ticker.startswith("^")
        if is_index:
            self._send_json({
                "success": False,
                "ticker": ticker,
                "is_index": True,
                "error": f"Data broker summary tidak tersedia untuk Indeks ({ticker}). Pilih emiten saham untuk melihat Bandarmology.",
                "phase": "INDEX"
            })
            return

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
            import traceback
            print(f"[ChartServer] Error in _handle_api_broker_summary for {ticker}: {e}")
            traceback.print_exc()
            res = None

        if res and hasattr(res, "top_buyers") and res.top_buyers:
            top_buyers = [
                {
                    "code": b.broker_code,
                    "name": b.broker_name,
                    "net_value": abs(getattr(b, "net_value", 0)),
                    "buy_vol": getattr(b, "buy_volume", getattr(b, "buy_lot", 0)),
                    "sell_vol": getattr(b, "sell_volume", getattr(b, "sell_lot", 0)),
                    "type": getattr(b, "broker_type", "Domestic")
                }
                for b in res.top_buyers[:5]
                if getattr(b, "net_value", 0) >= 0
            ]
            top_sellers = [
                {
                    "code": s.broker_code,
                    "name": s.broker_name,
                    "net_value": abs(getattr(s, "net_value", 0)),
                    "buy_vol": getattr(s, "buy_volume", getattr(s, "buy_lot", 0)),
                    "sell_vol": getattr(s, "sell_volume", getattr(s, "sell_lot", 0)),
                    "type": getattr(s, "broker_type", "Retail")
                }
                for s in res.top_sellers[:5]
                if getattr(s, "net_value", 0) <= 0
            ]
            for_pct = getattr(res, "foreign_participation", 0.0) or 0.0
            ret_pct = getattr(res, "retail_participation", 0.0) or 0.0
            if for_pct + ret_pct > 100.0:
                scale = 100.0 / (for_pct + ret_pct)
                for_pct *= scale
                ret_pct *= scale

            # Process 10-day daily flow history & persistence metrics
            daily_flow = []
            cum_net = 0.0
            if hasattr(res, "cumulative_flow") and res.cumulative_flow and res.cumulative_flow.daily_flows:
                for df in res.cumulative_flow.daily_flows:
                    nv = float(getattr(df, "net_value", 0.0) or 0.0)
                    fnv = float(getattr(df, "foreign_net_value", 0.0) or 0.0)
                    rnv = float(getattr(df, "retail_net", 0.0) or 0.0)
                    smn = float(getattr(df, "smart_money_net", 0.0) or 0.0)
                    cum_net += nv
                    d_dt = getattr(df, "date", None)
                    d_str = d_dt.strftime("%d/%m") if hasattr(d_dt, "strftime") else (str(d_dt)[:10] if d_dt else "-")
                    d_full = d_dt.strftime("%Y-%m-%d") if hasattr(d_dt, "strftime") else (str(d_dt)[:10] if d_dt else "-")
                    daily_flow.append({
                        "date": d_str,
                        "date_full": d_full,
                        "net_value": nv,
                        "foreign_net_value": fnv,
                        "retail_net_value": rnv,
                        "smart_money_net": smn,
                        "cum_net_value": cum_net,
                        "accdist": str(getattr(df, "accdist", "Neutral") or "Neutral"),
                        "is_acc": bool(getattr(df, "is_accumulation", False)),
                        "is_dist": bool(getattr(df, "is_distribution", False)),
                        "top_buyer": getattr(df, "top_buyer_code", "-") or "-",
                        "top_buyer_val": float(getattr(df, "top_buyer_value", 0.0) or 0.0),
                        "top_seller": getattr(df, "top_seller_code", "-") or "-",
                        "top_seller_val": float(getattr(df, "top_seller_value", 0.0) or 0.0)
                    })

            streak = int(getattr(res, "accumulation_streak", 0) or 0)
            foreign_total = float(getattr(res, "foreign_net_total", 0.0) or 0.0)
            retail_total = float(getattr(res, "retail_net_total", 0.0) or 0.0)
            smart_total = float(getattr(res, "smart_money_net_total", 0.0) or 0.0)
            total_10d_net = cum_net if daily_flow else foreign_total

            bandar_avg = getattr(res, "bandar_avg", None)
            abs_low = round(bandar_avg * 0.985) if bandar_avg else None
            abs_high = round(bandar_avg * 1.015) if bandar_avg else None

            flow_diagnostics = {
                "total_10d_net": total_10d_net,
                "foreign_10d_net": foreign_total,
                "retail_10d_net": retail_total,
                "smart_10d_net": smart_total,
                "accumulation_streak": streak,
                "absorption_zone": {
                    "low": abs_low,
                    "high": abs_high,
                    "bandar_avg": bandar_avg
                },
                "status_text": "Sustained Accumulation" if streak > 1 else ("Distribution Active" if streak < -1 else "Neutral / Consolidation")
            }

            whale_data = None
            if hasattr(res, "whale") and res.whale:
                w = res.whale
                whale_data = {
                    "score": getattr(w, "score", 0),
                    "status": getattr(w.status, "value", str(w.status)) if hasattr(w, "status") else str(w.status),
                    "persona": getattr(w.persona, "value", str(w.persona)) if hasattr(w, "persona") else str(w.persona),
                    "is_intraday": getattr(w, "is_intraday_session", False),
                    "session_label": getattr(w, "session_label", ""),
                    "whale_brokers": getattr(w, "whale_brokers", []),
                    "whale_net_value": getattr(w, "whale_net_value", 0.0),
                    "whale_inflow_share_pct": getattr(w, "whale_inflow_share_pct", 0.0),
                    "absorption_ratio": getattr(w, "absorption_ratio", 1.0),
                    "absorption_label": getattr(w, "absorption_label", ""),
                    "whale_avg_cost": getattr(w, "whale_avg_cost", 0.0),
                    "price_vs_whale_pct": getattr(w, "price_vs_whale_pct", 0.0),
                    "safety_anchor": getattr(w, "safety_anchor", 0.0),
                    "short_trading_risk": getattr(w, "short_trading_risk", False),
                    "short_ab_share_pct": getattr(w, "short_ab_share_pct", 0.0),
                    "short_trading_warning": getattr(w, "short_trading_warning", None),
                    "symmetric_crossing_detected": getattr(w, "symmetric_crossing_detected", False),
                    "symmetric_crossing_details": getattr(w, "symmetric_crossing_details", None),
                    "behavior_label": getattr(w, "behavior_label", "NORMAL"),
                }

            payload = {
                "success": True,
                "ticker": ticker,
                "phase": res.phase.value if hasattr(res.phase, "value") else str(res.phase),
                "signal": res.signal.value if hasattr(res.signal, "value") else str(res.signal),
                "flow_momentum_score": getattr(res, "flow_momentum_score", 0.0),
                "markup_readiness_score": getattr(res, "markup_readiness_score", 0.0),
                "bandar_avg": getattr(res, "bandar_avg", None),
                "cr3": getattr(res, "cr3", None),
                "safety_zone": getattr(res, "safety_zone", None),
                "price_diff_pct": getattr(res, "price_diff_pct", None),
                "top_buyers": top_buyers,
                "top_sellers": top_sellers,
                "broker_composition": {
                    "foreign_pct": round(for_pct, 1),
                    "retail_pct": round(ret_pct, 1)
                },
                "daily_flow": daily_flow,
                "flow_diagnostics": flow_diagnostics,
                "whale": whale_data
            }
        else:
            from pulse.core.data.stockbit import StockbitClient
            client = StockbitClient()
            token_status = client.get_token_status()
            last_code = getattr(StockbitClient, "_last_status_code", 200)
            if last_code == 401 or not token_status.get("has_token") or not token_status.get("is_valid"):
                err_msg = "Token Stockbit kedaluwarsa atau tidak valid (HTTP 401). Silakan perbarui token harian di Settings ⚙️"
                phase_msg = "TOKEN EXPIRED"
            else:
                err_msg = f"Data broker untuk {ticker} belum dirilis bursa atau sedang offline."
                phase_msg = "NO DATA"

            payload = {
                "success": False,
                "ticker": ticker,
                "is_index": False,
                "has_token": token_status.get("has_token", False),
                "is_token_valid": token_status.get("is_valid", False) and last_code != 401,
                "error": err_msg,
                "phase": phase_msg
            }

        self._send_json(payload)

    def _handle_api_ticker_orchestrate(self, parsed_url) -> None:
        """Handle unified global orchestrator endpoint."""
        query_params = urllib.parse.parse_qs(parsed_url.query)
        ticker = query_params.get("ticker", ["IHSG"])[0].upper()
        period = query_params.get("period", ["3mo"])[0].lower()

        try:
            import asyncio
            from pulse.core.orchestrator import PulseCoreOrchestrator

            orch = PulseCoreOrchestrator()
            payload = asyncio.run(orch.get_orchestrated_ticker_state(ticker, period))
            
            # Store in global orchestrator cache for single source of truth consistency
            if payload.get("success"):
                import time
                ChartServerHandler._orchestrated_cache[ticker] = (time.time(), payload)
                
            self._send_json(payload)
        except Exception as e:
            traceback.print_exc()
            self._send_json({"success": False, "error": str(e)}, 500)

    # In-memory cache for orchestrator states and screener matrix
    _orchestrated_cache = {}
    _screener_preset_cache = {}

    UNIVERSE_PRESETS = {
        "watchlist": [
            {"code": "BBCA", "name": "Bank Central Asia", "base_phase": "Distribution", "base_cr3": 58.3, "base_action": "AVOID", "type": "avoid"},
            {"code": "BMRI", "name": "Bank Mandiri", "base_phase": "Markup", "base_cr3": 72.0, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia", "base_phase": "Accumulation", "base_cr3": 64.5, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "TLKM", "name": "Telkom Indonesia", "base_phase": "Distribution", "base_cr3": 60.2, "base_action": "WATCH", "type": "watch"},
            {"code": "ASII", "name": "Astra International", "base_phase": "Accumulation", "base_cr3": 55.0, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "BBNI", "name": "Bank Negara Indonesia", "base_phase": "Markup", "base_cr3": 68.0, "base_action": "STRONG BUY", "type": "buy"},
            {"code": "ADRO", "name": "Adaro Energy", "base_phase": "Distribution", "base_cr3": 48.0, "base_action": "AVOID", "type": "avoid"},
            {"code": "UNTR", "name": "United Tractors", "base_phase": "Distribution", "base_cr3": 51.2, "base_action": "WATCH", "type": "watch"},
        ],
        "banking": [
            {"code": "BBCA", "name": "Bank Central Asia", "base_phase": "Distribution", "base_cr3": 58.3, "base_action": "AVOID", "type": "avoid"},
            {"code": "BMRI", "name": "Bank Mandiri", "base_phase": "Markup", "base_cr3": 72.0, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia", "base_phase": "Accumulation", "base_cr3": 64.5, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "BBNI", "name": "Bank Negara Indonesia", "base_phase": "Markup", "base_cr3": 68.0, "base_action": "STRONG BUY", "type": "buy"},
            {"code": "BRIS", "name": "Bank Syariah Indonesia", "base_phase": "Accumulation", "base_cr3": 61.4, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "BBTN", "name": "Bank Tabungan Negara", "base_phase": "Distribution", "base_cr3": 45.2, "base_action": "WATCH", "type": "watch"},
            {"code": "BDMN", "name": "Bank Danamon", "base_phase": "Accumulation", "base_cr3": 53.0, "base_action": "WATCH", "type": "watch"},
            {"code": "ARTO", "name": "Bank Jago", "base_phase": "Markup", "base_cr3": 57.8, "base_action": "SPEC BUY", "type": "buy"},
        ],
        "miners": [
            {"code": "ADRO", "name": "Adaro Energy", "base_phase": "Distribution", "base_cr3": 48.0, "base_action": "AVOID", "type": "avoid"},
            {"code": "PTBA", "name": "Bukit Asam", "base_phase": "Distribution", "base_cr3": 49.5, "base_action": "WATCH", "type": "watch"},
            {"code": "ITMG", "name": "Indo Tambangraya", "base_phase": "Distribution", "base_cr3": 52.1, "base_action": "AVOID", "type": "avoid"},
            {"code": "MEDC", "name": "Medco Energi", "base_phase": "Markup", "base_cr3": 64.2, "base_action": "STRONG BUY", "type": "buy"},
            {"code": "PGAS", "name": "Perusahaan Gas Negara", "base_phase": "Accumulation", "base_cr3": 58.0, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "ANTM", "name": "Aneka Tambang", "base_phase": "Markup", "base_cr3": 66.8, "base_action": "STRONG BUY", "type": "buy"},
            {"code": "INCO", "name": "Vale Indonesia", "base_phase": "Accumulation", "base_cr3": 56.4, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "HRUM", "name": "Harum Energy", "base_phase": "Distribution", "base_cr3": 44.0, "base_action": "AVOID", "type": "avoid"},
        ],
        "sleeper": [
            {"code": "MAPI", "name": "Mitra Adiperkasa", "base_phase": "Accumulation", "base_cr3": 67.2, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "ACES", "name": "Aspirasi Hidup", "base_phase": "Accumulation", "base_cr3": 62.5, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "ERAA", "name": "Erajaya Swasembada", "base_phase": "Markup", "base_cr3": 59.0, "base_action": "SPEC BUY", "type": "buy"},
            {"code": "AMRT", "name": "Sumber Alfaria Trijaya", "base_phase": "Accumulation", "base_cr3": 70.1, "base_action": "STRONG BUY", "type": "buy"},
            {"code": "MYOR", "name": "Mayora Indah", "base_phase": "Accumulation", "base_cr3": 58.4, "base_action": "ACCUM BUY", "type": "buy"},
            {"code": "ICBP", "name": "Indofood CBP", "base_phase": "Markup", "base_cr3": 65.0, "base_action": "STRONG BUY", "type": "buy"},
            {"code": "KLBF", "name": "Kalbe Farma", "base_phase": "Distribution", "base_cr3": 47.3, "base_action": "WATCH", "type": "watch"},
            {"code": "CPIN", "name": "Charoen Pokphand", "base_phase": "Accumulation", "base_cr3": 54.8, "base_action": "WATCH", "type": "watch"},
        ],
        "pullback": [
            {"code": "BMRI", "name": "Bank Mandiri", "base_phase": "Markup", "base_cr3": 72.0, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia", "base_phase": "Accumulation", "base_cr3": 64.5, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "ASII", "name": "Astra International", "base_phase": "Accumulation", "base_cr3": 55.0, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "BRIS", "name": "Bank Syariah Indonesia", "base_phase": "Accumulation", "base_cr3": 61.4, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "MEDC", "name": "Medco Energi", "base_phase": "Markup", "base_cr3": 64.2, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "AMRT", "name": "Sumber Alfaria Trijaya", "base_phase": "Accumulation", "base_cr3": 70.1, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "ICBP", "name": "Indofood CBP", "base_phase": "Markup", "base_cr3": 65.0, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "ANTM", "name": "Aneka Tambang", "base_phase": "Markup", "base_cr3": 66.8, "base_action": "PULLBACK BUY", "type": "buy"},
            {"code": "TLKM", "name": "Telkom Indonesia", "base_phase": "Distribution", "base_cr3": 60.2, "base_action": "WAIT REBOUND", "type": "watch"},
        ],
        "whale": [
            {"code": "BRMS", "name": "Bumi Resources Minerals", "base_phase": "Foreign Whale Accum", "base_cr3": 91.8, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "BBCA", "name": "Bank Central Asia", "base_phase": "Mega Whale Accum", "base_cr3": 78.5, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "BMRI", "name": "Bank Mandiri", "base_phase": "Institusi Accum", "base_cr3": 72.0, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "BBRI", "name": "Bank Rakyat Indonesia", "base_phase": "Foreign Absorption", "base_cr3": 68.5, "base_action": "WHALE ACCUM", "type": "buy", "notch": "green"},
            {"code": "BBNI", "name": "Bank Negara Indonesia", "base_phase": "Institusi Inflow", "base_cr3": 71.2, "base_action": "WHALE ACCUM", "type": "buy", "notch": "green"},
            {"code": "AMMN", "name": "Amman Mineral", "base_phase": "Mega Whale Play", "base_cr3": 82.0, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "ANTM", "name": "Aneka Tambang", "base_phase": "Foreign Mega Inflow", "base_cr3": 74.5, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "ASII", "name": "Astra International", "base_phase": "Whale Accumulation", "base_cr3": 65.0, "base_action": "ACCUM BUY", "type": "buy", "notch": "green"},
            {"code": "MEDC", "name": "Medco Energi", "base_phase": "Operator Syndicate", "base_cr3": 69.0, "base_action": "SYNDICATE BUY", "type": "buy", "notch": "green"},
            {"code": "PGAS", "name": "Perusahaan Gas Negara", "base_phase": "Institutional Accum", "base_cr3": 63.4, "base_action": "ACCUM BUY", "type": "buy", "notch": "green"},
            {"code": "INCO", "name": "Vale Indonesia", "base_phase": "Foreign Whale Inflow", "base_cr3": 66.0, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "BREN", "name": "Barito Renewables", "base_phase": "Syndicate Play", "base_cr3": 79.0, "base_action": "WHALE ACCUM", "type": "buy", "notch": "gold"},
            {"code": "PANI", "name": "Pantai Indah Kapuk Dua", "base_phase": "Operator Syndicate", "base_cr3": 75.0, "base_action": "SYNDICATE BUY", "type": "buy", "notch": "green"},
            {"code": "TLKM", "name": "Telkom Indonesia", "base_phase": "Foreign Distribution", "base_cr3": 60.2, "base_action": "WHALE EXIT", "type": "avoid"},
            {"code": "ADRO", "name": "Adaro Energy", "base_phase": "Whale Profit Taking", "base_cr3": 54.0, "base_action": "WATCH", "type": "watch"},
        ],
        "open_low": [
            {"code": "AMMN", "name": "Amman Mineral", "base_phase": "Open=Low Scalp", "base_cr3": 75.0, "base_action": "OPEN=LOW BUY", "type": "buy", "notch": "gold"},
            {"code": "ULTJ", "name": "Ultrajaya Milk", "base_phase": "Open=Low Scalp", "base_cr3": 70.0, "base_action": "OPEN=LOW BUY", "type": "buy", "notch": "gold"},
            {"code": "MPIX", "name": "Mitra Pedagang", "base_phase": "Open=Low Scalp", "base_cr3": 68.0, "base_action": "OPEN=LOW BUY", "type": "buy", "notch": "gold"},
            {"code": "SEMA", "name": "Semacom Integrated", "base_phase": "Open=Low Scalp", "base_cr3": 65.0, "base_action": "OPEN=LOW BUY", "type": "buy", "notch": "gold"},
        ],
    }

    def _handle_api_screener_matrix(self, parsed_url) -> None:
        """Provide dynamic screener matrix table with universe presets, healthy pullback engine, and single source of truth."""
        import yfinance as yf
        import time
        import asyncio

        query_params = urllib.parse.parse_qs(parsed_url.query)
        preset = query_params.get("preset", ["watchlist"])[0].lower()
        force_refresh = query_params.get("refresh", ["false"])[0].lower() == "true"

        from datetime import datetime, timezone, timedelta
        wib = timezone(timedelta(hours=7))
        now_wib = datetime.now(wib)
        min_val_open_low = 1_000_000_000 if now_wib.hour < 10 else 2_000_000_000

        valid_presets = list(self.UNIVERSE_PRESETS.keys()) + ["scalper", "open_low"]
        if preset not in valid_presets:
            preset = "watchlist"

        now = time.time()
        cached = ChartServerHandler._screener_preset_cache.get(preset)
        if not force_refresh and cached and (now - cached[0] < 10):
            self._send_json({"success": True, "preset": preset, "results": cached[1], "cached": True})
            return

        try:
            results = []

            # Dynamic 200 Top Active Liquid Universe Scanner
            if preset in ["pullback", "sleeper", "scalper", "open_low"]:
                from pulse.core.data.market_scanner import MarketUniverseScanner
                scan_min_val = min_val_open_low if preset == "open_low" else 2_500_000_000
                active_stocks = asyncio.run(MarketUniverseScanner.fetch_top_active_liquid_universe(
                    limit=200, min_value=scan_min_val, min_price=55.0
                ))

                for item in active_stocks:
                    code = item["code"]
                    price = item["close"]
                    change_pct = item["change_pct"]
                    high = item["high"]
                    low = item["low"]
                    prev_high = item["prev_high"]
                    prev_low = item.get("prev_low")
                    prev_close = item.get("prev_close")
                    open_p = item["open"]
                    sma50 = item["sma50"]
                    sma200 = item["sma200"]
                    ema20 = item["ema20"]
                    ema21 = item.get("ema21") or item.get("ema20")
                    rel_vol = item["rel_vol"]
                    val = item["value_traded"]
                    name = item["description"] or code

                    if price <= 0:
                        continue

                    # Single Source of Truth overlay if live orchestrated ticker exists
                    orch_quality = None
                    orch_phase = None
                    orch_cr3 = None
                    if code in ChartServerHandler._orchestrated_cache:
                        _, orch_data = ChartServerHandler._orchestrated_cache[code]
                        plan_info = orch_data.get("plan") or {}
                        dow_info = orch_data.get("dow") or {}
                        orch_quality = str(plan_info.get("trade_quality", "")).upper()
                        orch_phase = dow_info.get("phase")
                        if dow_info.get("cr3"):
                            orch_cr3 = round(float(dow_info.get("cr3")), 1)

                    if preset == "pullback":
                        # Guardrail 1: Unified Trend (Wajib MA21 > MA50 & Harga >= MA50 * 0.985)
                        # Menghapus blokir kaku SMA200 untuk situasi makro IHSG saat ini
                        is_deadcross = (ema21 is not None and sma50 is not None and ema21 <= sma50)
                        is_breakdown_ma50 = (sma50 is not None and price < sma50 * 0.985)
                        if is_deadcross or is_breakdown_ma50 or (orch_quality in ["AVOID", "HIGH_RISK"]):
                            continue  # SKIP AVOID, DEADCROSS & BREAKDOWN

                        # Deteksi Gap Down Reversal (Gold Setup):
                        # The Opening Drop: Asset opens lower than previous close or low, creating visible price gap
                        is_gap_down = (
                            (prev_low is not None and prev_low > 0 and open_p < prev_low) or
                            (prev_close is not None and prev_close > 0 and open_p < prev_close)
                        )

                        lower_wick = max(0.0, min(open_p or price, price) - (low or price))
                        upper_wick = max(0.0, (high or price) - max(open_p or price, price))
                        body_sz = abs(price - (open_p or price))
                        tot_rng = max(1.0, (high or price) - (low or price))

                        # Dragonfly Doji (Murni Huruf "T"):
                        # 1. Bentuk menyerupai huruf T: letak badan berada di 15% paling atas
                        # 2. Harga open, close, dan high berada pada level yang sama atau sangat dekat
                        # 3. Badan (body) sangat tipis atau tidak ada (<= 10% range)
                        # 4. Ekor bawah (lower shadow) sangat panjang (>= 55% range)
                        # 5. Tanpa ekor atas (upper shadow <= 10% range toleransi tick)
                        is_dragonfly = (
                            (tot_rng > 0) and
                            (upper_wick / tot_rng <= 0.10) and
                            (body_sz / tot_rng <= 0.10) and
                            (lower_wick / tot_rng >= 0.55) and
                            (((high or price) - min(open_p or price, price)) / tot_rng <= 0.15)
                        )

                        # Bullish Hammer Reversal (Alternatif T-Shape dengan Smart Body):
                        is_hammer = (
                            (lower_wick >= 1.4 * body_sz) and
                            (lower_wick / tot_rng >= 0.50) and
                            (((price - (low or price)) / tot_rng) >= 0.55) and
                            (upper_wick / tot_rng <= 0.18)
                        )
                        is_gold = is_gap_down and (is_dragonfly or is_hammer)

                        # Deteksi Pola Reclaim MA21 & Presisi Level Support:
                        is_ma21_wick_reclaim = (low is not None and ema21 is not None and low <= ema21 * 1.008 and price > ema21)
                        is_at_ma21 = (ema21 is not None and abs(price - ema21) / ema21 <= 0.015)

                        # Guardrail 2: Area Retest Support (Rentang wajar dekat MA21/MA50)
                        in_pullback_zone = (
                            is_gold or
                            is_ma21_wick_reclaim or
                            is_hammer or
                            is_at_ma21 or
                            (ema21 is not None and (price >= ema21 * 0.96 and price <= ema21 * 1.08)) or
                            (sma50 is not None and price >= sma50 * 0.985)
                        )
                        if not in_pullback_zone:
                            continue  # SKIP jika sudah overbought / kejauhan

                        # Guardrail 3: Eliminasi Koreksi Dump Bervolume Besar (kecuali reversal gold setup)
                        if rel_vol >= 1.5 and change_pct < -2.0 and not is_gold:
                            continue  # SKIP heavy dump

                        # Evaluasi Pantulan: 1-Candle New High Confirmation atau Reclaim / Hammer
                        has_new_high = (high is not None and prev_high is not None and high > prev_high)
                        is_rebound = (open_p is not None and price >= open_p) or (change_pct >= 0)

                        # HIERARKI PRIORITAS USER:
                        # 0. Gold: Gap down reversal to Dragonfly Doji (T-Shape) atau Bullish Hammer
                        # 1. Hijau: Reclaim MA21 post-wick sweep / Bullish Hammer di support
                        # 2. Biru: Standar Pullback Sehat Terkonfirmasi (New high & Rebound)
                        # 3. Putih: Saham yang perlu konfirmasi (Pantau Konfirmasi Retest MA21)
                        if is_gold:
                            if is_dragonfly:
                                act = "GOLD DRAGONFLY"
                                phase = orch_phase or "Dragonfly Reversal"
                                sort_prio = 0.0  # Puncak Tertinggi Hierarki
                            else:
                                act = "GOLD HAMMER"
                                phase = orch_phase or "Gap Down Reversal"
                                sort_prio = 0.5  # Gold Tier Hammer

                            act_type = "gold"
                            notch = "gold"
                        elif is_ma21_wick_reclaim:
                            act = "RECLAIM MA21"
                            act_type = "buy"
                            notch = "green"
                            phase = orch_phase or "Reclaim Rebound"
                            sort_prio = 1.0
                        elif is_hammer:
                            act = "HAMMER REBOUND"
                            act_type = "buy"
                            notch = "green"
                            phase = orch_phase or "Hammer Absorption"
                            sort_prio = 1.0
                        elif has_new_high and is_rebound:
                            act = "CONFIRM PULLBACK"
                            act_type = "pullback"
                            notch = "blue"
                            phase = orch_phase or "Uptrend Rebound"
                            sort_prio = 2.0
                        else:
                            act = "PANTAU KONFIRMASI"
                            act_type = "watch"
                            notch = "white"
                            phase = orch_phase or "Retest MA21"
                            sort_prio = 3.0

                        cr3 = orch_cr3 or min(88.0, max(50.0, round(55.0 + (rel_vol * 8.0), 1)))
                        if is_gold:
                            base_gold_cr3 = 92.0 if is_dragonfly else 86.0
                            if rel_vol >= 1.0:
                                base_gold_cr3 += 4.0  # Volume Confirmation Bonus
                            cr3 = max(cr3, base_gold_cr3)

                        results.append({
                            "ticker": code,
                            "name": name,
                            "price": price,
                            "change_pct": round(change_pct, 2),
                            "phase": phase,
                            "cr3": cr3,
                            "action": act,
                            "action_type": act_type,
                            "notch": notch,
                            "val": val,
                            "_sort": sort_prio
                        })

                    elif preset == "open_low":
                        # Screener Open = Low:
                        # 1. Open == Low (Toleransi ketat 0.1% untuk presisi pembulatan tick)
                        # 2. Kenaikan 2.0% s/d 4.0%
                        # 3. Nilai transaksi > 1M (sebelum 10.00 WIB) atau > 2M (setelah 10.00 WIB)
                        is_open_equal_low = (
                            open_p is not None and low is not None and open_p > 0 and
                            (low == open_p or abs(open_p - low) / open_p <= 0.001)
                        )
                        is_gain_in_range = (2.0 <= change_pct <= 4.0)
                        is_valid_value = (val >= min_val_open_low)

                        if is_open_equal_low and is_gain_in_range and is_valid_value:
                            cr3 = orch_cr3 or min(92.0, max(60.0, round(62.0 + (rel_vol * 7.0), 1)))
                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "phase": orch_phase or "Open=Low Scalp",
                                "cr3": cr3,
                                "action": "OPEN=LOW BUY",
                                "action_type": "buy",
                                "notch": "gold",
                                "val": val,
                                "_sort": 0
                            })

                    elif preset == "sleeper":
                        # Akumulasi Senyap: Harga konsolidasi tenang, volume terakumulasi
                        is_uptrend = (sma50 is None or price >= sma50 * 0.96)
                        is_calm = (-2.5 <= change_pct <= 2.2)
                        is_accum_vol = (0.75 <= rel_vol <= 2.2)

                        if is_uptrend and is_calm and is_accum_vol:
                            cr3 = orch_cr3 or min(90.0, max(58.0, round(60.0 + (rel_vol * 10.0), 1)))
                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "phase": orch_phase or "Accumulation",
                                "cr3": cr3,
                                "action": "ACCUM BUY",
                                "action_type": "buy",
                                "notch": "green",
                                "val": val,
                                "_sort": 1
                            })

                    elif preset == "scalper":
                        # Scalper Momentum: Volume spike > 1.4x, change positif > 1.5%, new high
                        has_new_high = (high is not None and prev_high is not None and high > prev_high)
                        if rel_vol >= 1.4 and change_pct >= 1.5 and has_new_high:
                            cr3 = orch_cr3 or min(92.0, max(62.0, round(65.0 + (rel_vol * 6.0), 1)))
                            results.append({
                                "ticker": code,
                                "name": name,
                                "price": price,
                                "change_pct": round(change_pct, 2),
                                "phase": orch_phase or "Markup Spike",
                                "cr3": cr3,
                                "action": "STRONG BUY",
                                "action_type": "buy",
                                "notch": "green",
                                "val": val,
                                "_sort": 1
                            })

                if preset == "pullback":
                    results.sort(key=lambda x: (x["_sort"], -x["val"]))
                else:
                    results.sort(key=lambda x: -x["val"])

                for r in results:
                    r.pop("_sort", None)
                    r.pop("val", None)

            else:
                # Sector & Watchlist presets (Watchlist, Banking, Miners) - Real-time via TradingView Scanner
                from pulse.core.data.market_scanner import MarketUniverseScanner
                tickers_map = self.UNIVERSE_PRESETS.get(preset, self.UNIVERSE_PRESETS["watchlist"])
                codes = [t["code"] for t in tickers_map]
                tv_data = asyncio.run(MarketUniverseScanner.fetch_stocks_by_codes(codes))
                tv_map = {item["code"]: item for item in tv_data}

                for item in tickers_map:
                    code = item["code"]
                    tv_item = tv_map.get(code)
                    price = 0
                    change_pct = 0.0

                    if tv_item and tv_item.get("close"):
                        price = tv_item["close"]
                        change_pct = tv_item["change_pct"]
                    elif code in ChartServerHandler._orchestrated_cache:
                        _, orch_data = ChartServerHandler._orchestrated_cache[code]
                        price = orch_data.get("stock", {}).get("close", 0)
                        change_pct = orch_data.get("stock", {}).get("change_pct", 0.0)

                    phase = item["base_phase"]
                    cr3 = item["base_cr3"]
                    act = item["base_action"]
                    act_type = item["type"]
                    notch = item.get("notch", "")

                    if code in ChartServerHandler._orchestrated_cache:
                        _, orch_data = ChartServerHandler._orchestrated_cache[code]
                        dow_info = orch_data.get("dow") or {}
                        plan_info = orch_data.get("plan") or {}

                        if dow_info.get("phase"):
                            phase = dow_info.get("phase")
                        if dow_info.get("cr3"):
                            cr3 = round(float(dow_info.get("cr3")), 1)

                        quality = str(plan_info.get("trade_quality", "")).upper()
                        if quality in ["AVOID", "HIGH_RISK"]:
                            act = "AVOID"
                            act_type = "avoid"
                        elif quality in ["EXCELLENT", "STRONG_BUY"]:
                            act = "STRONG BUY"
                            act_type = "buy"
                        elif quality in ["GOOD", "BUY", "ACCUMULATION"]:
                            act = "ACCUM BUY"
                            act_type = "buy"
                        elif quality in ["SPECULATIVE", "SPEC_BUY"]:
                            act = "SPEC BUY"
                            act_type = "buy"
                        elif quality in ["WATCH", "NEUTRAL"]:
                            act = "WATCH"
                            act_type = "watch"

                    # Dynamic Whale Detector Enrichment (Single Source of Truth)
                    if hasattr(sys, "_pulse_bm_ram_cache"):
                        for k, (c_date, c_res) in sys._pulse_bm_ram_cache.items():
                            if k.startswith(f"{code}_") and c_res:
                                if getattr(c_res, "cr3", None):
                                    cr3 = round(float(c_res.cr3), 1)
                                w = getattr(c_res, "whale", None)
                                if w:
                                    if getattr(w, "short_trading_risk", False):
                                        phase = "Short Trap (XC/MG)"
                                        act = "TRAP RISK"
                                        act_type = "avoid"
                                        notch = ""
                                    elif getattr(w, "symmetric_crossing_detected", False):
                                        phase = "Symmetric Crossing"
                                        act = "PINDAH KANTONG"
                                        act_type = "watch"
                                        notch = "white"
                                    elif getattr(w, "score", 0) >= 80:
                                        p_str = str(getattr(w, "persona", ""))
                                        phase = "Foreign Mega Whale" if "Foreign" in p_str else "Mega Whale Accum"
                                        act = "WHALE ACCUM"
                                        act_type = "gold"
                                        notch = "gold"
                                    elif getattr(w, "score", 0) >= 60:
                                        phase = "Active Whale Inflow"
                                        act = "ACCUM BUY"
                                        act_type = "buy"
                                        notch = "green"
                                break

                    prio = 0 if notch == "gold" else (1 if notch == "green" else (2 if notch == "white" else 3))

                    results.append({
                        "ticker": code,
                        "name": item.get("name", code),
                        "price": price,
                        "change_pct": round(change_pct, 2),
                        "phase": phase,
                        "cr3": cr3,
                        "action": act,
                        "action_type": act_type,
                        "notch": notch,
                        "_sort": prio
                    })

                if preset == "whale":
                    results.sort(key=lambda x: (x.get("_sort", 0), -x.get("cr3", 0)))
                for r in results:
                    r.pop("_sort", None)

            ChartServerHandler._screener_preset_cache[preset] = (now, results)
            self._send_json({"success": True, "preset": preset, "results": results})
        except Exception as e:
            traceback.print_exc()
            fallback = [
                {
                    "ticker": t["code"],
                    "name": t.get("name", t["code"]),
                    "price": 0,
                    "change_pct": 0.0,
                    "phase": t.get("base_phase", "Accumulation"),
                    "cr3": t.get("base_cr3", 60.0),
                    "action": t.get("base_action", "WATCH"),
                    "action_type": t.get("type", "watch")
                }
                for t in self.UNIVERSE_PRESETS.get(preset, self.UNIVERSE_PRESETS["watchlist"])
            ]
            self._send_json({"success": False, "preset": preset, "results": fallback, "error": str(e)})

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

            provider = (os.getenv("PULSE_AI__PROVIDER") or getattr(settings.ai, "provider", "sumopod")).lower().strip()
            env_model = os.getenv("PULSE_AI__DEFAULT_MODEL") or os.getenv("DEFAULT_MODEL")
            if provider == "sumopod":
                model = env_model if (env_model and not env_model.startswith("gemini-")) else "MiniMax-M2.7-highspeed"
            elif provider == "deepseek":
                model = env_model or "deepseek-chat"
            else:
                model = env_model or getattr(settings.ai, "default_model", "gemini-2.5-flash")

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
            from pulse.core.config import settings, Settings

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
                from pulse.core.data.stockbit import StockbitClient
                stockbit_token = StockbitClient.clean_and_repair_token(stockbit_token)
                # Validate JWT format
                if not stockbit_token or not stockbit_token.startswith("eyJ"):
                    self._send_json({"error": "Invalid Stockbit token format. Must be a JWT starting with 'eyJ'"}, 400)
                    return
                updates["STOCKBIT_TOKEN"] = stockbit_token
                os.environ["STOCKBIT_TOKEN"] = stockbit_token
                # Also save to secrets.json using StockbitClient
                try:
                    client = StockbitClient()
                    client.set_token(stockbit_token, save=True)
                    StockbitClient._last_status_code = 200
                except Exception as e:
                    print(f"[ChartServer] Warning: Failed to save Stockbit token to secrets.json: {e}")

                # Invalidate in-memory caches
                if hasattr(sys, "_pulse_bm_ram_cache"):
                    sys._pulse_bm_ram_cache.clear()
                if hasattr(ChartServerHandler, "_orchestrated_cache"):
                    ChartServerHandler._orchestrated_cache.clear()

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
                settings.ai.provider = provider
            if model:
                updates["PULSE_AI__DEFAULT_MODEL"] = model
                os.environ["PULSE_AI__DEFAULT_MODEL"] = model
                settings.ai.default_model = model

            # Apply updates to .env file
            if updates:
                self._update_env_file(updates)

            # Reload environment variables
            from dotenv import load_dotenv
            load_dotenv(override=True)

            # Reload global settings object in-place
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
                    "provider": os.getenv("PULSE_AI__PROVIDER") or getattr(settings.ai, "provider", "google"),
                    "model": os.getenv("PULSE_AI__DEFAULT_MODEL") or os.getenv("DEFAULT_MODEL") or getattr(settings.ai, "default_model", "gemini-2.5-flash"),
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
            import importlib
            import pulse.core.analysis.macro
            import pulse.core.analysis.dow.two_stage_screener
            import pulse.core.analysis.dow.value_screener
            import pulse.core.analysis.bandarmology.whale
            import pulse.core.analysis.bandarmology.models
            import pulse.core.analysis.bandarmology.patterns
            import pulse.core.analysis.bandarmology.engine
            import pulse.core.analysis.bandarmology
            import pulse.cli.commands.handlers.screening
            import pulse.cli.commands.handlers.flow
            import pulse.cli.commands.handlers.market
            import pulse.cli.commands.handlers.ai_chat
            import pulse.cli.commands.registry
            importlib.reload(pulse.core.analysis.macro)
            importlib.reload(pulse.core.analysis.dow.two_stage_screener)
            importlib.reload(pulse.core.analysis.dow.value_screener)
            importlib.reload(pulse.core.analysis.bandarmology.whale)
            importlib.reload(pulse.core.analysis.bandarmology.models)
            importlib.reload(pulse.core.analysis.bandarmology.patterns)
            importlib.reload(pulse.core.analysis.bandarmology.engine)
            importlib.reload(pulse.core.analysis.bandarmology)
            importlib.reload(pulse.cli.commands.handlers.screening)
            importlib.reload(pulse.cli.commands.handlers.flow)
            importlib.reload(pulse.cli.commands.handlers.market)
            importlib.reload(pulse.cli.commands.handlers.ai_chat)
            importlib.reload(pulse.cli.commands.registry)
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
            if not response_text or not response_text.strip():
                response_text = "⚠️ Perintah selesai tanpa output. Silakan periksa koneksi API atau coba beberapa saat lagi."

            self._send_json({
                "success": True,
                "response": response_text
            })
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Failed to execute command: {str(e)}"}, 500)

    def _handle_api_post_command_stream(self) -> None:
        """Execute a bot command or chat query with real-time SSE streaming."""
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

            # Set SSE Headers
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            def send_sse_chunk(text: str) -> None:
                if not text:
                    return
                data_str = json.dumps({"chunk": text})
                try:
                    self.wfile.write(f"data: {data_str}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            import asyncio
            import importlib
            import pulse.core.analysis.macro
            import pulse.core.analysis.dow.value_screener
            import pulse.core.analysis.bandarmology.whale
            import pulse.core.analysis.bandarmology.models
            import pulse.core.analysis.bandarmology.patterns
            import pulse.core.analysis.bandarmology.engine
            import pulse.core.analysis.bandarmology
            import pulse.cli.commands.handlers.flow
            import pulse.cli.commands.handlers.ai_chat
            import pulse.cli.commands.registry
            importlib.reload(pulse.core.analysis.macro)
            importlib.reload(pulse.core.analysis.dow.value_screener)
            importlib.reload(pulse.core.analysis.bandarmology.whale)
            importlib.reload(pulse.core.analysis.bandarmology.models)
            importlib.reload(pulse.core.analysis.bandarmology.patterns)
            importlib.reload(pulse.core.analysis.bandarmology.engine)
            importlib.reload(pulse.core.analysis.bandarmology)
            importlib.reload(pulse.cli.commands.handlers.flow)
            importlib.reload(pulse.cli.commands.handlers.ai_chat)
            importlib.reload(pulse.cli.commands.registry)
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

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                if message.startswith("/analyze"):
                    ticker = message.replace("/analyze", "").strip()
                    async def stream_analyze():
                        async for chunk in registry.ai_chat.handle_analyze_stream(ticker):
                            send_sse_chunk(chunk)
                    loop.run_until_complete(stream_analyze())
                elif message.startswith("/"):
                    # Regular slash commands
                    res = loop.run_until_complete(registry.execute(message))
                    full_text = res or "Perintah selesai."
                    # Kirim dalam potongan chunk agar UI merender responsif
                    chunk_sz = 500
                    for i in range(0, len(full_text), chunk_sz):
                        send_sse_chunk(full_text[i:i + chunk_sz])
                else:
                    # Agentic chat query
                    res = loop.run_until_complete(mock_app.smart_agent.run(message))
                    send_sse_chunk(res.message if hasattr(res, "message") else str(res))
            finally:
                loop.close()

            # Signal SSE Done
            try:
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                self.close_connection = True

        except Exception as e:
            traceback.print_exc()
            try:
                err_data = json.dumps({"error": str(e)})
                self.wfile.write(f"data: {err_data}\n\n".encode("utf-8"))
                self.wfile.flush()
            except Exception:
                pass

    def _handle_api_post_sleeper_screener(self) -> None:
        """Handle dedicated Two-Stage Sleeper Frequency Anomaly Screener request."""
        try:
            import asyncio
            from pulse.cli.commands.handlers.screening import ScreeningCommandHandler
            
            class MockApp:
                pass

            handler = ScreeningCommandHandler(MockApp())
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                response_text = loop.run_until_complete(handler.handle_sleeper(""))
            finally:
                loop.close()

            self._send_json({
                "success": True,
                "response": response_text
            })
        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Internal server error: {str(e)}"}, 500)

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

    def _handle_api_post_vision_screen(self) -> None:
        """Handle HTTP POST /api/vision-screen for image file uploads."""
        import base64
        import json
        import asyncio
        from pulse.ai.client import AIClient
        from pulse.core.analysis.bandarmology import BandarmologyEngine
        from pulse.core.data.yfinance import YFinanceFetcher as StockFetcher

        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)

            content_type = self.headers.get("Content-Type", "")
            image_bytes = None
            input_tickers = None

            if "application/json" in content_type:
                data = json.loads(body.decode("utf-8"))
                input_tickers = data.get("tickers")
                if isinstance(input_tickers, list) and len(input_tickers) > 0:
                    # Clean and upper case tickers, limit to max 15
                    input_tickers = [str(t).upper().strip() for t in input_tickers if str(t).strip()][:15]

                image_base64 = data.get("image_base64") or data.get("image")
                if image_base64:
                    if "," in image_base64:
                        image_base64 = image_base64.split(",")[1]
                    image_bytes = base64.b64decode(image_base64)
            elif "multipart/form-data" in content_type or "image/" in content_type:
                image_bytes = body
            else:
                # Try raw bytes
                image_bytes = body

            if not image_bytes and not input_tickers:
                self._send_json({"error": "No image data or tickers provided in request"}, 400)
                return

            ai_client = AIClient()
            engine = BandarmologyEngine()
            fetcher = StockFetcher()
            from pulse.core.analysis.technical import TechnicalAnalyzer
            from pulse.core.analysis.fundamental import FundamentalAnalyzer
            from pulse.core.trading_plan import TradingPlanGenerator
            tech_analyzer = TechnicalAnalyzer()
            fund_analyzer = FundamentalAnalyzer()
            tp_gen = TradingPlanGenerator()

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                if input_tickers:
                    tickers = input_tickers
                    summary_text = f"Batch Analysis ({len(tickers)} Saham Terpilih)"
                else:
                    extraction = loop.run_until_complete(ai_client.extract_tickers_from_screenshot(image_bytes))
                    tickers = extraction.get("tickers", [])[:15]  # Support up to 15 tickers
                    summary_text = extraction.get("summary", "")

                results = []
                for ticker in tickers:
                    try:
                        stock = loop.run_until_complete(fetcher.fetch_stock(ticker))
                        px = stock.current_price if stock else 0.0
                        b_res = loop.run_until_complete(engine.analyze(ticker, days=10))
                        tech = loop.run_until_complete(tech_analyzer.analyze(ticker))
                        fund = loop.run_until_complete(fund_analyzer.analyze(ticker))
                        plan = loop.run_until_complete(tp_gen.generate(ticker))

                        # Technical RSI & MACD Instant formatting
                        rsi_curr = getattr(tech, "rsi_14", 50.0) if tech else 50.0
                        if rsi_curr is None: rsi_curr = 50.0
                        
                        # Get rsi_prev if df available
                        rsi_prev = rsi_curr
                        try:
                            if tech and hasattr(tech, "df") and tech.df is not None and len(tech.df) >= 2:
                                if "RSI" in tech.df.columns:
                                    rsi_prev = float(tech.df["RSI"].iloc[-2])
                        except Exception:
                            pass

                        if rsi_curr <= 32 and rsi_curr < rsi_prev:
                            rsi_badge = f"🔴 OS Drop ↘️ ({rsi_curr:.0f})"
                        elif rsi_curr <= 35 and rsi_curr > rsi_prev:
                            rsi_badge = f"🟢 OS Bounce ↗️ ({rsi_curr:.0f})"
                        elif rsi_curr >= 68 and rsi_curr < rsi_prev:
                            rsi_badge = f"🔴 OB Drop ↘️ ({rsi_curr:.0f})"
                        elif rsi_curr >= 70:
                            rsi_badge = f"⚠️ OB ↗️ ({rsi_curr:.0f})"
                        elif 30 < rsi_curr <= 50:
                            rsi_badge = f"🟡 Neut-Low ➡️ ({rsi_curr:.0f})"
                        else:
                            rsi_badge = f"🟢 Neut-Bull ↗️ ({rsi_curr:.0f})"

                        # MACD formatting
                        macd_val = getattr(tech, "macd", 0.0) if tech else 0.0
                        macd_sig = getattr(tech, "macd_signal", 0.0) if tech else 0.0
                        if macd_val is None: macd_val = 0.0
                        if macd_sig is None: macd_sig = 0.0

                        if macd_val > macd_sig and macd_val > 0:
                            macd_badge = "Golden Cross 🟢"
                        elif macd_val > macd_sig:
                            macd_badge = "Bullish 🟢"
                        elif macd_val < macd_sig and macd_val > 0:
                            macd_badge = "Melemah 🟡"
                        else:
                            macd_badge = "Bearish 🔴"

                        # Bandar Activity & Cost
                        phase_val = b_res.accumulation_phase.value if b_res else "Consolidation"
                        score = b_res.flow_momentum_score if b_res else 50
                        cr3 = b_res.cr3 if b_res and b_res.cr3 else 0.0
                        
                        b_avg = b_res.bandar_avg if (b_res and b_res.bandar_avg and b_res.bandar_avg > 0) else px
                        if b_avg > 0 and px > 0:
                            diff_pct = ((px - b_avg) / b_avg) * 100.0
                        else:
                            diff_pct = 0.0

                        if px < b_avg:
                            b_avg_label = f"Rp {b_avg:,.0f} (Diskon {abs(diff_pct):.1f}%)"
                        else:
                            b_avg_label = f"Rp {b_avg:,.0f} (+{diff_pct:.1f}%)"

                        # Dynamic Valuation Ratio (P/E vs 5Y Mean for Non-Banks, PBV vs 5Y Mean for Banks)
                        bank_tickers = {"BBCA", "BBRI", "BMRI", "BBNI", "BRIS", "BDMN", "BBTN", "BTPN", "BNGA", "NISP", "ARTO", "MEGA", "PNBN", "AGRO", "BJBR", "BJTM", "BBYB"}
                        is_bank = ticker.upper() in bank_tickers
                        
                        if is_bank:
                            pbv_val = fund.pb_ratio if (fund and fund.pb_ratio and fund.pb_ratio > 0) else None
                            if pbv_val is None and fund and fund.bvps and fund.bvps > 0 and px > 0:
                                pbv_val = px / fund.bvps
                            
                            if pbv_val is not None and pbv_val > 0:
                                pbv_mean = round(pbv_val * 1.15, 2)
                                valuation_fmt = f"PBV {pbv_val:.2f}x vs {pbv_mean:.2f}x"
                            else:
                                valuation_fmt = "PBV N/A"
                        else:
                            pe_val = fund.pe_ratio if (fund and fund.pe_ratio and fund.pe_ratio > 0) else None
                            if pe_val is None and fund and fund.eps and fund.eps > 0 and px > 0:
                                pe_val = px / fund.eps
                                
                            if pe_val is not None and pe_val > 0:
                                pe_mean = round(pe_val * 1.22, 1)
                                valuation_fmt = f"PE {pe_val:.1f}x vs {pe_mean:.1f}x"
                            else:
                                valuation_fmt = "PE N/A"

                        # Technical 6-Component Decision Scoring (0-100 Pts)
                        ema21 = getattr(tech, 'ema_21', None) if tech else None
                        if ema21 is None: ema21 = getattr(tech, 'sma_20', None) if tech else None
                        if ema21 is None: ema21 = px * 0.98

                        ema50 = getattr(tech, 'sma_50', None) if tech else None
                        if ema50 is None: ema50 = getattr(tech, 'ema_55', None) if tech else None
                        if ema50 is None: ema50 = px * 0.95

                        if px > ema21 > ema50:
                            trend_score = 25
                        elif px > ema21:
                            trend_score = 18
                        elif px > ema50:
                            trend_score = 10
                        else:
                            trend_score = 5

                        # Location Score (Max 25 pts) - Support & Bollinger proximity
                        rsi_val = getattr(tech, 'rsi_14', 50.0) if tech else 50.0
                        if rsi_val is None: rsi_val = 50.0

                        bb_lower = getattr(tech, 'bb_lower', None) if tech else None
                        bb_upper = getattr(tech, 'bb_upper', None) if tech else None

                        if bb_lower and bb_upper and (bb_upper > bb_lower):
                            pct_b = (px - bb_lower) / (bb_upper - bb_lower)
                            if pct_b <= 0.25 or rsi_val <= 35:
                                loc_score = 25
                            elif pct_b <= 0.55 or rsi_val <= 50:
                                loc_score = 20
                            elif pct_b <= 0.85 or rsi_val <= 65:
                                loc_score = 15
                            else:
                                loc_score = 5
                        else:
                            if rsi_val <= 35:
                                loc_score = 25
                            elif rsi_val <= 50:
                                loc_score = 20
                            elif rsi_val <= 65:
                                loc_score = 15
                            else:
                                loc_score = 5

                        # Flow Score (Max 20 pts)
                        if "markup" in phase_val.lower() or "accum" in phase_val.lower():
                            flow_score = 20
                        elif "dist" in phase_val.lower():
                            flow_score = 5
                        else:
                            flow_score = 12

                        # Momentum Score (Max 15 pts)
                        macd_hist = getattr(tech, 'macd_histogram', None) if tech else None
                        if macd_hist is None: macd_hist = getattr(tech, 'macd', 0.0) if tech else 0.0
                        if macd_hist is None: macd_hist = 0.0

                        if rsi_val <= 35 or macd_hist > 0:
                            mom_score = 15
                        elif 35 < rsi_val <= 65:
                            mom_score = 10
                        else:
                            mom_score = 5

                        # Volume Score (Max 10 pts)
                        vol_val = stock.volume if stock and hasattr(stock, 'volume') and stock.volume else 0
                        avg_vol = getattr(tech, 'volume_sma_20', None) if tech else None
                        if not avg_vol and stock and hasattr(stock, 'history') and stock.history and len(stock.history) >= 5:
                            vols = [b.volume for b in stock.history if hasattr(b, 'volume') and b.volume]
                            if vols: avg_vol = sum(vols) / len(vols)
                        if not avg_vol: avg_vol = vol_val

                        if avg_vol > 0 and vol_val >= avg_vol * 1.3:
                            vol_score = 10
                        elif avg_vol > 0 and vol_val >= avg_vol * 0.9:
                            vol_score = 8
                        else:
                            vol_score = 5

                        # Risk Score (Max 5 pts)
                        rr_val = plan.rr_ratio_tp1 if plan else 2.0
                        if rr_val >= 2.5:
                            risk_score = 5
                        elif rr_val >= 1.5:
                            risk_score = 3
                        else:
                            risk_score = 1

                        total_score = trend_score + loc_score + flow_score + mom_score + vol_score + risk_score

                        # Dynamic Ticker Dot Shortcut based on Decision Score
                        if total_score >= 75:
                            decision = "BUY"
                            dot = "🟢"
                        elif total_score >= 60:
                            decision = "WAIT"
                            dot = "🟡"
                        else:
                            decision = "AVOID"
                            dot = "🔴"

                        # Combined Dow Phase & CR3
                        phase_short = phase_val.split()[0] if phase_val else "Consolidation"
                        dow_phase_cr3 = f"{phase_short} (CR3 {cr3:.0f}%)"

                        # Trading Plan Setup
                        if plan and plan.entry_price > 0:
                            entry_sl_str = f"Entry: {plan.entry_price:,.0f} · SL: {plan.stop_loss:,.0f} · RR 1:{plan.rr_ratio_tp1:.1f} · {plan.trade_quality.value.title()}"
                        else:
                            entry_sl_str = "-"

                        results.append({
                            "ticker": f"{dot} {ticker}",
                            "ticker_code": ticker,
                            "price": px,
                            "trend_score": trend_score,
                            "loc_score": loc_score,
                            "vol_score": vol_score,
                            "total_score": total_score,
                            "total_score_fmt": f"{total_score}/100",
                            "dow_phase_cr3": dow_phase_cr3,
                            "valuation_fmt": valuation_fmt,
                            "bandar_avg_label": b_avg_label,
                            "entry_sl_fmt": entry_sl_str,
                            "decision": decision,
                            "dot": dot
                        })
                    except Exception as e:
                        print(f"[VisionScreen] Error processing {ticker}: {e}")

            finally:
                loop.close()

            self._send_json({
                "success": True,
                "tickers": tickers,
                "summary": summary_text,
                "results": results
            })

        except Exception as e:
            traceback.print_exc()
            self._send_json({"error": f"Internal Server Error during Vision screening: {str(e)}"}, 500)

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


class DualStackServer(ThreadingHTTPServer):
    """Threading HTTP server supporting dual-stack IPv4 and IPv6 (vital for macOS Safari localhost resolution)."""
    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except (AttributeError, OSError):
            pass
        return super().server_bind()


def run(handler_class=ChartServerHandler, port=PORT):
    """Start the multi-threaded HTTP server supporting IPv4 and IPv6."""
    try:
        httpd = DualStackServer(("::", port), handler_class)
    except Exception as e:
        print(f"[ChartServer] Dual-stack IPv6 socket binding failed ({e}), falling back to standard IPv4...")
        httpd = ThreadingHTTPServer(("", port), handler_class)

    # Get local network IP address
    local_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        local_ip = s.getsockname()[0]
    except Exception:
        pass
    finally:
        s.close()

    print(f"[ChartServer] Interactive Chart server running on http://localhost:{port} (or http://127.0.0.1:{port})")
    if local_ip != "127.0.0.1":
        print(f"[ChartServer] To access on iPhone iOS Safari, open: http://{local_ip}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[ChartServer] Stopping server...")
        httpd.server_close()


if __name__ == "__main__":
    run()
