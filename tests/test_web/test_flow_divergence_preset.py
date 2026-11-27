"""Regresi preset Flow Bullish Divergence pengganti Watchlist Utama.

Menjaga tiga kontrak: preset baru diterima API, watchlist lama tetap hidup
untuk rail, dan seleksi memakai SATU definisi flow kanonik (ABSORPTION).
"""

import asyncio
import urllib.parse

import pandas as pd
import pytest

import pulse.web.server as server
from pulse.core.analysis.flow_divergence_scanner import scan_bullish_flow_divergence
from pulse.core.data.yfinance import YFinanceFetcher


@pytest.fixture
def matrix_api(monkeypatch):
    """Handler matrix tanpa komputasi berat; kembalikan payload yang dikirim."""
    monkeypatch.setattr(
        server.ChartServerHandler,
        "_compute_screener_preset_results",
        lambda self, preset: [],
    )
    handler = object.__new__(server.ChartServerHandler)
    sent = {}
    handler._send_json = lambda payload: sent.update(payload)

    def call(preset):
        url = urllib.parse.urlparse(
            f"/api/screener/matrix?preset={preset}&refresh=true"
        )
        handler._handle_api_screener_matrix(url)
        return sent.copy()

    return call


def test_flow_bullish_diterima_api(matrix_api):
    payload = matrix_api("flow_bullish")
    assert payload["success"] is True
    assert payload["preset"] == "flow_bullish"


def test_watchlist_preset_masih_dipakai_rail(matrix_api):
    """Rail watchlist arch masih fetch preset=watchlist meski opsi dropdown hilang."""
    payload = matrix_api("watchlist")
    assert payload["success"] is True
    assert payload["preset"] == "watchlist"
    assert "watchlist" in server.ChartServerHandler.UNIVERSE_PRESETS


def _frame(prices, volumes):
    return pd.DataFrame(
        {
            "open": prices,
            "high": [p + 2.0 for p in prices],
            "low": [p - 4.0 for p in prices],
            "close": prices,
            "volume": volumes,
        }
    )


def test_scan_hanya_memilih_absorpsi_kanonik(monkeypatch):
    # Harga turun + volume naik + close tidak di dasar -> ABSORPTION.
    bull = _frame([110.0 - 0.35 * i for i in range(30)], [1e6 + 70_000 * i for i in range(30)])
    # Harga naik + volume datar -> bukan Bullish Divergence.
    bear = _frame([100.0 + 0.50 * i for i in range(30)], [2e6] * 30)
    frames = {"BULL": bull, "BEAR": bear}

    monkeypatch.setattr(
        YFinanceFetcher,
        "get_history_df",
        lambda self, ticker, period="1y": frames.get(ticker),
    )

    result = asyncio.run(
        scan_bullish_flow_divergence(
            [
                {"code": "BULL", "value_traded": 2e9},
                {"code": "BEAR", "value_traded": 3e9},
            ]
        )
    )

    assert [row["code"] for row in result] == ["BULL"]
    assert result[0]["flow_state"] == "ABSORPTION"
    assert result[0]["flow_score"] != 0.0
