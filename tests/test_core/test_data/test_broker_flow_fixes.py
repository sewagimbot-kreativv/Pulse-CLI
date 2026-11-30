"""Regresi: ticker .JK, cache EOD saat gagal, dan kontrak payload telemetri."""

import asyncio
import base64
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

from pulse.core.analysis.bandarmology.engine import BandarmologyEngine
from pulse.core.analysis.dow.telemetry_contract import build_dow_telemetry
from pulse.core.data import stockbit as sb
from pulse.core.data.stockbit import StockbitClient, normalize_broker_ticker


def test_normalize_broker_ticker():
    assert normalize_broker_ticker("bbtn.jk") == "BBTN"
    assert normalize_broker_ticker(" BBTN.JK ") == "BBTN"
    assert normalize_broker_ticker("BBTN") == "BBTN"
    assert normalize_broker_ticker(None) == ""


def test_engine_normalizes_suffixed_ticker(monkeypatch):
    engine = BandarmologyEngine()
    seen = {}

    async def fake_fetch(ticker, days, end_date):
        seen["ticker"] = ticker
        return []

    monkeypatch.setattr(engine.flow_tracker, "fetch_historical", fake_fetch)
    result = asyncio.run(engine.analyze("BBTN.JK", days=10))
    assert result is None
    assert seen["ticker"] == "BBTN"


def test_fetch_historical_keeps_cached_eod_when_today_rejected(monkeypatch, tmp_path):
    client = StockbitClient(secrets_file=tmp_path / "missing.json")

    def jwt(exp):
        enc = lambda obj: base64.urlsafe_b64encode(
            json.dumps(obj).encode()
        ).decode().rstrip("=")
        return f"{enc({'alg': 'RS256'})}.{enc({'exp': exp})}.{'x' * 342}"

    client._token = jwt(time.time() + 3600)
    client._token_loaded_at = time.time()

    class FakeCache:
        def get(self, key):
            day = key.rsplit("_", 1)[-1]
            try:
                dt = datetime.strptime(day, "%Y-%m-%d")
            except ValueError:
                return None
            return SimpleNamespace(
                date=dt, ticker="BBTN", top_buyers=[SimpleNamespace()]
            )

        def set(self, *args, **kwargs):
            return None

    client._disk_cache = FakeCache()

    seen_urls = []

    class FakeResponse:
        status_code = 401

        def json(self):
            return {}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, **kwargs):
            seen_urls.append(url)
            return FakeResponse()

    async def no_delay(*args, **kwargs):
        return None

    monkeypatch.setattr(sb.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(client, "_delay", no_delay)

    results = asyncio.run(client.fetch_historical("BBTN.JK", days=10))

    assert len(results) == 10
    assert all(url.endswith("/marketdetectors/BBTN") for url in seen_urls)
    assert client.last_error_reason == "TOKEN_REJECTED"
    assert results[-1].date.weekday() < 5  # akhir pekan sengaja dilewati
    assert results[-1].date.date() <= (datetime.now() - timedelta(days=1)).date()


def test_dow_telemetry_technical_only_is_null():
    dow = SimpleNamespace(
        phase="MARKUP", grade="A", streak=0, cr3=0.0, total_days=0,
        smart_money_net=0.0, foreign_net=0.0, retail_net=0.0,
    )
    out = build_dow_telemetry(
        dow_res=dow, bm_res=None, master_phase="MARKUP",
        unified_confidence=60, eff_bandar=1000.0, has_broker=False,
    )
    assert out["data_availability"] == "TECHNICAL_ONLY"
    for key in ("smart_money_net", "foreign_net", "retail_net",
                "local_inst_net", "institutional_net"):
        assert out[key] is None
    assert out["latest_eod"] is None


def test_dow_telemetry_full_includes_local_institution():
    cf = SimpleNamespace(
        total_local_inst_net=5_667_854_500.0,
        daily_flows=[SimpleNamespace(
            date=datetime(2026, 11, 27), smart_money_net=-735_379_500.0,
            local_inst_net=5_667_854_500.0, foreign_net_value=-735_379_500.0,
            retail_net=-3_862_480_000.0,
        )],
    )
    bm = SimpleNamespace(
        smart_money_net_total=-735_379_500.0, foreign_net_total=-735_379_500.0,
        retail_net_total=-3_862_480_000.0, cr3=93.6, cumulative_flow=cf,
    )
    dow = SimpleNamespace(phase="MARKUP", grade="A", streak=3, cr3=0.0, total_days=10)
    out = build_dow_telemetry(
        dow_res=dow, bm_res=bm, master_phase="MARKUP",
        unified_confidence=74, eff_bandar=1029.0, has_broker=True,
    )
    assert out["data_availability"] == "FULL"
    assert out["smart_money_net"] == -735_379_500.0
    assert out["local_inst_net"] == 5_667_854_500.0
    assert out["institutional_net"] == 4_932_475_000.0
    assert out["latest_eod"]["date"].startswith("2026-11-27")
