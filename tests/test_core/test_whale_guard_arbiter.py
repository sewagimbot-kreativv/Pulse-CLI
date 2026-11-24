"""A1-A6: guard akumulasi senyap, arbiter, dan proksi whale intraday."""

from types import SimpleNamespace

import numpy as np
import pandas as pd

from pulse.core.analysis.bandarmology.whale import silent_accumulation_allowed
from pulse.core.analysis.intraday_whale_proxy import analyze_intraday_whale
from pulse.core.decision_arbiter import resolve_action


def _summary(net):
    return SimpleNamespace(foreign_net_buy=net)


def _flow(net, streak):
    return SimpleNamespace(total_foreign_net=net, current_streak=streak)


def test_guard_net_buy_10_hari_cukup():
    ok, reason = silent_accumulation_allowed([_summary(1e9)], _flow(1e9, 1), 1)
    assert ok is True and "10D" in reason


def test_guard_fallback_ke_summaries_bila_tanpa_cumulative():
    ok, reason = silent_accumulation_allowed([_summary(1e9)], None, 1)
    assert ok is True and "10D" in reason


def test_guard_streak_3_hari_cukup_walaupun_asing_net_sell():
    ok, reason = silent_accumulation_allowed([_summary(-1e9)], _flow(-5e9, 3), 3)
    assert ok is True and "3D" in reason


def test_guard_gagal_tanpa_keduanya():
    ok, reason = silent_accumulation_allowed([_summary(-1e9)], _flow(-5e9, 1), 1)
    assert ok is False and "Gagal" in reason


def test_arbiter_distribusi_menang_atas_skor_whale():
    d = resolve_action(
        dow_phase="DISTRIBUTION", verdict_action="AVOID / EXIT",
        whale_status="Akumulasi Senyap", whale_score=95, whale_silent_ok=True,
    )
    assert d["action_label"] == "AVOID"
    assert d["is_buy"] is False


def test_arbiter_status_bearish_menang_atas_skor():
    d = resolve_action(whale_status="Distribusi Whale", whale_score=95)
    assert d["action_label"] == "WATCH"


def test_arbiter_senyap_tanpa_guard_turun_ke_aliran_rutin():
    d = resolve_action(whale_status="Akumulasi Senyap", whale_score=90, whale_silent_ok=False)
    assert d["action_label"] == "ALIRAN RUTIN"


def test_arbiter_senyap_lolos_guard_boleh_buy():
    d = resolve_action(whale_status="Akumulasi Senyap", whale_score=90, whale_silent_ok=True)
    assert d["action_label"] == "ACCUM BUY" and d["is_buy"] is True


def test_arbiter_proxy_tidak_menimpa_avoid():
    d = resolve_action(
        dow_phase="MARKDOWN", verdict_action="AVOID / CASH",
        proxy_mode="PROXY", proxy_label="RS_DEFENSE",
    )
    assert d["action_label"] == "AVOID"


def test_proxy_mati_saat_eod_tersedia():
    d = analyze_intraday_whale(None, broker_eod_available=True)
    assert d["mode"] == "EOD_CONFIRMED"
    assert d["label"] == "EOD_OVERRIDE"


def test_proxy_selalu_bawa_disclaimer():
    n = 30
    close = np.linspace(100, 105, n)
    df = pd.DataFrame({
        "open": close, "high": close * 1.01, "low": close * 0.99,
        "close": close, "volume": [1e6] * n,
    })
    d = analyze_intraday_whale(df, {"vpd_state": "ABSORPTION", "close_pos": 0.6},
                               {"rs_z": 1.4, "benchmark_return": -0.8}, session="S2")
    assert d["mode"] == "PROXY"
    assert "BUKAN konfirmasi broker" in d["disclaimer"]
    assert d["score"] > 0
