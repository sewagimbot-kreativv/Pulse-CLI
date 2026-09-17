#!/usr/bin/env python3
"""
IHSG Morning Briefing Generator
--------------------------------
Isi data harian di bagian DATA HARIAN di bawah, lalu jalankan:
    python3 ihsg_briefing.py

Script akan generate 2 versi:
  1. WhatsApp  -> maks 500 karakter, maks 10 baris
  2. Email     -> maks 700 karakter, maks 20 baris

Kalau melebihi limit, script akan kasih WARNING supaya bisa dipangkas manual.
"""

from datetime import datetime
import textwrap

# =========================================================
# DATA HARIAN — edit bagian ini setiap pagi
# =========================================================

data = {
    "tanggal": "Rabu, 12 Agustus 2026",
    "tanggal_singkat": "12/8/26",

    # --- Makro Global ---
    "wall_street": "Wall St melemah semalam",
    "komoditas": "Brent USD89,7/brl akibat tensi AS-Iran (Selat Hormuz)",
    "agenda_global": "Malam ini rilis inflasi AS Juli (cons 3,4% YoY headline, 2,5% inti)",

    # --- Makro Domestik ---
    "rupiah": "Rp17.850-17.860/USD",
    "data_domestik": "Penjualan ritel Juli +0,9% YoY, -0,3% MoM",

    # --- IHSG & Teknikal ---
    "close_kemarin": "6.267,88 (-1,53%)",
    "level_pagi": "~6.298 (+1,69%)",
    "support": "6.201 / 6.029",
    "resistance": "6.300-6.385 / 6.454-6.599",
    "leader_saham": ["BREN", "BRPT", "CUAN", "DCII", "AMMN", "ISAT", "BBCA"],
    "leader_sektor": "utilities & teknologi",

    # --- Katalis Spesifik ---
    "katalis": "MSCI Aug 2026 Review hari ini (efektif 1 Sept) - RI masih dibekukan",

    # --- Rekomendasi Saham ---
    "buy_on_weakness": ["AMRT", "ICBP", "HRUM"],
    "trading_buy": ["EMAS"],
    "watchlist": ["MEDC", "ARKO", "ADRO"],

    "disclaimer_pendek": "Bukan ajakan jual/beli",
    "disclaimer_panjang": "Informatif, bukan ajakan jual/beli. Keputusan investasi di tangan Anda.",
}

# =========================================================
# LIMIT
# =========================================================
WA_MAX_CHAR = 500
WA_MAX_LINE = 10
EMAIL_MAX_CHAR = 700
EMAIL_MAX_LINE = 20


# =========================================================
# BUILDER: WhatsApp
# =========================================================
def build_wa(d):
    lines = []
    lines.append(f"📊 IHSG Brief {d['tanggal_singkat']}")
    lines.append(
        f"Rebound {d['level_pagi']} stlh {d['close_kemarin']} kemarin. "
        f"Support {d['support']} | Resist {d['resistance']}"
    )
    lines.append(f"Katalis: {d['agenda_global']} & {d['katalis'].split(' - ')[0]}")
    lines.append(f"Risiko: {d['komoditas']}, rupiah {d['rupiah'].split(' ')[0]}")
    lines.append(f"Leader: {','.join(d['leader_saham'])} ({d['leader_sektor']})")
    lines.append(
        f"Top picks: {','.join(d['buy_on_weakness'])} (BoW), "
        f"{','.join(d['trading_buy'])} (TB)"
    )
    lines.append(f"*{d['disclaimer_pendek']}")
    return "\n".join(lines)


# =========================================================
# BUILDER: Email
# =========================================================
def build_email(d):
    lines = []
    lines.append(f"Subject: Morning Briefing IHSG - {d['tanggal']}")
    lines.append("")
    lines.append("MAKRO")
    lines.append(f"- {d['wall_street']}; {d['komoditas']}")
    lines.append(f"- {d['agenda_global']}")
    lines.append(f"- Rupiah ke {d['rupiah']}")
    lines.append("")
    lines.append("IHSG")
    lines.append(f"- Kemarin {d['close_kemarin']}; pagi ini {d['level_pagi']}")
    lines.append(f"- Support {d['support']}, Resist {d['resistance']}")
    lines.append(f"- Penggerak: {','.join(d['leader_saham'])} ({d['leader_sektor']})")
    lines.append("")
    lines.append("KATALIS")
    lines.append(f"- {d['katalis']}")
    lines.append("")
    lines.append("TOP PICKS")
    lines.append(
        f"- BoW: {', '.join(d['buy_on_weakness'])} | "
        f"Trading Buy: {', '.join(d['trading_buy'])}"
    )
    lines.append(f"- Watchlist: {', '.join(d['watchlist'])}")
    lines.append("")
    lines.append(f"Disclaimer: {d['disclaimer_panjang']}")
    return "\n".join(lines)


# =========================================================
# VALIDATOR
# =========================================================
def validate(text, max_char, max_line, label):
    n_char = len(text)
    n_line = text.count("\n") + 1
    status = "OK" if (n_char <= max_char and n_line <= max_line) else "WARNING: MELEBIHI LIMIT"
    print(f"[{label}] {n_char}/{max_char} karakter | {n_line}/{max_line} baris -> {status}")
    return n_char <= max_char and n_line <= max_line


# =========================================================
# MAIN
# =========================================================
def main():
    wa_text = build_wa(data)
    email_text = build_email(data)

    print("=" * 60)
    print("VERSI WHATSAPP")
    print("=" * 60)
    print(wa_text)
    print()
    validate(wa_text, WA_MAX_CHAR, WA_MAX_LINE, "WhatsApp")

    print()
    print("=" * 60)
    print("VERSI EMAIL")
    print("=" * 60)
    print(email_text)
    print()
    validate(email_text, EMAIL_MAX_CHAR, EMAIL_MAX_LINE, "Email")

    # simpan ke file supaya gampang copy-paste
    with open("wa_briefing.txt", "w", encoding="utf-8") as f:
        f.write(wa_text)
    with open("email_briefing.txt", "w", encoding="utf-8") as f:
        f.write(email_text)


if __name__ == "__main__":
    main()
