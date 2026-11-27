"""Regresi scope guard AI: output deterministik tidak boleh kena meta AI lama.

Bugs yang dicegah: `/analyze` terpotong → `last_response_meta.incomplete=True`
lalu `/fast` (tanpa LLM) ikut diganti pesan "batas token".
"""

import io
import json

import pulse.web.server as server

REPORT = (
    "🔥 DOW REALTIME RADAR & MONEY FLOW (/fast)\n"
    "🔵 [TOP PULLBACK SEHAT]\n"
    "BBCA Rp 5.875 +0.70% CR3 80.6% retest VWAP\n"
)


class FakeAIClient:
    def __init__(self):
        self.last_response_meta = {
            "model": "hy4-flash",
            "provider": "sumopod",
            "truncated": True,
            "incomplete": True,
            "cjk_ratio": 0.0,
        }
        self.reset_calls = 0

    def reset_response_meta(self):
        self.reset_calls += 1
        self.last_response_meta = {}


class FakeApp:
    def __init__(self):
        self.ai_client = FakeAIClient()


class FakeRegistry:
    def execute(self, message):
        return REPORT


class FakeWFile:
    def __init__(self):
        self.data = []

    def write(self, payload):
        self.data.append(payload.decode("utf-8"))
        return len(payload)

    def flush(self):
        pass


def _handler(body):
    handler = object.__new__(server.ChartServerHandler)
    handler.headers = {"Content-Length": str(len(body))}
    handler.rfile = io.BytesIO(body)
    return handler


def _patch(monkeypatch, app, registry):
    monkeypatch.setattr(server, "dev_reload_modules", lambda: None)
    monkeypatch.setattr(server, "get_web_app", lambda: app)
    monkeypatch.setattr(server, "get_registry", lambda: registry)
    monkeypatch.setattr(server, "run_chat", lambda coro: coro)


def test_json_command_tidak_diganti_meta_ai_lama(monkeypatch):
    app, registry = FakeApp(), FakeRegistry()
    _patch(monkeypatch, app, registry)

    body = json.dumps({"message": "/fast"}).encode("utf-8")
    handler = _handler(body)
    sent = {}
    handler._send_json = lambda payload, status=200: sent.update(payload=payload, status=status)

    handler._handle_api_post_command()

    assert sent["status"] == 200
    assert sent["payload"]["response"] == REPORT.strip()
    assert "tidak dapat diverifikasi" not in sent["payload"]["response"]
    assert "batas token" not in sent["payload"]["response"]
    assert app.ai_client.reset_calls == 1


def test_sse_command_tidak_diganti_meta_ai_lama(monkeypatch):
    app, registry = FakeApp(), FakeRegistry()
    _patch(monkeypatch, app, registry)

    body = json.dumps({"message": "/fast"}).encode("utf-8")
    handler = _handler(body)
    handler.wfile = FakeWFile()
    handler.close_connection = False
    # Stub HTTP header — yang diuji adalah chunk SSE, bukan BaseHTTPRequestHandler.
    handler.send_response = lambda code: None
    handler.send_header = lambda *args: None
    handler.end_headers = lambda: None

    handler._handle_api_post_command_stream()

    joined = "".join(handler.wfile.data)
    assert "DOW REALTIME RADAR" in joined
    assert "tidak dapat diverifikasi" not in joined
    assert "batas token" not in joined
    assert "[DONE]" in joined
    assert app.ai_client.reset_calls == 1
