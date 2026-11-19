"""Kontrak respons LLM: deteksi respons kosong, CJK, dan batas token.

Modul ini sengaja kecil dan murni (tanpa I/O) agar bisa dipakai AIClient,
server SSE, dan unit test tanpa efek samping.
"""

from __future__ import annotations

import re

TRUNCATION_NOTE = (
    "*(Catatan: Sebagian analisis terpotong batas token provider. "
    "Gunakan model ⚡ Performance (DeepSeek-V4) untuk kelengkapan maksimal)*"
)

STRICT_LATIN_SUFFIX = (
    "\n\n[KONSTRAIN OUTPUT WAJIB: jawab HANYA dalam Bahasa Indonesia baku "
    "dengan alfabet Latin standar. Jangan gunakan karakter CJK/Hanzi/Cyrillic. "
    "Jangan menambahkan catatan,-disclaimer,atau pembukaan. "
    "Jika data tidak cukup, nyatakan singkat 'Data tidak cukup'.]"
)

_NOTE_RE = re.compile(
    r"\s*\*?\(Catatan:\s*Sebagian analisis terpotong batas token provider\.[^)]*\)\*?",
    re.IGNORECASE,
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_ALNUM_RE = re.compile(r"[^\W_]+", re.UNICODE)
_SHORT_PROMPT_RE = re.compile(
    r"Morning Brew|maksimal 20 baris|700 karakter", re.IGNORECASE
)


def strip_truncation_note(text: str | None) -> str:
    """Hapus disclaimer lama maupun varian tanpa tanda italic."""
    if not text:
        return ""
    return _NOTE_RE.sub("", str(text)).strip()


def has_meaningful_content(text: str | None, min_chars: int = 40) -> bool:
    """True bila masih ada cukup konten alfanumerik setelah dibersihkan."""
    if not text:
        return False
    cleaned = " ".join(_ALNUM_RE.findall(str(text)))
    return len(cleaned) >= min_chars


def is_truncation_only(text: str | None) -> bool:
    """True bila setelah disclaimer dihapus tidak ada analisis bermakna."""
    if not text:
        return False
    return not has_meaningful_content(strip_truncation_note(text), 40)


def cjk_ratio(text: str | None) -> float:
    """Rasio karakter CJK terhadap seluruh huruf pada teks mentah."""
    if not text:
        return 0.0
    letters = [ch for ch in str(text) if ch.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for ch in letters if _CJK_RE.match(ch)) / len(letters)


def needs_latin_retry(
    raw_text: str | None,
    sanitized_text: str | None,
    *,
    min_chars: int = 40,
    cjk_threshold: float = 0.20,
) -> bool:
    """Tandai respons yang perlu retry dengan instruksi Latin ketat."""
    return (
        not has_meaningful_content(sanitized_text, min_chars)
        or cjk_ratio(raw_text) >= cjk_threshold
    )


def is_short_prompt(system_prompt: str | None) -> bool:
    """True untuk prompt ringkas seperti Morning Brew."""
    return bool(system_prompt and _SHORT_PROMPT_RE.search(system_prompt))


def budget_for_prompt(system_prompt: str | None, configured: int, cap: int = 1200) -> int:
    """Batasi token untuk prompt ringkas seperti Morning Brew."""
    if is_short_prompt(system_prompt):
        return min(configured, cap)
    return configured


def build_incomplete_message(
    model: str | None,
    *,
    truncated: bool = False,
    cjk: bool = False,
) -> str:
    """Pesan gagal yang jujur, bukan disclaimer token saja."""
    parts = [f"⚠️ Respons AI dari model {model or 'aktif'} tidak dapat diverifikasi."]
    if truncated:
        parts.append("Model mencapai batas token sebelum menghasilkan analisis lengkap.")
    if cjk:
        parts.append("Model menghasilkan teks non-Latin yang harus dibuang demikian aman.")
    parts.append("Sistem sudah mencoba ringkas otomatis. Coba ulangi atau ganti model.")
    return " ".join(parts)


def guard_command_response(
    text: str | None,
    meta: dict | None = None,
    *,
    min_chars: int = 40,
) -> tuple[str, dict]:
    """Jaga SSE agar tidak mengirim disclaimer-only / teks kosong."""
    meta = meta or {}
    model = meta.get("model")
    clean = strip_truncation_note(text)

    if (
        meta.get("incomplete")
        or is_truncation_only(text)
        or not has_meaningful_content(clean, min_chars)
    ):
        return (
            build_incomplete_message(
                model,
                truncated=bool(meta.get("truncated") or is_truncation_only(text)),
                cjk=bool(meta.get("cjk_ratio", 0) >= 0.20),
            ),
            {"incomplete": True},
        )

    if meta.get("truncated") and not meta.get("retried"):
        suffix = (
            f"\n\n⚠️ Catatan internal: model {model or 'aktif'} mencapai batas token; "
            "analisis di atas sudah dipangkas sistem."
        )
        return f"{clean.rstrip()}{suffix}", {"truncated": True}

    return clean, {}
