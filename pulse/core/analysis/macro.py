"""Live Macro Regime Engine for IDX / IHSG.

Pulls dynamic sovereign risk indicators without hardcoding:
- Indonesia 5-Year CDS (Credit Default Swap)
- Indonesia 10-Year Government Bond Yield (ID10Y)
- US 10-Year Treasury Yield (US10Y)
- Yield Spread (ID10Y - US10Y)
- USD/IDR Currency Rate & IHSG Index

Determines actionable Macro Regime (DEFENSIVE / STOP vs ALL-OUT ACCUMULATION).
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional
import httpx

from pulse.utils.logger import get_logger

log = get_logger(__name__)


class MacroRegime(str, Enum):
    DEFENSIVE = "DEFENSIVE (STOP / CASH IS KING)"
    CAUTIOUS = "CAUTIOUS (SELECTIVE SCALP ONLY)"
    AGGRESSIVE_VALUE = "AGGRESSIVE VALUE (ALL-OUT ACCUMULATION)"
    BULL_EXPANSION = "BULL EXPANSION (TREND FOLLOWING)"


@dataclass
class MacroData:
    timestamp: str
    cds_5y: Optional[float]
    cds_date: str
    id10y_yield: Optional[float]
    id10y_date: str
    us10y_yield: Optional[float]
    yield_spread_pct: Optional[float]
    yield_spread_bps: Optional[float]
    usd_idr: Optional[float]
    usd_idr_change: Optional[float]
    ihsg_price: Optional[float]
    ihsg_change: Optional[float]
    regime: MacroRegime
    action_verdict: str
    risk_summary: str


# Module-level Daily In-Memory Cache (Valid selama 1 hari kalender bursa)
_DAILY_MACRO_CACHE: Optional[MacroData] = None
_DAILY_MACRO_CACHE_DATE: Optional[str] = None


class MacroRegimeEngine:
    """Live Sovereign Risk & Macro Regime Analyzer dengan Cache 1 Hari Penuh."""

    def __init__(self):
        self.wgb_endpoint = "http://www.worldgovernmentbonds.com/wp-json/common/v1/historical"

    async def fetch_live_macro(self, force_refresh: bool = False) -> MacroData:
        """
        Fetch all macro indicators dynamically without hardcoding.
        Data disimpan di memori selama 1 hari bursa untuk efisiensi instan (0.001s).
        """
        global _DAILY_MACRO_CACHE, _DAILY_MACRO_CACHE_DATE
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")

        if not force_refresh and _DAILY_MACRO_CACHE and _DAILY_MACRO_CACHE_DATE == today_str:
            log.debug("Using 1-day cached live sovereign macro data.")
            return _DAILY_MACRO_CACHE

        # Fetch in parallel: WGB CDS, WGB ID10Y, and Yahoo Finance Assets
        cds_task = self._fetch_wgb_cds()
        id10y_task = self._fetch_wgb_id10y()
        yf_task = self._fetch_yf_assets()

        (cds_val, cds_date), (id10y_val, id10y_date), yf_data = await asyncio.gather(
            cds_task, id10y_task, yf_task
        )

        us10y_val = yf_data.get("US10Y")
        usd_idr_val = yf_data.get("USD_IDR")
        usd_idr_chg = yf_data.get("USD_IDR_CHG")
        ihsg_val = yf_data.get("IHSG")
        ihsg_chg = yf_data.get("IHSG_CHG")

        # Calculate Spread
        yield_spread_pct = None
        yield_spread_bps = None
        if id10y_val is not None and us10y_val is not None:
            yield_spread_pct = round(id10y_val - us10y_val, 2)
            yield_spread_bps = round(yield_spread_pct * 100, 0)

        # Classify Regime
        regime, verdict, risk_summary = self._classify_regime(
            cds_5y=cds_val,
            id10y=id10y_val,
            us10y=us10y_val,
            yield_spread_bps=yield_spread_bps,
            usd_idr=usd_idr_val,
            usd_idr_chg=usd_idr_chg,
            ihsg_chg=ihsg_chg,
        )

        data = MacroData(
            timestamp=now.strftime("%d-%m-%Y %H:%M WIB"),
            cds_5y=cds_val,
            cds_date=cds_date,
            id10y_yield=id10y_val,
            id10y_date=id10y_date,
            us10y_yield=us10y_val,
            yield_spread_pct=yield_spread_pct,
            yield_spread_bps=yield_spread_bps,
            usd_idr=usd_idr_val,
            usd_idr_change=usd_idr_chg,
            ihsg_price=ihsg_val,
            ihsg_change=ihsg_chg,
            regime=regime,
            action_verdict=verdict,
            risk_summary=risk_summary,
        )

        _DAILY_MACRO_CACHE = data
        _DAILY_MACRO_CACHE_DATE = today_str
        return data

    async def _fetch_wgb_cds(self) -> tuple[Optional[float], str]:
        """Fetch live Indonesia 5-Year CDS."""
        payload = {
            "GLOBALVAR": {
                "JS_VARIABLE": "jsGlobalVars",
                "FUNCTION": "CDS",
                "DOMESTIC": True,
                "ENDPOINT": self.wgb_endpoint,
                "DATE_RIF": "2099-12-31",
                "OBJ": {"UNIT": "", "DECIMAL": 2, "UNIT_DELTA": "%", "DECIMAL_DELTA": 2},
                "COUNTRY1": {"SYMBOL": "39", "PAESE": "Indonesia", "PAESE_UPPERCASE": "INDONESIA", "BANDIERA": "id", "URL_PAGE": "indonesia"},
                "COUNTRY2": None,
                "OBJ1": {"DURATA_STRING": "5 Years", "DURATA": 60},
                "OBJ2": None,
            }
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Referer": "http://www.worldgovernmentbonds.com/cds-historical-data/indonesia/5-years/",
            "Origin": "http://www.worldgovernmentbonds.com",
            "X-Requested-With": "XMLHttpRequest",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(self.wgb_endpoint, json=payload, headers=headers)
                if r.status_code == 200:
                    res = r.json().get("result", {})
                    val = res.get("ultimoValore")
                    date_desc = res.get("ultimoTimestampDesc", "Live")
                    if val is not None:
                        return float(val), str(date_desc)
        except Exception as e:
            log.warning(f"Failed fetching live CDS: {e}")
        return None, "Unavailable"

    async def _fetch_wgb_id10y(self) -> tuple[Optional[float], str]:
        """Fetch live Indonesia 10-Year Government Bond Yield."""
        payload = {
            "GLOBALVAR": {
                "JS_VARIABLE": "jsGlobalVars",
                "FUNCTION": "Bond",
                "DOMESTIC": True,
                "ENDPOINT": self.wgb_endpoint,
                "DATE_RIF": "2099-12-31",
                "OBJ": {"UNIT": "%", "DECIMAL": 3, "UNIT_DELTA": "bp", "DECIMAL_DELTA": 1},
                "COUNTRY1": {"SYMBOL": "39", "PAESE": "Indonesia", "PAESE_UPPERCASE": "INDONESIA", "BANDIERA": "id", "URL_PAGE": "indonesia"},
                "COUNTRY2": None,
                "OBJ1": {"DURATA_STRING": "10 Years", "DURATA": 120},
                "OBJ2": None,
            }
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            "Referer": "http://www.worldgovernmentbonds.com/bond-historical-data/indonesia/10-years/",
            "Origin": "http://www.worldgovernmentbonds.com",
            "X-Requested-With": "XMLHttpRequest",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(self.wgb_endpoint, json=payload, headers=headers)
                if r.status_code == 200:
                    res = r.json().get("result", {})
                    val = res.get("ultimoValore")
                    date_desc = res.get("ultimoTimestampDesc", "Live")
                    if val is not None:
                        return float(val), str(date_desc)
        except Exception as e:
            log.warning(f"Failed fetching live ID10Y yield: {e}")
        return None, "Unavailable"

    async def _fetch_yf_assets(self) -> Dict[str, Any]:
        """Fetch US10Y (^TNX), USD/IDR, and IHSG via YFinanceFetcher."""
        from pulse.core.data.yfinance import YFinanceFetcher
        fetcher = YFinanceFetcher()
        result = {}

        targets = {
            "US10Y": "^TNX",
            "USD_IDR": "USDIDR=X",
            "IHSG": "^JKSE",
        }

        async def _fetch(name: str, sym: str):
            try:
                sd = await fetcher.fetch_stock(sym, period="5d")
                if sd:
                    result[name] = sd.current_price
                    if name == "USD_IDR":
                        result["USD_IDR_CHG"] = sd.change_percent
                    elif name == "IHSG":
                        result["IHSG_CHG"] = sd.change_percent
            except Exception as e:
                log.debug(f"Failed fetching {name} ({sym}): {e}")

        await asyncio.gather(*[_fetch(n, s) for n, s in targets.items()])
        return result

    def _classify_regime(
        self,
        cds_5y: Optional[float],
        id10y: Optional[float],
        us10y: Optional[float],
        yield_spread_bps: Optional[float],
        usd_idr: Optional[float],
        usd_idr_chg: Optional[float],
        ihsg_chg: Optional[float],
    ) -> tuple[MacroRegime, str, str]:
        """Algoritma klasifikasi makro institusional (IHSG Long-Only Aware)."""
        # Skor Risiko (0 - 100)
        risk_score = 0

        # 1. CDS Indicator: > 85 bps adalah sinyal stres utang sovereign
        if cds_5y is not None:
            if cds_5y >= 95.0:
                risk_score += 40
            elif cds_5y >= 85.0:
                risk_score += 25
            elif cds_5y <= 72.0:
                risk_score -= 15

        # 2. Yield ID10Y Indicator: > 7.15% menaikkan diskonto valuasi saham
        if id10y is not None:
            if id10y >= 7.25:
                risk_score += 30
            elif id10y >= 7.05:
                risk_score += 15
            elif id10y <= 6.70:
                risk_score -= 15

        # 3. Kurs USD/IDR: Pelemahan > 0.3% per hari memicu outflow
        if usd_idr_chg is not None and usd_idr_chg > 0.35:
            risk_score += 20
        elif usd_idr_chg is not None and usd_idr_chg < -0.2:
            risk_score -= 10

        # 4. IHSG Drawdown
        if ihsg_chg is not None and ihsg_chg < -1.2:
            risk_score += 15

        # Keputusan Taktis
        if risk_score >= 50:
            regime = MacroRegime.DEFENSIVE
            verdict = (
                "🚨 STOP / WAIT & SEE (CASH IS KING)!\n"
                "IHSG adalah pasar Long-Only (tidak bisa short-sell). Lonjakan premi risiko CDS dan imbal hasil obligasi "
                "menekan valuasi ekuitas secara sistemik. Dilarang agresif membuka posisi baru; pertahankan porsi tunai 80% - 100%."
            )
            risk_summary = f"Tinggi (Skor Risiko: {risk_score}/100) — Tekanan Sovereign Risk & Yield Tinggi."
        elif risk_score <= -15 and (ihsg_chg is not None and ihsg_chg < -1.5):
            regime = MacroRegime.AGGRESSIVE_VALUE
            verdict = (
                "💎 ALL-OUT ACCUMULATION (DEEP VALUE)!\n"
                "Sentimen pasar panik ekstrem (Fear) namun indikator CDS dan Yield obligasi tetap terkendali. "
                "Diskon valuasi asimetris terbuka lebar; akumulasi bertahap pada saham blue-chip berfundamental kokoh."
            )
            risk_summary = f"Peluang Emas (Skor Risiko: {risk_score}/100) — Mispricing Pasar Ekstrem."
        elif risk_score <= 10 and (cds_5y is not None and cds_5y < 76.0):
            regime = MacroRegime.BULL_EXPANSION
            verdict = (
                "🚀 TREND FOLLOWING (RIDE MARKUP FASE 2)!\n"
                "Iklim makro kondusif, CDS rendah, dan yield obligasi melandai. "
                "Fokus ekspansi posisi pada saham yang baru breakout volume di Fase 2 dengan target profit > 10%."
            )
            risk_summary = f"Kondusif (Skor Risiko: {risk_score}/100) — Aliran Modal Stabil."
        else:
            regime = MacroRegime.CAUTIOUS
            verdict = (
                "⚡ SELECTIVE SCALP ONLY (DISIPLIN KETAT)!\n"
                "Kondisi makro bervariasi / konsolidasi. Hindari swing hold panjang; batasi hanya pada "
                "fast scalping intraday atau 1-day swing pada emiten yang memiliki akumulasi bandar terisolasi."
            )
            risk_summary = f"Moderat (Skor Risiko: {risk_score}/100) — Pasar Konsolidasi & Selektif."

        return regime, verdict, risk_summary

    def format_macro_report(self, data: MacroData) -> str:
        """Format laporan makro komprehensif tanpa hardcode."""
        cds_str = f"{data.cds_5y:.2f} bp" if data.cds_5y is not None else "N/A"
        id10y_str = f"{data.id10y_yield:.3f}%" if data.id10y_yield is not None else "N/A"
        us10y_str = f"{data.us10y_yield:.2f}%" if data.us10y_yield is not None else "N/A"
        spread_str = (
            f"{data.yield_spread_pct:+.2f}% ({data.yield_spread_bps:+.0f} bps)"
            if data.yield_spread_pct is not None
            else "N/A"
        )
        idr_str = f"Rp {data.usd_idr:,.0f}".replace(",", ".") if data.usd_idr else "N/A"
        idr_chg_str = f"({data.usd_idr_change:+.2f}%)" if data.usd_idr_change else ""
        ihsg_str = f"{data.ihsg_price:,.0f}".replace(",", ".") if data.ihsg_price else "N/A"
        ihsg_chg_str = f"({data.ihsg_change:+.2f}%)" if data.ihsg_change else ""

        lines = [
            "🌐 *PANTAUAN MAKRO & SOVEREIGN RISK BEI*",
            f"📅 Waktu: {data.timestamp}",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"🛡️ *Indonesia 5-Year CDS* : {cds_str} ({data.cds_date})",
            f"🏛️ *Yield ID10Y Obligasi*  : {id10y_str} ({data.id10y_date})",
            f"🇺🇸 *US 10-Year Treasury*   : {us10y_str}",
            f"⚖️ *Yield Spread (ID-US)*  : {spread_str}",
            f"💵 *Kurs USD/IDR*          : {idr_str} {idr_chg_str}",
            f"📈 *Indeks IHSG*           : {ihsg_str} {ihsg_chg_str}",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"🧭 *Macro Regime Status*   : *{data.regime.value}*",
            f"📊 *Level Risiko Sistemik* : {data.risk_summary}",
            "",
            "📢 *VONIS TAKTIS MANAJER INVESTASI:*",
            data.action_verdict,
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "💡 *Prinsip Long-Only:* Karena BEI tidak mendukung short-selling, mempertahankan uang tunai (Cash) saat makro defensif adalah tindakan menghasilkan alpha dengan mencegah kehancuran portofolio.",
        ]
        return "\n".join(lines)

    def get_ai_macro_context(self, data: MacroData) -> Dict[str, Any]:
        """Payload ringkas terkompresi hemat token untuk AI."""
        return {
            "macro_regime": data.regime.name,
            "cds_5y_bp": data.cds_5y,
            "id10y_yield_pct": data.id10y_yield,
            "us10y_yield_pct": data.us10y_yield,
            "yield_spread_bps": data.yield_spread_bps,
            "usd_idr": data.usd_idr,
            "ihsg_status": f"{data.ihsg_price} ({data.ihsg_change}%)" if data.ihsg_price else None,
            "action_guideline": "HOLD_CASH_STOP" if data.regime == MacroRegime.DEFENSIVE else (
                "AGGRESSIVE_BUY" if data.regime == MacroRegime.AGGRESSIVE_VALUE else "SELECTIVE_SCALP"
            ),
        }
