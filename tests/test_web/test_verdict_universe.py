"""Regresi universe Verdict Screener: preset perluas + tambah dari watchlist."""

import io
import json

import pulse.web.server as server


def test_universe_preset_sudah_diperluas():
    presets = server.ChartServerHandler.UNIVERSE_PRESETS
    assert "liquid" in presets

    codes = []
    for rows in presets.values():
        codes.extend(row["code"] for row in rows)
    universe = list(dict.fromkeys(codes))

    # Sebelum perluasan: 34 emiten + IHSG = 35. Sekarang jauh di atas itu.
    assert len(universe) >= 50
    for code in ("AALI", "EXCL", "GOTO", "INDF", "UNVR"):
        assert code in universe


def test_prewarm_verdict_tidak_memanggil_cio_thesis(monkeypatch):
    """Prewarm 56 ticker tidak boleh membakar 56 panggilan LLM CIO."""
    calls = {}

    class FakeOrchestrator:
        async def get_orchestrated_ticker_state(
            self, ticker, period="3mo", **kwargs
        ):
            calls.update(ticker=ticker, period=period, **kwargs)
            return {"success": True}

    monkeypatch.setattr(server, "get_orchestrator", lambda: FakeOrchestrator())
    # Thread prewarm di _verdict_screener() hanya menutup coroutine, tidak
    # menjalankannya — supaya hanya pemanggilan eksplisit di bawah yang tercatat.
    monkeypatch.setattr(server, "run_async", lambda coro: coro.close())

    old = server.ChartServerHandler._verdict_screener_singleton
    server.ChartServerHandler._verdict_screener_singleton = None
    try:
        screener = server.ChartServerHandler._verdict_screener()
        import asyncio

        asyncio.run(screener._analyze("BBCA"))
        assert calls == {
            "ticker": "BBCA",
            "period": "3mo",
            "style": "swing",
            "include_thesis": False,
        }
    finally:
        server.ChartServerHandler._verdict_screener_singleton = old


def test_post_universe_menormalisasi_kode_dari_watchlist(monkeypatch):
    class FakeScreener:
        def __init__(self):
            self.received = []

        def add_universe(self, codes):
            self.received.append(list(codes))
            return {"success": True, "added": list(codes), "started": True, "total": 3}

        def snapshot(self):
            return {"success": True, "results": [], "pending": [], "total": 3}

    fake = FakeScreener()
    monkeypatch.setattr(
        server.ChartServerHandler,
        "_verdict_screener",
        classmethod(lambda cls: fake),
    )

    body = json.dumps({"codes": ["antm", "ANTM.JK", "invalid", "BBCA"]}).encode("utf-8")
    handler = object.__new__(server.ChartServerHandler)
    handler.headers = {"Content-Length": str(len(body))}
    handler.rfile = io.BytesIO(body)

    sent = {}
    handler._send_json = lambda payload, status=200: sent.update(payload=payload, status=status)

    handler._handle_api_post_screener_verdict_universe()

    assert fake.received == [["ANTM", "BBCA"]]
    assert sent["status"] == 200
    assert sent["payload"]["added"] == ["ANTM", "BBCA"]
