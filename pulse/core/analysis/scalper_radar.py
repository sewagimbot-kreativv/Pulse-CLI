"""
Two-Stage Scalper Radar
Stage 1: Python Mathematical Screening for Volume Surge, Healthy Volatility Spread, and Asymmetric Absorption (0 Token).
Stage 2: LLM Micro-Synthesizer for Precise Execution Playbook (Trigger, Target, Cut Loss, & Tape Anomaly) (~150 Tokens).
Supports Context-Aware Screening from active screener presets (Whale, Pullback, Sleeper, Scalper, Open=Low).
"""

import asyncio
import json
import math
from typing import Any, Dict, List, Optional, Tuple

from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.core.analysis.kalman import calculate_kalman_atr_corridor
from pulse.core.analysis.bandarmology.engine import BandarmologyEngine
from pulse.ai.client import AIClient
from pulse.utils.logger import get_logger

log = get_logger(__name__)

# Konfigurasi preset screener terintegrasi untuk Scalper Radar
PRESET_CONFIG: Dict[str, Dict[str, Any]] = {
    "whale": {
        "label": "Whale Detector",
        "setup_name": "Whale Absorption Scalp",
        "desc": "Scalping momentum memanfaatkan serapan agresif broker paus saat menembus pivot harga.",
        "min_spread": 2.2,
    },
    "confluence": {
        "label": "Triple Confluence",
        "setup_name": "Triple Confluence Super Setup",
        "desc": "Setup Grade S++ irisan serapan Paus, ledakan volume Spike, dan struktur Uptrend.",
        "min_spread": 2.2,
    },
    "pullback": {
        "label": "Pullback Sehat",
        "setup_name": "Support Rebound Scalp",
        "desc": "Scalping pantulan teknikal dari area support atau demand koridor Kalman.",
        "min_spread": 2.0,
    },
    "sleeper": {
        "label": "Akumulasi Senyap",
        "setup_name": "Compression Squeeze Breakout",
        "desc": "Scalping letupan volume setelah fase akumulasi dan kompresi harga ketat.",
        "min_spread": 2.2,
    },
    "scalper": {
        "label": "Scalper Momentum",
        "setup_name": "High-Velocity Volume Spike",
        "desc": "Fast scalping memanfaatkan lonjakan volume harian dan breakout New High.",
        "min_spread": 2.5,
    },
    "open_low": {
        "label": "Open = Low",
        "setup_name": "Open=Low Morning Ignition",
        "desc": "Fast scalping pagi dengan harga pembukaan sama persis dengan harga terendah harian.",
        "min_spread": 2.0,
    },
    "miners": {
        "label": "Komoditas & Energi",
        "setup_name": "Commodity Flow Scalp",
        "desc": "Scalping momentum sektoral komoditas dan energi.",
        "min_spread": 2.2,
    },
    "banking": {
        "label": "Sektor Perbankan",
        "setup_name": "Banking Momentum",
        "desc": "Scalping sektoral perbankan.",
        "min_spread": 2.5,
    },
    "watchlist": {
        "label": "Watchlist Utama",
        "setup_name": "Active Watchlist Scalp",
        "desc": "Scalping emiten paling aktif dan likuid dari watchlist utama.",
        "min_spread": 2.2,
    },
}

# Emiten kapitalisasi raksasa & defensif dengan antrean super tebal yang kaku untuk 1-day scalping
SLUGGISH_BIG_CAPS = {
    "BBCA", "BBRI", "BMRI", "BBNI", "TLKM", "ASII", "UNTR", "ICBP", "CPIN", "KLBF", "AMRT", "PTBA", "PGAS"
}

# Batas guardrail P0 (asumsi, bisa dituning dari hasil jurnal sinyal)
MAX_CHANGE_PCT = 15.0   # Di atas ini dianggap sudah lari / mendekati ARA (dilarang chase)
MIN_CHANGE_PCT = -7.0   # Di bawah ini dianggap mendekati ARB / tekanan jual ekstrem
MAX_TICK_PCT = 1.0      # 1 tick fraksi BEI tidak boleh > 1% harga (SL 1.8% harus muat beberapa tick)


def idx_tick_size(price: float) -> float:
    """Fraksi harga BEI (tick size) berdasarkan rentang harga saham."""
    if price < 200:
        return 1.0
    if price < 500:
        return 2.0
    if price < 2000:
        return 5.0
    if price < 5000:
        return 10.0
    return 25.0


def tick_up(value: float) -> int:
    """Bulatkan ke atas mengikuti fraksi BEI (untuk trigger beli)."""
    tick = idx_tick_size(value)
    return int(math.ceil(value / tick) * tick)


def tick_down(value: float) -> int:
    """Bulatkan ke bawah mengikuti fraksi BEI (untuk cut loss)."""
    tick = idx_tick_size(value)
    return int(math.floor(value / tick) * tick)


def tick_nearest(value: float) -> int:
    """Bulatkan ke fraksi BEI terdekat (untuk target)."""
    tick = idx_tick_size(value)
    return int(round(value / tick) * tick)


# Default radar universe focused on high beta, active liquidity, and momentum candidates (bebas saham gajah)
DEFAULT_SCALPER_UNIVERSE = [
    "BRMS", "ANTM", "MEDC", "PANI", "DEWA",
    "PTRO", "CUAN", "BRIS", "ERAA", "PSAB",
    "BUMI", "MDKA", "TINS", "SGER", "DOID",
    "ARTO", "ACES", "MAPI", "ADRO", "INCO"
]


class TwoStageScalperRadar:
    """
    Two-Stage Radar for daily scalping hidden gems:
    - Stage 1: Algorithmic screening for pre-breakout anomalies with Big Cap Guardrail.
    - Stage 2: AI micro-synthesis for precise execution triggers based on parent preset context.
    """

    def __init__(self):
        self.fetcher = YFinanceFetcher()
        self.tech_analyzer = TechnicalAnalyzer()
        self.bandar_engine = BandarmologyEngine()
        self.ai_client = AIClient()

    async def scan_top_anomalies(
        self,
        universe: Optional[List[str]] = None,
        candidate_snapshots: Optional[List[Dict[str, Any]]] = None,
        max_candidates: int = 3,
        preset: str = "scalper",
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Stage 1: Context-Aware parallel screening across universe or parent screener matrix.
        Stage 1A: Evaluasi kelayakan scalping (Spread >= 2.0%, Vol Surge, Diskualifikasi Big Cap Lambat).
        Stage 1B: Targeted Bandarmology enrichment only for top mathematical setups.
        """
        import yfinance as yf
        import pandas as pd

        p_conf = PRESET_CONFIG.get(preset, PRESET_CONFIG["scalper"])
        min_allowed_spread = p_conf.get("min_spread", 2.2)

        # GUARDRAIL SUSPENSI: Ambil blacklist saham yang sedang disuspensi bursa IDX
        try:
            from pulse.core.data.market_scanner import MarketUniverseScanner
            suspended_tickers = await MarketUniverseScanner.get_idx_suspended_tickers()
        except Exception:
            suspended_tickers = set()

        math_candidates = []
        disqualified_big_caps = []
        low_spread_count = 0

        # JALUR 1: Single Source of Truth — Konsumsi langsung snapshot kandidat dari Screener Matrix Menu aktif
        if candidate_snapshots and len(candidate_snapshots) > 0:
            for c in candidate_snapshots:
                ticker = (c.get("ticker") or c.get("code") or "").strip().upper()
                if not ticker or ticker in suspended_tickers:
                    continue

                curr_price = float(c.get("price") or c.get("close") or 0.0)
                if curr_price < 55.0:
                    continue

                change_pct = float(c.get("change_pct") or 0.0)

                # GUARDRAIL ARA/ARB: dilarang chase saham yang sudah lari atau terkunci
                if change_pct >= MAX_CHANGE_PCT or change_pct <= MIN_CHANGE_PCT:
                    continue
                # GUARDRAIL TICK: 1 fraksi BEI tidak boleh terlalu besar dibanding harga
                if idx_tick_size(curr_price) / curr_price * 100.0 > MAX_TICK_PCT:
                    continue

                high_val = float(c.get("high")) if c.get("high") is not None else curr_price
                low_val = float(c.get("low")) if c.get("low") is not None else curr_price

                # Hitung spread harian
                if curr_price > 0 and high_val > low_val:
                    daily_spread_pct = ((high_val - low_val) / curr_price) * 100.0
                else:
                    daily_spread_pct = max(1.2, abs(change_pct) * 1.2)

                # GUARDRAIL 1: Diskualifikasi Big Cap Lambat (antrean bid tebal ratusan ribu lot & spread sempit)
                if ticker in SLUGGISH_BIG_CAPS:
                    if daily_spread_pct < 4.0 and change_pct < 4.5:
                        disqualified_big_caps.append(ticker)
                        log.debug(f"[Scalper Radar] Disqualifying big cap {ticker}: spread {daily_spread_pct:.1f}% < 4.0%")
                        continue

                # GUARDRAIL 2: Minimum Volatility Space (Wajib ada ruang gerak harga untuk scalping cuan 2-4%)
                if daily_spread_pct < min_allowed_spread and abs(change_pct) < 2.0:
                    low_spread_count += 1
                    continue

                rvol = float(c.get("rel_vol") or 1.0)
                cr3_raw = c.get("cr3")
                cr3_val = float(cr3_raw) if cr3_raw is not None else None
                phase_str = str(c.get("phase") or "")
                action_str = str(c.get("action") or "")
                notch_val = str(c.get("notch") or "")

                # Mathematical Scalping Anomaly Scoring (0 - 100)
                score = 40.0

                # 1. Volatility Space Bonus (Spread sehat antara 2.5% s/d 8.0%)
                if 2.5 <= daily_spread_pct <= 7.5:
                    score += 18.0
                elif daily_spread_pct > 7.5:
                    score += 12.0
                elif daily_spread_pct < 2.0:
                    score -= 15.0

                # 2. Volume Surge (Relative Volume Explosion)
                if rvol >= 2.0:
                    score += 22.0
                elif rvol >= 1.4:
                    score += 16.0
                elif rvol >= 1.1:
                    score += 8.0
                elif rvol < 0.7:
                    score -= 15.0

                # 3. Momentum & Price Action
                if 1.0 <= change_pct <= 5.5:
                    score += 15.0  # Momentum manis tanpa kejar pucuk
                elif 0.0 <= change_pct < 1.0:
                    score += 8.0
                elif change_pct > 7.0:
                    score -= 5.0  # Waspada overextended pucuk
                elif change_pct < -2.0:
                    score -= 15.0  # Tertekan jual kuat

                # 4. Preset-Specific Context Synergies
                if preset == "whale":
                    if notch_val in ["gold", "green"] or "whale" in phase_str.lower() or "syndicate" in phase_str.lower():
                        score += 12.0
                elif preset == "open_low":
                    if "open=low" in action_str.lower() or "open=low" in phase_str.lower():
                        score += 15.0
                elif preset == "pullback":
                    if "pullback" in action_str.lower() or notch_val == "gold":
                        score += 12.0
                elif preset == "sleeper":
                    if 0.8 <= rvol <= 2.2 and abs(change_pct) <= 2.5:
                        score += 12.0
                elif preset == "scalper":
                    if rvol >= 1.4 and change_pct >= 1.5:
                        score += 15.0
                elif preset == "confluence":
                    if "triple" in action_str.lower() or "confluence" in phase_str.lower() or notch_val == "gold":
                        score += 18.0

                # 5. Concentration CR3
                if cr3_val is not None and cr3_val >= 70.0:
                    score += 12.0
                elif cr3_val is not None and cr3_val >= 60.0:
                    score += 7.0

                math_candidates.append({
                    "ticker": ticker,
                    "name": c.get("name") or ticker,
                    "price": curr_price,
                    "change_pct": round(change_pct, 2),
                    "anomaly_score": round(score, 1),
                    "daily_spread_pct": round(daily_spread_pct, 2),
                    "rvol": round(rvol, 2),
                    "cr3": round(cr3_val, 1) if cr3_val is not None else None,
                    "phase": phase_str or "Momentum Squeeze",
                    "action": action_str or "SPEC BUY",
                    "notch": notch_val,
                })

        # JALUR 2: Standalone Fallback via Bulk OHLCV Download (Hanya bila tidak ada snapshot screener sama sekali)
        if not math_candidates and candidate_snapshots is None:
            candidates_pool = universe or DEFAULT_SCALPER_UNIVERSE
            formatted_tickers = [f"{t.strip().upper()}.JK" for t in candidates_pool]

            try:
                bulk_df = await asyncio.to_thread(
                    yf.download,
                    tickers=formatted_tickers,
                    period="1mo",
                    group_by="ticker",
                    progress=False,
                    threads=True,
                )
            except Exception as e:
                log.warning(f"Bulk download failed, falling back: {e}")
                bulk_df = None

            for ticker in candidates_pool:
                t_clean = ticker.strip().upper()
                if t_clean in suspended_tickers:
                    continue
                t_jk = f"{t_clean}.JK"

                try:
                    df = None
                    if bulk_df is not None and not bulk_df.empty:
                        if isinstance(bulk_df.columns, pd.MultiIndex):
                            if t_jk in bulk_df.columns.levels[0]:
                                df = bulk_df[t_jk].dropna(how="all").copy()
                        elif t_jk in bulk_df.columns:
                            df = bulk_df.copy()

                    if df is None or len(df) < 10:
                        df = await asyncio.to_thread(self.fetcher.get_history_df, t_clean, "1mo")

                    if df is None or len(df) < 10:
                        continue

                    df.columns = [str(col).lower() for col in df.columns]
                    if "close" not in df.columns:
                        continue

                    curr_price = float(df["close"].iloc[-1])
                    if curr_price < 55:
                        continue

                    prev_close = float(df["close"].iloc[-2]) if len(df) >= 2 else curr_price
                    change_pct = ((curr_price - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0

                    high_val = float(df["high"].iloc[-1]) if "high" in df.columns else curr_price
                    low_val = float(df["low"].iloc[-1]) if "low" in df.columns else curr_price
                    daily_spread_pct = ((high_val - low_val) / curr_price * 100.0) if curr_price > 0 else 5.0

                    # GUARDRAIL: Diskualifikasi Big Cap
                    if t_clean in SLUGGISH_BIG_CAPS:
                        if daily_spread_pct < 4.0 and change_pct < 4.5:
                            disqualified_big_caps.append(t_clean)
                            continue

                    if daily_spread_pct < min_allowed_spread and abs(change_pct) < 2.0:
                        continue

                    # GUARDRAIL ARA/ARB & TICK (sama dengan jalur snapshot)
                    if change_pct >= MAX_CHANGE_PCT or change_pct <= MIN_CHANGE_PCT:
                        continue
                    if idx_tick_size(curr_price) / curr_price * 100.0 > MAX_TICK_PCT:
                        continue

                    # Volume surge
                    rvol = 1.0
                    if "volume" in df.columns:
                        vol_series = df["volume"]
                        avg_vol = float(vol_series.rolling(window=5).mean().iloc[-1] or 1.0)
                        rvol = float(df["volume"].iloc[-1]) / max(1.0, avg_vol)

                    # Kalman Corridor & Velocity
                    atr = curr_price * 0.02
                    if len(df) >= 14 and "high" in df.columns and "low" in df.columns:
                        tr = (df["high"] - df["low"]).rolling(window=14).mean()
                        if not tr.empty and pd.notna(tr.iloc[-1]):
                            atr = float(tr.iloc[-1])

                    kalman = calculate_kalman_atr_corridor(df, atr_val=atr, multiplier=2.0)
                    velocity = kalman.get("velocity_pct", 0.0) if kalman else 0.0

                    # Mathematical Scoring
                    score = 42.0
                    if 2.5 <= daily_spread_pct <= 7.5:
                        score += 18.0
                    elif daily_spread_pct > 7.5:
                        score += 12.0
                    elif daily_spread_pct < 2.0:
                        score -= 15.0

                    if rvol >= 1.8:
                        score += 20.0
                    elif rvol >= 1.3:
                        score += 14.0
                    elif rvol < 0.7:
                        score -= 15.0

                    if velocity >= 0.3:
                        score += 12.0

                    if 1.0 <= change_pct <= 5.5:
                        score += 15.0
                    elif change_pct >= 0:
                        score += 8.0

                    math_candidates.append({
                        "ticker": t_clean,
                        "name": t_clean,
                        "price": curr_price,
                        "change_pct": round(change_pct, 2),
                        "anomaly_score": round(score, 1),
                        "daily_spread_pct": round(daily_spread_pct, 2),
                        "rvol": round(rvol, 2),
                        "cr3": None,
                        "phase": "Breakout Momentum",
                        "action": "SPEC BUY",
                        "notch": "green",
                    })
                except Exception as e:
                    log.debug(f"Error evaluating candidate {ticker}: {e}")

        meta_report = {
            "preset": preset,
            "preset_label": p_conf.get("label", preset),
            "disqualified_big_caps": len(disqualified_big_caps),
            "disqualified_list": disqualified_big_caps,
            "market_summary": "",
        }

        if not math_candidates:
            if disqualified_big_caps:
                meta_report["market_summary"] = (
                    f"Seluruh emiten pada kategori {p_conf.get('label', preset)} teridentifikasi sebagai Big Cap defensif "
                    f"({', '.join(disqualified_big_caps[:4])}) dengan spread tipis (< 2.5%) yang terlalu kaku untuk scalping 1-day. "
                    f"Silakan beralih ke preset Whale Detector, Pullback Sehat, atau Scalper Momentum."
                )
            else:
                meta_report["market_summary"] = (
                    f"Belum ada emiten di kategori {p_conf.get('label', preset)} yang memiliki lonjakan volume "
                    f"dan volatilitas spread memadai (>= {min_allowed_spread}%) untuk setup scalper saat ini."
                )
            return [], meta_report

        # Sort by math anomaly score descending
        math_candidates.sort(key=lambda x: x["anomaly_score"], reverse=True)
        top_preliminary = math_candidates[:4]

        # Stage 1B: Targeted Bandarmology Enrichment for Top Candidates in parallel
        async def _enrich_with_bandarmology(c: Dict[str, Any]) -> Dict[str, Any]:
            t = c["ticker"]
            px = c["price"]
            try:
                bm = await self.bandar_engine.analyze(t, days=5)
                if bm:
                    cr3 = bm.cr3 or c.get("cr3")
                    top_buyer_code = bm.most_consistent_buyer or (
                        bm.raw_summaries[-1].top_buyers[0].broker_code
                        if (bm.raw_summaries and bm.raw_summaries[-1].top_buyers)
                        else "Insti"
                    )
                    top_buyer_name = self.bandar_engine.profiler.get_name(top_buyer_code)
                    whale_status = bm.whale.status.value if bm.whale else "Belum terverifikasi"
                    # VETO P0: distribusi whale tidak boleh masuk daftar scalp
                    if whale_status == "Distribusi Whale":
                        return None
                    phase = bm.accumulation_phase.value or c.get("phase", "Accumulation")

                    # Asymmetric bonus
                    buyer_seller_ratio = 1.0
                    if bm.raw_summaries and bm.raw_summaries[-1].bandar:
                        b_det = bm.raw_summaries[-1].bandar
                        if b_det.total_buyer > 0:
                            buyer_seller_ratio = b_det.total_seller / max(1, b_det.total_buyer)

                    score = c["anomaly_score"]
                    if cr3 is not None and cr3 >= 65.0:
                        score += 8.0
                    if buyer_seller_ratio >= 1.4:
                        score += 7.0
                    if bm.foreign_net_total < -20_000_000_000 and bm.smart_money_net_total < -20_000_000_000:
                        score -= 25.0

                    return {
                        **c,
                        "anomaly_score": round(min(98.0, max(50.0, score)), 1),
                        "data_verified": True,
                        "cr3": round(cr3, 1) if cr3 is not None else None,
                        "buyer_seller_ratio": round(buyer_seller_ratio, 1),
                        "bandar_avg": round(bm.bandar_avg or px),
                        "top_buyer": f"{top_buyer_code} ({top_buyer_name})",
                        "whale_status": whale_status,
                        "phase": phase,
                    }
            except Exception as e:
                log.debug(f"Bandarmology enrichment skipped for {t}: {e}")

            # Fallback P0: TANPA estimasi karangan. Data broker tidak terverifikasi,
            # sehingga skor dibatasi agar tidak mengungguli kandidat yang terverifikasi.
            return {
                **c,
                "anomaly_score": round(min(70.0, c["anomaly_score"]), 1),
                "data_verified": False,
                "cr3": None,
                "buyer_seller_ratio": None,
                "bandar_avg": None,
                "top_buyer": "—",
                "whale_status": "Belum terverifikasi",
                "phase": c.get("phase", "Accumulation"),
            }

        tasks = [_enrich_with_bandarmology(c) for c in top_preliminary]
        enriched = [e for e in await asyncio.gather(*tasks) if e is not None]
        enriched.sort(key=lambda x: x["anomaly_score"], reverse=True)

        meta_report["market_summary"] = (
            f"Ditemukan {len(enriched[:max_candidates])} emiten dengan setup scalper terkuat dari kategori {p_conf.get('label', preset)}."
        )

        return enriched[:max_candidates], meta_report

    async def generate_scalp_playbook(
        self, anomalies: List[Dict[str, Any]], preset: str = "scalper"
    ) -> List[Dict[str, Any]]:
        """
        Stage 2: Micro-synthesize execution playbook using LLM (~150 tokens)
        with strict 4.0s timeout and instant deterministic fallback tailored to active preset.
        """
        if not anomalies:
            return []

        p_conf = PRESET_CONFIG.get(preset, PRESET_CONFIG["scalper"])
        top_anomalies = anomalies[:3]
        mini_payload = []
        for a in top_anomalies:
            mini_payload.append({
                "ticker": a["ticker"],
                "price": a["price"],
                "bandar_avg": a.get("bandar_avg", a["price"]),
                "spread_pct": a["daily_spread_pct"],
                "rvol": a["rvol"],
                "cr3": a.get("cr3", 60.0),
                "top_buyer": a.get("top_buyer", "Insti"),
                "whale_status": a.get("whale_status", "Netral"),
            })

        # Try LLM generation with strict 4.0 second timeout
        try:
            sys_prompt = (
                f"Bertindaklah sebagai Master Scalper & Tape Reader BEI. "
                f"Konteks strategi: {p_conf.get('label', preset)} ({p_conf.get('setup_name')}). "
                "Hasilkan playbook scalping harian berformat JSON list valid untuk kandidat saham ini. "
                "Syarat mutlak: Tanpa basa-basi, tanpa markdown pembuka, tanpa pengantar. "
                "Format persis: [{\"ticker\": \"XXX\", \"setup_name\": \"...\", \"entry_trigger\": \"...\", \"target_quick\": \"...\", \"cut_loss\": \"...\", \"anomaly_note\": \"...\"}]"
            )
            user_msg = f"Data saham anomali (Preset: {p_conf.get('label', preset)}):\n{json.dumps(mini_payload)}"

            ai_res = await asyncio.wait_for(
                self.ai_client.chat(
                    message=user_msg,
                    system_prompt=sys_prompt,
                    use_history=False,
                    temperature=0.2,
                    max_tokens=600,
                ),
                timeout=4.0
            )

            # Clean markdown codeblocks if returned
            clean_res = ai_res.strip()
            if clean_res.startswith("```"):
                lines = clean_res.split("\n")
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].startswith("```"):
                    lines = lines[:-1]
                clean_res = "\n".join(lines).strip()

            parsed_json = json.loads(clean_res)
            if isinstance(parsed_json, list) and len(parsed_json) > 0:
                playbook = []
                for orig in top_anomalies:
                    t = orig["ticker"]
                    match = next((item for item in parsed_json if item.get("ticker") == t), None)
                    if match:
                        playbook.append({**orig, **match, "scalper_score": orig["anomaly_score"]})
                    else:
                        playbook.append(self._generate_deterministic_playbook_item(orig, preset=preset))
                return playbook

        except Exception as e:
            log.info(f"Using fast deterministic scalper playbook fallback: {e}")

        # Instant Deterministic Fallback Playbook (Zero Token, <1ms)
        return [self._generate_deterministic_playbook_item(a, preset=preset) for a in top_anomalies]

    def _generate_deterministic_playbook_item(self, a: Dict[str, Any], preset: str = "scalper") -> Dict[str, Any]:
        """Generate sharp deterministic execution targets tailored to preset without LLM."""
        px = a["price"]
        trigger_px = tick_up(px * 1.008)
        tp_low = tick_nearest(px * 1.032)
        tp_high = tick_nearest(px * 1.052)
        sl_px = tick_down(px * 0.982)

        p_conf = PRESET_CONFIG.get(preset, PRESET_CONFIG["scalper"])
        top_buyer = a.get("top_buyer", "Insti")
        cr3 = a.get("cr3")
        cr3_txt = f"{cr3}%" if cr3 is not None else "belum terverifikasi"
        top_buyer_txt = top_buyer if top_buyer not in (None, "", "—") else "belum terverifikasi"
        bandar_txt = f"Rp {round(a['bandar_avg']):,}" if a.get("bandar_avg") else "belum terverifikasi"
        bandar_avg = a.get("bandar_avg") or px
        rvol = a.get("rvol", 1.0)

        # Context-aware setup naming and trigger guidance
        if preset == "whale":
            setup_name = "Whale Absorption Scalp"
            entry_trigger = f"Hajar kanan saat tembus Rp {trigger_px:,} seiring serapan broker {top_buyer_txt}"
            anomaly_note = f"Didukung serapan paus broker {top_buyer_txt} (CR3 {cr3_txt}) di atas modal bandar {bandar_txt}."
        elif preset == "pullback":
            setup_name = "Support Rebound Scalp"
            entry_trigger = f"Entry saat harga memantul di Rp {trigger_px:,} dengan konfirmasi bid tebal"
            anomaly_note = f"Rebound teknikal dari batas demand dengan serapan {top_buyer_txt} & akumulasi terjaga."
        elif preset == "sleeper":
            setup_name = "Compression Squeeze Breakout"
            entry_trigger = f"Buy on breakout saat harga menembus Rp {trigger_px:,} dengan lonjakan volume"
            anomaly_note = f"Pelepasan kompresi harga setelah fase akumulasi senyap broker {top_buyer_txt}."
        elif preset == "open_low":
            setup_name = "Open=Low Morning Ignition"
            entry_trigger = f"Haka selama harga bertahan di atas level Open (Rp {trigger_px:,})"
            anomaly_note = f"Konfirmasi Open=Low dengan dorongan volume {rvol:.1f}x dan akumulasi broker {top_buyer_txt}."
        elif preset == "scalper":
            setup_name = "High-Velocity Volume Spike"
            entry_trigger = f"Hajar kanan saat tembus New High di Rp {trigger_px:,} dengan momentum volume"
            anomaly_note = f"Lonjakan volume {rvol:.1f}x mengonfirmasi ekspansi spread dan dominasi {top_buyer_txt}."
        elif preset == "confluence":
            setup_name = "Triple Confluence Super Setup"
            swing_tp = round(px * 1.10)
            entry_trigger = f"Haka bertahap saat tembus Rp {trigger_px:,} terkonfirmasi volume {rvol:.1f}x & serapan {top_buyer_txt}"
            anomaly_note = f"Triple Confluence: Serapan paus {top_buyer_txt} (CR3 {cr3_txt}) mengonfirmasi struktur tren & momentum spike."
        else:
            setup_name = p_conf.get("setup_name", "Momentum Scalper Play")
            entry_trigger = f"Hajar kanan jika tembus Rp {trigger_px:,} dengan antrean bid tebal"
            anomaly_note = f"Broker {top_buyer_txt} dominan serap suplai (CR3 {cr3_txt}) di dekat modal bandar {bandar_txt}."

        target_display = (
            f"Rp {tp_low:,} – Rp {tp_high:,} (+3.2% s/d +5.2%) | Swing: Rp {round(px * 1.10):,} (+10%)"
            if preset == "confluence"
            else f"Rp {tp_low:,} – Rp {tp_high:,} (+3.2% s/d +5.2%)"
        )

        return {
            **a,
            "scalper_score": a["anomaly_score"],
            "setup_name": setup_name,
            "entry_trigger": entry_trigger,
            "target_quick": target_display,
            "cut_loss": f"< Rp {sl_px:,} (-1.8%)",
            "anomaly_note": anomaly_note,
        }

    async def get_radar_report(
        self,
        preset: str = "scalper",
        universe: Optional[List[str]] = None,
        candidate_snapshots: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Complete two-stage pipeline execution with Context-Aware Preset and Scalp Guardrail."""
        p_conf = PRESET_CONFIG.get(preset, PRESET_CONFIG["scalper"])
        anomalies, meta = await self.scan_top_anomalies(
            universe=universe,
            candidate_snapshots=candidate_snapshots,
            preset=preset,
        )
        playbook = await self.generate_scalp_playbook(anomalies, preset=preset)
        return {
            "success": True,
            "timestamp": asyncio.get_event_loop().time(),
            "preset": preset,
            "preset_label": p_conf.get("label", preset),
            "count": len(playbook),
            "candidates": playbook,
            "market_summary": meta.get("market_summary", ""),
            "disqualified_big_caps": meta.get("disqualified_big_caps", 0),
        }
