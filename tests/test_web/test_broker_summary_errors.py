"""Regresi klasifikasi error broker summary dan rotasi token tanpa restart."""

import asyncio

import pulse.web.server as server
from pulse.core.analysis.bandarmology.engine import BandarmologyEngine
from pulse.web.broker_errors import broker_summary_error_payload


def test_401_dilaporkan_sebagai_token_expired():
    payload = broker_summary_error_payload(
        "DEWA",
        upstream_status=401,
        reason="TOKEN_REJECTED",
        has_token=True,
        token_valid=True,
        token_fingerprint="ff8df4ef",
    )
    assert payload["phase"] == "TOKEN EXPIRED"
    assert "Token" in payload["error"]
    assert payload["upstream_status"] == 401
    assert payload["token_fingerprint"] == "ff8df4ef"


def test_data_kosong_tetap_no_data():
    payload = broker_summary_error_payload(
        "DEWA",
        upstream_status=200,
        reason="NO_DATA",
        has_token=True,
        token_valid=True,
        token_fingerprint="ff8df4ef",
    )
    assert payload["phase"] == "NO DATA"
    assert "belum dirilis bursa" in payload["error"]


def test_rate_limit_dan_upstream_error_terbedakan():
    limited = broker_summary_error_payload(
        "DEWA",
        upstream_status=429,
        reason="RATE_LIMITED",
        has_token=True,
        token_valid=True,
        token_fingerprint=None,
    )
    upstream = broker_summary_error_payload(
        "DEWA",
        upstream_status=503,
        reason="UPSTREAM_ERROR",
        has_token=True,
        token_valid=True,
        token_fingerprint=None,
    )
    assert limited["phase"] == "RATE LIMITED"
    assert upstream["phase"] == "UPSTREAM ERROR"


def test_clear_shared_for_token_rotation(monkeypatch):
    web_app = object()
    monkeypatch.setattr(
        server,
        "_SHARED",
        {"bandarmology": object(), "orchestrator": object(), "web_app": web_app},
    )
    server.clear_shared_for_token_rotation()
    assert "bandarmology" not in server._SHARED
    assert "orchestrator" not in server._SHARED
    assert server._SHARED["web_app"] is web_app


def test_engine_menyimpan_diagnostik_upstream(monkeypatch):
    engine = BandarmologyEngine()

    async def fake_fetch(ticker, days, end_date):
        engine.flow_tracker.client.last_status_code = 401
        engine.flow_tracker.client.last_error_reason = "TOKEN_REJECTED"
        # FlowTracker nyata menyalin diagnostik client ke atributnya.
        engine.flow_tracker.last_status_code = 401
        engine.flow_tracker.last_error_reason = "TOKEN_REJECTED"
        return []

    monkeypatch.setattr(engine.flow_tracker, "fetch_historical", fake_fetch)
    assert asyncio.run(engine.analyze("DEWA", days=10)) is None
    assert engine.last_status_code == 401
    assert engine.last_error_reason == "TOKEN_REJECTED"
