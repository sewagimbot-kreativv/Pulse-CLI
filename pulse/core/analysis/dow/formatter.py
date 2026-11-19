"""Output formatters for Dow Theory Phase Screener reports and CLI displays."""

from pulse.core.analysis.dow.models import DowPhase, DowScreenReport, DowScreenResult


def days_label(acc: int, dist: int, total: int) -> str:
    """Helper: generate 'X/Y hari akumulasi' label."""
    if acc > dist:
        return f"{acc}/{total} hari akumulasi"
    elif dist > acc:
        return f"{dist}/{total} hari distribusi"
    else:
        return f"{total} hari mixed"


def format_result_line(r: DowScreenResult) -> str:
    """
    Format single result in clear, actionable 2-line blueprint:
    Line 1: Header metrics & status
    Line 2: Flow detail, top accumulator/seller, and breakout trigger level
    """
    cmf_icon = "+" if r.cmf_20 > 0 else ""

    # Line 1: Main Identifier & Technicals
    parts = [
        f"  {r.signal_dots} {r.ticker:<6}",
        f"Rp{r.price:>8,.0f}",
        f"({r.change_pct:+.1f}%)",
        f"· {r.grade.value}",
        f"· Conf {r.confidence}%",
        f"· {r.cap_category}",
        f"· CMF {cmf_icon}{r.cmf_20:.2f}",
        f"· RSI {r.rsi:.0f}",
    ]
    line1 = " ".join(parts)

    # Line 2: Broker Flow Detail & Actionable Trigger
    if r.total_days > 0 and (r.smart_money_net != 0 or r.streak != 0):
        if r.phase in (DowPhase.ACCUMULATION, DowPhase.MARKUP):
            b_code = r.top_buyer or ("·".join(r.top_buyers_list[:2]) if r.top_buyers_list else "SM")
            avg_part = f"(Avg Rp {r.bandar_avg:,.0f})" if r.bandar_avg > 0 else ""
            s_part = f"vs TopS: {'·'.join(r.top_sellers_list[:3])}" if r.top_sellers_list else ""
            bo_part = f"· 🎯 Breakout: > Rp {r.breakout_price:,.0f}" if r.breakout_price > 0 else ""
            line2 = f"     └─ 🕵️‍♂️ TopB: {b_code} {avg_part} {s_part} · Streak {r.streak:+d}d {bo_part}".rstrip()
        else:
            s_code = "·".join(r.top_sellers_list[:3]) if r.top_sellers_list else (r.top_seller or "SM")
            b_code = "·".join(r.top_buyers_list[:2]) if r.top_buyers_list else "Retail"
            sup_part = f"· Support Kunci: Rp {r.support_price:,.0f}" if r.support_price > 0 else ""
            line2 = f"     └─ ⚠️ TopS: {s_code} (Dist {r.streak:+d}d) vs TopB: {b_code} (Retail Trap) {sup_part}".rstrip()
    else:
        if r.phase in (DowPhase.ACCUMULATION, DowPhase.MARKUP):
            bo_part = f"· 🎯 Breakout: > Rp {r.breakout_price:,.0f}" if r.breakout_price > 0 else ""
            first_ins = r.insights[0] if r.insights else "Base konsolidasi sehat"
            line2 = f"     └─ 📊 PAMS {r.grade.value} {bo_part} · {first_ins}".rstrip()
        else:
            sup_part = f"· Support Kunci: Rp {r.support_price:,.0f}" if r.support_price > 0 else ""
            first_ins = r.insights[0] if r.insights else "Outflow terpantau aktif"
            line2 = f"     └─ ⚠️ PAMS Downtrend {sup_part} · {first_ins}".rstrip()

    return f"{line1}\n{line2}"


def format_report(report: DowScreenReport) -> str:
    """Format full 4-phase scan report."""
    lines = []
    dt_str = report.scanned_at.strftime("%d %b %Y, %H:%M WIB")

    lines.append("─── DOW THEORY PHASE SCREENER ───")
    lines.append(f"Universe: {report.universe_name} · Scanned: {report.total_scanned} saham · {dt_str}")
    lines.append("")

    lines.append(f"🟡 Accumulation: {len(report.accumulation)} | 🟢 Markup: {len(report.markup)} | 🔴 Distribution: {len(report.distribution)} | ⚫ Markdown: {len(report.markdown)}")
    lines.append("")

    # Phase 1: Accumulation
    lines.append("━━━ FASE 1 · ACCUMULATION (Akumulasi) ━━━")
    lines.append("Saham dalam fase pengumpulan diam-diam oleh smart money.")
    lines.append("Harga berkonsolidasi di area dasar (base), CMF positif.")
    if report.accumulation:
        lines.append("")
        for r in report.accumulation:
            lines.append(format_result_line(r))
    else:
        lines.append("  (Tidak ada saham terdeteksi)")
    lines.append("")

    # Phase 2: Markup
    lines.append("━━━ FASE 2 · MARKUP (Public Participation) ━━━")
    lines.append("Saham breakout resistance dengan momentum kuat & volume tinggi.")
    lines.append("Struktur Uptrend aktif (HH/HL) di atas SMA20.")
    if report.markup:
        lines.append("")
        for r in report.markup:
            lines.append(format_result_line(r))
    else:
        lines.append("  (Tidak ada saham terdeteksi)")
    lines.append("")

    # Phase 3: Distribution
    lines.append("━━━ FASE 3 · DISTRIBUTION (Distribusi) ━━━")
    lines.append("Smart money mulai keluar di area atas, retail masih terperangkap (Retail Trap).")
    lines.append("Harga tampak tinggi/sideways namun CMF bocor / bearish divergence.")
    if report.distribution:
        lines.append("")
        for r in report.distribution:
            lines.append(format_result_line(r))
    else:
        lines.append("  (Tidak ada saham terdeteksi)")
    lines.append("")

    # Phase 4: Markdown
    lines.append("━━━ FASE 4 · MARKDOWN (Panic / Decline) ━━━")
    lines.append("Harga jatuh di bawah support & SMA20, smart money sudah keluar.")
    lines.append("Struktur Downtrend aktif (LH/LL), tekanan jual masif.")
    if report.markdown:
        lines.append("")
        for r in report.markdown:
            lines.append(format_result_line(r))
    else:
        lines.append("  (Tidak ada saham terdeteksi)")
    lines.append("")

    lines.append("Disclaimer: Bukan rekomendasi jual/beli. DYOR & selalu gunakan manajemen risiko.")
    lines.append("─── fios · market intelligence, without the noise ───")
    return "\n".join(lines)


def format_single(result: DowScreenResult) -> str:
    """Format single-ticker Dow Phase analysis."""
    lines = []
    lines.append(f"─── DOW PHASE ANALYSIS: {result.ticker} ───")
    lines.append(f"{result.name} · Rp {result.price:,.0f} ({result.change_pct:+.1f}%) · {result.cap_category}")

    # Kesimpulan Manajer Investasi (CIO View) di Header
    if getattr(result, "ai_cio_summary", None):
        lines.append("")
        lines.append("🧠 KESIMPULAN MANAJER INVESTASI (CIO VIEW):")
        lines.append(f"> \"{result.ai_cio_summary}\"")
    lines.append("")

    lines.append(f"{result.phase_emoji} Fase Dow: {result.phase.value} — {result.grade.value}")
    lines.append(f"{result.signal_dots} Confidence: {result.confidence}%")
    if getattr(result, "pullback_status", None):
        lines.append(f"  Konfirmasi : {result.pullback_status}")

    # Verdict & Warning First
    if result.phase in (DowPhase.DISTRIBUTION, DowPhase.MARKDOWN):
        lines.append("⛔ VONIS DOW: FASE DISTRIBUSI/MARKDOWN — Hindari Akumulasi / Utamakan Proteksi Modal!")
        # Tandai bila fase panic dinilai dari price action saja (data broker EOD absen),
        # sehingga user tahu dasar penilaiannya bukan data alur dana riil.
        if result.phase == DowPhase.MARKDOWN and result.total_days == 0 and result.smart_money_net == 0:
            lines.append("   ↳ Dinilai dari price action (Tier-A) — data broker EOD belum tersedia untuk ticker ini.")
    elif result.phase == DowPhase.ACCUMULATION:
        lines.append("🟡 VONIS DOW: FASE AKUMULASI — Smart Money Akumulasi Diam-diam di Area Base")
    elif result.phase == DowPhase.MARKUP:
        lines.append("🟢 VONIS DOW: FASE MARKUP — Partisipasi Publik / Tren Naik Terkonfirmasi")
    lines.append("")

    lines.append("─── Broker Flow ───")
    if result.total_days > 0 and (result.smart_money_net != 0 or result.streak != 0):
        sm_label = "BUY" if result.smart_money_net > 0 else "SELL"
        rt_label = "BUY" if result.retail_net > 0 else "SELL"
        fn_label = "BUY" if result.foreign_net > 0 else "SELL"

        sm_abs = abs(result.smart_money_net)
        rt_abs = abs(result.retail_net)
        fn_abs = abs(result.foreign_net)

        lines.append(f"  Smart Money : NET {sm_label} Rp {sm_abs/1e9:.1f}B ({days_label(result.acc_days, result.dist_days, result.total_days)})")
        lines.append(f"  Retail      : NET {rt_label} Rp {rt_abs/1e9:.1f}B")
        lines.append(f"  Foreign     : NET {fn_label} Rp {fn_abs/1e9:.1f}B")
        lines.append(f"  Streak      : {abs(result.streak)} hari {'akumulasi' if result.streak > 0 else 'distribusi' if result.streak < 0 else 'neutral'}")

        if result.bandar_avg > 0:
            lines.append(f"  Bandar Avg  : Rp {result.bandar_avg:,.0f} ({result.price_diff_pct:+.1f}% vs harga)")
        if result.cr3 > 0:
            lines.append(f"  CR3 %       : {result.cr3:.1f}%")
        if result.top_buyers_list:
            lines.append(f"  Top Buyers  : {' · '.join(result.top_buyers_list[:5])}")
        if result.top_sellers_list:
            lines.append(f"  Top Sellers : {' · '.join(result.top_sellers_list[:5])}")
    else:
        lines.append("  Data Broker : Tidak tersedia (Token Stockbit expired / belum login)")
        lines.append("  Mode        : Price Action Market Structure (PAMS) + CMF-20")
    lines.append("")

    lines.append("─── Technical & Levels ───")
    # Kalman Filter True State Context
    if getattr(result, "kalman_est", 0.0) > 0:
        k_fv = result.kalman_est
        k_str = getattr(result, "kalman_stretch_pct", 0.0)
        k_low = getattr(result, "kalman_lower", 0.0)
        k_up = getattr(result, "kalman_upper", 0.0)
        lines.append(f"  Kalman State: Fair Value Rp {k_fv:,.0f} (Stretch {k_str:+.1f}%) | Koridor [Rp {k_low:,.0f} – Rp {k_up:,.0f}]")
        if getattr(result, "reversal_alert", None):
            lines.append(f"  {result.reversal_alert}")
        elif getattr(result, "churning_warning", False) and getattr(result, "churning_reason", None):
            lines.append(f"  ⚠️ ALERT    : {result.churning_reason}")

    lines.append(f"  CMF-20      : {result.cmf_20:+.3f} ({result.cmf_signal or 'N/A'})")
    lines.append(f"  RSI-14      : {result.rsi:.1f}")
    lines.append(f"  MACD        : {'Bullish' if result.macd_bullish else 'Bearish'}")
    lines.append(f"  Trend       : {result.trend}")
    if result.breakout_price > 0:
        lines.append(f"  Breakout Lv : Rp {result.breakout_price:,.0f}")
    if result.support_price > 0:
        lines.append(f"  Support Lv  : Rp {result.support_price:,.0f}")
    if getattr(result, "prev_higher_low", 0.0) > 0:
        lines.append(f"  Higher Low  : Rp {result.prev_higher_low:,.0f} (Struktur PAMS Mikro)")
    if getattr(result, "trailing_stop_scalp", 0.0) > 0 or getattr(result, "trailing_stop_swing", 0.0) > 0:
        sc_str = f"Scalp Rp {result.trailing_stop_scalp:,.0f}" if result.trailing_stop_scalp else "-"
        sw_str = f"Swing Rp {result.trailing_stop_swing:,.0f}" if result.trailing_stop_swing else "-"
        lines.append(f"  Trailing SL : {sc_str} (HL/Kalman) | {sw_str} (Koridor)")
    lines.append("")

    lines.append("─── Scoring ───")
    lines.append(f"  Flow Momentum   : {result.flow_score}/100")
    lines.append(f"  Markup Readiness: {result.markup_score}/100")
    lines.append("")

    if result.insights:
        lines.append("─── Insight ───")
        for ins in result.insights:
            lines.append(f"  • {ins}")
        lines.append("")

    lines.append("Disclaimer: Bukan rekomendasi jual/beli. DYOR & selalu gunakan manajemen risiko.")
    lines.append("─── fios · market intelligence, without the noise ───")
    return "\n".join(lines)


def format_phase_scan(results: list[DowScreenResult], phase: DowPhase) -> str:
    """Format phase-specific scan results."""
    lines = []
    phase_desc = {
        DowPhase.ACCUMULATION: ("ACCUMULATION (Akumulasi)", "Saham dalam fase pengumpulan diam-diam oleh smart money. Harga sideways, CMF perlahan naik."),
        DowPhase.MARKUP: ("MARKUP (Public Participation)", "Saham breakout dan trending up. Volume & momentum tinggi, retail mulai ikut."),
        DowPhase.DISTRIBUTION: ("DISTRIBUTION (Distribusi)", "Smart money mulai keluar diam-diam. Harga masih tinggi tapi momentum melemah."),
        DowPhase.MARKDOWN: ("MARKDOWN (Panic / Decline)", "Harga jatuh, smart money sudah keluar. Volume tinggi saat turun, panic selling."),
    }
    title, desc = phase_desc.get(phase, (phase.value, ""))

    lines.append(f"━━━ DOW SCREENER: FASE {title} ━━━")
    lines.append(desc)
    lines.append(f"Ditemukan: {len(results)} saham")
    lines.append("")

    if results:
        for r in results:
            lines.append(format_result_line(r))
    else:
        lines.append("  (Tidak ada saham terdeteksi di fase ini)")

    lines.append("")
    lines.append("Disclaimer: Bukan rekomendasi jual/beli. DYOR & selalu gunakan manajemen risiko.")
    lines.append("─── fios · market intelligence, without the noise ───")
    return "\n".join(lines)
