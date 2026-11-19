"""
Dow Real-Time Value, SMC & Velocity Screener Engine (/fast).

Mendeteksi saham:
1. Top 3 Pullback Sehat (Retest VWAP, FVG Mitigation, Order Block Bounce, Wyckoff Low-Volume Absorption)
2. Top 3 Uptrend Momentum (Fresh Volume Expansion > VWAP untuk scalping & 1-day swing BTST)
3. Radar Degradasi & Distribusi Pucuk (State-machine memori sesi melacak pembalikan dari High & upper wick trap)
4. Avoid List (Peringatan ringkas saham Markdown & Retail Trap tanpa kartu rekomendasi kontradiktif)

Terintegrasi dengan:
- Gatekeeper Stockbit Token ('key expired')
- In-Memory RAM Caching (sys module, 0ms overhead, < 2.5s response time)
- Dual-Tier Adaptive Thresholds (Big-Cap Compounder vs Mid-Cap Fast Momentum)
- Smart Liquidity & Investment Guardrail (Anti-gorengan semu tapi meloloskan turnaround likuiditas masif)
"""

import asyncio
from datetime import datetime
import math
import subprocess
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from pulse.core.data.stockbit import StockbitClient
from pulse.core.analysis.bandarmology import BandarmologyEngine
from pulse.core.analysis.kalman import evaluate_kalman_structure
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# Official BEI High Shareholding Concentration (HSC) Registry
OFFICIAL_BEI_HSC_LIST: Set[str] = {
    "BREN", "DSSA", "BYAN", "DCII", "MORA", "MCOL", "BNII", "LIFE", "FILM", "ALII",
    "AGII", "ELPI", "POLU", "ROCK", "SOTS", "IFSH", "RLCO", "ALKA", "BKDP", "BDKR",
    "MDIA", "BAJA", "FITT", "AGAR", "LUCY", "MGLV", "CUAN", "PANI", "SRAJ"
}

# True Big-Caps (Top Market Cap with verified healthy Free Float > 15%)
TRUE_BIG_CAPS: Set[str] = {
    "BBCA", "BBRI", "BMRI", "TLKM", "ASII", "BBNI", "AMMN", "TPIA", "UNTR", "ICBP"
}

# Global cache to support quick /dow copy <TICKER> or /dow copy <INDEX>
# Preserved in sys module so importlib.reload() in web server does not wipe scan history
if not hasattr(sys, "_pulse_last_value_scan_results"):
    sys._pulse_last_value_scan_results = {}
LAST_VALUE_SCAN_RESULTS: Dict[str, Dict[str, Any]] = sys._pulse_last_value_scan_results

if not hasattr(sys, "_pulse_last_value_scan_list"):
    sys._pulse_last_value_scan_list = []
LAST_VALUE_SCAN_LIST: List[Dict[str, Any]] = sys._pulse_last_value_scan_list

# Session Watchlist Tracking (State-Machine Memory di RAM)
if not hasattr(sys, "_pulse_session_radar_watchlist"):
    sys._pulse_session_radar_watchlist = {}
SESSION_RADAR_WATCHLIST: Dict[str, Dict[str, Any]] = sys._pulse_session_radar_watchlist
SESSION_WATCHLIST_DATE: str = ""

# In-Memory Cache untuk Bandarmology EOD (hanya tersimpan di RAM, 0 disk I/O, auto-reset tiap hari)
# Key: f"{ticker}_{days}" -> Value: (date_str, bm_res)
if not hasattr(sys, "_pulse_bm_in_memory_cache"):
    sys._pulse_bm_in_memory_cache = {}
_BM_IN_MEMORY_CACHE: Dict[str, Tuple[str, Any]] = sys._pulse_bm_in_memory_cache

# In-Memory Cache untuk Kalman Filter Equilibrium & Corridor
if not hasattr(sys, "_pulse_kalman_cache"):
    sys._pulse_kalman_cache = {}
_KALMAN_CACHE: Dict[str, Tuple[str, Dict[str, Any]]] = sys._pulse_kalman_cache


async def get_cached_kalman_info(ticker: str, fetcher=None) -> Optional[Dict[str, Any]]:
    """Ambil estimasi Kalman tanpa lag, velocity, dan batas koridor demand dengan cache memori harian."""
    today_ymd = datetime.now().strftime("%Y-%m-%d")
    global _KALMAN_CACHE
    cached = _KALMAN_CACHE.get(ticker)
    if cached and cached[0] == today_ymd:
        return cached[1]

    try:
        from pulse.core.analysis.kalman import calculate_kalman_corridor
        if fetcher is None:
            from pulse.core.data.yfinance import YFinanceFetcher
            fetcher = YFinanceFetcher()
        df = fetcher.get_history_df(ticker, period="1mo")
        if df is not None and not df.empty and "close" in df.columns:
            k_res = calculate_kalman_corridor(df["close"].values)
            _KALMAN_CACHE[ticker] = (today_ymd, k_res)
            return k_res
    except Exception as e:
        log.debug(f"Kalman fetch error for {ticker}: {e}")
    return None



def get_idx_tick_size(price: float) -> int:
    """Mendapatkan fraksi tick resmi Bursa Efek Indonesia (BEI)."""
    if price < 200:
        return 1
    elif price < 500:
        return 2
    elif price < 2000:
        return 5
    elif price < 5000:
        return 10
    else:
        return 25


def align_to_tick(price: float, tick: int, round_down: bool = True) -> int:
    """Membulatkan harga ke fraksi tick BEI terdekat."""
    if tick <= 0:
        return int(round(price))
    if round_down:
        return int(price // tick * tick)
    else:
        return int((price + tick - 1) // tick * tick)


def calculate_market_structure_tp(
    price: float,
    hi: float,
    lo: float,
    op: float,
    vwap: float,
    kalman_upper: float = 0.0,
    tier_label: str = "[Mid-Cap]",
) -> Tuple[int, float, str, bool]:
    """
    Kalkulasi Target TP berbasis Market Structure Murni (Anti-Halusinasi):
    Melihat level resistensi riil di atas harga beli:
    1. Swing High harian / level pucuk sebelumnya (hi)
    2. Resistensi psikologis di angka genap (Psychological Round Numbers)
    3. Fibonacci terkuat (Golden Ratio 61.8% & 78.6%) dan Pivot R1
    4. Kalman Upper Band (Batas atas koridor ekuilibrium)

    Returns:
        (target_tp, potensi_pct, tp_source_desc, is_viable)
    """
    tick = get_idx_tick_size(price)
    is_big_cap = "Big-Cap" in tier_label
    is_mid_cap = "Mid-Cap" in tier_label

    # Plafon Realistis Karakter IHSG (Sanity Cap per Tier)
    if is_big_cap:
        max_ceiling_pct = 6.0
    elif is_mid_cap:
        max_ceiling_pct = 9.5
    else:
        max_ceiling_pct = 15.0

    # 1. Kumpulkan Level Resistensi Riil Alami
    real_resistances = []

    # A. Swing High harian (hi)
    if hi and hi > price:
        real_resistances.append((align_to_tick(hi, tick, round_down=False), "Swing High / Pucuk Harian"))

    # B. Angka Genap Psikologis Terdekat di Atas Harga
    if price >= 5000:
        round_step = 100
    elif price >= 2000:
        round_step = 50
    elif price >= 500:
        round_step = 25
    elif price >= 200:
        round_step = 10
    else:
        round_step = 5

    next_round_num = math.ceil((price + tick) / round_step) * round_step
    if next_round_num > price:
        real_resistances.append((float(next_round_num), f"Resistensi Psikologis Rp {int(next_round_num):,}"))

    # C. Fibonacci Kunci & Pivot R1 (jika range harian terbentuk)
    rng = max(float(tick * 3), hi - lo)
    if rng > 0:
        fib_618 = align_to_tick(lo + (0.618 * rng), tick, round_down=False)
        if fib_618 > price:
            real_resistances.append((fib_618, "Fibonacci 61.8% Golden Ratio"))

        pivot_r1 = align_to_tick(((hi + lo + price) / 3.0) * 2.0 - lo, tick, round_down=False)
        if pivot_r1 > price:
            real_resistances.append((pivot_r1, "Pivot Resistance R1"))

    # D. Batas Atas Koridor Kalman
    if kalman_upper and kalman_upper > price:
        k_up_tick = align_to_tick(kalman_upper, tick, round_down=False)
        real_resistances.append((k_up_tick, "Kalman Upper Band"))

    # Filter resistensi yang berada di atas harga beli
    valid_cands = [(r_val, desc) for r_val, desc in real_resistances if r_val > price]

    if not valid_cands:
        fallback_tp = align_to_tick(price * 1.025, tick, round_down=False)
        return int(fallback_tp), ((fallback_tp - price) / price) * 100.0, "Area Retest Konservatif", True

    # Urutkan resistensi dari yang terdekat
    valid_cands.sort(key=lambda x: x[0])

    # Ambil resistensi riil pertama
    nearest_tp, nearest_desc = valid_cands[0]
    potensi_pct = ((nearest_tp - price) / price) * 100.0

    # Jika resistensi pertama terlalu dekat (< 2.0%), periksa apakah ada resistensi mayor di atasnya (misal Swing High)
    if potensi_pct < 2.0 and len(valid_cands) > 1:
        for r_val, desc in valid_cands[1:]:
            r_pct = ((r_val - price) / price) * 100.0
            if r_pct >= 2.0 and r_pct <= max_ceiling_pct:
                nearest_tp, nearest_desc, potensi_pct = r_val, desc, r_pct
                break

    # Pengecekan Kritis Kelayakan (Anti-Halusinasi & Anti-Teoritis)
    is_viable = (2.0 <= potensi_pct <= max_ceiling_pct)

    return int(nearest_tp), potensi_pct, nearest_desc, is_viable


def classify_stock_tier(ticker: str, mcap: float) -> Tuple[str, int, str]:
    """
    Klasifikasi tier saham, durasi akumulasi Bandarmology, dan notasi profil.
    Returns: (tier_label, akumulasi_hari, profil_deskripsi)
    """
    t = ticker.upper().strip()

    # 1. High Shareholding Concentration (HSC) - Evaluasi BEI & MSCI
    if t in OFFICIAL_BEI_HSC_LIST:
        return (
            "[HSC · Mid-Cap Rules]",
            5,
            "⚠️ High Shareholding Concentration (Dikeluarkan BEI dari LQ45/IDX30)",
        )

    # 2. True Big-Cap (Top Cap dengan Free Float > 15%)
    if t in TRUE_BIG_CAPS or (mcap >= 70e12 and t not in OFFICIAL_BEI_HSC_LIST):
        return (
            "[Big-Cap]",
            10,
            "Institutional Blue Chip (Free Float > 15% · Akumulasi 10H)",
        )

    # 3. Standard Mid-Cap (Second Liner Reguler)
    if mcap >= 2e12:
        return (
            "[Mid-Cap]",
            5,
            "Second Liner Reguler (Akumulasi 5H)",
        )

    # 4. Small-Cap (Third Liner)
    return (
        "[Small-Cap]",
        3,
        "Third Liner (Akumulasi 3H)",
    )


def classify_flow_status(
    price: float,
    vwap: float,
    change: float,
    cmf: float = 0.0,
    mfi: float = 50.0,
    rel_vol: float = 1.0,
    open_p: float = 0.0,
    high_p: float = 0.0,
    low_p: float = 0.0,
    is_bigcap: bool = False,
    kalman_info: Optional[Dict[str, Any]] = None,
    sma50: Optional[float] = None,
    sma200: Optional[float] = None,
    ema21: Optional[float] = None,
    prev_low: Optional[float] = None,
    prev_close: Optional[float] = None,
) -> Tuple[str, str, str, str, str]:
    """
    Mengklasifikasikan kondisi emiten ke dalam status intraday dengan Dynamic Guardrail & Kalman Corridor:
    1. KENAIKAN_SEHAT (🟢 Real Markup / Momentum Sehat)
    2. PULLBACK_SEHAT (🔵 Retest VWAP / Low-Vol Absorption / Kalman Corridor)
    3. PULLBACK_DALAM (🟠 Retest Support / Demand Corridor Big-Cap)
    4. DISTRIBUSI_TERSELUBUNG (🟠 Retail Trap / Hidden Distribution)
    5. MARKDOWN (🔴 Breakdown Riil / Guyuran / Struktural Downtrend)

    Returns:
        (category_key, category_label, cmf_label, flow_insight, action_signal)
    """
    # Guardrail struktur: POSISI HARGA TERHADAP GARIS KALMAN.
    # Menggantikan deadcross EMA21 <= SMA50 yang lagging: breakout hari
    # pertama dari downtrend tidak lagi selalu tertolak. Harga DI ATAS
    # fair value Kalman -> reversal boleh dinilai; DI BAWAH -> ditolak.
    # Tanpa Kalman -> fallback ke aturan MA lama (graceful degradation).
    k_struct = evaluate_kalman_structure(price, kalman_info)
    if k_struct["available"]:
        structure_broken = not bool(k_struct["price_above"])
        guardrail = "KALMAN"
    else:
        is_deadcross = (ema21 is not None and sma50 is not None and ema21 <= sma50)
        is_breakdown_ma50 = (sma50 is not None and price < sma50 * 0.985)
        structure_broken = is_deadcross or is_breakdown_ma50
        guardrail = "MA_FALLBACK"

    if structure_broken:
        if guardrail == "KALMAN":
            k_fv = k_struct.get("fair_value") or 0.0
            k_st = k_struct.get("stretch_pct") or 0.0
            reason = (
                f"Harga (Rp {price:,.0f}) di bawah garis Kalman Fair Value "
                f"(Rp {k_fv:,.0f}, stretch {k_st:+.1f}%)"
            )
            flow_label = "Downtrend (< Kalman)"
        else:
            is_deadcross = (ema21 is not None and sma50 is not None and ema21 <= sma50)
            reason = (
                "Garis MA21 <= MA50 (Deadcross) [Fallback: Kalman tidak tersedia]"
                if is_deadcross else
                f"Harga breakdown di bawah lantai MA50 (Rp {int(sma50):,}) "
                "[Fallback: Kalman tidak tersedia]"
            )
            flow_label = "Downtrend (< MA)"
        return (
            "MARKDOWN",
            "🔴 DOWNTREND STRUKTURAL / MARKDOWN",
            flow_label,
            f"{reason}. Struktur ekuilibrium bearish.",
            "🛑 ZONA BAHAYA / DILARANG TANGKAP PISAU JATUH",
        )

    diff_vwap_pct = ((price - vwap) / vwap) * 100 if vwap > 0 else 0.0
    op = open_p if open_p > 0 else price
    hi = high_p if high_p > 0 else max(price, vwap)
    lo = low_p if low_p > 0 else min(price, vwap)
    rng = max(1.0, hi - lo)

    upper_wick = max(0.0, hi - max(op, price))
    upper_wick_ratio = upper_wick / rng
    drop_from_hi_pct = ((price - hi) / hi) * 100 if hi > 0 else 0.0

    # Format label CMF
    if cmf >= 0.15:
        cmf_label = f"CMF: {cmf:+.2f} (Massive Inflow 🟢)"
    elif cmf >= 0.05:
        cmf_label = f"CMF: {cmf:+.2f} (Inflow Sehat 🟢)"
    elif cmf >= -0.05:
        cmf_label = f"CMF: {cmf:+.2f} (Netral/Tipis 🟡)"
    elif cmf >= -0.15:
        cmf_label = f"CMF: {cmf:+.2f} (Outflow Bocor 🟠)"
    else:
        cmf_label = f"CMF: {cmf:+.2f} (Heavy Outflow 🔴)"

    # 0. DOUBLE STATISTICAL EXTREMITY (Kalman-ATR Stretch + Bollinger Band Breach)
    if kalman_info and kalman_info.get("double_extreme_overbought"):
        k_est = kalman_info.get("estimate", price)
        upper_bb = kalman_info.get("upper_bb", price)
        return (
            "DISTRIBUSI_TERSELUBUNG",
            "⚠️ DOUBLE EXTREME OVERBOUGHT (PUCUK TRAP)",
            cmf_label,
            f"Harga (Rp {price:,.0f}) tembus Upper BB (Rp {int(upper_bb):,}) & meregang di atas Kalman (Rp {int(k_est):,}). Rawan profit taking tajam.",
            "⚠️ DILARANG HAKA / SELL ON STRENGTH",
        )

    if kalman_info and kalman_info.get("double_extreme_oversold"):
        k_est = kalman_info.get("estimate", price)
        lower_bb = kalman_info.get("lower_bb", price)
        return (
            "DOUBLE_EXTREME_REVERSAL",
            "🔥 DOUBLE EXTREME REVERSAL (PELUANG REBOUND)",
            cmf_label,
            f"Selling Climax: Tembus Lower BB (Rp {int(lower_bb):,}) & Stretch di bawah Kalman (Rp {int(k_est):,}). Probabilitas rebound ~57%-60%.",
            "🎯 SPECULATIVE BUY / REBOUND STATISTIK",
        )

    # 1. MARKDOWN / GUYURAN (Breakdown Nyata Struktural)
    is_real_breakdown = False
    if is_bigcap:
        # Big-Cap hanya divonis breakdown jika drop dalam atau tembus jauh di bawah VWAP
        if diff_vwap_pct <= -2.2 or change <= -3.5 or (diff_vwap_pct <= -1.6 and change < -2.5):
            is_real_breakdown = True
    else:
        if diff_vwap_pct <= -1.8 or change <= -3.0 or (diff_vwap_pct <= -1.0 and change < -1.8):
            is_real_breakdown = True

    if is_real_breakdown:
        return (
            "MARKDOWN",
            "🔴 MARKDOWN / GUYURAN",
            cmf_label,
            f"Harga jatuh di bawah VWAP ({diff_vwap_pct:+.1f}%) dengan tekanan jual masif.",
            "🛑 ZONA BAHAYA / SEGERA CUT LOSS",
        )

    # 2. DISTRIBUSI TERSELUBUNG (Retail Trap Dinamis)
    is_false_markup = (change > 0 and diff_vwap_pct < -0.8)
    is_upper_wick_trap = (upper_wick_ratio >= 0.45 and price < hi * 0.96)
    is_climax_drop = (drop_from_hi_pct <= -4.5 and rel_vol >= 1.2)
    is_volume_churn = (rel_vol >= 2.0 and (hi - lo) / price <= 0.02 and diff_vwap_pct < 0)

    if is_false_markup or is_upper_wick_trap or is_climax_drop or is_volume_churn:
        reason_desc = (
            "Harga di bawah VWAP" if is_false_markup else
            f"Upper Wick Rejection {upper_wick_ratio*100:.0f}%" if is_upper_wick_trap else
            f"Drop {drop_from_hi_pct:.1f}% dari Pucuk" if is_climax_drop else
            "Volume Churning di Pucuk"
        )
        return (
            "DISTRIBUSI_TERSELUBUNG",
            "🟠 WASPADA: DISTRIBUSI TERSELUBUNG (RETAIL TRAP)",
            cmf_label,
            f"⚠️ Retail Trap: {reason_desc}. Smart money distribusi barang ke antrean bid ritel.",
            "⚠️ DILARANG HAKA / SELL ON STRENGTH",
        )

    lower_wick = max(0.0, min(op, price) - lo)
    lower_wick_ratio = lower_wick / rng

    # 3. PULLBACK SEHAT (Retest Area MA21/VWAP & Rebound Pantulan)
    # Deteksi Gold Setup (Gap Down Reversal to Dragonfly Doji T-Shape atau Bullish Hammer):
    # The Opening Drop: Asset opens lower than previous close or low, creating visible price gap
    is_gap_down = (
        (prev_low is not None and prev_low > 0 and op < prev_low) or
        (prev_close is not None and prev_close > 0 and op < prev_close)
    )

    body_sz = abs(price - op)
    # Dragonfly Doji (Murni Huruf "T"):
    # 1. Bentuk menyerupai huruf T: letak badan berada di 15% paling atas
    # 2. Harga open, close, dan high berada pada level yang sama atau sangat dekat
    # 3. Badan (body) sangat tipis atau tidak ada (<= 10% range)
    # 4. Ekor bawah (lower shadow) sangat panjang (>= 55% range)
    # 5. Tanpa ekor atas (upper shadow <= 10% range toleransi tick)
    is_dragonfly = (
        (rng > 0) and
        (upper_wick_ratio <= 0.10) and
        (body_sz / rng <= 0.10) and
        (lower_wick_ratio >= 0.55) and
        (((hi - min(op, price)) / rng) <= 0.15)
    )

    # Bullish Hammer Reversal (Alternatif T-Shape dengan Smart Body):
    is_hammer_rev = (
        (lower_wick >= 1.4 * body_sz) and
        (lower_wick_ratio >= 0.50) and
        (((price - lo) / rng) >= 0.55) and
        (upper_wick_ratio <= 0.18)
    )
    is_gold_setup = is_gap_down and (is_dragonfly or is_hammer_rev)

    # Deteksi pola prioritas khusus:
    is_ma21_wick_reclaim = (ema21 is not None and lo <= ema21 * 1.008 and price > ema21)
    is_hammer_pattern = (lower_wick >= 1.5 * body_sz) and (lower_wick_ratio >= 0.45)
    is_at_ma21_level = (ema21 is not None and abs(price - ema21) / ema21 <= 0.015)

    is_healthy_pullback = False
    if is_gold_setup or is_ma21_wick_reclaim or is_hammer_pattern or is_at_ma21_level:
        is_healthy_pullback = True
    elif is_bigcap:
        # Big-Cap koreksi dangkal dengan volume wajar
        if -1.5 <= diff_vwap_pct <= 0.8 and -2.0 <= change <= 0.8:
            is_healthy_pullback = True
    else:
        if -1.5 <= diff_vwap_pct <= 0.8 and change >= -2.0:
            is_healthy_pullback = True

    if is_healthy_pullback:
        if rel_vol >= 1.35 and change < 0 and not is_gold_setup:
            return (
                "DISTRIBUSI_TERSELUBUNG",
                "🟠 WASPADA: TEKANAN DUMP VOLUME TINGGI",
                cmf_label,
                f"Koreksi disertai lonjakan volume ({rel_vol:.1f}x rata-rata). Distribusi institusi aktif.",
                "⚠️ HINDARI MENANGKAP PISAU JATUH / WAIT",
            )
        if is_gold_setup:
            if is_dragonfly:
                pat_name = "Dragonfly Doji (T-Shape)"
                act_msg = "👑 STRONG BUY ON REVERSAL (GOLD DRAGONFLY)"
                desc_msg = f"Gap Down membentuk Dragonfly Doji huruf 'T' sempurna di area support (Rp {int(price):,}). Tekanan seller terserap habis, buyer merebut kendali penuh dan menutup harga di puncak tertinggi."
            else:
                pat_name = "Bullish Hammer"
                act_msg = "👑 STRONG BUY ON REVERSAL (GOLD HAMMER)"
                desc_msg = f"Gap Down dari penutupan sebelumnya namun buyer menyerap suplai dan membentuk Bullish Hammer di area support (Rp {int(price):,})."

            if rel_vol >= 1.0:
                desc_msg += f" Dikonfirmasi lonjakan volume ({rel_vol:.1f}x rata-rata) yang memperkuat reliabilitas pantulan."

            return (
                "PULLBACK_SEHAT",
                f"👑 GOLD SETUP · {pat_name.upper()}",
                cmf_label,
                desc_msg,
                act_msg,
            )
        if is_ma21_wick_reclaim:
            return (
                "PULLBACK_SEHAT",
                "🔥 PULLBACK SEHAT · RECLAIM MA21",
                cmf_label,
                f"Low sempat menguji/menembus MA21 (Rp {int(ema21):,}) namun buyer berhasil rebound dan tutup di atas MA21 (Rp {int(price):,}).",
                "🎯 SIAP BUY ON REVERSAL / RECLAIM MA21",
            )
        if is_hammer_pattern:
            return (
                "PULLBACK_SEHAT",
                "🔨 PULLBACK SEHAT · BULLISH HAMMER",
                cmf_label,
                f"Membentuk pola Bullish Hammer (Lower Wick {lower_wick_ratio*100:.0f}%) menyerap suplai di area support.",
                "🎯 SIAP BUY ON WEAKNESS / HAMMER REBOUND",
            )
        if change < 0 and lower_wick_ratio < 0.25:
            sup_est = int(lo) if lo > 0 else int(price * 0.98)
            return (
                "PULLBACK_BELUM_TERKONFIRMASI",
                "⏳ PULLBACK (BELUM TERKONFIRMASI)",
                cmf_label,
                f"Menguji area VWAP/MA ({diff_vwap_pct:+.1f}%) namun belum muncul ekor pantulan (Lower Wick {lower_wick_ratio*100:.0f}%).",
                f"Ada peluang beli jika bertahan di atas Rp {sup_est:,} & volume surut",
            )
        return (
            "PULLBACK_SEHAT",
            "🔵 PULLBACK SEHAT (TERKONFIRMASI)",
            cmf_label,
            f"Menguji area ekuilibrium/MA21 ({diff_vwap_pct:+.1f}%) dengan volume terkontrol dan pantulan buyer aktif.",
            "🎯 SIAP BUY ON WEAKNESS / RETEST VWAP",
        )

    # 4. PULLBACK DALAM / RETEST SUPPORT (Khusus Big-Cap Menguji Support/Kalman)
    if is_bigcap and -2.5 <= change < -1.2 and diff_vwap_pct >= -1.2:
        k_est = kalman_info.get("estimate", price) if kalman_info else price
        k_low = kalman_info.get("lower_band", price * 0.98) if kalman_info else (price * 0.98)
        if rel_vol >= 1.3:
            return (
                "DISTRIBUSI_TERSELUBUNG",
                "🟠 WASPADA: PULLBACK DISERTAI VOLUME DUMP",
                cmf_label,
                f"Retest demand namun tekanan jual institusional besar ({rel_vol:.1f}x volume normal).",
                "⚠️ JANGAN AVERAGING DOWN / WAIT",
            )
        if lower_wick_ratio < 0.25:
            return (
                "PULLBACK_BELUM_TERKONFIRMASI",
                "⏳ PULLBACK DALAM (BELUM TERKONFIRMASI)",
                cmf_label,
                f"Retest area demand/Kalman (Est Rp {int(k_est):,}) namun candle belum membentuk rejection wick.",
                f"Ada peluang beli jika bertahan di atas Rp {int(k_low):,} & tekanan jual reda",
            )
        return (
            "PULLBACK_DALAM",
            "🟠 PULLBACK DALAM / RETEST SUPPORT",
            cmf_label,
            f"Retest area demand / Kalman support (Est Rp {int(k_est):,} | Band Rp {int(k_low):,}, diff {diff_vwap_pct:+.1f}%). Suplai diserap antrean bid.",
            "🎯 WATCHLIST BOW / ANTRE BID DI DEMAND ZONE",
        )

    # 5. KENAIKAN SEHAT (Real Momentum Markup)
    if diff_vwap_pct > 0.3 and change >= 0.4:
        return (
            "KENAIKAN_SEHAT",
            "🟢 KENAIKAN SEHAT (REAL MARKUP)",
            cmf_label,
            f"Ekspansi harga di atas VWAP ({diff_vwap_pct:+.1f}%) terkonfirmasi momentum beli aktif.",
            "🚀 SIAP ENTRY / FOLLOW MOMENTUM",
        )

    # Default fallback netral
    if diff_vwap_pct >= 0:
        return (
            "KENAIKAN_SEHAT",
            "🟢 KENAIKAN SEHAT (MOMENTUM)",
            cmf_label,
            f"Bertahan di atas VWAP ({diff_vwap_pct:+.1f}%). Pantau konfirmasi volume lanjutan.",
            "👀 PANTAU VOLUME BREAKOUT",
        )
    elif is_bigcap and change >= -2.5:
        k_est = kalman_info.get("estimate", price) if kalman_info else price
        k_low = kalman_info.get("lower_band", price * 0.98) if kalman_info else (price * 0.98)
        return (
            "PULLBACK_DALAM",
            "🟠 PULLBACK DALAM / RETEST SUPPORT",
            cmf_label,
            f"Menguji support Kalman (Est Rp {int(k_est):,} | Band Rp {int(k_low):,}). Pantau konfirmasi pantulan.",
            "🎯 WATCHLIST BOW / ANTRE BID DI DEMAND ZONE",
        )
    else:
        return (
            "PELEMAHAN_MINOR",
            "⚪ PELEMAHAN KONSOLIDASI",
            cmf_label,
            f"Harga berada di bawah VWAP ({diff_vwap_pct:+.1f}%). Belum ada konfirmasi akumulasi.",
            "⏳ WAIT AND SEE",
        )


class DowValueScreener:
    """Engine untuk real-time momentum, swing confirmation, dan SMC reversal screening."""

    def __init__(self):
        self.sb_client = StockbitClient()
        self.bm_engine = BandarmologyEngine()

    def check_token_gatekeeper(self) -> Tuple[bool, str]:
        """
        Validasi masa aktif token Stockbit.
        Jika token tidak ada, tidak valid, atau kedaluwarsa -> langsung tolak!
        """
        self.sb_client._load_token()
        status = self.sb_client.get_token_status()
        is_valid = status.get("has_token", False) and status.get("is_valid", False)

        if not is_valid:
            msg = (
                "key expired\n"
                "Silakan perbarui Stockbit Bearer Token di menu Settings atau file .env "
                "sebelum melanjutkan screening."
            )
            return False, msg

        return True, ""

    def get_market_session_info(self) -> Dict[str, Any]:
        """
        Menghitung status sesi pasar, pro-rata waktu, dan benchmark RelVol dinamis.
        Bursa Efek Indonesia (WIB):
        - Sesi 1 : 09:00 - 12:00 (180 menit)
        - Sesi 2 : 13:30 - 15:45 (135 menit) -> Total 315 menit aktif.
        """
        try:
            from zoneinfo import ZoneInfo
            now = datetime.now(ZoneInfo("Asia/Jakarta"))
        except Exception:
            from datetime import timezone, timedelta
            wib_tz = timezone(timedelta(hours=7))
            now = datetime.now(wib_tz)

        cur_minutes = now.hour * 60 + now.minute

        # 09:00 = 540, 10:00 = 600, 11:00 = 660, 12:00 = 720
        # 13:30 = 810, 15:45 = 945
        if cur_minutes < 540:
            elapsed = 5
            mode_name = "Mode 1: Early Breakout (Pre-Open)"
            mode_type = "MODE_1"
        elif cur_minutes < 600:
            elapsed = max(5, cur_minutes - 540)
            mode_name = "Mode 1: Early Breakout (< 10:00 WIB)"
            mode_type = "MODE_1"
        elif cur_minutes < 660:
            elapsed = cur_minutes - 540
            mode_name = "Transisi: Base Retest (10:00 – 11:00 WIB)"
            mode_type = "TRANSISI"
        elif cur_minutes <= 720:
            elapsed = cur_minutes - 540
            mode_name = "Mode 2: Swing / EOD Confirmation (> 11:00 WIB)"
            mode_type = "MODE_2"
        elif cur_minutes < 810:
            elapsed = 180
            mode_name = "Sesi 1 Selesai / Jeda Siang (Menuju Sesi 2)"
            mode_type = "MODE_2"
        elif cur_minutes <= 945:
            elapsed = 180 + (cur_minutes - 810)
            mode_name = "Mode 2: Swing / EOD Confirmation (Sesi 2 Sore)"
            mode_type = "MODE_2"
        else:
            elapsed = 315
            mode_name = "Market Closed (Evaluasi Penutupan EOD)"
            mode_type = "MODE_2"

        pro_rata = min(1.0, elapsed / 315.0)

        # Dynamic RelVol threshold: pro-rata dari 1.8x standar EOD
        if mode_type == "MODE_1":
            min_relvol = max(0.20, round(0.50 * pro_rata, 2))
        elif mode_type == "TRANSISI":
            min_relvol = max(0.50, round(1.00 * pro_rata, 2))
        else:
            min_relvol = max(0.80, round(1.40 * pro_rata, 2))

        return {
            "mode_name": mode_name,
            "mode_type": mode_type,
            "time_str": now.strftime("%H:%M WIB"),
            "date_str": now.strftime("%d %b %Y"),
            "pro_rata_pct": pro_rata * 100,
            "min_relvol": min_relvol,
        }

    async def fetch_realtime_candidates(
        self, min_relvol: float, tracked_tickers: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Mengambil kandidat secara real-time dari pool likuiditas bursa TradingView (Top 100):
        - Price > 50 IDR
        - Value Traded >= 3 Miliar IDR (Memperluas cakupan tanpa mengorbankan waktu)
        - Smart Liquidity & Investment Guardrail:
          * Laba (+) ATAU
          * Turnaround Masif (Value Traded >= 25M, Market Cap >= 1.5T, Change <= 20%)
        """
        columns = [
            "name",
            "description",
            "close",
            "change",
            "relative_volume_10d_calc",
            "RSI",
            "VWAP",
            "Value.Traded",
            "net_income_ttm",
            "market_cap_basic",
            "open",
            "high",
            "low",
            "EMA21",
            "SMA20",
            "SMA50",
            "SMA200",
            "high[1]",
            "low[1]",
            "close[1]",
        ]

        payload = {
            "filter": [
                {"left": "close", "operation": "greater", "right": 50},
                {"left": "Value.Traded", "operation": "greater", "right": 3_000_000_000},
            ],
            "options": {"lang": "en"},
            "symbols": {"query": {"types": []}, "tickers": []},
            "columns": columns,
            "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
            "range": [0, 100],
        }

        candidates = []
        found_tickers = set()

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(
                    "https://scanner.tradingview.com/indonesia/scan",
                    json=payload,
                )
                if res.status_code == 200:
                    data = res.json()
                    for item in data.get("data", []):
                        d = item.get("d", [])
                        if len(d) >= 15:
                            ticker = d[0]
                            val_traded = float(d[7]) if d[7] is not None else 0.0
                            net_income = float(d[8]) if d[8] is not None else 0.0
                            mcap = float(d[9]) if d[9] is not None else 0.0
                            chg = float(d[3]) if d[3] is not None else 0.0

                            # Smart Liquidity & Investment Guardrail
                            is_profitable = net_income > 0
                            is_deep_liquid_turnaround = (val_traded >= 25_000_000_000 and mcap >= 1.5e12 and chg <= 20.0)

                            if not (is_profitable or is_deep_liquid_turnaround):
                                 continue

                            found_tickers.add(ticker)
                            rv = float(d[4]) if d[4] is not None else 1.0
                            ema21_val = float(d[13]) if d[13] is not None else float(d[2])
                            candidates.append({
                                "ticker": ticker,
                                "name": d[1] or ticker,
                                "price": float(d[2]),
                                "change": chg,
                                "rel_vol": rv,
                                "rsi": float(d[5]) if d[5] is not None else 50.0,
                                "vwap": float(d[6]) if d[6] is not None else float(d[2]),
                                "value_traded": val_traded,
                                "net_income_ttm": net_income,
                                "market_cap": mcap,
                                "open": float(d[10]) if d[10] is not None else float(d[2]),
                                "high": float(d[11]) if d[11] is not None else float(d[2]),
                                "low": float(d[12]) if d[12] is not None else float(d[2]),
                                "ema21": ema21_val,
                                "ema20": ema21_val,
                                "sma20": float(d[14]) if d[14] is not None else float(d[2]),
                                "sma50": float(d[15]) if len(d) > 15 and d[15] is not None else None,
                                "sma200": float(d[16]) if len(d) > 16 and d[16] is not None else None,
                                "prev_high": float(d[17]) if len(d) > 17 and d[17] is not None else None,
                                "prev_low": float(d[18]) if len(d) > 18 and d[18] is not None else None,
                                "prev_close": float(d[19]) if len(d) > 19 and d[19] is not None else None,
                                "cmf": 0.0,
                                "mfi": 50.0,
                            })

                # Jika ada emiten di Session Watchlist yang belum terambil di top 100, ambil secara spesifik
                if tracked_tickers:
                    missing_tickers = list(tracked_tickers - found_tickers)
                    if missing_tickers:
                        extra_payload = {
                            "filter": [
                                {"left": "name", "operation": "in_range", "right": missing_tickers}
                            ],
                            "options": {"lang": "en"},
                            "symbols": {"query": {"types": []}, "tickers": []},
                            "columns": columns,
                            "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                            "range": [0, len(missing_tickers)],
                        }
                        res_extra = await client.post(
                            "https://scanner.tradingview.com/indonesia/scan",
                            json=extra_payload,
                        )
                        if res_extra.status_code == 200:
                            data_extra = res_extra.json()
                            for item in data_extra.get("data", []):
                                d = item.get("d", [])
                                if len(d) >= 15:
                                    ticker = d[0]
                                    if ticker not in found_tickers:
                                        found_tickers.add(ticker)
                                        rv = float(d[4]) if d[4] is not None else 1.0
                                        ema21_val = float(d[13]) if d[13] is not None else float(d[2])
                                        candidates.append({
                                            "ticker": ticker,
                                            "name": d[1] or ticker,
                                            "price": float(d[2]),
                                            "change": float(d[3]) if d[3] is not None else 0.0,
                                            "rel_vol": rv,
                                            "rsi": float(d[5]) if d[5] is not None else 50.0,
                                            "vwap": float(d[6]) if d[6] is not None else float(d[2]),
                                            "value_traded": float(d[7]) if d[7] is not None else 0.0,
                                            "net_income_ttm": float(d[8]) if d[8] is not None else 0.0,
                                            "market_cap": float(d[9]) if d[9] is not None else 0.0,
                                            "open": float(d[10]) if d[10] is not None else float(d[2]),
                                            "high": float(d[11]) if d[11] is not None else float(d[2]),
                                            "low": float(d[12]) if d[12] is not None else float(d[2]),
                                            "ema21": ema21_val,
                                            "ema20": ema21_val,
                                            "sma20": float(d[14]) if d[14] is not None else float(d[2]),
                                            "sma50": float(d[15]) if len(d) > 15 and d[15] is not None else None,
                                            "sma200": float(d[16]) if len(d) > 16 and d[16] is not None else None,
                                            "prev_high": float(d[17]) if len(d) > 17 and d[17] is not None else None,
                                            "prev_low": float(d[18]) if len(d) > 18 and d[18] is not None else None,
                                            "prev_close": float(d[19]) if len(d) > 19 and d[19] is not None else None,
                                            "cmf": 0.0,
                                            "mfi": 50.0,
                                        })


            return candidates
        except Exception as e:
            log.error(f"Error fetching real-time screener candidates: {e}")

        return []

    async def analyze_candidate(
        self, cand: Dict[str, Any], session_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Analisis mendalam satu kandidat dengan SMC setup, Dow Theory, dan Bandarmology adaptif."""
        ticker = cand["ticker"]
        price = cand["price"]
        vwap = cand["vwap"]
        op = cand["open"]
        hi = cand["high"]
        lo = cand["low"]
        mcap = cand["market_cap"]
        rel_vol = cand.get("rel_vol", 1.0)
        cat_key = cand.get("_cat_key", "KENAIKAN_SEHAT")
        cat_label = cand.get("_cat_label", "🟢 KENAIKAN SEHAT")
        flow_insight = cand.get("_flow_insight", "")
        action_signal = cand.get("_action_signal", "SIAP ENTRY")

        # 1. Klasifikasi Tier & Durasi Akumulasi
        tier_label, days, tier_note = classify_stock_tier(ticker, mcap)

        # 2. Bandarmology Integration (Smart In-Memory RAM Caching)
        bandar_status = "🟡 Neutral"
        top_acc_str = ""
        concentration_spread = 0.0
        buyer = ""
        latest_date_str = datetime.now().strftime("%d/%m")

        try:
            today_ymd = datetime.now().strftime("%Y-%m-%d")
            cache_key = f"{ticker}_{days}"
            global _BM_IN_MEMORY_CACHE
            cached = _BM_IN_MEMORY_CACHE.get(cache_key)

            if cached and cached[0] == today_ymd:
                bm_res = cached[1]
            else:
                bm_res = await self.bm_engine.analyze(ticker, days=days)
                if bm_res:
                    _BM_IN_MEMORY_CACHE[cache_key] = (today_ymd, bm_res)

            if bm_res and bm_res.raw_summaries:
                latest_s = bm_res.raw_summaries[-1]
                latest_date_str = latest_s.date.strftime("%d/%m")

                now_hour = session_info.get("time_str", "12:00").split(":")[0]
                try:
                    is_post_market = int(now_hour) >= 17
                except Exception:
                    is_post_market = False

                summary_ymd = latest_s.date.strftime("%Y-%m-%d")
                if summary_ymd == today_ymd and is_post_market:
                    eod_tag = " (Live EOD)"
                else:
                    eod_tag = f" (EOD {latest_date_str})"

                daily_accdist = latest_s.bandar.broker_accdist.value if (latest_s.bandar and latest_s.bandar.broker_accdist) else ""
                daily_upper = daily_accdist.upper()
                phase_val = bm_res.phase.value if hasattr(bm_res.phase, "value") else str(bm_res.phase)
                phase_upper = phase_val.upper()
                sm_net = bm_res.cumulative_flow.total_smart_money_net if bm_res.cumulative_flow else 0.0
                fn_net = bm_res.foreign_net_total or 0.0

                if "ACC" in daily_upper or "ACC" in phase_upper:
                    label = daily_accdist.replace("_", " ").title() if daily_accdist else phase_val
                    bandar_status = f"🟢 {label}{eod_tag}"
                elif "MARKUP" in phase_upper or sm_net > 2e9 or fn_net > 2e9:
                    bandar_status = f"🟢 Markup Flow{eod_tag}"
                elif "DIST" in daily_upper or "DIST" in phase_upper:
                    label = daily_accdist.replace("_", " ").title() if daily_accdist else phase_val
                    bandar_status = f"🔴 {label}{eod_tag}"
                else:
                    bandar_status = f"🟡 Neutral{eod_tag}"

                buyer = bm_res.most_consistent_buyer or (latest_s.top_buyers[0].broker_code if latest_s.top_buyers else "")
                if buyer:
                    top_acc_str = f" · Akumulator: {buyer}"

                top_b_val = sum(b.value for b in latest_s.top_buyers[:3]) if latest_s.top_buyers else 0.0
                top_s_val = sum(s.value for s in latest_s.top_sellers[:3]) if latest_s.top_sellers else 0.0
                total_val = (latest_s.total_buy_value + latest_s.total_sell_value) / 2.0 or 1.0
                cr3_buyer = (top_b_val / total_val) * 100.0
                cr3_seller = (top_s_val / total_val) * 100.0
                concentration_spread = cr3_buyer - cr3_seller
        except Exception as e:
            log.debug(f"Bandarmology check skipped for {ticker}: {e}")

        # 3. Format Setup SMC & Deskripsi Dow Phase
        smc_setup = cand.get("_setup", "🚀 FRESH MOMENTUM BREAKOUT")
        cr3_info = f" | CR3 Spread: {concentration_spread:+.1f}%" if concentration_spread != 0.0 else ""

        if cat_key == "PULLBACK_SEHAT":
            dow_phase_desc = "🔵 FASE 2 · PULLBACK SEHAT (Akumulasi Re-entry)"
            smc_desc = f"Retest area ekuilibrium/VWAP Rp {vwap:.1f} dengan suplai kering ({rel_vol:.2f}x){cr3_info}"
        elif cat_key == "PULLBACK_BELUM_TERKONFIRMASI":
            dow_phase_desc = "⏳ FASE 2 · PULLBACK (Tunggu Konfirmasi)"
            smc_desc = f"Retest area ekuilibrium/VWAP Rp {vwap:.1f}, tunggu konfirmasi pantulan{cr3_info}"
        else:
            dow_phase_desc = "🟢 FASE 2 · MARKUP (Volume Expansion)"
            smc_desc = f"Ekspansi volume bersih di atas VWAP (+{(price - vwap) / vwap * 100:.1f}%){cr3_info}"

        # 4. Hitung Safe Stop Loss & Target TP Hibrid (SMC Resistance / Swing High / Kalman + Floor & Ceiling IHSG)
        tick = get_idx_tick_size(price)
        kalman_val = getattr(bm_res, "kalman_fair_value", None) if 'bm_res' in locals() and bm_res else None
        k_upper = cand.get("kalman_upper_band", 0.0)

        # 4A. Hitung Safe Stop Loss
        if cat_key in ("PULLBACK_SEHAT", "PULLBACK_BELUM_TERKONFIRMASI"):
            base_ref = min(lo, vwap)
            if kalman_val and 0 < kalman_val < price:
                base_ref = max(base_ref, kalman_val)
            safe_sl = align_to_tick(base_ref - (1 * tick), tick, round_down=True)
            if (price - safe_sl) / price > 0.04 or safe_sl >= price:
                safe_sl = align_to_tick(price * 0.97, tick, round_down=True)

            entry_low = align_to_tick(price - (1 * tick), tick)
            entry_str = f"Rp {entry_low:,} – Rp {int(price):,}"

        else:  # KENAIKAN_SEHAT / MOMENTUM
            if kalman_val and 0 < kalman_val < price and (price - kalman_val) / price <= 0.035:
                safe_sl = align_to_tick(kalman_val - (1 * tick), tick, round_down=True)
            elif vwap > 0 and vwap < price and (price - vwap) / price <= 0.035:
                safe_sl = align_to_tick(vwap - (1 * tick), tick, round_down=True)
            else:
                safe_sl = align_to_tick(lo - (1 * tick), tick, round_down=True)

            if (price - safe_sl) / price > 0.04 or safe_sl >= price:
                safe_sl = align_to_tick(price * 0.97, tick, round_down=True)

            entry_str = f"Rp {int(price):,} – Rp {int(price + (1 * tick)):,}"

        risk_pts = max(tick, price - safe_sl)

        # 4B. Target TP Murni Berbasis Market Structure Riil (Swing High, Angka Genap, Fibonacci, Kalman)
        target_tp, potensi_pct, tp_desc, is_viable = calculate_market_structure_tp(
            price=price,
            hi=hi,
            lo=lo,
            op=op,
            vwap=vwap,
            kalman_upper=k_upper,
            tier_label=tier_label,
        )
        rr_ratio = (target_tp - price) / risk_pts if risk_pts > 0 else 0.0

        return {
            "ticker": ticker,
            "name": cand["name"],
            "tier_label": tier_label,
            "tier_note": tier_note,
            "days": days,
            "dow_phase": dow_phase_desc,
            "smc_setup": smc_setup,
            "smc_desc": smc_desc,
            "price": price,
            "change": cand["change"],
            "vwap": vwap,
            "rel_vol": rel_vol,
            "rsi": cand.get("rsi", 50.0),
            "cmf": cand.get("cmf", 0.0),
            "mfi": cand.get("mfi", 50.0),
            "cat_key": cat_key,
            "cat_label": cat_label,
            "cmf_label": f"RelVol: {rel_vol:.2f}x (Intraday)",
            "flow_insight": flow_insight,
            "action_signal": action_signal,
            "value_b": cand["value_traded"] / 1e9,
            "laba_b": cand["net_income_ttm"] / 1e9,
            "bandar_status": f"{bandar_status}{top_acc_str}",
            "buyer": buyer or "Institusi",
            "date_str": latest_date_str,
            "concentration_spread": concentration_spread,
            "entry_str": entry_str,
            "safe_sl": safe_sl,
            "target_tp": target_tp,
            "potensi_pct": potensi_pct,
            "rr_ratio": rr_ratio,
            "tp_desc": tp_desc,
            "is_viable": is_viable and (rr_ratio >= 1.5),
            "low_extreme": int(lo),
        }

    async def run(self) -> str:
        """Menjalankan full screener pipeline dengan arsitektur baru: Top 3 Pullback Sehat + Top 3 Uptrend + Avoid List."""
        # 1. Gatekeeper Token Stockbit
        ok, gate_msg = self.check_token_gatekeeper()
        if not ok:
            return gate_msg

        # 2. Informasi Sesi & Sinkronisasi Tanggal Watchlist
        session_info = self.get_market_session_info()
        global SESSION_RADAR_WATCHLIST, SESSION_WATCHLIST_DATE
        today_str = datetime.now().strftime("%Y-%m-%d")
        if SESSION_WATCHLIST_DATE != today_str:
            SESSION_RADAR_WATCHLIST.clear()
            SESSION_WATCHLIST_DATE = today_str

        # 3. Ambil Kandidat Real-Time (Top 100 Likuid IDX)
        tracked_keys = set(SESSION_RADAR_WATCHLIST.keys())
        candidates = await self.fetch_realtime_candidates(session_info["min_relvol"], tracked_tickers=tracked_keys)

        if not candidates:
            return (
                f"─── DOW REALTIME VALUE & SMC SCREENER ───\n"
                f"Sesi: {session_info['mode_name']} · {session_info['time_str']}\n"
                f"Filter: Likuiditas ≥ 3B | Laba (+) / Turnaround Masif | SMC & VWAP\n\n"
                f"ℹ️ Belum ada saham yang memenuhi seluruh kriteria likuiditas pada sesi ini.\n"
                f"Silakan ulangi beberapa saat lagi saat volatilitas transaksi bursa meningkat."
            )

        # 4. Deteksi Degradasi / Distribusi di Pucuk dari Session Watchlist
        degraded_alerts = []
        cand_map = {c["ticker"]: c for c in candidates}

        for t, track in list(SESSION_RADAR_WATCHLIST.items()):
            c = cand_map.get(t)
            if c:
                peak = max(track.get("peak_price", track.get("first_price", c["price"])), c["high"])
                track["peak_price"] = peak
                drop_pct = ((c["price"] - peak) / peak) * 100 if peak > 0 else 0.0
                rng = max(1.0, c["high"] - c["low"])
                upper_wick_ratio = max(0.0, c["high"] - max(c["open"], c["price"])) / rng
                diff_vwap = ((c["price"] - c["vwap"]) / c["vwap"]) * 100 if c["vwap"] > 0 else 0.0

                if drop_pct <= -3.5 or upper_wick_ratio >= 0.45 or diff_vwap < -0.8:
                    reason = (
                        f"Drop {drop_pct:.1f}% dari Pucuk" if drop_pct <= -3.5 else
                        f"Upper Wick Rejection ({upper_wick_ratio*100:.0f}%)" if upper_wick_ratio >= 0.45 else
                        f"Breakdown VWAP ({diff_vwap:+.1f}%)"
                    )
                    degraded_alerts.append({
                        "ticker": t,
                        "first_time": track.get("first_time", "Sesi Pagi"),
                        "first_status": track.get("first_status", "Rekomendasi"),
                        "first_price": track.get("first_price", c["price"]),
                        "price": c["price"],
                        "peak": peak,
                        "drop_pct": drop_pct,
                        "reason": reason,
                        "action": "LOCK PROFIT / SEGERA AMANKAN POSISI (Dilarang Averaging Up)",
                    })

        # 5. Klasifikasi Cepat & Pemilihan Top 3 Pullback Sehat + Top 3 Uptrend Momentum + Deep Pullbacks
        pre_pullbacks = []
        pre_uptrends = []
        deep_pullbacks = []
        avoid_list = []

        from pulse.core.data.yfinance import YFinanceFetcher
        fetcher = YFinanceFetcher()

        for c in candidates:
            px = c["price"]
            hi = c["high"]
            lo = c["low"]
            op = c["open"]
            vwap = c["vwap"]
            ema20 = c.get("ema20", px)
            rv = c["rel_vol"]
            val_b = c["value_traded"] / 1e9
            mcap = c["market_cap"]
            chg = c["change"]
            diff_vwap = ((px - vwap) / vwap) * 100 if vwap > 0 else 0.0
            rng = max(1.0, hi - lo)
            lower_wick = max(0.0, min(op, px) - lo)
            lower_wick_ratio = lower_wick / rng
            upper_wick = max(0.0, hi - max(op, px))
            upper_wick_ratio = upper_wick / rng
            is_bigcap = (mcap >= 70e12 or c["ticker"] in TRUE_BIG_CAPS)

            # Kalman Filter Zero-Lag State & Corridor Check untuk Big-Caps & Saham Likuid
            kalman_info = None
            if is_bigcap or val_b >= 20.0:
                kalman_info = await get_cached_kalman_info(c["ticker"], fetcher)
                if kalman_info:
                    c["kalman_estimate"] = kalman_info["estimate"]
                    c["kalman_lower_band"] = kalman_info["lower_band"]
                    c["kalman_upper_band"] = kalman_info["upper_band"]
                    c["kalman_in_corridor"] = kalman_info["in_corridor"]
                    c["double_extreme_oversold"] = kalman_info.get("double_extreme_oversold", False)
                    c["double_extreme_overbought"] = kalman_info.get("double_extreme_overbought", False)

            k, cat_label, cmf_label, flow_insight, action_signal = classify_flow_status(
                price=px,
                vwap=vwap,
                change=chg,
                cmf=c.get("cmf", 0.0),
                mfi=c.get("mfi", 50.0),
                rel_vol=rv,
                open_p=op,
                high_p=hi,
                low_p=lo,
                is_bigcap=is_bigcap,
                kalman_info=kalman_info,
                sma50=c.get("sma50"),
                sma200=c.get("sma200"),
                ema21=c.get("ema21") or c.get("ema20"),
                prev_low=c.get("prev_low"),
                prev_close=c.get("prev_close"),
            )
            c["_cat_key"] = k
            c["_cat_label"] = cat_label
            c["_flow_insight"] = flow_insight
            c["_action_signal"] = action_signal

            # Guardrail struktur: posisi harga terhadap GARIS KALMAN
            # (pengganti deadcross MA21 <= MA50 yang lagging).
            # Harga di atas Kalman -> reversal boleh dinilai; di bawah ->
            # masuk avoid list. Tanpa Kalman -> fallback aturan MA lama.
            ema21 = c.get("ema21") or c.get("ema20")
            sma50 = c.get("sma50")
            sma200 = c.get("sma200")
            prev_high = c.get("prev_high")

            k_struct = evaluate_kalman_structure(px, kalman_info)
            if k_struct["available"]:
                structure_broken = not bool(k_struct["price_above"])
                k_fv = k_struct.get("fair_value") or 0.0
                k_st = k_struct.get("stretch_pct") or 0.0
                reject_reason = (
                    f"Harga (Rp {px:,.0f}) di bawah garis Kalman "
                    f"(Rp {k_fv:,.0f}, stretch {k_st:+.1f}%)"
                )
            else:
                is_deadcross = (ema21 is not None and sma50 is not None
                                and ema21 <= sma50)
                is_breakdown_ma50 = (sma50 is not None and px < sma50 * 0.985)
                structure_broken = is_deadcross or is_breakdown_ma50
                reject_reason = (
                    "Struktural Deadcross (MA21 <= MA50) "
                    "[Fallback: Kalman tidak tersedia]"
                    if is_deadcross else
                    f"Breakdown Lantai MA50 (Rp {int(sma50):,}) "
                    "[Fallback: Kalman tidak tersedia]"
                )

            if structure_broken:
                avoid_list.append({
                    "ticker": c["ticker"],
                    "price": px,
                    "change": chg,
                    "diff_vwap": diff_vwap,
                    "reason": f"Ditolak: {reject_reason} "
                                 f"(Struktur Ekuilibrium Bearish)",
                })
                continue

            # Deteksi Pola Prioritas Pullback Khusus (Sesuai Standar Orchestrator):
            # a) Wick Retest & Reclaim MA21: Low menusuk MA21 namun buyer rebound & close > MA21
            is_ma21_wick_reclaim = (ema21 is not None and lo <= ema21 * 1.008 and px > ema21)

            # b) Bullish Hammer / Pin Bar Reversal (Long Lower Tail & Smart Body):
            body_size = abs(px - op)
            is_hammer_pattern = (lower_wick >= 1.5 * body_size) and (lower_wick_ratio >= 0.45) and not (upper_wick_ratio >= 0.40)

            # c) Presisi Ekuilibrium di Level MA21:
            is_at_ma21_level = (ema21 is not None and (abs(px - ema21) / ema21 <= 0.015 or abs(lo - ema21) / ema21 <= 0.01))

            # Tuning 2 & 3: Seksi Khusus PULLBACK DALAM / RETEST SUPPORT (Big-Cap Sehat)
            if k == "PULLBACK_DALAM" or k == "DOUBLE_EXTREME_REVERSAL":
                k_est = c.get("kalman_estimate", px)
                k_low = c.get("kalman_lower_band", px * 0.98)
                early_warn = ""
                if rv >= 1.4:
                    early_warn = " · ⚠️ Vol Tinggi (Pantau Absorption di Support)"
                reason_str = f"🔥 Reversal Setup (Est Rp {int(k_est):,} | Band Rp {int(k_low):,})" if k == "DOUBLE_EXTREME_REVERSAL" else f"Retest Demand (Est Rp {int(k_est):,} | Band Rp {int(k_low):,}){early_warn}"
                deep_pullbacks.append({
                    "ticker": c["ticker"],
                    "price": px,
                    "change": chg,
                    "diff_vwap": diff_vwap,
                    "kalman_est": k_est,
                    "kalman_low": k_low,
                    "reason": reason_str,
                })

            # Jika masuk Retail Trap atau Markdown -> masukkan ke Avoid List
            if k in ("DISTRIBUSI_TERSELUBUNG", "MARKDOWN"):
                reason = "Breakdown VWAP / Tekanan Jual" if k == "MARKDOWN" else "Retail Trap / Rejection Pucuk"
                if c.get("double_extreme_overbought"):
                    reason = "⚠️ Double Extreme Overbought (Rawan Profit Taking Tajam)"
                elif upper_wick_ratio >= 0.45:
                    reason = f"Upper Wick Rejection ({upper_wick_ratio*100:.0f}%)"
                elif diff_vwap < -0.8 and chg > 0:
                    reason = "False Markup (Harga di bawah VWAP)"
                avoid_list.append({
                    "ticker": c["ticker"],
                    "price": px,
                    "change": chg,
                    "diff_vwap": diff_vwap,
                    "reason": reason,
                })
                continue

            # A. Evaluasi PULLBACK SEHAT & DOUBLE EXTREME REVERSAL
            # Deteksi Gold Setup (Gap Down Reversal to Dragonfly Doji T-Shape atau Bullish Hammer):
            c_prev_lo = c.get("prev_low")
            c_prev_cl = c.get("prev_close")
            is_c_gap_down = (
                (c_prev_lo is not None and c_prev_lo > 0 and op < c_prev_lo) or
                (c_prev_cl is not None and c_prev_cl > 0 and op < c_prev_cl)
            )

            is_c_dragonfly = (
                (rng > 0) and
                (upper_wick_ratio <= 0.10) and
                (body_size / rng <= 0.10) and
                (lower_wick_ratio >= 0.55) and
                (((hi - min(op, px)) / rng) <= 0.15)
            )
            is_c_hammer_rev = (
                (lower_wick >= 1.4 * body_size) and
                (lower_wick_ratio >= 0.50) and
                (((px - lo) / rng) >= 0.55) and
                (upper_wick_ratio <= 0.18)
            )
            is_gold_setup = is_c_gap_down and (is_c_dragonfly or is_c_hammer_rev)

            is_pullback = False
            is_double_reversal = (k == "DOUBLE_EXTREME_REVERSAL") or c.get("double_extreme_oversold", False)
            has_new_high = (hi > prev_high) if (prev_high is not None and prev_high > 0) else False

            if is_gold_setup or is_double_reversal:
                is_pullback = True
            else:
                in_support_range = (
                    is_ma21_wick_reclaim or
                    is_hammer_pattern or
                    is_at_ma21_level or
                    (-1.5 <= diff_vwap <= +0.8) or
                    (ema21 is not None and px >= ema21 * 0.985) or
                    (sma50 is not None and px >= sma50 * 0.985)
                )
                has_micro_confirmation = has_new_high or is_ma21_wick_reclaim or is_hammer_pattern
                if in_support_range and has_micro_confirmation and chg >= -2.5 and rv <= 1.35:
                    is_pullback = True

            if is_pullback:
                # Pullback Quality Score (0 - 100)
                pb_score = 0
                if is_gold_setup:
                    pb_score += 60 if is_c_dragonfly else 55  # Super Prioritas 0 (Gold Setup Reversal)
                    if rv >= 1.0:
                        pb_score += 5  # Bonus Volume Confirmation
                    setup = "👑 GOLD SETUP · DRAGONFLY DOJI (T-SHAPE)" if is_c_dragonfly else "👑 GOLD SETUP · GAP DOWN HAMMER REVERSAL"
                elif is_ma21_wick_reclaim:
                    pb_score += 45  # Prioritas 1: Sweep wick & reclaim MA21
                    setup = "🔥 RECLAIM MA21 POST-WICK SWEEP"
                elif is_hammer_pattern:
                    pb_score += 40  # Prioritas Tinggi: Hammer demand absorption
                    setup = "🔨 BULLISH HAMMER DEMAND ABSORPTION"
                elif is_at_ma21_level:
                    pb_score += 35  # Prioritas: Presisi level MA21
                    setup = "🎯 RETEST EKUILIBRIUM LEVEL MA21"
                elif is_double_reversal:
                    pb_score += 35
                    setup = "🔥 DOUBLE EXTREME REVERSAL (BB + KALMAN)"
                elif lower_wick_ratio >= 0.30:
                    pb_score += 25
                    setup = "⚡ SMC LIQUIDITY SWEEP & RECLAIM"
                elif abs(px - (ema21 or px)) / (ema21 or px) <= 0.012:
                    pb_score += 30
                    setup = "📦 BULLISH ORDER BLOCK / MA21 RETEST"
                elif abs(px - vwap) / vwap <= 0.008:
                    pb_score += 25
                    setup = "🎯 BULLISH FVG / VWAP RETEST"
                elif kalman_info and kalman_info.get("in_corridor"):
                    pb_score += 25
                    setup = "🎯 KALMAN CORRIDOR DEMAND RETEST"
                else:
                    pb_score += 20
                    setup = "🔵 DYNAMIC BASE RETEST"

                # Wyckoff Absorption Pillar (Max 30)
                if rv <= 0.65: pb_score += 30
                elif rv <= 0.90: pb_score += 25
                elif rv <= 1.10: pb_score += 18
                else: pb_score += 10

                # Liquidity & Tier Pillar (Max 30)
                if is_bigcap: pb_score += 25
                elif val_b >= 20.0: pb_score += 20
                else: pb_score += 15

                c["_quality_score"] = pb_score
                c["_setup"] = setup
                pre_pullbacks.append(c)
                continue

            # B. Evaluasi UPTREND MOMENTUM (Dual-Tier Thresholds - Bebas Beli Pucuk)
            is_uptrend = False
            if diff_vwap > 0.4 and not c.get("double_extreme_overbought"):
                if is_bigcap and chg >= 0.5 and rv >= 0.6:
                    is_uptrend = True
                elif not is_bigcap and 1.2 <= chg <= 18.0 and rv >= 1.0:
                    is_uptrend = True

            if is_uptrend:
                # Momentum Quality Score (0 - 100)
                m_score = 0
                if rv >= 2.0: m_score += 35
                elif rv >= 1.4: m_score += 28
                elif rv >= 1.0: m_score += 20
                else: m_score += 15

                if diff_vwap >= 1.5: m_score += 30
                elif diff_vwap >= 0.8: m_score += 22
                else: m_score += 15

                if (hi - px) / rng <= 0.15: m_score += 25
                elif (hi - px) / rng <= 0.30: m_score += 18
                else: m_score += 10

                if val_b >= 50.0: m_score += 10
                else: m_score += 5

                c["_quality_score"] = m_score
                c["_setup"] = "🚀 FRESH MOMENTUM BREAKOUT"
                pre_uptrends.append(c)

        # Urutkan berdasarkan Quality Score tertinggi
        pre_pullbacks.sort(key=lambda x: x.get("_quality_score", 0), reverse=True)
        pre_uptrends.sort(key=lambda x: x.get("_quality_score", 0), reverse=True)

        # 6. Analisis Mendalam dan Auto-Eliminasi Kandidat dengan Reward < 2.0%
        # Ambil batch kandidat teratas (maksimal 8 per kategori) untuk diproses hingga kuota 3 terpenuhi
        batch_pullbacks = pre_pullbacks[:8]
        batch_uptrends = pre_uptrends[:8]

        tasks_pullback = [self.analyze_candidate(c, session_info) for c in batch_pullbacks]
        tasks_uptrend = [self.analyze_candidate(c, session_info) for c in batch_uptrends]

        analyzed_pullbacks = await asyncio.gather(*tasks_pullback)
        analyzed_uptrends = await asyncio.gather(*tasks_uptrend)

        # Filter & Auto-Eliminasi Berbasis Market Structure Riil:
        # Hanya ajukan jika secara struktur teknikal riil (Swing High / Round Number / Fib)
        # memberikan ruang gerak >= 2.0% dan tidak melayang di awang-awang (is_viable is True)
        results_pullback = []
        for r in analyzed_pullbacks:
            if r.get("is_viable", False):
                results_pullback.append(r)
                if len(results_pullback) == 3:
                    break
            else:
                log.info(
                    f"Auto-eliminasi {r['ticker']}: Resistensi riil ({r.get('tp_desc', '')}) hanya memberikan potensi {r.get('potensi_pct', 0):.1f}% (< 2.0% minimum scalping space / tidak realistis). Menggantikan dengan kandidat berikutnya."
                )

        results_uptrend = []
        for r in analyzed_uptrends:
            if r.get("is_viable", False):
                results_uptrend.append(r)
                if len(results_uptrend) == 3:
                    break
            else:
                log.info(
                    f"Auto-eliminasi {r['ticker']}: Resistensi riil ({r.get('tp_desc', '')}) hanya memberikan potensi {r.get('potensi_pct', 0):.1f}% (< 2.0% minimum scalping space / tidak realistis). Menggantikan dengan kandidat berikutnya."
                )

        # 7. Daftarkan ke Session Watchlist agar ter-track pada scan berikutnya
        for r in results_pullback:
            if r["ticker"] not in SESSION_RADAR_WATCHLIST:
                SESSION_RADAR_WATCHLIST[r["ticker"]] = {
                    "first_time": session_info["time_str"],
                    "first_status": "PULLBACK",
                    "first_price": r["price"],
                    "peak_price": r.get("low_extreme", r["price"]),
                }

        for r in results_uptrend:
            if r["ticker"] not in SESSION_RADAR_WATCHLIST:
                SESSION_RADAR_WATCHLIST[r["ticker"]] = {
                    "first_time": session_info["time_str"],
                    "first_status": "UPTREND",
                    "first_price": r["price"],
                    "peak_price": r["price"],
                }

        # 8. Simpan ke Cache Global untuk Shortcut Copy (/dow copy) dan /overview focus
        sorted_results = list(results_pullback) + list(results_uptrend)
        global LAST_VALUE_SCAN_RESULTS, LAST_VALUE_SCAN_LIST
        LAST_VALUE_SCAN_RESULTS.clear()
        LAST_VALUE_SCAN_RESULTS.update({r["ticker"]: r for r in sorted_results})
        LAST_VALUE_SCAN_LIST.clear()
        LAST_VALUE_SCAN_LIST.extend(sorted_results)

        # 9. Format Laporan Akhir
        return self.format_categorized_report(
            top_pullbacks=list(results_pullback),
            top_uptrends=list(results_uptrend),
            deep_pullbacks=deep_pullbacks,
            degraded_alerts=degraded_alerts,
            avoid_list=avoid_list,
            session_info=session_info,
        )

    def format_single_card(self, r: Dict[str, Any], index: int = 1) -> str:
        """Format satu kartu saham yang siap di-copy ke media sosial/chat dengan format Monospace Code Block."""
        tier = r.get("tier_label", "[Mid-Cap]")
        raw_note = r.get("tier_note", "")
        if "Second Liner" in raw_note or "2nd Liner" in raw_note:
            tier_note = "2nd Liner"
        elif "Blue Chip" in raw_note or "1st Liner" in raw_note:
            tier_note = "1st Liner"
        elif "Third Liner" in raw_note or "3rd Liner" in raw_note:
            tier_note = "3rd Liner"
        else:
            tier_note = raw_note.split("(")[0].strip() if raw_note else "2nd Liner"

        days = r.get("days", 5)

        raw_phase = r.get("dow_phase", "")
        phase_clean = (
            raw_phase.split("(")[0]
            .replace("🟢", "")
            .replace("🔴", "")
            .replace("🔵", "")
            .replace("⚠️", "")
            .strip()
        )
        if not phase_clean:
            phase_clean = "FASE 2 · MARKUP"

        vwap_val = r.get("vwap", 0.0)

        raw_setup = r.get("smc_setup", "SMC Setup")
        setup_clean = (
            raw_setup
            .replace("📦", "")
            .replace("⚡", "")
            .replace("🚀", "")
            .replace("⚠️", "")
            .replace("🛑", "")
            .replace("🎯", "")
            .strip()
        )
        words = setup_clean.split()
        formatted_words = []
        for w in words:
            if w.upper() in ("FVG", "VWAP", "SMC", "CHOCH", "BOS", "OB", "EMA20"):
                formatted_words.append(w.upper())
            elif "/" in w:
                sub = [sw.upper() if sw.upper() in ("FVG", "VWAP", "SMC", "EMA20") else sw.capitalize() for sw in w.split("/")]
                formatted_words.append("/".join(sub))
            elif w.lower() in ("and", "&"):
                formatted_words.append("&")
            else:
                formatted_words.append(w.capitalize())
        setup_formatted = " ".join(formatted_words) if formatted_words else "FVG / VWAP Retest & Bounce"

        price = r.get("price", 0.0)
        diff_pct = ((price - vwap_val) / vwap_val * 100) if vwap_val > 0 else 0.0
        cat_key = r.get("cat_key", "")

        if cat_key == "KENAIKAN_SEHAT":
            analisis_str = f"Di atas VWAP ({diff_pct:+.1f}%). Cek vol."
        elif cat_key == "PULLBACK_SEHAT":
            analisis_str = f"Retest VWAP ({diff_pct:+.1f}%). Suplai kering."
        elif cat_key == "PULLBACK_BELUM_TERKONFIRMASI":
            analisis_str = f"Retest VWAP ({diff_pct:+.1f}%). Belum konfirmasi."
        elif cat_key == "DISTRIBUSI_TERSELUBUNG":
            analisis_str = f"Waspada Rejection Pucuk. Cek bid."
        else:
            analisis_str = f"Di bawah VWAP ({diff_pct:+.1f}%). Tekanan jual."

        raw_signal = r.get("action_signal", "PANTAU")
        signal_clean = (
            raw_signal
            .replace("⚠️", "")
            .replace("🟢", "")
            .replace("🎯", "")
            .replace("🔴", "")
            .replace("🚀", "")
            .replace("⏳", "")
            .strip()
        )

        if "rejection" in r.get("smc_desc", "").lower() or cat_key == "KENAIKAN_SEHAT":
            ftprint_str = f"Retest VWAP {vwap_val:.1f} + buy push"
        elif "sweep" in r.get("smc_desc", "").lower():
            lo_val = r.get("low_extreme", int(price * 0.98))
            ftprint_str = f"Sweep Low {lo_val} + reclaim VWAP"
        elif cat_key == "PULLBACK_SEHAT":
            ftprint_str = f"Retest VWAP {vwap_val:.1f} + supply absorption"
        elif cat_key == "PULLBACK_BELUM_TERKONFIRMASI":
            ftprint_str = f"Retest VWAP {vwap_val:.1f} + waiting bounce"
        elif cat_key == "DISTRIBUSI_TERSELUBUNG":
            ftprint_str = f"Distribusi di VWAP {vwap_val:.1f} + bid absorpsi"
        else:
            ftprint_str = f"Breakdown VWAP {vwap_val:.1f} + selling wave"

        rel_vol_val = r.get("rel_vol", 1.0)
        rsi_val = r.get("rsi", 50.0)
        flow_str = f"RelVol {rel_vol_val:.2f}x ‹› RSI {rsi_val:.1f} ‹› VWAP {vwap_val:.1f}"

        val_b = r.get("value_b", 0.0)
        val_str = f"Rp {val_b / 1e3:.2f}T" if val_b >= 1000 else f"Rp {val_b:.1f}M"

        laba_b = r.get("laba_b", 0.0)
        laba_sign = "+" if laba_b >= 0 else ""
        laba_str = f"{laba_sign}Rp {laba_b / 1e3:.2f}T" if abs(laba_b) >= 1000 else f"{laba_sign}Rp {laba_b:.1f}M"
        likuid_str = f"Val {val_str} ‹› TTM {laba_str}"

        date_tag = r.get("date_str")
        if not date_tag:
            date_tag = datetime.now().strftime("%d/%m")

        if cat_key in ("KENAIKAN_SEHAT", "PULLBACK_SEHAT"):
            acc_label = f"Acc ({date_tag})"
        elif cat_key == "DISTRIBUSI_TERSELUBUNG":
            acc_label = f"Dist ({date_tag})"
        else:
            acc_label = f"Outflow ({date_tag})"

        buyer = r.get("buyer") or "Institusi"
        bandar_str = f"{acc_label} ‹› {buyer} (Akum {days}H Base)"

        entry_s = r.get("entry_str", f"Rp {int(price):,}")
        target_tp = int(r.get("target_tp", price * 1.05))
        potensi = r.get("potensi_pct", 5.0)
        rr_val = r.get("rr_ratio", 2.0)
        safe_sl = int(r.get("safe_sl", price * 0.97))
        lo_extreme = r.get("low_extreme", int(price * 0.97))

        header = f"*{index}. {r['ticker']} — {r['name']}* · Rp {int(price):,} ({r['change']:+.2f}%)"

        code_lines = [
            f"Kategori : {tier} {tier_note} (Akum {days}H)",
            f"Fase Dow : {phase_clean} · VWAP: {vwap_val:.1f}",
            f"SMC Setup: {setup_formatted}",
            "",
            f"•  Analisis: {analisis_str}",
            f"•  Sinyal  : {signal_clean}",
            f"•  Ftprint : {ftprint_str}",
            f"•  Flow    : {flow_str}",
            f"•  Likuid  : {likuid_str}",
            f"•  Bandar  : {bandar_str}",
            "",
            f"•  Entry   : {entry_s} ‹› TP : Rp {target_tp:,} (+{potensi:.1f}%) · R:R 1:{rr_val:.1f}",
            f"•  Safe SL : Rp {safe_sl:,} (Sweep {lo_extreme} / Anti Wyckoff)",
        ]

        body = "\n".join(code_lines)
        return f"{header}\n```\n{body}\n```"

    def format_categorized_report(
        self,
        top_pullbacks: List[Dict[str, Any]],
        top_uptrends: List[Dict[str, Any]],
        degraded_alerts: List[Dict[str, Any]],
        avoid_list: List[Dict[str, Any]],
        session_info: Dict[str, Any],
        deep_pullbacks: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        """Format laporan lengkap terkelompok untuk CLI dan Web UI."""
        lines = []
        lines.append("🔥 *DOW REALTIME RADAR & MONEY FLOW (/fast)*")
        lines.append(f"📅 Sesi: {session_info['mode_name']} · {session_info['time_str']}")
        lines.append("📊 Matriks: Konfluensi SMC (FVG/OB/Sweep) + VWAP Retest + Wyckoff Supply Absorption + Kalman Equilibrium")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

        idx_counter = 1

        # 1. BLOK 🔵 TOP 3 PULLBACK SEHAT
        lines.append(f"🔵 [TOP {len(top_pullbacks)} PULLBACK SEHAT · RETEST VWAP & LOW-VOL ABSORPTION]")
        lines.append("> Peluang akumulasi di area ekuilibrium (FVG/Order Block/Sweep) dengan risiko terukur.")
        if top_pullbacks:
            lines.append("")
            for r in top_pullbacks:
                lines.append(f"[ 📋 Salin Cepat: /dow copy {r['ticker']} atau /dow copy {idx_counter} ]")
                lines.append(self.format_single_card(r, index=idx_counter))
                idx_counter += 1
        else:
            lines.append("  (Tidak ada emiten memenuhi kriteria pullback sehat saat ini)")
        lines.append("")

        # 2. BLOK 🟢 TOP 3 UPTREND MOMENTUM
        lines.append(f"🟢 [TOP {len(top_uptrends)} UPTREND · FRESH MOMENTUM BREAKOUT]")
        lines.append("> Ekspansi volume di atas VWAP untuk scalping cepat & 1-day swing (BTST).")
        if top_uptrends:
            lines.append("")
            for r in top_uptrends:
                lines.append(f"[ 📋 Salin Cepat: /dow copy {r['ticker']} atau /dow copy {idx_counter} ]")
                lines.append(self.format_single_card(r, index=idx_counter))
                idx_counter += 1
        else:
            lines.append("  (Tidak ada emiten memenuhi kriteria uptrend momentum saat ini)")
        lines.append("")

        # 3. BLOK 🟠 PULLBACK DALAM / RETEST SUPPORT (BIG-CAP DEMAND CORRIDOR)
        if deep_pullbacks:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(f"🟠 [PULLBACK DALAM / RETEST SUPPORT · BIG-CAP · {len(deep_pullbacks)} Emiten]")
            lines.append("> Koreksi terukur menguji area ekuilibrium/Kalman support. Dilarang HAKA, pasang antrean Buy on Weakness:")
            for p in deep_pullbacks[:4]:
                lines.append(f"• *{p['ticker']}* (Rp {int(p['price']):,} | {p['change']:+.2f}% | VWAP Diff {p['diff_vwap']:+.1f}% · {p['reason']})")
                lines.append(f"  ↳ 💡 Sinyal: *Siapkan antrean di Rp {int(p['kalman_low']):,} – Rp {int(p['price']):,} (Support Kalman / Demand Zone)*")
            lines.append("")

        # 4. BLOK 🚨 RADAR DEGRADASI & DISTRIBUSI PUCUK (Waspada Jebakan)
        if degraded_alerts:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(f"🚨 [RADAR DEGRADASI & DISTRIBUSI PUCUK · {len(degraded_alerts)} Emiten]")
            lines.append("> Emiten yang terpantau sehat di scan sebelumnya, namun berbalik distribusi/tertekan di pucuk:")
            for d in degraded_alerts:
                lines.append(f"• ⚠️ *{d['ticker']}* : Terpantau {d['first_time']} di Rp {int(d['first_price']):,} [{d['first_status']}] ➔ Turun ke Rp {int(d['price']):,} ({d['drop_pct']:+.1f}% dari Pucuk Rp {int(d['peak']):,} · {d['reason']})")
                lines.append(f"  ↳ 💡 Sinyal: *{d['action']}*")
            lines.append("")

        # 5. BLOK ⚠️ DAFTAR HINDARI / AVOID LIST (RETAIL TRAP & MARKDOWN)
        if avoid_list:
            lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(f"⚠️ [DAFTAR HINDARI / AVOID LIST · {len(avoid_list)} Emiten]")
            lines.append("> Dilarang HAKA: Terdeteksi breakdown struktur VWAP, tekanan jual masif, atau ekor atas tajam.")
            for a in avoid_list[:6]:
                lines.append(f"• *{a['ticker']}* (Rp {int(a['price']):,} | {a['change']:+.2f}% | VWAP Diff {a['diff_vwap']:+.1f}% · {a['reason']})")
            lines.append("")

        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("💡 Catatan Scalping & Swing:")
        lines.append("> Jaga disiplin Stop Loss ketat (1-2 tick di bawah VWAP). Amankan profit secara bertahap (trailing stop) saat target TP tercapai.")

        return "\n".join(lines)

    @classmethod
    async def copy_stock_to_clipboard(cls, target: str) -> Tuple[bool, str]:
        """
        Shortcut copy: mencari saham berdasarkan ticker atau nomor urut,
        lalu menyalin teks kartu ke clipboard macOS via pbcopy.
        """
        global LAST_VALUE_SCAN_RESULTS, LAST_VALUE_SCAN_LIST
        selected_card = None
        target_clean = target.strip().upper()

        if target_clean.isdigit():
            idx = int(target_clean) - 1
            if 0 <= idx < len(LAST_VALUE_SCAN_LIST):
                selected_card = LAST_VALUE_SCAN_LIST[idx]
        else:
            selected_card = LAST_VALUE_SCAN_RESULTS.get(target_clean)

        # On-demand fallback jika emiten belum ada di cache scan terakhir
        if not selected_card:
            if not target_clean.isdigit() and len(target_clean) == 4 and target_clean.isalpha():
                try:
                    screener_inst = cls()
                    session_info = screener_inst.get_market_session_info()
                    cols = [
                        "name", "description", "close", "change", "relative_volume_10d_calc",
                        "RSI", "VWAP", "Value.Traded", "net_income_ttm", "market_cap_basic",
                        "open", "high", "low", "EMA20", "SMA20",
                    ]
                    p = {
                        "filter": [],
                        "options": {"lang": "en"},
                        "symbols": {"tickers": [f"IDX:{target_clean}"]},
                        "columns": cols,
                        "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                        "range": [0, 1],
                    }
                    async with httpx.AsyncClient(timeout=8.0) as client:
                        res = await client.post("https://scanner.tradingview.com/indonesia/scan", json=p)
                        if res.status_code == 200:
                            d = res.json().get("data", [])
                            if d:
                                row = d[0].get("d", [])
                                cand = {
                                    "ticker": target_clean,
                                    "name": row[1] or target_clean,
                                    "price": float(row[2]),
                                    "change": float(row[3]),
                                    "rel_vol": float(row[4]) if row[4] is not None else 1.0,
                                    "rsi": float(row[5]) if row[5] is not None else 50.0,
                                    "vwap": float(row[6]) if row[6] is not None else float(row[2]),
                                    "value_traded": float(row[7]) if row[7] is not None else 0.0,
                                    "net_income_ttm": float(row[8]) if row[8] is not None else 0.0,
                                    "market_cap": float(row[9]) if row[9] is not None else 0.0,
                                    "open": float(row[10]) if row[10] is not None else float(row[2]),
                                    "high": float(row[11]) if row[11] is not None else float(row[2]),
                                    "low": float(row[12]) if row[12] is not None else float(row[2]),
                                    "ema20": float(row[13]) if row[13] is not None else float(row[2]),
                                    "sma20": float(row[14]) if row[14] is not None else float(row[2]),
                                    "_cat_key": "KENAIKAN_SEHAT",
                                    "_cat_label": "🟢 KENAIKAN SEHAT",
                                }
                                selected_card = await screener_inst.analyze_candidate(cand, session_info)
                                if selected_card:
                                    LAST_VALUE_SCAN_RESULTS[target_clean] = selected_card
                except Exception as e:
                    log.debug(f"On-demand card generation failed: {e}")

        if not selected_card:
            if not LAST_VALUE_SCAN_LIST:
                return False, "Belum ada riwayat hasil scan /fast. Silakan jalankan /fast terlebih dahulu."
            available = ", ".join([r["ticker"] for r in LAST_VALUE_SCAN_LIST])
            return False, f"Saham '{target}' tidak ditemukan di hasil scan terakhir. Pilihan tersedia: {available}"

        screener = cls()
        card_text = screener.format_single_card(selected_card, index=1)

        copied_to_pbcopy = False
        try:
            process = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE, close_fds=True)
            process.communicate(card_text.encode("utf-8"))
            copied_to_pbcopy = True
        except Exception:
            pass

        clip_note = (
            f"✅ Analisis {selected_card['ticker']} berhasil disalin ke Clipboard Mac! (Tinggal Cmd+V di WhatsApp/Telegram)"
            if copied_to_pbcopy
            else "📋 Format Teks Siap Disalin:"
        )

        return True, f"{clip_note}\n\n{card_text}"
