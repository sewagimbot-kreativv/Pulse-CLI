"""Unit tests untuk Decision Gate Strip (3 gate, tanpa duplikasi level)."""

import re

from pulse.core.decision_gate import (
    MAX_REASON_LEN,
    MAX_TRIGGER_LEN,
    TOTAL_GATES,
    build_decision_gate,
)


def _state(**overrides):
    base = {
        "verdict": {"action": "WAIT", "confidence": 72},
        "plan": {"volume_ratio": 1.4, "entry_note": "Tunggu retest demand"},
        "dow": {"data_availability": "FULL", "smart_money_net": 2e9, "foreign_net": 1e9},
        "pullback": {"is_healthy_pullback": True, "confirmed_new_high": True,
                     "condition": "Pantulan terkonfirmasi"},
        "kalman_atr": {"churning_reason": "Stretch pucuk"},
        "whale": {},
        "bandarmology": {"risks": ["Distribusi di pucuk"]},
        "data_verified": True,
    }
    base.update(overrides)
    return base


def test_gate_lengkap_menghasilkan_ready():
    gate = build_decision_gate(_state())
    assert gate["status"] == "READY"
    assert gate["passed"] == TOTAL_GATES == gate["total"]
    assert gate["veto"] is False
    assert gate["trigger"] == "Tunggu retest demand."


def test_gate_tidak_lolos_menampilkan_missing_bukan_level():
    state = _state()
    state["dow"]["foreign_net"] = -1e9
    state["pullback"] = {"is_healthy_pullback": False, "condition": "Volume belum solid"}
    gate = build_decision_gate(state)
    assert gate["status"] == "WAIT"
    assert gate["passed"] < TOTAL_GATES
    assert "Volume belum solid" in gate["missing"]
    assert "Rp" not in gate["missing"], "Gate tidak boleh mengulang angka plan/chart"
    assert len(gate["reasons"]) <= 3


def test_veto_menang_atas_gate_lain():
    state = _state()
    state["plan"]["confluence_veto"] = True
    state["verdict"]["action"] = "AVOID"
    gate = build_decision_gate(state)
    assert gate["status"] == "VETO"
    assert gate["veto"] is True
    assert "Veto" in gate["missing"]


def test_data_tidak_lengkap_menurunkan_gate():
    state = _state()
    state["dow"]["data_availability"] = "TECHNICAL_ONLY"
    gate = build_decision_gate(state)
    assert gate["passed"] == TOTAL_GATES - 1
    assert gate["provenance"] == "TECHNICAL_ONLY"


def test_trigger_tidak_mengulang_level_harga():
    state = _state()
    state["plan"]["entry_note"] = (
        "SMC OB+FVG Rp 1.295-1.370 — tunggu retest zona; "
        "SL 1 tick di bawah OB; TP ke likuiditas terdekat"
    )
    gate = build_decision_gate(state)
    for token in ("Rp", "1.295", "SL", "TP"):
        assert token not in gate["trigger"], token
    assert "(>" not in gate["trigger"]
    assert "tunggu retest zona" in gate["trigger"]


def test_trigger_tidak_pernah_terputus_di_tengah_kata():
    state = _state()
    state["plan"]["entry_note"] = (
        "Konfluensi 4h: Kalman Lower 4h, Fib 0.786 4h, Support 1 (3 keluarga). "
        "Entry limit di zona, hindari mengejar harga"
    )
    gate = build_decision_gate(state)
    assert gate["trigger"] == (
        "Konfluensi 4h: Kalman Lower 4h, Fib 0.786 4h, Support 1 (3 keluarga). "
        "Entry limit di zona, hindari mengejar harga."
    )


def test_label_struktur_selamat_dari_pemotongan_angka():
    state = _state()
    state["plan"]["entry_note"] = "Fib 0.786 4h & Support 1 — 3 keluarga konfluensi"
    gate = build_decision_gate(state)
    for label in ("Fib 0.786", "Support 1", "3 keluarga"):
        assert label in gate["trigger"], label
    assert "( " not in gate["trigger"], "kurung kosong sisa pemotongan angka"


def test_trigger_panjang_dipotong_di_batas_kalimat():
    state = _state()
    state["plan"]["entry_note"] = (
        "Struktur sehat di atas Kalman. " + "Tunggu retest zona demand yang sudah teruji. " * 8
    )
    trigger = build_decision_gate(state)["trigger"]
    assert len(trigger) <= MAX_TRIGGER_LEN + 2
    assert trigger.endswith((".", " …"))
    assert not re.search(r"\w\u2026$", trigger), "elipsis tidak boleh menempel di tengah kata"
    assert "  " not in trigger


def test_missing_items_adalah_paragraf_utuh():
    state = _state()
    state["dow"]["foreign_net"] = -1e9
    state["pullback"] = {"is_healthy_pullback": False, "condition": "Volume belum solid"}
    gate = build_decision_gate(state)
    assert gate["missing_items"] == [
        "Volume belum solid.",
        "Konfirmasi flow (smart money + asing) belum solid.",
    ]
    assert all(item.endswith(".") for item in gate["missing_items"])
    assert gate["missing"] == " ".join(gate["missing_items"])


def test_semua_gate_lulus_tetap_punya_kesimpulan():
    gate = build_decision_gate(_state())
    assert gate["missing_items"] == ["Semua gate terpenuhi."]


def test_alasan_tidak_mengulang_baris_pemicu():
    state = _state()
    state["plan"]["entry_note"] = "Tunggu retest demand"
    state["pullback"]["condition"] = "Tunggu retest demand"
    gate = build_decision_gate(state)
    assert "Tunggu retest demand." not in gate["reasons"]
    assert gate["reasons"] == ["Stretch pucuk.", "Distribusi di pucuk."]


def test_angka_desimal_bukan_pembatas_kalimat():
    state = _state()
    state["kalman_atr"] = {}
    state["bandarmology"] = {"risks": []}
    state["pullback"]["condition"] = "Tunggu retest demand"  # duplikat pemicu -> diabaikan
    state["whale"] = {
        "short_trading_warning": "Awal peringatan. " + "Serapan institusi Rp 2.0B mendominasi pasar. " * 20
    }
    reason = build_decision_gate(state)["reasons"][0]
    assert "Rp 2.0B" in reason, "titik desimal tidak boleh memecah angka"
    assert not re.search(r"\d\.\s", reason)
    assert reason.endswith((".", " …"))
    assert len(reason) <= MAX_REASON_LEN + 2


# --------------------------------------------------------------------------
# Konfirmasi partisipasi volume: pass-through, BUKAN gate/veto.
# --------------------------------------------------------------------------

def test_volume_confirmation_diteruskan_tanpa_mengubah_status():
    """Payload volume dikirim ke UI, tetapi status gate tidak boleh berubah."""
    baseline = build_decision_gate(_state())

    state = _state()
    state["verdict"]["volume_confirmation"] = {
        "state": "UNCONFIRMED",
        "label": "Partisipasi Belum Terkonfirmasi (0.41x)",
        "note": "Kenaikan harga belum didukung partisipasi volume.",
        "confidence_delta": -10,
        "volume_ratio": 0.41,
        "is_applicable": True,
    }
    gate = build_decision_gate(state)

    assert gate["volume_confirmation"]["state"] == "UNCONFIRMED"
    # Tidak ada veto/gate baru: status & jumlah gate tetap identik.
    assert gate["status"] == baseline["status"]
    assert gate["veto"] == baseline["veto"]
    assert gate["passed"] == baseline["passed"]
    assert gate["total"] == baseline["total"]


def test_volume_unconfirmed_menjadi_alasan_pertama():
    state = _state()
    state["verdict"]["volume_confirmation"] = {
        "state": "UNCONFIRMED",
        "label": "Partisipasi Belum Terkonfirmasi (0.41x)",
        "note": "Volume kering (0.41x).",
        "confidence_delta": -10,
        "is_applicable": True,
    }
    gate = build_decision_gate(state)
    assert gate["reasons"][0].startswith("Partisipasi Belum Terkonfirmasi (0.41x)")
    assert "Volume kering (0.41x)" in gate["reasons"][0]


def test_volume_confirmed_tidak_menambah_alasan():
    state = _state()
    state["verdict"]["volume_confirmation"] = {
        "state": "CONFIRMED",
        "label": "Partisipasi Terkonfirmasi (2.30x)",
        "note": "Volume 2.30x rata-rata 20 hari.",
        "confidence_delta": 8,
        "is_applicable": True,
    }
    gate = build_decision_gate(state)
    assert gate["volume_confirmation"]["state"] == "CONFIRMED"
    assert not any("Partisipasi Terkonfirmasi" in r for r in gate["reasons"])


def test_volume_confirmation_absen_tetap_kompatibel():
    """Payload lama (tanpa volume_confirmation) tidak boleh error."""
    gate = build_decision_gate(_state())
    assert gate["volume_confirmation"] is None

    state = _state()
    state["verdict"]["volume_confirmation"] = "bukan-dict"
    assert build_decision_gate(state)["volume_confirmation"] is None


def test_warning_bear_regime_mengikuti_posisi_kalman_tf_operasional():
    """BEAR regime tidak boleh selalu ditulis 'di bawah Kalman'."""
    state = _state(mtf={"decision": {
        "bear_regime": True, "tf_operational": "15m", "trend": "BEAR",
        "kalman_release": True,
    }})
    gate = build_decision_gate(state)
    warning = next(item for item in gate["missing_items"] if "BEAR REGIME" in item)
    assert "di atas garis Kalman" in warning
    assert "di bawah garis Kalman" not in warning
    assert gate["status"] == "WARNING"

    state["mtf"]["decision"]["kalman_release"] = False
    warning = next(
        item for item in build_decision_gate(state)["missing_items"]
        if "BEAR REGIME" in item
    )
    assert "di bawah garis Kalman" in warning

