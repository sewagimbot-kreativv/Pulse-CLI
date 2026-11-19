"""
Smart Money Concepts (SMC) — Facade Publik
==========================================

Titik impor publik untuk analisis SMC. Implementasi dipecah agar tiap modul
tetap kecil dan fokus (Calculate Once, Consume Everywhere):

- ``smc_detectors.py``: detektor struktur murni (swing, BOS/MSS, FVG, OB,
  konfluensi, retest) + konstanta (``IDX_ROUNDTRIP_FEE``, ``MIN_SL_TICKS``,
  ``MIN_NET_RR``) dan dataclass ``Zone``.
- ``smc_plan.py``: rencana eksekusi (entry/SL/TP + net R:R setelah fee),
  invalidasi zona, dan gerbang keputusan ``evaluate_smc_gate``.

Modul ini hanya me-reekspor keduanya, sehingga pemanggil lama
(``from pulse.core.analysis.smc import ...``) tetap bekerja.
"""

from pulse.core.analysis.smc_detectors import (
    IDX_ROUNDTRIP_FEE,
    MIN_NET_RR,
    MIN_SL_TICKS,
    Zone,
    detect_bos_mss,
    detect_fvg,
    detect_order_blocks,
    detect_swing_points,
    find_confluence,
    is_retesting,
)
from pulse.core.analysis.smc_plan import (
    build_smc_execution_context,
    build_smc_plan,
    evaluate_smc_gate,
    invalidate_zone,
)

__all__ = [
    "IDX_ROUNDTRIP_FEE",
    "MIN_NET_RR",
    "MIN_SL_TICKS",
    "Zone",
    "build_smc_execution_context",
    "build_smc_plan",
    "detect_bos_mss",
    "detect_fvg",
    "detect_order_blocks",
    "detect_swing_points",
    "evaluate_smc_gate",
    "find_confluence",
    "invalidate_zone",
    "is_retesting",
]
