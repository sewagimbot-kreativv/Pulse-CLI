# Peta Jalan Pengembangan (ROADMAP.md)

Dokumen ini berisi peta jalan (milestone) jangka pendek hingga jangka panjang untuk pengembangan aplikasi **FIOS** (d/h Pulse-CLI).

---

## 🚀 Status Milestones

| Milestone | Keterangan | Status | Target Waktu |
| :--- | :--- | :---: | :---: |
| **M1: Core LLM & Token Validation** | Integrasi Google AI/DeepSeek dinamis, validasi JWT Stockbit harian, sinkronisasi memori tanpa restart. | **SELESAI** | Agustus 2026 |
| **M2: Command Center Web Console** | Integrasi layout split-screen, API eksekusi perintah bot, dan widget asisten interaktif di browser. | **SELESAI** | Agustus 2026 |
| **Sprint 1: iOS & Mobile Adaptation** | Viewport PWA, safe-area-insets, iOS Bottom Sheet drawer, touch target 44px+, AMOLED theme. | **SELESAI** | Agustus 2026 |
| **Sprint 2: Drawing Tools & Indicators (M4)** | Timeframe 4H & 1D, Indikator Teknikal Realtime (EMA 21/50/200, Dual Bollinger Bands, RSI 14 sub-chart 20-50-80), Opsi Backup GitHub. | **SELESAI** | Agustus 2026 |
| **Sprint 3: Real-time Transaction Summaries (M5)** | Visualisasi broker summary harian, pergerakan bandarmologi, dan deteksi dini akumulasi/distribusi saham. | *MENUNGGU KONFIRMASI* | Q4 2026 |
| **Sprint 4: Funda Chart & ML Engine** | Grafik Keuangan TradingView (Revenue vs Net Income, EPS, PE/PBV Bands) & Machine Learning Price & Fair Value Predictor. | *TERJADWAL* | Q4 2026 |

---

## 📋 Detil Tahapan Rencana Kerja

### Sprint 1: iOS & Mobile Safari Adaptation (Penyempurnaan Sprint 1)
* **Tujuan**: Memastikan web app teroptimasi penuh untuk tampilan mobile, siap dikonversi ke PWA/iOS WebApp, dan bebas bentrok overlay di layar AMOLED.
* **Pencapaian**:
  * Menambahkan meta tags PWA iOS (`viewport-fit=cover`, `apple-mobile-web-app-capable`, status bar translucent, theme-color `#070a0e`).
  * Mengatur `safe-area-inset-*` pada header, main container, footer, dan toast.
  * Mentransformasi Settings Drawer menjadi native **iOS Bottom Sheet** melayang pada ukuran layar `< 650px`.

### Sprint 2: Drawing Tools & Technical Indicators (Milestone 4)
* **Tujuan**: Memberikan kemampuan analisis teknis mandiri bagi pengguna di samping asisten bot AI.
* **Pencapaian**:
  * Menambahkan opsi timeframe `4H` dan `1D` dengan penanganan Unix Timestamp otomatis.
  * Menghitung indikator teknikal **EMA 21/50/200**, **Dual Bollinger Bands (BB1 & BB2 custom)**, dan **RSI (14)** sub-chart di bawah volume dengan garis batas samar (20-50-80).
  * Menambahkan fitur **Backup ke GitHub** langsung dari tombol web app / script.

### Sprint 2.5: Modular Architecture & Component Decoupling (SKIPPED)
* **Catatan**: Dilewati sesuai arahan pengguna untuk langsung menuju Sprint 3.

### Sprint 3: Real-time Transaction Summaries (Milestone 5) (COMPLETED)
* **Tujuan**: Visualisasi peta transaksi broker (Bandarmologi) IDX.
* **Pencapaian**:
  * Membuat endpoint `/api/broker-summary` yang mengambil data broker flow dari Stockbit (dengan pemetaan ZP ke Maybank Indonesia).
  * Menggambar Diagram Lingkaran (Pie Chart Canvas) partisipasi broker (Foreign % vs Domestic % vs Retail %) dan visualisasi tabel Akumulasi/Distribusi Top 5 Buyers & Top 5 Sellers persis di bawah grafik utama.

### Sprint 4: Funda Chart & Machine Learning Engine
* **Tujuan**: Visualisasi data keuangan historis dari TradingView Scanner API dan modul prediksi berbasis Machine Learning.
* **Tugas**:
  * Mengambil data fundamental (Revenue, Net Profit, EPS, PE, PBV, ROE) via `tradingview-screener`.
  * Memvisualisasikan Funda Chart (Histogram Pendapatan vs Laba Bersih & Valuasi Band) di Lightweight Charts.
  * Membangun ML Engine (`Prophet` / `XGBoost` / `RandomForest`) untuk proyeksi harga saham & pencapaian *Fair Value Score* (0-100).
