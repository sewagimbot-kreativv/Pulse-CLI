"""Ringkasan konfluensi MTF/SMC sebagai informasi (advisory).

Modul ini sengaja murni: menerima konteks yang SUDAH dihitung sekali oleh
orchestrator, lalu membentuk payload ringkas untuk UI. Tidak ada I/O dan tidak
ada kalkulasi indikator ulang — sesuai doktrin "Calculate Once, Consume
Everywhere".
"""

from typing import Any


def build_confluence_advisory(
    mtf_zone: dict[str, Any] | None,
    smc_context: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Rangkum zona MTF + konteks SMC tanpa mengubah level plan headline.

    Dipakai ketika level ENTRY/SL/TP headline berasal dari kalkulasi teknikal
    (kebijakan FIOS Deepdive). Garis ZONA dan catatan konfluensi tetap bisa
    ditampilkan, tetapi tidak boleh menimpa level eksekusi.
    """
    smc = smc_context if smc_context and smc_context.get("valid") else None
    mtf = mtf_zone if mtf_zone and mtf_zone.get("valid") else None
    if not smc and not mtf:
        return None

    mtf_zone_data = mtf or {}
    smc_data = smc or {}
    return {
        "valid": True,
        "basis": "smc_ob_fvg" if smc else "mtf_confluence",
        "entry": smc_data.get("entry") or mtf_zone_data.get("entry"),
        "sl": smc_data.get("sl") or mtf_zone_data.get("sl"),
        "tp": smc_data.get("tp"),
        "zone_low": mtf_zone_data.get("low"),
        "zone_high": mtf_zone_data.get("high"),
        "families": mtf_zone_data.get("families") or [],
        "retesting": bool(
            smc_data.get("retesting", mtf_zone_data.get("retest", False))
        ),
        "trend": smc_data.get("trend"),
        "bos_level": smc_data.get("bos_level"),
        "net_rr": smc_data.get("net_rr"),
        "note": smc_data.get("reason") or mtf_zone_data.get("note") or "",
    }
