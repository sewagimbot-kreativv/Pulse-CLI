"""Dow Theory 4-phase analysis and screener package."""

from pulse.core.analysis.dow.formatter import (
    days_label,
    format_phase_scan,
    format_report,
    format_result_line,
    format_single,
)
from pulse.core.analysis.dow.models import (
    DowPhase,
    DowScreenReport,
    DowScreenResult,
    PhaseGrade,
)
from pulse.core.analysis.dow.rules import (
    calculate_pams,
    classify_dow_phase_strict,
)
from pulse.core.analysis.dow.screener import DowPhaseScreener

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
