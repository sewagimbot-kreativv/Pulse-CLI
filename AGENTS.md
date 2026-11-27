# Aturan Kerja Agen (AGENTS.md)

Dokumen ini berisi pedoman, larangan, dan aturan teknis yang wajib diikuti oleh kecerdasan buatan (AI Agen) yang melakukan pengembangan pada repositori **Pulse-CLI**.

---

## 0. SOURCE OF TRUTH — LOCALHOST 8402 (ATURAN TEGAS)

* **Satu-satunya aplikasi yang dikembangkan dan divalidasi** adalah `python -m pulse.web.server` di `http://localhost:8402` (arch layout: `?layout=arch`).
* **Frontend yang boleh diedit**: `pulse/web/static/` (`index.html`, `js/`, `css/`).
* **Dilarang menyunting** HTML standalone atau prototipe lain, termasuk:
  * `fios-architectural-grid.html`
  * `~/Desktop/FIOS System/**`
  * `~/Desktop/fios_architectural_grid_edition layout.html`
  * `pulse/web/static/designs/design1/index.html`
  * workspace chat Cline `/Users/alindyasaputra/.cline/data/workspaces/chat/**`
* **Asumsi default request**: kata `chart`, `candlestick`, `tools chart`, `Fibonacci`, `trendline`, `indikator`, atau `UI` tanpa path = localhost 8402 / repo ini.
* **Verifikasi wajib sebelum edit**: `lsof -nP -iTCP:8402 -sTCP:LISTEN`, lalu cocokkan CWD PID dengan repo ini. Jika berbeda, tanyakan ke user.
* Aturan ini identik dengan `.clinerules` bagian CORE DIRECTIVE #5 dan Section 6.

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

---

## 5. Aturan Bahasa & Istilah Output AI (OUTPUT LANGUAGE)
* **OUTPUT LANGUAGE: Bahasa Indonesia**: Seluruh reasoning dan final answer wajib dalam Bahasa Indonesia.
* **Istilah Keuangan Baku**: Dilarang menerjemahkan istilah secara aneh. Gunakan istilah pasar Indonesia yang natural: `foreign flow`, `yield`, `Rupiah`, `valuasi`, `earnings`, `risk-off`, `accumulation`, `distribution`, `catalyst`.
* **Larangan Istilah Slang / Non-Standar**: Dilarang keras menggunakan julukan tak standar seperti "Gajah Merah" atau bahasa Mandarin/Chinese (misalnya 外资). Hanya gunakan kode ticker resmi IHSG (BBCA, BBRI, BMRI, TLKM, ADRO) dan istilah serapan baku.

---

## 6. Desain Visual Antarmuka (UI Guidelines)
* **Warna Status & Penilaian**: Hindari komponen kartu atau aksen neon ungu (*purple neon glowing cards*). Gunakan tema dark mode *emerald green* / slate glassmorphism yang bersih dan konsisten dengan identitas FIOS.

---

## 7. Doktrin "Calculate Once, Consume Everywhere" (Single Source of Truth)
* **Larangan Redundansi I/O & Compute**: Dilarang keras melakukan duplikasi fetch network (seperti memanggil `fetch_stock` atau `get_history_df` berulang kali untuk emiten yang sama) maupun menghitung ulang indikator teknikal/Kalman di modul downstream yang berbeda.
* **Orkestrasi Terpusat**: Seluruh data primer (Stock info, Historical OHLCV DataFrame, TechnicalIndicators, dan Kalman-ATR Context) wajib diambil dan dihitung **tepat 1x** di level orchestrator/entry-point, lalu dibagikan (*passed as dependency arguments*) ke modul analisis turunannya (`DowPhaseScreener`, `TradingPlanGenerator`, `AIChatContext`).
* **Integritas Konsistensi Nilai**: Nilai harga berjalan, batas resisten/support, ekuilibrium Kalman, dan rata-rata modal bandar yang dikonsumsi oleh seluruh komponen sistem wajib bersumber dari satu objek referensi yang identik guna mencegah inkonsistensi metrik.
