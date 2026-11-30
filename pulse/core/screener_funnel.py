"""
Pulse Screener Funnel (P1)
==========================

Menyatukan seluruh engine yang sudah ada menjadi satu alur bertahap, sesuai doktrin
"Calculate Once, Consume Everywhere":

  Tahap 1  Matematis murah di level server  -> vote antar-preset (union kandidat)
  Tahap 2  Orkestrasi terpadu per ticker (Technical + Kalman + Dow + Trading Plan + Bandarmology)
  Tahap 3  SAPTA (velocity / kompresi / anti-distribution / time projection)
  Tahap 4  Grade akhir + rencana eksekusi tick-valid untuk 2 gaya:
             - intraday (buka dan tutup posisi di hari yang sama)
             - btst     (beli sore, jual pagi berikutnya)

Modul ini TIDAK mengarang data. Bila broker flow belum tersedia, kandidat ditandai
belum terverifikasi dan skornya dipotong agar tidak mengungguli kandidat terverifikasi.
"""

import asyncio
from typing import Any, Dict, List, Optional

from pulse.core.analysis.scalper_radar import idx_tick_size, tick_down, tick_nearest
from pulse.core.analysis.smc import evaluate_smc_gate
from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.orchestrator import PulseCoreOrchestrator
from pulse.core.price_math import ROUNDTRIP_FEE_PCT
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# Gate SMC (price-action).
# Mode: "soft" = beri penalti + tag alasan (default, karena setup SMC valid jarang
#       — hasil scan 12 ticker = 0.3% titik waktu — dan kandidat momentum funnel
#       memang bukan entry SMC).
#       "hard" = tolak kandidat yang tak lolos gate (veto keras).
SMC_GATE_ENABLED = True
SMC_GATE_MODE = "soft"

QUALITY_WEIGHT = {
    # Skala asli dari TradingPlanGenerator._assess_trade_quality() (berbasis R:R)
    "EXCELLENT": 30.0,
    "GOOD": 24.0,
    "FAIR": 16.0,
    "POOR": 4.0,
    "CAUTION": 10.0,
    "AVOID": 0.0,
    "HIGH_RISK": 0.0,
    # Variasi label lain dari engine lain
    "STRONG_BUY": 30.0,
    "BUY": 24.0,
    "ACCUMULATION": 20.0,
    "SPECULATIVE": 14.0,
    "SPEC_BUY": 14.0,
    "WATCH": 8.0,
    "NEUTRAL": 8.0,
    "UNKNOWN": 2.0,
}

SAPTA_STATUS_WEIGHT = {
    "PRE-MARKUP": 18.0,
    "SIAP": 12.0,
    "WATCHLIST": 5.0,
    "ABAIKAN": 0.0,
}

GAYA_SKALPING = {
    "intraday": {
        "label": "Intraday Murni (Tutup Posisi Hari Ini)",
        # Riset (docs/edge_calibration.md, ~3.9k sampel 15m tanpa look-ahead):
        # SEMUA geometri TP/SL intraday net-negatif setelah fee roundtrip 0.4%.
        # Grid terbaik (TP+1.5%/SL-1%) pun hanya gross +0.07% → net -0.33%.
        # Profil ini dipertahankan sebagai *screening*, bukan klaim edge.
        "min_rr": 1.1,
        "sl_pct": 1.5,
        "hold_days": 0,
        "net_edge": "negatif (fee 0.4% tidak tertutup)",
        "note": "Wajib cut posisi sebelum tutup pasar. Sadari: fee 0.4% > edge historis.",
    },
    "btst": {
        "label": "BTST (Beli Sore, Jual Pagi)",
        "min_rr": 1.5,
        "sl_pct": 2.0,
        "hold_days": 1,
        "net_edge": "marginal/negatif",
        "note": "Amankan posisi di 30 menit pertama sesi 1 besok pagi.",
    },
    "swing": {
        "label": "Swing Momentum (5-10 Hari)",
        # SATU-SATUNYA profil net-positif pada riset: momentum kuat (harga >8% di
        # atas EMA21 daily) + target asimetris. n=418, hit 40.9%, gross +0.91%,
        # net +0.51%/trade setelah fee 0.4%. Horizon 5-10 hari perdagangan.
        "min_rr": 2.0,
        "sl_pct": 4.0,
        "tp_pct": 8.0,
        "hold_days": 10,
        "net_edge": "positif (+0.3% s/d +0.6% net/trade)",
        "note": "Tahan 5-10 hari. Jangan potong di noise intraday; SL 4% struktural.",
    },
}

MIN_RR = 2.0             # Default R:R minimal (fallback bila gaya tak mendefinisikan)
# Riset: seluruh konfigurasi R:R < 2.0 net-negatif setelah fee; hanya R:R = 2.0
# dengan target absolut lebar (TP 8% / SL 4%) yang positif.
VERIFY_POOL = 10         # Verifikasi lebih banyak kandidat agar grade A tidak jarang
VERIFY_BUDGET_S = 22.0   # Anggaran waktu verifikasi: kecepatan tetap terjaga
REVERSAL_QUOTA = 4       # Slot minimum leader reversal (scalper / flow_bullish)
REVERSAL_VOTE_PRESETS = ("scalper", "flow_bullish")



# E11: instance bersama — server.py membuat ScreenerFunnel per request, jadi
# tanpa ini AIClient/fetcher/orchestrator dibuat ulang tiap scan.
_SHARED_FETCHER = None
_SHARED_ORCHESTRATOR = None


class ScreenerFunnel:
    """Funnel 4 tahap: vote preset -> orkestrasi engine -> SAPTA -> grade & plan."""

    def __init__(self):
        global _SHARED_FETCHER, _SHARED_ORCHESTRATOR
        if _SHARED_FETCHER is None:
            _SHARED_FETCHER = YFinanceFetcher()
        if _SHARED_ORCHESTRATOR is None:
            _SHARED_ORCHESTRATOR = PulseCoreOrchestrator()
        self.fetcher = _SHARED_FETCHER
        self.orchestrator = _SHARED_ORCHESTRATOR
        self._sapta_engine = None

    def _get_sapta_engine(self):
        if self._sapta_engine is None:
            from pulse.core.sapta import SaptaEngine
            self._sapta_engine = SaptaEngine()
        return self._sapta_engine

    # ------------------------------------------------------------------ TAHAP 1
    def build_candidate_union(
        self,
        preset_results: Dict[str, List[Dict[str, Any]]],
        max_candidates: int = 24,
    ) -> List[Dict[str, Any]]:
        """Gabungkan hasil seluruh preset menjadi satu daftar dengan sistem vote."""
        union: Dict[str, Dict[str, Any]] = {}
        for preset, rows in (preset_results or {}).items():
            for row in rows or []:
                ticker = (row.get("ticker") or row.get("code") or "").strip().upper()
                if not ticker:
                    continue
                price = float(row.get("price") or 0.0)
                if price <= 0:
                    continue
                # Guardrail tradability: 1 tick BEI tidak boleh > 1% harga (konsisten dengan P0)
                if idx_tick_size(price) / price * 100.0 > 1.0:
                    continue
                if ticker not in union:
                    union[ticker] = {
                        "ticker": ticker,
                        "name": row.get("name") or ticker,
                        "price": price,
                        "change_pct": float(row.get("change_pct") or 0.0),
                        "rel_vol": float(row.get("rel_vol") or 1.0),
                        "cr3": row.get("cr3"),
                        "votes": [],
                    }
                union[ticker]["votes"].append(preset)

        candidates = list(union.values())
        for c in candidates:
            c["votes"] = sorted(set(c["votes"]))
            c["vote_count"] = len(c["votes"])
        candidates.sort(key=lambda x: (-x["vote_count"], -x["rel_vol"]))
        return candidates[:max_candidates]

    # ------------------------------------------------------------------ TAHAP 2 & 3
    async def _verify_and_enrich(
        self, candidate: Dict[str, Any], df_cache: Dict[str, Any],
        sem: asyncio.Semaphore, gaya: str = "intraday",
    ) -> Optional[Dict[str, Any]]:
        """Orkestrasi terpadu + SAPTA untuk satu kandidat, dengan veto keras."""
        ticker = candidate["ticker"]
        async with sem:
            try:
                df = df_cache.get(ticker)
                if df is None:
                    df = await asyncio.to_thread(self.fetcher.get_history_df, ticker, "6mo")
                    df_cache[ticker] = df
                if df is None or len(df) < 30:
                    return None

                # SATU fetch 15m per ticker: dipakai MTF orchestrator + gate SMC.
                df_i = df_cache.get(f"{ticker}__15m")
                if df_i is None:
                    df_i = await asyncio.to_thread(
                        self.fetcher.get_intraday_df, ticker, "60d", "15m"
                    )
                    df_cache[f"{ticker}__15m"] = df_i

                summary = await self.orchestrator.get_orchestrated_summary(
                    ticker, df=df, df_15m=df_i, style=gaya
                )
                if not summary.get("success") or summary.get("veto"):
                    log.debug(f"[Funnel] Veto {ticker}: {summary.get('veto_reason') or summary.get('error')}")
                    return None

                item = {**candidate, "orch": summary, "sapta": None}

                # === GATE SMC (price-action) ===
                # Hanya lolos bila tren bullish + zona OB+FVG + retest + net R:R valid.
                # Ini yang menyingkirkan saham "sudah di pucuk / kena profit taking".
                if SMC_GATE_ENABLED:
                    try:
                        g_price = float(summary.get("price") or candidate.get("price") or 0.0)
                        gate = evaluate_smc_gate(
                            df_i, g_price, resistance=summary.get("swing_high"),
                            require_retest=(gaya != "swing"),
                        )
                        item["smc"] = gate
                        if not gate.get("pass"):
                            log.debug(f"[Funnel] SMC {SMC_GATE_MODE} {ticker}: {gate.get('reason')}")
                            if SMC_GATE_MODE == "hard":
                                return None
                    except Exception as e:
                        log.debug(f"[Funnel] SMC gate gagal {ticker}: {e}")
                        item["smc"] = {"enabled": True, "evaluated": False, "pass": False,
                                       "reason": f"gate error: {e}"}
                        if SMC_GATE_MODE == "hard":
                            return None
                try:
                    engine = self._get_sapta_engine()
                    result = await engine.analyze(ticker, df=df)
                    if result:
                        item["sapta"] = {
                            "status": result.status.value if hasattr(result.status, "value") else str(result.status),
                            "final_score": round(float(result.final_score or 0.0), 1),
                            "ml_probability": result.ml_probability,
                            "breakout_window": result.projected_breakout_window,
                            "days_to_window": result.days_to_window,
                            "foreign_flow_status": result.foreign_flow_status,
                            "broker_net_position": result.broker_net_position,
                            "obv_divergence": result.obv_divergence,
                            "data_availability": result.data_availability,
                        }
                except Exception as e:
                    log.debug(f"[Funnel] SAPTA gagal untuk {ticker}: {e}")
                return item
            except Exception as e:
                log.debug(f"[Funnel] Verifikasi gagal untuk {ticker}: {e}")
                return None

    # ------------------------------------------------------------------ TAHAP 4
    def grade(self, item: Dict[str, Any], gaya: str = "intraday") -> Dict[str, Any]:
        """Skor akhir terukur (margin kualitas + konfirmasi engine), bukan angka jenuh."""
        orch = item.get("orch") or {}
        sapta = item.get("sapta") or {}

        score = 10.0 + min(40.0, item.get("vote_count", 0) * 10.0)
        score += QUALITY_WEIGHT.get(str(orch.get("quality", "")).upper(), 0.0)
        score += float(orch.get("rr_ratio") or 0.0) * 6.0
        score += SAPTA_STATUS_WEIGHT.get(sapta.get("status", ""), 0.0)
        # Skor akhir SAPTA (final, sudah dipenalti, skala 0-100) -> maks 12 poin.
        if sapta.get("final_score") is not None:
            score += min(12.0, float(sapta["final_score"]) * 0.12)
        if sapta.get("ml_probability") is not None:
            score += float(sapta["ml_probability"]) * 8.0
        if item.get("rel_vol", 1.0) >= 1.5:
            score += 5.0
        # Konfirmasi struktur tren (bukan data karangan, dari Dow phase engine nyata)
        phase = str(orch.get("dow_phase") or "").upper()
        if phase.startswith("MARKUP"):
            score += 12.0
        elif phase.startswith("ACCUMULATION"):
            score += 6.0
        # Broker flow positif = bukti akumulasi nyata
        net_smart = orch.get("net_smart_money") or 0.0
        if net_smart > 5_000_000_000:
            score += 8.0
        elif net_smart > 0:
            score += 4.0

        # === PENALTI REJECTION / PROFIT-TAKING (intraday & BTST) ===
        # HANYA bukti penolakan seller nyata yang dihukum. RSI tinggi SAJA
        # bukan veto/penalti lagi: statusnya INFO lewat `rsi_high_warning`
        # (dihitung sekali di orchestrator, dikonsumsi di sini).
        # Dihitung lebih dulu sebagai akumulator, diterapkan SETELAH semua reward
        # agar tidak tertelan pembulatan/cap sebelumnya.
        rejection_penalty = 0.0
        rsi = orch.get("rsi")
        rsi_high_warning = orch.get("rsi_high_warning")
        if orch.get("is_heavy_dump"):
            rejection_penalty += 22.0  # volume dump + close di dasar = distribusi intraday
        # Candle rejection di area atas setelah lari kencang
        if phase.startswith("DISTRIBUTION") or "CLIMAX" in phase:
            rejection_penalty += 25.0
        if orch.get("is_extended_peak"):
            rejection_penalty += 20.0

        # === SINYAL SMC (price-action) ===
        # Lolos gate = bonus (setup pullback struktural). Tidak lolos = penalti
        # ringan (bukan veto di mode soft) + alasan ditampilkan untuk transparansi.
        smc = item.get("smc") or {}
        if SMC_GATE_ENABLED and smc.get("evaluated"):
            if smc.get("pass"):
                score += 12.0
            else:
                rejection_penalty += 8.0

        verified = bool(orch.get("verified", False))
        if not verified:
            score = min(score, 55.0)
        score = min(100.0, score)

        # R:R diambil dari rencana eksekusi (selalu ada, dijamin >= MIN_RR),
        # karena rr_ratio dari plan trading sering None.
        plan = self.build_execution_plan({**item, "atr": orch.get("atr"), "vwap": orch.get("vwap")}, gaya=gaya)
        if plan.get("rr_ok"):
            score += 4.0

        # Terapkan penalti rejection SETELAH semua reward, lalu clamp akhir.
        score -= rejection_penalty
        score = max(0.0, min(100.0, score))

        # Run 5: expected_net — satu-satunya gerbang akhir. flow_score & rs_z
        # menggeser p_hit, BUKAN menambah bobot aditif grade (E15).
        fee_pct = float(ROUNDTRIP_FEE_PCT) * 100.0
        tp_net = max(0.0, float(plan.get("tp_pct") or 0.0) - fee_pct)
        sl_net = max(0.0, float(plan.get("sl_pct") or 0.0) + fee_pct)
        flow_score = float(orch.get("flow_score") or 0.0)
        rs_z = float(orch.get("rs_z") or 0.0)
        p_hit = 0.35 + 0.10 * max(-1.0, min(1.0, flow_score)) + 0.05 * max(-2.0, min(2.0, rs_z)) / 2.0
        p_hit = max(0.05, min(0.85, p_hit))
        expected_net = round(p_hit * tp_net - (1.0 - p_hit) * sl_net, 4)

        return {
            "ticker": item["ticker"],
            "name": item.get("name") or item["ticker"],
            "price": item.get("price"),
            "change_pct": item.get("change_pct"),
            "rel_vol": item.get("rel_vol"),
            "vote_count": item.get("vote_count", 0),
            "votes": item.get("votes", []),
            "signal_score": round(score, 1),
            "expected_net": expected_net,
            "p_hit": round(p_hit, 3),
            # Ambang grade: A >= 75 (setup terkuat), B >= 50 (layak ditradingkan),
            # C < 50 (lemah, tetap ditampilkan sebagai konteks).
            "grade": "A" if score >= 75 else ("B" if score >= 50 else "C"),
            "data_verified": verified,
            "dow_phase": orch.get("dow_phase"),
            "cr3": round(float(orch["cr3"]), 1) if orch.get("cr3") is not None else None,
            "quality": orch.get("quality"),
            "rr_ratio": orch.get("rr_ratio"),
            "whale_status": orch.get("whale_status"),
            "net_foreign": orch.get("net_foreign"),
            "net_smart_money": orch.get("net_smart_money"),
            "rsi": rsi,
            # INFO: RSI tinggi sudah diperingatkan, bukan penalti/veto.
            "rsi_high_warning": rsi_high_warning,
            # M5: field kalibrasi diteruskan apa adanya dari orchestrator (tanpa hitung ulang).
            "regime_label": orch.get("regime_label"),
            "setup_id": orch.get("setup_id"),
            "flow_score": orch.get("flow_score"),
            "vpd_state": orch.get("vpd_state"),
            "rs_z": orch.get("rs_z"),
            "below_kalman": orch.get("below_kalman"),
            "ihsg_change_pct": orch.get("ihsg_change_pct"),
            "atr": orch.get("atr"),
            "vwap": orch.get("vwap"),
            "volume_ratio": orch.get("volume_ratio"),
            "sapta_status": sapta.get("status"),
            "sapta_score": sapta.get("final_score"),
            "breakout_window": sapta.get("breakout_window"),
            "sapta_data_availability": sapta.get("data_availability"),
            "sapta_foreign_flow": sapta.get("foreign_flow_status"),
            "sapta_obv_divergence": sapta.get("obv_divergence"),
            # SMC price-action (gate): zona, entry/SL/TP, net R:R setelah fee.
            "smc_enabled": bool((item.get("smc") or {}).get("enabled")),
            "smc_evaluated": bool((item.get("smc") or {}).get("evaluated")),
            "smc_pass": bool((item.get("smc") or {}).get("pass")),
            "smc_trend": (item.get("smc") or {}).get("trend"),
            "smc_zone": (item.get("smc") or {}).get("zone"),
            "smc_entry": (item.get("smc") or {}).get("entry"),
            "smc_sl": (item.get("smc") or {}).get("sl"),
            "smc_tp": (item.get("smc") or {}).get("tp"),
            "smc_net_rr": (item.get("smc") or {}).get("net_rr"),
            "smc_reason": (item.get("smc") or {}).get("reason"),
            # Transparansi rejection/profit-taking (agar user tahu alasan grade turun)
            "is_heavy_dump": orch.get("is_heavy_dump"),
            "is_extended_peak": orch.get("is_extended_peak"),
            "pullback_tier": orch.get("pullback_tier"),
            "rejection_penalized": bool(
                orch.get("is_heavy_dump")
                or orch.get("is_extended_peak")
                or phase.startswith("DISTRIBUTION")
                or "CLIMAX" in phase
            ),
        }

    def build_execution_plan(self, item: Dict[str, Any], gaya: str = "intraday") -> Dict[str, Any]:
        """
        Rencana eksekusi tick-valid dengan R:R terjaga.

        Risk ditentukan dari ATR nyata (jika ada) dengan lantai struktural per-gaya,
        dan target mengikuti min_rr per-gaya (intraday ~1.1R, btst ~1.5R,
        swing 2.0R). Bila gaya mendefinisikan ``tp_pct`` (swing 8%), target
        absolut itulah yang dipakai (tetap dijaga >= min_rr x risk).
        """
        conf = GAYA_SKALPING.get(gaya, GAYA_SKALPING["intraday"])
        min_rr = float(conf.get("min_rr", MIN_RR))
        price = float(item.get("price") or 0.0)
        atr = float(item.get("atr") or 0.0)
        vwap = float(item.get("vwap") or 0.0)
        if price <= 0:
            return {"gaya": gaya, "gaya_label": conf["label"], "valid": False,
                    "invalid_reason": "Harga tidak valid", "rr_ok": False,
                    "entry": 0, "target": 0, "cut_loss": 0, "rr_ratio": 0.0,
                    "tp_pct": 0.0, "sl_pct": 0.0, "tick_pct": 0.0,
                    "atr_used": round(atr, 1), "min_rr": min_rr,
                    "hold_days": conf.get("hold_days", 0),
                    "net_edge": conf.get("net_edge"), "note": conf["note"]}

        # Entry DI PASAR (tick terdekat). Jangan paksa +0.5% di atas pasar —
        # itu membuat SL menempel harga & trade gagal trigger. (Perbaikan geometri)
        entry = tick_nearest(price)
        tick = idx_tick_size(entry)

        # Risk berbasis ATR dengan LANTAI yang cukup jauh dari pasar (>= sl_pct
        # gaya, default 1.5%), supaya stop tidak tersentuh oleh noise normal.
        # Plafon 3% untuk gaya jangka pendek; gaya dengan sl_pct lebih besar
        # (swing 4%) memakai plafonnya sendiri.
        floor_risk = entry * (float(conf.get("sl_pct", 1.5)) / 100.0)
        ceil_risk = max(entry * 0.030, floor_risk)
        # C2 (audit 2026-11): gaya dengan floor > 3% (swing 4%) tidak boleh
        # memaksa ATR menjadi tepat floor. Beri ruang sampai 6% agar stop
        # mengikuti volatilitas nyata, bukan angka hardcode.
        if floor_risk > entry * 0.030:
            ceil_risk = max(ceil_risk, entry * 0.060)
        atr_risk = (1.0 * atr) if atr > 0 else 0.0
        risk_px = min(max(atr_risk, floor_risk), ceil_risk)
        if risk_px <= 0:
            risk_px = entry * 0.02

        # BTST: stop-loss TIDAK bisa terisi saat bursa tutup. Risiko efektif
        # memakai gap historis (persentil 90) bila caller menyediakannya.
        gap_pct = 0.0
        if gaya == "btst":
            gap_pct = float(item.get("gap_pct") or 1.8)
            risk_px = max(risk_px, entry * gap_pct / 100.0)

        # SL wajib minimal 3 tick di bawah entry (bukan menempel pasar).
        sl = tick_down(entry - risk_px)
        min_gap = 3.0 * tick
        if (entry - sl) < min_gap:
            sl = tick_down(entry - min_gap)
        # Rujukan struktural: bila VWAP berada DI BAWAH entry dan wajar (dalam
        # rentang risk), jadikan SL tepat di bawah VWAP (level rata-rata pasar).
        if vwap > 0 and vwap < entry:
            vwap_sl = tick_down(vwap - (1.0 * tick))
            if vwap_sl < entry and (entry - vwap_sl) <= risk_px * 1.5 and vwap_sl > sl:
                sl = vwap_sl
        risk = entry - sl

        # Guardrail: plan tidak valid bila SL >= entry atau jarak SL terlalu tipis.
        valid = sl > 0 and sl < entry and (entry - sl) >= min_gap
        invalid_reason = None
        if not valid:
            invalid_reason = f"Jarak SL terlalu tipis ({entry - sl:.0f} < 3 tick)"

        # Target minimal min_rr x risk (pembulatan tick dihitung ulang dari risk aktual).
        # Bila gaya menetapkan target absolut (swing 8%), pakai itu sebagai basis.
        tp = tick_nearest(entry + risk * min_rr)
        if conf.get("tp_pct"):
            tp = max(tp, tick_nearest(entry * (1.0 + float(conf["tp_pct"]) / 100.0)))
        guard = 0
        while tp - entry < risk * min_rr and guard < 8:
            tp += idx_tick_size(tp)
            guard += 1

        reward = max(0.0, tp - entry)
        rr = round(reward / risk, 2) if risk else 0.0
        return {
            "gaya": gaya,
            "gaya_label": conf["label"],
            "valid": valid,
            "invalid_reason": invalid_reason,
            "entry": entry,
            "target": tp,
            "cut_loss": sl,
            "tp_pct": round(reward / entry * 100.0, 2) if entry else 0.0,
            "sl_pct": round(risk / entry * 100.0, 2) if entry else 0.0,
            "rr_ratio": rr,
            "min_rr": min_rr,
            "rr_ok": valid and rr >= min_rr - 0.05,
            "tick_pct": round(idx_tick_size(entry) / entry * 100.0, 2) if entry else 0.0,
            "atr_used": round(atr, 1),
            "gap_pct": round(gap_pct, 2),
            "hold_days": conf.get("hold_days", 0),
            "net_edge": conf.get("net_edge"),
            "note": conf["note"],
        }



    # ------------------------------------------------------------------ ORKESTRASI
    def _select_verify_pool(self, union):
        """Pilih 10 kandidat; sisipkan leader reversal yang kalah vote lama.

        Total pool tetap VERIFY_POOL supaya anggaran waktu tidak berubah.
        """
        pool = list(union[:VERIFY_POOL])
        seen = {c.get("ticker") for c in pool}
        fresh = [
            c for c in union
            if c.get("ticker") not in seen
            and any(p in REVERSAL_VOTE_PRESETS for p in (c.get("votes") or []))
        ][:REVERSAL_QUOTA]
        if fresh:
            keep = pool[:max(0, VERIFY_POOL - len(fresh))]
            pool = keep + fresh
        return pool

    async def run(
        self,
        preset_results: Dict[str, List[Dict[str, Any]]],
        gaya: str = "swing",
        max_output: int = 3,
    ) -> Dict[str, Any]:
        """Jalankan funnel lengkap dan kembalikan kandidat terbaik untuk gaya terpilih."""
        if gaya not in GAYA_SKALPING:
            gaya = "intraday"

        union = self.build_candidate_union(preset_results)
        if not union:
            return {
                "success": True,
                "gaya": gaya,
                "count": 0,
                "candidates": [],
                "funnel": {"union": 0, "verified": 0, "scored": 0, "gugur": 0},
                "market_summary": "Tidak ada kandidat dari seluruh preset pada snapshot ini.",
            }

        df_cache: Dict[str, Any] = {}
        sem = asyncio.Semaphore(6)
        # Verifikasi kandidat vote tertinggi dalam GELOMBANG, dengan anggaran waktu.
        # Pool 10 tapi dibatasi VERIFY_BUDGET_S: cepat, tetap membuka peluang grade A
        # yang tadinya tidak pernah dinilai karena pool lama hanya 4.
        pool = self._select_verify_pool(union)
        started = asyncio.get_event_loop().time()
        results = []
        verified_attempted = 0
        for i in range(0, len(pool), 4):
            if results and (asyncio.get_event_loop().time() - started) > VERIFY_BUDGET_S:
                break
            wave = pool[i:i + 4]
            verified_attempted += len(wave)
            wave_results = await asyncio.gather(*[
                self._verify_and_enrich(c, df_cache, sem, gaya=gaya) for c in wave
            ])
            results.extend([r for r in wave_results if r is not None])

        if not results:
            return {
                "success": True,
                "gaya": gaya,
                "count": 0,
                "candidates": [],
                "funnel": {"union": len(union), "verified": 0, "scored": 0, "gugur": len(union)},
                "market_summary": (
                    "Seluruh kandidat gugur pada verifikasi engine: fase Dow markdown/distribusi, "
                    "kualitas plan AVOID, atau distribusi smart money."
                ),
            }

        scored = [self.grade(r, gaya=gaya) for r in results]
        scored.sort(key=lambda x: -x["signal_score"])

        # === FILTER KERAS rejection/puncak untuk intraday & BTST ===
        # Saham yang sudah di puncak + kena profit taking JANGAN ditampilkan
        # sebagai rekomendasi beli (sudah pasti tidak cocok diinapkan).
        def _is_rejected(s: Dict[str, Any]) -> bool:
            # Run 5: RSI>=75 TIDAK lagi veto blanket — itu membuang grup
            # momentum yang justru net-positif di riset internal. Yang ditolak
            # hanya struktur distribusi/peak yang terbukti + edge non-positif.
            if s.get("grade") == "A" and s.get("is_heavy_dump"):
                return True
            if s.get("is_extended_peak"):
                return True
            return False

        clean = [
            s for s in scored
            if not _is_rejected(s) and float(s.get("expected_net") or 0.0) > 0.0
        ]
        # JANGAN fallback ke saham peak/rejection (itu justru salah). Bila semua
        # tersaring, kembalikan kosong dengan alasan jelas agar user tidak diberi
        # rekomendasi beli di puncak yang sudah kena profit taking.
        pool = clean
        rejected_count = len(scored) - len(clean)

        # Semua grade A/B/C tetap ditampilkan (tidak disembunyikan), tapi maksimal
        # 3 sinyal terbaik per gaya agar output tetap fokus.
        output = []
        for item in pool[:max_output]:
            output.append({**item, "plan": self.build_execution_plan(item, gaya=gaya)})

        grade_counts = {
            "A": sum(1 for s in scored if s["grade"] == "A"),
            "B": sum(1 for s in scored if s["grade"] == "B"),
            "C": sum(1 for s in scored if s["grade"] == "C"),
        }

        # P3: catat sinyal ke jurnal untuk kalibrasi threshold (best-effort).
        try:
            from pulse.core.signal_journal import SignalJournal
            SignalJournal().record(output, gaya=gaya)
        except Exception as e:
            log.debug(f"[Funnel] jurnal gagal: {e}")

        return {
            "success": True,
            "gaya": gaya,
            "gaya_label": GAYA_SKALPING[gaya]["label"],
            "count": len(output),
            "candidates": output,
            "grade_counts": grade_counts,
            "funnel": {
                "union": len(union),
                "verified": len(results),
                "scored": len(scored),
                "gugur": verified_attempted - len(results),
                "skipped_by_cost": len(union) - verified_attempted,
                "rejected_peak": rejected_count,
            },
            "market_summary": (
                (
                    f"Tidak ada sinyal layak untuk gaya {GAYA_SKALPING[gaya]['label']}: "
                    f"{rejected_count} emiten yang lolos verifikasi tersaring karena bukti "
                    f"distribusi / heavy dump / peak-rejection terverifikasi. "
                    "RSI tinggi hanya berstatus INFO, bukan alasan penolakan. "
                    "Lebih baik menunggu setup baru daripada beli di pucuk."
                ) if (rejected_count and not output) else (
                    f"{len(output)} sinyal terbaik (Grade A: {grade_counts['A']}, B: {grade_counts['B']}, "
                    f"C: {grade_counts['C']}) dari {len(results)} emiten lolos verifikasi "
                    f"(kandidat awal {len(union)} emiten gabungan semua preset) untuk gaya "
                    f"{GAYA_SKALPING[gaya]['label']}."
                    + (f" {rejected_count} emiten disaring (distribusi/dump/peak terverifikasi)." if rejected_count else "")
                )
            ),
        }
