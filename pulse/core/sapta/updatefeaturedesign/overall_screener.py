"""
Overall Screener - End-to-end orchestrator pipeline.

Menyatukan engine.py, screener.py, smart_agent.py (pola AI explanation),
dan trading_plan.py menjadi satu funnel:

    Engine
      -> Universe (~500 saham, StockUniverse.ALL)
      -> Feature extraction (technical + fundamental) -> ~100 kandidat
      -> Scoring (skor Screener + skor SAPTA 7-modul) -> Top 20 kandidat
      -> AI explanation (AI meringkas alasan berbasis data REAL, bukan karangan)
      -> Top 5 saham untuk diperhatikan
      -> Trading plan ringkas (entry / TP / SL / R:R) untuk masing-masing

Reuses (tidak menulis ulang logika yang sudah ada):
    - screener.StockScreener            (universe & feature extraction)
    - engine.SaptaEngine                (skoring 7-modul PRE-MARKUP)
    - trading_plan.TradingPlanGenerator (TP/SL/R:R/execution plan)
    - AI client pattern dari smart_agent.SmartAgent (context-grounded explanation)
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pulse.ai.client import AIClient
from pulse.core.sapta import SaptaEngine
from pulse.core.screener import ScreenResult, StockScreener, StockUniverse
from pulse.core.trading_plan import TradingPlanGenerator
from pulse.utils.logger import get_logger

log = get_logger(__name__)


@dataclass
class PipelineStageStats:
    """Jumlah saham yang lolos di setiap tahap funnel."""

    universe: int = 0
    candidates: int = 0  # ~100, lolos feature extraction
    scored: int = 0  # ~20, lolos scoring
    final: int = 0  # ~5, hasil akhir AI explanation


@dataclass
class FinalPick:
    """Satu saham hasil akhir screening: skor, alasan AI, dan trading plan ringkas."""

    ticker: str
    name: str | None
    composite_score: float
    screener_score: float
    sapta_score: float
    sapta_status: str
    ai_reason: str
    trading_plan_summary: str
    detail: ScreenResult | None = None


@dataclass
class OverallScreenResult:
    """Output lengkap dari satu run overall screener."""

    generated_at: datetime
    stats: PipelineStageStats
    picks: list[FinalPick] = field(default_factory=list)
    ai_overview: str = ""


class OverallScreener:
    """
    Orkestrator end-to-end:

        500 saham -> feature extraction -> 100 kandidat -> scoring -> 20 kandidat
        -> AI explanation -> 5 saham untuk diperhatikan -> trading plan ringkas

    Usage:
        overall = OverallScreener()
        result = await overall.run()
        print(overall.format_report(result))
    """

    def __init__(
        self,
        universe_type: StockUniverse = StockUniverse.ALL,
        n_candidates: int = 100,
        n_scored: int = 20,
        n_final: int = 5,
        concurrency: int = 10,
    ):
        self.screener = StockScreener(universe_type=universe_type)
        self.sapta = SaptaEngine()
        self.plan_generator = TradingPlanGenerator()
        self.n_candidates = n_candidates
        self.n_scored = n_scored
        self.n_final = n_final
        self.semaphore = asyncio.Semaphore(concurrency)
        self._ai_client: AIClient | None = None

    def _get_ai(self) -> AIClient:
        if self._ai_client is None:
            self._ai_client = AIClient()
        return self._ai_client

    # ------------------------------------------------------------------
    # STAGE 1: Universe (~500 saham)
    # ------------------------------------------------------------------
    def _load_universe(self) -> list[str]:
        universe = self.screener.universe
        log.info(f"[1/5] Universe: {len(universe)} saham")
        return universe

    # ------------------------------------------------------------------
    # STAGE 2: Feature extraction -> ~100 kandidat
    # ------------------------------------------------------------------
    async def _extract_features(self, tickers: list[str]) -> list[ScreenResult]:
        async def fetch(ticker: str) -> ScreenResult | None:
            async with self.semaphore:
                return await self.screener._fetch_stock_data(ticker)

        raw_results = await asyncio.gather(*(fetch(t) for t in tickers), return_exceptions=True)
        extracted = [r for r in raw_results if isinstance(r, ScreenResult)]
        log.info(f"[2/5] Feature extraction: {len(extracted)}/{len(tickers)} berhasil diambil")

        # Kualitas data minimum: harga & volume valid
        valid = [r for r in extracted if r.price > 0 and r.volume > 0]

        # Skor awal (technical + fundamental heuristic, dari screener)
        for r in valid:
            r.score = self.screener._calculate_score(r)

        # Prioritaskan likuiditas lalu skor -> ambil top N kandidat
        valid.sort(key=lambda r: (r.volume_ratio, r.score), reverse=True)
        candidates = valid[: self.n_candidates]

        log.info(f"[2/5] Kandidat lolos feature extraction: {len(candidates)}")
        return candidates

    # ------------------------------------------------------------------
    # STAGE 3: Scoring (Screener score + SAPTA 7-modul) -> Top 20
    # ------------------------------------------------------------------
    async def _score_candidates(
        self, candidates: list[ScreenResult]
    ) -> list[tuple[ScreenResult, float, Any]]:
        async def score_one(r: ScreenResult) -> tuple[ScreenResult, float, Any]:
            async with self.semaphore:
                sapta_result = await self.sapta.analyze(r.ticker)
            sapta_score = sapta_result.final_score if sapta_result else 0.0
            # Komposit: 60% struktur pre-markup (SAPTA), 40% technical/fundamental (Screener)
            composite = (sapta_score * 0.6) + (r.score * 0.4)
            return r, composite, sapta_result

        scored_raw = await asyncio.gather(
            *(score_one(r) for r in candidates), return_exceptions=True
        )
        scored = [s for s in scored_raw if isinstance(s, tuple)]
        scored.sort(key=lambda x: x[1], reverse=True)

        top = scored[: self.n_scored]
        log.info(f"[3/5] Scoring selesai, top {len(top)} kandidat terpilih")
        return top

    # ------------------------------------------------------------------
    # STAGE 4: AI explanation -> pilih 5 saham untuk diperhatikan
    # ------------------------------------------------------------------
    async def _ai_explain(
        self, scored: list[tuple[ScreenResult, float, Any]]
    ) -> tuple[list[tuple[ScreenResult, float, Any]], dict[str, str], str]:
        lines = []
        for r, composite, sapta in scored:
            status = sapta.status.value if sapta else "N/A"
            rsi = f"{r.rsi_14:.1f}" if r.rsi_14 else "N/A"
            lines.append(
                f"- {r.ticker} | Skor: {composite:.1f} | SAPTA: {status} | "
                f"RSI: {rsi} | MACD: {r.macd_status} | VolRatio: {r.volume_ratio:.2f}x | "
                f"Harga: Rp {r.price:,.0f} ({r.change_percent:+.2f}%)"
            )

        prompt = f"""Berikut {len(scored)} kandidat saham hasil scoring (data REAL, urut skor tertinggi):

{chr(10).join(lines)}

TUGAS:
1. Pilih maksimal {self.n_final} saham TERBAIK untuk diperhatikan (watchlist), HANYA dari daftar di atas.
2. Untuk masing-masing saham terpilih, beri alasan singkat 1-2 kalimat berbasis data di atas.
   Jangan mengarang data baru.
3. Tutup dengan ringkasan umum 2-3 kalimat tentang kondisi kandidat-kandidat ini.

FORMAT JAWABAN (WAJIB, ikuti persis):
TICKER: alasan singkat
TICKER: alasan singkat
...
RINGKASAN: <ringkasan umum>
"""

        ai = self._get_ai()
        ai_response = await ai.chat(
            prompt,
            system_prompt=(
                "Kamu adalah analis teknikal saham Indonesia senior. "
                "Gunakan HANYA data yang diberikan, jangan mengarang angka. "
                "Jawab singkat, padat, dan actionable dalam Bahasa Indonesia."
            ),
            use_history=False,
        )

        reasons, overview = self._parse_ai_explanation(ai_response)

        by_ticker = {r.ticker: (r, c, s) for r, c, s in scored}
        chosen = [by_ticker[t] for t in reasons if t in by_ticker]

        # Fallback kalau parsing AI gagal/kosong: ambil top-N by composite score
        if not chosen:
            chosen = scored[: self.n_final]
            reasons = {
                r.ticker: f"Skor komposit tertinggi ({c:.1f}/100) di antara kandidat."
                for r, c, _ in chosen
            }
            overview = ai_response.strip()[:400]

        chosen = chosen[: self.n_final]
        log.info(f"[4/5] AI memilih {len(chosen)} saham untuk diperhatikan")
        return chosen, reasons, overview

    @staticmethod
    def _parse_ai_explanation(text: str) -> tuple[dict[str, str], str]:
        """Parse output AI berformat 'TICKER: alasan' + baris 'RINGKASAN: ...'."""
        reasons: dict[str, str] = {}
        overview = ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.upper().startswith("RINGKASAN"):
                overview = line.split(":", 1)[1].strip() if ":" in line else line
                continue
            if ":" in line:
                ticker, reason = line.split(":", 1)
                ticker = ticker.strip().upper().lstrip("-").strip()
                if ticker.isalpha() and 2 <= len(ticker) <= 5:
                    reasons[ticker] = reason.strip()
        return reasons, overview

    # ------------------------------------------------------------------
    # STAGE 5: Trading plan ringkas untuk saham terpilih
    # ------------------------------------------------------------------
    async def _build_trading_plans(
        self,
        chosen: list[tuple[ScreenResult, float, Any]],
        reasons: dict[str, str],
    ) -> list[FinalPick]:
        picks: list[FinalPick] = []

        for r, composite, sapta in chosen:
            plan = await self.plan_generator.generate(r.ticker)
            if not plan:
                log.warning(f"Trading plan unavailable for {r.ticker}")
                continue

            # Strict filter: Only allow trades with minimum R:R >= 1:2.0
            if plan.rr_ratio_tp1 < 2.0:
                log.info(f"Skipping {r.ticker}: R:R ratio 1:{plan.rr_ratio_tp1} is below minimum 1:2.0 threshold")
                continue

            plan_summary = self._format_plan_ringkas(plan)

            picks.append(
                FinalPick(
                    ticker=r.ticker,
                    name=r.name,
                    composite_score=round(composite, 1),
                    screener_score=round(r.score, 1),
                    sapta_score=round(sapta.final_score, 1) if sapta else 0.0,
                    sapta_status=sapta.status.value if sapta else "N/A",
                    ai_reason=reasons.get(r.ticker, "-"),
                    trading_plan_summary=plan_summary,
                    detail=r,
                )
            )

        log.info(f"[5/5] Trading plan berkualitas (R:R >= 1:2.0) dibuat untuk {len(picks)} saham")
        return picks

    @staticmethod
    def _format_plan_ringkas(plan: Any) -> str:
        """Ringkasan 1-baris trading plan: entry, TP1/TP2, SL, R:R, kualitas."""
        tp2_str = f" / TP2 Rp {plan.tp2:,.0f}" if plan.tp2 else ""
        return (
            f"Entry Rp {plan.entry_price:,.0f} | "
            f"TP1 Rp {plan.tp1:,.0f} ({plan.tp1_percent:+.1f}%){tp2_str} | "
            f"SL Rp {plan.stop_loss:,.0f} ({plan.stop_loss_percent:.1f}%) | "
            f"R:R 1:{plan.rr_ratio_tp1:.1f} | {plan.trade_quality.value.upper()}"
        )

    # ------------------------------------------------------------------
    # MAIN PIPELINE
    # ------------------------------------------------------------------
    async def run(self) -> OverallScreenResult:
        stats = PipelineStageStats()

        universe = self._load_universe()
        stats.universe = len(universe)

        candidates = await self._extract_features(universe)
        stats.candidates = len(candidates)

        scored = await self._score_candidates(candidates)
        stats.scored = len(scored)

        chosen, reasons, overview = await self._ai_explain(scored)

        picks = await self._build_trading_plans(chosen, reasons)
        stats.final = len(picks)

        return OverallScreenResult(
            generated_at=datetime.now(),
            stats=stats,
            picks=picks,
            ai_overview=overview,
        )

    # ------------------------------------------------------------------
    # FORMATTING
    # ------------------------------------------------------------------
    def format_report(self, result: OverallScreenResult) -> str:
        """Format hasil akhir: ringkasan funnel + top saham + trading plan ringkas."""
        lines = []
        lines.append("OVERALL SCREENER - Hasil Analisis")
        lines.append(f"Generated: {result.generated_at.strftime('%Y-%m-%d %H:%M')}")
        lines.append("=" * 60)
        lines.append("")
        lines.append("FUNNEL")
        lines.append(
            f"  {result.stats.universe} saham -> {result.stats.candidates} kandidat "
            f"-> {result.stats.scored} kandidat scored -> {result.stats.final} saham diperhatikan"
        )
        lines.append("")

        if result.ai_overview:
            lines.append("RINGKASAN AI")
            lines.append(result.ai_overview)
            lines.append("")

        lines.append(f"TOP {len(result.picks)} SAHAM UNTUK DIPERHATIKAN")
        lines.append("-" * 60)

        for i, pick in enumerate(result.picks, 1):
            lines.append(f"{i}. {pick.ticker} - {pick.name or 'N/A'}")
            lines.append(
                f"   Skor komposit: {pick.composite_score}/100 "
                f"(SAPTA {pick.sapta_status} {pick.sapta_score} | Teknikal {pick.screener_score})"
            )
            lines.append(f"   Alasan AI : {pick.ai_reason}")
            lines.append(f"   Trading Plan (ringkas): {pick.trading_plan_summary}")
            lines.append("")

        lines.append("Disclaimer: Bukan rekomendasi jual/beli. DYOR & selalu gunakan manajemen risiko.")
        lines.append("─── fios · market intelligence, without the noise ───")

        return "\n".join(lines)


async def main() -> None:
    """Contoh pemakaian dari CLI: python overall_screener.py"""
    overall = OverallScreener(universe_type=StockUniverse.ALL)
    result = await overall.run()
    print(overall.format_report(result))


if __name__ == "__main__":
    asyncio.run(main())
