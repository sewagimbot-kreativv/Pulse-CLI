"""
Pulse Core Global Orchestrator
Market Intelligence Without The Noise

Mengintegrasikan seluruh engine analitis (Technical, Kalman-ATR, Dow Phase, Trading Plan,
Bandarmology 10D, Whale Order Flow, dan CIO Executive Thesis) ke dalam satu pipeline
orkestrasi global yang cepat, bebas noise, hemat network I/O, dan terpadu.

DOKTRIN ARSITEKTUR: "Calculate Once, Consume Everywhere" (Single Source of Truth / OneData)
- Fetch network (Stock info & Historical DataFrame) dieksekusi tepat 1x.
- Indikator Teknikal, Kalman-ATR, Bandarmology, dan Whale dihitung tepat 1x di level Orchestrator.
- Hasil sintesis diekstrak menjadi Executive Verdict harmonis tanpa kontradiksi antarmuka.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from pulse.ai.client import AIClient
from pulse.core.analysis.bandarmology.engine import BandarmologyEngine
from pulse.core.analysis.dow.screener import DowPhaseScreener
from pulse.core.analysis.dow.telemetry_contract import build_dow_telemetry
from pulse.core.analysis.intraday_whale_proxy import analyze_intraday_whale
from pulse.core.analysis.kalman import calculate_kalman_atr_corridor
from pulse.core.analysis.mtf import build_mtf_context, resample_4h
from pulse.core.analysis.regime import build_disclaimer, build_regime_context
from pulse.core.analysis.relative_strength import compute_relative_strength
from pulse.core.analysis.rsi_warning import build_rsi_high_warning
from pulse.core.analysis.smc import build_smc_execution_context
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.core.analysis.volume_flow import analyze_volume_flow
from pulse.core.analysis.vpd_series import vpd_payload_from_df
from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.decision_gate import build_decision_gate
from pulse.core.trading_plan import TradingPlanGenerator
from pulse.utils.logger import get_logger

log = get_logger(__name__)


def evaluate_volume_confirmation(
    technical: Any,
    master_phase: str,
    master_action: str,
) -> dict[str, Any]:
    """Konfirmasi partisipasi volume sebagai *soft modifier* pada Master Verdict.

    Doktrin: volume TIDAK PERNAH mem-veto keputusan. Volume hanya menggeser
    angka keyakinan (confidence) dan menambahkan catatan naratif, sehingga
    sinyal harga yang belum didukung partisipasi pasar tetap terbaca sebagai
    "belum terkonfirmasi" alih-alih langsung dibatalkan.

    Aturan penilaian:
      - CONFIRMED   : volume_ratio >= 1.3x dan tidak ada divergensi OBV  -> +delta
      - NETRAL      : 0.8x - 1.3x                                       -> 0
      - UNCONFIRMED : volume_ratio < 0.8x atau OBV bearish divergence   -> -delta

    Guardrail:
      - Hanya fase bullish (MARKUP / ACCUMULATION) yang dinilai. Fase
        MARKDOWN / DISTRIBUTION sudah dipenalti lewat flow_index; jangan
        dihukum dua kali.
      - Pullback sehat ber-volume kering dikecualikan: pada konteks itu volume
        kering justru konfirmasi suplai habis (lihat dow/rules.py), bukan
        pelemahan.
      - Aksi AVOID / EXIT / CASH / SELL / STOP tidak pernah diberi penalti
        tambahan karena konsistensi narasi.

    Mengembalikan dict siap-pakai untuk payload `verdict.volume_confirmation`.
    """
    phase_u = str(master_phase or "").upper()
    action_u = str(master_action or "").upper()

    # Nilai default: engine tidak menghukum bila data volume tidak tersedia.
    result: dict[str, Any] = {
        "state": "NETRAL",
        "label": "Volume Netral (Data Tidak Cukup)",
        "volume_ratio": None,
        "volume_spike": None,
        "obv_trend": None,
        "cmf_signal": None,
        "confidence_delta": 0,
        "is_applicable": False,
        "note": None,
    }

    if technical is None:
        return result

    v_ratio_raw = getattr(technical, "volume_ratio", None)
    try:
        v_ratio = float(v_ratio_raw) if v_ratio_raw is not None else None
    except (TypeError, ValueError):
        v_ratio = None

    obv_trend = getattr(technical, "obv_trend", None) or None
    result["volume_ratio"] = v_ratio
    result["volume_spike"] = getattr(technical, "volume_spike", None)
    result["obv_trend"] = obv_trend
    result["cmf_signal"] = getattr(technical, "cmf_signal", None)

    if v_ratio is None:
        return result

    is_bullish_phase = ("MARKUP" in phase_u) or ("ACCUMULATION" in phase_u)
    is_bearish_action = any(
        word in action_u for word in ("AVOID", "EXIT", "CASH", "SELL", "STOP")
    )
    is_dry_pullback = bool(getattr(technical, "is_healthy_pullback", False)) and v_ratio < 0.8

    # Fase bearish: confidence sudah dihitung dari flow_index, tidak dihukum ulang.
    if not is_bullish_phase:
        result["label"] = "Volume Tidak Dinilai (Fase Bearish)"
        result["note"] = "Fase MARKDOWN/DISTRIBUTION sudah dipenalti lewat flow index."
        return result

    if is_bearish_action:
        result["label"] = "Volume Tidak Dinilai (Aksi Exit)"
        result["note"] = "Aksi AVOID/EXIT tidak memerlukan konfirmasi volume."
        return result

    result["is_applicable"] = True

    obv_bearish = bool(obv_trend) and (
        "Bearish Divergence" in str(obv_trend) or "Outflow" in str(obv_trend)
    )

    if is_dry_pullback:
        result.update({
            "state": "NETRAL",
            "label": f"Volume Kering Wajar (Pullback Sehat {v_ratio:.2f}x)",
            "confidence_delta": 0,
            "note": "Volume kering saat pullback sehat = suplai habis, bukan pelemahan.",
        })
        return result

    if v_ratio >= 1.3 and not obv_bearish:
        delta = 8 if v_ratio >= 2.0 and not obv_bearish else 5
        result.update({
            "state": "CONFIRMED",
            "label": f"Partisipasi Terkonfirmasi ({v_ratio:.2f}x)",
            "confidence_delta": delta,
            "note": (
                f"Volume {v_ratio:.2f}x rata-rata 20 hari dan OBV mendukung "
                f"({obv_trend or 'netral'})."
            ),
        })
        return result

    if v_ratio < 0.8 or (obv_bearish and v_ratio < 1.3):
        # Volume kering tidak boleh mem-veto: hanya mengurangi keyakinan.
        # OBV outflow pada volume TINGGI (>=1.3x) tidak dihukum karena itu
        # gejala distribusi yang sudah ditangani gate struktural, bukan
        # "kenaikan tanpa partisipasi" yang jadi fokus modul ini.
        delta = -10 if (v_ratio < 0.8 and obv_bearish) else -5
        reasons = []
        if v_ratio < 0.8:
            reasons.append(f"volume kering ({v_ratio:.2f}x)")
        if obv_bearish:
            reasons.append(f"OBV {obv_trend}")
        result.update({
            "state": "UNCONFIRMED",
            "label": f"Partisipasi Belum Terkonfirmasi ({v_ratio:.2f}x)",
            "confidence_delta": delta,
            "note": (
                "Kenaikan harga belum didukung partisipasi volume: "
                + "; ".join(reasons)
                + ". Aksi tidak diveto — tunggu letupan volume untuk konfirmasi."
            ),
        })
        return result

    if obv_bearish and v_ratio >= 1.3:
        # Volume tinggi namun OBV divergen/outflow: sinyal campuran.
        # Tidak diberi bonus keyakinan, tidak juga dihukum (gate struktural
        # yang menangani distribusi berbasis volume).
        result.update({
            "state": "NETRAL",
            "label": f"Volume Tinggi, OBV Divergen ({v_ratio:.2f}x)",
            "confidence_delta": 0,
            "note": (
                f"Volume {v_ratio:.2f}x tinggi tetapi OBV {obv_trend}; "
                "sinyal campuran — tanpa bonus maupun penalti keyakinan."
            ),
        })
        return result

    result.update({
        "state": "NETRAL",
        "label": f"Volume Normal ({v_ratio:.2f}x)",
        "confidence_delta": 0,
    })
    return result


def apply_volume_confidence(
    unified_confidence: int,
    volume_confirmation: dict[str, Any],
    floor: int = 40,
    ceiling: int = 95,
) -> int:
    """Terapkan delta konfirmasi volume ke confidence, dengan batas aman.

    Penalti dibatasi agar volume tidak pernah menurunkan keyakinan sampai
    level AVOID secara artifisial (soft modifier, bukan veto terselubung).
    """
    try:
        delta = int(volume_confirmation.get("confidence_delta") or 0)
    except (TypeError, ValueError):
        delta = 0
    if delta == 0:
        return unified_confidence
    adjusted = int(unified_confidence) + delta
    return max(floor, min(ceiling, adjusted))


def apply_kalman_veto_release(
    master_phase: str, master_action: str, kalman_release: bool,
    mtf_bear_regime: bool = False,  # kompatibilitas: tidak lagi memblokir release
) -> tuple[str, str]:
    """Reclaim Kalman HANYA mencabut warning regime, BUKAN veto struktural.

    Koreksi atas DECISIONS §12 (audit 2026-11, C2): `price >= FV*0.995`
    terlalu lemah untuk mengubah MARKDOWN/AVOID menjadi ACCUMULATE. Fase dan
    aksi struktural dikembalikan apa adanya; `kalman_release` tetap dibawa di
    payload sebagai konteks untuk UI/decision gate.
    """
    return master_phase, master_action



class PulseCoreOrchestrator:
    """
    Central Backend Orchestrator for unified market intelligence.
    Menerapkan doktrin Single Source of Truth & OneData Consume Everywhere.
    """

    # Benchmark IHSG bersifat sesi/harian — cukup di-fetch sekali per proses.
    _benchmark_cache: dict[str, Any] = {}

    async def _get_benchmark_frames(self) -> tuple[Any, Any]:
        """Ambil IHSG 1D + 15m sekali per jam (E8/E18: Calculate Once + TTL)."""
        from datetime import datetime

        # E18: cache per jam, bukan per hari — sesi volatile tetap segar tanpa
        # mengubah doktrin Calculate Once di dalam satu siklus scan.
        key = datetime.now().strftime("%Y-%m-%d:%H")
        cached = self._benchmark_cache.get(key)
        if cached is not None:
            return cached
        daily = await asyncio.to_thread(self.fetcher.get_history_df, "IHSG", "6mo")
        try:
            intraday = await asyncio.to_thread(
                self.fetcher.get_intraday_df, "IHSG", "60d", "15m"
            )
        except Exception as e:
            log.debug(f"Benchmark IHSG 15m tidak tersedia: {e}")
            intraday = None
        result = (daily, intraday)
        self._benchmark_cache[key] = result
        return result

    def __init__(self):
        self.fetcher = YFinanceFetcher()
        self.tech_analyzer = TechnicalAnalyzer()
        self.dow_screener = DowPhaseScreener()
        self.plan_generator = TradingPlanGenerator()
        self.bandar_engine = BandarmologyEngine()
        self.ai_client = AIClient()

    async def get_orchestrated_ticker_state(
        self, ticker: str, period: str = "6mo", df: Any = None,
        df_15m: Any = None, style: str = "swing",
        include_thesis: bool = True,
    ) -> dict[str, Any]:
        """
        Orkestrasi terpadu saham, teknikal, Kalman-ATR corridor, dow phase, bandarmology 10D,
        whale order flow, dan trading plan dalam satu payload OneData Consume Everywhere.
        """
        ticker = ticker.upper().strip()

        # =========================================================================
        # 1. FETCH ONCE: Ambil Stock Info dan Historical DataFrame OHLCV (1x I/O)
        # =========================================================================
        stock = await self.fetcher.fetch_stock(ticker)
        if not stock:
            return {"success": False, "error": f"Saham {ticker} tidak ditemukan"}

        df = df if df is not None else self.fetcher.get_history_df(ticker, period=period)
        if df is None or df.empty:
            return {"success": False, "error": f"Data historis untuk {ticker} tidak tersedia"}

        # Data 15m diambil tepat 1x (bila caller tidak menyediakan) dan dipakai
        # bersama oleh resolver MTF, gate SMC, jurnal, dan overlay plan.
        if df_15m is None:
            try:
                fetch_intraday = getattr(self.fetcher, "get_intraday_df", None)
                if fetch_intraday:
                    df_15m = await asyncio.to_thread(fetch_intraday, ticker, "60d", "15m")
            except Exception as e:
                log.debug(f"Intraday 15m tidak tersedia untuk {ticker}: {e}")

        # Satu snapshot: harga & perubahan diambil dari DataFrame yang SAMA
        # dengan indikator. `stock` tetap dipakai untuk identitas/market cap.
        curr_price = float(stock.current_price or 0.0)
        change_pct_eff = stock.change_percent
        if df is not None and not df.empty and "close" in df.columns:
            _last_close = float(df["close"].iloc[-1])
            if _last_close > 0:
                curr_price = _last_close
                if len(df) >= 2:
                    _prev_close = float(df["close"].iloc[-2])
                    if _prev_close > 0:
                        change_pct_eff = (curr_price - _prev_close) / _prev_close * 100.0

        # =========================================================================
        # 2. CALCULATE ONCE: Technical Indicators & Kalman-ATR Dynamic Corridor
        # =========================================================================
        technical = await self.tech_analyzer.analyze(ticker, df=df)

        # Run 3: satu volume-flow kanonik dihitung sekali pada TF operasional
        # (15m bila tersedia), lalu dikonsumsi summary/UI tanpa hitung ulang.
        try:
            vf_source = df_15m if (df_15m is not None and not df_15m.empty) else df
            volume_flow = analyze_volume_flow(
                vf_source,
                is_heavy_dump=bool(getattr(technical, "is_heavy_dump", False)),
                is_healthy_pullback=bool(getattr(technical, "is_healthy_pullback", False)),
            )
            # Satu hitung deret divergensi + event high-kering pada TF operasional.
            # Salin dari memo `_FLOW_CACHE` agar tidak memutasi objek bersama.
            volume_flow = dict(volume_flow)
            vpd_payload = vpd_payload_from_df(vf_source)
            # Jangan ekspos key kosong: deret butuh >=20 bar pada TF operasional.
            if vpd_payload.get("series"):
                volume_flow.update(vpd_payload)
        except Exception as e:
            log.debug(f"Volume flow tidak tersedia untuk {ticker}: {e}")
            volume_flow = {}

        atr_val = technical.atr_14 if technical else (curr_price * 0.02)
        kalman_atr = calculate_kalman_atr_corridor(df, atr_val=atr_val, multiplier=2.0)

        # SMC/price-action context dihitung TEPAT 1x dari DataFrame yang sama,
        # lalu dikonsumsi TradingPlanGenerator + UI (Calculate Once).
        try:
            # SMC juga dinilai pada TF operasional (bukan selalu harian).
            style_key = str(style or "swing").lower()
            if style_key in ("intraday", "btst", "scalp") and df_15m is not None:
                smc_df = df_15m
            elif style_key == "swing" and df_15m is not None:
                smc_df = resample_4h(df_15m) or df
            else:
                smc_df = df
            smc_context = build_smc_execution_context(smc_df, curr_price)
        except Exception as e:
            log.warning(f"SMC execution context error in orchestrator: {e}")
            smc_context = {"available": False, "valid": False, "reason": str(e)}

        # Resolver MTF dihitung TEPAT 1x dari DataFrame yang sama; konsumen
        # (trading plan, decision gate, funnel, UI) hanya membaca kontrak ini.
        try:
            mtf_context = build_mtf_context(df, df_15m, style=style)
        except Exception as e:
            log.warning(f"MTF context error in orchestrator: {e}")
            mtf_context = {
                "available": False, "style": style, "states": {},
                "decision": {"tf_operational": "4h", "trend": "UNKNOWN",
                             "hard_veto": False, "bear_regime": False,
                             "context_penalty": 0,
                             "available": False, "reason": str(e)},
            }

        # =========================================================================
        # 2b. REGIME (Jalur A) + RELATIVE STRENGTH vs IHSG — konteks, bukan veto
        # =========================================================================
        bench_daily, bench_15m = await self._get_benchmark_frames()
        ihsg_change = None
        if bench_daily is not None and len(bench_daily) >= 2 and "close" in bench_daily.columns:
            _b_prev, _b_last = float(bench_daily["close"].iloc[-2]), float(bench_daily["close"].iloc[-1])
            if _b_prev > 0:
                ihsg_change = (_b_last - _b_prev) / _b_prev * 100.0

        regime = build_regime_context(
            df,
            bench_daily,
            mtf_context.get("decision"),
            style=style,
            ihsg_change_pct=ihsg_change,
        )
        regime_disclaimer = build_disclaimer(regime, ticker)
        # TF benchmark HARUS sama dengan saham. Bila IHSG 15m tidak tersedia,
        # turunkan keduanya ke harian agar RS tidak diam-diam jadi 0.
        use_intraday = (
            df_15m is not None and not df_15m.empty
            and bench_15m is not None and not bench_15m.empty
        )
        rs_frame = df_15m if use_intraday else df
        rs_bench = bench_15m if use_intraday else bench_daily
        relative_strength = compute_relative_strength(rs_frame, rs_bench)

        # =========================================================================
        # 3. CONSUME & EXTRACT: Bandarmology 10D & Whale Order Flow
        # =========================================================================
        bm_res = None
        try:
            # E1: suntik objek yang SUDAH dihitung — hindari 2 fetch duplikat
            # di dalam BandarmologyEngine (fetch_stock + TechnicalAnalyzer).
            bm_res = await self.bandar_engine.analyze(
                ticker, days=10, stock=stock, technical=technical
            )
        except Exception as e:
            log.warning(f"Bandarmology engine error for {ticker}: {e}")

        # Ambil anchor modal bandar jika tersedia
        bandar_avg = bm_res.bandar_avg if bm_res else None

        # A5: proksi whale intraday — kode broker baru tersedia EOD.
        _wib_hour = datetime.now(timezone(timedelta(hours=7))).hour
        _session = "S1" if 9 <= _wib_hour < 12 else ("S2" if 13 <= _wib_hour < 16 else "CLOSED")
        intraday_whale_proxy = analyze_intraday_whale(
            df_15m,
            volume_flow=volume_flow,
            relative_strength=relative_strength,
            snapshot={"rel_vol": getattr(technical, "volume_ratio", None)},
            broker_eod_available=bool(bm_res),
            session=_session,
        )

        # Analisis Dow Phase dengan injeksi pre-calculated stock, tech, dan df
        dow_res = None
        try:
            dow_res = await self.dow_screener.analyze_ticker(
                ticker, stock=stock, tech=technical, df=df
            )
        except Exception as e:
            log.warning(f"Dow phase error in orchestrator: {e}")

        if not bandar_avg and dow_res:
            bandar_avg = dow_res.bandar_avg

        # Analisis Trading Plan dengan injeksi pre-calculated objects & Kalman-ATR
        plan = None
        try:
            plan = await self.plan_generator.generate(
                ticker,
                stock=stock,
                technical=technical,
                # Mode advisory memakai anchor bandar kanonik milik generator
                # (sama seperti FIOS Deepdive) agar ENTRY/SL/TP price scale
                # identik dengan teks deepdive. `bandar_avg` dari engine tetap
                # dipakai untuk verdict/flow, bukan untuk level plan.
                bandar_avg_cost=None,
                kalman_atr=kalman_atr,
                smc_context=smc_context,
                mtf_context=mtf_context,
                confluence_mode="advisory",
            )
        except Exception as e:
            log.warning(f"Trading plan error in orchestrator: {e}")

        # =========================================================================
        # 4. MASTER VERDICT SYNTHESIS: Unified 5-Phase & Action Stance
        # =========================================================================
        whale_act = bm_res.whale if bm_res else None
        whale_status_str = whale_act.status.value if (whale_act and hasattr(whale_act.status, "value")) else (whale_act.status if whale_act else "Netral")

        dow_p = (dow_res.phase.value if hasattr(dow_res.phase, "value") else str(dow_res.phase)).upper() if dow_res else "NEUTRAL"
        bm_phase_str = bm_res.accumulation_phase.value if bm_res else "Neutral"

        # RSI tinggi = INFO, BUKAN veto (kontrak 2026-11-30). Dihitung SEKALI di
        # sini dari indikator yang sudah ada, lalu dikonsumsi decision gate,
        # summary, dan Screener Funnel tanpa kalkulasi ulang.
        rsi_high_warning = build_rsi_high_warning(
            getattr(technical, "rsi_14", None) if technical else None
        )

        # Calculate Dynamic Smart Money Flow Index (0 - 100)
        flow_index = 50
        if bm_res and bm_res.cumulative_flow:
            cf_fn = bm_res.cumulative_flow.total_foreign_net
            cf_sm = bm_res.cumulative_flow.total_smart_money_net
            if cf_sm > 15_000_000_000:
                flow_index += 20
            elif cf_sm > 3_000_000_000:
                flow_index += 10
            elif cf_sm < -15_000_000_000:
                flow_index -= 20
            elif cf_sm < -3_000_000_000:
                flow_index -= 10

            if cf_fn > 15_000_000_000:
                flow_index += 15
            elif cf_fn < -15_000_000_000:
                flow_index -= 15

        if technical and technical.cmf_20 is not None:
            flow_index += int(technical.cmf_20 * 25)

        flow_index = max(5, min(95, flow_index))

        # Master 5-Phase & Action Resolution
        master_phase = "ACCUMULATION"
        master_action = "ACCUMULATE"

        if dow_p.startswith("MARKDOWN") or bm_phase_str == "Markdown" or whale_status_str == "Pancingan Beli":
            master_phase = "MARKDOWN"
            master_action = "AVOID / CASH"
        elif dow_p.startswith("DISTRIBUTION") or bm_phase_str == "Distribution":
            master_phase = "DISTRIBUTION"
            master_action = "AVOID / EXIT"
        elif dow_p.startswith("MARKUP") or bm_phase_str == "Markup":
            # RSI tinggi / stretch Kalman TIDAK lagi mengubah fase menjadi
            # DISTRIBUTION (CLIMAX RISK). Keduanya sudah tersampaikan lewat
            # `rsi_high_warning` (INFO) dan `kalman_atr.churning_reason` (warning),
            # tanpa veto. Veto struktural tetap dari DISTRIBUSI/MARKDOWN nyata.
            if bm_res and bm_res.retail_net_total < 0 and bm_res.smart_money_net_total > 0:
                master_phase = "MARKUP (SWEET SPOT)"
                master_action = "STRONG BUY / RIDE"
            else:
                master_phase = "MARKUP"
                master_action = "RIDE THE TREND"
        else:
            # Accumulation Lifecycle
            if whale_status_str == "Balik Arah Nyata":
                master_phase = "ACCUMULATION (MARKUP READY)"
                master_action = "ACCUMULATE / BUY ON WEAKNESS"
            elif whale_status_str == "Akumulasi Senyap":
                master_phase = "ACCUMULATION (BASE BUILDING)"
                master_action = "ACCUMULATE"
            else:
                master_phase = "ACCUMULATION"
                master_action = "ACCUMULATE"

        # Kalman reclaim: harga di atas fair value mencabut veto struktural lama.
        kalman_release = bool(getattr(technical, "kalman_release", False)) if technical else False
        mtf_decision = mtf_context.get("decision") or {}
        mtf_bear_regime = bool(mtf_decision.get("hard_veto") or mtf_decision.get("bear_regime"))
        master_phase, master_action = apply_kalman_veto_release(
            master_phase, master_action, kalman_release, mtf_bear_regime
        )

        # Unified Confidence Calculation (0 - 100%)
        unified_confidence = 50
        if "MARKDOWN" in master_phase or "DISTRIBUTION" in master_phase:
            unified_confidence = 92 if flow_index <= 35 else 75
        elif "MARKUP" in master_phase or "ACCUMULATION" in master_phase:
            if flow_index >= 60 and technical and getattr(technical, "trend", None) and technical.trend.value == "Bullish":
                unified_confidence = 88
            elif flow_index >= 50:
                unified_confidence = 74
            else:
                unified_confidence = 58

        # =========================================================================
        # 4b. KONFIRMASI PARTISIPASI VOLUME (soft modifier — BUKAN veto)
        # =========================================================================
        # Risiko yang ditutup: fase MARKUP bisa lolos jadi "STRONG BUY / RIDE"
        # padahal volume kering dan OBV divergen (kenaikan tanpa partisipasi).
        # Volume hanya menggeser angka keyakinan + menambah catatan; `action`
        # tidak pernah diubah oleh fungsi ini.
        volume_confirmation = evaluate_volume_confirmation(
            technical, master_phase, master_action
        )
        unified_confidence = apply_volume_confidence(unified_confidence, volume_confirmation)


        # Dynamic Buy Area Calculation
        eff_bandar = bandar_avg if bandar_avg and bandar_avg > 0 else curr_price
        if "ACCUMULATION" in master_phase:
            sup_px = (plan.stop_loss if plan else (eff_bandar * 0.97)) or (eff_bandar * 0.97)
            buy_area = f"Rp {round(sup_px):,} – Rp {round(eff_bandar):,}"
        elif "MARKUP" in master_phase:
            base_px = kalman_atr.get("kalman_median", curr_price) if kalman_atr else curr_price
            buy_area = f"Rp {round(base_px):,} – Rp {round(curr_price):,}"
        else:
            buy_area = "NO BUY ZONE (Wait Rebound)"

        # =========================================================================
        # 5. CIO EXECUTIVE THESIS GENERATION (Token-Efficient LLM + Local Fallback)
        # =========================================================================
        if include_thesis:
            cio_thesis = await self._generate_cio_thesis(
                ticker=ticker,
                master_phase=master_phase,
                stock_price=curr_price,
                bandar_avg=eff_bandar,
                flow_index=flow_index,
                whale_act=whale_act,
                bm_res=bm_res,
            )
            # E19: cukup headline di narasi (body penuh ada di payload/UI) agar
            # token tidak membengkak & LLM tidak sering kena finish_reason=length.
            if regime_disclaimer.get("must_show") and "TREN BESAR MASIH BEARISH" not in cio_thesis:
                cio_thesis = f"{regime_disclaimer['headline']} {cio_thesis}"
        else:
            # E3: jalur screening tidak butuh narasi LLM (hemat ±2 dtk/ticker).
            cio_thesis = regime_disclaimer.get("headline", "") if regime_disclaimer.get("must_show") else ""

        # =========================================================================
        # 6. BUILD UNIFIED ZERO-NOISE PAYLOAD (OneData Consume Everywhere)
        # =========================================================================
        # Provenance data broker (Calculate Once): dipakai dow, funnel, dan UI.
        _has_broker = bool(bm_res) or bool(getattr(dow_res, "total_days", 0))

        result: dict[str, Any] = {
            "success": True,
            "ticker": ticker,
            "name": stock.name or ticker,
            "sector": stock.sector,
            "industry": stock.industry,
            "price": curr_price,
            "change": stock.change,
            "change_pct": change_pct_eff,
            "volume": stock.volume,
            "market_cap": stock.market_cap,
            "volume_flow": volume_flow,
            "regime": regime.__dict__,
            "regime_disclaimer": regime_disclaimer,
            # INFO, bukan veto: RSI(14) tinggi tetap tampil sebagai peringatan.
            "rsi_high_warning": rsi_high_warning,
            "relative_strength": relative_strength,
            "intraday_whale_proxy": intraday_whale_proxy,
            "data_verified": _has_broker,
            "verdict": {
                "phase": master_phase,
                "confidence": unified_confidence,
                "action": master_action,
                "kalman_release": kalman_release,
                "smart_money_flow_index": flow_index,
                "buy_area": buy_area,
                "cio_thesis": cio_thesis,
                # Konfirmasi partisipasi volume (soft modifier, bukan veto).
                "volume_confirmation": volume_confirmation,
            },
        }

        # Kalman-ATR Dynamic Corridor & Intraday Warning / Double Extremity
        if kalman_atr:
            result["kalman_atr"] = kalman_atr
            if kalman_atr.get("double_extreme_oversold"):
                result["reversal_opportunity"] = kalman_atr.get("double_extreme_oversold_reason")
            if kalman_atr.get("double_extreme_overbought"):
                result["warning"] = kalman_atr.get("double_extreme_overbought_reason")
            elif kalman_atr.get("churning_warning"):
                result["warning"] = kalman_atr.get("churning_reason")
            elif kalman_atr.get("climax_oversold_warning"):
                result["climax_note"] = kalman_atr.get("climax_reason")

        # Dow Phase Summary (Synchronized) — kontrak telemetri dihitung sekali.
        if dow_res:
            result["dow"] = build_dow_telemetry(
                dow_res=dow_res,
                bm_res=bm_res,
                master_phase=master_phase,
                unified_confidence=unified_confidence,
                eff_bandar=eff_bandar,
                has_broker=_has_broker,
            )

        # Healthy Pullback Unified Intelligence
        if technical:
            result["pullback"] = {
                "is_healthy": technical.is_healthy_pullback,
                "confirmed_new_high": technical.pullback_new_high_confirmed,
                "confidence": technical.pullback_confidence,
                "tier": technical.pullback_tier,
                "divergence": technical.pullback_divergence,
                "pattern": technical.pullback_pattern,
                "condition": technical.pullback_condition,
                # Guardrail struktur (harga vs garis Kalman) — transparansi veto.
                "kalman_estimate": getattr(technical, "kalman_estimate", None),
                "kalman_stretch_pct": getattr(technical, "kalman_stretch_pct", None),
                "kalman_structure_ok": getattr(technical, "kalman_structure_ok", None),
                "structure_guardrail": getattr(technical, "structure_guardrail", None),
                "kalman_release": getattr(technical, "kalman_release", None),
            }

        # Trading Plan & Tactical Exit (Synchronized Action)
        if plan:
            result["plan"] = {
                "trade_quality": plan.trade_quality.value.upper() if hasattr(plan.trade_quality, "value") else str(plan.trade_quality).upper(),
                "confidence": unified_confidence,
                "entry_price": plan.entry_price,
                "entry_type": getattr(plan, "entry_type", "market"),
                "entry_zone_low": getattr(plan, "entry_zone_low", None),
                "entry_zone_high": getattr(plan, "entry_zone_high", None),
                "stop_loss_method": getattr(plan, "stop_loss_method", None),
                "pullback_status": getattr(plan, "pullback_status", None),
                "pullback_condition": getattr(plan, "pullback_condition", None),
                "tp1": plan.tp1,
                "tp1_pct": plan.tp1_percent,
                "tp2": plan.tp2,
                "tp2_pct": plan.tp2_percent,
                "stop_loss": plan.stop_loss,
                "stop_loss_pct": plan.stop_loss_percent,
                "rr_ratio": plan.rr_ratio_tp1,
                "plan_basis": getattr(plan, "plan_basis", "technical"),
                "net_rr": getattr(plan, "net_rr", None),
                "confluence": getattr(plan, "confluence", None),
                "smc_context": getattr(plan, "smc_context", None)
                or ({k: v for k, v in smc_context.items() if k != "zone"}
                    if smc_context and smc_context.get("valid") else None),
                "entry_note": getattr(plan, "entry_note", None),
                "action": master_action,
                "buy_area": buy_area,
                # Rejection / profit-taking signals (dipakai funnel intraday & BTST
                # untuk menghindari beli di puncak yang sudah kena distribusi).
                "rsi": round(plan.rsi, 1) if getattr(plan, "rsi", None) else None,
                "atr": getattr(plan, "atr", None),
                "is_heavy_dump": bool(getattr(technical, "is_heavy_dump", False)) if technical else False,
                "is_healthy_pullback": bool(getattr(technical, "is_healthy_pullback", False)) if technical else False,
                "pullback_tier": getattr(technical, "pullback_tier", None) if technical else None,
                "pullback_pattern": getattr(technical, "pullback_pattern", None) if technical else None,
                "confluence_veto": getattr(technical, "confluence_veto", None) if technical else None,
                "vwap": getattr(technical, "vwap", None) if technical else None,
                "volume_ratio": getattr(technical, "volume_ratio", None) if technical else None,
            }
            if plan.exit_tactical:
                result["plan"]["exit_tactical"] = plan.exit_tactical

        # Whale Radar Activity (Harmonized)
        if whale_act:
            result["whale"] = {
                "score": whale_act.score,
                "status": whale_status_str,
                "persona": whale_act.persona.value if hasattr(whale_act.persona, "value") else str(whale_act.persona),
                "whale_brokers": whale_act.whale_brokers,
                "whale_net_value": whale_act.whale_net_value,
                "whale_inflow_share_pct": whale_act.whale_inflow_share_pct,
                "behavior_label": whale_act.behavior_label,
                "absorption_ratio": whale_act.absorption_ratio,
                "absorption_label": whale_act.absorption_label,
                "whale_avg_cost": whale_act.whale_avg_cost,
                "safety_anchor": whale_act.safety_anchor,
                "short_trading_risk": whale_act.short_trading_risk,
                "short_ab_share_pct": whale_act.short_ab_share_pct,
                "short_trading_warning": whale_act.short_trading_warning,
                "silent_accumulation_allowed": bool(whale_act.silent_accumulation_allowed),
                "silent_accumulation_reason": whale_act.silent_accumulation_reason,
                "symmetric_crossing_detected": whale_act.symmetric_crossing_detected,
                "symmetric_crossing_details": whale_act.symmetric_crossing_details,
            }

        # Complete Bandarmology Summary
        if bm_res:
            result["bandarmology"] = {
                "bandar_avg": eff_bandar,
                "cr3": bm_res.cr3,
                "foreign_net_total": bm_res.foreign_net_total,
                "smart_money_net_total": bm_res.smart_money_net_total,
                "retail_net_total": bm_res.retail_net_total,
                "accumulation_streak": bm_res.accumulation_streak,
                "insights": bm_res.insights,
                "risks": bm_res.risks,
            }

        # Kontrak MTF dikirim apa adanya: UI/overlay tidak menghitung ulang.
        result["mtf"] = mtf_context
        result["decision_gate"] = build_decision_gate(result)

        return result

    async def _generate_cio_thesis(
        self,
        ticker: str,
        master_phase: str,
        stock_price: float,
        bandar_avg: float,
        flow_index: int,
        whale_act: Any,
        bm_res: Any,
    ) -> str:
        """
        Generate CIO Executive Thesis (max 35 words).
        Uses LLM (~80 tokens) with robust local deterministic fallback.
        """
        whale_status = whale_act.status.value if (whale_act and hasattr(whale_act.status, "value")) else (whale_act.status if whale_act else "Netral")

        # Try fast AI completion if AIClient is configured
        try:
            mini_info = {
                "ticker": ticker,
                "phase": master_phase,
                "price": stock_price,
                "bandar_avg": round(bandar_avg),
                "flow_index": flow_index,
                "whale_status": whale_status,
                "foreign_net_10d": getattr(bm_res, "foreign_net_total", 0.0) if bm_res else 0.0,
            }
            sys_prompt = (
                "Bertindaklah sebagai Chief Investment Officer pasar modal Indonesia. "
                "Tuliskan 2 kalimat tesis eksekutif padat (maksimal 35 kata). "
                "Syarat mutlak: Tanpa basa-basi, tanpa salam pembuka/penutup, tanpa kata dekoratif. "
                "Jelaskan posisi smart money, validitas pantulan harga, dan arahan tindakan trader secara tegas."
            )
            res = await asyncio.wait_for(
                self.ai_client.chat(
                    message=f"Data emiten:\n{json.dumps(mini_info)}",
                    system_prompt=sys_prompt,
                    use_history=False,
                    temperature=0.2,
                    max_tokens=70,
                ),
                timeout=2.0,
            )
            clean = res.strip().replace("\n", " ")
            if len(clean) >= 20 and not clean.startswith("{"):
                return clean
        except Exception as e:
            log.debug(f"AI CIO thesis fallback used for {ticker}: {e}")

        # Deterministic High-Precision Fallback (Zero Token)
        # Koreksi A3: DISTRIBUTION polos TIDAK boleh jatuh ke else bullish.
        silent_ok = bool(getattr(whale_act, "silent_accumulation_allowed", False))
        if "MARKDOWN" in master_phase:
            if whale_status == "Pancingan Beli":
                return "Inflow harian teridentifikasi sebagai pancingan beli di tengah tren Markdown mayor. Risiko jebakan likuiditas tinggi; pertahankan sikap defensif (AVOID)."
            return "Emiten berada dalam tekanan distribusi struktural fase Markdown dengan arus keluar smart money masif. Hindari spekulasi pisau jatuh hingga tercapai lantai ekuilibrium baru."
        if "DISTRIBUTION" in master_phase:
            return "Fase distribusi terdeteksi: tekanan jual mendominasi aliran dana. Belum ada konfirmasi akumulasi; hindari entry baru dan tunggu perbaikan struktur."
        if "MARKUP (SWEET SPOT)" in master_phase:
            return "Smart money memimpin akumulasi agresif di tengah partisipasi ritel yang masih minim. Struktur tren sangat sehat untuk ride the markup wave hingga target resisten."
        if "MARKUP" in master_phase:
            return f"Harga bergerak di atas ekuilibrium modal bandar Rp {round(bandar_avg):,}. Struktur markup berjalan; ikuti tren dengan disiplin, bukan mengejar puncak."
        if "ACCUMULATION (MARKUP READY)" in master_phase:
            return f"Penyerapan suplai telah tuntas di sekitar modal bandar Rp {round(bandar_avg):,}. Volume kering terkonfirmasi; bersiap entry saat terjadi letupan volume breakout."
        if "ACCUMULATION" in master_phase:
            if whale_status == "Akumulasi Senyap" and silent_ok:
                return (
                    f"Akumulasi senyap terkonfirmasi (net buy asing 10D / streak 3D) di area "
                    f"ekuilibrium modal bandar Rp {round(bandar_avg):,}. Khusus akumulasi bertahap "
                    f"sesuai ukuran risiko, bukan klaim pembalikan tren."
                )
            return "Fase akumulasi belum terkonfirmasi oleh rekap dana 10 hari maupun streak 3 hari. Tunggu konfirmasi sebelum menyimpulkan akumulasi senyap."
        return "Fase belum terklasifikasi. Tidak ada klaim akumulasi maupun distribusi sampai konfirmasi data tersedia."

    async def get_orchestrated_summary(
        self, ticker: str, period: str = "6mo", df: Any = None,
        df_15m: Any = None, style: str | None = None,
    ) -> dict[str, Any]:
        """
        Ringkasan analitik padat dari payload orkestrasi penuh, dipakai oleh jalur
        screening massal (Screener Funnel) agar tidak menghitung ulang indikator.
        Hanya mengonsumsi hasil orchestrate, tanpa fetch maupun hitung tambahan.
        """
        state = await self.get_orchestrated_ticker_state(
            ticker, period=period, df=df, df_15m=df_15m,
            style=style or "swing", include_thesis=False,
        )
        if not state.get("success"):
            return {"ticker": ticker.upper().strip(), "success": False, "error": state.get("error")}

        verdict = state.get("verdict") or {}
        plan = state.get("plan") or {}
        dow = state.get("dow") or {}
        bm = state.get("bandarmology") or {}
        volume_flow = state.get("volume_flow") or {}

        phase = str(verdict.get("phase", "NEUTRAL"))
        action = str(verdict.get("action", ""))
        quality = str(plan.get("trade_quality", "UNKNOWN")).upper()
        whale_status = str(((state.get("whale") or {}).get("status")) or "Belum terverifikasi")

        # Veto struktural: fase markdown / distribusi tidak boleh masuk daftar scalp
        veto = bool(
            "MARKDOWN" in phase
            or "DISTRIBUTION" in phase
            or "AVOID" in action.upper()
            or quality in ("AVOID", "HIGH_RISK")
        )
        # Veto broker flow: distribusi whale atau foreign/smart money keluar bersamaan
        if whale_status == "Distribusi Whale":
            veto = True
        net_foreign = bm.get("foreign_net_total") or 0.0
        net_smart = bm.get("smart_money_net_total") or 0.0
        if net_foreign < -10_000_000_000 and net_smart < -10_000_000_000:
            veto = True

        # === Sinyal rejection / profit-taking (kritis untuk intraday & BTST) ===
        rsi = plan.get("rsi")
        is_heavy_dump = bool(plan.get("is_heavy_dump", False))
        is_healthy_pullback = bool(plan.get("is_healthy_pullback", False))
        pullback_tier = plan.get("pullback_tier")
        pullback_pattern = plan.get("pullback_pattern")

        # Peak-rejection veto: RSI tinggi SAJA tidak cukup. Veto hanya bila ada
        # bukti penolakan seller nyata (heavy dump / fase distribusi / climax).
        # Lihat `rsi_high_warning` untuk status INFO tanpa veto.
        is_extended_peak = bool(rsi is not None and rsi >= 72) and (
            is_heavy_dump
            or "DISTRIBUTION" in phase.upper()
            or "CLIMAX" in phase.upper()
        )
        if is_extended_peak:
            veto = True

        # Regime BEAR TF operasional BUKAN veto keras lagi: kandidat tidak
        # ditolak hanya karena di bawah garis Kalman. Analisa tetap berjalan
        # dan hanya ditandai WARNING: BEAR REGIME (gradasi risiko).
        mtf_dec = (state.get("mtf") or {}).get("decision") or {}
        mtf_bear_regime = bool(mtf_dec.get("hard_veto") or mtf_dec.get("bear_regime"))

        return {
            "ticker": ticker.upper().strip(),
            "success": True,
            "verified": bool(state.get("data_verified", False)),
            "price": state.get("price"),
            "change_pct": state.get("change_pct"),
            "dow_phase": dow.get("phase"),
            "cr3": dow.get("cr3"),
            "quality": quality,
            "rr_ratio": plan.get("rr_ratio"),
            "whale_status": whale_status,
            "net_foreign": net_foreign,
            "net_smart_money": net_smart,
            "rsi": rsi,
            "atr": plan.get("atr"),
            "is_heavy_dump": is_heavy_dump,
            "is_healthy_pullback": is_healthy_pullback,
            "pullback_tier": pullback_tier,
            "pullback_pattern": pullback_pattern,
            "is_extended_peak": is_extended_peak,
            "vwap": plan.get("vwap"),
            "volume_ratio": plan.get("volume_ratio"),
            # Run 3: kontrak volume-flow kanonik (satu sumber, tanpa hitung ulang).
            "vpd_state": volume_flow.get("vpd_state"),
            "flow_score": volume_flow.get("flow_score"),
            "obv_z": volume_flow.get("obv_z"),
            "cmf_flow": volume_flow.get("cmf"),
            "close_pos": volume_flow.get("close_pos"),
            "rel_vol_z": volume_flow.get("rel_vol_z"),
            "rs_z": (state.get("relative_strength") or {}).get("rs_z"),
            "regime_label": (state.get("regime") or {}).get("label"),
            "setup_id": state.get("setup_id"),
            "below_kalman": (state.get("regime") or {}).get("below_kalman"),
            "ihsg_change_pct": (state.get("regime") or {}).get("ihsg_change_pct"),
            "whale_status": (state.get("whale") or {}).get("status"),
            "whale_score": float((state.get("whale") or {}).get("score") or 0.0),
            "whale_silent_ok": bool((state.get("whale") or {}).get("silent_accumulation_allowed", False)),
            "intraday_whale_proxy": state.get("intraday_whale_proxy") or {},
            "mtf_tf_operational": mtf_dec.get("tf_operational"),
            "mtf_trend": mtf_dec.get("trend"),
            "mtf_context_penalty": mtf_dec.get("context_penalty", 0),
            "veto": veto,
            "veto_reason": (
                "Sudah di puncak + rejection (RSI overbought + distribusi/dump)"
                if is_extended_peak
                else (f"Fase {phase} / kualitas {quality}" if "MARKDOWN" in phase or "DISTRIBUTION" in phase
                      else ("Distribusi whale" if whale_status == "Distribusi Whale" else ("Smart money net sell" if net_smart < -10_000_000_000 else None)))
            ),
            "mtf_bear_regime": mtf_bear_regime,
            "regime_warning": "WARNING: BEAR REGIME" if mtf_bear_regime else None,
            # INFO RSI diteruskan apa adanya (sudah dihitung orchestrator).
            "rsi_high_warning": state.get("rsi_high_warning"),
        }
