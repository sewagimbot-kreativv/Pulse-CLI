"""Regresi endpoint /api/history: TF scalping, fallback, cache & stale."""

import time
import urllib.parse

import numpy as np
import pandas as pd

import pulse.web.server as server

_FREQ = {
    "1m": "1min", "5m": "5min", "15m": "15min",
    "30m": "30min", "1d": "D", "1wk": "7D",
}


def _frame(rows: int, freq: str = "15m") -> pd.DataFrame:
    values = np.arange(1, rows + 1, dtype=float) + 1000.0
    idx = pd.date_range("2026-01-01", periods=rows,
                        freq=_FREQ.get(freq, freq), tz="Asia/Jakarta")
    return pd.DataFrame({
        "Open": values * 0.999, "High": values * 1.004,
        "Low": values * 0.996, "Close": values,
        "Volume": np.full(rows, 1e6),
    }, index=idx)


class FakeFetcher:
    """Menyimulasikan Yahoo: interval tertentu bisa kosong/dibatasi."""

    def __init__(self, responses: dict | None = None):
        self.responses = responses or {}
        self.calls: list[tuple] = []

    def get_ohlcv_with_retry(self, ticker, period, interval, retries=2, backoff=0.35):
        self.calls.append((ticker, period, interval, retries))
        return self.responses.get(interval)


class FakeCache:
    def __init__(self):
        self.store: dict = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ttl=None):
        self.store[key] = value
        return True


def _handler(captured):
    handler = server.ChartServerHandler.__new__(server.ChartServerHandler)
    handler._send_json = lambda data, status=200: captured.update(
        payload=data, status=status
    )
    return handler


def _call(monkeypatch, fetcher, cache, query):
    monkeypatch.setattr(server, "get_history_fetcher", lambda: fetcher)
    monkeypatch.setattr(server, "get_history_cache", lambda: cache)
    captured = {}
    _handler(captured)._handle_api_history(urllib.parse.urlparse(query))
    return captured


def test_api_history_4h_agregasi_dari_15m(monkeypatch):
    """4H kini dibentuk dari 16 bar 15m (sama dengan engine MTF)."""
    fetcher = FakeFetcher({"15m": _frame(16 * 12)})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=4h")

    assert out["status"] == 200
    payload = out["payload"]
    assert payload["source_interval"] == "15m"
    assert payload["degraded"] is False
    assert payload["timeframe"] == "4h"
    assert len(payload["data"]) == 12
    assert payload["data"][0]["time"] < payload["data"][-1]["time"]
    assert fetcher.calls[0][1:3] == ("60d", "15m")
    assert fetcher.calls[0][3] == 2  # sumber pertama diberi 1 retry


def test_api_history_4h_fallback_ke_30m(monkeypatch):
    fetcher = FakeFetcher({"30m": _frame(8 * 10, "30m")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=4h")

    assert out["status"] == 200
    assert out["payload"]["source_interval"] == "30m"
    assert out["payload"]["degraded"] is False
    assert len(out["payload"]["data"]) == 10
    assert [c[2] for c in fetcher.calls] == ["15m", "30m"]


def test_api_history_4h_fallback_1d_degraded_berlabel(monkeypatch):
    fetcher = FakeFetcher({"1d": _frame(10, "1d")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=4h")

    assert out["status"] == 200
    assert out["payload"]["source_interval"] == "1d"
    assert out["payload"]["degraded"] is True
    # Fallback 1d tetap memakai epoch agar format waktu chart intraday konsisten.
    assert isinstance(out["payload"]["data"][0]["time"], int)


def test_api_history_gagal_semua_sumber_503(monkeypatch):
    out = _call(monkeypatch, FakeFetcher(), FakeCache(),
                "/api/history?ticker=ESIP&period=4h")
    assert out["status"] == 503
    assert out["payload"]["reason_code"] == "upstream_unavailable"
    assert "15m" in out["payload"]["reason"]


def test_cache_hit_tidak_fetch_ulang(monkeypatch):
    fetcher = FakeFetcher({"15m": _frame(32)})
    cache = FakeCache()
    query = "/api/history?ticker=ESIP&period=4h"

    first = _call(monkeypatch, fetcher, cache, query)
    second = _call(monkeypatch, fetcher, cache, query)

    assert first["status"] == 200 and first["payload"]["cached"] is False
    assert second["status"] == 200 and second["payload"]["cached"] is True
    assert len(fetcher.calls) == 1


def test_stale_dipakai_saat_upstream_gagal(monkeypatch):
    fetcher = FakeFetcher({"15m": _frame(32)})
    cache = FakeCache()
    query = "/api/history?ticker=ESIP&period=4h"

    assert _call(monkeypatch, fetcher, cache, query)["status"] == 200

    key = server._history_cache_key("ESIP.JK", "4h")
    cache.store[key]["ts"] = time.time() - 1000  # paksa cache kedaluwarsa
    fetcher.responses = {}  # Yahoo mulai menolak semua interval

    stale = _call(monkeypatch, fetcher, cache, query)
    assert stale["status"] == 200
    assert stale["payload"]["stale"] is True
    assert stale["payload"]["degraded"] is True
    assert stale["payload"]["reason"]


def test_mapping_tf_intraday(monkeypatch):
    cases = (
        ("1m", "1m", "5d"),
        ("5m", "5m", "60d"),
        ("15m", "15m", "60d"),
        ("1h", "15m", "60d"),
    )
    for tf, expected_interval, expected_period in cases:
        fetcher = FakeFetcher({expected_interval: _frame(40, expected_interval)})
        out = _call(monkeypatch, fetcher, FakeCache(),
                    f"/api/history?ticker=ESIP&period={tf}")
        assert out["status"] == 200, tf
        assert fetcher.calls[0][1:3] == (expected_period, expected_interval), tf
        assert len(out["payload"]["data"]) > 0, tf


def test_waktu_intraday_unik_dan_menaik(monkeypatch):
    fetcher = FakeFetcher({"15m": _frame(16 * 12)})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=4h")
    times = [c["time"] for c in out["payload"]["data"]]
    assert len(times) == len(set(times))
    assert times == sorted(times)
    assert all(isinstance(t, int) for t in times)


def test_force_refresh_melewati_cache(monkeypatch):
    fetcher = FakeFetcher({"15m": _frame(32)})
    cache = FakeCache()
    _call(monkeypatch, fetcher, cache, "/api/history?ticker=ESIP&period=4h")
    out = _call(monkeypatch, fetcher, cache,
                "/api/history?ticker=ESIP&period=4h&refresh=true")
    assert out["payload"]["cached"] is False
    assert len(fetcher.calls) == 2


def test_api_history_1wk_sumber_utama(monkeypatch):
    """1W = candle mingguan dari interval 1wk (bukan lookback 7 hari)."""
    fetcher = FakeFetcher({"1wk": _frame(52, "1wk")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=1wk")

    assert out["status"] == 200
    payload = out["payload"]
    assert payload["timeframe"] == "1wk"
    assert payload["source_interval"] == "1wk"
    assert payload["degraded"] is False
    assert len(payload["data"]) == 52
    assert all(isinstance(c["time"], str) for c in payload["data"])
    assert fetcher.calls[0][1:3] == ("1y", "1wk")


def test_api_history_alias_1w_dinormalkan_ke_1wk(monkeypatch):
    fetcher = FakeFetcher({"1wk": _frame(20, "1wk")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=1w")

    assert out["status"] == 200
    assert out["payload"]["timeframe"] == "1wk"
    assert fetcher.calls[0][1:3] == ("1y", "1wk")


def test_api_history_1wk_fallback_harian_degraded(monkeypatch):
    fetcher = FakeFetcher({"1d": _frame(70, "1d")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=1wk")

    assert out["status"] == 200
    payload = out["payload"]
    assert payload["source_interval"] == "1d"
    assert payload["degraded"] is True
    assert 0 < len(payload["data"]) < 70
    assert all(isinstance(c["time"], str) for c in payload["data"])
    assert [c[2] for c in fetcher.calls] == ["1wk", "1d"]


def test_sumber_15m_dipakai_ulang_oleh_tf_4h(monkeypatch):
    """Satu fetch 15m mentah melayani panel 15m dan agregasi 4H."""
    fetcher = FakeFetcher({"15m": _frame(16 * 8)})
    cache = FakeCache()

    first = _call(monkeypatch, fetcher, cache,
                  "/api/history?ticker=ESIP&period=15m")
    second = _call(monkeypatch, fetcher, cache,
                   "/api/history?ticker=ESIP&period=4h")

    assert first["status"] == 200 and second["status"] == 200
    assert len(fetcher.calls) == 1
    assert fetcher.calls[0][1:3] == ("60d", "15m")
    assert second["payload"]["source_interval"] == "15m"
    assert len(second["payload"]["data"]) == 8
