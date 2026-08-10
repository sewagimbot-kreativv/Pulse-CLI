# Log Keputusan Desain (DECISIONS.md)

Dokumen ini mencatat keputusan desain teknis penting yang diambil selama pengembangan repositori **Pulse-CLI**, beserta rasionalisasinya.

---

## 1. Pemilihan Provider LLM Dinamis (Google AI & DeepSeek)
* **Keputusan**: Mengizinkan pengguna memilih antara Google AI (Gemini) dan DeepSeek secara dinamis melalui antarmuka web, dengan mendeteksi otomatis model yang kompatibel berdasarkan API Key yang diinput.
* **Rasionalisasi**: 
  * Google AI menawarkan kemampuan pemrosesan multimodal yang cepat (Gemini 2.5 Flash), sementara DeepSeek menawarkan efisiensi biaya dan keandalan penalaran yang tinggi.
  * Backend server mengimplementasikan pemrosesan dinamis di `pulse/ai/client.py` dengan mengubah `base_url` dan HTTP headers berdasarkan provider aktif tanpa membutuhkan library client SDK terpisah untuk masing-masing provider.

---

## 2. Manajemen Konfigurasi Tanpa Restart Server
* **Keputusan**: Menggunakan modul `python-dotenv` untuk menulis konfigurasi baru langsung ke file `.env` di disk, lalu secara instan memanggil kembali `load_dotenv(override=True)` dan menyalin nilai-nilai tersebut ke dalam singleton `settings` di memori backend.
* **Rasionalisasi**: Memaksa pengguna mematikan dan menghidupkan kembali server setiap kali mereka memperbarui API key atau Stockbit token harian akan merusak pengalaman pengguna (UX). Melalui sinkronisasi in-memory ini, perubahan langsung diterapkan secara realtime untuk permintaan API berikutnya.

---

## 3. Desain Layar Terbagi (Split-Screen) pada Web UI
* **Keputusan**: Mengatur antarmuka web menggunakan tata letak grid dua kolom: kolom kiri menampilkan Chart interaktif (TradingView Lightweight Charts) dan kolom kanan menampilkan **Pulse AI Command Center** (Chat Panel).
* **Rasionalisasi**: Visualisasi grafik harga saham saja tidak cukup memberikan context bagi trader, sementara bot TUI di terminal tidak memiliki grafik interaktif yang dinamis. Dengan menggabungkannya dalam satu layar terintegrasi, pengguna dapat melihat pergerakan harga sekaligus berdiskusi atau melakukan analisis teknikal/fundamental instan pada saham tersebut tanpa berpindah aplikasi.

---

## 4. Penghapusan Kompleksitas Validation Alias pada Pydantic Settings
* **Keputusan**: Menghapus penggunaan `validation_alias=AliasChoices(...)` pada properti config di kelas `AISettings` dan menggantinya dengan deklarasi properti standar.
* **Rasionalisasi**: Pydantic v2 melarang input yang tidak dikenal secara default ketika melakukan inisialisasi nested models jika tidak dikonfigurasi dengan tepat. Karena `pydantic-settings` secara otomatis dapat melakukan pemetaan bertingkat menggunakan pembatas `__` (misalnya `PULSE_AI__PROVIDER` menjadi `ai.provider`), penggunaan alias manual justru memicu error validasi `extra_forbidden` ketika membaca input dictionary dari lingkungan (.env).

---

## 5. Mekanisme Keamanan CDNs & Toleransi Gangguan
* **Keputusan**: Membungkus logika inisialisasi TradingView Lightweight Charts dengan validasi `typeof LightweightCharts === 'undefined'` dan menambahkan null checks pada setiap manipulasi series objek (`if (candleSeries) ...`).
* **Rasionalisasi**: Pengguna terkadang menjalankan server secara luring (offline) atau berada di belakang jaringan yang memblokir CDN `unpkg.com`. Dengan mekanisme ini, aplikasi tidak mengalami crash JavaScript total yang mengunci seluruh halaman, melainkan menampilkan peringatan informatif yang rapi di layar.
