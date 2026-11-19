"""Data models and enums for Dow Theory Phase Screener."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class DowPhase(str, Enum):
    """Dow Theory 4-phase classification."""
    ACCUMULATION = "Accumulation"
    MARKUP = "Markup"
    DISTRIBUTION = "Distribution"
    MARKDOWN = "Markdown"
    NEUTRAL = "Neutral"


class PhaseGrade(str, Enum):
    """Sub-grade within a Dow Phase."""
    # Accumulation grades
    EARLY_ACC = "Early Accumulation"
    MID_ACC = "Mid Accumulation"
    LATE_ACC = "Late Accumulation"
    MARKUP_READY = "Markup Ready"

    # Markup grades
    EARLY_MARKUP = "Early Markup"
    BREAKOUT = "Breakout Awal"
    TRENDING_UP = "Trending Up"
    CLIMAX_RUN = "Climax Run"

    # Distribution grades
    EARLY_DIST = "Early Distribution"
    MID_DIST = "Mid Distribution"
    LATE_DIST = "Late Distribution"

    # Markdown grades
    BREAKDOWN = "Breakdown Awal"
    TRENDING_DOWN = "Trending Down"
    CAPITULATION = "Capitulation / Panic"

    # Neutral
    SIDEWAYS = "Sideways / Unclear"


@dataclass
class DowScreenResult:
    """Result for a single ticker from Dow Phase Screener."""
    ticker: str
    name: str = ""
    price: float = 0.0
    change_pct: float = 0.0

    # Dow Phase classification
    phase: DowPhase = DowPhase.NEUTRAL
    grade: PhaseGrade = PhaseGrade.SIDEWAYS
    confidence: int = 0  # 0-100

    # Broker Flow Metrics
    streak: int = 0
    smart_money_net: float = 0.0
    retail_net: float = 0.0
    foreign_net: float = 0.0
    acc_days: int = 0
    dist_days: int = 0
    total_days: int = 0
    cr3: float = 0.0
    bandar_avg: float = 0.0
    price_diff_pct: float = 0.0

    # Technical Metrics
    cmf_20: float = 0.0
    cmf_signal: str = ""
    rsi: float = 50.0
    macd_bullish: bool = False
    trend: str = "Neutral"

    # Scoring
    flow_score: int = 0
    markup_score: int = 0

    # Context & Breakdown
    top_buyer: str = ""
    top_seller: str = ""
    top_buyers_list: list[str] = field(default_factory=list)
    top_sellers_list: list[str] = field(default_factory=list)
    cap_category: str = "[Mid-Cap]"
    breakout_price: float = 0.0
    support_price: float = 0.0
    vol_spike_ratio: float = 1.0
    insights: list[str] = field(default_factory=list)

    # Kalman Filter True State & Early Warning
    kalman_est: float = 0.0
    kalman_upper: float = 0.0
    kalman_lower: float = 0.0
    kalman_stretch_pct: float = 0.0
    kalman_regime: str = "HEALTHY_CORRIDOR"
    kalman_release: bool = False  # harga di atas Kalman -> veto fase lama dilepas
    churning_warning: bool = False
    churning_reason: str = ""
    double_extreme_oversold: bool = False
    double_extreme_overbought: bool = False
    reversal_alert: str = ""

    # Trailing Stop & Micro-Structure (PAMS / Dow)
    prev_higher_low: float = 0.0
    trailing_stop_scalp: float = 0.0
    trailing_stop_swing: float = 0.0
    pullback_status: str = ""

    # Executive CIO Verdict (Suhu 0.75)
    ai_cio_summary: str = ""

    scanned_at: datetime = field(default_factory=datetime.now)

    @property
    def phase_emoji(self) -> str:
        emojis = {
            DowPhase.ACCUMULATION: "🟡",
            DowPhase.MARKUP: "🟢",
            DowPhase.DISTRIBUTION: "🔴",
            DowPhase.MARKDOWN: "⚫",
            DowPhase.NEUTRAL: "⚪",
        }
        return emojis.get(self.phase, "⚪")

    @property
    def signal_dots(self) -> str:
        """3-dot signal based on phase+grade progression."""
        dots_map = {
            PhaseGrade.EARLY_ACC: "⚪⚪🟡",
            PhaseGrade.MID_ACC: "⚪🟡🟡",
            PhaseGrade.LATE_ACC: "🟡🟡🟢",
            PhaseGrade.MARKUP_READY: "🟡🟢🟢",
            PhaseGrade.EARLY_MARKUP: "🟢🟢🟢",
            PhaseGrade.BREAKOUT: "🟢🟢🟢",
            PhaseGrade.TRENDING_UP: "🟢🟢🟢",
            PhaseGrade.CLIMAX_RUN: "🟢🟢🟡",
            PhaseGrade.EARLY_DIST: "🟢🟡🔴",
            PhaseGrade.MID_DIST: "🟡🔴🔴",
            PhaseGrade.LATE_DIST: "🔴🔴🔴",
            PhaseGrade.BREAKDOWN: "🔴🔴⚫",
            PhaseGrade.TRENDING_DOWN: "🔴⚫⚫",
            PhaseGrade.CAPITULATION: "⚫⚫⚫",
            PhaseGrade.SIDEWAYS: "⚪⚪⚪",
        }
        return dots_map.get(self.grade, "⚪⚪⚪")


@dataclass
class DowScreenReport:
    """Full report from Dow Phase Screener."""
    universe_name: str = ""
    total_scanned: int = 0
    scanned_at: datetime = field(default_factory=datetime.now)

    # Phase buckets
    accumulation: list[DowScreenResult] = field(default_factory=list)
    markup: list[DowScreenResult] = field(default_factory=list)
    distribution: list[DowScreenResult] = field(default_factory=list)
    markdown: list[DowScreenResult] = field(default_factory=list)
    neutral: list[DowScreenResult] = field(default_factory=list)
