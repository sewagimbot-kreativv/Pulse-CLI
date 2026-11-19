"""Unit tests untuk fallback deterministik /overview."""

from pulse.ai.morning_brew_fallback import build_morning_brew_fallback

PROMPT = """SKELETON FORMAT WAJIB:
─── Morning Brew · 19/11/2026 ───
🌐 Global Macro
[US10Y 4.12% · GOLD $4,150 (+0.4%) · Nymex $75 (-1.2%)]
🇮🇩 Indonesia Sovereign
[IDR Rp 16,720 · CDS 85.20 bp · Indo10Y 6.300% (Spread +220 bps)]
⚡ Catalyst
[2-3 Katalis riil penggerak IHSG hari ini]
📊 Market Regime
[RISK-OFF]
💰 Foreign Flow
[Estimasi aliran dana asing & dinamika likuiditas]
🔄 Sector Rotation
[Financials, Energy (Leading) → Tech, Consumer (Lagging)]
⭐ Equity Focus
[BMRI (Banking), ELSA (Energy)]
🎯 Institutional Bias
[Bullish / Cautious / Defensive (Cash is King)]
⚠️ Risk & Invalidation
[Level invalidasi IHSG & katalis risiko penekan]
"""

USER = "Data Real-time (19/11/2026): IHSG 8.100 (+0.4%), USD/IDR Rp 16,720."


def test_fallback_memakai_data_grounding():
    out = build_morning_brew_fallback(PROMPT, USER)
    assert "Morning Brew" in out
    assert "US10Y 4.12%" in out
    assert "BMRI (Banking)" in out
    assert "IHSG 8.100" in out


def test_fallback_mengganti_placeholder():
    out = build_morning_brew_fallback(PROMPT, USER)
    assert "2-3 Katalis" not in out
    assert "Estimasi aliran dana asing" not in out
    assert "DEFENSIVE / CASH IS KING" in out


def test_kontek_ihsg_tidak_terputus_di_koma_ribuan():
    out = build_morning_brew_fallback(PROMPT, "IHSG 5,034.12 (+0.4%), USD/IDR Rp 17,660.")
    assert "Kontek: IHSG 5,034.12 (+0.4%)" in out


def test_fallback_tetap_ringkas():
    out = build_morning_brew_fallback(PROMPT, USER)
    assert len(out) <= 900
    assert len(out.splitlines()) <= 21
    assert not out.endswith("…"), "potong harus pada baris utuh"
