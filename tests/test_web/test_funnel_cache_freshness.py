"""Milestone 1: refresh Funnel menyegarkan snapshot preset (audit P0.1)."""

import urllib.parse

import pulse.web.server as server


def _handler():
    return object.__new__(server.ChartServerHandler)


def _fake_compute(monkeypatch, calls):
    monkeypatch.setattr(
        server.ChartServerHandler,
        "_compute_screener_preset_results",
        lambda self, preset: calls.append(preset) or [{"ticker": preset}],
    )


def test_force_refresh_membuang_semua_snapshot(monkeypatch):
    h = _handler()
    cache = {p: (1000.0, [{"ticker": p}]) for p in h.FUNNEL_PRESETS}
    monkeypatch.setattr(server.ChartServerHandler, "_screener_preset_cache", cache)
    calls = []
    _fake_compute(monkeypatch, calls)
    h._ensure_funnel_snapshots(2000.0, force_refresh=True)
    assert sorted(calls) == sorted(h.FUNNEL_PRESETS)
    assert all(cache[p][0] == 2000.0 for p in h.FUNNEL_PRESETS)


def test_ttl_hanya_menyegarkan_yang_basi(monkeypatch):
    h = _handler()
    cache = {
        "whale": (1990.0, [{"ticker": "AAA"}]),
        "confluence": (1000.0, [{"ticker": "BBB"}]),
    }
    monkeypatch.setattr(server.ChartServerHandler, "_screener_preset_cache", cache)
    calls = []
    _fake_compute(monkeypatch, calls)
    h._ensure_funnel_snapshots(2000.0)
    assert "whale" not in calls        # 10 dtk, masih segar
    assert "confluence" in calls       # 1000 dtk, basi
    assert "scalper" in calls          # belum ada di cache
    assert cache["whale"][1] == [{"ticker": "AAA"}]


def test_preset_luar_funnel_tidak_unbound(monkeypatch):
    h = _handler()
    sent = {}
    h._send_json = lambda payload, status=200: sent.update(payload)
    monkeypatch.setattr(server.ChartServerHandler, "_screener_preset_cache", {})
    h._handle_api_screener_funnel(
        urllib.parse.urlparse("/api/screener/funnel?gaya=swing&preset=watchlist&refresh=true")
    )
    assert sent["success"] is False
    assert sent["snapshot_age_s"] is None
    assert sent["snapshot_as_of"] is None


def test_flow_bullish_termasuk_universe_funnel():
    h = _handler()
    assert "flow_bullish" in h.FUNNEL_PRESETS


def test_early_reversal_ok():
    h = _handler()
    assert h._early_reversal_ok(2.0, 1.5, 1050, 1000) is True
    assert h._early_reversal_ok(0.5, 1.5, 1050, 1000) is False
    assert h._early_reversal_ok(2.0, 1.5, 950, 1000) is False
    assert h._early_reversal_ok(2.0, 1.5, 1050, None) is False
