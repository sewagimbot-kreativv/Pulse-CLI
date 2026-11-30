"""
Two-Stage Scalper Radar
Stage 1: Python Mathematical Screening for Volume Surge, Healthy Volatility Spread, and Asymmetric Absorption (0 Token).
Stage 2: LLM Micro-Synthesizer for Precise Execution Playbook (Trigger, Target, Cut Loss, & Tape Anomaly) (~150 Tokens).
Supports Context-Aware Screening from active screener presets (Whale, Pullback, Sleeper, Scalper, Open=Low).
"""

import asyncio
import inspect
import json
from typing import Any, Dict, List, Optional, Tuple

from pulse.core import price_math as _pm
from pulse.core.data.yfinance import YFinanceFetcher
from pulse.core.analysis.technical import TechnicalAnalyzer
from pulse.core.analysis.kalman import KalmanFilter1D, calculate_kalman_atr_corridor
from pulse.core.analysis.mtf import build_mtf_context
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

# Setup awal wajib scalping 1-day (lihat docs/RADAR_SCALPER_SETUP_2026-11.md)
MIN_SETUP_VOLUME_RATIO = 2.0   # Volume hari ini > 2x Volume MA20 (engine TechnicalAnalyzer)
MIN_RELATIVE_CHANGE_PCT = 1.0  # Syarat saham tetap kuat saat IHSG di bawah Kalman
MIN_VALUE_IDR = 100_000_000.0  # Value Today >= 100M (hard floor absolut)
GC_LOOKBACK_BARS = 3           # Golden cross 15m: EMA21 vs Kalman pada 3 bar terakhir
NO_PROGRESS_BARS = 6           # Deteksi churning: volume tinggi tapi harga datar
NO_PROGRESS_PCT = 0.3
SETUP_RULES = [
    "IHSG>MA; fallback warning",
    "Vol>2xMA20",
    "Value>=100M",
    "Price>VWAP",
]


def idx_tick_size(price: float) -> float:
    """Fraksi harga BEI (tick size) berdasarkan rentang harga saham."""
    return _pm.idx_tick_size(price)


def tick_up(value: float) -> int:
    """Bulatkan ke atas mengikuti fraksi BEI (untuk trigger beli)."""
    return _pm.tick_up(value)


def tick_down(value: float) -> int:
    """Bulatkan ke bawah mengikuti fraksi BEI (untuk cut loss)."""
    return _pm.tick_down(value)


def tick_nearest(value: float) -> int:
    """Bulatkan ke fraksi BEI terdekat (untuk target)."""
    return _pm.tick_nearest(value)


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

    def __init__(self, state_provider=None):
        """
        ``state_provider`` opsional: callable async
        ``(ticker, df=..., df_15m=...) -> orchestrator state``.

        Server menyuntik ``get_orchestrator().get_orchestrated_ticker_state``
        agar radar tidak menghitung ulang indikator/bandarmology.
        """
        self.fetcher = YFinanceFetcher()
        self.tech_analyzer = TechnicalAnalyzer()
        self.bandar_engine = BandarmologyEngine()
        self.ai_client = AIClient()
        self.state_provider = state_provider
        self._fallback_universe_used = False

    async def _engine_state(self, ticker: str, df, df_15m) -> Optional[Dict[str, Any]]:
        """Ambil state engine sekali per ticker, memakai provider bila tersedia."""
        if self.state_provider is not None:
            try:
                state = self.state_provider(ticker, df=df, df_15m=df_15m)
                if inspect.isawaitable(state):
                    state = await state
                if state and (state.get("success") is not False):
                    return state
            except Exception as e:
                log.debug(f"[Scalper Radar] state_provider gagal untuk {ticker}: {e}")

        # Fallback tetap memakai engine yang sama, tanpa LLM/bandarmology duplikat.
        try:
            tech = await self.tech_analyzer.analyze(ticker, df=df)
            mtf = build_mtf_context(df, df_15m, style="scalp")
            atr_val = getattr(tech, "atr_14", None) or float(df["close"].iloc[-1]) * 0.02
            kalman_atr = calculate_kalman_atr_corridor(df, atr_val=atr_val, multiplier=2.0)
            return {
                "success": True,
                "plan": {
                    "vwap": getattr(tech, "vwap", None),
                    "volume_ratio": getattr(tech, "volume_ratio", None),
                },
                "pullback": {"is_healthy": bool(getattr(tech, "is_healthy_pullback", False))},
                "mtf": mtf,
                "kalman_atr": kalman_atr or {},
                "regime": {},
                "whale": {},
                "bandarmology": {},
            }
        except Exception as e:
            log.debug(f"[Scalper Radar] engine state tidak tersedia untuk {ticker}: {e}")
            return None

    @staticmethod
    def _detect_short_golden_cross(df_15m) -> bool:
        """Kalman crossing di atas EMA21 pada 15m (3 bar terakhir).

        Mengikuti kontrak chart-markers.js: ``diff = kalman - ema21`` dan GC
        terjadi saat ``diff`` menembus nol ke positif.
        """
        if df_15m is None or getattr(df_15m, "empty", True):
            return False
        try:
            import pandas as pd

            closes = df_15m["close"].dropna().astype(float).to_numpy()
            if len(closes) < 25:
                return False
            ema = pd.Series(closes).ewm(span=21, adjust=False).mean().to_numpy()
            kalman = KalmanFilter1D().filter(closes)["estimates"]
            start = max(1, len(closes) - GC_LOOKBACK_BARS)
            for i in range(start, len(closes)):
                epsilon = max(0.01, float(closes[i]) * 0.0005)
                prev_diff = kalman[i - 1] - ema[i - 1]
                curr_diff = kalman[i] - ema[i]
                if prev_diff <= 0 and curr_diff > epsilon:
                    return True
        except Exception as e:
            log.debug(f"[Scalper Radar] deteksi GC 15m gagal: {e}")
        return False

    @staticmethod
    def _volume_no_progress(df_15m) -> bool:
        """Volume naik tetapi harga tidak progress = churning/noise."""
        if df_15m is None or getattr(df_15m, "empty", True):
            return False
        try:
            cols = {str(c).lower(): c for c in df_15m.columns}
            close_col, vol_col = cols.get("close"), cols.get("volume")
            if not close_col or not vol_col:
                return False
            closes = df_15m[close_col].dropna().astype(float)
            vols = df_15m[vol_col].dropna().astype(float)
            if len(closes) < NO_PROGRESS_BARS + 1 or len(vols) < NO_PROGRESS_BARS + 1:
                return False
            recent_vol = float(vols.iloc[-NO_PROGRESS_BARS:].mean())
            prior_vol = float(vols.iloc[-(NO_PROGRESS_BARS * 2):-NO_PROGRESS_BARS].mean())
            move_pct = abs(float(closes.iloc[-1]) / float(closes.iloc[-NO_PROGRESS_BARS]) - 1.0) * 100.0
            return recent_vol > prior_vol * 1.3 and move_pct < NO_PROGRESS_PCT
        except Exception:
            return False

    @staticmethod
    def _execution_from_state(state: Dict[str, Any], price: float) -> Dict[str, Any]:
        """Ambil level eksekusi dari trading plan engine bila tersedia."""
        plan = (state or {}).get("plan") or {}
        entry = plan.get("entry_price")
        target = plan.get("tp1")
        stop = plan.get("stop_loss")
        if not entry or not target or not stop:
            return {
                "entry": tick_up(price * 1.008),
                "target": tick_nearest(price * 1.032),
                "cut_loss": tick_down(price * 0.982),
                "rr": 2.0,
                "source": "fallback",
            }
        return {
            "entry": tick_up(float(entry)),
            "target": tick_nearest(float(target)),
            "cut_loss": tick_down(float(stop)),
            "rr": plan.get("rr_ratio") or plan.get("net_rr"),
            "source": "engine",
        }

    async def _ihsg_regime(self):
        """Regime IHSG global (satu fetch, memoized) untuk warning tanpa kandidat."""
        try:
            from pulse.core.analysis.regime import build_regime_context

            bench = await asyncio.to_thread(self.fetcher.get_history_df, "IHSG", "6mo")
            bench_15m = await asyncio.to_thread(
                self.fetcher.get_intraday_df, "IHSG", "60d", "15m"
            )
            if bench is None or getattr(bench, "empty", True):
                return None
            mtf = build_mtf_context(bench, bench_15m, style="scalp")
            return build_regime_context(bench, bench, mtf.get("decision"), style="scalp")
        except Exception as e:
            log.debug(f"[Scalper Radar] regime IHSG tidak tersedia: {e}")
            return None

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
                    "value_traded": c.get("value_traded") or c.get("val"),
                    "volume_ratio_20d": c.get("volume_ratio_20d"),
                    "cr3": round(cr3_val, 1) if cr3_val is not None else None,
                    "phase": phase_str or "Momentum Squeeze",
                    "action": action_str or "SPEC BUY",
                    "notch": notch_val,
                })

        # JALUR 2: Standalone Fallback via Bulk OHLCV Download.
        # Dipakai bila snapshot ada tetapi SEMUANYA gugur di Stage 1 (kasus
        # Watchlist Utama berisi big cap lambat), bukan hanya bila snapshot kosong.
        if not math_candidates and not self._fallback_universe_used:
            self._fallback_universe_used = True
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
                        "value_traded": None,
                        "volume_ratio_20d": None,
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
            "universe_fallback": self._fallback_universe_used,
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
        # Evaluasi 6 kandidat teratas: cukup untuk menyerap saham volume-surge
        # yang masuk lewat jalur tambahan tanpa meledakkan I/O engine.
        top_preliminary = math_candidates[:6]

        # Stage 1B: konfirmasi engine existing -> setup 1-day -> anti-churning.
        # Satu fetch harian + satu fetch 15m per ticker (memoized di fetcher).
        counts = meta_report.setdefault("rejected", {})

        async def _enrich_candidate(c: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            t, px = c["ticker"], float(c["price"])
            chg = float(c.get("change_pct") or 0.0)

            def rej(k: str) -> None:
                counts[k] = counts.get(k, 0) + 1
                return None

            try:
                df = await asyncio.to_thread(self.fetcher.get_history_df, t, "6mo")
                m15 = await asyncio.to_thread(self.fetcher.get_intraday_df, t, "60d", "15m")
                st = await self._engine_state(t, df, m15)
                if not st:
                    return rej("engine_unavailable")
                plan = st.get("plan") or {}
                # Screener sudah mengirim rasio 20D yang terverifikasi; pakai itu
                # lebih dulu, fallback ke volume_ratio dari TechnicalAnalyzer.
                vr = c.get("volume_ratio_20d") or plan.get("volume_ratio")
                vwap = plan.get("vwap")
                if vr is None or float(vr) < MIN_SETUP_VOLUME_RATIO:
                    return rej("volume_lt_2x_ma20")
                if vwap is None or px <= float(vwap):
                    return rej("price_le_vwap")
                val = c.get("value_traded")
                if val is not None and float(val) < MIN_VALUE_IDR:
                    return rej("value_lt_100m")

                mtf = st.get("mtf") or {}
                dec = mtf.get("decision") or {}
                s15 = (mtf.get("states") or {}).get("15m") or {}
                pen = float(dec.get("context_penalty") or 0.0)
                if dec.get("trend") == "BEAR" or s15.get("trend") == "BEAR" or (
                    pen > 1 and dec.get("trend") != "BULL"
                ):
                    return rej("mtf_bear")
                setup = "PULLBACK_15M" if (st.get("pullback") or {}).get("is_healthy") else (
                    "GC_15M" if self._detect_short_golden_cross(m15) else None
                )
                if not setup:
                    return rej("no_pullback_or_gc")

                katr = st.get("kalman_atr") or {}
                wh = st.get("whale") or {}
                bd = st.get("bandarmology") or {}
                churning_note = None
                if katr.get("churning_warning"):
                    if dec.get("trend") == "BULL" and px > float(vwap or 0):
                        reason = katr.get("churning_reason") or "Kalman stretch di pucuk"
                        churning_note = (
                            f"WARNING: {reason} - tren 15m masih BULL dan harga di atas VWAP. "
                            "Sizing ketat, TP dipangkas, bukan veto."
                        )
                    else:
                        return rej("churning_kalman")
                txt = f"{c.get('action','')} {c.get('phase','')}".lower()
                if wh.get("symmetric_crossing_detected") or "pindah kantong" in txt or "symmetric crossing" in txt:
                    return rej("symmetric_crossing")
                if self._volume_no_progress(m15):
                    return rej("churning_no_progress")
                ws = wh.get("status") or "Belum terverifikasi"
                if ws == "Distribusi Whale":
                    return rej("distribusi_whale")

                reg = st.get("regime") or {}
                below = bool(reg.get("ihsg_below_kalman"))
                warn = None
                if below:
                    if chg > MIN_RELATIVE_CHANGE_PCT and px > float(vwap):
                        warn = (
                            f"⚠️ REGIME WARNING: IHSG di bawah Kalman, tetapi {t} relatif kuat "
                            f"(+{chg:.2f}%, price > VWAP). Analisa lanjut; sizing 30%, TP 2.5%, flat 15:30 WIB."
                        )
                    else:
                        return rej("ihsg_bear_stock_weak")

                score = float(c.get("anomaly_score") or 50.0) + 10.0
                cr3 = bd.get("cr3") or c.get("cr3")
                if cr3 is not None and float(cr3) >= 65.0:
                    score += 8.0
                if "akumulasi" in ws.lower():
                    score += 7.0
                verified = bool(st.get("data_verified") or wh or bd)
                if not verified:
                    score = min(score, 70.0)

                return {
                    **c,
                    "anomaly_score": round(min(98.0, max(55.0, score)), 1),
                    "data_verified": verified,
                    "cr3": round(float(cr3), 1) if cr3 is not None else None,
                    "buyer_seller_ratio": wh.get("absorption_ratio"),
                    "bandar_avg": bd.get("bandar_avg") or px,
                    "top_buyer": wh.get("persona") or "—",
                    "whale_status": ws,
                    "phase": (st.get("dow") or {}).get("phase") or c.get("phase") or "",
                    "signal_type": setup,
                    "engine": {
                        "volume_ratio": round(float(vr), 2),
                        "vwap": round(float(vwap), 2),
                        "mtf_trend": dec.get("trend"),
                        "context_penalty": pen,
                    },
                    "execution": self._execution_from_state(st, px),
                    "regime_warning": warn,
                    "churning_warning": churning_note,
                    "ihsg_below_kalman": below,
                    "size_multiplier": reg.get("size_multiplier"),
                    "tp_cap_pct": reg.get("tp_cap_pct"),
                    "symmetric_crossing": False,
                }
            except Exception as e:
                log.debug(f"[Scalper Radar] engine confirmation skipped for {t}: {e}")
                return rej("engine_error")

        tasks = [_enrich_candidate(c) for c in top_preliminary]
        enriched = [e for e in await asyncio.gather(*tasks) if e is not None]
        enriched.sort(key=lambda x: x["anomaly_score"], reverse=True)
        meta_report["funnel"] = {
            "setup_rules": list(SETUP_RULES),
            "math_candidates": len(math_candidates),
            "engine_pass": len(enriched),
            "rejected": dict(counts),
        }
        meta_report["market_summary"] = (
            f"{len(enriched[:max_candidates])} kandidat lolos setup 1-day "
            f"(vol>2xMA20, price>VWAP, MTF 15m/4h, anti-churning) "
            f"dari {len(math_candidates)} kandidat matematika."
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
                        # LLM hanya memperkaya narasi; level harga tetap dari engine.
                        narasi = {k: match[k] for k in ("setup_name", "entry_trigger", "anomaly_note") if k in match}
                        playbook.append({**orig, **narasi, "scalper_score": orig["anomaly_score"]})
                    else:
                        playbook.append(self._generate_deterministic_playbook_item(orig, preset=preset))
                return playbook

        except Exception as e:
            log.info(f"Using fast deterministic scalper playbook fallback: {e}")

        # Instant Deterministic Fallback Playbook (Zero Token, <1ms)
        return [self._generate_deterministic_playbook_item(a, preset=preset) for a in top_anomalies]

    def _generate_deterministic_playbook_item(self, a: Dict[str, Any], preset: str = "scalper") -> Dict[str, Any]:
        """Generate tick-valid execution targets; engine levels diutamakan."""
        px = a["price"]
        ex = a.get("execution") or {}
        trigger_px = int(ex.get("entry") or tick_up(px * 1.008))
        tp_low = int(ex.get("target") or tick_nearest(px * 1.032))
        tp_high = int(ex.get("target") or tick_nearest(px * 1.052))
        sl_px = int(ex.get("cut_loss") or tick_down(px * 0.982))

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

        if a.get("signal_type") == "PULLBACK_15M":
            setup_name = "Pullback 15M · Support Rebound"
        elif a.get("signal_type") == "GC_15M":
            setup_name = "Golden Cross 15M · Fast Momentum"

        if ex.get("source") == "engine":
            target_display = f"Rp {tp_low:,} (engine TP1)"
            cut_display = f"< Rp {sl_px:,} (engine SL)"
        else:
            target_display = (
                f"Rp {tp_low:,} – Rp {tp_high:,} (+3.2% s/d +5.2%) | Swing: Rp {round(px * 1.10):,} (+10%)"
                if preset == "confluence"
                else f"Rp {tp_low:,} – Rp {tp_high:,} (+3.2% s/d +5.2%)"
            )
            cut_display = f"< Rp {sl_px:,} (-1.8%)"

        return {
            **a,
            "scalper_score": a["anomaly_score"],
            "setup_name": setup_name,
            "entry_trigger": entry_trigger,
            "target_quick": target_display,
            "cut_loss": cut_display,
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
        first = playbook[0] if playbook else {}
        regime_obj = await self._ihsg_regime()
        regime = regime_obj.__dict__ if regime_obj is not None else {}
        ihsg_below = bool(first.get("ihsg_below_kalman", regime.get("ihsg_below_kalman", False)))
        if ihsg_below:
            warning = first.get("regime_warning") or (
                "⚠️ REGIME WARNING: IHSG di bawah Kalman. Tidak ada kandidat yang lolos hari ini; "
                "tetap pantau saham dengan kenaikan >1% dan harga di atas VWAP. "
                "Sizing 30%, TP 2.5%, flat sebelum 15:30 WIB bila entry."
            )
        else:
            warning = None
        return {
            "success": True,
            "timestamp": asyncio.get_event_loop().time(),
            "preset": preset,
            "preset_label": p_conf.get("label", preset),
            "count": len(playbook),
            "candidates": playbook,
            "market_summary": meta.get("market_summary", ""),
            "disqualified_big_caps": meta.get("disqualified_big_caps", 0),
            "setup_rules": list(SETUP_RULES),
            "funnel": meta.get("funnel", {}),
            "universe_fallback": bool(meta.get("universe_fallback", False)),
            "ihsg_below_kalman": ihsg_below,
            "regime_warning": warning,
            "size_multiplier": first.get("size_multiplier", regime.get("size_multiplier")),
            "tp_cap_pct": first.get("tp_cap_pct", regime.get("tp_cap_pct")),
        }
