"""Relative Strength vs IHSG — bagian yang hilang dari engine lama (Run 4).

Tidak ada satu pun kode di repo yang menghitung `r_saham − beta·r_IHSG`.
Padahal di regime bearish inilah satu-satunya cara sistematis menemukan emiten
yang "bertahan saat indeks dilempar": residual return positif.

Modul murni, tanpa I/O. Rentang waktu benchmark HARUS sama dengan saham.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

DEFAULT_WINDOW = 20


def _neutral(reason: str) -> dict[str, Any]:
    return {
        "available": False, "rs_z": 0.0, "beta": 1.0,
        "stock_return": 0.0, "benchmark_return": 0.0,
        "residual": 0.0, "bars": 0, "reason": reason,
    }


def compute_relative_strength(
    df_stock: pd.DataFrame | None,
    df_benchmark: pd.DataFrame | None,
    window: int = DEFAULT_WINDOW,
) -> dict[str, Any]:
    """Beta-adjusted residual return, dinormalisasi jadi skor-Z.

    rs_z >= 1 berarti saham mengungguli IHSG secara signifikan pada jendela
    terakhir setelah menyesuaikan sensitivitas (beta) terhadap indeks.
    """
    if df_stock is None or df_benchmark is None:
        return _neutral("Data saham/benchmark tidak tersedia")
    if "close" not in df_stock.columns or "close" not in df_benchmark.columns:
        return _neutral("Kolom close tidak tersedia")

    stock = df_stock["close"].astype(float).rename("stock")
    bench = df_benchmark["close"].astype(float).rename("bench")
    aligned = pd.concat([stock, bench], axis=1, join="inner").dropna()
    if len(aligned) < max(10, window // 2):
        return _neutral("Data sejajar tidak cukup")

    r_stock = aligned["stock"].pct_change()
    r_bench = aligned["bench"].pct_change()
    cov = r_stock.rolling(window, min_periods=window).cov(r_bench)
    var = r_bench.rolling(window, min_periods=window).var()
    beta = (cov / var).replace([np.inf, -np.inf], np.nan).clip(0.0, 2.0).fillna(1.0)
    residual = r_stock - beta * r_bench

    tail = residual.tail(window).dropna()
    if tail.empty:
        return _neutral("Residual tidak cukup")
    std = float(tail.std())
    rs_z = float(tail.sum() / (std * np.sqrt(len(tail)))) if std > 0 else 0.0
    if not np.isfinite(rs_z):
        rs_z = 0.0

    stock_return = float(aligned["stock"].iloc[-1] / aligned["stock"].iloc[-window - 1] - 1.0) \
        if len(aligned) > window else 0.0
    benchmark_return = float(aligned["bench"].iloc[-1] / aligned["bench"].iloc[-window - 1] - 1.0) \
        if len(aligned) > window else 0.0

    return {
        "available": True,
        "rs_z": round(rs_z, 4),
        "beta": round(float(beta.iloc[-1]), 4),
        "stock_return": round(stock_return * 100.0, 4),
        "benchmark_return": round(benchmark_return * 100.0, 4),
        "residual": round(float(tail.sum() * 100.0), 4),
        "bars": int(len(tail)),
        "reason": "ok",
    }
