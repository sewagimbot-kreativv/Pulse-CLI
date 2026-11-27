"""Unit tests untuk kontrak respons LLM (anti disclaimer-only)."""

from pulse.ai.response_guard import (
    budget_for_prompt,
    build_incomplete_message,
    guard_command_response,
    has_meaningful_content,
    is_truncation_only,
    needs_latin_retry,
    strip_truncation_note,
)

NOTE = (
    "*(Catatan: Sebagian analisis terpotong batas token provider. "
    "Gunakan model ⚡ Performance (DeepSeek-V4) untuk kelengkapan maksimal)*"
)


def test_disclaimer_dihapus_dan_terdeteksi():
    assert strip_truncation_note(f"Analisis '{'x' * 60}'.\n\n{NOTE}").startswith("Analisis")
    assert is_truncation_only(NOTE) is True
    assert is_truncation_only(f"Morning Brew lengkap {'ya' * 30}. {NOTE}") is False


def test_meaningful_content_menghitung_alfanumerik():
    assert has_meaningful_content(
        "Target PGAS Rp 1.570 hingga Rp 1.620 atau +4.0 persen dari area demand yang solid"
    ) is True
    assert has_meaningful_content("Rp 1.570 - 1.620 (+4.0%)") is False
    assert has_meaningful_content("...") is False
    assert has_meaningful_content(NOTE, 1) is True


def test_retry_dipicu_konten_kosong_atau_cjk():
    assert needs_latin_retry("外资买入主力", "") is True
    assert needs_latin_retry("Morning Brew lengkap 20 baris dengan angka.", "Morning Brew lengkap 20 baris dengan angka.") is False


def test_budget_ringkas_dibatasi():
    assert budget_for_prompt("Buat Morning Brew maksimal 700 karakter", 4096) == 1200
    assert budget_for_prompt("Analisis mendalam", 4096) == 4096


def test_guard_incomplete_tidak_menambah_catatan_internal():
    guarded, meta = guard_command_response(
        "⚠️ Respons AI dari model hy4-flash tidak dapat diverifikasi.",
        {"model": "hy4-flash", "incomplete": True, "truncated": True},
    )
    assert meta == {"incomplete": True}
    assert "Catatan internal" not in guarded


def test_output_deterministik_tidak_diubah_saat_meta_bersih():
    """Perintah tanpa LLM (/fast, /dow) harus lolos utuh, bukan disensor."""
    report = (
        "─── DOW REALTIME RADAR & MONEY FLOW (/fast) ───\n"
        "🔵 [TOP PULLBACK SEHAT]\n"
        "BBCA Rp 5.875 +0.70% CR3 80.6% retest VWAP\n"
        "ANTM Rp 2.310 +1.20% CR3 71.4% absorpsi volume\n"
    )
    guarded, meta = guard_command_response(report, {})
    assert guarded == report.strip()
    assert meta == {}
    assert "batas token" not in guarded


def test_guard_menolak_respons_disclaimer_saja():
    guarded, meta = guard_command_response(NOTE, {"model": "hy4-flash", "truncated": True})
    assert meta["incomplete"] is True
    assert "tidak dapat diverifikasi" in guarded
    assert "DeepSeek-V4" not in guarded


def test_guard_menambahkan_warning_singkat_jika_truncated_tapi_berisi():
    body = "─── Morning Brew\n🌐 Global Macro\n" + ("Data riil. " * 8)
    guarded, meta = guard_command_response(body, {"model": "hy4-flash", "truncated": True})
    assert meta == {"truncated": True}
    assert "batas token" in guarded
    assert len(guarded) < len(body) + 200


def test_pesan_gagal_tidak_menyarankan_model_tetap():
    msg = build_incomplete_message("hy4-flash", truncated=True, cjk=True)
    assert "hy4-flash" in msg
    assert "DeepSeek-V4" not in msg
