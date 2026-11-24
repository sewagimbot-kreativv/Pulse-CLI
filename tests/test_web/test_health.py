"""Regresi endpoint /api/health: STALE, FD warning vs kritis, ASSET_MISSING."""

import time

import pulse.web.health as health
import pulse.web.server as server


def _static_dir(tmp_path):
    """Buat folder static lengkap dengan aset kritis."""
    for rel in health._CRITICAL_ASSETS:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
    return tmp_path


def test_health_healthy_tanpa_secret(monkeypatch, tmp_path):
    monkeypatch.setattr(health, "fd_usage", lambda: (10, 256))
    monkeypatch.setattr(health, "MAX_AGE_S", 3600)

    snap = health.health_snapshot(_static_dir(tmp_path), time.time() - 10)

    assert snap["ok"] is True
    assert snap["reason"] == "OK"
    assert snap["reasons"] == []
    assert snap["warnings"] == []
    assert snap["assets_ok"] is True
    assert snap["fd_used"] == 10
    assert snap["fd_limit"] == 256
    assert not {"token", "api_key", "secret", "access_token"} & set(snap)


def test_health_stale_melewati_umur_proses(monkeypatch, tmp_path):
    monkeypatch.setattr(health, "fd_usage", lambda: (10, 256))
    monkeypatch.setattr(health, "MAX_AGE_S", 10)

    snap = health.health_snapshot(_static_dir(tmp_path), time.time() - 11)

    assert snap["ok"] is False
    assert snap["reason"] == "STALE"
    assert "STALE" in snap["reasons"]


def test_health_fd_high_di_bawah_kritis_hanya_warning(monkeypatch, tmp_path):
    monkeypatch.setattr(health, "fd_usage", lambda: (200, 256))
    monkeypatch.setattr(health, "FD_WARN_RATIO", 0.70)
    monkeypatch.setattr(health, "FD_CRITICAL_RATIO", 0.95)

    snap = health.health_snapshot(_static_dir(tmp_path), time.time() - 1)

    assert snap["ok"] is True
    assert snap["reason"] == "OK"
    assert snap["reasons"] == []
    assert "FD_HIGH" in snap["warnings"]
    assert snap["fd_ratio"] >= 0.70


def test_health_fd_high_melewati_ambang_kritis(monkeypatch, tmp_path):
    monkeypatch.setattr(health, "fd_usage", lambda: (250, 256))
    monkeypatch.setattr(health, "FD_CRITICAL_RATIO", 0.95)

    snap = health.health_snapshot(_static_dir(tmp_path), time.time() - 1)

    assert snap["ok"] is False
    assert snap["reason"] == "FD_HIGH"
    assert "FD_HIGH" in snap["reasons"]
    assert snap["fd_ratio"] >= 0.95


def test_health_aset_kritis_hilang(monkeypatch, tmp_path):
    monkeypatch.setattr(health, "fd_usage", lambda: (10, 256))

    snap = health.health_snapshot(tmp_path / "missing", time.time() - 1)

    assert snap["ok"] is False
    assert snap["reason"] == "ASSET_MISSING"
    assert snap["assets_ok"] is False


def test_handler_health_200_saat_sehat(monkeypatch, tmp_path):
    captured = {}
    handler = server.ChartServerHandler.__new__(server.ChartServerHandler)
    handler._send_json = lambda data, status=200: captured.update(
        payload=data, status=status
    )

    monkeypatch.setattr(health, "fd_usage", lambda: (10, 256))
    monkeypatch.setattr(health, "MAX_AGE_S", 3600)
    monkeypatch.setattr(server, "_PROCESS_STARTED_AT", time.time() - 5)
    monkeypatch.setattr(server, "STATIC_DIR", _static_dir(tmp_path))

    handler._handle_api_health()

    assert captured["status"] == 200
    assert captured["payload"]["ok"] is True


def test_handler_health_503_saat_stale(monkeypatch, tmp_path):
    captured = {}
    handler = server.ChartServerHandler.__new__(server.ChartServerHandler)
    handler._send_json = lambda data, status=200: captured.update(
        payload=data, status=status
    )

    monkeypatch.setattr(health, "fd_usage", lambda: (10, 256))
    monkeypatch.setattr(health, "MAX_AGE_S", 10)
    monkeypatch.setattr(server, "_PROCESS_STARTED_AT", time.time() - 11)
    monkeypatch.setattr(server, "STATIC_DIR", _static_dir(tmp_path))

    handler._handle_api_health()

    assert captured["status"] == 503
    assert captured["payload"]["reason"] == "STALE"
