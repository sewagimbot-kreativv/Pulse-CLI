"""Fallback deterministik /overview bila LLM gagal atau terpotong.

Semua nilai sudah tersedia di `system_prompt` dan `user_message` yang dikirim
handler /overview. Modul ini hanya merangkai ulang menjadi format Morning Brew,
tanpa fetch, LLM, atau perhitungan pasar baru.
"""

from __future__ import annotations

import re

_MAX_CHARS = 900
_SECTIONS = (
    "🌐 Global Macro",
    "🇮🇩 Indonesia Sovereign",
    "⚡ Catalyst",
    "📊 Market Regime",
    "💰 Foreign Flow",
    "🔄 Sector Rotation",
    "⭐ Equity Focus",
    "🎯 Institutional Bias",
    "⚠️ Risk & Invalidation",
)
_PLACEHOLDER_RE = re.compile(
    r"^(?:2-3 Katalis|Estimasi aliran dana|Level invalidasi|Bullish\s*/|Data tidak tersedia|$)",
    re.IGNORECASE,
)


def _header(prompt: str) -> str:
    match = re.search(r"───\s*Morning Brew.*?───", prompt)
    return match.group(0).strip() if match else "─── Morning Brew ───"


def _bracket(prompt: str, label: str) -> str:
    pattern = re.escape(label) + r"\s*\n\[([^\]]+)\]"
    match = re.search(pattern, prompt)
    return " ".join(match.group(1).split()) if match else ""


def _is_placeholder(value: str) -> bool:
    return not value or bool(_PLACEHOLDER_RE.match(value.strip()))


def _bias(regime: str, sovereign: str) -> str:
    text = f"{regime} {sovereign}".upper()
    if any(word in text for word in ("RISK-OFF", "DEFENSIVE", "BEAR", "MARKDOWN")):
        return "DEFENSIVE / CASH IS KING"
    if any(word in text for word in ("RISK-ON", "BULL", "MARKUP", "ACCUM")):
        return "BULLISH SELEKTIF"
    return "CAUTIOUS / SELEKTIF"


def _cap(text: str) -> str:
    if len(text) <= _MAX_CHARS:
        return text
    kept: list[str] = []
    used = 0
    for line in text.splitlines():
        addition = len(line) + (1 if kept else 0)
        if used + addition > _MAX_CHARS:
            break
        kept.append(line)
        used += addition
    return "\n".join(kept)


def build_morning_brew_fallback(system_prompt: str, user_message: str = "") -> str:
    """Rangkai Morning Brew dari data grounding yang sudah dikirim ke LLM."""
    prompt = system_prompt or ""
    user = " ".join((user_message or "").split())
    values = {label: _bracket(prompt, label) for label in _SECTIONS}

    global_macro = values["🌐 Global Macro"]
    sovereign = values["🇮🇩 Indonesia Sovereign"]
    regime = values["📊 Market Regime"]

    catalyst = values["⚡ Catalyst"]
    if _is_placeholder(catalyst):
        catalyst = f"Fokus: {global_macro} · {sovereign}" if global_macro or sovereign else "Fokus: pantau katalis makro hari ini"

    foreign = values["💰 Foreign Flow"]
    if _is_placeholder(foreign):
        foreign = "Pantau konfirmasi net flow asing & likuiditas broker EOD"

    risk = values["⚠️ Risk & Invalidation"]
    if _is_placeholder(risk):
        risk = "Invalidasi: pelemahan IHSG lanjutan atau CDS melebar"

    values["⚡ Catalyst"] = catalyst
    values["💰 Foreign Flow"] = foreign
    values["⚠️ Risk & Invalidation"] = risk
    values["🎯 Institutional Bias"] = _bias(regime, sovereign)

    lines = [_header(prompt)]
    for label in _SECTIONS:
        lines.append(label)
        lines.append(values[label] or "Data tidak tersedia")

    if "IHSG" in user:
        ihsg = re.search(r"IHSG\s+([0-9][0-9,.]*(?:\s*\([^)]*\))?)", user)
        if ihsg:
            lines.append(f"Kontek: IHSG {ihsg.group(1).strip()}")

    return _cap("\n".join(lines))
