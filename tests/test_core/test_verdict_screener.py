"""Regresi panel Verdict Screener: mapping & bentuk baris."""

import pytest

from pulse.core.verdict_screener import (
    ACCUMULATE_BUY_MIN_CONFIDENCE,
    VerdictScreener,
    build_row,
    classify_verdict,
    normalize_tickers,
)


@pytest.mark.parametrize(
    "action, confidence, expected",
    [
        ("AVOID / CASH", 92, "AVOID"),
        ("AVOID / EXIT", 75, "AVOID"),
        ("TAKE PROFIT / REDUCE", 88, "WAIT"),
        ("STRONG BUY / RIDE", 88, "BUY"),
        ("RIDE THE TREND", 74, "BUY"),
        ("ACCUMULATE", 85, "BUY"),
        ("ACCUMULATE", 53, "WAIT"),
        ("ACCUMULATE (KALMAN RECLAIM)", 69, "WAIT"),
        ("ACCUMULATE / BUY ON WEAKNESS", 70, "BUY"),
        (None, 90, "WAIT"),
        ("", 90, "WAIT"),
    ],
)
def test_mapping_verdict(action, confidence, expected):
    assert classify_verdict(action, confidence) == expected


def test_ambang_accumulate_explisit():
    assert classify_verdict("ACCUMULATE", ACCUMULATE_BUY_MIN_CONFIDENCE - 1) == "WAIT"
    assert classify_verdict("ACCUMULATE", ACCUMULATE_BUY_MIN_CONFIDENCE) == "BUY"


def test_build_row_mengambil_semua_field_tampilan():
    state = {
        "name": "PT Bank Central Asia Tbk",
        "sector": "Financial Services",
        "price": 5550,
        "change_pct": -1.77,
        "verdict": {
            "action": "ACCUMULATE",
            "confidence": 69,
            "phase": "ACCUMULATION",
            "volume_confirmation": {"state": "UNCONFIRMED", "label": "Volume Kering (0.5x)"},
        },
    }
    row = build_row("bbca", state)
    assert row["ticker"] == "BBCA"
    assert row["name"] == "PT Bank Central Asia Tbk"
    assert row["sector"] == "Financial Services"
    assert row["price"] == 5550.0
    assert row["change_pct"] == -1.77
    assert row["verdict"] == "WAIT"
    assert row["confidence"] == 69
    assert row["volume_confirmation"]["state"] == "UNCONFIRMED"
    assert row["status"] == "ready"
    assert row["is_index"] is False


def test_build_row_menyertakan_tier_deepdive():
    from pulse.core.verdict_label import deepdive_recommendation

    state = {
        "name": "PT Bank Central Asia Tbk",
        "price": 5875,
        "verdict": {
            "action": "STRONG BUY / RIDE",
            "confidence": 88,
            "phase": "MARKUP (SWEET SPOT)",
        },
        "plan": {"trade_quality": "EXCELLENT", "rr_ratio": 2.6},
        "bandarmology": {"foreign_net_total": 5e9},
        "decision_gate": {"veto": False},
    }
    row = build_row("BBCA", state)
    assert row["tier"] == "STRONG_BUY"
    assert row["is_strong_buy"] is True
    assert row["is_buy"] is True
    assert row["deepdive_label"] == deepdive_recommendation(
        trade_quality="EXCELLENT", rr=2.6, foreign_net=5e9
    )["recom"]


def test_snapshot_summary_strong_buy():
    screener = VerdictScreener(analyze=lambda t: None, universe=["BBCA"], submit=_run_inline)
    screener._rows = {
        "BBCA": build_row("BBCA", {
            "verdict": {"action": "STRONG BUY / RIDE", "confidence": 88},
            "plan": {"trade_quality": "EXCELLENT", "rr_ratio": 2.6},
            "bandarmology": {"foreign_net_total": 5e9},
        }),
        "ANTM": build_row("ANTM", {
            "verdict": {"action": "AVOID / CASH", "confidence": 90, "phase": "MARKDOWN"},
        }),
    }
    snap = screener.snapshot()
    assert snap["summary"]["strong_buy"] == 1
    assert snap["summary"]["avoid"] == 1
    assert snap["summary"]["pending"] == 0


def test_baris_index_tidak_mengarang_confidence():
    state = {"name": "IDX COMPOSITE", "sector": "INDEKS", "price": 5152.48,
             "change_pct": -0.8, "verdict": {}}
    row = build_row("IHSG", state)
    assert row["is_index"] is True
    assert row["confidence"] is None
    assert row["verdict"] == "WAIT"
    assert row["tier"] == "WAIT"
    assert row["is_strong_buy"] is False  # indeks bukan saham


def _run_inline(coro):
    """Submit untuk test: jalankan coroutine di loop baru (tanpa server)."""
    import asyncio

    return asyncio.run(coro)


def test_prewarm_batch_sukses_dan_error_per_emiten():
    """Satu emiten gagal tidak boleh menghentikan batch; semua pending selesai."""
    import time

    from pulse.core.verdict_screener import VerdictScreener

    async def analyze(ticker):
        if ticker == "GAGAL":
            raise RuntimeError("orchestrator timeout")
        return {
            "success": True,
            "name": f"PT {ticker}",
            "sector": "Financial Services",
            "price": 1000,
            "change_pct": 0.5,
            "verdict": {"action": "STRONG BUY / RIDE", "confidence": 88},
        }

    screener = VerdictScreener(
        analyze=analyze,
        universe=["BBCA", "GAGAL", "IHSG"],
        submit=_run_inline,
    )
    screener.refresh(force=True)

    deadline = time.time() + 5
    while time.time() < deadline:
        snap = screener.snapshot()
        if not snap["pending"]:
            break
        time.sleep(0.05)

    snap = screener.snapshot()
    assert snap["pending"] == []
    assert snap["ready"] == 3
    by_ticker = {r["ticker"]: r for r in snap["results"]}
    assert by_ticker["BBCA"]["verdict"] == "BUY"
    assert by_ticker["BBCA"]["status"] == "ready"
    assert by_ticker["GAGAL"]["status"] == "error"
    assert by_ticker["GAGAL"]["verdict"] == "WAIT"
    assert "timeout" in by_ticker["GAGAL"]["error"]
    assert by_ticker["IHSG"]["is_index"] is True


def test_refresh_tidak_menjalankan_dua_prewarm_bersamaan():
    import time

    from pulse.core.verdict_screener import VerdictScreener

    calls = {"n": 0}

    async def analyze(ticker):
        calls["n"] += 1
        return {"success": True, "verdict": {"action": "AVOID", "confidence": 90}}

    screener = VerdictScreener(analyze=analyze, universe=["BBCA"], submit=_run_inline)
    first = screener.refresh(force=True)
    # Panggilan kedua sebelum thread pertama selesai harus ditolak (bukan memulai batch baru).
    second = screener.refresh(force=True)
    time.sleep(0.3)
    assert first is True
    assert second is False
    assert calls["n"] == 1  # satu emiten, satu batch — tidak digandakan


def test_confidence_di_clamp_dan_change_pct_tidak_di_clamp():
    state = {
        "price": "bukan-angka",
        "change_pct": -12.34,
        "verdict": {"action": "STRONG BUY / RIDE", "confidence": 250},
    }
    row = build_row("TEST", state)
    assert row["confidence"] == 100
    assert row["change_pct"] == -12.34
    assert row["price"] is None


def test_normalize_tickers_dari_watchlist():
    assert normalize_tickers(
        [" antm ", "ANTM.JK", "IDX:BBCA", "bukan-kode", "BMRI"], strict=True
    ) == ["ANTM", "BBCA", "BMRI"]
    assert normalize_tickers("bbca, ANTM", strict=True) == ["BBCA", "ANTM"]
    # Universe internal tetap menerima ticker sintetis lama (non-4-huruf).
    assert normalize_tickers(["GAGAL", "IHSG"]) == ["GAGAL", "IHSG"]


def test_add_universe_hanya_prewarm_ticker_baru():
    import time

    analyzed = []

    async def analyze(ticker):
        analyzed.append(ticker)
        return {
            "success": True,
            "name": f"PT {ticker}",
            "verdict": {"action": "ACCUMULATE", "confidence": 72},
        }

    screener = VerdictScreener(
        analyze=analyze, universe=["BBCA"], submit=_run_inline
    )
    screener.refresh(force=True)

    deadline = time.time() + 5
    while time.time() < deadline and screener.snapshot()["pending"]:
        time.sleep(0.05)

    result = screener.add_universe(["BBCA", "ANTM", "antm", "invalid"])
    deadline = time.time() + 5
    while time.time() < deadline and screener.snapshot()["pending"]:
        time.sleep(0.05)

    assert result["added"] == ["ANTM"]
    assert result["total"] == 2
    assert analyzed == ["BBCA", "ANTM"]  # BBCA tidak dihitung ulang
    snap = screener.snapshot()
    assert snap["universe"] == ["BBCA", "ANTM"]
    assert snap["total"] == 2
    assert snap["pending"] == []
