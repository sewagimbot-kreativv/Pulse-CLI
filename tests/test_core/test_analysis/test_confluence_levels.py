"""Regresi payload advisory: konfluensi jadi info, bukan level headline."""

from pulse.core.analysis.confluence_levels import build_confluence_advisory

MTF_ZONE = {
    "valid": True, "entry": 980.0, "low": 975.0, "high": 985.0, "sl": 970.0,
    "families": ["swing", "kalman", "smc"], "retest": True,
    "note": "Konfluensi 15m",
}

SMC = {
    "valid": True, "entry": 990.0, "sl": 985.0, "tp": 1010.0,
    "zone": "OB+FVG", "retesting": False, "net_rr": 1.5,
    "trend": "bullish", "bos_level": 1015.0, "reason": "",
}


def test_advisory_dari_zona_mtf():
    result = build_confluence_advisory(MTF_ZONE, None)
    assert result is not None
    assert result["basis"] == "mtf_confluence"
    assert result["entry"] == 980.0
    assert result["zone_low"] == 975.0 and result["zone_high"] == 985.0
    assert result["retesting"] is True


def test_advisory_smc_menang_tapi_zona_mtf_tetap_tampil():
    result = build_confluence_advisory(MTF_ZONE, SMC)
    assert result["basis"] == "smc_ob_fvg"
    assert result["entry"] == 990.0
    assert result["zone_low"] == 975.0 and result["zone_high"] == 985.0
    assert result["net_rr"] == 1.5
    assert result["families"] == ["swing", "kalman", "smc"]


def test_advisory_tidak_tersedia():
    assert build_confluence_advisory(None, None) is None
    assert build_confluence_advisory({"valid": False}, {"valid": False}) is None
