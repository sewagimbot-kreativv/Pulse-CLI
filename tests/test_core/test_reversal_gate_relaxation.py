"""Kontrak M3: SMC & RADAR tidak memblokir leader reversal."""

import inspect

from pulse.core.analysis.scalper_radar import TwoStageScalperRadar
from pulse.core.screener_funnel import ScreenerFunnel


def test_smc_retest_dilonggarkan_untuk_swing():
    src = inspect.getsource(ScreenerFunnel._verify_and_enrich)
    assert 'require_retest=(gaya != "swing")' in src


def test_radar_churning_menjadi_warning():
    src = inspect.getsource(TwoStageScalperRadar.scan_top_anomalies)
    assert '"churning_warning": churning_note' in src
    assert 'rej("churning_kalman")' in src


def test_radar_mtf_penalty_tidak_veto_bila_15m_bull():
    src = inspect.getsource(TwoStageScalperRadar.scan_top_anomalies)
    assert 'pen > 1 and dec.get("trend") != "BULL"' in src


def test_funnel_payload_membawa_net_edge():
    import inspect

    from pulse.web.server import ChartServerHandler

    src = inspect.getsource(ChartServerHandler._handle_api_screener_funnel)
    assert 'payload["net_edge"]' in src
    assert 'payload["net_edge_note"]' in src
