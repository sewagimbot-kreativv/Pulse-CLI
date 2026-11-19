"""Base command classes and shared utilities for Pulse CLI."""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pulse.cli.app import PulseApp

from pulse.utils.logger import get_logger

log = get_logger(__name__)


class Command:
    """Represents a slash command."""

    def __init__(
        self,
        name: str,
        handler: Callable,
        description: str = "",
        usage: str = "",
        aliases: list[str] | None = None,
    ):
        self.name = name
        self.handler = handler
        self.description = description
        self.usage = usage or f"/{name}"
        self.aliases = aliases or []


class BaseCommandHandler:
    """Base handler giving commands access to app state and shared formatting helpers."""

    def __init__(self, app: "PulseApp"):
        self.app = app

    def _evaluate_dynamic_alert(self, stock: Any, technical: Any, dow_phase: str, plan: Any) -> tuple[str, str, str]:
        """
        Evaluate non-biased dynamic alert based on Technical indicators + Volume + Dow Phase.
        Returns tuple of (alert_tag, short_msg, long_msg).
        """
        price = stock.current_price
        rsi = technical.rsi_14 or 50.0
        sma20 = technical.sma_20 or price
        sma50 = technical.sma_50 or price
        macd = technical.macd or 0.0
        macd_sig = technical.macd_signal or 0.0

        pct_to_sma20 = ((price - sma20) / sma20) * 100 if sma20 > 0 else 0.0

        # Determine nearest meaningful structural support (close to trade action)
        if plan and getattr(plan, "stop_loss", None) and plan.stop_loss > 0:
            nearest_sup = plan.stop_loss
        elif technical and getattr(technical, "support_1", None) and technical.support_1 >= price * 0.88:
            nearest_sup = technical.support_1
        elif technical and getattr(technical, "ema_9", None) and technical.ema_9 >= price * 0.88:
            nearest_sup = technical.ema_9
        elif sma20 and sma20 >= price * 0.88:
            nearest_sup = sma20
        else:
            nearest_sup = price * 0.95

        sl_price_str = f"Rp {nearest_sup:,.0f}"

        # 1. Distribution Veto & Retail Trap (>= 3 negative factors, Confluence Veto AVOID, or Dow Distribution)
        veto = getattr(technical, "confluence_veto", "NONE")
        is_dow_dist = "Distribution" in dow_phase or "Distribusi" in dow_phase or "Markdown" in dow_phase
        cmf_val = getattr(technical, "cmf_20", None)
        kalman_release = getattr(technical, "kalman_release", False)

        if not kalman_release and (veto == "AVOID" or is_dow_dist or price < sma20 * 0.980):
            tag = "🚨"
            factors = getattr(technical, "negative_factors", [])
            factors_str = " · ".join(factors[:3]) if factors else "Distribusi Institusi"
            short_msg = f"Veto Distribusi Aktif · {factors_str} · Disiplin SL < {sl_price_str}"
            long_msg = (
                f"🚨 Veto Distribusi Aktif ({factors_str})! "
                f"Blokir beli baru. Bagi pemilik barang, manfaatkan pantulan untuk Sell on Strength dan cut loss mutlak < Rp {nearest_sup:,.0f}."
            )
            return tag, short_msg, long_msg

        # 2. CMF Outflow Warning (Only CMF negative / < 3 negative factors)
        if veto == "WARNING" or (cmf_val is not None and cmf_val < -0.05):
            tag = "⚠️"
            short_msg = f"CMF Outflow Warning (CMF {cmf_val:+.2f}) · Waspada Divergensi · Support Rp{nearest_sup:,.0f}"
            long_msg = (
                f"⚠️ Divergensi CMF ({cmf_val:+.2f}). "
                f"Pelemahan aliran dana terdeteksi. Pangkas alokasi lot 50% dan amankan support Rp {nearest_sup:,.0f}."
            )
            return tag, short_msg, long_msg

        # 3. Overbought Pullback Warning (RSI >= 70)
        if rsi >= 70:
            tag = "⚠️"
            short_msg = f"RSI OB · koreksi dlm batas wajar · Support Rp{nearest_sup:,.0f}"
            long_msg = f"RSI overbought ({rsi:.1f}), potensi koreksi dlm batas wajar 3-5%. Wait & see di area support terdekat (Rp {nearest_sup:,.0f})."
            return tag, short_msg, long_msg

        # 4. Ride Wave Pullback (Healthy Dip near Support in Uptrend / Accumulation / Pre-Markup, must have healthy CMF)
        if 0.0 <= pct_to_sma20 <= 2.5 and price >= sma50 and (cmf_val is None or cmf_val >= -0.02):
            tag = "🌊"
            short_msg = f"Ride Wave Akumulasi · ayunan di atas support · Support Rp{nearest_sup:,.0f}"
            long_msg = f"Struktur ride wave dalam fase akumulasi terkonfirmasi. Harga bergerak konsisten mengikuti ayunan support terdekat (Rp {nearest_sup:,.0f}). Area entry sehat."
            return tag, short_msg, long_msg

        # 5. Oversold Rebound (RSI <= 35)
        if rsi <= 35:
            tag = "🔄"
            short_msg = f"Oversold Rebound · RSI {rsi:.1f} · Perhatikan bullish reversal"
            long_msg = f"Terdeteksi sinyal awal perubahan arah dari support (RSI {rsi:.1f}). Perhatikan konfirmasi candle bullish reversal."
            return tag, short_msg, long_msg

        # 6. Dow Phase 2 Pre-Markup / Volatility Squeeze
        if "Pre-Markup" in dow_phase or "Phase 2" in dow_phase:
            tag = "🟢"
            short_msg = f"Struktur Teknikal Sehat · Fase 2 Pre-Markup · Support Rp{nearest_sup:,.0f}"
            long_msg = f"Struktur teknikal sehat di Fase 2 Pre-Markup. Titik entry sehat untuk akumulasi bertahap dengan support terdekat (Rp {nearest_sup:,.0f})."
            return tag, short_msg, long_msg

        # 7. Default / Healthy Staging
        tag = "🟢"
        short_msg = f"Entry Sehat · akumulasi bertahap · Support Rp{nearest_sup:,.0f}"
        long_msg = f"Struktur teknikal sehat dalam pergerakan wajar. Akumulasi bertahap sesuai manajemen risiko dengan support terdekat (Rp {nearest_sup:,.0f})."
        return tag, short_msg, long_msg

    def _get_3_session_dots(self, stock: Any, technical: Any) -> tuple[str, str]:
        """
        Compute dynamic 3-dot signal sequences representing the last 3 trading sessions (T-2, T-1, T-0)
        for both Trend and Momentum.
        """
        t_dots = []
        m_dots = []
        try:
            import pandas as pd
            import yfinance as yf
            ticker_clean = getattr(stock, "symbol", getattr(stock, "ticker", "ERAA")).upper()
            formatted = ticker_clean if ticker_clean.endswith(".JK") or ticker_clean.startswith("^") else f"{ticker_clean}.JK"
            df = yf.Ticker(formatted).history(period="20d")
            if not df.empty and len(df) >= 3:
                df["SMA20"] = df["Close"].rolling(window=min(20, len(df)), min_periods=1).mean()
                df["PCT"] = df["Close"].pct_change()
                last_3 = df.tail(3)
                rsi_curr = technical.rsi_14 or 50.0
                macd_val = technical.macd or 0.0
                macd_sig = technical.macd_signal or 0.0

                for i in range(len(last_3)):
                    c_close = float(last_3["Close"].iloc[i])
                    c_sma20 = float(last_3["SMA20"].iloc[i])
                    c_pct = float(last_3["PCT"].iloc[i]) if not pd.isna(last_3["PCT"].iloc[i]) else 0.0

                    # 1. Trend Dot
                    if i == len(last_3) - 1:
                        if rsi_curr >= 70:
                            t_dots.append("🟡")
                        elif c_close >= c_sma20:
                            t_dots.append("🟢")
                        elif rsi_curr <= 35:
                            t_dots.append("🔴")
                        else:
                            t_dots.append("🟡")
                    else:
                        if c_close >= c_sma20 and c_pct >= 0:
                            t_dots.append("🟢")
                        elif c_close < c_sma20 and c_pct < 0:
                            t_dots.append("🔴")
                        else:
                            t_dots.append("🟡")

                    # 2. Momentum Dot
                    if i == len(last_3) - 1:
                        if macd_val > 0 and macd_val > macd_sig:
                            m_dots.append("🟢")
                        elif rsi_curr >= 70:
                            m_dots.append("🟡")
                        elif rsi_curr <= 35 or (macd_val < 0 and macd_val < macd_sig):
                            m_dots.append("🔴")
                        else:
                            m_dots.append("🟡")
                    else:
                        if c_pct >= 0.015:
                            m_dots.append("🟢")
                        elif c_pct <= -0.015:
                            m_dots.append("🔴")
                        else:
                            m_dots.append("🟡")
        except Exception:
            pass

        # Fallback to default sequences if history unavailable
        while len(t_dots) < 3:
            t_dots.append("🟢" if (technical.trend.value if hasattr(technical.trend, "value") else "bullish") == "bullish" else "🟡")
        while len(m_dots) < 3:
            m_dots.append("🟢" if (technical.rsi_14 or 50) >= 50 else "🟡")

        return "".join(t_dots[-3:]), "".join(m_dots[-3:])
