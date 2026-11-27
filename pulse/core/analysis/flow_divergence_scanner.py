"""Pemilih emiten Flow Bullish Divergence untuk Screener Matrix.

Modul ini HANYA memilih emiten. Seluruh angka flow berasal dari
``pulse.core.analysis.volume_flow.analyze_volume_flow`` — satu definisi kanonik
di mana ``ABSORPTION`` = "Bullish Divergence (Hidden Acc)" (harga melemah tapi
volume/OBV naik). Tidak ada kalkulasi indikator duplikat di sini, sesuai
doktrin "Calculate Once, Consume Everywhere".
"""

from __future__ import annotations

import asyncio
from typing import Any

from pulse.core.analysis.volume_flow import analyze_volume_flow
from pulse.utils.logger import get_logger

log = get_logger(__name__)

HISTORY_PERIOD = "3mo"
MAX_SCAN = 120       # batas emiten yang diuji per pengambilan (paling likuid)
MAX_RESULTS = 15     # baris yang tampil di dock screener
CONCURRENCY = 5      # selaras dengan fetch_volume_surge_20d


async def scan_bullish_flow_divergence(
    candidates: list[dict[str, Any]],
    limit: int = MAX_RESULTS,
) -> list[dict[str, Any]]:
    """Kembalikan kandidat dengan state flow kanonik ``ABSORPTION``.

    ``candidates`` memakai kontrak baris ``MarketUniverseScanner`` (field
    ``code``). Field flow hasil engine kanonik ikut disertakan agar pemanggil
    tinggal mengonsumsinya — tidak menghitung ulang.
    """
    if not candidates:
        return []

    try:
        from pulse.core.data.yfinance import YFinanceFetcher
    except Exception as exc:  # pragma: no cover - dependency guard
        log.warning(f"[FlowDivergence] fetcher histori tidak tersedia: {exc}")
        return []

    fetcher = YFinanceFetcher()
    sem = asyncio.Semaphore(CONCURRENCY)

    async def _check(item: dict[str, Any]) -> dict[str, Any] | None:
        code = str(item.get("code") or "").strip().upper()
        if not code:
            return None
        async with sem:
            df = await asyncio.to_thread(fetcher.get_history_df, code, HISTORY_PERIOD)
        if df is None or getattr(df, "empty", True):
            return None
        try:
            flow = analyze_volume_flow(df)
        except Exception as exc:
            log.debug(f"[FlowDivergence] gagal menilai {code}: {exc}")
            return None
        if str(flow.get("vpd_state")) != "ABSORPTION":
            return None
        return {
            **item,
            "code": code,
            "flow_state": "ABSORPTION",
            "flow_score": float(flow.get("flow_score") or 0.0),
            "obv_z": float(flow.get("obv_z") or 0.0),
            "cmf": float(flow.get("cmf") or 0.0),
            "p_pct": float(flow.get("p_pct") or 0.0),
            "v_pct": float(flow.get("v_pct") or 0.0),
            "flow_detail": str(flow.get("vpd_detail") or ""),
        }

    checked = await asyncio.gather(*[_check(i) for i in candidates[:MAX_SCAN]])
    hits = [x for x in checked if x]
    hits.sort(key=lambda x: (-x["flow_score"], -float(x.get("value_traded") or 0.0)))
    if hits:
        log.info(
            f"[FlowDivergence] {len(hits)} emiten ABSORPTION dari "
            f"{min(len(candidates), MAX_SCAN)} kandidat yang diuji"
        )
    return hits[:limit]
