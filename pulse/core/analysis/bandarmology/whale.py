"""Whale Detector Engine for Bandarmology Analysis.

Provides:
- Detection of Mega Institutional / Foreign / Operator Whale Footprints
- Detection of Inter-Whale Symmetric Lot Crossing (Wash Trade / Pindah Kantong)
- Detection of Short-Trading Traps (XC - Ajaib & MG - Semesta Indovest)
- Dual-Mode Market Awareness: Intraday Live Proxy vs Post-Market EOD Full Audit
"""

from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from pulse.core.analysis.bandarmology.broker_profiles import (
    BrokerProfile,
    BrokerProfiler,
)
from pulse.core.models import BrokerSummary, BrokerTransaction
from pulse.utils.formatters import format_currency
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# Anggota Bursa (AB) berizin / aktif fasilitas short-trading & intraday margin kilat
SHORT_TRADING_BROKERS = {"XC", "MG"}
SHORT_TRADING_BROKER_NAMES = {
    "XC": "Ajaib Sekuritas Asia",
    "MG": "Semesta Indovest Sekuritas",
}

# Big Fund Asing
FOREIGN_MEGA_BROKERS = {"AK", "BK", "ZP", "YU", "KZ", "CS", "MS", "BB", "AI", "RX"}

# Institusi Lokal
LOCAL_INSTITUTION_BROKERS = {"CC", "NI", "OD", "TP", "IF"}


class WhaleStatus(str, Enum):
    """Classification of Whale presence and stance."""
    BALIK_ARAH_NYATA = "Balik Arah Nyata"
    AKUMULASI_SENYAP = "Akumulasi Senyap"
    PANCINGAN_BELI = "Pancingan Beli"
    ALIRAN_RUTIN = "Aliran Rutin"
    SHORT_TRADING_TRAP = "Jebakan Short Trading (XC/MG)"
    SYMMETRIC_CROSSING = "Tukar Lot Simetris (Pindah Kantong)"
    WHALE_DUMPING = "Distribusi Whale"
    NEUTRAL = "Netral / Observasi"
    # Legacy aliases for backward compatibility
    MEGA_WHALE_ACCUMULATION = "Balik Arah Nyata"
    ACTIVE_WHALE_PRESENT = "Akumulasi Senyap"


class WhalePersona(str, Enum):
    """Persona identity of the primary whale."""
    FOREIGN_MEGA_WHALE = "Foreign Mega Whale (Institusi Global)"
    DOMESTIC_INSTITUTIONAL = "Domestic Institutional Whale (Institusi Lokal/BUMN)"
    OPERATOR_SYNDICATE = "Operator / Syndicate Whale (Bandar Lokal)"
    SHORT_TRADING_SPECULATOR = "Short-Trading Speculator (Fast Trading/Trap Risk)"
    UNDETERMINED = "Undetermined Whale"


class WhaleActivity(BaseModel):
    """Comprehensive Whale activity analysis result."""
    ticker: str
    score: int = 50  # 0-100
    status: WhaleStatus = WhaleStatus.NEUTRAL
    persona: WhalePersona = WhalePersona.UNDETERMINED

    # Market Session Context (Dual-Mode)
    is_intraday_session: bool = False
    session_label: str = "POST-MARKET EOD AUDIT (Official IDX Data)"

    # Volume & Value Dominance
    whale_brokers: List[str] = Field(default_factory=list)
    whale_broker_names: List[str] = Field(default_factory=list)
    whale_net_value: float = 0.0
    whale_inflow_share_pct: float = 0.0  # % of total top buyer value

    # Absorption Ratio (Total Sellers / Total Buyers)
    absorption_ratio: float = 1.0
    absorption_label: str = "Normal Flow"

    # Price Anchors & Margin of Safety
    whale_avg_cost: float = 0.0
    price_vs_whale_pct: float = 0.0
    safety_anchor: float = 0.0

    # Short-Trading Trap Analysis (XC & MG)
    short_trading_risk: bool = False
    short_ab_share_pct: float = 0.0
    short_trading_warning: Optional[str] = None
    short_brokers_active: List[str] = Field(default_factory=list)

    # Multi-day Institutional Whale Absorption (gb3)
    consecutive_whale_code: Optional[str] = None
    consecutive_days_count: int = 0
    consecutive_whale_val: float = 0.0

    # Guard "Akumulasi Senyap" — harus net buy asing 10D ATAU streak >= 3.
    silent_accumulation_allowed: bool = False
    silent_accumulation_reason: Optional[str] = None

    # Symmetric Lot Crossing Analysis (Wash Trade / Pindah Kantong)
    symmetric_crossing_detected: bool = False
    symmetric_crossing_details: Optional[str] = None
    symmetric_lots_matched: int = 0

    # Summary Behavior & Takeaways
    behavior_label: str = "NORMAL"
    insights: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)

    class Config:
        arbitrary_types_allowed = True


def silent_accumulation_allowed(
    summaries: List[BrokerSummary],
    cumulative_flow: Optional[Any] = None,
    consecutive_days_count: int = 0,
) -> Tuple[bool, str]:
    """Syarat WAJIB sebelum melabel 'Akumulasi Senyap'.

    Salah satu harus terpenuhi:
      1. rekap 10 hari masih NET BUY asing; ATAU
      2. 3 hari terakhir akumulasi berturut-turut (streak >= 3).
    """
    net_foreign = (
        float(getattr(cumulative_flow, "total_foreign_net", 0.0) or 0.0)
        if cumulative_flow is not None
        else float(sum(float(getattr(s, "foreign_net_buy", 0.0) or 0.0) for s in summaries[-10:]))
    )
    if net_foreign > 0:
        return True, f"10D net foreign buy +Rp {net_foreign / 1e9:.1f}B"

    streak = max(
        int(getattr(cumulative_flow, "current_streak", 0) or 0),
        int(consecutive_days_count or 0),
    )
    if streak >= 3:
        return True, f"3D akumulasi berturut-turut (streak {streak})"

    return False, (
        f"Gagal guard: 10D foreign {net_foreign / 1e9:+.1f}B, streak {streak} (<3)"
    )


class WhaleDetector:
    """Detector for Whale presence, Symmetric Crossing, and Short-Trading Traps."""

    def __init__(self):
        self.profiler = BrokerProfiler()

    @staticmethod
    def is_idx_trading_hours() -> bool:
        """
        Check if current time is within IDX active trading hours (09:00 - 16:15 WIB).
        Monday to Friday only.
        """
        wib = timezone(timedelta(hours=7))
        now_wib = datetime.now(wib)
        weekday = now_wib.weekday()  # Monday = 0, Friday = 4

        if weekday > 4:
            return False

        current_minutes = now_wib.hour * 60 + now_wib.minute
        # 09:00 WIB is 540 min, 16:15 WIB is 975 min
        return 540 <= current_minutes <= 975

    def detect_symmetric_crossing(
        self, summary: BrokerSummary
    ) -> Optional[Tuple[BrokerTransaction, BrokerTransaction, float]]:
        """
        Detect if two different brokers trade virtually the exact same lot size.
        Threshold: Lot Delta <= 1.5%, Lot Size >= 2,000 lot, and represents >= 20% of top buy volume.
        Returns: (buyer_tx, seller_tx, delta_pct) or None.
        """
        if not summary or not summary.top_buyers or not summary.top_sellers:
            return None

        total_buy_lot = sum(
            abs(getattr(b, "buy_lot", 0) or getattr(b, "net_lot", 0))
            for b in summary.top_buyers
        ) or 1

        for b in summary.top_buyers[:5]:
            b_lot = abs(getattr(b, "buy_lot", 0) or getattr(b, "net_lot", 0))
            b_val = abs(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
            # Must be a dominant portion (>= 20% of top buy lot)
            if (b_lot / total_buy_lot) < 0.20:
                continue
            if b_lot < 2000 and b_val < 500_000_000:
                continue

            for s in summary.top_sellers[:5]:
                if b.broker_code == s.broker_code:
                    continue  # Regular internal crossing handled elsewhere

                s_lot = abs(getattr(s, "sell_lot", 0) or getattr(s, "net_lot", 0))
                s_val = abs(getattr(s, "sell_value", 0.0) or getattr(s, "net_value", 0.0))
                if s_lot < 2000 and s_val < 500_000_000:
                    continue

                max_lot = max(b_lot, s_lot)
                if max_lot == 0:
                    continue

                lot_delta_pct = abs(b_lot - s_lot) / max_lot * 100.0

                # Match found if lot size difference is <= 1.5%
                if lot_delta_pct <= 1.5:
                    return (b, s, lot_delta_pct)

        return None

    def evaluate_short_trading_ab(
        self, summary: BrokerSummary
    ) -> Tuple[bool, float, List[str], Optional[str]]:
        """
        Evaluate if XC (Ajaib) or MG (Semesta Indovest) are active on buy side.
        Returns: (is_trap_risk, share_pct, active_brokers, warning_text)
        
        Rules:
        - NEVER veto directly if primary institutional/foreign whale buyers (e.g. AK, BK, CC)
          hold dominant volume that absorbs the market.
        - In such cases, only issue an advisory warning ('Peringatan Khusus') while keeping is_trap_risk = False.
        - is_trap_risk is only True if scalpers hold >= 35% Top 5, Top 1 is XC/MG, and institutional volume is subordinate.
        """
        if not summary or not summary.top_buyers:
            return False, 0.0, [], None

        total_buy_val = sum(
            abs(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
            for b in summary.top_buyers[:5]
        )
        if total_buy_val <= 0:
            return False, 0.0, [], None

        short_buy_val = 0.0
        active_brokers = []
        inst_buy_val = 0.0

        for b in summary.top_buyers[:5]:
            code = getattr(b, "broker_code", "").upper().strip()
            val = abs(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
            b_type = str(getattr(b, "broker_type", "")).lower()
            if code in SHORT_TRADING_BROKERS:
                short_buy_val += val
                active_brokers.append(code)
            elif code in FOREIGN_MEGA_BROKERS or code in LOCAL_INSTITUTION_BROKERS or "asing" in b_type or "pemerintah" in b_type:
                inst_buy_val += val

        share_pct = (short_buy_val / total_buy_val) * 100.0

        if not active_brokers or short_buy_val <= 0:
            return False, 0.0, [], None

        ab_str = ", ".join(
            f"{c} ({SHORT_TRADING_BROKER_NAMES.get(c, c)})" for c in sorted(set(active_brokers))
        )

        top1 = summary.top_buyers[0] if summary.top_buyers else None
        top1_code = getattr(top1, "broker_code", "").upper().strip() if top1 else ""
        top1_val = abs(getattr(top1, "buy_value", 0.0) or getattr(top1, "net_value", 0.0)) if top1 else 0.0

        # Case 1: Dominant Institutional/Foreign Whale Absorption (e.g. BRMS where AK dominates)
        # Never veto! Emit a special advisory warning instead.
        is_inst_dominant = (
            (top1_code not in SHORT_TRADING_BROKERS and top1_val >= short_buy_val)
            or (inst_buy_val >= short_buy_val)
            or (top1_code in FOREIGN_MEGA_BROKERS)
        )

        if is_inst_dominant:
            top1_name = self.profiler.get_name(top1_code)
            short_fmt = f"Rp {short_buy_val/1e9:.1f}B" if short_buy_val >= 1e9 else f"Rp {short_buy_val/1e6:.0f}M"
            top1_fmt = f"Rp {top1_val/1e9:.1f}B" if top1_val >= 1e9 else f"Rp {top1_val/1e6:.0f}M"
            warning = (
                f"Peringatan Khusus: Terpantau keaktifan broker scalper ({ab_str}) sebesar {share_pct:.1f}% Top 5 ({short_fmt}). "
                f"Namun serapan Institusi Utama [{top1_code} - {top1_name}] sebesar {top1_fmt} "
                f"jauh lebih dominan menyerap pasar. Resiko guyuran jangka pendek termitigasi oleh serapan whale."
            )
            return False, share_pct, list(set(active_brokers)), warning

        # Case 2: Genuine Short-Trading Trap
        # Only triggered if XC/MG holds >= 35% Top 5, Top 1 is XC/MG, and no dominant institutional buyer
        if share_pct >= 35.0 and top1_code in SHORT_TRADING_BROKERS:
            warning = (
                f"Pembelian didominasi broker short-trading ({ab_str}) sebesar {share_pct:.1f}% "
                f"dari volume Top 5 tanpa serapan institusi. Waspadai potensi guyuran balik/distribusi kilat saat sesi penutupan atau besok pagi."
            )
            return True, share_pct, list(set(active_brokers)), warning

        # Case 3: Moderate scalper participation without trap
        warning = (
            f"Terpantau partisipasi broker scalper ({ab_str}) sebesar {share_pct:.1f}% Top 5. "
            f"Tetap pantau orderbook dan trailing stop."
        )
        return False, share_pct, list(set(active_brokers)), warning

    def analyze(
        self,
        summaries: List[BrokerSummary],
        current_price: float = 0.0,
        market_cap: float = 0.0,
        live_foreign_net: Optional[float] = None,
        cmf_val: Optional[float] = None,
        cumulative_flow: Optional[Any] = None,
    ) -> WhaleActivity:
        """
        Perform complete Whale Detection analysis.
        """
        if not summaries:
            return WhaleActivity(
                ticker="UNKNOWN",
                score=50,
                status=WhaleStatus.NEUTRAL,
                session_label="NO BROKER DATA AVAILABLE",
            )

        latest = summaries[-1]
        ticker = getattr(latest, "ticker", "UNKNOWN")
        is_intraday = self.is_idx_trading_hours()

        session_label = (
            "🟢 LIVE INTRADAY SESSION (Broker Code Hidden by IDX)"
            if is_intraday
            else "🏁 POST-MARKET EOD AUDIT (Official Broker Data Verified)"
        )

        # 1. Symmetric Crossing (Pindah Kantong) Detection
        crossing_res = self.detect_symmetric_crossing(latest)
        symmetric_detected = False
        crossing_details = None
        symmetric_lots = 0

        if crossing_res:
            b_tx, s_tx, delta_pct = crossing_res
            symmetric_detected = True
            symmetric_lots = int(b_tx.buy_lot or b_tx.net_lot)
            b_name = self.profiler.get_name(b_tx.broker_code)
            s_name = self.profiler.get_name(s_tx.broker_code)
            crossing_details = (
                f"Pencocokan Lot Simetris Terdeteksi (Δ {delta_pct:.1f}%): "
                f"[{b_tx.broker_code} - {b_name}] Beli {symmetric_lots:,.0f} Lot <===> "
                f"[{s_tx.broker_code} - {s_name}] Jual {int(s_tx.sell_lot or s_tx.net_lot):,.0f} Lot. "
                f"Indikasi kuat Crossing Saham / Pindah Kantong / Repo. Volume ini tidak mencerminkan inflow dana riil!"
            )

        # 2. Short-Trading Trap Evaluation (XC & MG)
        is_short_trap, short_share, short_brokers, short_warning = self.evaluate_short_trading_ab(latest)

        # 3. Absorption Ratio (Total Sellers / Total Buyers)
        total_buyers = latest.bandar.total_buyer if latest.bandar else len(latest.top_buyers)
        total_sellers = latest.bandar.total_seller if latest.bandar else len(latest.top_sellers)
        if total_buyers > 0:
            absorption_ratio = total_sellers / total_buyers
        else:
            absorption_ratio = 1.0

        if absorption_ratio >= 2.5:
            absorption_label = f"{absorption_ratio:.1f}:1 (Heavy Absorption - 1 Pembeli Menampung Banyak Penjual)"
        elif absorption_ratio <= 0.4:
            absorption_label = f"1:{1.0/max(0.01, absorption_ratio):.1f} (Heavy Dispersion - Barang Disebar ke Ritel)"
        else:
            absorption_label = f"{absorption_ratio:.1f}:1 (Balanced Participant Flow)"

        # 4. Whale Identification & Concentration
        top_buyers = latest.top_buyers or []
        top_sellers = latest.top_sellers or []

        # Tentukan ambang batas Whale berdasarkan ukuran emiten (Big Cap vs Mid/Small)
        is_big_cap = market_cap >= 10_000_000_000_000
        whale_min_val = 20_000_000_000 if is_big_cap else 4_000_000_000

        whale_brokers = []
        whale_broker_names = []
        whale_buy_val = 0.0
        whale_sell_val = 0.0

        for b in top_buyers[:5]:
            val = abs(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
            code = getattr(b, "broker_code", "").upper().strip()
            if val >= whale_min_val or (val >= 1_500_000_000 and code in FOREIGN_MEGA_BROKERS):
                whale_brokers.append(code)
                whale_broker_names.append(f"{code} ({self.profiler.get_name(code)})")
                whale_buy_val += val

        for s in top_sellers[:5]:
            val = abs(getattr(s, "sell_value", 0.0) or getattr(s, "net_value", 0.0))
            code = getattr(s, "broker_code", "").upper().strip()
            if val >= whale_min_val or (val >= 1_500_000_000 and code in FOREIGN_MEGA_BROKERS):
                whale_sell_val += val

        whale_net_val = whale_buy_val - whale_sell_val

        total_top_buy = sum(
            abs(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
            for b in top_buyers[:5]
        )
        inflow_share = (whale_buy_val / total_top_buy * 100.0) if total_top_buy > 0 else 0.0

        # Persona identification
        foreign_count = sum(1 for c in whale_brokers if c in FOREIGN_MEGA_BROKERS)
        local_inst_count = sum(1 for c in whale_brokers if c in LOCAL_INSTITUTION_BROKERS)
        short_count = sum(1 for c in whale_brokers if c in SHORT_TRADING_BROKERS)

        # Multi-day Institutional Whale Absorption Tracking (gb3)
        consecutive_whale_code = None
        consecutive_whale_name = None
        consecutive_whale_val = 0.0
        consecutive_days_count = 0

        if top_buyers and len(summaries) >= 2:
            t1_code = getattr(top_buyers[0], "broker_code", "").upper().strip()
            t1_val = abs(getattr(top_buyers[0], "buy_value", 0.0) or getattr(top_buyers[0], "net_value", 0.0))
            t1_type = str(getattr(top_buyers[0], "broker_type", "")).lower()
            if t1_code in FOREIGN_MEGA_BROKERS or t1_code in LOCAL_INSTITUTION_BROKERS or "asing" in t1_type or "pemerintah" in t1_type:
                total_val_acc = t1_val
                days_acc = 1
                for s in reversed(summaries[:-1]):
                    s_buyers = {
                        getattr(b, "broker_code", "").upper().strip(): abs(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
                        for b in (s.top_buyers[:3] or [])
                    }
                    if t1_code in s_buyers:
                        days_acc += 1
                        total_val_acc += s_buyers[t1_code]
                    else:
                        break
                if days_acc >= 2:
                    consecutive_whale_code = t1_code
                    consecutive_whale_name = self.profiler.get_name(t1_code)
                    consecutive_whale_val = total_val_acc
                    consecutive_days_count = days_acc

        # Total Top 5 Sellers Absorption (how much seller volume was absorbed by Top 1)
        total_top_sell = sum(
            abs(getattr(s, "sell_value", 0.0) or getattr(s, "net_value", 0.0))
            for s in top_sellers[:5]
        )
        t1_val = abs(getattr(top_buyers[0], "buy_value", 0.0) or getattr(top_buyers[0], "net_value", 0.0)) if top_buyers else 0.0
        sell_absorption_pct = (t1_val / total_top_sell * 100.0) if total_top_sell > 0 else 0.0

        if consecutive_whale_code and consecutive_whale_code in FOREIGN_MEGA_BROKERS:
            persona = WhalePersona.FOREIGN_MEGA_WHALE
        elif consecutive_whale_code and consecutive_whale_code in LOCAL_INSTITUTION_BROKERS:
            persona = WhalePersona.DOMESTIC_INSTITUTIONAL
        elif foreign_count > local_inst_count and foreign_count > short_count:
            persona = WhalePersona.FOREIGN_MEGA_WHALE
        elif local_inst_count > 0:
            persona = WhalePersona.DOMESTIC_INSTITUTIONAL
        elif short_count > 0 and is_short_trap:
            persona = WhalePersona.SHORT_TRADING_SPECULATOR
        elif len(whale_brokers) > 0:
            persona = WhalePersona.OPERATOR_SYNDICATE
        else:
            persona = WhalePersona.UNDETERMINED

        # Multi-day Outflow vs Daily Whale Inflow (Absorption Coverage Ratio)
        cumulative_outflow = 0.0
        if cumulative_flow:
            cf_fn = getattr(cumulative_flow, "total_foreign_net", 0.0) or 0.0
            cf_sm = getattr(cumulative_flow, "total_smart_money_net", 0.0) or 0.0
            cumulative_outflow = min(cf_fn, cf_sm)
        elif live_foreign_net is not None and live_foreign_net < 0:
            cumulative_outflow = live_foreign_net

        has_heavy_outflow = cumulative_outflow < -10_000_000_000  # Guyuran > 10 Miliar
        acr = (whale_net_val / abs(cumulative_outflow)) if (has_heavy_outflow and whale_net_val > 0) else 1.0

        # 5. Whale Average Cost Calculation
        whale_costs = []
        for b in top_buyers[:3]:
            px = float(getattr(b, "buy_avg_price", 0.0) or 0.0)
            if px > 1.0:
                whale_costs.append(px)
            else:
                val = float(getattr(b, "buy_value", 0.0) or getattr(b, "net_value", 0.0))
                lot = float(getattr(b, "buy_lot", 0.0) or getattr(b, "net_lot", 0.0))
                if val > 0 and lot > 0:
                    px_est = val / (lot * 100.0)
                    if 10.0 <= px_est <= 1_000_000.0:
                        whale_costs.append(px_est)

        if whale_costs:
            whale_avg = sum(whale_costs) / len(whale_costs)
        elif current_price > 0:
            whale_avg = current_price
        else:
            whale_avg = 0.0

        # Guardrail terhadap harga berjalan
        if current_price > 1.0 and whale_avg > 0:
            if whale_avg < current_price * 0.70 or whale_avg > current_price * 1.30:
                whale_avg = current_price

        price_diff = ((current_price - whale_avg) / whale_avg * 100.0) if whale_avg > 0 and current_price > 0 else 0.0
        safety_anchor = whale_avg * 0.95  # 5% breakdown cut-off level

        # 6. Scoring Engine
        score = 50

        # Basis Inflow / Dominansi
        if inflow_share >= 50.0:
            score += 25
        elif inflow_share >= 30.0:
            score += 15
        elif inflow_share >= 15.0:
            score += 8

        # Basis Absorpsi Partisipan
        if absorption_ratio >= 2.5:
            score += 15
        elif absorption_ratio >= 1.5:
            score += 8
        elif absorption_ratio <= 0.4:
            score -= 15  # Tersebar ke ritel

        # Basis Persona
        if persona == WhalePersona.FOREIGN_MEGA_WHALE:
            score += 10
        elif persona == WhalePersona.DOMESTIC_INSTITUTIONAL:
            score += 5

        # Basis Multi-day Whale Absorption & Sell Pressure Absorption
        if consecutive_whale_code:
            score += 15
        elif sell_absorption_pct >= 50.0 and top_buyers and (top_buyers[0].broker_code in (FOREIGN_MEGA_BROKERS | LOCAL_INSTITUTION_BROKERS)):
            score += 10

        # Penalti Khusus: Symmetric Crossing (Volume Semu Pindah Kantong)
        if symmetric_detected:
            score -= 20

        # Penalti Khusus: Short-Trading Trap (XC & MG) - only if genuine trap
        if is_short_trap:
            score -= 25

        # Guard akumulasi senyap (net buy asing 10D ATAU streak>=3).
        silent_ok, silent_reason = silent_accumulation_allowed(
            summaries, cumulative_flow, consecutive_days_count
        )

        # 7. Status Classification & Behavior Label (Concise & Non-Insti)
        if symmetric_detected:
            status = WhaleStatus.SYMMETRIC_CROSSING
            behavior = "TUKAR LOT SIMETRIS (Volume Semu Pindah Kantong)"
        elif is_short_trap:
            status = WhaleStatus.SHORT_TRADING_TRAP
            behavior = "JEBAKAN SHORT TRADING (XC/MG Dominan Beli)"
        elif consecutive_whale_code and score >= 65 and whale_net_val > 0:
            status = WhaleStatus.BALIK_ARAH_NYATA
            behavior = f"SERAPAN MASIF BERLANJUT [{consecutive_whale_code}] ({consecutive_days_count} Hari Berturut-turut)"
        elif has_heavy_outflow and whale_net_val > 0 and acr < 0.15:
            # Inflow 1 hari sangat kecil dibanding akumulasi guyuran 10 hari -> Pancingan Beli
            status = WhaleStatus.PANCINGAN_BELI
            behavior = "PANCINGAN BELI (Umpan Ritel di Tren Turun)"
            score = min(score, 45)  # Guardrail penalti agar tidak optimis semu
        elif has_heavy_outflow and whale_net_val > 0 and acr >= 0.40 and score >= 70:
            # Inflow masif mampu menutupi > 40% guyuran lookback -> Balik Arah Nyata
            status = WhaleStatus.BALIK_ARAH_NYATA
            behavior = "BALIK ARAH NYATA (Pembalikan Tren Terkonfirmasi)"
        elif score >= 70 and inflow_share >= 35.0 and whale_net_val > 0:
            # Hanya boleh disebut AKUMULASI SENYAP bila guard terpenuhi.
            if abs(price_diff) <= 3.0 and silent_ok:
                status = WhaleStatus.AKUMULASI_SENYAP
                behavior = f"AKUMULASI SENYAP ({silent_reason})"
            elif abs(price_diff) <= 3.0:
                status = WhaleStatus.ALIRAN_RUTIN
                behavior = f"ALIRAN RUTIN ({silent_reason})"
            else:
                status = WhaleStatus.BALIK_ARAH_NYATA
                behavior = "BALIK ARAH NYATA (Akumulasi Masif)"
        elif score >= 55 and len(whale_brokers) > 0 and whale_net_val > 0:
            if inflow_share >= 25.0 and silent_ok:
                status = WhaleStatus.AKUMULASI_SENYAP
                behavior = f"AKUMULASI SENYAP (Serap Bertahap · {silent_reason})"
            elif inflow_share >= 25.0:
                status = WhaleStatus.ALIRAN_RUTIN
                behavior = f"ALIRAN RUTIN ({silent_reason})"
            else:
                status = WhaleStatus.ALIRAN_RUTIN
                behavior = "ALIRAN RUTIN (Rebalance Pasif / Tanpa Arah)"
        elif absorption_ratio <= 0.4 or whale_net_val < -10_000_000_000:
            status = WhaleStatus.WHALE_DUMPING
            behavior = "DISTRIBUSI WHALE (Keluar ke Ritel)"
        else:
            status = WhaleStatus.NEUTRAL
            behavior = "NETRAL / OBSERVASI"

        # Score TIDAK boleh membohongi status. Status bearish wajib <= 45,
        # dan bila guard akumulasi senyap gagal, plafon 60 (tidak gold).
        if status in (
            WhaleStatus.WHALE_DUMPING,
            WhaleStatus.PANCINGAN_BELI,
            WhaleStatus.SYMMETRIC_CROSSING,
            WhaleStatus.SHORT_TRADING_TRAP,
        ):
            score = min(score, 45)
        elif not silent_ok and status in (
            WhaleStatus.AKUMULASI_SENYAP,
            WhaleStatus.ALIRAN_RUTIN,
        ):
            score = min(score, 60)

        score = max(5, min(98, score))

        # 8. Insights & Warnings
        insights = []
        warnings = []

        if is_intraday:
            insights.append("Sesi bursa sedang berlangsung: Kode broker ditutup oleh BEI hingga pukul 16:15 WIB.")
            if live_foreign_net is not None:
                fn_sign = "+" if live_foreign_net >= 0 else ""
                insights.append(f"Live Foreign Net Flow: {fn_sign}{format_currency(live_foreign_net)} (Data resmi dibuka live oleh bursa).")

        if symmetric_detected and crossing_details:
            warnings.append(crossing_details)

        if is_short_trap and short_warning:
            warnings.append(short_warning)
        elif not is_short_trap and short_warning:
            # Special advisory warning (tidak memveto)
            insights.append(short_warning)

        # Multi-day Whale Insight
        if consecutive_whale_code:
            c_val_fmt = f"Rp {consecutive_whale_val/1e9:.1f}B" if consecutive_whale_val >= 1e9 else f"Rp {consecutive_whale_val/1e6:.0f}M"
            insights.append(
                f"Serapan Masif Berlanjut: Broker [{consecutive_whale_code} - {consecutive_whale_name}] "
                f"konsisten mengakumulasi {consecutive_days_count} hari berturut-turut (total {c_val_fmt})."
            )

        if sell_absorption_pct >= 40.0 and top_buyers:
            t1_c = top_buyers[0].broker_code
            insights.append(
                f"Penyerapan Agresif: Top Buyer [{t1_c}] menyerap {sell_absorption_pct:.1f}% dari total volume transaksi Top 5 Seller hari ini."
            )

        wb_str = ", ".join(whale_brokers) or "Institusi Utama"
        if status == WhaleStatus.PANCINGAN_BELI:
            warnings.append(f"Peringatan: Inflow {wb_str} terindikasi PANCINGAN BELI. Nilai net (+Rp {whale_net_val/1e9:.1f}B) hanya menutup {acr*100:.1f}% dari guyuran mayor multi-hari.")
        elif status in [WhaleStatus.BALIK_ARAH_NYATA, WhaleStatus.AKUMULASI_SENYAP]:
            insights.append(f"Akumulasi dipimpin oleh {wb_str} dengan dominasi inflow {inflow_share:.1f}% top 5.")
            if abs(price_diff) <= 3.0:
                insights.append(f"Harga saat ini sangat dekat dengan modal Whale ({price_diff:+.1f}%), zona entry memiliki Margin of Safety tinggi.")

        return WhaleActivity(
            ticker=ticker,
            score=score,
            status=status,
            persona=persona,
            is_intraday_session=is_intraday,
            session_label=session_label,
            whale_brokers=whale_brokers,
            whale_broker_names=whale_broker_names,
            whale_net_value=whale_net_val,
            whale_inflow_share_pct=inflow_share,
            absorption_ratio=absorption_ratio,
            absorption_label=absorption_label,
            whale_avg_cost=whale_avg,
            price_vs_whale_pct=price_diff,
            safety_anchor=safety_anchor,
            short_trading_risk=is_short_trap,
            short_ab_share_pct=short_share,
            short_trading_warning=short_warning,
            short_brokers_active=short_brokers,
            consecutive_whale_code=consecutive_whale_code,
            consecutive_days_count=consecutive_days_count,
            consecutive_whale_val=consecutive_whale_val,
            silent_accumulation_allowed=bool(silent_ok),
            silent_accumulation_reason=silent_reason,
            symmetric_crossing_detected=symmetric_detected,
            symmetric_crossing_details=crossing_details,
            symmetric_lots_matched=symmetric_lots,
            behavior_label=behavior,
            insights=insights,
            warnings=warnings,
        )

