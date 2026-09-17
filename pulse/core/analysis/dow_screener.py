"""
Dow Theory Phase Screener — 4-Phase Detection Engine.

Backward-compatible module exposing DowPhaseScreener, DowPhase, and all models
from the modular pulse.core.analysis.dow package.
"""

from pulse.core.analysis.dow import (
    DowPhase,
    DowPhaseScreener,
    DowScreenReport,
    DowScreenResult,
    PhaseGrade,
    calculate_pams,
    classify_dow_phase_strict,
    days_label,
    format_phase_scan,
    format_report,
    format_result_line,
    format_single,
)

__all__ = [
    "DowPhase",
    "PhaseGrade",
    "DowScreenResult",
    "DowScreenReport",
    "DowPhaseScreener",
    "calculate_pams",
    "classify_dow_phase_strict",
    "format_report",
    "format_single",
    "format_phase_scan",
    "format_result_line",
    "days_label",
]
