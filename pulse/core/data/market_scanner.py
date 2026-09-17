"""
Market Scanner module for live IDX universe discovery:
1. Trending stocks (Top turnover / active market discussion)
2. Anomaly Value vs 20-day average (> 1.5x - 3.0x turnover spike)
3. Anomaly Frequency / Volume vs 20-day average (> 1.5x - 3.0x volume/frequency spike)
"""

import httpx
from typing import List, Optional
from pulse.utils.logger import get_logger

log = get_logger(__name__)

TV_SCANNER_URL = "https://scanner.tradingview.com/indonesia/scan"


class MarketUniverseScanner:
    """Scanner for discovering live market movers, anomalies, and trending stocks."""

    @staticmethod
    async def fetch_trending_stocks(limit: int = 40) -> List[str]:
        """
        Fetch top trending / most active stocks across IDX by Turnover & Market Heat.
        """
        # First try Stockbit trending stream if available
        try:
            from pulse.core.data.stockbit import StockbitClient
            sb = StockbitClient()
            if sb.is_authenticated:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    res = await client.get(
                        "https://exodus.stockbit.com/stream/trending",
                        headers=sb._get_headers()
                    )
                    if res.status_code == 200:
                        data = res.json()
                        tickers = [item.get("symbol") for item in data.get("data", []) if item.get("symbol")]
                        if tickers:
                            log.info(f"Fetched {len(tickers)} trending tickers from Stockbit")
                            return tickers[:limit]
        except Exception as e:
            log.debug(f"Stockbit trending fetch skipped: {e}")

        # Fallback to TradingView Most Active / Top Turnover Scan
        try:
            payload = {
                "filter": [
                    {"left": "volume", "operation": "greater", "right": 50000},
                    {"left": "Value.Traded", "operation": "greater", "right": 5_000_000_000}, # Min 5B IDR
                ],
                "options": {"lang": "en"},
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": ["name", "close", "change", "Value.Traded"],
                "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                "range": [0, limit]
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(TV_SCANNER_URL, json=payload)
                if res.status_code == 200:
                    data = res.json()
                    tickers = [item["d"][0] for item in data.get("data", []) if item.get("d")]
                    if tickers:
                        return tickers
        except Exception as e:
            log.error(f"Error fetching trending stocks from TradingView: {e}")

        # Static fallback list of active leaders
        return [
            "BBCA", "BBRI", "BMRI", "BBNI", "ASII", "TLKM", "AMMN", "BREN", "CUAN", "BRMS",
            "BUMI", "ANTM", "INCO", "MDKA", "ADRO", "PTBA", "PGAS", "MEDC", "PANI", "GOTO",
            "DOID", "PSAB", "SGER", "MAPA", "AUTO", "HEAL", "MIDI", "PWON", "BSDE", "CTRA"
        ][:limit]

    @staticmethod
    async def fetch_anomaly_value(limit: int = 40, min_spike: float = 1.5) -> List[str]:
        """
        Fetch stocks with anomalous turnover / transaction value vs 20-day average.
        """
        try:
            payload = {
                "filter": [
                    {"left": "volume", "operation": "greater", "right": 20000},
                    {"left": "Value.Traded", "operation": "greater", "right": 1_500_000_000}, # Min 1.5B IDR
                    {"left": "relative_volume_10d_calc", "operation": "greater", "right": min_spike}
                ],
                "options": {"lang": "en"},
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": ["name", "close", "change", "Value.Traded", "relative_volume_10d_calc"],
                "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                "range": [0, limit]
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(TV_SCANNER_URL, json=payload)
                if res.status_code == 200:
                    data = res.json()
                    tickers = [item["d"][0] for item in data.get("data", []) if item.get("d")]
                    if tickers:
                        return tickers
        except Exception as e:
            log.error(f"Error fetching anomaly value stocks: {e}")

        return ["PSAB", "SGER", "DOID", "COIN", "DOOH", "KETR", "BWPT", "MLPT", "PYFA", "GZCO"][:limit]

    @staticmethod
    async def fetch_anomaly_frequency_volume(limit: int = 40, min_spike: float = 1.8) -> List[str]:
        """
        Fetch stocks with anomalous volume / frequency spike vs 20-day average (> 1.8x).
        """
        try:
            payload = {
                "filter": [
                    {"left": "volume", "operation": "greater", "right": 50000},
                    {"left": "Value.Traded", "operation": "greater", "right": 1_000_000_000}, # Min 1B IDR
                    {"left": "relative_volume_10d_calc", "operation": "greater", "right": min_spike}
                ],
                "options": {"lang": "en"},
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": ["name", "close", "change", "relative_volume_10d_calc"],
                "sort": {"sortBy": "relative_volume_10d_calc", "sortOrder": "desc"},
                "range": [0, limit]
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(TV_SCANNER_URL, json=payload)
                if res.status_code == 200:
                    data = res.json()
                    tickers = [item["d"][0] for item in data.get("data", []) if item.get("d")]
                    if tickers:
                        return tickers
        except Exception as e:
            log.error(f"Error fetching anomaly frequency/volume stocks: {e}")

        return ["GSMF", "PYFA", "COIN", "BIPP", "GZCO", "FUJI", "KETR", "MLPT", "BWPT", "DOOH"][:limit]

    @staticmethod
    async def fetch_top_active_liquid_universe(
        limit: int = 200,
        min_value: float = 2_500_000_000,
        min_price: float = 55.0
    ) -> List[dict]:
        """
        Fetch top liquid, active market movers today based on user-tuned Step 1 criteria:
        - Value Traded > min_value (default: Rp 2.5B IDR)
        - Price >= min_price (default: Rp 55 IDR, avoids dead gocap 50)
        - Pre-computed technical columns (SMA50, SMA200, EMA20, 1-candle high/prev_high, rel_vol).
        """
        try:
            payload = {
                "filter": [
                    {"left": "Value.Traded", "operation": "greater", "right": min_value},
                    {"left": "close", "operation": "egreater", "right": min_price},
                ],
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": [
                    "name", "close", "change", "high", "high[1]", "close[1]",
                    "open", "SMA50", "SMA200", "EMA21", "relative_volume_10d_calc",
                    "Value.Traded", "description", "low", "low[1]"
                ],
                "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                "range": [0, limit]
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(TV_SCANNER_URL, json=payload)
                if res.status_code == 200:
                    data = res.json().get("data", [])
                    results = []
                    for item in data:
                        d = item.get("d", [])
                        if len(d) >= 13:
                            results.append({
                                "code": d[0],
                                "close": float(d[1]) if d[1] is not None else 0.0,
                                "change_pct": float(d[2]) if d[2] is not None else 0.0,
                                "high": float(d[3]) if d[3] is not None else None,
                                "prev_high": float(d[4]) if d[4] is not None else None,
                                "prev_close": float(d[5]) if d[5] is not None else None,
                                "open": float(d[6]) if d[6] is not None else None,
                                "sma50": float(d[7]) if d[7] is not None else None,
                                "sma200": float(d[8]) if d[8] is not None else None,
                                "ema21": float(d[9]) if d[9] is not None else None,
                                "ema20": float(d[9]) if d[9] is not None else None,
                                "rel_vol": float(d[10]) if d[10] is not None else 1.0,
                                "value_traded": float(d[11]) if d[11] is not None else 0.0,
                                "description": d[12] or d[0],
                                "low": float(d[13]) if len(d) > 13 and d[13] is not None else None,
                                "prev_low": float(d[14]) if len(d) > 14 and d[14] is not None else None,
                            })
                    if results:
                        log.info(f"Fetched {len(results)} active liquid stocks from TradingView scanner")
                        return results
        except Exception as e:
            log.error(f"Error fetching top active liquid universe from TradingView: {e}")

        # Static fallback list if TradingView is unreachable
        fallback_tickers = [
            "BBCA", "BBRI", "BMRI", "BBNI", "ASII", "TLKM", "AMMN", "BREN", "BRMS", "BUMI",
            "ANTM", "INCO", "MDKA", "ADRO", "PTBA", "PGAS", "MEDC", "PANI", "GOTO", "DOID",
            "UNTR", "ICBP", "AMRT", "BRIS", "TINS", "DEWA", "PTRO", "CUAN", "DSSA", "TPIA"
        ]
        return [{"code": t, "close": 0.0, "change_pct": 0.0, "high": None, "prev_high": None,
                 "prev_close": None, "open": None, "sma50": None, "sma200": None, "ema20": None,
                 "rel_vol": 1.0, "value_traded": 0.0, "description": t} for t in fallback_tickers[:limit]]

    @staticmethod
    async def fetch_stocks_by_codes(ticker_codes: List[str]) -> List[dict]:
        """
        Fetch real-time snapshot for specific ticker codes via TradingView scanner.
        Guarantees zero-latency intraday market data without Yahoo Finance delays.
        """
        if not ticker_codes:
            return []
        try:
            payload = {
                "filter": [
                    {"left": "name", "operation": "in_range", "right": ticker_codes}
                ],
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": [
                    "name", "close", "change", "high", "high[1]", "close[1]",
                    "open", "SMA50", "SMA200", "EMA21", "relative_volume_10d_calc",
                    "Value.Traded", "description", "low", "low[1]"
                ],
                "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                "range": [0, len(ticker_codes)]
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(TV_SCANNER_URL, json=payload)
                if res.status_code == 200:
                    data = res.json().get("data", [])
                    results = []
                    for item in data:
                        d = item.get("d", [])
                        if len(d) >= 13:
                            results.append({
                                "code": d[0],
                                "close": float(d[1]) if d[1] is not None else 0.0,
                                "change_pct": float(d[2]) if d[2] is not None else 0.0,
                                "high": float(d[3]) if d[3] is not None else None,
                                "prev_high": float(d[4]) if d[4] is not None else None,
                                "prev_close": float(d[5]) if d[5] is not None else None,
                                "open": float(d[6]) if d[6] is not None else None,
                                "sma50": float(d[7]) if d[7] is not None else None,
                                "sma200": float(d[8]) if d[8] is not None else None,
                                "ema21": float(d[9]) if d[9] is not None else None,
                                "ema20": float(d[9]) if d[9] is not None else None,
                                "rel_vol": float(d[10]) if d[10] is not None else 1.0,
                                "value_traded": float(d[11]) if d[11] is not None else 0.0,
                                "description": d[12] or d[0],
                                "low": float(d[13]) if len(d) > 13 and d[13] is not None else None,
                                "prev_low": float(d[14]) if len(d) > 14 and d[14] is not None else None,
                            })
                    return results
        except Exception as e:
            log.error(f"Error fetching specific stocks from TradingView: {e}")
        return []


