"""Peringatan informasi RSI tinggi - BUKAN veto (kontrak 2026-11-30).

Calculate Once, Consume Everywhere: ambang dan teks peringatan RSI didefinisikan
di satu modul murni. Orchestrator memanggilnya sekali; decision gate, summary,
dan Screener Funnel hanya mengonsumsi string yang sudah jadi.
"""

from __future__ import annotations

RSI_HIGH_THRESHOLD = 72.0


def build_rsi_high_warning(rsi_14: float | None) -> str | None:
    """Kembalikan INFO peringatan bila RSI(14) tinggi; selain itu ``None``.

    Statusnya INFO: RSI tinggi BUKAN climax/distribution dan TIDAK boleh
    memicu veto, perubahan fase, maupun penalti skor.
    """
    if rsi_14 is None:
        return None
    try:
        value = float(rsi_14)
    except (TypeError, ValueError):
        return None
    if value < RSI_HIGH_THRESHOLD:
        return None
    return (
        f"INFO RSI: RSI(14) {value:.1f} sudah tinggi (overbought). "
        "Ini peringatan informasi, BUKAN veto/climax; tetap waspadai profit taking."
    )
