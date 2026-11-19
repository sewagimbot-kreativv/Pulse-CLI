"""Data fetching and processing modules.

CATATAN PENTING (anti-deadlock):
Modul ini sengaja TIDAK mengimpor StockbitClient/DataCache secara langsung.
Server web berjalan di ThreadingHTTPServer, dan impor langsung di sini membuat
`import pulse.core.data.market_scanner` dari thread berbeda memicu inisialisasi
parent package secara bersamaan -> _DeadlockError pada _ModuleLock('...stockbit').

Impor dilakukan lazy lewat __getattr__ (PEP 562) sehingga aman dari thread mana pun.
"""

__all__ = [
    "YFinanceFetcher",
    "StockbitClient",
    "DataCache",
]


def __getattr__(name: str):
    """Lazy import atribut publik agar tidak memicu deadlock module lock."""
    if name == "YFinanceFetcher":
        from pulse.core.data.yfinance import YFinanceFetcher
        return YFinanceFetcher
    if name == "StockbitClient":
        from pulse.core.data.stockbit import StockbitClient
        return StockbitClient
    if name == "DataCache":
        from pulse.core.data.cache import DataCache
        return DataCache
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

