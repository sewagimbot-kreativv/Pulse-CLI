"""yfinance data fetcher for Indonesian stocks."""


import time
from typing import Any

import pandas as pd
import yfinance as yf

from pulse.core.models import OHLCV, FundamentalData, StockData
from pulse.utils.logger import get_logger

log = get_logger(__name__)


class YFinanceFetcher:
    """Fetch stock data from yfinance for IDX stocks."""

    # Indonesian market indices mapping
    INDEX_MAPPING = {
        "IHSG": ("^JKSE", "IDX Composite"),
        "LQ45": ("^JKLQ45", "IDX LQ45"),
        "IDX30": ("^JKIDX30", "IDX30"),
        "JII": ("^JKII", "Jakarta Islamic Index"),
        "KOMPAS100": ("^JKSE", "Kompas 100"),  # fallback to IHSG
    }

    def __init__(self, suffix: str = ".JK"):
        """
        Initialize yfinance fetcher.
        
        Args:
            suffix: Ticker suffix for IDX (default: .JK)
        """
        self.suffix = suffix
        # E2: memo TTL di instance. Fetcher sudah dibagikan (E11), jadi cache
        # ini otomatis dipakai ulang lintas kandidat tanpa diskcache/dependensi.
        self._memo: dict[str, tuple[float, Any]] = {}
        self._MISS = object()

    def _memo_get(self, key: str, ttl: float) -> Any:
        hit = self._memo.get(key)
        if hit is None:
            return self._MISS
        ts, value = hit
        if time.monotonic() - ts < ttl:
            return value
        return self._MISS

    def _memo_set(self, key: str, value: Any) -> Any:
        if len(self._memo) > 200:
            self._memo.clear()
        self._memo[key] = (time.monotonic(), value)
        return value

    def _format_ticker(self, ticker: str) -> str:
        """Format ticker with IDX suffix."""
        ticker = ticker.upper().strip()

        # Check if it's an index
        if ticker in self.INDEX_MAPPING:
            return self.INDEX_MAPPING[ticker][0]

        # Don't add suffix to indices starting with ^, or global indicators containing '=' or other market suffixes (e.g. .L)
        if ticker.startswith("^") or "=" in ticker or ("." in ticker and not ticker.endswith(self.suffix)):
            return ticker

        if not ticker.endswith(self.suffix):
            return f"{ticker}{self.suffix}"
        return ticker

    def _clean_ticker(self, ticker: str) -> str:
        """Remove suffix from ticker."""
        if ticker.endswith(self.suffix):
            return ticker[:-len(self.suffix)]
        return ticker

    def get_ohlcv_with_retry(
        self,
        ticker: str,
        period: str = "60d",
        interval: str = "15m",
        retries: int = 2,
        backoff: float = 0.35,
    ) -> pd.DataFrame | None:
        """Satu jalur fetch OHLCV untuk chart, dengan retry ringan.

        Memakai ``_format_ticker`` yang sama dengan seluruh modul dan
        menurunkan kolom ke lowercase seperti ``get_history_df``. Yahoo sering
        membalas DataFrame kosong saat kena throttle (bukan exception), jadi
        kegagalan dikembalikan sebagai ``None`` agar caller bisa mencoba
        interval fallback tanpa duplikasi penanganan error.
        """
        formatted = self._format_ticker(ticker)
        attempts = max(1, int(retries))
        last_reason = "empty"
        for attempt in range(attempts):
            try:
                hist = yf.Ticker(formatted).history(period=period, interval=interval)
                if hist is None or getattr(hist, "empty", True):
                    last_reason = "empty"
                else:
                    frame = hist.copy()
                    frame.columns = [str(c).lower() for c in frame.columns]
                    return frame
            except Exception as exc:  # pragma: no cover - jaringan/throttle
                last_reason = str(exc)
            if attempt + 1 < attempts:
                time.sleep(backoff * (2 ** attempt))

        log.debug(
            "Chart OHLCV tidak tersedia untuk %s (%s/%s): %s",
            formatted, period, interval, last_reason,
        )
        return None

    def symbol_exists(self, ticker: str) -> bool | None:
        """Bedakan "salah ticker/delisted" vs "throttle" saat frame history kosong.

        ``history()`` membalas DataFrame kosong untuk KEDUA kasus tanpa metadata
        pembeda (attrs kosong di yfinance 1.5.2). Endpoint quote (``fast_info``)
        tetap bisa membedakan: simbol tak dikenal memicu ``KeyError`` saat
        evaluasinya (payload quote kosong, mis. typo MBMBA vs MBMA), sedangkan
        throttle memicu ``YFRateLimitError``. Dipakai HANYA di jalur gagal —
        satu request tambahan, bukan di jalur panas.

        Returns:
            True  -> simbol dikenal; kegagalan tadi adalah throttle/limit.
            False -> simbol tidak ditemukan (salah ketik / delisted).
            None  -> tidak konklusif (network/limit saat cek); caller wajib
                     memakai pesan generik, bukan menuduh ticker salah.
        """
        from yfinance.exceptions import (
            YFPricesMissingError,
            YFRateLimitError,
            YFTickerMissingError,
        )

        formatted = self._format_ticker(ticker)
        try:
            info = yf.Ticker(formatted).fast_info
            _ = info.currency  # picu evaluasi lazy; KeyError jika tak dikenal
            return True
        except (KeyError, YFTickerMissingError, YFPricesMissingError):
            return False
        except YFRateLimitError:
            return None
        except Exception:  # pragma: no cover - jaringan/throttle
            return None

    async def fetch_stock(
        self,
        ticker: str,
        period: str = "3mo",
    ) -> StockData | None:
        """
        Fetch stock data for a ticker.
        
        Args:
            ticker: Stock ticker (e.g., "BBCA")
            period: Historical data period (1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max)
            
        Returns:
            StockData object or None if failed
        """
        formatted_ticker = self._format_ticker(ticker)
        clean_ticker = self._clean_ticker(ticker)
        cache_key = f"stock:{formatted_ticker}:{period}"
        cached = self._memo_get(cache_key, 60.0)
        if cached is not self._MISS:
            return cached

        try:
            log.debug(f"Fetching {formatted_ticker} from yfinance...")

            stock = yf.Ticker(formatted_ticker)

            # Get historical data — eksplisit auto_adjust agar konsisten dengan
            # jalur 15m dan fetch_index (C5, audit 2026-11).
            hist = stock.history(period=period, auto_adjust=True)

            if hist.empty:
                log.warning(f"No data found for {ticker}")
                return None

            # Get stock info
            info = stock.info or {}

            # Convert history to OHLCV list
            history: list[OHLCV] = []
            for date, row in hist.iterrows():
                history.append(OHLCV(
                    date=date.to_pydatetime(),
                    open=float(row.get("Open", 0)),
                    high=float(row.get("High", 0)),
                    low=float(row.get("Low", 0)),
                    close=float(row.get("Close", 0)),
                    volume=int(row.get("Volume", 0)),
                ))

            # Get latest data
            latest = history[-1] if history else None
            prev = history[-2] if len(history) > 1 else None

            current_price = latest.close if latest else 0.0
            previous_close = prev.close if prev else current_price
            change = current_price - previous_close
            change_percent = (change / previous_close * 100) if previous_close else 0.0

            # Calculate 52-week high/low
            week_52_data = hist.tail(252) if len(hist) >= 252 else hist
            week_52_high = float(week_52_data["High"].max()) if not week_52_data.empty else 0.0
            week_52_low = float(week_52_data["Low"].min()) if not week_52_data.empty else 0.0

            result = StockData(
                ticker=clean_ticker,
                name=info.get("longName") or info.get("shortName"),
                sector=info.get("sector"),
                industry=info.get("industry"),
                current_price=current_price,
                previous_close=previous_close,
                change=change,
                change_percent=change_percent,
                volume=latest.volume if latest else 0,
                avg_volume=int(info.get("averageVolume", 0)),
                day_low=latest.low if latest else 0.0,
                day_high=latest.high if latest else 0.0,
                week_52_low=week_52_low,
                week_52_high=week_52_high,
                market_cap=info.get("marketCap"),
                shares_outstanding=info.get("sharesOutstanding"),
                history=history,
            )
            return self._memo_set(cache_key, result)

        except Exception as e:
            log.error(f"Error fetching {ticker}: {e}")
            return None

    async def fetch_fundamentals(self, ticker: str) -> FundamentalData | None:
        """
        Fetch fundamental data for a ticker.
        
        Args:
            ticker: Stock ticker
            
        Returns:
            FundamentalData object or None if failed
        """
        formatted_ticker = self._format_ticker(ticker)
        clean_ticker = self._clean_ticker(ticker)

        try:
            stock = yf.Ticker(formatted_ticker)
            info = stock.info or {}

            if not info:
                return None

            return FundamentalData(
                ticker=clean_ticker,
                pe_ratio=info.get("trailingPE") or info.get("forwardPE"),
                pb_ratio=info.get("priceToBook"),
                ps_ratio=info.get("priceToSalesTrailing12Months"),
                peg_ratio=info.get("pegRatio"),
                ev_ebitda=info.get("enterpriseToEbitda"),
                roe=info.get("returnOnEquity", 0) * 100 if info.get("returnOnEquity") else None,
                roa=info.get("returnOnAssets", 0) * 100 if info.get("returnOnAssets") else None,
                npm=info.get("profitMargins", 0) * 100 if info.get("profitMargins") else None,
                opm=info.get("operatingMargins", 0) * 100 if info.get("operatingMargins") else None,
                gpm=info.get("grossMargins", 0) * 100 if info.get("grossMargins") else None,
                eps=info.get("trailingEps"),
                bvps=info.get("bookValue"),
                dps=info.get("dividendRate"),
                revenue_growth=info.get("revenueGrowth", 0) * 100 if info.get("revenueGrowth") else None,
                earnings_growth=info.get("earningsGrowth", 0) * 100 if info.get("earningsGrowth") else None,
                debt_to_equity=info.get("debtToEquity"),
                current_ratio=info.get("currentRatio"),
                quick_ratio=info.get("quickRatio"),
                dividend_yield=info.get("dividendYield", 0) * 100 if info.get("dividendYield") else None,
                payout_ratio=info.get("payoutRatio", 0) * 100 if info.get("payoutRatio") else None,
                market_cap=info.get("marketCap"),
                enterprise_value=info.get("enterpriseValue"),
            )

        except Exception as e:
            log.error(f"Error fetching fundamentals for {ticker}: {e}")
            return None

    async def fetch_multiple(
        self,
        tickers: list[str],
        period: str = "3mo",
    ) -> list[StockData]:
        """
        Fetch data for multiple tickers.
        
        Args:
            tickers: List of stock tickers
            period: Historical data period
            
        Returns:
            List of StockData objects
        """
        results = []

        for ticker in tickers:
            data = await self.fetch_stock(ticker, period)
            if data:
                results.append(data)

        return results

    async def fetch_history(
        self,
        ticker: str,
        period: str = "3mo",
    ) -> pd.DataFrame | None:
        """
        Fetch historical data as DataFrame (async wrapper).
        
        Args:
            ticker: Stock ticker
            period: Historical data period
            
        Returns:
            DataFrame with OHLCV data
        """
        return self.get_history_df(ticker, period)

    def get_intraday_df(self, ticker: str, period: str = "60d", interval: str = "15m") -> pd.DataFrame | None:
        """
        Ambil data intraday (default 15m, ~60 hari) untuk analisa SMC price-action.

        Sumber tunggal data intraday (dipakai gate SMC & settlement jurnal).
        Kolom diturunkan ke lowercase agar konsisten dengan get_history_df.
        """
        formatted_ticker = self._format_ticker(ticker)
        cache_key = f"intra:{formatted_ticker}:{period}:{interval}"
        cached = self._memo_get(cache_key, 300.0)
        if cached is not self._MISS:
            return cached
        try:
            hist = yf.download(
                tickers=formatted_ticker,
                period=period,
                interval=interval,
                progress=False,
                # Sama dengan jalur harian: harga disesuaikan corporate action.
                auto_adjust=True,
            )
            if hist is None or hist.empty:
                return None
            if isinstance(hist.columns, pd.MultiIndex):
                hist.columns = [c[0] for c in hist.columns]
            hist.columns = [str(c).lower() for c in hist.columns]
            return self._memo_set(cache_key, hist)
        except Exception as e:
            log.debug(f"Error fetching intraday {interval} for {ticker}: {e}")
            return None

    def get_history_df(self, ticker: str, period: str = "1y") -> pd.DataFrame | None:
        """
        Get historical data as pandas DataFrame (for technical analysis).
        
        Args:
            ticker: Stock ticker
            period: Historical data period
            
        Returns:
            DataFrame with OHLCV data
        """
        formatted_ticker = self._format_ticker(ticker)
        cache_key = f"hist:{formatted_ticker}:{period}"
        cached = self._memo_get(cache_key, 300.0)
        if cached is not self._MISS:
            return cached

        try:
            stock = yf.Ticker(formatted_ticker)
            hist = stock.history(period=period, auto_adjust=True)

            if hist.empty:
                return None

            # Ensure column names are lowercase for ta library
            hist.columns = hist.columns.str.lower()

            return self._memo_set(cache_key, hist)

        except Exception as e:
            log.error(f"Error fetching history for {ticker}: {e}")
            return None

    async def fetch_index(
        self,
        index_name: str,
        period: str = "3mo",
    ) -> StockData | None:
        """
        Fetch market index data (IHSG, LQ45, IDX30, etc).
        
        Args:
            index_name: Index name (IHSG, LQ45, IDX30, JII)
            period: Historical data period
            
        Returns:
            StockData object with index data, or None if failed
        """
        index_name = index_name.upper().strip()

        # Map index name to yfinance ticker
        if index_name in self.INDEX_MAPPING:
            yf_ticker, display_name = self.INDEX_MAPPING[index_name]
        elif index_name.startswith("^"):
            yf_ticker = index_name
            display_name = index_name
        else:
            log.warning(f"Unknown index: {index_name}")
            return None

        try:
            log.debug(f"Fetching index {yf_ticker} from yfinance...")

            stock = yf.Ticker(yf_ticker)

            # Get historical data (auto_adjust eksplisit, sama dengan saham)
            hist = stock.history(period=period, auto_adjust=True)

            if hist.empty:
                log.warning(f"No data found for index {index_name}")
                return None

            # Get index info
            info = stock.info or {}

            # Convert history to OHLCV list
            history: list[OHLCV] = []
            for date, row in hist.iterrows():
                history.append(OHLCV(
                    date=date.to_pydatetime(),
                    open=float(row.get("Open", 0)),
                    high=float(row.get("High", 0)),
                    low=float(row.get("Low", 0)),
                    close=float(row.get("Close", 0)),
                    volume=int(row.get("Volume", 0)),
                ))

            # Get latest data
            latest = history[-1] if history else None
            prev = history[-2] if len(history) > 1 else None

            current_price = latest.close if latest else 0.0
            previous_close = prev.close if prev else current_price
            change = current_price - previous_close
            change_percent = (change / previous_close * 100) if previous_close else 0.0

            # Calculate 52-week high/low
            week_52_data = hist.tail(252) if len(hist) >= 252 else hist
            week_52_high = float(week_52_data["High"].max()) if not week_52_data.empty else 0.0
            week_52_low = float(week_52_data["Low"].min()) if not week_52_data.empty else 0.0

            return StockData(
                ticker=index_name,
                name=display_name,
                sector="Index",
                industry="Market Index",
                current_price=current_price,
                previous_close=previous_close,
                change=change,
                change_percent=change_percent,
                volume=latest.volume if latest else 0,
                avg_volume=int(info.get("averageVolume", 0)),
                day_low=latest.low if latest else 0.0,
                day_high=latest.high if latest else 0.0,
                week_52_low=week_52_low,
                week_52_high=week_52_high,
                market_cap=None,
                shares_outstanding=None,
                history=history,
            )

        except Exception as e:
            log.error(f"Error fetching index {index_name}: {e}")
            return None
