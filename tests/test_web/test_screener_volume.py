"""Regresi indikator volume pada Screener Matrix.

Fokus: ambang, prioritas sumber (orchestrator > scanner), dan jaminan bahwa
helper hanya menghasilkan field tampilan — tidak mengubah data analisa.
"""

import pytest

import pulse.web.server as server
from pulse.web.server import (
    _merge_volume_surge,
    _volume_fields_for_row,
    _volume_state_from_ratio,
)


@pytest.fixture
def empty_orchestrator_cache(monkeypatch):
    """Pastikan fallback scanner dipakai (tanpa cache orchestrator)."""
    monkeypatch.setattr(server.ChartServerHandler, "_orchestrated_cache", {})


@pytest.mark.parametrize(
    "ratio, expected",
    [
        (2.30, "CONFIRMED"),
        (1.30, "CONFIRMED"),
        (1.29, "NETRAL"),
        (0.92, "NETRAL"),
        (0.80, "NETRAL"),
        (0.79, "UNCONFIRMED"),
        (0.41, "UNCONFIRMED"),
        (None, "NETRAL"),
    ],
)
def test_ambang_state_sama_dengan_engine(ratio, expected):
    assert _volume_state_from_ratio(ratio) == expected


def test_fallback_scanner_menghasilkan_label_tanpa_delta(empty_orchestrator_cache):
    fields = _volume_fields_for_row("BBCA", 0.79)
    assert fields["volume_state"] == "UNCONFIRMED"
    assert fields["volume_ratio"] == 0.79
    assert fields["volume_label"] == "Partisipasi Belum Terkonfirmasi (0.79x)"
    # Confidence hanya berasal dari engine orchestrator, bukan scanner.
    assert fields["volume_delta"] == 0


def test_merge_volume_surge_menambah_tanpa_duplikat():
    primary = [{"code": "BBCA"}, {"ticker": "BBRI"}]
    surge = [
        {"code": "bbca", "volume_ratio_20d": 2.4, "rel_vol": 3.1},
        {"code": "SURGE", "volume_ratio_20d": 2.8},
        {"code": "FAST", "volume_ratio_20d": 3.2},
    ]
    merged = _merge_volume_surge(primary, surge)
    assert [r.get("code") or r.get("ticker") for r in merged] == ["BBCA", "BBRI", "SURGE", "FAST"]
    assert merged[0]["volume_ratio_20d"] == 2.4
    assert merged[0]["rel_vol"] == 2.4
    assert merged[0]["source"] == "VOLUME_SURGE_20D"


def test_fallback_data_tidak_ada_tampil_netral(empty_orchestrator_cache):
    assert _volume_fields_for_row("BBCA", None) == {
        "volume_state": "NETRAL",
        "volume_ratio": None,
        "volume_label": None,
        "volume_delta": 0,
    }


def test_orchestrator_menang_atas_fallback_scanner(monkeypatch):
    """Single source of truth: verdict engine mengalahkan rel_vol scanner."""
    payload = {
        "verdict": {
            "action": "ACCUMULATE",
            "confidence": 74,
            "volume_confirmation": {
                "state": "CONFIRMED",
                "label": "Partisipasi Terkonfirmasi (2.30x)",
                "volume_ratio": 2.30,
                "confidence_delta": 8,
                "is_applicable": True,
            },
        }
    }
    monkeypatch.setattr(
        server.ChartServerHandler,
        "_orchestrated_cache",
        {"BBCA": (123.0, payload)},
    )

    fields = _volume_fields_for_row("BBCA", 0.41)
    assert fields["volume_state"] == "CONFIRMED"
    assert fields["volume_ratio"] == 2.30
    assert fields["volume_delta"] == 8
    # Helper hanya membaca — payload analisa tidak boleh dimutasi.
    assert payload["verdict"]["action"] == "ACCUMULATE"
    assert payload["verdict"]["confidence"] == 74


def test_volume_confirmation_rusak_jatuh_ke_fallback(monkeypatch):
    payload = {"verdict": {"volume_confirmation": "bukan-dict"}}
    monkeypatch.setattr(
        server.ChartServerHandler,
        "_orchestrated_cache",
        {"BBRI": (123.0, payload)},
    )
    fields = _volume_fields_for_row("BBRI", 1.40)
    assert fields["volume_state"] == "CONFIRMED"
    assert fields["volume_ratio"] == 1.40
    assert fields["volume_delta"] == 0
