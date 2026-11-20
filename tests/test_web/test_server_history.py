"""Regresi endpoint /api/history: TF scalping, fallback, cache & stale."""

import time
import urllib.parse

import numpy as np
import pandas as pd
import pytest

import pulse.web.server as server


@pytest.fixture(autouse=True)
def _no_upstream_throttle(monkeypatch):
    """Throttle global Yahoo dimatikan di regresi.

    Fokus test adalah urutan fallback, cache & stale-if-error — bukan timing.
    Tanpa fixture ini setiap fetch upstream diantri 0.45s dan sesi test
    bertambah belasan detik tanpa nilai uji tambahan.
    """
    monkeypatch.setattr(server, "_UPSTREAM_MIN_INTERVAL_S", 0.0)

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


def test_api_history_menyertakan_deret_kalman(monkeypatch):
    """Garis Kalman dihitung sekali di server, sejajar dengan candle."""
    fetcher = FakeFetcher({"15m": _frame(40)})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=15m")

    assert out["status"] == 200
    payload = out["payload"]
    series = payload["kalman"]
    assert len(series) == len(payload["data"])
    assert [p["time"] for p in series] == [c["time"] for c in payload["data"]]
    assert all(isinstance(p["value"], float) and p["value"] > 0 for p in series)
    assert series[0]["value"] == pytest.approx(payload["data"][0]["close"], abs=0.01)


def test_api_history_period_1day_resolusi_harian(monkeypatch):
    """period=1day → 1 candle = 1 hari bursa, sumber interval 1d, riwayat panjang."""
    fetcher = FakeFetcher({"1d": _frame(250, "1d")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=1day")

    assert out["status"] == 200
    payload = out["payload"]
    assert payload["timeframe"] == "1day"
    assert payload["source_interval"] == "1d"
    assert payload["degraded"] is False
    assert len(payload["data"]) == 250
    assert all(isinstance(c["time"], str) for c in payload["data"])
    # Sumber diambil dengan riwayat panjang, bukan 5 hari.
    assert fetcher.calls[0][1:3] == ("1y", "1d")


def test_api_history_period_1week_resolusi_mingguan(monkeypatch):
    """period=1week → 1 candle = 1 minggu bursa, sumber interval 1wk."""
    fetcher = FakeFetcher({"1wk": _frame(52, "1wk")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=1week")

    assert out["status"] == 200
    payload = out["payload"]
    assert payload["timeframe"] == "1week"
    assert payload["source_interval"] == "1wk"
    assert payload["degraded"] is False
    assert len(payload["data"]) == 52
    assert fetcher.calls[0][1:3] == ("2y", "1wk")


def test_api_history_1week_fallback_harian_agregasi_kalender(monkeypatch):
    """Bila 1wk kosong, 1week diagregasi kalender dari frame harian."""
    fetcher = FakeFetcher({"1d": _frame(70, "1d")})
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=1week")

    assert out["status"] == 200
    payload = out["payload"]
    assert payload["source_interval"] == "1d"
    assert payload["degraded"] is True
    assert 0 < len(payload["data"]) < 70
    assert [c[2] for c in fetcher.calls] == ["1wk", "1d"]


def test_tf_intraday_lama_tetap_tersedia():
    """TF intraday lama tidak boleh hilang saat 1day/1week ditambahkan."""
    for tf in ("1m", "5m", "15m", "1h", "4h", "1mo", "3mo", "6mo", "1y"):
        assert server.normalize_chart_tf(tf) == tf
        assert tf in server._CHART_TF_SOURCES
    assert server.normalize_chart_tf("1day") == "1day"
    assert server.normalize_chart_tf("1week") == "1week"


def test_payload_cache_lama_tanpa_kalman_disembuhkan(monkeypatch):
    """Payload lama dari disk cache otomatis dapat field kalman tanpa fetch."""
    fetcher = FakeFetcher()
    cache = FakeCache()
    payload = server._history_payload_frame(_frame(12), "ESIP.JK", "15m", {})
    payload.pop("kalman")
    cache.set(server._history_cache_key("ESIP.JK", "15m"),
              {"ts": time.time(), "payload": payload})

    out = _call(monkeypatch, fetcher, cache,
                "/api/history?ticker=ESIP&period=15m")

    assert out["status"] == 200
    assert len(out["payload"]["kalman"]) == len(out["payload"]["data"])
    assert fetcher.calls == []


# ---------------------------------------------------------------------------
# Bedakan "ticker salah" vs "throttle" (bug MBMBA: pesan 503 menyalahkan
# throttle padahal simbol memang tidak ada di Yahoo — typo MBMBA vs MBMA).
# ---------------------------------------------------------------------------

class FakeFetcherDenganKehadiran(FakeFetcher):
    """FakeFetcher + symbol_exists, meniru perilaku YFinanceFetcher produksi."""

    def __init__(self, responses=None, exists=True):
        super().__init__(responses)
        self.exists = exists
        self.exists_calls: list[str] = []

    def symbol_exists(self, ticker):
        self.exists_calls.append(ticker)
        return self.exists


def test_ticker_tidak_dikenal_404_unknown_symbol(monkeypatch):
    fetcher = FakeFetcherDenganKehadiran(exists=False)
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=MBMBA&period=4h")

    assert out["status"] == 404
    assert out["payload"]["reason_code"] == "unknown_symbol"
    assert "tidak ditemukan" in out["payload"]["error"]
    # Pemeriksaan simbol berjalan SETELAH seluruh rantai sumber gagal.
    assert fetcher.exists_calls == ["MBMBA.JK"]
    assert len(fetcher.calls) == 4  # rantai 4h: 15m, 30m, 1h, 1d


def test_simbol_ada_tapi_throttle_tetap_503(monkeypatch):
    fetcher = FakeFetcherDenganKehadiran(exists=True)
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=4h")

    assert out["status"] == 503
    assert out["payload"]["reason_code"] == "upstream_unavailable"
    assert fetcher.exists_calls == ["ESIP.JK"]


def test_symbol_exists_tidak_disentuh_di_jalur_panas(monkeypatch):
    """Data berhasil -> tidak ada request pemeriksaan simbol tambahan."""
    fetcher = FakeFetcherDenganKehadiran({"15m": _frame(32)}, exists=False)
    out = _call(monkeypatch, fetcher, FakeCache(),
                "/api/history?ticker=ESIP&period=4h")

    assert out["status"] == 200
    assert fetcher.exists_calls == []


def test_throttle_upstream_memisahkan_request_beruntun(monkeypatch):
    """Dua request berturut-turut harus berjarak >= interval throttle."""
    monkeypatch.setattr(server, "_UPSTREAM_MIN_INTERVAL_S", 0.05)
    t0 = time.monotonic()
    server._throttle_upstream()
    server._throttle_upstream()
    assert time.monotonic() - t0 >= 0.05
