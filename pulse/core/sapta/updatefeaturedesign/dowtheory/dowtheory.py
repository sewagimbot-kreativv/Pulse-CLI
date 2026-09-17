"""
Dow Theory Market Phase Screener - FIOS Engine (Framework Architecture v3 - Dual Layer & Audit Trail)

Menggabungkan SAPTA Engine (VSA, Volatility, Smart Money) 
dengan Stock Screener (Technical, Momentum, Fallback Cascade) 
untuk memetakan saham ke dalam fase Dow Theory secara presisi.

Fitur Arsitektur v3:
1. Dual-Layer Contract: run() -> dict (API/Agent) & render() -> str (Console/UI Presenter)
2. Audit-Trail Per Angka: Melacak provenansi provider data (Stockbit/TradingView/YFinance), timestamp, & snapshot input
3. Concurrent Scanning: Pemrosesan paralel berbasis asyncio.Semaphore untuk kecepatan loading maksimal
4. Skill & Workflow Separation: Primitif evaluasi fase & trading plan terpisah secara modular
"""

import asyncio
from datetime import datetime, timezone, timedelta
from enum import Enum
from dataclasses import dataclass
from typing import List, Optional, Tuple, Dict, Any

from pulse.core.sapta.models import SaptaResult, SaptaStatus
from pulse.core.sapta import SaptaEngine
from pulse.core.screener import StockScreener, ScreenResult, StockUniverse
from pulse.core.data.stockbit import StockbitClient
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# Waktu lokal Indonesia (WIB = UTC+7)
WIB = timezone(timedelta(hours=7))



class DowPhase(str, Enum):
    ACCUMULATION = "1. Accumulation"
    PRE_MARKUP = "2. Pre-Markup (Compression)"
    # Kondisi konflik: SAPTA masih bilang Pre-Markup/Siap, tapi price action
    # screener sudah penuhi syarat Markup. (§5 Framework v2)
    EARLY_MARKUP = "2.5 Early Markup (Butuh Konfirmasi)"
    MARKUP = "3. Markup (Trend)"
    DISTRIBUTION = "4. Distribution (Warning)"
    # Fase 5: Panic / Markdown (§8 Framework v2) — dicek paling awal di _evaluate_phase
    PANIC_MARKDOWN = "5. Panic / Markdown (Falling Knife)"
    UNKNOWN = "N/A"


class DataCompleteness(str, Enum):
    """Tier kelengkapan data per ticker (§10 Framework v2)."""
    FULL = "FULL"                      # Broker EOD + teknikal terverifikasi
    TECHNICAL_ONLY = "TECHNICAL_ONLY"  # Data broker kosong/fallback OHLCV
    STALE_BROKER = "STALE_BROKER"      # Data broker > 3 hari


@dataclass
class MarketPhaseResult:
    ticker: str
    phase: DowPhase
    price: float
    risk_level: str
    message: str
    sapta_score: float
    volume_ratio: float
    rsi: Optional[float]
    sma_20: Optional[float] = None
    sma_50: Optional[float] = None
    reason_facts: Optional[str] = None
    data_completeness: DataCompleteness = DataCompleteness.TECHNICAL_ONLY
    liquidity_tier: str = "[Mid-Cap]"
    breakout_level: Optional[float] = None
    support_level: Optional[float] = None


@dataclass
class TradingPlan:
    """
    Trading plan heuristik berdasarkan fase + level SMA/Resistance.
    """
    ticker: str
    phase: DowPhase
    action: str                 # "Watchlist", "Buy on Breakout", "Confirm First", "Trend Follow", "Reduce/Avoid", "Do Not Catch Falling Knife"
    entry_zone: Tuple[float, float]
    stop_loss: float
    target_1: float
    target_2: float
    risk_reward: float
    plan_note: str


# ============================================================================
# PRIMITIF SKILL FUNCTIONS (Terisolasi & Testable)
# ============================================================================

def fmt_pct_from_sma(price: float, sma: Optional[float]) -> str:
    """Format persentase jarak harga dari SMA."""
    if not sma or sma <= 0:
        return "N/A"
    delta = (price / sma - 1) * 100
    sign = "+" if delta >= 0 else ""
    return f"{sign}{delta:.1f}%"


def determine_liquidity_tier(market_cap: Optional[float], price: float, volume: float) -> str:
    """Kategorisasi tier likuiditas dinamis (§9 Framework v2)."""
    mcap = market_cap or (price * volume * 100)
    if mcap >= 15e12:
        return "[Big-Cap]"
    elif mcap >= 2e12:
        return "[Mid-Cap]"
    return "[Small-Cap]"


def evaluate_dow_phase(
    sapta_res: SaptaResult, 
    screen_res: ScreenResult, 
    penalty_threshold: float = 1.0
) -> Tuple[DowPhase, str, str]:
    """
    Menyeleksi & mengevaluasi data dari SAPTA dan Screener ke dalam fase Dow Theory
    berdasarkan Urutan Evaluasi Priority Cascade (Framework v2 §2).
    """
    # Ekstrak indikator dari SAPTA
    has_absorption = bool(sapta_res.absorption and sapta_res.absorption.get("status", False))
    has_compression = bool(sapta_res.compression and sapta_res.compression.get("status", False))
    has_squeeze = bool(sapta_res.bb_squeeze and sapta_res.bb_squeeze.get("status", False))
    
    anti_dist = sapta_res.anti_distribution
    is_anti_dist_pass = bool(anti_dist and anti_dist.get("status", False))

    has_false_breakout = (
        sapta_res.penalty_score > penalty_threshold
        or bool(anti_dist and "false_breakout" in sapta_res.features)
    )

    # Ekstrak indikator dari Screener
    rsi = screen_res.rsi_14 or 50.0
    price = screen_res.price
    sma20 = screen_res.sma_20 or price
    sma50 = screen_res.sma_50 or price
    macd_bullish = (screen_res.macd or 0) > (screen_res.macd_signal or 0)
    vol_ratio = screen_res.volume_ratio

    # Rolling resistance & support proxy (§4 Framework v2)
    resistance_lvl = screen_res.resistance or (price * 1.03)
    support_lvl = screen_res.support or (price * 0.95)
    near_resistance = (resistance_lvl * 0.975 <= price <= resistance_lvl * 1.015)

    # 1. PANIC_MARKDOWN (Dicek Paling Awal — §8)
    is_breakdown = price < support_lvl or (price < sma20 and price < sma50)
    if (
        (is_breakdown and rsi < 30)
        or (vol_ratio > 1.8 and price < (sma20 * 0.92) and rsi < 38)
        or (rsi < 25 and is_breakdown)
    ):
        return (
            DowPhase.PANIC_MARKDOWN,
            "Extreme",
            "Sedang crash/capitulation. Jangan tangkap pisau jatuh — tunggu tanda stabilisasi sebelum masuk watchlist Accumulation."
        )

    # 2. DISTRIBUTION (Cek Risiko / Topping — §7)
    is_extended = price > (sma20 * 1.15)
    if has_false_breakout or (is_extended and rsi > 70 and vol_ratio > 1.0):
        return (
            DowPhase.DISTRIBUTION, 
            "High", 
            "Sudah jalan terlalu jauh. Tanda distribusi mulai terlihat. Rawan False Breakout."
        )

    # 3. EARLY_MARKUP vs 4. PRE-MARKUP (§4 & §5)
    sapta_says_pre_markup = sapta_res.status in [SaptaStatus.PRE_MARKUP, SaptaStatus.SIAP] or (
        has_compression and has_squeeze
    )
    screener_says_markup = (price > sma20 > sma50) and macd_bullish and (vol_ratio > 1.2) and (rsi < 70)

    if sapta_says_pre_markup and screener_says_markup:
        return (
            DowPhase.EARLY_MARKUP,
            "Medium",
            "Sinyal belum sepakat — struktur mirip Markup tapi SAPTA belum konfirmasi. Entry ukuran kecil dulu."
        )

    if sapta_says_pre_markup and (near_resistance or has_squeeze):
        return (
            DowPhase.PRE_MARKUP, 
            "Low", 
            "Pegas tertekan maksimal. Kopinya sedang naik kelas dan siap breakout. Low Risk."
        )

    # 5. MARKUP PHASE (§6)
    if screener_says_markup:
        return (
            DowPhase.MARKUP, 
            "Medium", 
            "Tren terkonfirmasi dengan volume solid. Momentum masih sehat."
        )

    # 6. ACCUMULATION PHASE (§3)
    if has_absorption and is_anti_dist_pass and vol_ratio < 1.0 and rsi < 60:
        return (
            DowPhase.ACCUMULATION, 
            "Low", 
            "Terdeteksi akumulasi senyap. Smart money sedang bekerja, belum waktunya masuk."
        )

    # 7. UNKNOWN / TRANSISI
    return DowPhase.UNKNOWN, "Medium", "Fase sedang transisi atau data tidak konklusif."


def build_fact_reasoning(phase: DowPhase, sapta_res: SaptaResult, screen_res: ScreenResult) -> str:
    """Menyusun 2-3 kalimat alasan berbasis fakta/angka aktual & broker flow (§3-§8)."""
    rsi = screen_res.rsi_14 or 50
    vol_ratio = screen_res.volume_ratio
    price = screen_res.price
    sma20 = screen_res.sma_20 or price
    pos_vs_sma20 = fmt_pct_from_sma(price, sma20)

    # Ekstrak broker top buyers dan top sellers dari sapta_res features
    features = sapta_res.features or {}
    top_buyers = features.get("top_buyers", [])
    top_sellers = features.get("top_sellers", [])
    
    broker_note = ""
    if top_buyers or top_sellers:
        b_str = ", ".join(top_buyers[:3]) if top_buyers else "N/A"
        s_str = ", ".join(top_sellers[:3]) if top_sellers else "N/A"
        broker_note = f" Broker flow: Top Akumulasi [{b_str}] vs Top Distribusi [{s_str}]."

    if phase == DowPhase.PANIC_MARKDOWN:
        s1 = (f"Harga mengalami breakdown struktural tajam di bawah support dengan RSI {rsi:.0f} "
              f"(oversold ekstrem) dan lonjakan volume jual ({vol_ratio:.1f}x rata-rata).")
        s2 = ("Pola capitulation / panic selling aktif — jangan melawan arus penurunan "
              "sampai volume climax mereda dan base stabilisasi terbentuk.")
    elif phase == DowPhase.ACCUMULATION:
        s1 = (f"Volume masih tipis ({vol_ratio:.1f}x rata-rata) dan RSI {rsi:.0f} "
              f"menandakan belum ada partisipasi ritel, sementara pola serapan (absorption) "
              f"dari smart money terdeteksi di SAPTA.")
        s2 = (f"Harga masih berada {pos_vs_sma20} dari SMA20, konsisten dengan fase penumpukan "
              f"posisi diam-diam sebelum pergerakan besar.")
    elif phase == DowPhase.PRE_MARKUP:
        s1 = (f"Volatilitas mengerucut (Bollinger Band squeeze + compression aktif di SAPTA) "
              f"dan harga berada di dekat zona resistance pivot (Near Resistance terkonfirmasi).")
        s2 = (f"RSI {rsi:.0f} dan volume {vol_ratio:.1f}x rata-rata masih dalam batas sehat — "
              f"ruang gerak ke atas terbuka lebar jika breakout terkonfirmasi.")
    elif phase == DowPhase.EARLY_MARKUP:
        s1 = (f"Price action screener sudah penuhi syarat Markup (di atas SMA20/SMA50, MACD bullish, "
              f"volume {vol_ratio:.1f}x rata-rata), tapi status SAPTA masih menandai fase Pre-Markup/Compression.")
        s2 = ("Dua sumber sinyal belum sepakat — breakout baru saja terjadi dan membutuhkan 1-2 candle "
              "konfirmasi tambahan sebelum full-size entry.")
    elif phase == DowPhase.MARKUP:
        s1 = (f"Harga berada di atas SMA20 dan SMA50 ({pos_vs_sma20} dari SMA20) dengan MACD bullish, "
              f"menunjukkan struktur tren naik yang utuh.")
        s2 = (f"Volume {vol_ratio:.1f}x rata-rata mengonfirmasi partisipasi aktif, dan RSI {rsi:.0f} "
              f"masih di bawah 70 sehingga momentum belum jenuh.")
    elif phase == DowPhase.DISTRIBUTION:
        is_extended = price > (sma20 * 1.15)
        if is_extended and rsi > 70:
            s1 = (f"Harga sudah {pos_vs_sma20} dari SMA20 dan RSI {rsi:.0f} masuk overbought dengan churning, "
                  f"jarak ini secara historis rawan koreksi tajam.")
        else:
            s1 = "Anti-distribution check di SAPTA gagal atau terdeteksi indikasi false breakout."
        s2 = "Risiko entry baru di titik ini tinggi karena rasio downside sudah tidak lagi menarik dibanding potensi upside tersisa."
    else:
        s1 = "Data teknikal dan SAPTA belum menunjukkan pola yang konklusif ke salah satu fase utama."
        s2 = f"RSI {rsi:.0f}, volume {vol_ratio:.1f}x rata-rata — kombinasi ini berada di zona transisi netral."

    return f"{s1} {s2}{broker_note}"


def build_trading_plan_dict(
    ticker: str,
    phase: DowPhase,
    price: float,
    sma20: Optional[float],
    sma50: Optional[float],
    support_level: Optional[float],
    breakout_level: Optional[float]
) -> Dict[str, Any]:
    """Trading plan heuristik terstruktur (Dictionary / JSON contract)."""
    sma20_val = sma20 or price
    sma50_val = sma50 or price
    res_lvl = breakout_level or (price * 1.03)
    sup_lvl = support_level or (price * 0.95)

    if phase == DowPhase.PANIC_MARKDOWN:
        entry_zone = (0.0, 0.0)
        stop = round(price * 0.90, 2)
        target_1 = price
        target_2 = price
        action = "Do Not Catch Falling Knife"
        note = ("Sedang crash/capitulation. Jangan tangkap pisau jatuh. "
                "Tunggu volume climax mereda dan RSI naik di atas 35 sebelum mempertimbangkan entry.")
    elif phase == DowPhase.ACCUMULATION:
        entry_zone = (round(price * 0.98, 2), round(sma20_val * 1.02, 2))
        stop = round(min(price, sma50_val) * 0.93, 2)
        target_1 = round(sma20_val * 1.10, 2)
        target_2 = round(sma20_val * 1.20, 2)
        action = "Watchlist"
        note = ("Belum entry — pantau sampai muncul breakout volume di atas rata-rata "
                "sebagai konfirmasi transisi ke Pre-Markup.")
    elif phase == DowPhase.PRE_MARKUP:
        entry_zone = (round(price, 2), round(res_lvl * 1.02, 2))
        stop = round(sup_lvl * 0.98, 2)
        target_1 = round(price * 1.08, 2)
        target_2 = round(price * 1.15, 2)
        action = "Buy on Breakout"
        note = ("Entry hanya jika harga breakout dari zona squeeze dengan volume konfirmasi. "
                "Batalkan rencana jika breakout gagal (false breakout).")
    elif phase == DowPhase.EARLY_MARKUP:
        entry_zone = (round(price * 0.995, 2), round(price * 1.015, 2))
        stop = round(price * 0.96, 2)
        risk_per_share = price - stop
        target_1 = round(price + risk_per_share * 1.2, 2)
        target_2 = round(price + risk_per_share * 2.0, 2)
        action = "Confirm First (Partial Size)"
        note = ("Sinyal SAPTA dan screener belum sepakat — entry ukuran kecil dulu, "
                "tambah posisi hanya setelah candle berikutnya konfirmasi penutupan solid.")
    elif phase == DowPhase.MARKUP:
        entry_zone = (round(sma20_val, 2), round(price, 2))
        stop = round(sma20_val * 0.98, 2)
        risk_per_share = max(price - stop, 1.0)
        target_1 = round(price + risk_per_share * 1.5, 2)
        target_2 = round(price + risk_per_share * 3.0, 2)
        action = "Trend Follow"
        note = ("Ikuti tren dengan trailing stop di SMA20. Kurangi posisi jika RSI mendekati 70.")
    else:  # DISTRIBUTION & UNKNOWN
        entry_zone = (0.0, 0.0)
        stop = round(price * 0.97, 2)
        target_1 = price
        target_2 = price
        action = "Reduce/Avoid"
        note = ("Bukan area entry baru. Pertimbangkan take profit — risk/reward sudah tidak menarik.")

    risk = max(price - stop, 0.0001)
    reward = max(target_1 - price, 0.0)
    risk_reward = round(reward / risk, 2) if action not in ["Reduce/Avoid", "Do Not Catch Falling Knife"] else 0.0

    return {
        "ticker": ticker,
        "phase": phase.value if isinstance(phase, DowPhase) else str(phase),
        "action": action,
        "entry_zone": list(entry_zone),
        "stop_loss": stop,
        "target_1": target_1,
        "target_2": target_2,
        "risk_reward": risk_reward,
        "plan_note": note,
    }


def build_audit_trail_dict(
    ticker: str, 
    screen_res: ScreenResult, 
    sapta_res: SaptaResult, 
    completeness: DataCompleteness
) -> Dict[str, Any]:
    """
    Menyusun audit trail per indikator untuk transparansi provenansi data.
    """
    now_str = datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")
    price = screen_res.price
    sma20 = screen_res.sma_20 or price

    provider_source = "Stockbit API (Bearer Token)" if completeness == DataCompleteness.FULL else "TradingView/YFinance Fallback"

    features = sapta_res.features or {}
    top_buyers = features.get("top_buyers", [])
    top_sellers = features.get("top_sellers", [])

    return {
        "ticker": ticker,
        "provider_tier": completeness.value,
        "primary_provider": provider_source,
        "timestamp": now_str,
        "indicators": {
            "price": {
                "val": price,
                "provider": provider_source,
            },
            "rsi_14": {
                "val": screen_res.rsi_14,
                "status": screen_res.rsi_status,
            },
            "volume_ratio": {
                "val": round(screen_res.volume_ratio, 2),
                "current_vol": screen_res.volume,
                "avg_vol": screen_res.avg_volume,
            },
            "sma_20_dist": {
                "pct": fmt_pct_from_sma(price, sma20),
                "sma20_val": sma20,
            },
            "sapta_score": {
                "final_score": sapta_res.final_score,
                "status": sapta_res.status.value if hasattr(sapta_res.status, 'value') else str(sapta_res.status),
                "penalty_score": sapta_res.penalty_score,
                "anti_distribution_pass": bool(sapta_res.anti_distribution and sapta_res.anti_distribution.get("status", False))
            },
            "broker_flow": {
                "available": features.get("broker_flow_available", False),
                "top_buyers": top_buyers,
                "top_sellers": top_sellers,
                "smart_money_net": features.get("smart_money_net"),
                "retail_net": features.get("retail_net"),
            }
        }
    }


# ============================================================================
# DOW THEORY WORKFLOW ENGINE (Dual-Layer Contract & Concurrent Scanner)
# ============================================================================

class DowTheoryScreener:
    """
    Screener berbasis Dow Theory yang mendeteksi siklus pasar
    dengan menggabungkan kapabilitas pulse engine (Framework v3).
    """

    PENALTY_SCORE_THRESHOLD: float = 1.0

    def __init__(self):
        self.sapta = SaptaEngine(auto_load_model=True)
        self.screener = StockScreener(universe_type=StockUniverse.POPULAR)

    async def _analyze_single_ticker(
        self, 
        ticker: str, 
        sb_authenticated: bool,
        semaphore: asyncio.Semaphore
    ) -> Optional[Dict[str, Any]]:
        """Worker internal untuk menganalisis 1 ticker dengan semaphore concurrency."""
        async with semaphore:
            try:
                sapta_task = self.sapta.analyze(ticker)
                screener_task = self.screener._fetch_stock_data(ticker)
                
                sapta_res, screen_res = await asyncio.gather(sapta_task, screener_task)
                
                if not sapta_res or not screen_res:
                    return None
                    
                phase, risk, msg = evaluate_dow_phase(sapta_res, screen_res, self.PENALTY_SCORE_THRESHOLD)
                
                if phase == DowPhase.UNKNOWN:
                    return None

                completeness = DataCompleteness.FULL if sb_authenticated else DataCompleteness.TECHNICAL_ONLY

                if completeness == DataCompleteness.TECHNICAL_ONLY:
                    final_msg = f"{msg} (belum ada konfirmasi broker/asing — sinyal murni teknikal)"
                else:
                    final_msg = msg

                liq_tier = determine_liquidity_tier(screen_res.market_cap, screen_res.price, screen_res.volume)
                breakout_lvl = screen_res.resistance or (screen_res.price * 1.03)
                support_lvl = screen_res.support or (screen_res.price * 0.95)
                reason_facts = build_fact_reasoning(phase, sapta_res, screen_res)

                t_plan_dict = build_trading_plan_dict(
                    ticker=ticker,
                    phase=phase,
                    price=screen_res.price,
                    sma20=screen_res.sma_20,
                    sma50=screen_res.sma_50,
                    support_level=support_lvl,
                    breakout_level=breakout_lvl,
                )

                audit_dict = build_audit_trail_dict(
                    ticker=ticker,
                    screen_res=screen_res,
                    sapta_res=sapta_res,
                    completeness=completeness,
                )

                return {
                    "ticker": ticker,
                    "phase": phase,
                    "price": screen_res.price,
                    "risk_level": risk,
                    "message": final_msg,
                    "sapta_score": sapta_res.final_score,
                    "volume_ratio": screen_res.volume_ratio,
                    "rsi": screen_res.rsi_14,
                    "sma_20": screen_res.sma_20,
                    "sma_50": screen_res.sma_50,
                    "reason_facts": reason_facts,
                    "data_completeness": completeness,
                    "liquidity_tier": liq_tier,
                    "breakout_level": breakout_lvl,
                    "support_level": support_lvl,
                    "trading_plan": t_plan_dict,
                    "audit_trail": audit_dict,
                    "_sapta_res": sapta_res,
                    "_screen_res": screen_res,
                }
            except Exception as e:
                log.debug(f"Error memproses {ticker}: {e}")
                return None

    async def run(
        self,
        limit: int = 50,
        phase_filter: Optional[DowPhase] = None,
        max_concurrency: int = 5,
        include_audit: bool = True
    ) -> Dict[str, Any]:
        """
        Layer Data: Menjalankan scan paralel berbasis asyncio.gather & semaphore.
        Mengembalikan Dict terstruktur (JSON contract) untuk API, agent, atau UI.
        """
        tickers_to_scan = self.screener.universe[:limit]
        log.info(f"Memulai Dow Theory scan paralel (v3) untuk {len(tickers_to_scan)} saham (concurrency={max_concurrency})...")

        # Cek autentikasi Stockbit 1x sebelum loop
        try:
            sb = StockbitClient()
            sb_authenticated = sb.is_authenticated
        except Exception:
            sb_authenticated = False

        semaphore = asyncio.Semaphore(max_concurrency)
        tasks = [
            self._analyze_single_ticker(ticker, sb_authenticated, semaphore)
            for ticker in tickers_to_scan
        ]

        raw_results = await asyncio.gather(*tasks)

        # Filter None & fasa filter
        results = [r for r in raw_results if r is not None]

        if phase_filter is not None:
            results = [r for r in results if r["phase"] == phase_filter]

        # Urutkan berdasarkan hierarki fase dan skor SAPTA
        results.sort(key=lambda x: (x["phase"].value if isinstance(x["phase"], DowPhase) else str(x["phase"]), -x["sapta_score"]))

        # Susun ringkasan statistik
        phase_counts = {}
        processed_results = []

        for item in results:
            p_val = item["phase"].value if isinstance(item["phase"], DowPhase) else str(item["phase"])
            phase_counts[p_val] = phase_counts.get(p_val, 0) + 1
            
            clean_item = dict(item)
            # Standardisasi Enum ke string untuk serialisasi JSON
            clean_item["phase"] = p_val
            clean_item["data_completeness"] = item["data_completeness"].value if isinstance(item["data_completeness"], DataCompleteness) else str(item["data_completeness"])
            
            # Hapus objek internal acuan
            clean_item.pop("_sapta_res", None)
            clean_item.pop("_screen_res", None)

            if not include_audit:
                clean_item.pop("audit_trail", None)

            processed_results.append(clean_item)

        return {
            "summary": {
                "scanned_count": len(tickers_to_scan),
                "matched_count": len(processed_results),
                "timestamp": datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB"),
                "phase_breakdown": phase_counts,
            },
            "results": processed_results
        }

    def render(self, data: Dict[str, Any], format_type: str = "text") -> str:
        """
        Layer Presenter: Mengonversi data dict hasil run() menjadi laporan siap cetak
        (Format konsol teks rapi, Markdown, atau JSON).
        """
        results = data.get("results", [])
        summary = data.get("summary", {})

        if format_type == "json":
            import json
            return json.dumps(data, indent=2, ensure_ascii=False)

        if format_type == "markdown":
            lines = [
                "# 📊 FIOS Dow Theory Market Phase Report (v3)",
                f"*Discan pada: {summary.get('timestamp', 'N/A')} | Total Matched: {summary.get('matched_count', 0)} / {summary.get('scanned_count', 0)} saham*",
                "",
                "| Ticker | Phase | Harga | Liquidity | Risk | SAPTA Score | Vol Ratio | RSI | Provenansi Data |",
                "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |"
            ]
            for res in results:
                rsi_str = f"{res['rsi']:.1f}" if res.get('rsi') else "N/A"
                lines.append(
                    f"| **{res['ticker']}** | {res['phase']} | Rp {res['price']:,.0f} | {res['liquidity_tier']} | {res['risk_level']} | {res['sapta_score']:.0f} | {res['volume_ratio']:.1f}x | {rsi_str} | `{res['data_completeness']}` |"
                )
            return "\n".join(lines)

        # Default: Format konsol Teks
        output_lines = []
        output_lines.append("\n" + "="*90)
        output_lines.append(" FIOS DOW THEORY MARKET PHASE REPORT (Architecture v3 Dual-Layer) ")
        output_lines.append(f" Timestamp: {summary.get('timestamp', 'N/A')} | Matched: {summary.get('matched_count', 0)}/{summary.get('scanned_count', 0)}")
        output_lines.append("="*90)

        if not results:
            output_lines.append("Tidak ada saham yang memenuhi kriteria fase saat ini.")
            return "\n".join(output_lines)

        current_phase = None
        for res in results:
            if res['phase'] != current_phase:
                output_lines.append(f"\n[{res['phase'].upper()}]")
                output_lines.append("-" * 90)
                current_phase = res['phase']
                
            rsi_str = f"{res['rsi']:.1f}" if res.get('rsi') else "N/A"
            comp_badge = f"[{res['data_completeness']}]"
            
            output_lines.append(
                f"• {res['ticker']:<6} | Rp {res['price']:>7,.0f} | {res['liquidity_tier']:<11} | Risk: {res['risk_level']:<7} | Score: {res['sapta_score']:>3.0f} | Vol: {res['volume_ratio']:>4.1f}x | RSI: {rsi_str} | {comp_badge}"
            )
            output_lines.append(f"  FIOS Note: {res['message']}")
            
            # Jika ada audit trail & include, cetak info provenansi data
            audit = res.get("audit_trail")
            if audit and "primary_provider" in audit:
                output_lines.append(f"  Audit Provenance: {audit['primary_provider']}")
            output_lines.append("")

        return "\n".join(output_lines)

    async def scan_market(
        self,
        limit: int = 50,
        phase_filter: Optional[DowPhase] = None,
        max_concurrency: int = 5
    ) -> List[MarketPhaseResult]:
        """
        Adapter Backward-Compatibility:
        Memanggil run() lalu mengonversi kembali ke List[MarketPhaseResult].
        """
        run_output = await self.run(limit=limit, phase_filter=phase_filter, max_concurrency=max_concurrency, include_audit=True)
        results_list = []

        for item in run_output.get("results", []):
            # Parse string kembali ke DowPhase / DataCompleteness jika perlu
            phase_enum = DowPhase(item["phase"]) if item["phase"] in [e.value for e in DowPhase] else DowPhase.UNKNOWN
            comp_enum = DataCompleteness(item["data_completeness"]) if item["data_completeness"] in [e.value for e in DataCompleteness] else DataCompleteness.TECHNICAL_ONLY

            results_list.append(
                MarketPhaseResult(
                    ticker=item["ticker"],
                    phase=phase_enum,
                    price=item["price"],
                    risk_level=item["risk_level"],
                    message=item["message"],
                    sapta_score=item["sapta_score"],
                    volume_ratio=item["volume_ratio"],
                    rsi=item["rsi"],
                    sma_20=item["sma_20"],
                    sma_50=item["sma_50"],
                    reason_facts=item["reason_facts"],
                    data_completeness=comp_enum,
                    liquidity_tier=item["liquidity_tier"],
                    breakout_level=item["breakout_level"],
                    support_level=item["support_level"],
                )
            )

        return results_list

    def build_trading_plan(self, result: MarketPhaseResult) -> TradingPlan:
        """
        Trading plan adapter untuk instance MarketPhaseResult (Backward compatibility).
        """
        plan_dict = build_trading_plan_dict(
            ticker=result.ticker,
            phase=result.phase,
            price=result.price,
            sma20=result.sma_20,
            sma50=result.sma_50,
            support_level=result.support_level,
            breakout_level=result.breakout_level,
        )

        return TradingPlan(
            ticker=plan_dict["ticker"],
            phase=result.phase,
            action=plan_dict["action"],
            entry_zone=tuple(plan_dict["entry_zone"]),
            stop_loss=plan_dict["stop_loss"],
            target_1=plan_dict["target_1"],
            target_2=plan_dict["target_2"],
            risk_reward=plan_dict["risk_reward"],
            plan_note=plan_dict["plan_note"],
        )

    def print_report(self, results: List[MarketPhaseResult]):
        """Mencetak laporan berbasis adapter scan_market() (Backward compatibility)."""
        run_data = {
            "summary": {
                "timestamp": datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB"),
                "matched_count": len(results),
                "scanned_count": len(results)
            },
            "results": [
                {
                    "ticker": r.ticker,
                    "phase": r.phase.value if isinstance(r.phase, DowPhase) else str(r.phase),
                    "price": r.price,
                    "liquidity_tier": r.liquidity_tier,
                    "risk_level": r.risk_level,
                    "sapta_score": r.sapta_score,
                    "volume_ratio": r.volume_ratio,
                    "rsi": r.rsi,
                    "data_completeness": r.data_completeness.value if isinstance(r.data_completeness, DataCompleteness) else str(r.data_completeness),
                    "message": r.message,
                }
                for r in results
            ]
        }
        print(self.render(run_data, format_type="text"))


if __name__ == "__main__":
    async def main():
        dow_screener = DowTheoryScreener()

        # 1. Menguji Layer Data Dual Contract (run) dengan Concurrency = 5
        print("\n--- [TESTING DUAL-LAYER CONTRACT: run()] ---")
        scan_data = await dow_screener.run(limit=10, max_concurrency=5, include_audit=True)
        
        # 2. Menguji Layer Presenter (render)
        print("\n--- [TESTING PRESENTER LAYER: render(format='text')] ---")
        rendered_text = dow_screener.render(scan_data, format_type="text")
        print(rendered_text)

        if scan_data.get("results"):
            top = scan_data["results"][0]
            print(f"\n[AUDIT TRAIL SAMPLE] {top['ticker']}:")
            import json
            print(json.dumps(top.get("audit_trail", {}), indent=2))

            print(f"\n[TRADING PLAN SAMPLE] {top['ticker']}:")
            print(json.dumps(top.get("trading_plan", {}), indent=2))

    asyncio.run(main())