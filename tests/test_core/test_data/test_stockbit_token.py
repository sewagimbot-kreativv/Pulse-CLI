"""Tes gerbang verifikasi & lock token Stockbit (JWT sintetis, tanpa jaringan)."""

import base64
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pulse.core.data import stockbit as sb_mod
from pulse.core.data.stockbit import StockbitClient


def make_jwt(hours=24.0, sig_len=342, exp=None):
    """Buat JWT RS256 palsu yang hanya dipakai untuk pengujian."""

    def enc(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    header = enc({"alg": "RS256", "typ": "JWT"})
    payload = enc({"exp": exp if exp is not None else int(time.time() + hours * 3600)})
    return f"{header}.{payload}.{'A' * sig_len}"


@pytest.fixture(autouse=True)
def reset_token_state(monkeypatch):
    monkeypatch.setattr(sb_mod, "TOKEN_MIN_HOURS", 3.0)
    monkeypatch.setattr(StockbitClient, "_last_status_code", 200)
    StockbitClient._verify_cache.clear()
    yield
    StockbitClient._verify_cache.clear()


def test_verify_success_then_lock(tmp_path):
    token = make_jwt(24.0)
    with patch("httpx.Client.get", return_value=SimpleNamespace(status_code=200)) as probe:
        result = StockbitClient.verify_token(token)

    assert result["ok"] is True
    assert result["reason"] is None
    assert result["fingerprint"] == StockbitClient.token_fingerprint(token)
    assert probe.call_count == 1

    client = StockbitClient(secrets_file=tmp_path / "secrets.json")
    metadata = {
        "fingerprint": result["fingerprint"],
        "verified_at": time.time(),
        "expires_at": result["expires_at"].timestamp(),
        "locked": True,
    }
    assert client.set_token(token, save=True, metadata=metadata) is True

    lock = client.get_lock_status()
    assert lock["locked"] is True
    assert lock["reason"] is None
    assert lock["fingerprint"] == result["fingerprint"]


def test_short_token_is_rejected_without_probe_or_write(tmp_path):
    token = make_jwt(2.5)
    secrets = tmp_path / "secrets.json"

    with patch("httpx.Client.get", side_effect=AssertionError("probe tidak boleh dipanggil")):
        result = StockbitClient.verify_token(token)

    assert result["ok"] is False
    assert result["reason"] == "TOKEN_TOO_SHORT"
    assert "minimum 3 jam" in result["message"]
    assert not secrets.exists()


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("eyJhbGciOiJSUzI1NiJ9.eyJleHAiOjE5MDAwMDAwMDB9", "BAD_FORMAT"),
        (make_jwt(sig_len=341), "BAD_FORMAT"),
        ("eyJhbG...abcd", "BAD_FORMAT"),
        (make_jwt(exp="not-a-number"), "BAD_FORMAT"),
    ],
)
def test_malformed_or_masked_token_never_locks(raw, reason):
    result = StockbitClient.verify_token(raw)
    assert result["ok"] is False
    assert result["reason"] == reason


@pytest.mark.parametrize(
    ("probe_result", "reason"),
    [
        (401, "TOKEN_REJECTED"),
        (403, "TOKEN_REJECTED"),
        (429, "RATE_LIMITED"),
        (500, "VERIFY_FAILED"),
        (OSError("offline"), "VERIFY_FAILED"),
    ],
)
def test_live_probe_failures_do_not_lock(probe_result, reason, tmp_path):
    token = make_jwt(24.0)
    if isinstance(probe_result, Exception):
        side_effect = probe_result
        patcher = patch("httpx.Client.get", side_effect=side_effect)
    else:
        patcher = patch("httpx.Client.get", return_value=SimpleNamespace(status_code=probe_result))

    with patcher:
        result = StockbitClient.verify_token(token)

    assert result["ok"] is False
    assert result["reason"] == reason
    assert not (tmp_path / "secrets.json").exists()


def test_lock_disappears_when_remaining_hours_drop(tmp_path):
    token = make_jwt(2.0)
    fp = StockbitClient.token_fingerprint(token)
    (tmp_path / "secrets.json").write_text(
        json.dumps(
            {
                "access_token": token,
                "updated_at": time.time(),
                "locked": True,
                "fingerprint": fp,
                "verified_at": time.time(),
            }
        )
    )

    lock = StockbitClient(secrets_file=tmp_path / "secrets.json").get_lock_status()
    assert lock["locked"] is False
    assert lock["reason"] == "TOKEN_TOO_SHORT"


def test_read_path_does_not_revert_to_old_env_token(tmp_path, monkeypatch):
    old_token = make_jwt(23.0)
    new_token = make_jwt(24.0)
    monkeypatch.setenv("STOCKBIT_TOKEN", old_token)
    (tmp_path / "secrets.json").write_text(
        json.dumps({"access_token": new_token, "updated_at": time.time()})
    )

    client = StockbitClient(secrets_file=tmp_path / "secrets.json")
    assert client._load_token() == new_token


def test_clean_token_never_fabricates_signature():
    token = make_jwt(sig_len=341)
    assert len(StockbitClient.clean_and_repair_token(token).split(".")[2]) == 341
    assert StockbitClient.clean_and_repair_token("Bearer " + token) == token


def test_bearer_prefix_is_normalized():
    token = make_jwt(24.0)
    with patch("httpx.Client.get", return_value=SimpleNamespace(status_code=200)):
        result = StockbitClient.verify_token("Bearer " + token)
    assert result["ok"] is True
    assert result["token"] == token


def test_update_env_file_uses_absolute_path_and_atomic_write(tmp_path):
    from pulse.web.server import ChartServerHandler

    env_path = tmp_path / ".env"
    env_path.write_text("# komentar\nSTOCKBIT_TOKEN=old\n")
    handler = ChartServerHandler.__new__(ChartServerHandler)

    handler._update_env_file({"STOCKBIT_TOKEN": "new"}, env_path=env_path)

    assert "STOCKBIT_TOKEN=new" in env_path.read_text()
    assert not (tmp_path / ".env.tmp").exists()


def test_load_token_tidak_menimpa_status_http_gagal(tmp_path, monkeypatch):
    token = make_jwt(24.0)
    (tmp_path / "secrets.json").write_text(
        json.dumps({"access_token": token})
    )
    monkeypatch.delenv("STOCKBIT_TOKEN", raising=False)
    StockbitClient._last_status_code = 401

    client = StockbitClient(secrets_file=tmp_path / "secrets.json")
    assert client._load_token() == token
    # Membaca status tidak boleh menghapus sinyal 401 dari request lain.
    assert StockbitClient._last_status_code == 401


def test_token_reload_saat_fingerprint_sumber_berubah(tmp_path, monkeypatch):
    old_token = make_jwt(24.0)
    new_token = make_jwt(24.0, exp=int(time.time()) + 25 * 3600)
    assert StockbitClient.token_fingerprint(old_token) != StockbitClient.token_fingerprint(new_token)
    (tmp_path / "secrets.json").write_text(
        json.dumps({"access_token": new_token})
    )
    # Token lama masih belum expired secara lokal, tetapi bukan sumber resmi.
    monkeypatch.setenv("STOCKBIT_TOKEN", old_token)

    client = StockbitClient(secrets_file=tmp_path / "secrets.json")
    client._token = old_token

    assert client.token == new_token
    assert StockbitClient.token_fingerprint(client.token) == StockbitClient.token_fingerprint(new_token)
