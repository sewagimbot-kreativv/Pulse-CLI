"""Tes kalkulator harga BEI (price_math): tick, lot, fee, dan gap SL."""

from decimal import Decimal

import pytest

from pulse.core import price_math as pm
from pulse.core.analysis.scalper_radar import idx_tick_size, tick_down, tick_nearest, tick_up
from pulse.core.analysis.smc_detectors import IDX_ROUNDTRIP_FEE, MIN_SL_TICKS


def test_tick_bucket_sesuai_fraksi_bei():
    assert pm.tick_size(150) == Decimal("1")
    assert pm.tick_size(199.99) == Decimal("1")
    assert pm.tick_size(200) == Decimal("2")
    assert pm.tick_size(499.99) == Decimal("2")
    assert pm.tick_size(500) == Decimal("5")
    assert pm.tick_size(1999.99) == Decimal("5")
    assert pm.tick_size(2000) == Decimal("10")
    assert pm.tick_size(4999.99) == Decimal("10")
    assert pm.tick_size(5000) == Decimal("25")


def test_wrapper_legacy_sama_dengan_decimal():
    assert idx_tick_size(150) == 1.0
    assert idx_tick_size(5000) == 25.0


def test_tick_up_down_nearest_tick_valid():
    assert tick_up(1001.0) == 1005
    assert tick_down(1001.0) == 1000
    assert tick_nearest(1002.0) == 1000
    assert tick_nearest(1003.0) == 1005
    assert tick_up(60.4) == 61
    assert tick_down(60.9) == 60


def test_hasil_selalu_kelipatan_tick():
    for price in (57.3, 199.99, 250.5, 1234.5, 2499.9, 5123.4):
        tick = pm.tick_size(price)
        for fn in (tick_up, tick_down, tick_nearest):
            assert fn(price) % tick == 0


def test_min_sl_gap_tiga_tick():
    assert pm.min_sl_gap(1000) == Decimal("15")
    assert pm.min_sl_gap(6000) == Decimal("75")
    assert MIN_SL_TICKS == 3


def test_lot_bulat_100_lembar():
    assert pm.LOT_SIZE == 100
    assert pm.round_to_lot(1234) == 1200
    assert pm.round_to_lot(100) == 100
    assert pm.round_to_lot(99) == 0
    assert pm.round_to_lot(0) == 0


def test_lots_from_risk():
    assert pm.lots_from_risk(1000000, 500) == 20
    assert pm.lots_from_risk(0, 500) == 0
    assert pm.lots_from_risk(1000000, 0) == 0


def test_fee_satu_definisi_decimal():
    assert pm.ROUNDTRIP_FEE_PCT == Decimal("0.004")
    assert IDX_ROUNDTRIP_FEE == 0.004
    assert IDX_ROUNDTRIP_FEE == float(pm.ROUNDTRIP_FEE_PCT)


def test_tick_pct_guardrail():
    assert pm.tick_pct(150) == pytest.approx(100 / 150)
    assert pm.tick_pct(0) == 0.0


def test_tick_up_down_monoton_dan_tidak_negatif():
    for price in (57.3, 250.5, 1234.5, 5123.4):
        assert tick_down(price) <= tick_nearest(price) <= tick_up(price)
        assert tick_down(price) > 0
