"""Regime Context — konteks besar, BUKAN veto (Run 4, audit 2026-11).

Doktrin dua jalur:
- Jalur A (REGIME, 1D/1W + IHSG): mengatur playbook, plafon TP, sizing,
  time-stop, dan disclaimer. TIDAK PERNAH memblokir kandidat.
- Jalur B (SETUP, TF operasional 15m/4H): yang memutuskan entry.

Modul murni: tanpa I/O, tanpa efek samping.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from pulse.core.analysis.kalman import (
    calculate_kalman_corridor,
    evaluate_kalman_structure,
    kalman_position_phrase,
)

TF_EPS_1D = 0.12  # %/bar, sama dengan mtf.TF_EPS_PCT["1d"]

BEAR_SETUPS = ("BOUNCE_CLIMAX", "RS_LEADER_BEAR", "OPEN_LOW_REVERSAL")
BEAR_BTST_SETUPS = BEAR_SETUPS + ("CLOSE_STRENGTH_BTST",)
RANGE_SETUPS = ("BOUNCE_CLIMAX", "SLEEPER_BREAKOUT", "OPEN_LOW_REVERSAL")
BULL_SETUPS = ("EXTENDED_MOMENTUM_BULL", "CLOSE_STRENGTH_BTST")


@dataclass(frozen=True)
class RegimeContext:
    """Satu kontrak regime yang dikonsumsi semua lapisan engine."""

    label: str                       # BEAR | RANGE | BULL
    major_trend: str                 # tren Kalman harian
    below_kalman: bool               # STRICT: stretch_pct < 0 (tanpa toleransi)
    kalman_fv: float | None
    kalman_stretch_pct: float | None
    ihsg_change_pct: float | None
    ihsg_below_kalman: bool
    tf_operational: str
    tf_trend: str
    playbook: str
    allowed_setups: tuple[str, ...]
    tp_cap_pct: float
    size_multiplier: float
    time_stop: str
    # Stretch IHSG yang sudah dihitung _major_state(), dipakai narasi.
    ihsg_kalman_stretch_pct: float | None = None
    macro_regime: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_bear(self) -> bool:
        return self.label == "BEAR"


def _major_state(df: pd.DataFrame | None) -> dict[str, Any]:
    """Posisi harga harian terhadap garis Kalman + velocity."""
    unknown = {
        "available": False, "below": False, "trend": "UNKNOWN",
        "fair_value": None, "stretch": None, "velocity": 0.0,
    }
    if df is None or len(df) < 25 or "close" not in df.columns:
        return unknown
    closes = df["close"].dropna().astype(float).to_numpy()
    if len(closes) < 25:
        return unknown
    price = float(closes[-1])
    kinfo = calculate_kalman_corridor(closes)
    kstruct = evaluate_kalman_structure(price, kinfo)
    if not kstruct["available"]:
        return unknown
    # Disclaimer memakai pengertian HARFIAH "di bawah Kalman": tanpa toleransi
    # 0,5% yang dipakai evaluate_kalman_structure untuk noise pembulatan tick.
    stretch = float(kstruct["stretch_pct"])
    velocity = float(kinfo.get("velocity_pct") or 0.0)
    below = stretch < 0.0
    if below and velocity <= 0.0:
        trend = "BEAR"
    elif (not below) and velocity >= TF_EPS_1D:
        trend = "BULL"
    else:
        trend = "RANGE"
    return {
        "available": True, "below": below, "trend": trend,
        "fair_value": float(kstruct["fair_value"]), "stretch": stretch,
        "velocity": velocity,
    }


def build_regime_context(
    daily_df: pd.DataFrame | None,
    ihsg_df: pd.DataFrame | None,
    mtf_decision: dict[str, Any] | None,
    style: str = "intraday",
    macro_regime: str | None = None,
    ihsg_change_pct: float | None = None,
) -> RegimeContext:
    """Bangun regime dari data harian saham + IHSG dan keputusan MTF."""
    major = _major_state(daily_df)
    bench = _major_state(ihsg_df)
    notes: list[str] = []

    bearish = bool(major["below"] and major["velocity"] <= 0.0)
    if bench["available"] and bench["below"]:
        bearish = True
        notes.append("IHSG juga di bawah garis Kalman harian")
    bullish = (not bearish) and major["available"] and major["trend"] == "BULL"

    label = "BEAR" if bearish else ("BULL" if bullish else "RANGE")
    mtf = mtf_decision or {}
    op_tf = str(mtf.get("tf_operational") or ("15m" if style in ("intraday", "btst", "scalp") else "4h"))
    op_trend = str(mtf.get("trend") or "UNKNOWN")

    if label == "BEAR":
        playbook = "BOUNCE"
        allowed = BEAR_BTST_SETUPS if style == "btst" else (
            () if style == "swing" else BEAR_SETUPS
        )
        tp_cap, size_mult = (1.5 if style == "btst" else 2.5), 0.30
        time_stop = "auto-exit 09:30 WIB" if style == "btst" else "flat sebelum 15:30 WIB"
    elif label == "RANGE":
        playbook, allowed, tp_cap, size_mult = "BOUNCE", RANGE_SETUPS, 3.0, 0.60
        time_stop = "flat sebelum penutupan"
    else:
        playbook, allowed, tp_cap, size_mult = "MOMENTUM", BULL_SETUPS, 8.0, 1.0
        time_stop = "10 hari (swing)"

    return RegimeContext(
        label=label,
        major_trend=str(major["trend"]),
        below_kalman=bool(major["below"]),
        kalman_fv=major["fair_value"],
        kalman_stretch_pct=major["stretch"],
        ihsg_change_pct=ihsg_change_pct,
        ihsg_below_kalman=bool(bench["available"] and bench["below"]),
        ihsg_kalman_stretch_pct=bench["stretch"],
        tf_operational=op_tf,
        tf_trend=op_trend,
        playbook=playbook,
        allowed_setups=allowed,
        tp_cap_pct=tp_cap,
        size_multiplier=size_mult,
        time_stop=time_stop,
        macro_regime=macro_regime,
        notes=tuple(notes),
    )


def build_disclaimer(regime: RegimeContext, ticker: str) -> dict[str, Any]:
    """Teks wajib tampil di UI, chat AI, dan jurnal."""
    if not regime.is_bear:
        return {
            "level": "INFO",
            "headline": f"Regime {regime.label} · {regime.playbook}",
            "body": (
                f"Setup {regime.playbook} pada TF {regime.tf_operational}. "
                f"Bukan ajakan jual/beli; keputusan investasi di tangan Anda."
            ),
            "must_show": False,
        }

    stretch = regime.kalman_stretch_pct
    stretch_txt = f"{stretch:+.1f}%" if stretch is not None else "n/a"
    fv_txt = f"Rp {regime.kalman_fv:,.0f}" if regime.kalman_fv else "n/a"
    ihsg_txt = (
        f"{regime.ihsg_change_pct:+.2f}%" if regime.ihsg_change_pct is not None else "n/a"
    )
    # Frasa mengikuti data yang sudah dihitung, bukan label BEAR: IHSG saja
    # bisa membuat regime bearish saat saham masih di atas Kalman.
    ihsg_pos = kalman_position_phrase(
        stretch_pct=regime.ihsg_kalman_stretch_pct,
        price_above=False if regime.ihsg_below_kalman else None,
    )
    saham_pos = kalman_position_phrase(
        stretch_pct=stretch,
        price_above=False if regime.below_kalman else None,
    )
    body = (
        f"TREN BESAR MASIH BEARISH — IHSG {ihsg_txt}"
        + (f" dan {ihsg_pos} Kalman harian" if regime.ihsg_below_kalman else "")
        + f". {ticker} {saham_pos} garis Kalman harian (FV {fv_txt}, stretch {stretch_txt}). "
        + "Ini setup berdurasi terbatas pada TF operasional, BUKAN pembalikan tren "
        + f"harian/mingguan. TP dibatasi {regime.tp_cap_pct:.1f}%, posisi "
        + f"{regime.size_multiplier:.0%} dari normal, {regime.time_stop}. "
        + "Bukan ajakan jual/beli; keputusan investasi di tangan Anda."
    )
    return {
        "level": "BEAR",
        "headline": "⚠️ TREN BESAR MASIH BEARISH — setup terbatas",
        "body": body,
        "must_show": True,
    }
