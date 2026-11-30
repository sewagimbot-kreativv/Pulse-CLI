"""3-Gate Decision Strip — ringkasan keputusan 5 detik.

Mengonsumsi state orchestrator yang sudah ada. Tidak ada fetch, indikator,
atau perhitungan ulang level TP/SL di sini; semua angka tetap berasal dari
chart/decision dock.
"""

from __future__ import annotations

import re
from typing import Any

from pulse.core.analysis.kalman import kalman_position_phrase

TOTAL_GATES = 3
_VETO_WORDS = ("AVOID", "EXIT", "CASH", "CUT LOSS", "SELL", "STOP")


def _num(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


MAX_TRIGGER_LEN = 200
MAX_REASON_LEN = 320

# Label struktur yang angkanya WAJIB dipertahankan ("Fib 0.786", "Support 1",
# "(3 keluarga)", "4h"). Ikut memotong angka ini merusak kalimat di tengah
# jalan ("Support ( keluarga)"), padahal hanya angka LEVEL HARGA yang boleh
# dibuang karena level sudah jadi milik chart.
_PROTECTED_RES = (
    re.compile(r"\b\d+\s*(?:m|h|d|w|mo|y|menit|jam|hari|minggu|bulan|tahun)\b", re.I),
    re.compile(
        r"\b(?:fib|fibonacci|fibo|support|resistance|s/r|demand|supply|vwap|poc|"
        r"sma|ema|ma|ob|fvg|bb|zona|zone|level|lvl|tier|fase|phase|tf|timeframe|"
        r"stretch|range|score|rank|bar|candle|sesi|session|keluarga)\b"
        r"[\s#:=\-]*\d[\d.,]*",
        re.I,
    ),
    re.compile(
        r"\b\d[\d.,]*\s*(?:keluarga|konfirmasi|candle|bar|hari|sesi|level|zona|"
        r"tier|fase|phase)\b",
        re.I,
    ),
)
# Pecah per kalimat. Lookbehind (?<!\d\.) mencegah pemotongan setelah titik
# desimal ("Rp 2.0B", "Fib 0.786") supaya angka tidak jadi batas kalimat.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])(?<!\d\.)\s*")
_SENTINEL = re.compile(r"\x00G(\d+)G\x00")


def _protect_labels(text: str) -> tuple[str, list[str]]:
    """Sembunyikan label+angka dari mesin pemotong angka level harga."""
    tokens: list[str] = []

    def _hide(match: re.Match[str]) -> str:
        tokens.append(match.group(0))
        return f"\x00G{len(tokens) - 1}G\x00"

    for pattern in _PROTECTED_RES:
        text = pattern.sub(_hide, text)
    return text, tokens


def _terminate(sentence: str) -> str:
    """Kalimat harus selalu berakhir dengan tanda baca, bukan menggantung."""
    sentence = sentence.strip().rstrip(" ,;:-\u2013\u2014")
    if not sentence:
        return ""
    return sentence if sentence[-1] in ".!?\u2026" else sentence + "."


def _fit_sentences(text: str, limit: int) -> str:
    """Potong di batas kalimat — tidak pernah di tengah kata.

    Sisa kalimat yang tidak muat dibuang utuh (teks lengkapnya tetap tersedia
    di panel ALASAN), bukan dipotong lalu digantung dengan elipsis.
    """
    text = text.strip()
    if not text:
        return ""
    if len(text) <= limit:
        return _terminate(text)

    kept: list[str] = []
    for sentence in _SENTENCE_BREAK.split(text):
        candidate = " ".join(kept + [sentence]).strip()
        if len(candidate) > limit:
            break
        kept.append(sentence)
    if kept:
        return _terminate(" ".join(kept))

    # Satu kalimat lebih panjang dari budget: potong di batas klausa terakhir,
    # lalu di batas kata — bukan di tengah kata.
    head = text[:limit]
    for separator in (",", ";", "\u2014", "\u2013", ":"):
        cut = head.rfind(separator)
        if cut > limit * 0.5:
            head = head[:cut]
            break
    else:
        space = head.rfind(" ")
        if space > 0:
            head = head[:space]
    return head.rstrip(" ,;:-\u2013\u2014") + " \u2026"


def _compact(value: Any, limit: int = MAX_TRIGGER_LEN) -> str:
    """Teks kondisi utuh: angka level harga dibuang, label struktur selamat,
    dan kalimat selalu berakhir rapi (tanpa potongan di tengah jalan)."""
    text = _text(value)
    if not text:
        return ""
    text = re.split(r";\s*(?:SL|TP|Stop Loss|Take Profit)\b", text, maxsplit=1, flags=re.I)[0]
    text, tokens = _protect_labels(text)
    # Hanya angka LEVEL HARGA / ukuran posisi yang dibuang (milik chart).
    text = re.sub(r"Rp\s*[\d.,\s\-\u2013\u2014]+", "", text, flags=re.I)
    text = re.sub(r"\b\d[\d.,]*\s*(?:tick|lot|persen|%)\b", "", text, flags=re.I)
    text = re.sub(r"\b\d[\d.,]*\s*(?:-|\u2013|\u2014|s/d|to)\s*\d[\d.,]*\b", "", text, flags=re.I)
    text = re.sub(r"\b\d[\d.,]*\b", "", text)
    text = _SENTINEL.sub(lambda m: tokens[int(m.group(1))], text)
    # Bersihkan sisa tanda baca kosong bekas angka yang dibuang.
    text = re.sub(r"\(\s*[<>]\s*\)", "", text)
    text = re.sub(r"[<>]\s*(?=[,.;]|$)", "", text)
    text = re.sub(r"\(\s*\)|\[\s*\]|\{\s*\}", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ;,-\u2013\u2014")
    return _fit_sentences(text, limit)


def _reason_key(value: Any) -> str:
    """Kunci perbandingan longgar: angka & tanda baca diabaikan, supaya satu
    fakta yang sama tidak tampil dua kali (baris Pemicu vs daftar ALASAN)."""
    stripped = re.sub(r"\d[\d.,]*", " ", _text(value).lower())
    stripped = re.sub(r"[^\w\s]+", " ", stripped)
    return " ".join(stripped.split())


_VETO_LEVELS = {"AVOID", "WARNING", "NONE"}


def _veto_level(value: Any) -> str:
    # Normalisasi kontrak confluence_veto.
    # orchestrator mengirim STRING; bool("NONE") == True
    # pernah membuat VETO aktif untuk semua ticker.
    if isinstance(value, bool):
        return "AVOID" if value else "NONE"
    level = _text(value).upper()
    return level if level in _VETO_LEVELS else "NONE"


def _has_veto(verdict: dict, plan: dict) -> bool:
    action = f"{_text(verdict.get('action'))} {_text(plan.get('action'))}".upper()
    return _veto_level(plan.get("confluence_veto")) == "AVOID" or any(
        word in action for word in _VETO_WORDS
    )


def build_decision_gate(state: dict) -> dict:
    """Buat kontrak decision_gate dari payload orchestrator."""
    state = state or {}
    verdict = state.get("verdict") or {}
    plan = state.get("plan") or {}
    dow = state.get("dow") or {}
    pullback = state.get("pullback") or {}
    kalman = state.get("kalman_atr") or {}
    whale = state.get("whale") or {}
    bandarmology = state.get("bandarmology") or {}
    mtf_dec = (state.get("mtf") or {}).get("decision") or {}
    # Run 4: regime adalah KONTEKS (Jalur A), bukan gate/veto. Diteruskan apa
    # adanya ke UI agar disclaimer bearish tidak bisa hilang di render.
    regime = state.get("regime") or {}
    regime_disclaimer = state.get("regime_disclaimer") or {}
    regime_label = str(
        regime.get("label")
        or ("BEAR" if mtf_dec.get("bear_regime") else "UNKNOWN")
    )
    # BEAR regime TF operasional bukan lagi veto keras: hanya WARNING -
    # analisa lainnya tetap berjalan, tidak langsung dibatalkan.
    mtf_bear_regime = bool(mtf_dec.get("hard_veto") or mtf_dec.get("bear_regime"))

    veto = _has_veto(verdict, plan)
    kalman_release = bool(
        verdict.get("kalman_release") or plan.get("kalman_release") or pullback.get("kalman_release")
        or mtf_dec.get("kalman_release")
    )
    # C2 (audit 2026-11): reclaim Kalman TIDAK boleh mencabut veto struktural.
    # Regime BEAR sudah ditandai WARNING lewat `mtf_bear_regime`; structural
    # veto (AVOID / EXIT / distribusi / peak rejection) tetap berlaku penuh.
    # `kalman_release` tetap dikirim sebagai konteks UI, bukan penentu veto.

    structure_ok = bool(
        pullback.get("is_healthy_pullback") or pullback.get("is_healthy")
        or pullback.get("confirmed_new_high")
    ) and _veto_level(plan.get("confluence_veto")) == "NONE"

    smart_net = _num(dow.get("smart_money_net"))
    foreign_net = _num(dow.get("foreign_net"))
    flow_ok = (
        smart_net is not None
        and foreign_net is not None
        and smart_net > 0
        and foreign_net > 0
        and (_num(plan.get("volume_ratio")) or 0) >= 1.0
    )

    provenance = _text(dow.get("data_availability")) or "UNKNOWN"
    data_ok = provenance.upper() == "FULL" and state.get("data_verified", True) is not False

    # Konfirmasi partisipasi volume (soft modifier dari orchestrator).
    # Dipakai UI untuk chip status, dan untuk narasi alasan saat belum
    # terkonfirmasi. Tidak pernah mengubah `status`/`veto` gate.
    volume_confirmation = verdict.get("volume_confirmation")
    if not isinstance(volume_confirmation, dict):
        volume_confirmation = None
    vol_state = _text((volume_confirmation or {}).get("state")).upper()

    gates = [structure_ok, flow_ok, data_ok]
    passed = sum(bool(gate) for gate in gates)

    missing: list[str] = []
    if veto:
        missing.append("Veto distribusi/struktural aktif")
    if not structure_ok:
        missing.append(_compact(pullback.get("condition")) or "Pullback belum terkonfirmasi")
    if not flow_ok:
        missing.append("Konfirmasi flow (smart money + asing) belum solid")
    if not data_ok:
        missing.append("Data broker belum FULL/terverifikasi")
    if mtf_bear_regime:
        # Posisi TF operasional diambil dari kalman_release yang dihitung sekali
        # di mtf.py — BEAR tidak boleh diasumsikan identik dengan "di bawah".
        op_pos = kalman_position_phrase(price_above=mtf_dec.get("kalman_release"))
        missing.append(
            f"WARNING: BEAR REGIME - tren TF operasional {op_pos} garis Kalman; "
            "analisa lanjutan tetap dijalankan"
        )

    # Setiap item adalah kalimat utuh (tidak pernah terpotong di tengah kata).
    conclusions = [_terminate(item) for item in missing]
    conclusions = [item for item in conclusions if item]
    if not conclusions:
        conclusions = ["Semua gate terpenuhi."]

    trigger = _terminate(
        _compact(plan.get("entry_note"))
        or _compact(pullback.get("condition"))
        or "Tunggu konfirmasi struktur, volume, dan aliran dana"
    )

    # Volume belum terkonfirmasi = konteks kehati-hatian, BUKAN veto/gate gagal.
    # Ditempatkan sebelum trigger agar terbaca lebih dulu oleh pengguna.
    # Catatan: TIDAK memakai `_compact()` karena helper itu membuang angka
    # sebagai level harga — di sini rasio (mis. 0.41x) justru informasinya.
    vol_reason = ""
    if vol_state == "UNCONFIRMED":
        vol_label = re.sub(r"\s+", " ", _text((volume_confirmation or {}).get("label"))).strip()
        vol_note = re.sub(r"\s+", " ", _text((volume_confirmation or {}).get("note"))).strip()
        vol_reason = _terminate(
            _fit_sentences(
                f"{vol_label} — {vol_note}" if vol_note else vol_label,
                MAX_REASON_LEN,
            )
        )

    status = "VETO" if veto else (
        "WARNING" if mtf_bear_regime else
        ("READY" if passed == TOTAL_GATES else "WAIT")
    )

    reasons: list[str] = []
    seen = {_reason_key(trigger)} if trigger else set()
    if vol_reason:
        seen.add(_reason_key(vol_reason))
        reasons.append(vol_reason)
    candidates = (
        _text(plan.get("entry_note")),
        _text(pullback.get("condition")),
        _text(state.get("rsi_high_warning")),
        _text(kalman.get("churning_reason")),
        _text(kalman.get("climax_reason")),
        _text(kalman.get("double_extreme_overbought_reason")),
        _text(whale.get("short_trading_warning")),
        *(_text(r) for r in (bandarmology.get("risks") or [])[:2]),
    )
    for candidate in candidates:
        fitted = _fit_sentences(re.sub(r"\s+", " ", candidate).strip(), MAX_REASON_LEN)
        key = _reason_key(fitted)
        if not key or key in seen:
            continue
        seen.add(key)
        reasons.append(fitted)
        if len(reasons) >= 3:
            break

    return {
        "status": status,
        "passed": passed,
        "total": TOTAL_GATES,
        "missing": " ".join(conclusions),
        "missing_items": conclusions,
        "trigger": trigger,
        "veto": bool(veto),
        "bear_regime": mtf_bear_regime,
        "regime_warning": "WARNING: BEAR REGIME" if mtf_bear_regime else None,
        "regime_label": regime_label,
        "regime_disclaimer": regime_disclaimer,
        "kalman_release": kalman_release,
        "tf_operational": mtf_dec.get("tf_operational"),
        "mtf_trend": mtf_dec.get("trend"),
        "mtf_reason": mtf_dec.get("reason"),
        "provenance": provenance,
        "cache_age_s": None,
        "reasons": reasons,
        # INFO RSI tinggi: bukan gate, bukan veto, hanya disampaikan ke UI.
        "rsi_high_warning": _text(state.get("rsi_high_warning")) or None,
        # Konfirmasi partisipasi volume (soft modifier, bukan gate/veto).
        "volume_confirmation": volume_confirmation,
    }
