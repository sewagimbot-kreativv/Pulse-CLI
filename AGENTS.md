# Aturan Kerja Agen (AGENTS.md)

Dokumen ini berisi pedoman, larangan, dan aturan teknis yang wajib diikuti oleh kecerdasan buatan (AI Agen) yang melakukan pengembangan pada repositori **Pulse-CLI**.

---

## 1. Lingkungan Kerja & Virtual Environment
* **Wajib Gunakan Virtual Environment**: Selalu gunakan Python executable dari `.venv` (`.venv/bin/python`) atau jalankan perintah setelah mengaktifkan virtual environment (`source .venv/bin/activate`).
* **Instalasi Paket Baru**: Jangan pernah melakukan `pip install` secara global. Selalu tambahkan package baru ke dalam environment lokal dengan `.venv/bin/pip install`.

---

## 2. Pengelolaan Konfigurasi & Pydantic
* **Pydantic Import Constraints**: 
  * Di versi Pydantic v2, jangan pernah mengimpor `AliasChoices` dari `pydantic_settings`. Impor langsung dari `pydantic` (`from pydantic import AliasChoices`).
  * Untuk mencegah error validasi input tak terduga (`extra_forbidden` / `Extra inputs are not permitted`), hindari penggunaan `validation_alias` yang rumit pada kelas nested settings (`AISettings`). Deklarasikan properti sebagai kolom standar; `pydantic-settings` akan otomatis memetakan variabel dari `.env` berdasarkan `env_prefix` dan `env_nested_delimiter` (misalnya `PULSE_AI__PROVIDER` dipetakan ke `ai.provider`).
* **Sinkronisasi In-Memory**: Setelah menulis perubahan ke `.env` melalui server API, panggil `load_dotenv(override=True)` dan perbarui nilai singleton `pulse.core.config.settings` secara dinamis agar konfigurasi langsung aktif tanpa perlu mematikan ulang server.

---

## 3. Aturan Pengembangan Frontend (`index.html`)
* **Urutan DOM Parsing**: Pastikan seluruh elemen HTML (termasuk settings drawer, toast, dan kontainer chat) dideklarasikan **di atas** tag utama `<script>`. Hal ini untuk mencegah error `null pointer` saat script mencoba menambahkan event listener pada elemen DOM yang belum diparse oleh peramban.
* **Keamanan CDN**: Selalu periksa apakah library CDN eksternal berhasil dimuat sebelum menggunakannya.
  * Lakukan pengecekan `typeof LightweightCharts === 'undefined'` sebelum inisialisasi chart.
  * Tampilkan pesan error ramah pengguna di dalam kontainer jika library gagal dimuat, dan gunakan pengkondisian `if (candleSeries) ...` sebelum memanggil `setData` untuk mencegah crash total.
* **Responsivitas**: Pertahankan visual glassmorphic dan layout grid responsif. Pastikan chart dapat menyesuaikan ukurannya secara otomatis menggunakan `ResizeObserver`.

---

## 4. Keamanan Informasi & Token
* **Penyembunyian Token**: Data sensitif seperti `STOCKBIT_TOKEN` harian dan API Key (Gemini/DeepSeek) tidak boleh ditampilkan secara polos di antarmuka web. Selalu gunakan penyamaran nilai (masking) seperti `********` atau `eyJ...abcd` di backend sebelum mengirimkannya melalui API `/api/settings`.
