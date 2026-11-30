# Log Keputusan Desain (DECISIONS.md)

Dokumen ini mencatat keputusan desain teknis penting yang diambil selama pengembangan repositori **Pulse-CLI**, beserta rasionalisasinya.

---

## 0c. Ketahanan Data Chart Intraday (Fallback, Cache, Stale)
* **Keputusan**:
  * `/api/history` tidak lagi memakai satu interval `1h` untuk `4H`. Sumber
    dicoba berurutan: `15m(16 bar) → 30m(8) → 1h(4) → 1d(degraded)`. TF lain
    punya rantai sendiri (`1m/5m/15m/1H`) mengikuti batas retensi Yahoo.
  * Data disimpan di `DataCache` (diskcache yang sudah dipakai Stockbit) dengan
    TTL segar 90 detik (intraday) / 1800 detik (harian), plus TTL stale 7 hari.
    Saat semua sumber gagal, cache lama dikirim dengan `stale: true`,
    `degraded: true`, dan alasan — bukan 404 "No historical data found".
  * Satu lock per `(ticker, TF)` mencegah request ganda membanjiri Yahoo;
    retry dengan backoff + jitter hanya pada sumber pertama.
  * Frontend mempertahankan candle terakhir dan menampilkan banner
    non-blocking; error overlay penuh hanya dipakai bila belum ada candle.
* **Rasionalisasi**:
  * Terbukti `ESIP.JK` memiliki 404 bar `1h` dan 1319 bar `15m`; kegagalan
    sebelumnya bersifat intermiten (Yahoo `Edge: Too Many Requests`), bukan
    karena emiten tidak punya data. Pesan lama menyesatkan pengguna.
  * Agregasi 4H dari `1h` menghasilkan bucket 2 jam di sesi sore dan bar yang
    melintasi jeda siang. Memakai `15m` menyelaraskan chart dengan doktrin MTF
    (`BARS_PER_4H = 16`) yang sudah dipakai engine keputusan.
  * 'Kejujuran data' dijaga: fallback dengan interval lebih kasar diberi label,
    data stale diberi label; tidak ada harga karangan.

---

## 0. Kejujuran Data & Screener Funnel (P0/P1)
* **Keputusan**:
  * Seluruh estimasi CR3 berbasis formula `rel_vol` di screener matrix dihapus. CR3 hanya bersumber dari data broker terverifikasi (orchestrator), atau `null`.
  * Fallback enrichment Scalper Radar tidak lagi mengisi `cr3`, `buyer_seller_ratio`, `bandar_avg`, atau `top_buyer` secara karangan. Kandidat tanpa data broker ditandai `data_verified: false` dan skornya dipotong.
  * Tambah guardrail ARA/ARB (`change_pct` di luar -7% s/d 15%) dan kelayakan tick (1 fraksi BEI maksimal 1% harga).
  * Engine digabung dalam satu funnel bertahap: vote antar-preset, verifikasi lewat orchestrator (Technical + Kalman + Dow + Trading Plan + Bandarmology), lalu SAPTA, lalu grade dan rencana eksekusi tick-valid untuk gaya `intraday` dan `btst`.
* **Rasionalisasi**:
  * Angka broker karangan membuat trader mengambil keputusan atas dasar data yang tidak ada. Lebih baik kolom menampilkan `—` daripada angka semu.
  * Saham yang sudah lari atau terkunci ARA tidak bisa di-scalp; saham berharga sangat murah membuat stop loss hanya 1-2 tick setelah tick BEI dipertimbangkan.
  * Setiap preset yang berdiri sendiri hanya menangkap satu dimensi. Vote antar-preset mengubah enam preset menjadi satu konfirmasi silang, sementara orchestrator memastikan indikator hanya dihitung sekali per ticker.

---

## 0b. Jurnal Sinyal & Kalibrasi Berbasis Hasil (P3)
* **Keputusan**:
  * Setiap sinyal funnel dicatat otomatis ke `data/signals/journal.jsonl` (entry, target, cut loss, gaya, preset, skor).
  * Sinyal dinilai (settle) dengan high/low harian yfinance: intraday dievaluasi pada hari entry, BTST pada hari entry dan H+1.
  * Bila TP dan cut loss tersentuh pada hari yang sama, hasil dihitung LOSS (konservatif) karena tidak ada data urutan intraday.
  * Statistik hit-rate dan rata-rata R diagregasi per gaya, per preset, dan per jam sinyal.
* **Rasionalisasi**:
  * Tanpa jejak hasil, threshold (R:R, batas ±15%, bobot grade) hanya asumsi dan tidak bisa dituning secara objektif.
  * Aturan konservatif mencegah hit-rate tampak lebih bagus daripada kenyataan, sehingga kalibrasi tidak menyesatkan.

---

## 0c. Auto-Reload Launcher FIOS & Kerapatan Output LLM
* **Keputusan**:
  * `fios_agent_run.sh` menjalankan watchdog yang memantau checksum file `.py`/`.yaml`; saat berubah, proses server dihentikan dan `launchd` (`KeepAlive=true`) menyalakannya kembali dengan kode baru.
  * Port default launcher diselaraskan ke 8402, dan plist `com.fios.web` diarahkan ke direktori Desktop dengan `KeepAlive`.
  * Output LLM dibatasi ganda: instruksi kerapatan di system prompt (maksimal ~600/900 karakter dengan struktur verdict → data kunci → level → risiko) dan jaring pengaman `enforce_char_limit()` yang memotong di batas kalimat utuh.
* **Rasionalisasi**:
  * Reload manual memutus alur kerja saat tuning engine intensif; auto-reload menjaga kode yang dijalankan selalu versi terbaru tanpa langkah manual.
  * Batas karakter menjaga jawaban tetap tajam pada ruang UI yang terbatas, sementara pemotongan di batas kalimat mencegah esensi analisa terpenggal di tengah kata.

---

## 0d. Mode Heikin Ashi Dua Toggle (Faithful vs Harga Aktual)
* **Keputusan**:
  * Grafik teknikal punya dua toggle terpisah: `Tipe Candle` (`Candle` / `Heikin Ashi`) dan `Sumber Indikator` (`Harga Aktual` / `HA`).
  * Transformasi Heikin Ashi dihitung sekali di `pulse/web/static/js/chart-mode.js` dan di-cache per array mentah; candle dan indikator berbagi array hasil yang sama.
  * `lastFetchedCandles` tidak pernah ditimpa: level Entry/SL/TP, harga header, `change %`, broker summary, orchestrator, AI, dan jurnal selalu memakai OHLC aktual.
  * Kombinasi `Candle` + `Indikator: HA` sengaja tidak disediakan; saat candle standar, sumber indikator dipaksa `Harga Aktual`, namun pilihan user tersimpan dan pulih saat kembali ke HA.
  * Badge di status rail menjelaskan kombinasi aktif (`HA · INDIKATOR HA` / `HA · INDIKATOR AKTUAL`); preferensi disimpan di `localStorage` (`fios_chart_mode`, `fios_indicator_source`).
* **Rasionalisasi**:
  * TradingView mendokumentasikan OHLC Heikin Ashi bersifat sintetis dan *"unsuited to backtesting or automated trading, as orders execute on market price"* (Pine Docs — Non-standard charts data). Karena itu level order tidak boleh ikut HA.
  * Menyediakan dua toggle membuat pengguna bisa memilih: visual faithful seperti TradingView, atau indikator yang sejajar dengan kartu analisis FIOS — tanpa reload, tanpa fetch tambahan, dan tanpa mengganti library chart.

---

## 0e. Identitas Emiten, Sektor, & Tata Letak Kontrol Chart
* **Keputusan**:
  * Header chart menampilkan `Nama Emiten` + chip `Sektor` (font 0.72rem / 0.62rem) menggantikan teks statis `IDX Equities`.
  * `sector` dan `industry` diekspos dari `get_orchestrated_ticker_state()` dengan memakai `StockData` yang sudah di-fetch sekali di `fetch_stock()` — tidak ada request baru. Header memakai promise `getOrchestratorData()` yang sama, jadi tetap satu fetch.
  * Indeks (`IHSG`, `LQ45`, `IDX30`, `JII`) memakai label statis + chip `Indeks` karena tidak punya sektor perusahaan.
  * Nilai sektor dari yfinance ditampilkan apa adanya dengan awalan `Sektor`; tidak diterjemahkan atau dikarang (konsisten dengan prinsip kejujuran data §0).
  * Kontrol chart dipisah menjadi dua kolom berlabel: `Tampilan` (swatch, Tipe Candle, Sumber Indikator) dan `Indikator` (7 chip). Status OFF memakai kelas `.is-off` (opacity 0.6) agar tidak menyamar sebagai disabled.
* **Rasionalisasi**:
  * Rancangan `design1ui.md` mensyaratkan `Ticker / Company / Sector` sebagai anchor kiri header dan *"Sector/industry appears as muted chips"*. Menampilkan `IDX Equities` menyembunyikan informasi emiten yang sudah tersedia gratis dari payload yang sama.
  * Dua label "Indikator" bersebelahan dan chip `VPD` yang menyendiri membuat kontrol sulit dipindai; pemisahan baris + kolom label membuat tiap kontrol punya konteks yang jelas tanpa menambah tinggi header secara berarti.
  * Memakai ulang payload orchestrator menghindari duplikasi I/O dan menjaga satu sumber kebenaran untuk nama/sektor emiten.

---

## 0f. Layout "Arch" (FIOS 2.0) — Relocation Adapter & Tema Slate
* **Keputusan**:
  * Layout arsitektural baru diaktifkan lewat `?layout=arch` (tersimpan di
    `localStorage['fios_layout']`). **Sejak FIOS 2.0 layout Arch adalah default**
    (membuka `FIOS.app` / `http://localhost:8402/` tanpa parameter langsung
    menampilkan Arch); layout classic tetap utuh dan dibuka lewat
    `?layout=classic` atau tombol **CLASSIC**.
  * **Default tema mengikuti layout**: Arch → `slate`, Classic → `neon`. Pilihan
    tema pengguna ditandai `localStorage['fios_theme_explicit']` (di-set oleh
    tombol TEMA & dropdown Settings) dan selalu menang; nilai `fios_theme` yang
    hanya hasil default otomatis tidak dianggap pilihan, supaya berpindah layout
    tetap membawa tema yang sesuai. **Jebakan yang ditemukan lewat uji runtime:**
    menimpa `window.applyTheme` dengan wrapper memicu rekursi tak berujung
    (`Maximum call stack size exceeded`) karena nama itu juga dipakai internal —
    karena itu fungsi internal dinamai `applyThemeInternal()`.
  * **Tata letak zona chart disesuaikan permintaan pengguna**: telemetri 6-kolom
    dipindah ke **bawah chart** (chart mendapat ruang vertikal maksimal) dan dock
    kanan diisi **AI Command Center** menggantikan decision bento. Panel keputusan
    (sinyal/level/sizing) tidak dihapus: `decision.js` kini merendernya ke
    `#arch-plan` di puncak panel ANALITIK. Adapter juga membuang wadah
    `.split-screener-layout` yang menjadi kosong setelah tabel screener pindah ke
    tab dan AI pindah ke dock, agar tidak muncul kotak kosong.
  * **Daftar watchlist default hanya dari API server**: percobaan dengan fallback
    saran cepat dropdown membuat rail sempat menampilkan daftar berbeda dari
    server (ADMR dari markup vs ADRO dari preset) — fallback itu dibuang dan
    diganti status "memuat".
  * **Watchlist dapat diedit** (`js/arch/watchlist.js`): tombol ＋/×/↺, tersimpan
    di `localStorage['fios_arch_watchlist_v1']`. Daftar default **bukan** array
    hardcode di JS: diambil dari preset **`watchlist` milik server** lewat
    `/api/screener/matrix` (satu panggilan yang sekaligus memberi harga + Δ%).
    Percobaan pertama memakai isi tabel screener sebagai sumber, tetapi terbukti
    tidak andal — sebagian baris bertanda ikon sehingga hanya **1 dari 8** kode
    terbaca (`currentList()` = `['ADRO']`) — maka sumber dipindah ke API.
    Penyedia harga dipisah ke `js/arch/quotes.js` dengan batas 10 fetch/siklus.
  * **Funnel Swing & Radar Scalper dinyatakan BUKAN bug layout**: diukur langsung
    di server, `GET /api/screener/funnel?gaya=swing` mengembalikan **HTTP 200 dalam
    22 detik** dengan 3 kandidat Grade A, dan perilakunya **identik di layout arch
    maupun classic**. Keluhan "tidak jalan" berasal dari (a) durasi proses yang
    panjang sementara modal hanya menampilkan satu pesan statis, dan (b) Radar yang
    memakai universe **⭐ Watchlist Utama** yang memang sedang tidak punya setup
    scalper. Perbaikannya: penghitung waktu berjalan di kepala modal
    (`js/arch/modal-watch.js`, amber >90s, merah >240s) + petunjuk universe di tab
    SCREENER. Tidak ada kode produksi yang diubah.
  * Panel ANALITIK dirapikan: sisa cangkang klasik (`#m3-omnibar` brand-only dan
    shell `.chart-card` yang sudah dikosongkan relokasi) **tidak** ikut
    dipindahkan — keduanya muncul sebagai dua kotak kosong di bawah panel.
    `.split-screener-layout` dipaksa satu kolom karena tabel screener sudah
    pindah ke tab SCREENER, sehingga AI Command Center memakai **lebar penuh**
    (terukur 100%) dan tidak ada kolom kosong di sampingnya; tingginya menjadi
    `min(72vh, 720px)` dan judul panel dibuat sticky.
  * Tombol **ANALITIK dipindah dari command bar ke floating pill** (sebelah
    "Ganti Emiten") karena panel klasik adalah interaksi sekuensial, bukan
    utilitas bar; pintasan `A` dipertahankan.
  * Tombol **▦ ARCH** disuntikkan ke sidebar layout classic (`registry.js`)
    supaya design baru dapat ditemukan tanpa menghafal URL — launcher
    (`run_fios.command`) dan `FIOS.app` selalu membuka URL tanpa parameter.
  * `PulseLayout.switchTo()` **menghapus** parameter `?layout=` dari URL sebelum
    reload. Tanpa ini, URL ber-`?layout=` selalu menang atas pilihan tersimpan
    sehingga tombol ganti layout tampak "tidak berpengaruh sama sekali".
  * Layout arch **tidak membuat node teknis baru**. Node produksi yang sudah hidup
    (`#chart-container` + `.chart-container-wrapper`, `#chart-controls`, modal
    palette, toast, drawer, tabel screener) **dipindahkan** ke grid 3-zona oleh
    `js/arch/adapter.js` ("Relocation Adapter"). `chart.js`, `chart-mode.js`,
    `commands.js`, `settings.js`, `broker.js`, dan `screener.js` **tidak diubah
    satu baris pun** dan tetap menemukan elemennya.
  * Modul arch hanya **mengonsumsi**: `getOrchestratorData()` (promise ter-cache),
    `toggleIndicator()`/`activeIndicators`, `setChartMode()`,
    `setIndicatorSource()`, `applyPlanOverlay()`/`clearPlanOverlay()`,
    `resolveHudTone()`, `detectOBVDivergence()`/`detectVPDivergence()`,
    `selectQuickStock()`, `toggleCommandPalette()`.
  * Seluruh perhitungan indikator tetap di `chart.js`/`chart-mode.js`. Satu-satunya
    matematika baru adalah **`js/arch/position-size.js`** (alokasi lot) — murni,
    satu tempat, aritmetika integer Rupiah, dan mengembalikan `null` untuk indeks.
  * Palet baru masuk sebagai **profil tema ke-4 `slate`** di `css/themes-slate.css`
    (bukan tema di luar sistem). Toggle tema existing (neon/yellow/earthy/slate)
    tetap berlaku penuh; `theme.js` hanya menambah satu entri `THEME_CYCLE` dan
    `chart.js` satu entri palet.
  * `css/arch/tokens.css` hanya **alias** token tema → tidak ada sistem warna kedua.
  * Script luar yang dipaste (Tailwind CDN + dataset `STOCKS` sintetis + renderer SVG
    mandiri + generator ticker hash) **tidak dipakai**: data wajib dari orchestrator,
    dan indikator tidak boleh dihitung dua kali.
* **Rasionalisasi**:
  * Relokasi node lebih aman daripada render ulang: tidak ada risiko divergensi
    perilaku pada 12 modul produksi, dan `ResizeObserver` di `chart.js` otomatis
    menyesuaikan chart saat panel rail/dock dibuka-tutup.
  * **Verifikasi runtime menemukan 3 hal yang tidak terlihat dari pemeriksaan
    statis**, semuanya diperbaiki: (1) bar membungkus jadi 96px → kini satu baris
    49px; (2) label ticker quick-pill basi karena hanya disinkronkan sekali saat
    `load` → kini mengikuti `#symbol-display` via MutationObserver; (3) HUD
    indikator kosong karena build LightweightCharts **tidak punya
    `series.data()`** → chart.js mengekspos `window.FIOS_INDICATOR_SNAPSHOT`
    (read-only, berisi EMA21/EMA50/RSI yang sudah dihitung di
    `renderIndicators()`) sehingga klien **tidak menghitung ulang indikator**.
    Chart grid indikator juga butuh `<div>` baris produksi diberi
    `display: contents`, kalau tidak seluruh baris dianggap satu sel grid.
  * Semua aturan `@media` arch dikumpulkan di `css/arch/responsive.css` agar
    setiap modul CSS tetap < 300 baris.
  * Menyalin dataset pasar dari mockup akan melanggar §0 (Kejujuran Data) dan
    doktrin *Calculate Once, Consume Everywhere*.
  * Menaruh palet baru sebagai profil tema menjaga satu kontrak token, sehingga
    `styles.css` (3.511 baris) dan seluruh komponen produksi tetap kompatibel.
  * Layout arch diletakkan sebagai file terpisah (`css/arch/*`, `js/arch/*`) agar
    tidak menambah panjang `index.html`/`styles.css` yang sudah jumbo
    (`.clinerules` — Refactor Before Expanding).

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

---

## 6. Kalibrasi Geometri Eksekusi dari Fee, Bukan dari Target Ideal

* **Keputusan**: Menaikkan `MIN_RR` global dari 1.1 ke **2.0**, menambahkan gaya
  **`swing`** (TP 8% / SL 4% / tahan 5–10 hari) sebagai gaya rekomendasi utama, dan
  menurunkan gate SMC dari veto keras menjadi **soft scoring** (bonus +12 / penalti −8).
* **Rasionalisasi**:
  * Pengukuran tanpa look-ahead (`docs/edge_calibration.md`): pada 15m, **tidak ada**
    konfigurasi TP/SL yang net-positif setelah fee roundtrip 0.4% — gross terbaik
    hanya +0.13%. Target kecil intraday secara matematis kalah oleh biaya transaksi.
  * Pada TF harian, hanya momentum kuat + target asimetris + horizon 5–10 hari yang
    positif (net +0.51%/trade, n=418). Karena itu gaya `swing` menjadi default yang
    disarankan, dan `MIN_RR` 2.0 menutup semua konfigurasi yang terbukti rugi.
  * Gate SMC terukur lolos hanya **0.3%** (2/684 titik waktu). Menjadikannya veto
    keras akan mengosongkan funnel setiap hari — kegagalan UX yang tidak menghasilkan
    trade lebih baik. Sebagai *soft score*, ia tetap memisahkan kualitas
    (`smc_pass` 38.2% vs `other` 35.3% vs `extended` 20.0%) tanpa memblokir output.
  * Klaim lama "TP +2%/SL −1% → hit ~70%" dicabut: berasal dari evaluasi same-day atas
    sinyal yang dicatat **setelah** jam bursa tutup (look-ahead). Ini alasan geometri
    lama tampak "bagus" di backtest namun 0% di kenyataan.


---

## 7. Respons LLM Tidak Boleh Menjadi Disclaimer-Only
* **Konteks**: `/overview` kadang sukses (HTTP 200, SSE `[DONE]`) tetapi yang tampil hanya catatan batas token. Model aktif `hy4-flash` dengan `max_tokens=4096` berulang kali `finish_reason=length`, sementara prompt hanya meminta 20 baris/700 karakter. `sanitize_ai_output()` yang membuang seluruh CJK juga dapat mengosongkan konten sebelum disclaimer ditempelkan.
* **Keputusan**: Disclaimer tidak pernah ditempelkan ke konten utama. `response_guard.py` menjadi satu-satunya tempat deteksi/pembersihan; `AIClient.chat()` menyimpan `last_response_meta`; server memblokir respons kosong/disclaimer-only; UI tidak menampilkan tombol Copy untuk respons gagal. Untuk `/overview`, fallback deterministik merangkai data grounding yang sudah dikirim ke LLM menjadi Morning Brew ringkas, sehingga perintah tetap berguna walau model gagal.
* **Rasionalisasi**: Kegagalan harus terlihat sebagai error yang jelas, bukan sebagai "analisis" pendek yang menyesatkan.

## 8. Decision Gate Strip Menggantikan Kartu Skenario Besar
* **Konteks**: Kartu *Trading Thesis & Skenario Taktis* mengulang TP/SL/confidence yang sudah ada di chart HUD, decision dock, dan telemetri.
* **Keputusan**: Kartu 2-accordion dihapus. `decision_gate` dihitung sekali di orchestrator lalu dirender sebagai strip 2 baris: status gate, yang kurang, pemicu, veto, provenance, dan alasan opsional.
* **Rasionalisasi**: Chart tetap satu-satunya sumber level harga; UI chat hanya menambahkan dasar keputusan yang belum tersedia secara visual, tanpa token LLM, fetch, atau kalkulasi ulang.


---

## 9. Guardrail Kalman Multi-Timeframe & Entry Konfluensi (P1)
* **Keputusan**:
  * Guardrail struktur `MA21 <= MA50` (commit `3bc00cb`) dipertahankan digantikan posisi harga terhadap garis Kalman, lalu **diperluas ke multi-timeframe**.
  * Keputusan diambil pada **TF operasional** sesuai gaya: `intraday`/`btst`/`scalp` → 15m, `swing` → 4H, `position` → 1D. Fase harian yang bearish **bukan veto** untuk plan 15m/4H; ia hanya penalti konteks, batas TP, dan pengurang sizing.
  * Veto keras hanya bila tren **TF operasional** `BEAR` (Kalman velocity ternormalisasi + posisi terhadap fair value + BOS). Reclaim Kalman di TF harian tidak boleh mencabut veto TF operasional.
  * 4H dibentuk dari 16 bar 15m yang sudah di-fetch (nol I/O tambahan). Tombol `4H` di chart juga diubah dari data `1h` menjadi agregasi 4 bar `1h` yang sesungguhnya.
  * Panel MULTI-TF memakai 4 timeframe tetap: `5m`, `15m`, `4h`, `1wk`. `1wk` adalah **candle mingguan (W1)** dari interval `1wk`/agregasi kalender harian, bukan lookback 7 hari — dipilih sebagai konteks tertinggi karena sekarang TF kecil tersedia. Ini hanya konteks UI: `TF_ORDER` dan keputusan operasional (**15m/4H/1D**) tidak diubah.
  * Entry tidak lagi jatuh ke `last price` saat dekat support. Dipilih **cluster konfluensi** minimal 2 keluarga (swing low / Kalman / OB+FVG / Fibonacci / level dinamis), minimal 3 untuk swing. Batas atas 4% stretch atau churning memaksa order `limit` + status `MENUNGGU RETEST`.
* **Rasionalisasi**:
  * Kasus nyata: emiten di bawah MA21 harian tetapi 15m/4H sudah HH–HL + BOS naik. Itu bukan "counter-trend" — tren pada horizon eksekusi memang bullish. Menghukumannya dengan veto harian = salah timeframe, bukan manajemen risiko.
  * Kalman zero-lag lebih awal membaca ekuilibrium baru dan tidak punya lag crossover MA, selaras dengan guardrail yang sudah dipakai `dow/rules.py`.
  * Preseden poin 6 tetap berlaku: veto keras yang terlalu sering mengosongkan funnel. Struktur dipakai untuk **memilih level dan kualitas**, bukan memblokir seluruh output.
  * Riset `docs/edge_calibration.md` tetap dihormati: label `net_edge` negatif untuk intraday dipertahankan; fitur ini memperbaiki geometri entry, bukan mengklaim edge baru.
* **Menunggu kalibrasi**: ambang `TF_EPS_PCT` (0,02%/0,06%/0,12% per bar) dan minimum keluarga konfluensi perlu diukur ulang dari `data/signals/journal.jsonl` per gaya & regime sebelum dijadikan default final.


---

## 10. Telemetri Always-On, Chip Kalman & Visualisasi MULTI-TF
* **Keputusan**:
  * Telemetri 6 kolom (`OBV · VPD · Fase Dow · Asing · Smart Money · Provenance`)
    **selalu ditampilkan**. Jalur OFF (`flowEnabled`, `setFlowEnabled()`, teks
    "Flow dinonaktifkan", kelas `flow-off`) dihapus. Markup, label, warna, grid
    3×2 / 2 kolom pada breakpoint, posisi di bawah chart, dan sumber
    `getOrchestratorData()` **tidak diubah satu pun**.
  * Chip `Flow` di grid 4×2 digantikan chip `KALMAN` (default ON) yang
    menampilkan/menyembunyikan **garis fair value Kalman** di chart harga.
    Garis koridor upper/lower tetap menjadi milik chip `LEVELS` — dua konsep
    ini sengaja dipisah: garis mengikuti waktu vs price line horizontal.
  * Deret Kalman dihitung **sekali** di backend memakai `KalmanFilter1D` yang
    sama dengan orchestrator (q `1e-3`, r `0.01`), dikirim sebagai
    `/api/history.kalman`, lalu dikonsumsi read-only oleh chart utama dan
    keempat panel MULTI-TF. Payload cache lama disembuhkan otomatis tanpa
    fetch tambahan. Tidak ada implementasi Kalman kedua di frontend.
  * MULTI-TF kini menggambar 2 polyline (harga + Kalman) dengan indeks
    downsample yang sama. Segmen harga hijau saat close ≥ Kalman dan merah
    saat close < Kalman; badge `BULLISH` (di atas + slope naik), `BEARISH`
    (di bawah + slope turun), sisanya `NETRAL`. Skala waktu 3 titik
    (awal/tengah/akhir) memakai Asia/Jakarta untuk intraday dan `dd MMM yy`
    untuk candle mingguan.
* **Rasionalisasi**:
  * Telemetri adalah konteks alur dana, bukan efek samping toggle indikator.
    Mematikannya justru menghilangkan provenance saat data broker EOD absen —
    kondisi yang paling membutuhkan kejujuran data.
  * Garis Kalman memberi arti visual pada guardrail `kalman_release` yang sudah
    dipakai engine: pengguna bisa melihat langsung kapan harga reclaim /
    kehilangan ekuilibrium, tanpa menyentuh LEVELS.
  * Satu deret kanonik mencegah chart, MULTI-TF, dan decision gate menampilkan
    nilai ekuilibrium yang berbeda (doktrin `AGENTS.md §7`).
* **Dampak**: chip produksi tetap 7 + LEVELS = 4×2; tes layout dan kontrak
  `/api/history` diperbarui, dokumen desain diselaraskan.


---

## 11. Penyesuaian Retakan Chart & Command Bar
* **Keputusan**:
  * Warna EMA21 dan EMA50 ditukar: EMA21 `#38bdf8` (cyan), EMA50 `#f0883e`
    (oranye), token `--ind-ema` mengikuti EMA21.
  * Saat chip `LEVELS` nonaktif, HUD rencana menyusut menjadi strip ringkas:
    ledger level disembunyikan, verdict/confidence dipadatkan, dan metrik
    `R:R · MTF · Kal` tetap tampil dalam satu baris. Ini mengembalikan ruang
    analisa chart tanpa menghilangkan konteks.
  * Tombol `CARI EMITEN` di command bar digantikan tombol `SCREENER` (hotkey
    `s`); tab SCREENER di rail bawah dihapus. Saat ditekan, **isi panel kanan**
    (`#arch-dock`) bergantian antara panel decision (default) dan preset +
    hasil screener — chart di `#arch-view-terminal` tetap tampil bersebelahan
    dan lebar dock tidak diubah (315px / 280px). Klik kedua, tombol DECISION,
    atau hotkey `P` mengembalikan panel decision. Pencarian emiten tetap lewat
    `/` dan quick-pill.
* **Rasionalisasi**: HUD penuh dengan pesan "Level disembunyikan" memakan area
  chart justru saat pengguna tidak ingin melihat level. Screener tidak perlu
  halaman baru — kartu produksinya cukup dipindah ke slot dock yang sama,
  dengan tabel dipadatkan ke 4 kolom esensial (Ticker/Price/Chg%/Action) agar
  chart utama tetap jelas dan lebar dock tidak bertambah.
* **Dampak**: zero-scroll dan grid 4×2 tidak berubah; runtime test diperluas
  untuk tab bawah 2 tombol, dock 2 slot, chart tetap aktif, screener
  bersebelahan tanpa overlap, dan HUD ringkas.


---

## 12. Regime BEAR di Bawah Kalman = WARNING, Bukan Veto Keras

* **Konteks**: Keputusan §9 menetapkan veto keras begitu tren **TF operasional**
  `BEAR` (harga di bawah garis Kalman + velocity negatif + BOS turun). Di
  praktik hasilnya terlalu agresif: satu kondisi regime langsung mengunci
  seluruh hasil analisa. Contoh nyata pada emiten `DEWI` (TF 4H): strip
  menampilkan `DEWI · VETO · 2/3`, padahal gate struktur, flow, dan provenance
  sebenarnya terpenuhi/sedang dinilai dan `Reclaim MA21 Post-Wick Sweep` serta
  peringatan serapan whale tetap informatif. Semua pembacaan lanjutan menjadi
  tidak terpakai hanya karena posisi harga di bawah Kalman.
* **Keputusan**:
  * Regime `BEAR` pada TF operasional **tidak lagi menjadi veto keras**. Status
    gate naik menjadi **`WARNING`** dengan label eksplisit
    `WARNING: BEAR REGIME`, dan seluruh analisa lain (struktur, flow,
    provenance, trigger/`entry_note`, `reasons`) tetap dijalankan serta
    ditampilkan.
  * Veto keras kini **hanya** dari penyebab struktural/distribusi: normalisasi
    `confluence_veto == "AVOID"` dan kata aksi `AVOID / EXIT / CASH / CUT LOSS /
    SELL / STOP` (`_has_veto`). Peak-rejection (`RSI ≥ 72` + dump/distribusi/
    climax) dan distribusi whale / net-sell ekstrem tetap mem-veto.
  * Reclaim Kalman (`kalman_release`) mencabut veto struktural lama tanpa syarat
    regime — sebelumnya diblokir bila TF operasional `BEAR`.
  * Kontrak data diperluas, bukan dipatahkan: `decision` MTF mengirim
    `bear_regime` (baru) dan tetap mengirim `hard_veto` dengan nilai identik
    sebagai alias kompatibilitas. `decision_gate` mengirim `bear_regime` dan
    `regime_warning`; `status` mengenal nilai baru `WARNING`.
  * UI: `#dg-regime` di strip menampilkan `WARNING: BEAR REGIME` (amber), kelas
    `is-warning` mewarnai badge status, CSS `#dg-regime:empty` disembunyikan
    agar baris meta tidak menyisakan ruang kosong.
  * Funnel/screener tidak lagi menggugurkan kandidat hanya karena `BEAR`
    (sebelumnya `summary["veto"]` True membuat kandidat hilang dari daftar).
    Funnel tetap menghormati veto struktural, `MARKDOWN`/`DISTRIBUTION`,
    `AVOID`/`HIGH_RISK`, distribuksi whale, dan net-sell ekstrem.
* **Rasionalisasi**:
  * Preseden §9 dan poin 6 tetap berlaku dan kini ditegaskan: **veto keras yang
    terlalu sering mengosongkan funnel merusak nilai alat**. Regime adalah
    konteks ukuran posisi (sizing) dan tingkat kehati-hatian, bukan tombol mati
    seluruh analisa.
  * Pengguna tetap mendapat informasi penuh: bahaya regime tidak disembunyikan,
    ia dipromosikan menjadi label `WARNING` yang terlihat, bukan menghapus
    temuan `Reclaim MA21`, serapan whale, dan rencana entry.
  * Tidak ada perhitungan baru maupun duplikasi I/O — perubahan murni di lapisan
    konsumsi state sesuai doktrin §7 (`Calculate Once, Consume Everywhere`).
* **Dampak**: `apply_kalman_veto_release()` tidak lagi menerima pengecualian
  regime; 3 unit test diperbarui (`test_mtf.py`) untuk kontrak `WARNING`, dan
  `test_decision_gate.py` + `test_kalman_structure_guardrail.py` tetap hijau.
  Veto struktural (distribusi, peak-rejection, `AVOID`) **tidak dilonggarkan** —
  hanya regime Kalman yang berubah dari blokir menjadi peringatan.

* **Koreksi 2026-11-30 - RSI tinggi = INFO, bukan `CLIMAX RISK`**: cabang
  `MARKUP` di `orchestrator.py` tidak lagi mengubah fase menjadi
  `DISTRIBUTION (CLIMAX RISK)` hanya karena `RSI(14) > 72` atau stretch Kalman
  > 4,5%. Ambang & teks peringatan dikalkulasi sekali di
  `analysis/rsi_warning.py`, diteruskan sebagai `rsi_high_warning` ke decision
  gate / summary / funnel, dan tampil sebagai badge INFO di kartu Quick Access.
  Penalti skor RSI di `ScreenerFunnel.grade()` dihapus; `is_extended_peak`
  tetap mem-veto hanya bila ada bukti heavy dump / distribusi / climax nyata.

---

## 13. Volume sebagai Konfirmasi (Soft Modifier), Bukan Veto

* **Konteks**: `TechnicalAnalyzer` sudah menghitung `volume_ratio`,
  `volume_spike`, `obv_trend`, `cmf_20`, dan `mfi_14`, tetapi sintesis Master
  Verdict di `orchestrator.py` **tidak pernah** memakainya. Akibatnya fase
  `MARKUP` dapat keluar sebagai `STRONG BUY / RIDE` walau `volume_ratio` 0.6x
  dan OBV menandai `Bearish Divergence (Volume Drop)` — kenaikan harga tanpa
  partisipasi pasar lolos tanpa catatan. Volume hanya masuk secara tidak
  langsung lewat `flow_index += cmf_20 * 25`, yang menggeser angka confidence
  tanpa menyatakan status konfirmasi.
* **Keputusan**:
  * Ditambahkan `evaluate_volume_confirmation(technical, phase, action)` dan
    `apply_volume_confidence(confidence, result)` di `orchestrator.py`, serta
    field payload baru `verdict.volume_confirmation`
    (`state`, `label`, `volume_ratio`, `volume_spike`, `obv_trend`,
    `cmf_signal`, `confidence_delta`, `is_applicable`, `note`).
  * **Volume tidak pernah mem-veto.** Modul ini murni menggeser `confidence`
    dan menambah catatan naratif; `action` hanya diubah oleh
    `apply_kalman_veto_release()` dan blok resolusi fase. Regresi ini dijaga
    unit test (`test_action_tidak_pernah_diubah_oleh_modifier_volume`).
  * Ambang & delta: `>= 1.3x` + OBV sehat → `CONFIRMED` (`+5`; `+8` bila
    `>= 2.0x`), `0.8x–1.3x` → `NETRAL` (`0`), `< 0.8x` atau OBV melemah pada
    volume `< 1.3x` → `UNCONFIRMED` (`-5`; `-10` bila keduanya). Total
    confidence di-clamp `40..95` agar penalti volume tidak menjatuhkan keyakinan
    ke level `AVOID` secara artifisial.
  * `volume_ratio >= 1.3x` dengan OBV divergen = **sinyal campuran** →
    `NETRAL`. Volume tinggi membuktikan partisipasi ada; distribusi berbasis
    volume sudah ditangani gate struktural (`confluence_veto`, `is_heavy_dump`).
    Menghukum di sini akan menduplikasi penalti yang sama.
* **Guardrail**:
  * Hanya fase `MARKUP` / `ACCUMULATION` yang dinilai. `MARKDOWN` /
    `DISTRIBUTION` sudah dipenalti `flow_index` (92/75) — tidak dihukum dua kali.
  * Aksi `AVOID / EXIT / CASH / SELL / STOP` tidak dinilai volume, menjaga
    konsistensi narasi exit.
  * Pullback sehat ber-volume kering (`is_healthy_pullback` + `< 0.8x`)
    dikecualikan: pada konteks itu volume kering justru konfirmasi suplai habis
    (aturan yang sama dipakai `dow/rules.py`). Tanpa pengecualian ini, logika
    "volume kering itu sehat saat pullback" akan saling bertabrakan.
  * Data volume tidak tersedia (`None`) → `NETRAL`, engine tidak menghukum
    ketiadaan data (kejujuran data §0).
* **Rasionalisasi**:
  * Menjaga doktrin §7: tidak ada fetch atau hitung ulang indikator — modul
    hanya mengonsumsi `TechnicalIndicators` yang sudah dihitung sekali di
    orchestrator.
  * Searah dengan §12: **veto keras yang terlalu sering mengosongkan hasil
    merusak nilai alat**. Volume adalah konteks keyakinan, bukan tombol mati.
  * Mengangkat temuan yang sebelumnya menganggur: teks `orchestrator.py`
    ("Volume kering terkonfirmasi; bersiap entry saat terjadi letupan volume
    breakout") kini benar-benar tercermin di angka dan catatan verdict.
* **Dampak**: `tests/test_core/test_volume_confirmation.py` (10 test baru).
  Seluruh 147 test repo hijau. Payload diperluas tanpa breaking change —
  konsumen lama yang hanya membaca `verdict.confidence`/`action` tetap aman,
  sedangkan UI dapat menampilkan `volume_confirmation.label` sebagai konteks.
* **Permukaan UI (append)**:
  * `build_decision_gate()` meneruskan `volume_confirmation` apa adanya ke
    kontrak gate (pass-through, bukan gate baru). Saat `state == UNCONFIRMED`,
    satu kalimat alasan ditambahkan di awal `reasons` berisi label + catatan
    apa adanya — sengaja **tidak** memakai `_compact()` karena helper itu
    membuang angka sebagai level harga dan akan merusak rasio (`0.41x` → `41x`).
  * Decision Gate Strip mendapat elemen `#dg-volconf`: `VOL OK +8` (hijau) /
    `VOL BELUM -10` (amber), disembunyikan saat `NETRAL`/kosong (pola sama
    dengan `#dg-regime`). Tooltip memuat label + catatan lengkap.
  * Dock RENCANA EKSEKUSI (`js/arch/decision.js`) menambahkan `label` ke baris
    catatan yang sudah ada, tanpa elemen DOM baru.
  * Dijaga oleh 4 test tambahan di `test_decision_gate.py`, termasuk regresi
    eksplisit bahwa `status`, `veto`, `passed`, dan `total` **identik** dengan
    baseline saat volume `UNCONFIRMED`.
  * **Screener Matrix (permukaan yang terlihat saat tab SCREENER aktif)**:
    `build_decision_gate()` tidak membantu di sini karena panel DECISION
    disembunyikan saat mode screener, dan `/api/screener/matrix` punya jalur
    data sendiri. Maka helper `_volume_fields_for_row()` ditambahkan di
    `server.py` dengan prioritas sumber: `verdict.volume_confirmation` dari
    orchestrator (bila tersedia) → fallback `rel_vol` TradingView scanner
    dengan ambang identik. Helper ini **read-only** terhadap payload analisa
    dan tidak mengubah `action`/`phase`/`notch`/`cr3`. Badge di kolom ACTION
    hanya muncul untuk `CONFIRMED`/`UNCONFIRMED`; `NETRAL` sengaja kosong agar
    tabel tetap bersih.
  * Dijaga oleh 12 test tambahan di `tests/test_web/test_screener_volume.py`
    (ambang batas, fallback tanpa data, prioritas orchestrator, payload rusak,
    dan jaminan tidak ada mutasi payload).

---

## 14. Verdict Screener — Panel BUY/WAIT/AVOID di Bawah Matrix

* **Konteks**: Mockup yang diminta pengguna menampilkan daftar emiten dengan
  search, chip filter BUY/WAIT/AVOID, dan badge confidence %. Tiga percobaan
  sebelumnya hanya menambal indikator ke panel lama: chip ditaruh di Decision
  Gate Strip yang tersembunyi saat mode SCREENER aktif, lalu badge volume
  ditaruh di Screener Matrix — keduanya **bukan** panel verdict yang diminta.
* **Keputusan**:
  * Panel baru `#arch-verdict-screener` dimount di bawah `#screener-matrix-card`
    pada dock yang sama (ruang kosong yang sudah ada, `overflow-y:auto`).
    Tidak ada menu/sidebar/tab baru.
  * Endpoint baru `GET /api/screener/verdicts` memakai orchestrator yang sama
    dengan `/api/v2/ticker-orchestrate`. Universe = 35 ticker unik dari
    `UNIVERSE_PRESETS` + IHSG.
  * Mapping ke tiga kelompok (lihat `classify_verdict()`):
    `AVOID|EXIT|CASH|SELL|STOP` → AVOID; `TAKE PROFIT|REDUCE|TRIM` → WAIT;
    `STRONG BUY|RIDE THE TREND|MARKUP` → BUY; `ACCUMULATE|BUY ON WEAKNESS`
    → BUY bila confidence ≥ 70, else WAIT; sisanya WAIT. Urutan ini sengaja
    menempatkan guardrail risiko lebih dulu.
  * Confidence = `verdict.confidence` langsung dari engine (termasuk soft
    modifier volume). IHSG tidak diberi persentase karangan: `confidence=None`,
    label `INDEKS`.
  * Performa: prewarm background `asyncio` konkurensi 3 + cache TTL 180s
    stale-while-revalidate. Endpoint tidak pernah menunggu orchestrator; UI
    menampilkan progress `ready/total` dan poll 3s. Hasil juga mengisi
    `_orchestrated_cache` — efek samping positif: ACTION di Screener Matrix
    lama ikut terisi setelah panel ini dijalankan.
  * Klik baris membuka analisa penuh emiten (`loadStockData`) dan kembali ke
    panel DECISION; `↑/↓`, `Enter`, `Esc` mengikuti pola hotkey arch.
* **Rasionalisasi**:
  * Engine tidak diubah — ini murni lapisan agregasi + konsumsi (doktrin §7
    `Calculate Once, Consume Everywhere`).
  * Tidak ada angka hardcoded; mockup hanya ditiru dari sikan visualnya.
  * Prewarm background mencegah "screener cepat" berubah menjadi 35× request
    serial yang memblokir UI.
* **Dampak**: `tests/test_core/test_verdict_screener.py` (15 test). Seluruh
  178 test repo hijau. Live 8402: 35 emiten, distribusi nyata BUY/WAIT/AVOID
  terbentuk (mis. BBCA BUY 69, BMRI WAIT 53, ADRO AVOID 92, IHSG WAIT 64).






---

## 15. Baseline Audit Engine & Registry Kontrak (Run 0)

* **Konteks**: Audit menyeluruh engine (sapta/, analysis/, data/, screener*,
  orchestrator, decision_gate, signal_journal) menemukan 7 temuan P0 dan 10
  klaster P1, dengan bukti empiris data/signals/journal.jsonl: 187 sinyal,
  170 ber-Grade A, 24 settled = 24 loss / 0 win. Rincian: docs/AUDIT_2026-11.md.
* **Keputusan**:
  * Seluruh temuan didaftarkan sebagai registry kontrak pada
    tests/test_core/test_baseline_contracts.py dengan marker xfail(strict=False).
    Setiap Run berikutnya membalik marker menjadi PASS (XPASS via pytest -rX)
    sehingga progres perbaikan terukur per kontrak, bukan per klaim.
  * Dokumen audit dipusatkan di docs/AUDIT_2026-11.md (Calculate Once untuk
    pengetahuan), tidak tersebar di CHANGELOG.
  * Implementasi mengikuti .clinerules terbaru: satu aplikasi
    pulse.web.server :8402, file < 300 baris, Decimal untuk harga/lot/fee,
    pulse.cli tidak disentuh, tanpa dependensi baru.
* **Koreksi atas section 12**: keputusan section 12 (BEAR = WARNING, bukan veto
  keras) dipertahankan. Yang diperbaiki adalah pelanggarannya: kalman_release
  (price >= FV * 0.995) saat ini ikut mencabut veto distribusi/markdown/
  peak-rejection melalui apply_kalman_veto_release() dan decision_gate, padahal
  section 12 menegaskan veto struktural tidak dilonggarkan. kalman_release
  hanya boleh mencabut veto regime.
* **Dampak**: tidak ada perubahan perilaku pada Run 0; suite tetap hijau dengan
  xfail terdaftar sebagai bukti kontrak yang belum dipenuhi.

---

## 16. Smart Money `.JK`, Kontrak `null`, & Ketahanan Orchestrator

* **Konteks**: Audit 30 Nov 2026 membuktikan token Stockbit valid (≈16 jam),
  tetapi telemetri `SMART MONEY`/`ASING` menampilkan `Net Buy Rp 0.0M`.
  Penyebabnya bukan token, melainkan ticker `BBTN.JK` yang diteruskan ke
  `/marketdetectors/BBTN.JK` (kosong) → `bm_res = None` → `TECHNICAL_ONLY`.
  CC nyata sebagai top buyer +Rp 6,26B tersimpan di cache EOD 27 Nov.
  Bukti lengkap: `docs/AUDIT_2026-11-30-smart-money.md`.
* **Keputusan**:
  * Normalisasi ticker broker dipusatkan di `normalize_broker_ticker()` dan
    `BandarmologyEngine.analyze()` (Calculate Once); `BBTN` dan `BBTN.JK`
    memakai satu entry cache yang sama.
  * `401/403/429/5xx` pada tanggal berjalan tidak membuang 10 hari EOD dari
    disk cache; jaringan dihentikan, cache tetap dikonsumsi.
  * `dow` payload baru: `smart_money_net` tetap agregat big fund asing
    (kontrak `decision_gate`), ditambah `local_inst_net`,
    `institutional_net` (asing + lokal, agar CC terlihat), dan `latest_eod`.
    Saat `TECHNICAL_ONLY`, semua flow dikirim `null` (bukan `0.0`) supaya UI
    merender `—`, bukan angka karangan.
  * Frontend membuang suffix `.JK` sebelum orchestrate dan menghapus entri
    cache yang gagal; server mengirim payload terakhir berflag `stale`
    bila hitungan baru gagal. `?refresh=true` tetap menampilkan error asli.
* **Rasionalisasi**: `0.0` disamarkan sebagai "net buy nol" melanggar prinsip
  kejujuran data (DECISIONS.md §10). Memperluas metric `smart_money_net`
  akan mengubah `decision_gate`, `verdict`, dan `flow_index`; agregat baru
  dipisahkan agar efeknya terbatas pada kartu telemetri.
* **Dampak**: `?ticker=BBTN.JK` kini harus menghasilkan `data_availability: FULL`,
  `institutional_net > 0`, dan `latest_eod` bertanggal 27 Nov. `pulse.cli`
  tidak diubah.
