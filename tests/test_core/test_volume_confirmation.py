"""Unit tests untuk konfirmasi partisipasi volume pada Master Verdict.

Doktrin yang dijaga: volume hanya *soft modifier* — menggeser confidence dan
menambah catatan naratif, TIDAK PERNAH mengubah `action` (tidak ada veto).
"""

from types import SimpleNamespace

from pulse.core.orchestrator import (
    apply_volume_confidence,
    evaluate_volume_confirmation,
)

OBV_INFLOW = "Confirmation Inflow (Volume Naik)"
OBV_BEARISH = "Bearish Divergence (Volume Drop)"
OBV_OUTFLOW = "Outflow / Volume Melemah"


def _tech(ratio, obv=OBV_INFLOW, pullback=False):
    return SimpleNamespace(
        volume_ratio=ratio,
        volume_spike="Volume Normal",
        obv_trend=obv,
        cmf_signal="Stealth Inflow",
        is_healthy_pullback=pullback,
    )


def test_volume_surge_markup_memberi_bonus_keyakinan():
    res = evaluate_volume_confirmation(_tech(2.3), "MARKUP", "RIDE THE TREND")
    assert res["state"] == "CONFIRMED"
    assert res["confidence_delta"] == 8
    assert apply_volume_confidence(88, res) == 95  # ceiling 95


def test_volume_tinggi_menengah_memberi_bonus_kecil():
    res = evaluate_volume_confirmation(_tech(1.4), "MARKUP", "RIDE THE TREND")
    assert res["state"] == "CONFIRMED"
    assert res["confidence_delta"] == 5


def test_volume_kering_plus_obv_divergen_tidak_memveto_action():
    tech = _tech(0.65, OBV_BEARISH)
    res = evaluate_volume_confirmation(tech, "MARKUP", "STRONG BUY / RIDE")
    assert res["state"] == "UNCONFIRMED"
    assert res["confidence_delta"] == -10
    # Aksi masukan tidak diubah oleh modul ini (tidak ada veto).
    assert "volume_confirmation" not in tech.__dict__
    assert apply_volume_confidence(74, res) == 64


def test_penalti_volume_dibatasi_floor_40():
    res = evaluate_volume_confirmation(_tech(0.5, OBV_BEARISH), "MARKUP", "ACCUMULATE")
    assert apply_volume_confidence(20, res) == 40


def test_volume_tinggi_dengan_obv_divergen_netral():
    res = evaluate_volume_confirmation(_tech(1.6, OBV_BEARISH), "MARKUP", "RIDE THE TREND")
    assert res["state"] == "NETRAL"
    assert res["confidence_delta"] == 0
    assert "Divergen" in res["label"]


def test_volume_kering_saat_pullback_sehat_dikecualikan():
    res = evaluate_volume_confirmation(
        _tech(0.55, pullback=True), "ACCUMULATION", "ACCUMULATE"
    )
    assert res["state"] == "NETRAL"
    assert res["confidence_delta"] == 0
    assert "Pullback Sehat" in res["label"]


def test_fase_bearish_tidak_dihukum_dua_kali():
    res = evaluate_volume_confirmation(_tech(0.4, OBV_OUTFLOW), "MARKDOWN", "AVOID / CASH")
    assert res["confidence_delta"] == 0
    assert res["is_applicable"] is False


def test_aksi_exit_tidak_dinilai_volume():
    res = evaluate_volume_confirmation(_tech(0.3, OBV_OUTFLOW), "MARKUP", "AVOID / EXIT")
    assert res["confidence_delta"] == 0
    assert res["is_applicable"] is False


def test_data_volume_tidak_tersedia_tidak_menghukum():
    res = evaluate_volume_confirmation(_tech(None), "MARKUP", "RIDE THE TREND")
    assert res["state"] == "NETRAL"
    assert res["confidence_delta"] == 0
    assert apply_volume_confidence(74, res) == 74


def test_action_tidak_pernah_diubah_oleh_modifier_volume():
    """Regression guard: modul volume tidak boleh menyentuh `action`."""
    import inspect

    from pulse.core import orchestrator as orch_mod

    source = inspect.getsource(orch_mod.evaluate_volume_confirmation)
    assert "master_action =" not in source
    assert "apply_volume_confidence" not in source
