"""Kalkulator harga BEI: sumber tunggal tick, lot, dan fee (Decimal).

Semua aritmetika harga/lot/fee memakai Decimal agar bebas error presisi float
(patuh .clinerules:16 Financial Precision), lalu diekspos dalam tipe yang
kompatibel dengan pemanggil lama (int rupiah, float rasio).

Modul ini TIDAK melakukan I/O dan TIDAK menghitung indikator; hanya matematika
tick-valid BEI (Calculate Once, Consume Everywhere).
"""

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

# Fraksi harga BEI (tick size) per rentang harga, dalam rupiah (exact).
_TICK_LADDER = (
    (Decimal("200"), Decimal("1")),
    (Decimal("500"), Decimal("2")),
    (Decimal("2000"), Decimal("5")),
    (Decimal("5000"), Decimal("10")),
)
_TICK_TOP = Decimal("25")

# Fee round-trip IDX (beli ~0.15% + jual ~0.25%): satu-satunya definisi.
ROUNDTRIP_FEE_PCT = Decimal("0.004")
IDX_ROUNDTRIP_FEE = float(ROUNDTRIP_FEE_PCT)

# 1 lot = 100 lembar saham (BEI).
LOT_SIZE = 100

# Cut loss wajib berjarak minimal N tick dari entry.
MIN_SL_TICKS = 3


def _to_decimal(price):
    if isinstance(price, Decimal):
        return price
    if isinstance(price, float):
        # repr() mempertahankan nilai float tanpa artefak biner.
        return Decimal(repr(price))
    return Decimal(str(price))


def tick_size(price):
    """Fraksi harga BEI (Decimal) untuk satu level harga."""
    px = _to_decimal(price)
    for threshold, tick in _TICK_LADDER:
        if px < threshold:
            return tick
    return _TICK_TOP


def idx_tick_size(price):
    """Kompatibilitas: fraksi harga BEI sebagai float."""
    return float(tick_size(price))


def _quantize(value, tick, rounding):
    units = (value / tick).quantize(Decimal("1"), rounding=rounding)
    return int(units * tick)


def tick_up(price):
    """Bulatkan ke ATAS ke fraksi BEI (trigger beli)."""
    px = _to_decimal(price)
    return _quantize(px, tick_size(px), ROUND_CEILING)


def tick_down(price):
    """Bulatkan ke BAWAH ke fraksi BEI (cut loss)."""
    px = _to_decimal(price)
    return _quantize(px, tick_size(px), ROUND_FLOOR)


def tick_nearest(price):
    """Bulatkan ke fraksi BEI terdekat (target); seri dibulatkan ke atas."""
    px = _to_decimal(price)
    return _quantize(px, tick_size(px), ROUND_HALF_UP)


def min_sl_gap(price):
    """Jarak SL minimal (MIN_SL_TICKS tick) dalam rupiah, sebagai Decimal."""
    return tick_size(price) * MIN_SL_TICKS


def round_to_lot(shares):
    """Bulatkan jumlah lembar ke BAWAH ke kelipatan 1 lot (100 lembar)."""
    return _quantize(_to_decimal(shares), Decimal(LOT_SIZE), ROUND_FLOOR)


def lots_from_risk(risk_budget, per_share_risk):
    """Jumlah lot dari budget risiko dan risiko per lembar (0 bila tak valid)."""
    budget = _to_decimal(risk_budget)
    risk = _to_decimal(per_share_risk)
    if risk <= 0 or budget <= 0:
        return 0
    shares = (budget / risk).quantize(Decimal("1"), rounding=ROUND_FLOOR)
    return round_to_lot(shares) // LOT_SIZE


def tick_pct(price):
    """Ukuran 1 tick sebagai persen harga (guardrail tick-valid BEI)."""
    px = _to_decimal(price)
    if px <= 0:
        return 0.0
    return float(tick_size(px) / px * Decimal(100))
