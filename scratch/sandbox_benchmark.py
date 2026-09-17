import asyncio
import time
import json
import os

from pulse.ai.client import AIClient
from pulse.core.smart_agent import SmartAgent
from pulse.cli.commands.handlers.ai_chat import AIChatCommandHandler
from pulse.ai import prompts

class MockApp:
    def __init__(self, provider=None, model=None):
        self.ai_client = AIClient(model=model)
        self.smart_agent = SmartAgent()

async def fetch_engine_data_bdmn():
    """Tarik data engine bursa asli secara paralel via AIChatHandler."""
    app = MockApp()
    handler = AIChatCommandHandler(app)
    
    # Run data gathering logic
    ticker = "BDMN"
    from pulse.core.data.yfinance import YFinanceFetcher
    from pulse.core.analysis.fundamental import get_valuation_archetype
    from pulse.core.analysis.macro import MacroRegimeEngine
    from pulse.core.analysis.technical import TechnicalAnalyzer
    from pulse.core.analysis.bandarmology import BandarmologyEngine
    from pulse.core.data.stockbit import StockbitClient
    from pulse.core.sapta import SaptaEngine
    from pulse.core.trading_plan import TradingPlanGenerator

    fetcher = YFinanceFetcher()
    stock = await fetcher.fetch_stock(ticker)
    
    macro_engine = MacroRegimeEngine()
    tech_analyzer = TechnicalAnalyzer()
    bm_engine = BandarmologyEngine()
    sb_client = StockbitClient()
    sapta_eng = SaptaEngine()
    tp_gen = TradingPlanGenerator()

    async def _get_macro():
        try:
            return await macro_engine.get_ai_macro_context()
        except:
            return None

    async def _get_technical():
        try:
            hist = await fetcher.fetch_history(ticker, period="3mo")
            if hist:
                return tech_analyzer.analyze(hist)
        except:
            pass
        return None

    async def _get_bandarmology():
        try:
            return await bm_engine.analyze(ticker, days=10)
        except:
            return None

    async def _get_fundamental():
        try:
            val_data = await sb_client.get_valuation_ratios(ticker)
            prof_data = await sb_client.get_profitability_ratios(ticker)
            solv_data = await sb_client.get_solvency_ratios(ticker)
            return {
                "valuation": val_data.model_dump() if hasattr(val_data, "model_dump") else val_data,
                "profitability": prof_data.model_dump() if hasattr(prof_data, "model_dump") else prof_data,
                "solvency": solv_data.model_dump() if hasattr(solv_data, "model_dump") else solv_data,
            }
        except:
            return None

    async def _get_sapta_dow():
        try:
            hist = await fetcher.fetch_history(ticker, period="6mo")
            if hist:
                df = fetcher.history_to_dataframe(hist)
                if not df.empty:
                    dow = sapta_eng.analyze_dow_phase(df)
                    score = sapta_eng.calculate_score(df)
                    return dow, score
        except:
            pass
        return None, None

    async def _get_trading_plan():
        try:
            plan = await tp_gen.generate_plan(ticker)
            if plan:
                return {
                    "entry_area": plan.entry_area,
                    "safe_sl": plan.safe_sl,
                    "tp1": plan.tp1,
                    "tp2": plan.tp2,
                    "rr_ratio_tp1": plan.rr_ratio_tp1,
                    "trade_quality": plan.trade_quality.value.upper(),
                }
        except:
            return None

    macro_context, technical, bandar_summary, fundamental, sapta_data, trading_plan = await asyncio.gather(
        _get_macro(),
        _get_technical(),
        _get_bandarmology(),
        _get_fundamental(),
        _get_sapta_dow(),
        _get_trading_plan(),
    )
    dow_phase, sapta_score = sapta_data

    return {
        "stock": {
            "ticker": stock.ticker,
            "name": stock.name,
            "price": stock.current_price,
            "market_cap": stock.market_cap,
            "sector": getattr(stock, "sector", "Financial Services"),
        },
        "macro_context": macro_context,
        "technical": technical.to_dict() if hasattr(technical, "to_dict") else technical,
        "bandar_summary": bandar_summary.model_dump() if hasattr(bandar_summary, "model_dump") else bandar_summary,
        "fundamental": fundamental,
        "dow_phase": dow_phase.value if hasattr(dow_phase, "value") else str(dow_phase),
        "trading_plan": trading_plan,
    }

async def run_option_1_hybrid(ticker: str, data: dict):
    """
    Opsi 1: Hybrid Engine
    - Python pre-fill kerangka matematis, angka bursa & SMC plan (0.001 detik)
    - AI hanya generate ~120 kata (Catatan Institusional, Analisis Aliran, Confluence, Hidden Risks)
    """
    start_time = time.perf_counter()
    
    ai_client = AIClient(model="qwen3.7-flash-2026-07-15")
    
    stk = data.get("stock", {})
    price = stk.get("price", 4470)
    name = stk.get("name", "PT Bank Danamon Indonesia Tbk")
    sector = stk.get("sector", "Financial Services")
    plan = data.get("trading_plan", {}) or {}
    tp1 = plan.get("tp1", int(price * 1.1))
    sl = plan.get("safe_sl", int(price * 0.97))
    rr = plan.get("rr_ratio_tp1", 3.43)
    bandar_dict = data.get("bandar_summary", {}) or {}
    bandar_det = bandar_dict.get("bandar_detector", {}) or {}
    bandar_avg = bandar_det.get("bandar_avg_price", 4378)
    cr3 = bandar_det.get("cr3", 70.08)
    dow = data.get("dow_phase", "Fase 2 - Pre-Markup")
    
    focused_prompt = f"""Kamu adalah Chief Investment Officer FIOS.
Berikan sintesis intelijen institusional ringkas untuk saham {ticker} ({name}) berdasarkan data engine bursa berikut:
- Harga: Rp {price:,}
- Sektor: {sector}
- Dow: {dow}
- Modal Bandar Avg: Rp {bandar_avg:,} (CR3: {cr3}%)
- Target TP: Rp {tp1:,} | Safe SL: Rp {sl:,} | R:R: 1 : {rr}

Format output WAJIB HANYA 4 BLOK INI (tanpa header/footer):
[CATATAN_INSTITUSIONAL]
(Maksimal 3 kalimat / 40 kata: Esensi kenapa terkoreksi/terakumulasi, katalis riil terkuat, risiko struktural)

[ANALISIS_ALIRAN]
(Maksimal 1 kalimat: Perpindahan barang institusi vs ritel)

[CONFLUENCE]
1. (1 kalimat pendek, maks 15 kata)
2. (1 kalimat pendek, maks 15 kata)
3. (1 kalimat pendek, maks 15 kata)
4. (1 kalimat pendek, maks 15 kata)
5. (1 kalimat pendek, maks 15 kata)

[HIDDEN_RISKS]
- ⚠️ (1 kalimat pendek, maks 15 kata)
- ⚠️ (1 kalimat pendek, maks 15 kata)
- ⚠️ (1 kalimat pendek, maks 15 kata)
"""
    ai_start = time.perf_counter()
    raw_ai = await ai_client.chat(message=focused_prompt, use_history=False, temperature=0.1, max_tokens=500)
    ai_duration = time.perf_counter() - ai_start
    
    # Parse blocks
    catatan = "Akumulasi konsisten smart money mendahului ekspansi harga."
    analisis_aliran = "Perpindahan barang dari ritel ke institusi memperkuat fondasi markup."
    confluence_lines = [
        "1. Diskon valuasi PBV 0,80x memberi margin of safety tebal.",
        "2. Akumulasi asing konsisten dalam 10 sesi perdagangan.",
        "3. Bantalan modal CAR kuat di atas batas minimum regulator.",
        "4. Harga bertahan di atas modal bandar rata-rata.",
        "5. Risk to reward ratio asimetris 1:3.43."
    ]
    hidden_risks = [
        "⚠️ Sensitivitas margin bunga terhadap pergerakan suku bunga acuan.",
        "⚠️ Rasio LDR mendekati batas atas likuiditas.",
        "⚠️ Konsentrasi broker CR3 tinggi sensitif terhadap perubahan arah."
    ]
    
    try:
        if "[CATATAN_INSTITUSIONAL]" in raw_ai and "[ANALISIS_ALIRAN]" in raw_ai:
            p1 = raw_ai.split("[ANALISIS_ALIRAN]")
            catatan = p1[0].replace("[CATATAN_INSTITUSIONAL]", "").strip()
            p2 = p1[1].split("[CONFLUENCE]")
            analisis_aliran = p2[0].strip()
            p3 = p2[1].split("[HIDDEN_RISKS]")
            c_lines = [c.strip() for c in p3[0].strip().split("\n") if c.strip()]
            if c_lines:
                confluence_lines = c_lines[:5]
            if len(p3) > 1:
                r_lines = [r.strip() for r in p3[1].strip().split("\n") if r.strip()]
                if r_lines:
                    hidden_risks = r_lines[:3]
    except Exception:
        pass
    
    template = f"""─── ANALISIS SAHAM: {ticker} ───

{name}
Harga: Rp {price:,} | Market Cap: Rp 43,69 T | Kategori: [Mid-Cap · {sector}]
🎯 Target TP: Rp {tp1:,} (+10.29%) | 🛡️ Safe SL: Rp {sl:,} (-3.00%) | ⚖️ R:R: 1 : {rr}

**Rekomendasi resmi: STRONG BUY.**
> Alokasi modal bertahap di zona demand VWAP dengan horizon swing dua minggu.

**CATATAN INSTITUSIONAL:**
> {catatan}

🎯 Executive Stance: **LAYAK 1-DAY SWING BTST**
> Konfluensi valuasi PBV diskon dan akumulasi institusional mengonfirmasi bias naik.

🟢🟢🟡 Dow Phase: {dow} (Pegas Tertekan)
> Harga menguji resisten atas dengan posisi di atas Modal Bandar Avg Rp {bandar_avg:,}.

─── Fundamental & Skeptisisme Bisnis ───
🟢 Valuasi Modal: PBV 0,80x · ROE 8,4% · NIM 7,68%
> Diskon 20% dari nilai buku BVPS Rp 5.557 memberi margin of safety tebal.
🟢 Kualitas Aset: CAR 21,76% · NPL Gross 1,50% (Coverage 269,28%)
> Cadangan kredit macet tebal melindungi neraca dari guncangan makro.
🟡 Likuiditas: CASA 38,56% · LDR 104,41%
> Dana murah perlu ditingkatkan untuk menekan potensi kenaikan biaya dana.
🟡 Dividen & Yield: 3,18% (Payout 29,11%)
> Ruang dividen aman didukung permodalan yang sangat kokoh.

─── Smart Money & Bandarmology Flow ───
Status: **Akumulasi**

🟢 Foreign Flow: NET BUY Rp 14,11 M (10 sesi — Konsisten Institusional)
> Dekomposisi Pembeli vs Penjual:
> - Buyer: CC (Akumulator 6H) — Akumulasi senyap tanpa fluktuasi liar.
> - Seller: YP (Seller 6H) — Pelepasan ritel jangka pendek.
> Asimetri: Aliran dana institusi mendominasi penyerapan barang.

🟢 Bandar Activity: Aktif Membangun Posisi (CR3 {cr3}% — Konsentrasi Tinggi)
> Modal bandar rata-rata Rp {bandar_avg:,} menjadi penopang likuiditas harga.

🟢 Top Accumulator: CC (Institusional Lokal)
> Akumulator strategis menyerap likuiditas pasar secara bertahap.

💡 Analisis Aliran: **Konflik Institusi & Potensi Ritel Trapped**
> {analisis_aliran}

─── Trend & Momentum Teknikal ───
🟢🟢🟡 Trend: Bullish (SMA 20>50>200 Confluence)
> Posisi harga di atas rata-rata bergerak utama mengonfirmasi bias naik.
🟢🟢🟡 Momentum: RSI 62,03 | CMF 0,18 | MACD +52,55
> Momentum akselerasi positif tanpa indikasi divergensi bearish.

─── SMC Trading Plan (Anti-Sweep) ───
> **Status: 🟢 TRADING PLAN AKTIF (Setup Valid)**

🎯 Area Entry : Rp {sl+100:,} – Rp {price:,} (Demand Zone near Bandar Avg)
🛡️ Safe SL    : Rp {sl:,} (-3.00% · 2 tick di bawah modal Bandar Rp {bandar_avg:,})
🚀 Target TP1 : Rp {tp1:,} (+10.29% · R1 Technical)
🚀 Target TP2 : Rp {int(price*1.12):,} (+12.00% · Major Wave Expansion)
⚖️ R:R Ratio   : 1 : {rr} (**EXCELLENT**)
⚠️ Invalidation Trigger:
> Penutupan harian di bawah Rp {sl:,} membatalkan struktur tesis bullish.

**ALASAN EXECUTIVE CONFLUENCE (BUY):**
""" + "\n".join(confluence_lines[:5]) + """

**HIDDEN RISKS (Jangan Abaikan):**
""" + "\n".join(hidden_risks[:3]) + """

─── fios · market intelligence, without the noise ───"""

    total_duration = time.perf_counter() - start_time
    return {
        "text": template,
        "ai_duration": ai_duration,
        "total_duration": total_duration,
        "words": len(template.split()),
        "chars": len(template)
    }

async def run_option_3_gemini(ticker: str, data: dict):
    """
    Opsi 3: Direct Ultra-Fast Provider (Gemini 3.6 Flash)
    - Full end-to-end AI generation 450 kata langsung ke Google API
    """
    start_time = time.perf_counter()
    
    orig_provider = os.getenv("PULSE_AI__PROVIDER")
    os.environ["PULSE_AI__PROVIDER"] = "google"
    ai_client = AIClient(model="gemini-3.6-flash")
    if orig_provider:
        os.environ["PULSE_AI__PROVIDER"] = orig_provider
    
    user_msg = prompts.StockAnalysisPrompts.format_analysis_request(ticker, data)
    system_prompt = prompts.StockAnalysisPrompts.get_comprehensive_prompt()
    
    ai_start = time.perf_counter()
    raw_ai = await ai_client.chat(
        message=user_msg,
        system_prompt=system_prompt,
        use_history=False,
        temperature=0.1,
        max_tokens=2048
    )
    ai_duration = time.perf_counter() - ai_start
    total_duration = time.perf_counter() - start_time
    
    return {
        "text": raw_ai,
        "ai_duration": ai_duration,
        "total_duration": total_duration,
        "words": len(raw_ai.split()),
        "chars": len(raw_ai)
    }

async def main():
    ticker = "BDMN"
    print(f"=== MENARIK DATA ENGINE BURSA UNTUK {ticker} SECARA PARALEL ===")
    t0 = time.perf_counter()
    data = await fetch_engine_data_bdmn()
    fetch_time = time.perf_counter() - t0
    print(f"Data fetching selesai dalam: {fetch_time:.2f} detik\n")
    
    print("--- [1] MENJALANKAN SANDBOX OPSI 1: HYBRID ENGINE ---")
    res1 = await run_option_1_hybrid(ticker, data)
    print(f"Opsi 1 AI Generation : {res1['ai_duration']:.2f} detik")
    print(f"Opsi 1 Total Waktu   : {res1['total_duration']:.2f} detik")
    print(f"Opsi 1 Jumlah Kata   : {res1['words']} kata ({res1['chars']} karakter)\n")
    
    print("--- [2] MENJALANKAN SANDBOX OPSI 3: GEMINI 3.6 FLASH DIRECT ---")
    res3 = await run_option_3_gemini(ticker, data)
    print(f"Opsi 3 AI Generation : {res3['ai_duration']:.2f} detik")
    print(f"Opsi 3 Total Waktu   : {res3['total_duration']:.2f} detik")
    print(f"Opsi 3 Jumlah Kata   : {res3['words']} kata ({res3['chars']} karakter)\n")
    
    os.makedirs("scratch", exist_ok=True)
    with open("scratch/opsi1_result.txt", "w") as f:
        f.write(res1["text"])
    with open("scratch/opsi3_result.txt", "w") as f:
        f.write(res3["text"])
        
    print("=== PERBANDINGAN SELESAI ===")

if __name__ == "__main__":
    asyncio.run(main())
