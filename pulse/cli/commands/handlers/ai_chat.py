"""AI Chat and Fundamental analysis command handlers (/analyze, /fundamental)."""

import asyncio

from pulse.cli.commands.base import BaseCommandHandler
from pulse.utils.logger import get_logger

log = get_logger(__name__)


def _safe_get(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        val = obj.get(key)
        return val if val is not None else default
    val = getattr(obj, key, None)
    return val if val is not None else default


class AIChatCommandHandler(BaseCommandHandler):
    """Handles AI synthesis analysis and Fundamental ratio analysis."""

    async def _gather_analysis_data(self, ticker: str) -> dict | None:
        """Kumpulkan data pasar, teknikal, bandarmologi, fundamental, sapta dow, dan trading plan secara paralel."""
        from pulse.core.data.yfinance import YFinanceFetcher
        from pulse.core.analysis.fundamental import get_valuation_archetype
        from pulse.core.analysis.macro import MacroRegimeEngine
        from pulse.core.analysis.technical import TechnicalAnalyzer
        from pulse.core.analysis.bandarmology import BandarmologyEngine
        from pulse.core.data.stockbit import StockbitClient
        from pulse.core.sapta import SaptaEngine

        # 1. Fetch Stock Data & History DataFrame awal (Calculate Once, Consume Everywhere)
        from pulse.core.analysis.kalman import calculate_kalman_atr_corridor

        fetcher = YFinanceFetcher()
        stock = await fetcher.fetch_stock(ticker)

        if not stock:
            return None

        # Ambil historical DataFrame sekali untuk seluruh modul analisis
        df = fetcher.get_history_df(ticker, period="6mo")

        # 2. Dynamic Tiering & Days Based on Market Cap
        mcap = stock.market_cap or 0
        if mcap >= 50e12:
            tier_label = "Big-Cap"
            days = 15
        elif mcap >= 10e12:
            tier_label = "Mid-Cap"
            days = 10
        else:
            tier_label = "Small-Cap"
            days = 10

        stock_sector = getattr(stock, "sector", "") or ""
        val_archetype = get_valuation_archetype(ticker, stock_sector)

        # 3. Setup Engine Instances & Pre-Calculate Core Indicators
        macro_engine = MacroRegimeEngine()
        tech_analyzer = TechnicalAnalyzer()
        bm_engine = BandarmologyEngine()
        sb_client = StockbitClient()
        sapta_eng = SaptaEngine()

        # Hitung Technical & Kalman-ATR Tepat 1x di Sini
        technical_obj = await tech_analyzer.analyze(ticker, df=df) if df is not None and not df.empty else None
        atr_val = technical_obj.atr_14 if technical_obj else None
        kalman_atr = calculate_kalman_atr_corridor(df, atr_val=atr_val, multiplier=2.0) if df is not None and not df.empty else {}

        # 4. Async Worker Tasks untuk Paralelisasi Maksimal (Bebas Redundansi Compute & I/O)
        async def _get_macro():
            try:
                return await macro_engine.get_ai_macro_context()
            except Exception as e:
                log.debug(f"Macro fetch failed: {e}")
                return None

        async def _get_technical():
            return technical_obj.to_summary() if technical_obj else None

        async def _get_bandarmology():
            try:
                from pulse.core.models import BrokerType

                bm_res = await bm_engine.analyze(ticker, days=days)
                if not bm_res:
                    return {}
                bandar_avg = getattr(bm_res, "bandar_avg", None) or stock.current_price
                dist_pct = ((stock.current_price - bandar_avg) / bandar_avg) * 100 if bandar_avg > 0 else 0.0

                top_b_list = []
                top_s_list = []

                # Ambil langsung dari hasil agregasi resmi BandarmologyResult
                if hasattr(bm_res, "top_buyers") and bm_res.top_buyers:
                    for b in bm_res.top_buyers[:5]:
                        val = getattr(b, "net_value", 0)
                        if val >= 0:
                            b_code = getattr(b, "broker_code", "")
                            b_name = getattr(b, "broker_name", "")
                            b_type = "Asing" if getattr(b, "broker_type", None) == BrokerType.ASING else ("Ritel" if b_code in ["XL", "YP", "PD", "XC", "NI"] else "Lokal")
                            desc = b_name if b_name else b_type
                            top_b_list.append(f"{b_code} ({desc}) +Rp {abs(val)/1e9:.2f}B")

                if hasattr(bm_res, "top_sellers") and bm_res.top_sellers:
                    for s in bm_res.top_sellers[:5]:
                        val = getattr(s, "net_value", 0)
                        if val <= 0:
                            s_code = getattr(s, "broker_code", "")
                            s_name = getattr(s, "broker_name", "")
                            s_type = "Asing" if getattr(s, "broker_type", None) == BrokerType.ASING else ("Ritel" if s_code in ["XL", "YP", "PD", "XC", "NI"] else "Lokal")
                            desc = s_name if s_name else s_type
                            top_s_list.append(f"{s_code} ({desc}) -Rp {abs(val)/1e9:.2f}B")

                if not top_b_list and getattr(bm_res, "most_consistent_buyer", None):
                    top_b_list = [f"{bm_res.most_consistent_buyer} (Akumulator)"]
                if not top_s_list and getattr(bm_res, "most_consistent_seller", None):
                    top_s_list = [f"{bm_res.most_consistent_seller} (Distributor)"]

                acc_phase = getattr(bm_res, "accumulation_phase", "ACCUMULATION")
                phase_str = acc_phase.value if hasattr(acc_phase, "value") else str(acc_phase)

                return {
                    "phase": phase_str,
                    "bandar_avg": round(float(bandar_avg), 2),
                    "distance_pct": round(float(dist_pct), 2),
                    "foreign_net": float(getattr(bm_res, "foreign_net_total", 0.0) or 0.0),
                    "top_buyers": top_b_list,
                    "top_sellers": top_s_list,
                    "concentration_cr3": round(float(getattr(bm_res, "cr3", 50.0) or 50.0), 2),
                    "days_analyzed": days,
                    "consistent_buyer": getattr(bm_res, "most_consistent_buyer", None),
                    "consistent_seller": getattr(bm_res, "most_consistent_seller", None),
                }
            except Exception as e:
                log.debug(f"Bandarmology fetch failed: {e}")
                return {}

        async def _get_fundamental():
            try:
                if sb_client.is_authenticated:
                    return await sb_client.get_key_ratios(ticker)
            except Exception as e:
                log.debug(f"Fundamental fetch failed: {e}")
            return None

        async def _get_sapta_dow():
            try:
                from pulse.core.analysis.dow_screener import DowPhaseScreener, DowPhase
                dow_screener = DowPhaseScreener(days=days)
                dow_res = await dow_screener.analyze_ticker(ticker, stock=stock, tech=technical_obj, df=df)
                if dow_res and getattr(dow_res, "phase", None):
                    grade_name = dow_res.grade.value if getattr(dow_res, "grade", None) else ""
                    if dow_res.phase == DowPhase.DISTRIBUTION:
                        phase_desc = f"Fase 3 - Distribusi ({grade_name or 'Distribusi Smart Money'})"
                        return phase_desc, 0.0
                    elif dow_res.phase == DowPhase.MARKDOWN:
                        phase_desc = f"Fase 4 - Markdown ({grade_name or 'Penurunan Tren'})"
                        return phase_desc, 0.0
                    elif dow_res.phase == DowPhase.MARKUP:
                        phase_desc = f"Fase 2 - Markup ({grade_name or 'Tren Naik'})"
                        return phase_desc, 80.0
                    elif dow_res.phase == DowPhase.ACCUMULATION:
                        phase_desc = f"Fase 1 - Akumulasi ({grade_name or 'Basis Senyap'})"
                        return phase_desc, 50.0

                sapta_res = await sapta_eng.analyze(ticker)
                if sapta_res:
                    sapta_score = getattr(sapta_res, "score", getattr(sapta_res, "sapta_score", 0.0))
                    status_raw = sapta_res.status.value.upper() if hasattr(sapta_res.status, "value") else str(sapta_res.status).upper()
                    if status_raw in ["ABAIKAN", "DISTRIBUSI"]:
                        phase_desc = "Fase 3 - Distribusi (Filter Anti-Distribusi)"
                    elif sapta_score >= 47.3 or status_raw == "PRE-MARKUP":
                        phase_desc = "Fase 2 - Pre-Markup (Low Risk Squeeze / Supply Absorption)"
                    elif sapta_score >= 34.5 or status_raw == "SIAP":
                        phase_desc = "Fase 2 - Pre-Markup / Siap (Pegas Tertekan)"
                    else:
                        phase_desc = "Fase 1 - Accumulation (Watchlist Senyap)"
                    return phase_desc, sapta_score
            except Exception as e:
                log.debug(f"Sapta Dow fetch failed: {e}")
            return None, None

        async def _get_trading_plan():
            try:
                from types import SimpleNamespace

                from pulse.core.orchestrator import PulseCoreOrchestrator

                # SSoT: deepdive memakai plan yang SAMA dengan price scale/chart.
                # Dulu di sini dipanggil generate() ke-2 tanpa konteks MTF/SMC,
                # sehingga SL/TP/entry-nya berbeda jauh dari overlay chart.
                state = await PulseCoreOrchestrator().get_orchestrated_ticker_state(
                    ticker, "3mo", style="swing", include_thesis=False,
                )
                raw = (state or {}).get("plan") or {}
                if not raw:
                    raise ValueError("plan orchestrator tidak tersedia")
                plan = SimpleNamespace(
                    entry_price=raw.get("entry_price"),
                    stop_loss=raw.get("stop_loss"),
                    stop_loss_percent=raw.get("stop_loss_pct"),
                    tp1=raw.get("tp1"),
                    tp1_percent=raw.get("tp1_pct"),
                    tp2=raw.get("tp2"),
                    tp2_percent=raw.get("tp2_pct"),
                    rr_ratio_tp1=raw.get("rr_ratio"),
                    trade_quality=raw.get("trade_quality"),
                    exit_tactical=raw.get("exit_tactical"),
                    notes=[],
                    execution_strategy=[],
                )
                if plan:
                    t_qual = getattr(plan, "trade_quality", "EXCELLENT")
                    qual_str = t_qual.value.upper() if hasattr(t_qual, "value") else str(t_qual).upper()
                    return {
                        "entry": plan.entry_price,
                        "entry_type": raw.get("entry_type") or "market",
                        "stop_loss": plan.stop_loss,
                        "stop_loss_percent": plan.stop_loss_percent,
                        "tp1": plan.tp1,
                        "tp1_percent": plan.tp1_percent,
                        "tp2": plan.tp2,
                        "tp2_percent": plan.tp2_percent,
                        "rr_ratio_tp1": plan.rr_ratio_tp1,
                        "trade_quality": qual_str,
                        "is_veto": (qual_str == "AVOID"),
                        "is_caution": (qual_str == "CAUTION"),
                        "exit_tactical": plan.exit_tactical,
                        "notes": plan.notes,
                        "execution_strategy": plan.execution_strategy,
                    }
            except Exception as e:
                log.debug(f"Trading plan fetch failed: {e}")
            return None

        async def _get_company_context():
            profile_text = ""
            news_items = []
            try:
                import ssl
                import urllib.parse
                import xml.etree.ElementTree as ET
                import yfinance as yf

                formatted_ticker = f"{ticker}.JK" if not ticker.endswith(".JK") else ticker
                
                def _fetch_yf_profile():
                    try:
                        t = yf.Ticker(formatted_ticker)
                        inf = t.info or {}
                        ind = inf.get("industry", "")
                        summ = inf.get("longBusinessSummary", "")
                        return ind, summ[:400]
                    except Exception:
                        return "", ""

                ind, summary = await asyncio.to_thread(_fetch_yf_profile)
                if summary:
                    profile_text = f"Industri: {ind}. Profil: {summary}"

                def _fetch_news():
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                    stk_name = stock.name if stock and stock.name else ticker
                    clean_name = stk_name.replace("PT ", "").replace(" Tbk", "").strip().split()[0] if stk_name else ""
                    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

                    # Query 1: Spesifik Corporate Action (M&A, rights issue, reverse/stock split, buyback, dividen, pengendali)
                    q1 = f"{ticker} (saham OR emiten) (akuisisi OR merger OR 'rights issue' OR 'stock split' OR 'reverse' OR buyback OR dividen OR pengendali OR divestasi OR rkab)"
                    url1 = f"https://news.google.com/rss/search?q={urllib.parse.quote(q1)}&hl=id&gl=ID&ceid=ID:id"
                    req1 = urllib.request.Request(url1, headers=headers)
                    matched = []
                    try:
                        with urllib.request.urlopen(req1, timeout=3.5, context=ctx) as resp:
                            tree = ET.fromstring(resp.read())
                            for it in tree.findall(".//item"):
                                title = it.find("title").text if it.find("title") is not None else ""
                                if ticker.lower() in title.lower() or (clean_name and clean_name.lower() in title.lower()):
                                    matched.append(title)
                                if len(matched) >= 4:
                                    break
                    except Exception as e:
                        log.debug(f"Targeted news fetch failed: {e}")

                    # Fallback jika query spesifik tidak menemukan artikel yang relevan
                    if not matched:
                        q2 = f"{ticker} saham {clean_name}".strip()
                        url2 = f"https://news.google.com/rss/search?q={urllib.parse.quote(q2)}&hl=id&gl=ID&ceid=ID:id"
                        req2 = urllib.request.Request(url2, headers=headers)
                        try:
                            with urllib.request.urlopen(req2, timeout=3.5, context=ctx) as resp:
                                tree = ET.fromstring(resp.read())
                                for it in tree.findall(".//item"):
                                    title = it.find("title").text if it.find("title") is not None else ""
                                    if ticker.lower() in title.lower() or (clean_name and clean_name.lower() in title.lower()):
                                        matched.append(title)
                                    if len(matched) >= 3:
                                        break
                        except Exception as e:
                            log.debug(f"Fallback news fetch failed: {e}")

                    return matched

                news_items = await asyncio.to_thread(_fetch_news)
            except Exception as e:
                log.debug(f"Company context fetch error: {e}")

            return {
                "profile": profile_text,
                "news": news_items,
            }

        # 5. EKSEKUSI PARALEL SERENTAK MENGGUNAKAN asyncio.gather()
        macro_context, technical, bandar_summary, fundamental, sapta_data, trading_plan, comp_context = await asyncio.gather(
            _get_macro(),
            _get_technical(),
            _get_bandarmology(),
            _get_fundamental(),
            _get_sapta_dow(),
            _get_trading_plan(),
            _get_company_context(),
        )

        dow_phase, sapta_score = sapta_data

        return {
            "stock": {
                "ticker": stock.ticker,
                "name": stock.name or ticker,
                "price": stock.current_price,
                "change": stock.change,
                "change_percent": stock.change_percent,
                "volume": stock.volume,
                "market_cap": stock.market_cap,
                "tier": tier_label,
                "sector": stock_sector,
            },
            "macro_context": macro_context,
            "valuation_archetype": val_archetype,
            "company_context": comp_context,
            "dow_phase": dow_phase or "Fase 2 - Pre-Markup",
            "sapta_score": sapta_score,
            "technical": technical,
            "bandarmology": bandar_summary,
            "fundamental": fundamental,
            "trading_plan": trading_plan,
            "kalman_atr": kalman_atr,
        }

    async def handle_analyze(self, args: str) -> str:
        """Analyze command handler."""
        if not args:
            return "Please specify a ticker. Usage: /analyze BBCA"

        ticker = args.strip().upper()
        data = await self._gather_analysis_data(ticker)
        if not data:
            return f"Could not fetch data for {ticker}"

        return await self._build_hybrid_analysis(ticker, data)

    async def _build_hybrid_analysis(self, ticker: str, data: dict) -> str:
        """
        Opsi 1: Hybrid Deterministic Template Engine
        - Menggabungkan kerangka matematis presisi tinggi dari Python dengan opini strategis ringkas AI (~100 kata).
        """
        stk = _safe_get(data, "stock", {}) or {}
        price = _safe_get(stk, "price", 0) or 0
        name = _safe_get(stk, "name", ticker) or ticker
        sector = _safe_get(stk, "sector", "Financial Services") or "Financial Services"
        tier = _safe_get(stk, "tier", "Mid-Cap") or "Mid-Cap"
        mcap_val = _safe_get(stk, "market_cap", 0) or 0
        mcap_str = f"Rp {mcap_val / 1e12:.2f} T" if mcap_val >= 1e12 else f"Rp {mcap_val / 1e9:.2f} M"

        # Trading Plan
        plan = _safe_get(data, "trading_plan", {}) or {}
        tp1 = _safe_get(plan, "tp1") or int(price * 1.10)
        tp2 = _safe_get(plan, "tp2") or int(price * 1.15)
        sl = _safe_get(plan, "stop_loss") or _safe_get(plan, "safe_sl") or int(price * 0.97)
        tp1_pct = _safe_get(plan, "tp1_percent") or (((tp1 - price) / price * 100) if price else 10.0)
        tp2_pct = _safe_get(plan, "tp2_percent") or (((tp2 - price) / price * 100) if price else 15.0)
        sl_pct = _safe_get(plan, "stop_loss_percent") or (((sl - price) / price * 100) if price else -3.0)
        rr = _safe_get(plan, "rr_ratio_tp1") or (abs(tp1_pct / sl_pct) if sl_pct else 2.5)

        # Bandarmology dengan Guardrail Anti-Logical Fallacy
        bm = _safe_get(data, "bandarmology", {}) or {}
        bandar_avg = _safe_get(bm, "bandar_avg") or _safe_get(bm, "bandar_avg_price") or price
        if price > 0 and (bandar_avg < price * 0.65 or bandar_avg > price * 1.35):
            bandar_avg = price
        dist_pct = ((price - bandar_avg) / bandar_avg * 100) if bandar_avg > 0 else 0.0

        cr3 = _safe_get(bm, "concentration_cr3") or _safe_get(bm, "cr3", 65.0) or 65.0
        ff_val = _safe_get(bm, "foreign_net") or _safe_get(bm, "foreign_flow_10d", 0.0) or 0.0
        top_buyers = _safe_get(bm, "top_buyers") or []
        top_sellers = _safe_get(bm, "top_sellers") or []
        buyer_detail = top_buyers[0] if top_buyers else "Institusi (Akumulator)"
        seller_detail = top_sellers[0] if top_sellers else "Ritel (Distributor)"
        
        # Ekstrak kode broker untuk narasi prompt & fallback
        buyer_code = buyer_detail.split()[0] if buyer_detail else "Institusi"
        seller_code = seller_detail.split()[0] if seller_detail else "Ritel"
        bm_status = "Akumulasi" if ff_val >= 0 else "Distribusi Terkontrol"

        # Dow Phase
        dow = _safe_get(data, "dow_phase", "Fase 2 - Pre-Markup") or "Fase 2 - Pre-Markup"
        dow_clean = dow.replace(" - ", " · ")

        # Guardrail Confluence Veto & Technical Checks
        tech = _safe_get(data, "technical", {}) or {}
        trend_val = _safe_get(tech, "Trend") or _safe_get(tech, "trend") or "Sideways"
        rsi = _safe_get(tech, "RSI") or _safe_get(tech, "rsi_14") or _safe_get(tech, "rsi", 58.0) or 58.0
        macd = _safe_get(tech, "MACD") or _safe_get(tech, "macd", 0.0) or 0.0
        cmf_val = _safe_get(tech, "CMF") or _safe_get(tech, "cmf_20")
        cmf_sig = _safe_get(tech, "CMF Signal") or _safe_get(tech, "cmf_signal", "")
        tech_veto = str(_safe_get(tech, "Confluence Veto", "") or _safe_get(tech, "confluence_veto", "")).upper()
        t_qual_str = str(_safe_get(plan, "trade_quality", "")).upper()

        is_veto = (t_qual_str == "AVOID") or (tech_veto == "AVOID") or bool(_safe_get(plan, "is_veto", False))
        is_caution = (t_qual_str == "CAUTION") or (tech_veto == "WARNING") or bool(_safe_get(plan, "is_caution", False))

        # Rekomendasi Resmi Deterministik — SATU sumber dengan Verdict Screener.
        # Fungsi murni di pulse.core.verdict_label dipakai juga oleh panel, jadi
        # "STRONG BUY" di /analyze dan di screener tidak boleh berbeda.
        from pulse.core.verdict_label import deepdive_recommendation

        k_data_early = _safe_get(data, "kalman_atr", {}) or {}
        decision = deepdive_recommendation(
            trade_quality=t_qual_str,
            confluence_veto=tech_veto,
            is_veto=is_veto,
            is_caution=is_caution,
            double_extreme_overbought=bool(k_data_early.get("double_extreme_overbought")),
            double_extreme_oversold=bool(k_data_early.get("double_extreme_oversold")),
            dow_phase=dow,
            foreign_net=ff_val,
            rr=rr,
        )
        recom = decision["recom"]
        is_avoid_mode = decision["is_avoid"]

        # Area Masuk Berbasis Fraksi Tick BEI / Level Exit Taktis jika Veto
        def get_tick(p: float) -> int:
            if p < 200: return 1
            elif p < 500: return 2
            elif p < 2000: return 5
            elif p < 5000: return 10
            else: return 25

        tick_sz = get_tick(price)
        plan_entry = _safe_get(plan, "entry") or price
        entry_type = str(_safe_get(plan, "entry_type") or "market").lower()
        if entry_type == "market":
            # Entry pasar: band ±2 tick menggambarkan area eksekusi (angka plan).
            entry_low = max(sl, plan_entry - (2 * tick_sz)) if plan_entry > 0 else sl
            entry_str = f"Rp {int(entry_low):,} – Rp {int(plan_entry):,}"
        else:
            entry_str = f"Rp {int(plan_entry):,} ({entry_type})"

        exit_tactical = _safe_get(plan, "exit_tactical", {}) or {}
        e1 = _safe_get(exit_tactical, "exit1") or int(price * 1.02)
        e2 = _safe_get(exit_tactical, "exit2") or int(price * 1.05)
        esl = _safe_get(exit_tactical, "emergency_sl") or sl
        esl_pct = _safe_get(exit_tactical, "emergency_sl_pct") or sl_pct

        if is_avoid_mode:
            sub_line_1 = f"• {dow_clean} · Mode Proteksi Modal (0 Lot) (CR3 {cr3:.1f}%)"
            sub_line_2 = f"> Exit/SOS: Rp {int(e1):,} – Rp {int(e2):,} · Emergency SL: Rp {int(esl):,} ({esl_pct:+.1f}%) · DILARANG BUKA POSISI BARU"
        else:
            sub_line_1 = f"• {dow_clean} (CR3 {cr3:.1f}%)"
            sub_line_2 = f"> In: {entry_str} · SL: Rp {sl:,} ({sl_pct:+.1f}%) · TP: Rp {tp1:,} ({tp1_pct:+.1f}%) · R:R 1:{rr:.1f}"

        # 1. Ekstrak Data Fundamental & Profil Valuasi Terlebih Dahulu
        fund = _safe_get(data, "fundamental", {}) or {}
        pe = _safe_get(fund, "pe_ratio", 0.0) or 0.0
        pbv = _safe_get(fund, "pb_ratio", 0.0) or 0.0
        roe = _safe_get(fund, "roe", 0.0) or 0.0
        npm = _safe_get(fund, "npm", 0.0) or 0.0
        der = _safe_get(fund, "debt_to_equity", 0.0) or 0.0
        div = _safe_get(fund, "dividend_yield", 0.0) or 0.0
        val_arch = _safe_get(data, "valuation_archetype", "Standard Valuation")

        # Susun Block Fundamental Ringkas (Tanpa Basa-Basi)
        fund_lines = []
        if pbv > 0 or pe > 0 or roe > 0:
            fund_lines.append(f"• Valuasi : PBV {pbv:.2f}x · PER {pe:.1f}x · ROE {roe:.1f}%")
        if der > 0 or npm > 0:
            fund_lines.append(f"• Neraca  : DER {der:.2f}x · Net Profit Margin {npm:.1f}%")
        if div > 0.5:
            fund_lines.append(f"• Dividen : Yield {div:.2f}%")

        fund_block = "\n".join(fund_lines) if fund_lines else "• Fundamental: Metrik neraca dan valuasi dalam rentang wajar."

        # Posisi Modal Bandar Deskripsi Nyata
        if dist_pct >= 0:
            bandar_note = f"Harga berada +{dist_pct:.1f}% di atas Modal Bandar Avg Rp {bandar_avg:,.1f}"
        else:
            bandar_note = f"Harga berada {dist_pct:.1f}% di bawah Modal Bandar Avg Rp {bandar_avg:,.1f} (Diskon Akumulasi)"

        # Fallback Catatan Kritis Berbasis Profil & Sektor (Format Header Tag + Italic Blockquote)
        if is_avoid_mode:
            catatan = (
                f"• *Status Fundamental* : ⚠️ SPEKULATIF / VALUE TRAP\n"
                f"> _Kapasitas laba tipis dan kebutuhan modal tinggi menciptakan ketidakseimbangan operasional serta ancaman dilusi masif._\n"
                f"• *Katalis Korporasi*  : 🔴 RISIKO DILUSI & DISTRIBUSI\n"
                f"> _Katalis aksi korporasi rentan dimanfaatkan smart money untuk exit sebelum kepastian suntikan modal terealisasi._\n"
                f"• *Status Pricing*     : 🔴 FULLY PRICED-IN / TAHAP AKHIR DISTRIBUSI\n"
                f"> _Penguasa barang terpantau melakukan distribusi terselubung memanfaatkan likuiditas spekulasi pasar (rawan sell-on-news)._\n"
                f"• *Sikap Taktis*       : ⛔ DILARANG BUKA POSISI BARU (MODE EXIT)\n"
                f"> _Alokasi 0 Lot (Proteksi Modal 100%). Bagi pemilik saham, Sell on Strength saat pullback ke Rp {int(e1):,}–{int(e2):,}; Emergency Cut Loss ketat jika breakdown Rp {int(esl):,}._"
            )
            default_risk_1 = f"⚠️ Indikator Money Flow mengonfirmasi aliran keluar masif (Massive Outflow) dari pelaku pasar utama."
            default_risk_2 = f"⚠️ Penembusan ke bawah level Rp {int(esl):,} mengonfirmasi kelanjutan fase distribusi menuju markdown agresif."
        elif "Bank" in sector or "Financial" in sector:
            if pbv > 0 and pbv < 1.0 and div >= 5.0:
                catatan = (
                    f"• *Status Fundamental* : UNDERVALUE / DIVIDEND PLAY\n"
                    f"> _PBV {pbv:.2f}x di bawah nilai buku dengan dividen defensif {div:.1f}%._\n"
                    f"• *Katalis Korporasi*  : DIVIDEN TUNAI JUMBO\n"
                    f"> _Yield dividen tinggi memperkuat batas bawah harga saham dari aksi jual spekulatif._\n"
                    f"• *Status Pricing*     : PARTIALLY PRICED-IN\n"
                    f"> _Pasar mulai merespons dividen, namun valuasi belum mencapai nilai buku historisnya._\n"
                    f"• *Sikap Taktis*       : AKUMULASI DI DEMAND ZONE\n"
                    f"> _Tolak kejar harga saat spread melebar. Narasi dividen gugur & tren berbalik ke markdown jika breakdown Rp {sl:,}._"
                )
            else:
                catatan = (
                    f"• *Status Fundamental* : GROWTH STOCK / COMPOUNDER\n"
                    f"> _Valuasi premium ditopang efisiensi dan ROE solid {roe:.1f}%._\n"
                    f"• *Katalis Korporasi*  : EKSPANSI ORGANIK\n"
                    f"> _Pertumbuhan kredit stabil dan kualitas aset terjaga._\n"
                    f"• *Status Pricing*     : PARTIALLY PRICED-IN\n"
                    f"> _Ekspektasi laba tinggi menuntut pembuktian kinerja kuartalan._\n"
                    f"• *Sikap Taktis*       : BUY ON WEAKNESS DI MODAL BANDAR\n"
                    f"> _Narasi pertumbuhan runtuh jika rasio NPL membengkak atau harga breakdown level Rp {sl:,}._"
                )
            default_risk_1 = f"⚠️ Likuiditas orderbook transaksi harian lebih selektif dibanding bank Big-4, rentan slippage saat rotasi modal."
            default_risk_2 = f"⚠️ Penutupan candle harian di bawah area support membatalkan struktur bullish higher low."
        elif "Energy" in sector or "Basic" in sector:
            catatan = (
                f"• *Status Fundamental* : GROWTH / TURNAROUND PLAY\n"
                f"> _Valuasi aset baru/cadangan tambang mendahului realisasi laba operasional._\n"
                f"• *Katalis Korporasi*  : M&A / PENGENDALI BARU & IUP TAMBANG\n"
                f"> _Potensi lonjakan produksi jangka menengah pasca-injeksi konsesi tambang baru._\n"
                f"• *Status Pricing*     : EARLY-TO-MID STAGE\n"
                f"> _Kenaikan harga baru merespons fase awal masuknya pengendali, belum fully priced-in._\n"
                f"• *Sikap Taktis*       : AKUMULASI DI MODAL BANDAR\n"
                f"> _Tolak FOMO berita. Narasi aksi korporasi runtuh & tren berbalik jika breakdown Rp {sl:,} atau penundaan aset._"
            )
            default_risk_1 = f"⚠️ Sensitivitas tinggi terhadap siklus harga komoditas acuan dan volume permintaan global."
            default_risk_2 = f"⚠️ Penutupan candle harian di bawah area support membatalkan struktur bullish higher low."
        else:
            catatan = (
                f"• *Status Fundamental* : GROWTH STOCK / MODERATE VALUE\n"
                f"> _Valuasi mencerminkan ekspektasi moderat dari konsensus pasar._\n"
                f"• *Katalis Korporasi*  : AKSI KORPORASI TERBATAS\n"
                f"> _Menunggu katalis ekspansi operasional atau penetrasi produk baru._\n"
                f"• *Status Pricing*     : FAIRLY PRICED-IN\n"
                f"> _Pergerakan harga selaras dengan tren historis rata-rata sektor._\n"
                f"• *Sikap Taktis*       : DISIPLIN DI DEMAND ZONE\n"
                f"> _Narasi gugur & konfirmasi pembalikan tren jika candle harian breakdown level harga Rp {sl:,}._"
            )
            default_risk_1 = f"⚠️ Penurunan volume perdagangan di bawah rata-rata 20 hari dapat memperlambat momentum breakout."
            default_risk_2 = f"⚠️ Penutupan candle harian di bawah area support membatalkan struktur bullish higher low."

        hidden_risks = [default_risk_1, default_risk_2]
        analisis_aliran = f"Serapan modal institusi {buyer_code} mengakumulasi posisi dari distribusi {seller_code} di sekitar level modal bandar."

        # Ekstrak Konteks Bisnis & Berita Terbaru
        ctx_data = _safe_get(data, "company_context", {}) or {}
        company_profile = _safe_get(ctx_data, "profile", "") or ""
        company_news = _safe_get(ctx_data, "news", []) or []
        news_block = "\n".join([f"  * {n}" for n in company_news]) if company_news else "  * Tidak ada berita korporasi terdeteksi."

        # Blok Tambahan Jika Confluence Veto Aktif
        cmf_disp_str = f"{cmf_val:+.2f}" if cmf_val is not None else "N/A"
        veto_prompt_directive = ""
        if is_avoid_mode:
            veto_prompt_directive = f"""
🚨 PERINGATAN KERAS GUARDRAIL CONFLUENCE VETO & DISTRIBUSI (MODE EXIT / 0 LOT):
- Status Keputusan Resmi: ⛔ AVOID (0 LOT) — Pembelian DIBLOKIR oleh Guardrail Veto.
- Deteksi Risiko: Terjadi distribusi masif smart money (CMF Outflow {cmf_disp_str}, Divergensi Bearish, atau Fase Distribusi Dow).
- MANDAT KHUSUS AI UNTUK SIKAP TAKTIS & NARASI:
  * SIKAP TAKTIS WAJIB: ⛔ DILARANG BUKA POSISI BARU / MODE PROTEKSI MODAL & EXIT.
  * DILARANG KERAS menyarankan 'Akumulasi', 'Buy on Weakness', 'Cicil Beli', atau 'Haka'.
  * Bagi pemilik saham: Instruksikan Sell on Strength (SOS) pada saat harga retest/pullback ke Rp {int(e1):,}–Rp {int(e2):,} dan pasang Emergency Cut Loss jika tembus level Rp {int(esl):,}.
  * Bagi yang belum punya: Alokasi 0 Lot, proteksi modal 100%, disiplin menunggu struktur akumulasi baru.
  * STATUS PRICING: Tandai sebagai [FULLY PRICED-IN] atau [RISIKO PUCUK DISTRIBUSI].
"""

        # 2. AI Prompt Kritis Berjiwa soul.md (Suhu 0.70 — Format Dua Tingkat Header + Blockquote)
        focused_prompt = f"""Kamu adalah Chief Investment Officer (CIO) / Senior Portfolio Desk Head institusional pasar modal Indonesia (BEI), dengan filosofi soul.md: SKEPTISISME FORENSIK TINGGI, SANGAT EFISIEN, ZERO-NOISE, dan ANTI-CHEERLEADING.

DATA PASAR & METRIK AKTUAL:
- Emiten: {ticker} ({name}) | Sektor: {sector} | Kategori: [{tier} · {val_arch}]
- Harga: Rp {price:,} | Dow Phase: {dow} | Status Flow: {bm_status}
- Modal Bandar: Rp {bandar_avg:,.1f} ({bandar_note})
- Akumulator Utama: {buyer_detail}
- Distributor Utama: {seller_detail}
- Foreign Flow 10-Sesi: {'NET BUY' if ff_val >= 0 else 'NET SELL'} Rp {abs(ff_val)/1e9:.2f} Miliar | CR3: {cr3:.1f}%
- Money Flow / CMF: CMF {cmf_disp_str} ({cmf_sig or 'Net Flow'}) | Trend: {trend_val}
- Valuasi & Metrik Laba: PBV {pbv:.2f}x | PER {pe:.1f}x | ROE {roe:.1f}% | NPM {npm:.1f}% | Div Yield {div:.2f}%
- Kalman-ATR Dynamic: Fair Value Rp {_safe_get(data, 'kalman_atr', {}).get('kalman_fair_value', 0):,.0f} | Stretch {_safe_get(data, 'kalman_atr', {}).get('stretch_pct', 0):+.2f}% | Regime: {_safe_get(data, 'kalman_atr', {}).get('regime', 'NORMAL')}
- Intraday Churning Alert: {'YA (Rawan Distribusi di Pucuk!)' if _safe_get(data, 'kalman_atr', {}).get('churning_warning') else 'TIDAK'}
- Harga Pembalikan Tren (Invalidasi / Safe SL): Rp {sl:,} ({sl_pct:+.2f}%)
{veto_prompt_directive}
FAKTA BISNIS & BERITA/AKSI KORPORASI TERBARU:
- Profil Bisnis/Transformasi: {company_profile or 'Holding / Operasional Terbuka'}
- Headline Berita Aksi Korporasi Terkini:
{news_block}

MANDAT SKEPTIS & EFISIENSI OUTPUT (WAJIB DIPATUHI):
1. WAJIB MENGGALI AKSI KORPORASI & STATUS PRICING (ANTI-PUCUK TRAP):
   - Teliti potensi aksi korporasi:
     * Rights Issue / Private Placement: evaluasi efek dilusi vs suntikan modal ekspansi / restrukturisasi utang.
     * Reverse Stock Split: waspada risiko penurunan harga lanjutan vs pemenuhan regulasi batas harga.
     * Stock Split: perluasan likuiditas ritel vs tidak mengubah nilai fundamental.
     * M&A / Akuisisi / Pergantian Pengendali Baru: valuasi potensi injeksi aset produktif vs ketidakpastian sinergi.
     * Buyback / Dividen Jumbo: dukungan batas bawah harga vs risiko dividend trap.
   - UJI APAKAH HARGA SAAT INI SUDAH PRICE-IN DENGAN AKSI M&A / KORPORASI TERSEBUT:
     * Jika harga sudah melonjak signifikan mendahului atau bersamaan dengan rilis berita, tandai [FULLY PRICED-IN (RISIKO PUCUK)] dan beri peringatan keras agar trader TIDAK mengejar beli di pucuk (fomo buy at the top / rawan sell on news).
     * Jika harga masih di area basis akumulasi / dekat modal bandar, tandai [EARLY STAGE] atau [PARTIALLY PRICED-IN].
2. CATATAN EKSEKUTIF WAJIB FORMAT 2-BARIS (Header Bullet + Blockquote Penjelasan Miring):
   Setiap poin persis 2 baris (tanpa baris kosong tambahan di antara poin):
   Baris 1: Header + Tag Vonis Ringkas
   Baris 2: Simbol `> ` diikuti penjelasan tajam 1-2 kalimat padat.
3. ANALISIS ALIRAN (Maksimal 1 kalimat lugas):
   - Dekonstruksi motif serapan modal institusi {buyer_code} vs distribusi {seller_code}.
4. RISIKO KRITIS (2 poin singkat berbobot):
   - ⚠️ [Risiko struktural bisnis / regulasi / pergantian pengendali terburuk emiten]
   - ⚠️ [Pemicu konfirmasi bandar berbalik mendistribusikan barang]
5. BAHASA & ALFABET (WAJIB): Wajib 100% Bahasa Indonesia baku dan HANYA gunakan alfabet Latin standar. DILARANG KERAS menggunakan alfabet Cyrillic, Rusia, atau karakter asing non-Latin.

FORMAT OUTPUT WAJIB PERSIS SEPERTI INI (SANGAT RINGKAS, TEPAT, TANPA BULLET/DASH BERLEBIH):
[CATATAN_EKSEKUTIF]
• Status Fundamental : ⚠️ SPEKULATIF (atau 🔴 VALUE TRAP / 🟢 UNDERVALUE)
> (Penjelasan kritis dan alasan fundamental mendalam tanpa pengulangan rasio)
• Katalis Korporasi  : 🔴 DILUSI BERAT [EARLY STAGE] (atau jenis aksi korporasi riil)
> (Gambaran potensi dampak dan risiko dilusi / injeksi aset ke emiten)
• Status Pricing     : 🟡 PARTIALLY PRICED-IN (atau 🔴 FULLY PRICED-IN / 🟢 UNPRICED)
> (Evaluasi apakah sudah priced-in dan risiko aksi pucuk sell on news)
• Sikap Taktis       : ⚡ HOLD / AVERAGING DOWN DARI RP {price:,} (Instruksi eksekusi modal disiplin)
> (Indikasi peruntuh narasi dan level harga pembalikan tren jika tembus Rp {sl:,})

[ANALISIS_ALIRAN]
(Teks analisis aliran dana 1 kalimat lugas)

[RISIKO_KRITIS]
- ⚠️ (Risiko struktural)
- ⚠️ (Pemicu pembatalan)
"""

        try:
            raw_ai = await self.app.ai_client.chat(
                message=focused_prompt,
                use_history=False,
                temperature=0.70,
                max_tokens=6144  # headroom untuk template 4 blok + reasoning hy4-flash
            )
            if "[CATATAN_EKSEKUTIF]" in raw_ai and "[ANALISIS_ALIRAN]" in raw_ai:
                p1 = raw_ai.split("[ANALISIS_ALIRAN]")
                c_text = p1[0].replace("[CATATAN_EKSEKUTIF]", "").strip()
                if c_text and not any(cliche in c_text.lower() for cliche in ["stabilitas sektor keuangan", "pertumbuhan kredit yang positif"]):
                    raw_lines = [ln.strip() for ln in c_text.split("\n") if ln.strip()]
                    formatted_blocks = []
                    current_header = ""
                    current_quote = ""

                    for ln in raw_lines:
                        if ln.startswith("•") or (":" in ln and any(k in ln for k in ["Status Fundamental", "Katalis Korporasi", "Status Pricing", "Sikap Taktis"])):
                            if current_header:
                                q_clean = current_quote.strip().strip("_").strip()
                                if q_clean:
                                    formatted_blocks.append(f"{current_header}\n> _{q_clean}_")
                                else:
                                    formatted_blocks.append(current_header)
                                current_quote = ""

                            clean_header = ln.lstrip("> ").strip()
                            if not clean_header.startswith("•"):
                                clean_header = f"• {clean_header}"
                            
                            # Format tebal label jika belum dan bersihkan trailing bullet/dots
                            if ":" in clean_header:
                                parts = clean_header.split(":", 1)
                                tag_lbl = parts[0].replace("•", "").strip()
                                tag_val = parts[1].strip().rstrip(" ·•-").strip()
                                clean_header = f"• *{tag_lbl}* : {tag_val}"

                            # Jika model AI menggabungkan header & deskripsi dalam 1 baris via '·'
                            if "·" in clean_header and not any(ln.strip().startswith(">") for ln in raw_lines):
                                h_parts = clean_header.split("·", 1)
                                current_header = h_parts[0].strip()
                                current_quote = h_parts[1].strip()
                            else:
                                current_header = clean_header
                        elif ln.startswith(">"):
                            clean_q = ln.lstrip("> ").strip().strip("_").strip()
                            if current_quote:
                                current_quote += f" {clean_q}"
                            else:
                                current_quote = clean_q
                        else:
                            clean_extra = ln.strip().strip("_").strip()
                            if current_quote:
                                current_quote += f" {clean_extra}"
                            elif current_header:
                                current_quote = clean_extra
                            else:
                                formatted_blocks.append(ln)

                    if current_header:
                        q_clean = current_quote.strip().strip("_").strip()
                        if q_clean:
                            formatted_blocks.append(f"{current_header}\n> _{q_clean}_")
                        else:
                            formatted_blocks.append(current_header)

                    if formatted_blocks:
                        # Fail-safe anti-kontradiksi untuk Sikap Taktis saat Veto aktif
                        if is_avoid_mode:
                            safe_blocks = []
                            for b in formatted_blocks:
                                if "Sikap Taktis" in b and any(w in b.lower() for w in ["buy", "akumulasi", "haka", "cicil"]):
                                    safe_blocks.append(
                                        f"• *Sikap Taktis* : ⛔ DILARANG BUKA POSISI BARU (MODE EXIT)\n"
                                        f"> _Alokasi 0 Lot (Proteksi Modal 100%). Bagi pemilik saham, manfaatkan pantulan untuk Sell on Strength ke Rp {int(e1):,}–{int(e2):,}; Emergency Cut Loss ketat jika breakdown Rp {int(esl):,}._"
                                    )
                                else:
                                    safe_blocks.append(b)
                            catatan = "\n".join(safe_blocks)
                        else:
                            catatan = "\n".join(formatted_blocks)

                p2 = p1[1].split("[RISIKO_KRITIS]")
                analisis_parsed = p2[0].strip()
                if "*(Catatan:" in analisis_parsed:
                    analisis_parsed = analisis_parsed.split("*(Catatan:")[0].strip()
                if analisis_parsed:
                    analisis_aliran = analisis_parsed
                if len(p2) > 1:
                    r_lines = [r.strip() for r in p2[1].strip().split("\n") if r.strip()]
                    valid_risks = [r for r in r_lines if not any(w in r.lower() for w in ["penurunan harga di bawah level", "pemicu invalidasi jika harga"])]
                    if valid_risks:
                        hidden_risks = valid_risks[:2]
        except Exception as e:
            log.warning(f"Hybrid AI synthesis fallback: {e}")

        # 3. Assemble Master Document Sangat Padat & Breathable (1 Layar WhatsApp / Mobile Friendly)
        fund_inline = (
            fund_block
            .replace("• Valuasi : ", "")
            .replace("• Neraca  : ", "")
            .replace("• Dividen : ", "")
            .replace("• ", "")
            .replace("\n", " · ")
        )
        clean_risks = [r.replace("⚠️", "").lstrip("- ").strip() for r in hidden_risks[:2]]

        def _extract_brief_broker(item_str: str, default: str) -> str:
            if not item_str:
                return default
            parts = item_str.strip().split()
            if len(parts) >= 2 and len(parts[0]) <= 3:
                code = parts[0]
                if len(parts) >= 3 and parts[-2] in ["+Rp", "-Rp"]:
                    return f"{code} {parts[-2]}{parts[-1]}"
                elif "+Rp" in parts[-1] or "-Rp" in parts[-1]:
                    return f"{code} {parts[-1]}"
                elif "B" in parts[-1] or "M" in parts[-1]:
                    return f"{code} {parts[-1]}"
            return item_str

        buyer_brief = _extract_brief_broker(buyer_detail, buyer_code)
        seller_brief = _extract_brief_broker(seller_detail, seller_code)
        days = _safe_get(bm, "days_analyzed", 10) or 10

        k_data = _safe_get(data, "kalman_atr", {}) or {}
        k_fv = k_data.get("kalman_fair_value", 0)
        k_str = k_data.get("stretch_pct", 0)
        k_str_info = f" · Kalman FV Rp {k_fv:,.0f} ({k_str:+.1f}%)" if k_fv > 0 else ""

        # Baris Teknikal Dinamis & Bersih dari Hardcode
        if is_avoid_mode:
            cmf_str = f" · CMF {cmf_val:+.2f} ({cmf_sig or 'Massive Outflow'})" if cmf_val is not None else ""
            teknikal_line = f"_{trend_val}_{cmf_str}{k_str_info} · RSI {rsi:.1f} · MACD {macd:+.2f} · ⛔ CONFLUENCE VETO"
        else:
            cmf_str = f" · CMF {cmf_val:+.2f}" if cmf_val is not None else ""
            teknikal_line = f"_{trend_val}_{cmf_str}{k_str_info} · RSI {rsi:.1f} · MACD {macd:+.2f}"

        # Prioritaskan peringatan Double Extremity / Churning / Climax pada risiko kritis jika aktif
        if k_data.get("double_extreme_oversold") and k_data.get("double_extreme_oversold_reason"):
            clean_risks.insert(0, k_data.get("double_extreme_oversold_reason"))
        elif k_data.get("double_extreme_overbought") and k_data.get("double_extreme_overbought_reason"):
            clean_risks.insert(0, k_data.get("double_extreme_overbought_reason"))
        elif k_data.get("churning_warning") and k_data.get("churning_reason"):
            clean_risks.insert(0, k_data.get("churning_reason"))
        elif k_data.get("climax_oversold_warning") and k_data.get("climax_reason"):
            clean_risks.insert(0, k_data.get("climax_reason"))

        report = f"""─── FIOS Deepdive : {ticker} (Rp {price:,} · {tier} {sector}) ───

🏁 KEPUTUSAN : *{recom}* 
{sub_line_1}
{sub_line_2}

─── CATATAN EKSEKUTIF ─
{catatan}
─── SMART MONEY & FLOW ─
> *Aliran Dana* : _Net Flow Rp {abs(ff_val)/1e9:.2f}B ({days} sesi)_ · {buyer_brief} vs {seller_brief}
> *Motif Flow*  : _{analisis_aliran}_
> *Valuasi*    : {fund_inline}
─── TEKNIKAL & RISIKO KRITIS ─
• *Teknikal*  : {teknikal_line}
> ⚠️ _{clean_risks[0]}_
> ⚠️ _{clean_risks[1] if len(clean_risks) > 1 else 'Waspadai pembalikan arah flow akumulator.'}_

─── fios · market intelligence, without the noise ───"""

        return report

    async def handle_analyze_stream(self, ticker: str):
        """Streaming generator for /analyze command."""
        data = await self._gather_analysis_data(ticker)
        if not data:
            yield f"Emiten `{ticker}` tidak ditemukan. Pastikan kode ticker 4 huruf benar."
            return

        full_report = await self._build_hybrid_analysis(ticker, data)

        # Stream chunk by chunk (simulate fluid typing stream)
        sections = full_report.split("\n\n")
        for i, sec in enumerate(sections):
            if i > 0:
                yield "\n\n"
            yield sec
            await asyncio.sleep(0.02)

    async def handle_fundamental(self, args: str) -> str:
        """Fundamental analysis command handler."""
        if not args:
            return "Please specify a ticker. Usage: /fundamental BBCA"

        ticker = args.strip().upper()

        from pulse.core.analysis.fundamental import FundamentalAnalyzer

        analyzer = FundamentalAnalyzer()
        data = await analyzer.analyze(ticker)

        if not data:
            return f"Could not fetch fundamental data for {ticker}"

        summary = analyzer.get_summary(data)
        score_data = analyzer.score_valuation(data)

        lines = [f"Fundamental Analysis: {ticker}\n"]
        lines.append(f"Valuation Score: {score_data['score']}/100\n")

        current_category = ""
        for item in summary:
            if item["category"] != current_category:
                current_category = item["category"]
                lines.append(f"\n{current_category}")

            status = f" ({item['status']})" if item.get("status") else ""
            lines.append(f"  {item['name']}: {item['value']}{status}")

        return "\n".join(lines)
