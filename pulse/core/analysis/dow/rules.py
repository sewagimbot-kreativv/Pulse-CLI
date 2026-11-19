"""Price Action Market Structure (PAMS) calculation and 4-Phase Dow Classification Rules."""

from typing import Any, Optional
import pandas as pd
from pulse.core.analysis.dow.models import DowPhase, PhaseGrade
from pulse.utils.logger import get_logger

log = get_logger(__name__)


def calculate_pams(
    df: Optional[pd.DataFrame], price: float, sma20: float, sma50: float
) -> dict[str, Any]:
    """Calculate Price Action Market Structure (PAMS) from OHLCV with Kalman Filter integration."""
    pams = {
        "is_uptrend_structure": False,
        "is_downtrend_structure": False,
        "is_base_consolidation": False,
        "is_breakout": False,
        "is_breakdown": False,
        "pos_in_20d_range": 0.5,
        "range_20d_pct": 10.0,
        "vol_ratio_5d": 1.0,
        "breakout_level": price * 1.03,
        "support_level": price * 0.97,
        "kalman_estimate": price,
        "kalman_velocity": 0.0,
        "kalman_lower_band": price * 0.98,
        "kalman_upper_band": price * 1.02,
        "kalman_in_corridor": True,
    }

    if df is None or df.empty or len(df) < 20:
        pams["is_uptrend_structure"] = price >= sma20 >= sma50
        pams["is_downtrend_structure"] = price < sma20 <= sma50
        return pams

    try:
        # Kalman Filter Equilibrium & Dynamic Corridor Integration
        from pulse.core.analysis.kalman import calculate_kalman_corridor
        if "close" in df.columns:
            k_res = calculate_kalman_corridor(df["close"].values)
            pams["kalman_estimate"] = k_res["estimate"]
            pams["kalman_velocity"] = k_res["velocity"]
            pams["kalman_lower_band"] = k_res["lower_band"]
            pams["kalman_upper_band"] = k_res["upper_band"]
            pams["kalman_in_corridor"] = k_res["in_corridor"]

        highs = df["high"]
        lows = df["low"]
        volumes = df["volume"]

        h20 = float(highs.tail(20).max())
        l20 = float(lows.tail(20).min())
        range_span = h20 - l20
        pams["range_20d_pct"] = (range_span / l20 * 100) if l20 > 0 else 10.0
        pams["pos_in_20d_range"] = ((price - l20) / range_span) if range_span > 0 else 0.5
        pams["breakout_level"] = max(h20, pams["kalman_upper_band"])
        pams["support_level"] = min(l20, pams["kalman_lower_band"])

        # Volume ratio 5d vs 20d & Volume Hari Ini
        v5 = float(volumes.tail(5).mean())
        v20 = float(volumes.tail(20).mean())
        pams["vol_ratio_5d"] = (v5 / v20) if v20 > 0 else 1.0

        vol_today = float(volumes.iloc[-1])
        rel_vol_today = (vol_today / v20) if v20 > 0 else 1.0
        pams["rel_vol_today"] = rel_vol_today

        # Candlestick Micro-Structure Analisis (Hari Terkini)
        c_open = float(df["open"].iloc[-1]) if "open" in df.columns else price
        c_high = float(highs.iloc[-1])
        c_low = float(lows.iloc[-1])
        c_close = float(df["close"].iloc[-1]) if "close" in df.columns else price
        c_range = max(1.0, c_high - c_low)

        lower_wick = max(0.0, min(c_open, c_close) - c_low)
        upper_wick = max(0.0, c_high - max(c_open, c_close))
        lower_wick_ratio = lower_wick / c_range
        upper_wick_ratio = upper_wick / c_range

        # Indikator Posisi Penutupan (CLV & Close near Low)
        is_close_near_low = ((c_close - c_low) / c_range) <= 0.30
        is_red_candle = c_close < c_open

        # Heavy Dump: Candle merah bervolume tinggi yang tutup di dekat low (contoh kasus BBCA 9-10 Sep)
        is_heavy_dump = is_red_candle and (rel_vol_today >= 1.25) and is_close_near_low

        # Rejection / Absorpsi: Pembeli menampung di area bawah (Lower wick >= 25%)
        has_rejection_wick = lower_wick_ratio >= 0.25

        # Konfirmasi Pullback: Sah jika ada pantulan/rejection atau candle hijau dengan volume kering
        is_pullback_confirmed = has_rejection_wick or (not is_red_candle and rel_vol_today <= 0.90)

        pams["lower_wick_ratio"] = lower_wick_ratio
        pams["upper_wick_ratio"] = upper_wick_ratio
        pams["is_close_near_low"] = is_close_near_low
        pams["is_red_candle"] = is_red_candle
        pams["is_heavy_dump"] = is_heavy_dump
        pams["has_rejection_wick"] = has_rejection_wick
        pams["is_pullback_confirmed"] = is_pullback_confirmed

        # Higher Highs & Higher Lows check (Uptrend Structure with Kalman confirmation)
        h_recent = float(highs.tail(10).max())
        h_prev = float(highs.iloc[-20:-10].max()) if len(df) >= 20 else h_recent
        l_recent = float(lows.tail(10).min())
        l_prev = float(lows.iloc[-20:-10].min()) if len(df) >= 20 else l_recent

        is_higher_hl = (h_recent >= h_prev and l_recent >= l_prev)
        kalman_healthy = (price >= pams["kalman_lower_band"] and pams["kalman_velocity"] >= -0.01)

        if (is_higher_hl and price >= sma20) or (kalman_healthy and price >= sma50 and is_higher_hl):
            pams["is_uptrend_structure"] = True
        elif h_recent <= h_prev and l_recent <= l_prev and (price < sma20 and price < pams["kalman_estimate"]):
            pams["is_downtrend_structure"] = True

        # Base Consolidation (Tight range < 10% near SMA20/50 or inside Kalman corridor)
        if pams["range_20d_pct"] <= 10.0 and abs((price - sma20) / sma20) <= 0.04:
            pams["is_base_consolidation"] = True

        # Breakout / Breakdown (Validated with Kalman Bounds)
        if (price >= h20 * 0.99 and pams["vol_ratio_5d"] >= 1.15) or (price >= pams["kalman_upper_band"] and pams["vol_ratio_5d"] >= 1.25):
            pams["is_breakout"] = True
        elif price <= l20 * 1.01 and price < pams["kalman_lower_band"]:
            pams["is_breakdown"] = True

    except Exception as e:
        log.debug(f"PAMS calc error: {e}")

    return pams


# Big Banks and Global Proxies with verified deep liquidity
GLOBAL_PROXIES = {
    "BBCA", "BBRI", "BMRI", "BBNI", "TLKM", "ASII", "AMMN", "ADRO", "PTBA", "TINS", "ANTM", "ICBP", "INDF"
}


def classify_dow_phase_strict(
    price: float,
    sma20: float,
    sma50: float,
    pams: dict[str, Any],
    cmf: float,
    rsi: float,
    macd_bullish: bool,
    trend: str,
    has_broker: bool,
    streak: int,
    sm_net: float,
    retail_net: float,
    foreign_net: float,
    acc_days: int,
    dist_days: int,
    total_days: int,
    cr3: float,
    bandar_avg: float,
    flow_score: int,
    markup_score: int,
    cap_category: str = "[Mid-Cap]",
    ticker: str = "",
    avg_turnover_20d: float = 0.0,
    local_inst_net: float = 0.0,
) -> tuple[DowPhase, PhaseGrade, int, list[str]]:
    """
    Hierarki Klasifikasi Terpadu Dow Theory & Bandarmology (Institutional Pragmatic Grade):
    1. KOMPARASI ARUS DANA RELATIF TERHADAP ADT (Average Daily Turnover):
       - Big Bank & Global Proxies: Wajib >= 8% ADT untuk mendominasi.
       - Mid/Small-Cap & Domestik: Pragmatis >= 4.5% ADT Foreign ATAU >= 5.0% Total Institutional Net (Foreign + Local Inst).
    2. TOLERANSI HORIZON AKUMULASI:
       - Memperhitungkan rasio hari akumulasi (acc_days / total_days >= 60%) tanpa terkecoh jeda 1-2 hari.
    3. VALIDASI STRUKTUR HARGA & BATAS FASE 1 VS FASE 2:
       - Saham di bawah SMA 20 (price < sma20 * 0.995) TIDAK BOLEH masuk Fase 2 Markup (dipertahankan di Fase 1).
       - Saham di atas SMA 20 tetapi masih di dalam base konsolidasi (< 70% range 20D) = Fase 1 (Markup Ready).
       - Saham di atas SMA 20 dengan Breakout H20, Uptrend mapan, atau Lift-off di atas modal bandar = Fase 2 (Markup).
    """
    insights = []

    clean_ticker = ticker.upper().strip()
    is_big_cap = cap_category == "[Big-Cap]"
    is_small_mid = cap_category in ("[Small-Cap]", "[Mid-Cap]")
    is_global_proxy = (clean_ticker in GLOBAL_PROXIES) or (is_big_cap and avg_turnover_20d >= 100e9)

    # Perhitungan ADT (Average Daily Turnover IDR)
    adt_val = avg_turnover_20d if avg_turnover_20d > 0 else max(price * 1_000_000, 1e9)
    fn_ratio = foreign_net / adt_val
    fn_abs_ratio = abs(foreign_net) / adt_val

    # Total Institutional Net (Asing + Institusi Lokal)
    total_inst_net = foreign_net + local_inst_net
    total_inst_ratio = total_inst_net / adt_val

    # Toleransi Hari Akumulasi / Distribusi Kumulatif
    effective_total_days = max(total_days, 1)
    acc_ratio = acc_days / effective_total_days
    dist_ratio = dist_days / effective_total_days

    # Syarat streak akumulasi sesuai ukuran emiten
    required_streak = 5 if is_big_cap else (2 if cap_category == "[Small-Cap]" else 3)
    required_acc_days = 6 if is_big_cap else (3 if cap_category == "[Small-Cap]" else 5)

    is_above_bandar = (bandar_avg > 0 and price >= bandar_avg * 0.985)
    price_diff_bandar = ((price - bandar_avg) / bandar_avg * 100.0) if bandar_avg > 0 else 0.0
    is_highly_concentrated = (cr3 >= 65.0)

    # Toleransi Konsistensi Aliran Dana
    has_consistent_acc = (
        streak >= required_streak
        or (acc_days >= required_acc_days and dist_days <= 3)
        or (acc_ratio >= 0.60 and (foreign_net > 0 or sm_net > 0 or total_inst_net > 0))
    )
    has_consistent_dist = (
        streak <= -required_streak
        or (dist_days >= 7 and acc_days <= 3)
        or (dist_ratio >= 0.60 and (foreign_net < 0 or sm_net < 0 or total_inst_net < 0))
    )

    # ─── LANGKAH 1: KOMPARASI FLOW VS RETAIL & NOTASI PERHATIAN KHUSUS ───
    if has_broker and (foreign_net != 0 or retail_net != 0):
        fn_abs = abs(foreign_net)
        rt_abs = abs(retail_net)

        # Ambang batas signifikansi disesuaikan dengan ADT
        min_dominance_ratio = 0.08 if is_global_proxy else 0.045
        min_threshold_nominal = 2e9 if is_big_cap else 1e9
        is_foreign_significant = (fn_abs_ratio >= min_dominance_ratio) or (fn_abs >= min_threshold_nominal)

        if fn_abs > rt_abs and is_foreign_significant:
            pct_adt_str = f" ({fn_abs_ratio*100:.1f}% ADT)"
            if foreign_net > 0:
                insights.append(
                    f"🔥 PERHATIAN KHUSUS: Big Fund Asing Net Buy (Rp {foreign_net/1e9:.1f}B{pct_adt_str}) MENDOMINASI & melampaui Retail (Rp {retail_net/1e9:.1f}B) — dorongan akumulasi institusi asing kuat!"
                )
            else:
                insights.append(
                    f"🚨 PERHATIAN KHUSUS: Big Fund Asing Net Sell (Rp {fn_abs/1e9:.1f}B{pct_adt_str}) MENDOMINASI & melampaui Retail (Rp {retail_net/1e9:.1f}B) — waspadai tekanan distribusi institusi asing!"
                )
        elif foreign_net > 0 and retail_net < 0 and is_foreign_significant:
            insights.append(
                f"✨ Pola Akumulasi Asing: Big Fund Asing Net Buy (Rp {foreign_net/1e9:.1f}B) saat Retail melepas posisi (Net Sell Rp {rt_abs/1e9:.1f}B)"
            )
        elif foreign_net < 0 and retail_net > 0 and is_foreign_significant:
            insights.append(
                f"⚠️ Foreign-to-Retail Trap: Asing melepas barang (Net Sell Rp {fn_abs/1e9:.1f}B) ke penampung Retail (Net Buy Rp {retail_net/1e9:.1f}B)"
            )
        elif total_inst_net > 0 and abs(total_inst_ratio) >= 0.05 and retail_net < 0:
            insights.append(
                f"🏛️ Akumulasi Institusi Domestik: Institusi Lokal menyerap posisi (Net Buy Rp {total_inst_net/1e9:.1f}B, {total_inst_ratio*100:.1f}% ADT) saat Retail melepas posisi"
            )
        elif is_small_mid and is_highly_concentrated:
            insights.append(
                f"📊 Dominasi Bandar Lokal: Saham digerakkan oleh Bandar Lokal terkonsentrasi (CR3 {cr3:.1f}%), partisipasi Big Fund Asing netral/minor"
            )

    # ─── LANGKAH 2: IDENTIFIKASI ARUS FLOW DENGAN AMBANG ADT ADAPTIF ───
    is_flow_inflow = False
    is_flow_outflow = False

    if has_broker:
        if is_global_proxy:
            # Aturan Ketat untuk Big Bank & Global Proxies: Ambang >= 8% ADT
            foreign_inflow_dominant = (fn_ratio >= 0.08 and abs(foreign_net) > abs(retail_net))
            foreign_outflow_dominant = (fn_ratio <= -0.08 and abs(foreign_net) > abs(retail_net))

            if foreign_inflow_dominant and (price >= sma20 * 0.98 or cmf >= -0.05):
                is_flow_inflow = True
            elif foreign_outflow_dominant and (price < sma20 or cmf <= 0.05):
                is_flow_outflow = True
            elif has_consistent_dist or (sm_net < 0 and streak < 0):
                is_flow_outflow = True
            elif has_consistent_acc or (sm_net > 0 and streak > 0):
                is_flow_inflow = True
            elif streak < 0 and dist_days > acc_days and sm_net <= 0:
                is_flow_outflow = True
            elif streak > 0 and acc_days > dist_days and sm_net > 0:
                is_flow_inflow = True
            elif sm_net < 0 and cmf <= -0.05:
                is_flow_outflow = True
            elif sm_net > 0 and cmf >= -0.05 and streak >= 0:
                is_flow_inflow = True
            elif cmf > 0.08 and streak >= 0:
                is_flow_inflow = True
            elif cmf < -0.08:
                is_flow_outflow = True

        else:
            # Solusi Pragmatis Anti-Textbook untuk Mid-Cap, Small-Cap, & Domestik Driven
            # Ambang Foreign >= 4.5% ADT ATAU Total Institutional Flow >= 5.0% ADT
            foreign_inflow_dominant = (
                (fn_ratio >= 0.045 or (total_inst_ratio >= 0.05 and total_inst_net > 0))
                and (abs(foreign_net) > abs(retail_net) or total_inst_net > 0 or foreign_net >= 1e9)
            )
            foreign_outflow_dominant = (
                (fn_ratio <= -0.045 or (total_inst_ratio <= -0.05 and total_inst_net < 0))
                and (abs(foreign_net) > abs(retail_net) or total_inst_net < 0 or foreign_net <= -1e9)
            )

            if foreign_outflow_dominant and (price < sma20 or cmf <= 0.05):
                is_flow_outflow = True
            elif foreign_inflow_dominant and (price >= sma20 * 0.98 or cmf >= -0.05):
                is_flow_inflow = True
            elif is_highly_concentrated and not foreign_outflow_dominant and cmf >= -0.05 and (is_above_bandar or total_inst_net > 0 or flow_score >= 60 or markup_score >= 60):
                is_flow_inflow = True
            elif has_consistent_acc or (sm_net > 0 and streak > 0) or (total_inst_net > 0 and acc_ratio >= 0.60 and cmf >= -0.05):
                is_flow_inflow = True
            elif has_consistent_dist or (sm_net < 0 and streak < 0) or (total_inst_net < 0 and dist_ratio >= 0.60):
                is_flow_outflow = True
            elif sm_net > 0 and cmf >= -0.05 and streak >= 0:
                is_flow_inflow = True
            elif cmf > 0.08 and streak >= 0:
                is_flow_inflow = True
            elif (not is_highly_concentrated) and has_consistent_dist and (price < bandar_avg * 0.95 or sm_net < 0):
                is_flow_outflow = True
            elif cmf < -0.10 and price < sma20:
                is_flow_outflow = True
            elif streak < 0 and dist_days > acc_days and not is_above_bandar:
                is_flow_outflow = True
            else:
                if is_highly_concentrated and is_above_bandar:
                    is_flow_inflow = True
    else:
        if cmf > 0.02:
            is_flow_inflow = True
        elif cmf < -0.02:
            is_flow_outflow = True

    # ─── LANGKAH 2.5: PANIC / CAPITULATION TEKNIKAL (Tier A, tanpa data broker) ───
    # Framework §8: fase Panic/Markdown harus terdeteksi dari price action murni
    # (OHLCV + RSI + volume), TIDAK boleh bergantung pada data broker EOD.
    # Tanpa guard ini, saat data Stockbit kosong semua ticker crash jatuh ke
    # NEUTRAL/DISTRIBUTION dan falling knife tidak pernah diberi label.
    # Syarat WAJIB kombinasi (bukan RSI sendirian) agar tidak salah label
    # saham lapis-3 yang RSI-nya rendah tapi tidak crash struktural.
    try:
        rel_vol_today = float(pams.get("rel_vol_today", 1.0) or 1.0)
    except (TypeError, ValueError):
        rel_vol_today = 1.0

    is_structural_breakdown = bool(
        pams.get("is_breakdown", False)
        or pams.get("is_downtrend_structure", False)
        or (price < sma20 and price < sma50)
        or (trend or "").lower() in ("bearish", "strongly bearish")
    )

    is_panic_technical = (
        # (a) Breakdown struktural + RSI oversold ekstrem
        (is_structural_breakdown and rsi < 30.0)
        # (b) Volume climax jual dengan gap jauh di bawah SMA20 + RSI lemah
        or (rel_vol_today >= 2.0 and price < sma20 * 0.92 and rsi < 38.0)
        # (c) RSI capitulation ekstrem + breakdown + candle jual besar
        or (rsi < 25.0 and is_structural_breakdown and bool(pams.get("is_heavy_dump", False)))
    )

    if is_panic_technical:
        phase = DowPhase.MARKDOWN
        if rsi <= 30.0 or rel_vol_today >= 2.5 or pams.get("range_20d_pct", 10.0) > 20:
            grade = PhaseGrade.CAPITULATION
            insights.append(
                "⚫ Capitulation / Panic Selling (teknikal) — tekanan jual ekstrem, "
                "hindari menangkap pisau jatuh sampai ada tanda stabilisasi"
            )
        else:
            grade = PhaseGrade.BREAKDOWN
            insights.append(
                "Breakdown struktural terkonfirmasi — perpindahan ke downtrend tajam"
            )

        if not has_broker:
            insights.append("Data broker EOD tidak tersedia — fase dinilai dari price action (Tier A)")

        confidence = min(
            95,
            60
            + (15 if rsi < 30 else 5)
            + (10 if rel_vol_today >= 2.0 else 0)
            + (10 if pams.get("is_breakdown", False) else 0),
        )
        return phase, grade, confidence, insights

    # ─── LANGKAH 3: VALIDASI PRICE ACTION & BATAS FASE 1 VS FASE 2 PRAGMATIS ───

    # ─── CABANG A: ARUS DANA INFLOW (Akumulasi / Inflow Terkonfirmasi) ───
    if is_flow_inflow and not is_flow_outflow:
        price_above_sma20_solid = price >= sma20 * 0.995

        # 3A-1. Jika Harga Masih di Bawah SMA 20: Dilarang Masuk Fase 2 Markup!
        if not price_above_sma20_solid:
            phase = DowPhase.ACCUMULATION
            confidence = min(90, 55 + int(max(0, cmf) * 60) + (10 if (has_broker and (sm_net > 0 or foreign_net > 0)) else 0))

            if cmf > 0.05 or has_consistent_acc:
                grade = PhaseGrade.LATE_ACC
                insights.append("Late Accumulation — akumulasi aktif di area base bawah menempel SMA20")
            elif (has_broker and (sm_net > 0 or foreign_net > 0 or total_inst_net > 0)) or cmf > 0.02:
                grade = PhaseGrade.MID_ACC
                insights.append("Mid Accumulation — pengumpulan barang bertahap di bawah SMA20")
            else:
                grade = PhaseGrade.EARLY_ACC
                insights.append("Early Accumulation — sinyal awal pembentukan dasar harga (bottoming base)")

            if has_broker and ((sm_net > 0 and retail_net < 0) or (foreign_net > 0 and retail_net < 0)):
                insights.append("Pola Akumulasi Klasik: Dominant Flow konsisten beli saat Retail melepas posisi")

            return phase, grade, confidence, insights

        # 3A-2. Harga Solid di Atas SMA 20: Evaluasi Markup vs Markup Ready
        is_breakout_trigger = pams.get("is_breakout", False) or (
            pams.get("vol_ratio_5d", 1.0) >= 1.25 and price >= pams.get("breakout_level", price * 1.03) * 0.99
        )
        is_uptrend_trigger = (
            pams.get("is_uptrend_structure", False)
            and price >= sma50
            and rsi >= 50.0
            and trend.lower() in ("bullish", "strongly bullish")
        )
        is_early_markup_trigger = (
            is_above_bandar
            and (0 <= price_diff_bandar <= 10.0 or is_highly_concentrated)
            and pams.get("vol_ratio_5d", 1.0) >= 1.05
            and rsi >= 48.0
        )

        # Cek apakah masih berada di dalam kotak konsolidasi dasar (posisi 20D < 70% atau tight base)
        is_inside_base_consolidation = (
            pams.get("pos_in_20d_range", 0.5) < 0.70
            or pams.get("is_base_consolidation", False)
        ) and not is_breakout_trigger

        # Jika masih di dalam base konsolidasi dan belum ada konfirmasi uptrend / lift-off:
        # TAHAN DI FASE 1 ACCUMULATION DENGAN SUB-GRADE MARKUP READY!
        if is_inside_base_consolidation and not (is_uptrend_trigger or is_early_markup_trigger):
            phase = DowPhase.ACCUMULATION
            grade = PhaseGrade.MARKUP_READY
            confidence = min(92, 65 + int(max(0, cmf) * 60) + (10 if macd_bullish else 0))
            insights.append("🟢 Markup Ready — suplai telah dikeringkan di atas SMA20, akumulasi matang, bersiap lift-off/breakout!")
            if bandar_avg > 0:
                insights.append(f"Modal Rata-rata Bandar: Rp {bandar_avg:,.0f} ({price_diff_bandar:+.1f}%)")
            return phase, grade, confidence, insights

        # Jika lolos validasi kenaikan aktif -> Masuk FASE 2: MARKUP
        phase = DowPhase.MARKUP
        confidence_base = 72 + int(max(0, cmf) * 50) + (10 if macd_bullish else 0) + (8 if is_highly_concentrated else 0)

        # ─── PULLBACK & SELLING PRESSURE RE-CALIBRATION ───
        is_heavy_dump = pams.get("is_heavy_dump", False)
        is_pullback_confirmed = pams.get("is_pullback_confirmed", False)
        is_red_candle = pams.get("is_red_candle", False)
        has_rejection = pams.get("has_rejection_wick", False)
        rel_vol = pams.get("rel_vol_today", 1.0)
        sup_lvl = pams.get("support_level", price * 0.97)

        if is_heavy_dump:
            # Koreksi bervolume tinggi & tutup di dasar -> Diskon drastis confidence
            confidence = min(35, confidence_base - 50)
            insights.append(
                f"⛔ WASPADA HEAVY DUMP: Tekanan jual institusional bervolume tinggi ({rel_vol:.1f}x) dan candle tutup di dasar. Dilarang menangkap pisau jatuh!"
            )
        elif is_red_candle and not is_pullback_confirmed:
            # Pullback belum ada konfirmasi pantulan -> Diskon confidence
            confidence = min(48, max(35, confidence_base - 35))
            insights.append(
                f"⏳ PULLBACK BELUM TERKONFIRMASI: Ada peluang beli jika harga mampu bertahan di atas Rp {sup_lvl:,.0f} dan muncul candle rejection/pantulan bervolume kering. Saat ini hindari entri tergesa-gesa."
            )
        elif has_rejection:
            confidence = min(88, max(70, confidence_base))
            insights.append("🟢 PULLBACK TERKONFIRMASI: Terdeteksi absorpsi beli (Lower Rejection Wick). Area demand valid.")
        else:
            confidence = min(92, max(60, confidence_base))

        if rsi >= 72 or (cmf > 0.25 and (price - sma20) / sma20 > 0.12):
            grade = PhaseGrade.CLIMAX_RUN
            insights.append("⚠️ Climax run — RSI overbought & CMF sangat tinggi, waspadai potensi pullback")
        elif is_breakout_trigger:
            grade = PhaseGrade.BREAKOUT
            insights.append("Breakout resistance terkonfirmasi dengan lonjakan volume & money flow masif")
        elif is_early_markup_trigger:
            grade = PhaseGrade.EARLY_MARKUP
            insights.append(
                f"🟢 Early Markup terkonfirmasi: Harga (Rp {price:,.0f}) terangkat di atas modal Bandar (Rp {bandar_avg:,.0f}, {price_diff_bandar:+.1f}%) dengan konsentrasi CR3 {cr3:.1f}%"
            )
        else:
            grade = PhaseGrade.TRENDING_UP
            insights.append("Struktur Uptrend sehat (HH/HL) di atas SMA20 — momentum & money flow selaras")

        if bandar_avg > 0 and cr3 >= 60.0:
            insights.append(f"Bandar Akumulasi Terkonsentrasi: CR3 {cr3:.1f}% pada Avg Modal Rp {bandar_avg:,.0f}")
        if foreign_net > 0:
            insights.append(f"Foreign Flow terkonfirmasi akumulasi aktif (Net Buy Rp {foreign_net/1e9:.1f}B, {fn_ratio*100:.1f}% ADT)")
        elif total_inst_net > 0:
            insights.append(f"Total Institusi (Asing + Lokal) akumulasi aktif (Net Buy Rp {total_inst_net/1e9:.1f}B, {total_inst_ratio*100:.1f}% ADT)")
        elif has_broker and sm_net > 0:
            insights.append(f"Smart Money Institusi akumulasi aktif (Net Buy Rp {abs(sm_net)/1e9:.1f}B)")

        return phase, grade, confidence, insights

    # ─── CABANG B: ARUS DANA OUTFLOW (Distribusi / Markdown) ───
    elif is_flow_outflow and not is_flow_inflow:
        # 3C. Validasi Fase 4: MARKDOWN (Harga sudah jebol Downtrend / Breakdown)
        if (
            price < sma20
            and rsi <= 46.0
            and (pams.get("is_downtrend_structure", False) or pams.get("is_breakdown", False) or trend.lower() in ("bearish", "strongly bearish"))
        ):
            phase = DowPhase.MARKDOWN
            confidence = min(95, 65 + int(abs(cmf) * 60) + (10 if rsi <= 35 else 0))

            if rsi <= 30 or cmf < -0.20 or pams.get("range_20d_pct", 10.0) > 20:
                grade = PhaseGrade.CAPITULATION
                insights.append("⚫ Capitulation / Panic Selling — tekanan jual ekstrem, hindari menangkap pisau jatuh")
            elif pams.get("is_breakdown", False):
                grade = PhaseGrade.BREAKDOWN
                insights.append("Breakdown support kunci — konfirmasi perpindahan ke tren penurunan tajam")
            else:
                grade = PhaseGrade.TRENDING_DOWN
                insights.append("Struktur Downtrend aktif (LH/LL) di bawah SMA20 & SMA50 — outflow konsisten")

            if foreign_net < 0 and abs(foreign_net) > abs(retail_net):
                insights.append(f"Foreign Flow keluar masif (Net Sell Rp {abs(foreign_net)/1e9:.1f}B, {fn_abs_ratio*100:.1f}% ADT)")
            elif total_inst_net < 0:
                insights.append(f"Total Institusi keluar (Net Sell Rp {abs(total_inst_net)/1e9:.1f}B, {abs(total_inst_ratio)*100:.1f}% ADT)")
            elif has_broker and sm_net < 0:
                insights.append(f"Smart Money keluar (Net Sell Rp {abs(sm_net)/1e9:.1f}B)")

            return phase, grade, confidence, insights

        # 3D. Validasi Fase 3: DISTRIBUTION (Harga masih di Area Atas / Bull Trap / Topping)
        else:
            phase = DowPhase.DISTRIBUTION
            confidence = min(90, 60 + (15 if (has_broker and retail_net > 0 and (sm_net < 0 or foreign_net < 0 or total_inst_net < 0)) else 5))

            if (has_broker and dist_days >= 7 and not is_above_bandar) or cmf < -0.12:
                grade = PhaseGrade.LATE_DIST
                insights.append("Late Distribution — penguasa barang hampir selesai mendistribusikan posisi")
            elif has_broker and (sm_net < 0 or foreign_net < 0 or total_inst_net < 0) and retail_net > 0:
                grade = PhaseGrade.MID_DIST
                insights.append("⚠️ Retail Trap terdeteksi: Retail Net Buy saat Smart Money/Institusi Net Sell")
            else:
                grade = PhaseGrade.EARLY_DIST
                insights.append("Early Distribution — tanda awal kelelahan tren, harga flat namun money flow bocor")

            return phase, grade, confidence, insights

    # ─── CABANG C: ARUS DANA TRANSISI / NETRAL ───
    else:
        phase = DowPhase.NEUTRAL
        grade = PhaseGrade.SIDEWAYS
        confidence = 40
        insights.append("Transisi / Sideways Netral — sinyal flow dan struktur harga belum membentuk tren tegas")
        return phase, grade, confidence, insights

