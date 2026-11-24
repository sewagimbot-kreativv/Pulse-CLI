"""Regresi pemindai volume-surge 20D untuk Screener Matrix."""

import pandas as pd

import pulse.core.data.market_scanner as scanner
from pulse.core.data.market_scanner import MarketUniverseScanner


def _tv_row(code="SURGE", rel=3.0):
    d = [None] * 16
    d[0] = code
    d[1] = 1000.0
    d[2] = 2.5
    d[3] = 1050.0
    d[4] = 1010.0
    d[5] = 975.0
    d[6] = 980.0
    d[7] = 900.0
    d[8] = 800.0
    d[9] = 950.0
    d[10] = rel
    d[11] = 5_000_000_000.0
    d[12] = "Surge Co"
    d[13] = 970.0
    d[14] = 965.0
    d[15] = 1
    return {"d": d}


class _Resp:
    status_code = 200

    def __init__(self, rows):
        self._rows = rows

    def json(self):
        return {"data": self._rows}


class _Client:
    def __init__(self, rows):
        self._rows = rows

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        return _Resp(self._rows)


def _frame(last_volume):
    vols = [1_000_000.0] * 20 + [last_volume]
    return pd.DataFrame({"volume": vols})


async def test_volume_surge_20d_menemukan_saham(monkeypatch):
    from pulse.core.data.yfinance import YFinanceFetcher

    monkeypatch.setattr(scanner.httpx, "AsyncClient", lambda *a, **k: _Client([_tv_row()]))

    async def _no_suspend(*args, **kwargs):
        return set()

    monkeypatch.setattr(MarketUniverseScanner, "get_idx_suspended_tickers", _no_suspend)
    monkeypatch.setattr(YFinanceFetcher, "get_history_df", lambda self, t, period="1y": _frame(3_000_000))

    rows = await MarketUniverseScanner.fetch_volume_surge_20d(limit=5, min_ratio=2.0)
    assert len(rows) == 1
    assert rows[0]["code"] == "SURGE"
    assert rows[0]["source"] == "VOLUME_SURGE_20D"
    assert rows[0]["volume_ratio_20d"] > 2.0
    assert rows[0]["rel_vol"] == rows[0]["volume_ratio_20d"]


async def test_volume_surge_20d_menolak_di_bawah_ambang(monkeypatch):
    from pulse.core.data.yfinance import YFinanceFetcher

    monkeypatch.setattr(scanner.httpx, "AsyncClient", lambda *a, **k: _Client([_tv_row()]))

    async def _no_suspend(*args, **kwargs):
        return set()

    monkeypatch.setattr(MarketUniverseScanner, "get_idx_suspended_tickers", _no_suspend)
    monkeypatch.setattr(YFinanceFetcher, "get_history_df", lambda self, t, period="1y": _frame(1_500_000))

    rows = await MarketUniverseScanner.fetch_volume_surge_20d(limit=5, min_ratio=2.0)
    assert rows == []
