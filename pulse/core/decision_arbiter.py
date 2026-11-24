"""Arbiter keputusan tunggal (Run audit 2026-11, A6).

Sebelumnya Screener Matrix, panel FIOS, CIO thesis, dan panel Bandarmology
masing-masing menghasilkan label sendiri. Modul ini menjadi SATU-SATUNYA
tempat mengubah sekumpulan sinyal menjadi satu `action_label` yang boleh
ditampilkan. Label lain tetap boleh tampil sebagai KONTEKS, bukan vonis.
"""

from __future__ import annotations

from typing import Any

BEARISH_PHASES = ("DISTRIBUTION", "MARKDOWN")
BEARISH_WHALE = (
    "Distribusi Whale",
    "Pancingan Beli",
    "Tukar Lot Simetris",
    "Jebakan Short Trading",
)
BULLISH_LABELS = ("WHALE ACCUM", "ACCUM BUY", "STRONG BUY", "BUY")


def _has(text: Any, needles: tuple[str, ...]) -> bool:
    value = str(text or "").upper()
    return any(n.upper() in value for n in needles)


def resolve_action(
    *,
    dow_phase: str | None = None,
    verdict_action: str | None = None,
    trade_quality: str | None = None,
    veto: bool = False,
    whale_status: str | None = None,
    whale_score: float = 0.0,
    whale_silent_ok: bool = False,
    proxy_mode: str | None = None,
    proxy_label: str | None = None,
    regime_label: str | None = None,
    data_verified: bool = True,
) -> dict[str, Any]:
    """Kembalikan satu label aksi final beserta alasannya."""
    reasons: list[str] = []
    phase_bear = _has(dow_phase, BEARISH_PHASES)
    action_bear = _has(verdict_action, ("AVOID", "EXIT", "CASH", "CUT LOSS", "STOP"))
    whale_bear = _has(whale_status, BEARISH_WHALE)
    quality_bad = _has(trade_quality, ("AVOID", "HIGH_RISK"))

    if veto or phase_bear or action_bear or quality_bad:
        reasons.append(
            f"veto={veto}, phase={dow_phase}, action={verdict_action}, quality={trade_quality}"
        )
        return {
            "action_label": "AVOID",
            "is_buy": False,
            "reason": "Konfirmasi bearish/struktural — label akumulasi dilarang: " + "; ".join(reasons),
            "context_only": True,
        }

    if whale_bear or float(whale_score or 0) <= 45:
        reasons.append(f"whale_status={whale_status}, score={whale_score}")
        return {
            "action_label": "WATCH",
            "is_buy": False,
            "reason": "Whale dalam distribusi/skor rendah; skor tidak boleh menimpa status: " + "; ".join(reasons),
            "context_only": True,
        }

    if _has(whale_status, ("Akumulasi Senyap",)):
        if not whale_silent_ok:
            return {
                "action_label": "ALIRAN RUTIN",
                "is_buy": False,
                "reason": "Akumulasi senyap gagal guard: bukan net buy asing 10D dan streak < 3",
                "context_only": True,
            }
        return {
            "action_label": "ACCUM BUY",
            "is_buy": True,
            "reason": "Akumulasi senyap lolos guard 10D/streak 3D; ukuran disesuaikan regime",
            "context_only": False,
        }

    # Proksi intraday hanya booster, tidak pernah mengubah AVOID/WATCH di atas.
    if str(proxy_mode or "").upper() == "PROXY" and _has(proxy_label, ("RS_DEFENSE", "OB_RECLAIM")):
        return {
            "action_label": "WATCH (PROXY)",
            "is_buy": False,
            "reason": f"Proksi {proxy_label} terdeteksi, menunggu konfirmasi broker EOD",
            "context_only": True,
        }

    if not data_verified:
        return {
            "action_label": "WATCH",
            "is_buy": False,
            "reason": "Data broker belum terverifikasi",
            "context_only": True,
        }

    return {
        "action_label": "ACCUM BUY" if _has(verdict_action, ("ACCUMULATE", "RIDE")) else "WATCH",
        "is_buy": _has(verdict_action, ("ACCUMULATE", "RIDE")),
        "reason": f"Tidak ada kontradiksi; verdict={verdict_action}, regime={regime_label}",
        "context_only": False,
    }
