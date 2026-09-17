"""
AI Investment Manager (CIO View) Synthesis Engine.
Market Intelligence Without The Noise

Menghasilkan kesimpulan investasi eksekutif (CIO Stance) bersuhu 0.75
berdasarkan sintesis multi-dimensi:
- Price Action & Struktur Dow Phase
- Smart Money & Bandarmology (Modal Bandar vs Harga)
- Indikator Teknikal (RSI, MACD, CMF-20, MA Trend)
- Kalman Filter True State (Fair Value Equilibrium, Stretch %, Intraday Churning Alert)
"""

from typing import Any, Optional
from pulse.utils.logger import get_logger

log = get_logger(__name__)


def generate_deterministic_cio_verdict(ticker: str, context: dict[str, Any]) -> str:
    """
    Fallback deterministik cerdas jika AI offline / timeout / token limit.
    Menerapkan hukum besi modal riil BEI (soul.md) secara ultra-ringkas (1 kalimat).
    """
    price = context.get("price", 0.0)
    dow_phase = str(context.get("dow_phase", "")).upper()
    trend = str(context.get("trend", "")).title()
    cmf = context.get("cmf_20", 0.0) or 0.0
    bandar_avg = context.get("bandar_avg", 0.0) or 0.0
    sl = context.get("stop_loss", 0.0) or 0.0
    tp1 = context.get("tp1", 0.0) or 0.0
    rr = context.get("rr_ratio", 0.0) or 0.0
    is_veto = context.get("is_veto", False)
    kalman_fv = context.get("kalman_fair_value", 0.0) or 0.0
    kalman_stretch = context.get("kalman_stretch_pct", 0.0) or 0.0
    churning = context.get("churning_warning", False)

    sl_str = f"SL Rp {sl:,.0f}" if sl > 0 else "SL support"
    tp_str = f"TP Rp {tp1:,.0f}" if tp1 > 0 else "TP R1"

    # 1. Kasus Veto / Distribusi / Markdown / Churning Pucuk / Heavy Dump
    is_heavy_dump = context.get("is_heavy_dump", False)
    is_pullback_confirmed = context.get("is_pullback_confirmed", True)
    pullback_cond = context.get("pullback_condition") or f"Ada peluang beli jika bertahan di atas Rp {sl:,.0f} & volume surut"

    if is_heavy_dump:
        return f"⛔ DILARANG ENTRY: Tekanan jual masif bervolume tinggi ({dow_phase}). Hindari pisau jatuh sampai volume buangan reda."

    if is_veto or "DISTRIBUTION" in dow_phase or "MARKDOWN" in dow_phase:
        return f"⛔ PROTEKSI MODAL (0 LOT): Fase {dow_phase} & outflow CMF {cmf:+.2f}. Dilarang entry, manfaatkan pantulan untuk exit."

    if churning or kalman_stretch >= 8.0:
        return f"⚠️ WASPADA CHURNING: Stretch pucuk (+{kalman_stretch:.1f}% vs Kalman Rp {kalman_fv:,.0f}). Dilarang FOMO, tunggu retest demand."

    # 2. Kasus Markup / Pullback / Trending Up
    if "MARKUP" in dow_phase or trend == "Bullish":
        if price <= bandar_avg * 1.03 or kalman_stretch <= 2.5:
            if not is_pullback_confirmed:
                return f"⏳ WAIT FOR CONFIRMATION: {pullback_cond}. Jangan hajar kiri tanpa candle pantulan."
            rr_info = f" (R:R 1:{rr:.1f})" if rr > 0 else ""
            return f"🟢 BUY ON WEAKNESS: Retest sehat terkonfirmasi pantulan dekat Kalman Rp {kalman_fv:,.0f}. {tp_str}{rr_info}, {sl_str}."
        else:
            return f"🟢 TREND CONTINUATION: Bullish aktif ekspansi (Stretch +{kalman_stretch:.1f}%). Hold dengan trailing stop, jangan kejar harga."

    # 3. Kasus Akumulasi / Base Building
    if "ACCUMULATION" in dow_phase:
        if not is_pullback_confirmed and price < bandar_avg:
            return f"⏳ WAIT FOR CONFIRMATION: {pullback_cond}. Pantau serapan bid di modal bandar Rp {bandar_avg:,.0f}."
        return f"🟡 AKUMULASI CICIL: Basis smart money di modal bandar Rp {bandar_avg:,.0f} / Kalman Rp {kalman_fv:,.0f}. Cicil swing, {sl_str}."

    # 4. Default / Konsolidasi
    return f"⏳ WAIT & SEE: Konsolidasi di sekitar Kalman Rp {kalman_fv:,.0f}. Tunggu konfirmasi volume breakout sebelum entri modal."


async def generate_cio_investment_verdict(
    ticker: str,
    context: dict[str, Any],
    app: Optional[Any] = None,
) -> str:
    """
    Generate ringkasan keputusan investasi Manajer Investasi (CIO View)
    menggunakan AI dengan suhu 0.75 (sesuai doktrin soul.md).
    Versi ultra-ringkas untuk efisiensi header (1 kalimat, maksimal 15-20 kata).
    Jika AI gagal / offline, fallback ke engine deterministik cerdas.
    """
    ticker = ticker.upper().strip()

    # Cek apakah app & ai_client tersedia
    ai_client = getattr(app, "ai_client", None) if app else None
    if not ai_client:
        try:
            from pulse.ai.client import AIClient
            ai_client = AIClient()
        except Exception:
            ai_client = None

    if not ai_client:
        return generate_deterministic_cio_verdict(ticker, context)

    # Susun context ringkas & padat
    price = context.get("price", 0.0)
    dow_phase = context.get("dow_phase", "Fase 2 Markup")
    dow_grade = context.get("dow_grade", "")
    trend = context.get("trend", "Bullish")
    rsi = context.get("rsi", 50.0)
    macd = context.get("macd", "Bullish")
    cmf = context.get("cmf_20", 0.0)
    bandar_avg = context.get("bandar_avg", 0.0)
    cr3 = context.get("cr3", 0.0)
    smart_net = context.get("smart_money_net", 0.0)
    foreign_net = context.get("foreign_net", 0.0)
    sl = context.get("stop_loss", 0.0)
    tp1 = context.get("tp1", 0.0)
    rr = context.get("rr_ratio", 0.0)
    kalman_fv = context.get("kalman_fair_value", 0.0)
    kalman_stretch = context.get("kalman_stretch_pct", 0.0)
    kalman_regime = context.get("kalman_regime", "HEALTHY_CORRIDOR")
    churning = context.get("churning_warning", False)
    is_veto = context.get("is_veto", False)
    is_heavy_dump = context.get("is_heavy_dump", False)
    is_pullback_confirmed = context.get("is_pullback_confirmed", True)
    pullback_cond = context.get("pullback_condition") or f"Ada peluang beli jika bertahan di atas Rp {sl:,.0f} & volume surut"

    prompt = f"""Kamu adalah Chief Investment Officer (CIO) / Manajer Investasi institusional pasar modal Indonesia (BEI), berpedoman pada doktrin soul.md: SKEPTIS, ZERO-NOISE, ANTI-CHEERLEADING, dan FOKUS ASIMETRI RISK-REWARD.

TUGAS UTAMA:
Buat KESIMPULAN INVESTASI EKSEKUTIF ULTRA-RINGKAS untuk HEADER kartu saham (bacaan cepat 1 detik).
PANJANG WAJIB: HANYA 1 KALIMAT SINGKAT (maksimal 15-20 kata), tajam, langsung to the point tanpa basa-basi!
FORMAT: [STATUS / AKSI]: [Alasan kunci singkat] | [Target / Level kritis / Kalman].

ATURAN BESI & LARANGAN KERAS (HUKUM PIDANA MODAL soul.md - WAJIB PATUH!):
1. JIKA 'Confluence Veto Guardrail: AKTIF (AVOID / 0 LOT)' ATAU 'Dow Theory Phase: Markdown / Distribution' ATAU Trend Bearish:
   DILARANG KERAS MENYARANKAN 'BUY' ATAU 'BUY ON WEAKNESS' DALAM BENTUK APAPUN!
   WAJIB gunakan: "⛔ PROTEKSI MODAL (0 LOT): [Alasan veto/markdown]. Dilarang entry, manfaatkan pantulan untuk exit."
2. JIKA Status Koreksi adalah 'HEAVY DUMP (BAHAYA)':
   DILARANG BELI! WAJIB: "⛔ DILARANG ENTRY: Tekanan jual bervolume masif, hindari pisau jatuh."
3. JIKA Status Koreksi adalah 'BELUM TERKONFIRMASI (PISAU JATUH)':
   DILARANG memberi 'BUY ON WEAKNESS'! WAJIB gunakan: "⏳ WAIT FOR CONFIRMATION: {pullback_cond}. Jangan tangkap pisau jatuh."
4. HANYA jika Fase Markup/Bullish, VETO NORMAL, dan TERKONFIRMASI PANTULAN:
   Baru diizinkan sinyal "🟢 BUY ON WEAKNESS: Pantulan terkonfirmasi di Rp [Support]. [Target / SL]."

DATA EMITEN {ticker}:
- Harga Terakhir: Rp {price:,.0f}
- Dow Theory Phase: {dow_phase} ({dow_grade})
- Confluence Veto Guardrail: {'AKTIF (AVOID / 0 LOT) 🚨' if is_veto else 'Normal'}
- Status Koreksi/Pullback: {'HEAVY DUMP (BAHAYA)' if is_heavy_dump else ('TERKONFIRMASI PANTULAN' if is_pullback_confirmed else 'BELUM TERKONFIRMASI (PISAU JATUH)')}
- Kondisi Masuk: {pullback_cond}
- Teknikal: Trend {trend} | RSI {rsi:.1f} | MACD {macd} | CMF-20 {cmf:+.2f}
- Smart Money: Bandar Avg Rp {bandar_avg:,.0f} | CR3 {cr3:.1f}% | Net Flow SM Rp {smart_net/1e9:.1f}B | Asing Rp {foreign_net/1e9:.1f}B
- Kalman True State: Fair Value Rp {kalman_fv:,.0f} | Stretch {kalman_stretch:+.1f}% ({kalman_regime})
- Sinyal Churning Intraday: {'ALERT CHURNING PUCUK!' if churning else 'Aman'}
- SMC Plan: Entry Area Rp {price:,.0f} | Safe SL Rp {sl:,.0f} | Target TP1 Rp {tp1:,.0f} | R:R 1:{rr:.1f}

CONTOH GAYA ULTRA-RINGKAS:
- ⛔ PROTEKSI MODAL (0 LOT): Veto distribusi & markdown aktif. Dilarang buka posisi, manfaatkan pantulan untuk exit.
- ⏳ WAIT FOR CONFIRMATION: {pullback_cond}. Jangan tangkap pisau jatuh.
- ⛔ DILARANG ENTRY: Guyuran volume masif. Hindari averaging down sampai tekanan jual reda.
- 🟢 BUY ON WEAKNESS: Pantulan terkonfirmasi di Kalman Rp 6,605. Target Rp 7,200, SL Rp 6,329.
- ⚠️ WASPADA CHURNING: Stretch pucuk +12% di atas Kalman. Jangan FOMO, tunggu retest demand.
- 🟢 TREND CONTINUATION: Bullish terjaga (Stretch +2%). Hold dengan trailing stop, hindari buy di pucuk.

Output HANYA 1 kalimat teks kesimpulan tanpa tanda kutip dan tanpa kata pengantar."""

    try:
        raw_res = await ai_client.chat(
            message=prompt,
            use_history=False,
            temperature=0.75,  # Suhu 0.75 sesuai permintaan user
            max_tokens=1000,
        )
        verdict = (
            raw_res
            .replace("*(Catatan: Sebagian analisis terpotong batas token provider. Gunakan model ⚡ Performance (DeepSeek-V4) untuk kelengkapan maksimal)*", "")
            .strip()
            .strip('"')
            .strip("'")
            .strip()
        )
        if verdict and len(verdict) >= 15:
            return verdict
    except Exception as e:
        log.debug(f"AI CIO verdict generation failed: {e}")

    return generate_deterministic_cio_verdict(ticker, context)
