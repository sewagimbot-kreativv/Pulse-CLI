"""Proksi whale saat sesi bursa berjalan (Run audit 2026-11, A5).

Kode broker Stockbit baru terbuka pada End-of-Day. Saat bursa berjalan engine
tidak boleh mengaku tahu identitas bandar — tetapi ia masih bisa membaca
**jejak harga-volume**: order block yang di-reclaim, absorpsi suplai, dan
pertahanan relative strength saat IHSG turun.

Modul murni: tanpa I/O, tanpa fetch, tanpa klaim EOD.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from pulse.core.analysis.smc_detectors import detect_order_blocks

PROXY_DISCLAIMER = (
    "Kode broker belum tersedia saat sesi (IDX membuka EOD). Ini proksi "
    "harga-volume, BUKAN konfirmasi broker; EOD akan menggantikan proksi ini."
)


def _empty(reason: str = "Data intraday tidak tersedia") -> dict[str, Any]:
    return {
        "mode": "PROXY",
        "score": 0.0,
        "label": "NO_PROXY",
        "evidence": [reason],
        "session": "UNKNOWN",
        "as_of": None,
        "disclaimer": PROXY_DISCLAIMER,
    }


def analyze_intraday_whale(
    df_15m: pd.DataFrame | None,
    volume_flow: dict[str, Any] | None = None,
    relative_strength: dict[str, Any] | None = None,
    snapshot: dict[str, Any] | None = None,
    broker_eod_available: bool = False,
    session: str | None = None,
) -> dict[str, Any]:
    """Bangun proksi jejak whale intraday.

    `broker_eod_available=True` ⇒ kembalikan mode EOD_CONFIRMED tanpa proksi:
    data broker asli selalu menang.
    """
    if broker_eod_available:
        return {
            "mode": "EOD_CONFIRMED", "score": 0.0, "label": "EOD_OVERRIDE",
            "evidence": ["Data broker EOD tersedia — proksi dinonaktifkan"],
            "session": session or "CLOSED", "as_of": None,
            "disclaimer": "Dinilai dari broker summary resmi EOD.",
        }
    if df_15m is None or len(df_15m) < 20:
        return _empty()

    vf = volume_flow or {}
    rs = relative_strength or {}
    snap = snapshot or {}
    close = df_15m["close"].astype(float)
    price = float(close.iloc[-1])
    evidence: list[str] = []
    score = 0.0

    # 1. Order block bullish yang sedang di-retest / baru direclaim.
    try:
        zones = [z for z in detect_order_blocks(df_15m, lookback=60)
                 if z.direction == "bullish"]
        if zones:
            nearest = max(zones, key=lambda z: z.mid)
            if nearest.low * 0.995 <= price <= nearest.high * 1.01:
                score += 25.0
                evidence.append(
                    f"OB+FVG bullish {nearest.mid:,.0f} direclaim (usia {nearest.age_bars} bar)"
                )
    except Exception:
        pass

    # 2. Absorpsi suplai: VPD ABSORPTION + close tidak di dasar.
    if str(vf.get("vpd_state") or "") == "ABSORPTION" and float(vf.get("close_pos") or 0) >= 0.35:
        score += 25.0
        evidence.append(
            f"Absorpsi: harga turun/volume naik, close {float(vf['close_pos']):.0%} rentang"
        )

    # 3. Partisipasi volume relatif (ternormalisasi ADV20).
    obv_z = float(vf.get("obv_z") or 0.0)
    if obv_z >= 0.20:
        score += 15.0
        evidence.append(f"Signed volume positif (obv_z {obv_z:+.2f})")

    # 4. Pertahanan relative strength saat IHSG melemah.
    rs_z = float(rs.get("rs_z") or 0.0)
    bench = float(rs.get("benchmark_return") or 0.0)
    if rs_z >= 1.0 and bench < 0:
        score += 25.0
        evidence.append(f"RS {rs_z:+.2f} saat IHSG {bench:+.2f}%")

    # 5. Ekspansi nilai transaksi intraday.
    rel_vol = float(snap.get("rel_vol") or 0.0)
    if rel_vol >= 1.05:
        score += 10.0
        evidence.append(f"rel_vol {rel_vol:.2f}x")

    if not evidence:
        evidence.append("Tidak ada jejak absorpsi yang memadai")

    score = round(float(np.clip(score, 0.0, 100.0)), 2)
    if score >= 60 and rs_z >= 1.0:
        label = "RS_DEFENSE"
    elif score >= 45:
        label = "OB_RECLAIM"
    elif score >= 25:
        label = "ABSORPTION_BAR"
    else:
        label = "NO_PROXY"

    return {
        "mode": "PROXY",
        "score": score,
        "label": label,
        "evidence": evidence,
        "session": session or "UNKNOWN",
        "as_of": snap.get("trade_time"),
        "disclaimer": PROXY_DISCLAIMER,
    }
