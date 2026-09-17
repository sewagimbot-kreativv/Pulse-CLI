"""
Data Model & Enum Configuration - FIOS Screener Composer Engine (v2)

Mendefinisikan parameter konfigurasi, filter modular, dan struktur data hasil
untuk custom screener composer berbasis SAPTA Engine & Live Market Universe.
"""

from enum import Enum
from dataclasses import dataclass
from typing import Optional, List
from pulse.core.sapta.models import SaptaStatus, ConfidenceLevel


class UniverseType(str, Enum):
    """Universe saham yang didukung oleh FIOS Scanner."""
    ALL = "ALL"
    LQ45 = "LQ45"
    IDX80 = "IDX80"
    POPULAR = "POPULAR"
    TRENDING = "TRENDING"          # Live Trending Stockbit & Market Turnover Leaders
    ANOMALI_VAL = "ANOMALI_VAL"    # Anomali Nilai Transaksi vs 20-Day (> 1.5x)
    ANOMALI_FREQ = "ANOMALI_FREQ"  # Anomali Frekuensi & Volume vs 20-Day (> 1.8x)
    GEMS = "GEMS"                  # Hidden Gems Small-Mid Cap Berkualitas


class AbsorptionFilter(str, Enum):
    """Filter modul penyerapan suplai (Supply Absorption)."""
    ANY = "Any"
    STRONG = "Strong"
    MODERATE = "Moderate"


class CompressionFilter(str, Enum):
    """Filter modul kompresi volatilitas harga."""
    ANY = "Any"
    HIGH = "High"
    MEDIUM = "Medium"


class SqueezeFilter(str, Enum):
    """Filter modul Bollinger Band Squeeze."""
    ANY = "Any"
    YES = "Yes"
    NO = "No"


class AntiDistFilter(str, Enum):
    """Filter proteksi anti-distribusi (False Breakout / Penalty Score)."""
    PASS = "Pass"  # Lolos (Tidak ada penalty distribusi)
    FAIL = "Fail"  # Terdeteksi indikasi distribusi
    ANY = "Any"    # Tanpa filter distribusi


class MoneyFlowFilter(str, Enum):
    """Filter arus dana Chaikin Money Flow (CMF)."""
    ANY = "Any"
    POSITIVE = "Positive (CMF > 0)"
    STRONG_INFLOW = "Strong Inflow (CMF > 0.15)"


class LiquidityTierFilter(str, Enum):
    """Filter kategori kapitalisasi pasar emiten."""
    ALL = "All"
    BIG_CAP = "Big-Cap (>= 15T)"
    MID_CAP = "Mid-Cap (2T - 15T)"
    SMALL_CAP = "Small-Cap (< 2T)"


class RankByOption(str, Enum):
    """Kriteria pengurutan / peringkat hasil scan."""
    SETUP_SCORE = "Setup Score"
    VOLUME = "Volume"
    RSI = "RSI"
    CMF = "CMF"
    MARKET_CAP = "Market Cap"


@dataclass
class ScreenerComposerQuery:
    """Parameter query komposer untuk penyaringan saham multidimensi."""
    universe: UniverseType = UniverseType.TRENDING
    style: Optional[SaptaStatus] = SaptaStatus.PRE_MARKUP
    trend: str = "Bullish"
    absorption: AbsorptionFilter = AbsorptionFilter.STRONG
    compression: CompressionFilter = CompressionFilter.HIGH
    bb_squeeze: SqueezeFilter = SqueezeFilter.YES
    anti_distribution: AntiDistFilter = AntiDistFilter.PASS
    money_flow: MoneyFlowFilter = MoneyFlowFilter.ANY
    liquidity_tier: LiquidityTierFilter = LiquidityTierFilter.ALL
    max_pe: Optional[float] = 25.0
    min_rsi: Optional[float] = None
    max_rsi: Optional[float] = 70.0
    rank_by: RankByOption = RankByOption.SETUP_SCORE
    limit: int = 20


@dataclass
class ScreenerComposerResult:
    """Struktur data hasil komposer terfilter lengkap dengan metrik aksi."""
    ticker: str
    price: float
    score: float
    setup: str
    risk: str
    liquidity_tier: str
    cmf: Optional[float] = None
    rsi: Optional[float] = None
    volume_ratio: float = 1.0
    pe_ratio: Optional[float] = None
    breakout_price: Optional[float] = None
    support_price: Optional[float] = None
    reason: str = ""