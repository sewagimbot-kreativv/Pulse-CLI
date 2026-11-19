"""Unit tests untuk Decision Gate Strip (3 gate, tanpa duplikasi level)."""

from pulse.core.decision_gate import TOTAL_GATES, build_decision_gate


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
    assert gate["trigger"] == "Tunggu retest demand"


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
