# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- **Satu port default untuk FIOS (8402).** LaunchAgent (`fios_agent_run.sh`)
  memakai 8402, tetapi FIOS.app, `run_fios.command`, `start_fios.command` dan
  fallback `pulse/web/server.py` masih 8318. Akibatnya dua server berjalan
  bersamaan dan browser yang dibuka otomatis ke 8402 bisa menampilkan 404
  dari instance lama. Semua launcher dan installer kini memakai 8402, dan
  health-check memakai `/api/settings` agar halaman statis 404 terdeteksi.
- **Halaman 8402 sering gagal memuat aset (`ERR_CONNECTION_RESET`) dan tombol
  Sumopod macet di "⏳ Detecting...".** Penyebab: `DualStackServer` memakai
  `request_queue_size` default `socketserver` = **5**, sedangkan halaman arch
  memuat ±40 aset paralel. Backlog 5 membuat koneksi berlebih di-reset: pada
  uji Chromium, 6 dari 30 aset gagal; setelah dinaikkan ke 128 (batas
  `somaxconn` macOS), 0 dari 30. Selain itu `fetchSumopodModels` kini memakai
  timeout klien 15 detik (`AbortController`) sehingga tombol selalu pulih lewat
  blok `finally`. Cache-busting `settings.js` → `?v=20261120_sumopod_timeout_v1`.
- **Panel verdict menggantung saat prewarm.** `VerdictScreener` sebelumnya
  membuat event loop kedua (`asyncio.run`) sementara orchestrator berjalan di
  loop bersama `run_async`. Sekarang seluruh batch dijalankan sebagai satu
  coroutine di loop bersama, dengan konkurensi dibatasi semaphore.

### Added
- **Panel baru "VERDICT SCREENER" di bawah Screener Matrix** (mockup: search +
  chip SEMUA/BUY/WAIT/AVOID + badge verdict dengan confidence %). Endpoint
  `GET /api/screener/verdicts` mengagregat **35 emiten** dari `UNIVERSE_PRESETS`
  + IHSG memakai `PulseCoreOrchestrator`—bukan engine baru dan bukan angka
  karangan. Mapping: `AVOID/EXIT/CASH` → AVOID, `TAKE PROFIT/REDUCE` → WAIT,
  `STRONG BUY/RIDE` → BUY, `ACCUMULATE` → BUY bila confidence ≥70 else WAIT.
  Baris IHSG ditandai `INDEKS` tanpa persentase palsu. Prewarm background
  konkurensi 3 + cache TTL 180s (stale-while-revalidate): endpoint selalu instan,
  UI polling 3s sampai baris terisi, dan hasilnya ditulis ke `_orchestrated_cache`
  sehingga klik emiten di panel langsung membuka analisa penuh.
  `js/arch/verdict-screener.js` + `css/arch/verdict-screener.css` merender panel
  di ruang kosong dock yang sudah ada — tanpa menu/sidebar baru. Cache-busting
  `?v=20261120_verdict_v1`. Lihat `DECISIONS.md` §14.
- **Indikator konfirmasi volume langsung di Screener Matrix (panel yang terlihat
  saat tab SCREENER aktif).** Sebelumnya chip `volume_confirmation` hanya tampil
  di Decision Gate Strip — panel itu **disembunyikan** saat mode screener
  (`shell.css:204-207`), dan `/api/screener/matrix` tidak lewat orchestrator
  sehingga tidak punya field tersebut. Kini server.py menambahkan helper
  `_volume_fields_for_row()` (sumber: `verdict.volume_confirmation` dari
  orchestrator, fallback `rel_vol` scanner) dan menyertakan `volume_state`,
  `volume_ratio`, `volume_label`, `volume_delta` di semua preset matrix.
  `js/screener.js` merender badge ringkas `🟢1.31x` / `🟡0.56x` di kolom ACTION
  dengan tooltip label + delta — tanpa kolom baru (dock 345px sudah padat).
  Ambang identik dengan engine (≥1.3x / <0.8x). Tidak ada `action`, `phase`,
  `notch`, `cr3`, atau gate yang diubah. Cache-busting `screener.js` naik ke
  `?v=20261120_volconf_v2`. Lihat `DECISIONS.md` §13.
- **Chip konfirmasi volume di Decision Gate Strip (`#dg-volconf`) + catatan di
  dock RENCANA EKSEKUSI.** Backend `build_decision_gate()` kini meneruskan
  `volume_confirmation` (pass-through dari orchestrator) dan, saat status
  `UNCONFIRMED`, menambahkan satu kalimat alasan berisi rasio volume apa adanya
  (mis. `Partisipasi Belum Terkonfirmasi (0.50x) — …`). Frontend
  (`js/orchestrator.js`) merender chip `VOL OK +8` (hijau) / `VOL BELUM -10`
  (amber) dengan tooltip berisi label & catatan lengkap; `js/arch/decision.js`
  menambahkan `label` ke baris catatan dock. Chip disembunyikan saat `NETRAL`
  agar strip tetap ringkas. **Tidak ada gate, status, atau veto yang berubah** —
  volume tetap soft modifier. Cache-busting aset dinaikkan ke
  `?v=20261120_volconf_v1`. Lihat `DECISIONS.md` §13.
- **Konfirmasi partisipasi volume pada Master Verdict (`verdict.volume_confirmation`).**
  Sebelumnya fase `MARKUP` dapat menghasilkan `STRONG BUY / RIDE` walau
  `volume_ratio` kering dan OBV divergen — volume sudah dihitung di
  `TechnicalAnalyzer` tetapi tidak pernah dipakai saat sintesis verdict.
  Kini `pulse/core/orchestrator.py` menambahkan `evaluate_volume_confirmation()`
  + `apply_volume_confidence()` sebagai **soft modifier**:
  - `CONFIRMED` (`volume_ratio >= 1.3x`, OBV tidak divergen) → confidence `+5`
    (`+8` bila `>= 2.0x`), dibatasi maksimum 95.
  - `NETRAL` (`0.8x – 1.3x`) → tanpa perubahan.
  - `UNCONFIRMED` (`< 0.8x` atau OBV melemah pada volume `< 1.3x`) → confidence
    `-5` s/d `-10`, dengan lantai 40.
  - `volume_ratio >= 1.3x` namun OBV divergen → `NETRAL` (sinyal campuran).
  **`action` tidak pernah diubah** — volume tidak mem-veto keputusan. Guardrail:
  fase `MARKDOWN`/`DISTRIBUTION` tidak dihukum dua kali (sudah dipenalti
  `flow_index`), aksi `AVOID/EXIT/CASH/SELL/STOP` tidak dinilai, dan pullback
  sehat ber-volume kering dikecualikan (volume kering = suplai habis, sejalan
  `dow/rules.py`). Kontrak payload diperluas tanpa breaking change.
  Lihat `DECISIONS.md` §13.

### Changed
- **Regime BEAR di bawah garis Kalman tidak lagi mem-veto seluruh analisa.**
  Decision Gate Strip kini menampilkan status **`WARNING`** dengan label
  `WARNING: BEAR REGIME` alih-alih `VETO`, sehingga gate struktur, flow,
  provenance, `trigger`/`entry_note`, serta `reasons` (mis. `Reclaim MA21
  Post-Wick Sweep`, peringatan serapan whale) tetap dihitung dan ditampilkan.
  Veto keras kini hanya berasal dari penyebab struktural/distribusi
  (`confluence_veto == "AVOID"`, aksi `AVOID`/`EXIT`/`CASH`/`SELL`/`STOP`,
  peak-rejection RSI ≥ 72, distribusi whale, net-sell ekstrem). Kontrak payload
  diperluas tanpa breaking change: MTF `decision` menambah `bear_regime`
  (`hard_veto` tetap dikirim sebagai alias), dan `decision_gate` menambah
  `bear_regime` + `regime_warning` dengan nilai `status` baru `WARNING`.
  Screener/funnel tidak lagi menggugurkan kandidat hanya karena regime BEAR.
  Lihat `DECISIONS.md` §12.

### Added
- **Dock kanan dilebarkan sedikit (`--dock-w` 315px → 345px; 300px di layar
  ≤1180px) dan komposisi hasil screener disesuaikan** agar tidak ada teks yang
  terpotong: kolom Ticker/Price/Chg%/Action dibagi ulang `23/21/16/40%`
  (Action semula 30%), badge ticker & harga dipadatkan, dan pill Action kini
  **membungkus** (`white-space: normal`) alih-alih `text-overflow: ellipsis` —
  label panjang seperti `WHALE ACCUM` tampil utuh. Lebar dock tetap tidak
  berubah saat berganti mode decision ⇄ screener.

- **Tombol `SCREENER` menggantikan `CARI EMITEN` di command bar atas** (hotkey
  `s`); tab SCREENER bawah dihapus. Klik mengganti **isi dock kanan** antara
  panel decision dan preset + hasil screener — chart tetap bersebelahan, dock
  tidak melebar, tabel dipadatkan jadi 4 kolom. Klik lagi / DECISION / `P`
  mengembalikan panel decision. Pencarian emiten tetap lewat `/` & quick-pill.

- **Telemetri 6 kolom selalu menyala.** Jalur OFF (chip Flow → `setFlowEnabled`,
  status "Flow dinonaktifkan") dihapus; markup/CSS panel tidak berubah.
- **Chip Flow digantikan chip `KALMAN`** (default ON). Garis fair value Kalman
  (ungu gelap matte `#8B5CF6`, mudah dibedakan dari candle) digambar di skala
  harga chart, terpisah dari koridor `LEVELS`. Warna yang sama dipakai di panel
  MULTI-TF.
- **BB1 (20, 0.7) lebih ringan**: dua garis abu-putih kini putus-putus, dengan
  zona fill transparan tipis di antara upper/lower (dua area series translusen
  yang bertumpuk karena LightweightCharts 4.0.1 belum punya `topValue`).
- **Deret Kalman kanonik di `/api/history`.** Dihitung sekali oleh
  `KalmanFilter1D` (q `1e-3`, r `0.01`), ikut ter-cache, dan payload lama
  otomatis disembuhkan tanpa fetch tambahan. Dipakai chart utama + MULTI-TF.
- **MULTI-TF lebih informatif**: garis Kalman, segmen harga hijau/merah sesuai
  posisi terhadap Kalman, badge `BULLISH`/`BEARISH`/`NETRAL`, dan skala waktu
  awal/tengah/akhir per panel (Asia/Jakarta untuk intraday).

- **HUD LEVELS OFF jadi strip ringkas** (ledger disembunyikan, `R:R · MTF · Kal`
  tetap terbaca) agar tidak menutup area analisa chart.
- **Warna EMA21/EMA50 ditukar**: EMA21 cyan `#38bdf8`, EMA50 oranye `#f0883e`.

### Fixed
- **Tab MULTI-TF tidak lagi membuat chart utama kena throttle Yahoo.** Sebelumnya
  tab MULTI-TF menembakkan 4 request TF paralel (`Promise.all`) dan tiap TF punya
  rantai fallback sendiri (±10 request Yahoo serentak) — Yahoo membalas SEMUANYA
  dengan frame kosong (throttle per laju request, bukan per ticker), semua sumber
  gagal, dan chart utama menampilkan 503 "Data historis … tidak tersedia
  sementara". Perbaikan tiga lapis: (1) `arch/multitf.js` fetch **berurutan** +
  render panel progresif (skeleton grid dulu); (2) `server.py` menambah
  **throttle upstream global** `_throttle_upstream()` — semua request Yahoo
  diantri dengan jarak 0.45s (env `FIOS_YAHOO_MIN_INTERVAL_S`; reservasi slot di
  dalam lock, tidur di luar lock), berlaku lintas endpoint bukan hanya MULTI-TF;
  (3) backoff retry sumber pertama dinaikkan 0.35s → 1–1.3s karena throttle
  Yahoo biasanya bertahan beberapa detik. Regresi di
  `tests/test_web/test_server_history.py` mematikan throttle lewat fixture
  autouse agar sesi test tetap cepat.

- **Garis harga di panel MULTI-TF tidak putus lagi saat warna berubah.** Segmen
  baru kini dimulai dari titik terakhir segmen sebelumnya; regresi
  `scratch/test_multitf_spark.cjs` memeriksa semua titik downsample tetap punya
  polyline (diuji untuk 24, 53, dan 3725 bar).

- **Marker `⏳ OPEN` tidak lagi bertumpuk.** `buildMarkers()` menggabungkan
  sinyal jurnal identik pada tanggal yang sama menjadi satu marker dengan
  label `⏳ OPEN ×N`, dan `SignalJournal.record()` menolak duplikat entri open
  `(ticker, tanggal, gaya, entry, target, cut_loss)` saat Funnel dijalankan ulang.
- Marker jurnal kini ikut tampil di TF intraday (`1m`–`4H`): tanggal jurnal
  dipetakan ke candle pertama hari itu dalam timezone WIB, bukan ke midnight UTC.
- **Chart 4H tidak lagi gagal dengan "No historical data found" saat Yahoo
  membatasi request.** `/api/history` kini mencoba sumber berurutan
  (`15m → 30m → 1h → 1d` untuk 4H), retry ringan, cache TTL, single-flight per
  `(ticker, TF)`, serta **stale-if-error** dengan label jujur. Status 503
  dipakai hanya bila semua sumber gagal dan cache kosong.
- Race condition & stale ticker di UI chart: `loadStockData` memakai request
  token + `AbortController`, menulis `activeSingleTicker` sebelum fetch, dan
  `retryLoad()` memakai emiten/TF aktif (bukan isi input). Error tidak lagi
  menghilangkan candle terakhir — banner non-blocking menggantikan overlay.

### Added
- **Timeframe scalping di chart**: `1m`, `5m`, `15m`, `1H` ditambahkan di samping
  `4H/1MO/3M/6M/1Y`. `4H` kini diagregasi dari **16 bar 15m** (sama dengan
  engine MTF, `BARS_PER_4H`), bukan 4 bar `1h`. Hotkeys angka `1`–`9` memetakan
  ke sembilan TF tersebut.
- `analysis/mtf.py`: `resample_ohlcv()` generik (bucket 1/4/8/16…), toleran
  bucket parsial, membersihkan duplikat & menjamin waktu menaik;
  `resample_4h()` tetap dipertahankan sebagai wrapper kompatibel.
- `YFinanceFetcher.get_ohlcv_with_retry()`: satu jalur fetch chart dengan
  format ticker dan kolom lowercase yang sama seperti modul lain.
- Regresi baru: 9 test untuk fallback/cache/stale/mapping TF di
  `tests/test_web/test_server_history.py` + 2 test mutu agregasi di `test_mtf.py`.
- Dependensi data dipin ke rentang aman: `yfinance>=1.5,<2`, `pandas>=2.2,<4`.
- **Tab MULTI-TF sekarang 4 timeframe: `5m`, `15m`, `4H`, `1W`.** `1W` adalah
  candle mingguan (W1) dari `interval="1wk"`/`period="1y"` dengan fallback
  agregasi kalender `1d` (libur IDX tidak menggeser pekan), **bukan** lookback
  7 hari. Panel menampilkan badge sumber/degraded/stale, garis close yang
  di-downsample, serta Low/High dari OHLC. Indikator tetap dihitung sekali di
  `chart.js`. Cache sumber `(ticker, interval, period)` membuat `15m` mentah
  dipakai ulang oleh `4H` tanpa fetch Yahoo ganda.
- **Watchlist Arch dapat diedit** (tidak lagi terpaku pada daftar emiten di kode):
  rail punya tombol **＋** (tambah kode IDX 4 huruf, validasi + anti-duplikat,
  maks 24), tombol **×** per baris untuk hapus, dan **↺** untuk kembali ke daftar
  server. Daftar disimpan di `localStorage['fios_arch_watchlist_v1']` sehingga
  bertahan antar sesi; indikator kecil di kepala rail menandai daftar sudah diedit.
  Sebelum diedit, isi rail = preset **`watchlist` milik server** (⭐ Watchlist
  Utama) lewat satu panggilan `/api/screener/matrix`, sehingga ticker + harga
  semuanya berasal dari data server (bukan array hardcode di JS).
  Penyedia harga dipisah ke `js/arch/quotes.js`: tabel screener (nol request) →
  `/api/history?period=5d` berurutan untuk ticker tambahan pengguna.
- **Penghitung waktu berjalan di kepala modal Funnel & Radar Scalper**
  (`js/arch/modal-watch.js`): `⏱ 4s`, berubah amber setelah 90s dan merah setelah
  240s. Alasan: Funnel memang berjalan lama (terukur **22 detik di server** untuk
  gaya Swing) sementara modal hanya menampilkan satu pesan statis, sehingga
  tampak seperti macet.
- **Petunjuk universe di tab SCREENER**: Radar Scalper memakai universe terpilih —
  jika hasilnya 0, ganti ke **⚡ Scalper Momentum (Spike)**.
- **Layout Arch kini DEFAULT + tema Slate otomatis** — membuka `FIOS.app` /
  `http://localhost:8402/` **tanpa parameter apa pun** langsung menampilkan
  workspace arsitektural bertema Slate. Layout classic tetap utuh dan dibuka lewat
  `?layout=classic` atau tombol **CLASSIC** di command bar. Default tema mengikuti
  layout (Arch → `slate`, Classic → `neon`); pilihan tema pengguna ditandai
  `localStorage['fios_theme_explicit']` dan selalu menang (reset:
  `PulseTheme.clearExplicit()`). Opsi **▦ Slate Arch** ditambahkan ke dropdown tema.
- **Tombol ▦ ARCH di sidebar layout classic** (disuntikkan `registry.js`, tanpa
  mengubah markup) — launcher & `FIOS.app` selalu membuka URL tanpa parameter,
  sehingga design baru tadinya tidak dapat ditemukan. `PulseLayout.switchTo()` kini
  juga **menghapus `?layout=` dari URL** sebelum reload; tanpa itu URL ber-parameter
  selalu menang atas pilihan tersimpan (tombol tampak "tidak berpengaruh sama sekali").
- **Layout "Arch" (FIOS 2.0) via `?layout=arch`** — workspace 3-zona zero-scroll
  (command bar / watchlist rail / chart + telemetri 6-kolom / decision dock) yang
  dibangun dari **relokasi node produksi** (`js/arch/adapter.js`), sehingga
  `chart.js`, `chart-mode.js`, `broker.js`, `screener.js`, `commands.js`, dan
  `settings.js` tidak diubah sama sekali. Layout klasik tetap default; rollback
  cukup dengan menghapus folder `css/arch/`, `js/arch/`, `css/themes-slate.css`.
- **Tema ke-4 `slate`** (`css/themes-slate.css`) — Matte Slate Architectural Grid
  (`#0B0D10` / `#101318` / `#D4F34A`), radius 2px. Masuk `THEME_CYCLE` sehingga
  tombol rotasi tema produksi kini bersiklus 4 profil; `getChartPalette()` dan
  `syncChartTheme()` mendapat cabang slate.
- **Telemetri 6-kolom** (OBV Divergence Tier-A · VPD · Fase Dow · Asing ·
  Smart Money · Provenance) yang membaca `getOrchestratorData()` dan
  `detectOBVDivergence()`/`detectVPDivergence()` — tanpa fetch maupun hitung ulang.
  Field yang tidak tersedia tampil `—` (patuh §0 Kejujuran Data).
- **Decision dock 5-detik**: sinyal & confidence dari `verdict` (memakai
  `resolveHudTone()` produksi), level Entry/SL/TP1/TP2 dari `plan`, dan
  **`js/arch/position-size.js`** sebagai satu-satunya tempat matematika sizing
  (lot IDX 100 lembar, aritmetika integer Rupiah, `null` untuk indeks).
- **HUD OHLCV + EMA21 + RSI** yang membaca langsung dari series LightweightCharts
  melalui `subscribeCrosshairMove` (nilai selalu identik dengan yang digambar).
- Arsip design lama: `pulse/web/static/designs/design1/` (snapshot byte-identik +
  `DESIGN.md` berisi checksum SHA-256) dan cadangan
  `pulse/web/static_backup_design1_20261118/`.
- Spesifikasi layout di `config/design2ui.md`; skrip verifikasi
  `scratch/verify_arch_layout.py` (asset, urutan script, mount id, token CSS,
  batas 300 baris, larangan sisa mockup) — **0 gagal**.
- **Verifikasi runtime headless (Playwright/Chromium)**
  `scratch/test_arch_layout_runtime.py`: **53 OK · 0 WARN · 0 FAIL**, nol console
  error. Membuktikan Relocation Adapter bekerja saat dieksekusi: chart produksi
  pindah ke zona arch (944×553), grid indikator tepat **4×2**, command bar **satu
  baris (49px)**, zero-scroll **0px overflow**, telemetri 6 kolom, dock 4 level,
  rail 8 emiten, plus uji end-to-end klik rail → `selectQuickStock` → quick-pill
  → penyorotan rail. Regresi layout classic juga diverifikasi (tanpa `#arch-root`,
  chart tetap di `.chart-card`).
- **`window.FIOS_INDICATOR_SNAPSHOT`** (chart.js, read-only): ekspos hasil
  EMA21/EMA50/RSI yang **sudah dihitung** di `renderIndicators()`. Alasan teknis:
  build LightweightCharts yang dipakai **tidak punya `series.data()`**, sehingga
  HUD arsitektural tidak mungkin membaca series — snapshot ini menjaga doktrin
  *Calculate Once, Consume Everywhere* (klien tidak menghitung ulang indikator).
- **`css/arch/responsive.css`**: seluruh aturan `@media` layout arch dikumpulkan
  agar setiap modul CSS tetap < 300 baris (`.clinerules`).
- **Panel ANALITIK dirapikan**: sisa cangkang layout klasik (`#m3-omnibar` yang
  tinggal tulisan brand dan shell `.chart-card` yang sudah dikosongkan relokasi)
  **tidak lagi dipindahkan** ke reservoir — itulah dua "kotak kosong" yang muncul
  di bawah panel. `.split-screener-layout` dipaksa **satu kolom** (tabel screener
  sudah punya tab sendiri) sehingga **AI Command Center memakai lebar penuh**
  (terukur **100%**, bukan ~50% dengan kolom kosong di samping), tingginya
  `min(72vh, 720px)` alih-alih 575px statis, dan judul panel dibuat **sticky**
  agar tombol TUTUP selalu terjangkau.
- **Tombol ANALITIK pindah dari command bar (yang sejajar TEMA) ke floating pill**,
  bersebelahan dengan segment "Ganti Emiten" (dipisah garis tipis). Alasan: panel
  klasik + AI Command Center adalah interaksi sekuensial, bukan utilitas bar.
  Pintasan `A` tetap berlaku; footer kini juga mencantumkan `[L] Level Plan` dan
  `[A] Analitik`.
- **Toggle Tipe Candle & Sumber Indikator di grafik teknikal**: `Candle` vs
  `Heikin Ashi` (OHLC sintetis), plus `Indikator: Harga Aktual` vs `HA`.
  Transformasi HA dihitung sekali di `chart-mode.js` (cache bersama, tanpa fetch
  tambahan); `lastFetchedCandles` tetap OHLC aktual sehingga level Entry/SL/TP,
  harga header, broker summary, AI, dan jurnal tidak pernah ikut sintetis.
  Pilihan disimpan di `localStorage` (`fios_chart_mode`, `fios_indicator_source`).
  Saat candle standar, toggle sumber indikator nonaktif (dipaksa harga aktual).
- **Kalibrasi edge Screener Funnel** (`docs/edge_calibration.md`): pengukuran
  tanpa look-ahead atas **3.885 sampel 15m** dan **8.060 sampel harian** yang
  menentukan default geometri eksekusi. Temuan utama: (1) **semua** geometri TP/SL
  intraday net-negatif setelah fee roundtrip 0.4%; (2) satu-satunya profil
  net-positif adalah momentum kuat (harga >8% di atas EMA21 harian) dengan target
  asimetris TP 8% / SL 4% dan horizon **5–10 hari** (n=418, hit 40.9%, net **+0.51%**/trade).
- Gaya funnel baru **`swing`** ("Swing Momentum (5-10 Hari)") + tombol **📈 Funnel Swing**
  di UI: `min_rr 2.0`, `sl_pct 4.0`, `tp_pct 8.0`, `hold_days 10`.
- `build_execution_plan` kini menghormati `sl_pct`/`tp_pct` per-gaya (sebelumnya
  lantai risiko hardcoded 1.5% dan plafon 3%) dan mengembalikan `hold_days` + `net_edge`.
- Kolom transparansi `smc_reason` pada output `grade()`.
- Flag `evaluated` pada `evaluate_smc_gate`: gate yang **tidak bisa dinilai**
  (data intraday kurang/error) tidak lagi diberi penalti skor dan tidak dilabeli
  "setup buruk" di UI — hanya gate yang benar-benar dinilai yang memengaruhi skor.
- Tes baru: `tests/test_core/test_screener_funnel.py` (geometri tick-valid per gaya,
  invariant SL < entry, R:R ≥ min_rr, target asimetris swing) dan 2 tes gate SMC.

### Changed
- **Telemetri 6-kolom dipindah ke BAWAH chart** di layout arch: chart mendapat
  ruang vertikal maksimal, sementara OBV Divergence · VPD · Fase Dow · Asing ·
  Smart Money · Provenance tetap sejajar di bawahnya (border-top, bukan bottom).
- **Dock kanan layout arch kini AI Command Center** (menggantikan decision bento):
  `#ai-assistant-card` produksi direlokasi ke `#arch-dock`, kartunya dibuat
  mengisi penuh tinggi dock (terukur 877px) sementara `#bot-messages` tetap
  menggulir sendiri. Panel keputusan (sinyal/confidence, level Entry/SL/TP 2×2,
  position & risk sizing) **tidak dihapus** — `decision.js` merendernya ke blok
  **RENCANA EKSEKUSI** (`#arch-plan`) di puncak panel ANALITIK.
- **Watchlist default hanya dari API server**: fallback ke saran cepat dropdown
  dihapus agar rail tidak sempat menampilkan daftar berbeda dari server (ADMR
  dari markup vs ADRO dari preset); selama API menjawab, rail menampilkan status
  "Memuat daftar watchlist dari server…".
- **Header chart & tata letak kontrol dirapikan**: `IDX Equities` diganti nama
  emiten + chip sektor (font 0.72rem / 0.62rem) dari payload orchestrator yang
  sama (`getOrchestratorData` di-cache → nol fetch tambahan); orchestrator kini
  mengekspos `sector`/`industry` dari `StockData` yang sudah di-fetch. Kontrol
  chart dipisah jadi kolom berlabel `Tampilan` (swatch + Tipe + Sumber) dan
  `Indikator` (7 chip) sehingga tidak ada lagi dua label "Indikator" atau chip
  `VPD` menyendiri. Skala font diseragamkan (ticker/harga 1.4rem, chip 0.70rem,
  label 0.62rem) dan status OFF memakai kelas `.is-off` (0.6) alih-alih inline
  `opacity: 0.4` yang terlihat seperti disabled.
- `MIN_RR` global dinaikkan **1.1 → 2.0**. Alasan terukur: seluruh konfigurasi
  R:R < 2.0 net-negatif setelah fee; hanya R:R 2.0 dengan target absolut lebar
  yang positif.
- **Gate SMC jadi mode `soft`** (`SMC_GATE_MODE = "soft"`): lolos = bonus +12,
  tidak lolos = penalti −8, bukan veto keras. Pass-rate terukur hanya **0.3%**
  (2/684 titik waktu), sehingga veto keras akan mengosongkan funnel setiap hari.
  Set `SMC_GATE_MODE = "hard"` bila ingin veto.
- `detect_bos_mss` kini menentukan tren dari **arah break** (`close > swing_high`
  → bullish; `close < swing_low` → bearish) dan punya **fallback** untuk data
  monoton/pendek (rentang 20 bar terakhir), sehingga tidak lagi selalu "ranging".
- `find_confluence` memakai toleransi **sebesar tinggi Order Block** (min 0.3% mid),
  sesuai spesifikasi "FVG **berdekatan** dengan OB" — sebelumnya 0.3% flat sehingga
  nyaris tak pernah bertemu.
- Modul SMC dipecah agar setiap file tetap kecil & fokus (patuh `.clinerules`,
  <300 baris): `smc_detectors.py` (247, detektor struktur + `Zone` + konstanta),
  `smc_plan.py` (184, rencana eksekusi + gate), dan `smc.py` (50) sebagai facade
  publik yang me-reekspor keduanya sehingga impor lama tetap bekerja.
- Dokumentasi intraday diperbaiki: klaim lama "TP +2%/SL −1% → hit ~70%" **dicabut**
  karena terbukti look-ahead (pengukuran bersih: 30–37%).

### Fixed
- **Overflow horizontal di layar sempit** (terukur pada 1024px: 118px, 390px: 647px).
  Akar masalah: `.m3-omnibar` tidak pernah `wrap` sehingga min-content-nya (~958px)
  melebarkan seluruh halaman, dan kartu grid (`.bento-card`, `.bot-card`,
  `.chart-card`) tidak punya `min-width: 0` sehingga track grid dipaksa mengikuti
  min-content. Perbaikan: omnibar `flex-wrap` + input pencarian fleksibel pada
  `@media (max-width: 1100px)`, serta `min-width: 0` untuk kontainer/kartu pada
  `@media (max-width: 900px)`. Hasil probe 390/768/1024/1100/1152/1280/1440:
  `overflow = 0` di semua lebar.
- **Fast menu AI Center menggantung tanpa akhir** (`/fast`, `/dow`, `/bandar`, `/overview`, `/analyze`). Tiga akar masalah teridentifikasi dan diperbaiki:
  1. **Deadlock `_ModuleLock` pada `shared()`** — `factory()` dipanggil *sambil menahan* `_SHARED_LOCK`, sehingga impor lazy di dalam `CommandRegistry.__init__` memicu lock-order inversion. Kini objek dibangun di **luar lock** (pola check-lock-check). Ini penyebab utama request menggantung selamanya dengan CPU 0%.
  2. **Import lazy di dalam fungsi** — `get_registry()` mengimpor `CommandRegistry` saat request berjalan. Dipindah ke **module level** dan ditambahkan **pre-import lengkap** di blok `__main__` (registry, semua handler, orchestrator, ai.client, smart_agent) sebelum server melayani request.
  3. **Backend AI tidak terkonfigurasi dengan benar** — `PULSE_AI__PROVIDER=sumopod` membuat `AIClient` **mengabaikan** `PULSE_AI__BASE_URL` dan memaksa ke `https://ai.sumopod.com/v1`. Ditambahkan cabang provider `cliproxy`/`antigravity`/`local` yang patuh pada `base_url` konfigurasi (`http://localhost:8317/v1`).
- `NameError: name 'now' is not defined` di `pulse/core/analysis/macro.py:108` — variabel `now` tidak pernah didefinisikan, membuat `/overview` selalu gagal. Kini `now = datetime.now()` didefinisikan di awal fungsi.
- **Silent hang pada kegagalan**: jalur `except` di `/api/command/stream` tidak mengirim `[DONE]`, dan frontend menelan `{"error": ...}` via `console.warn` sehingga loader berputar tanpa akhir. Kini `[DONE]` **selalu** dikirim (sukses maupun gagal), dan error ditampilkan sebagai pesan bot.

### Added
- `start_fios.command`: peluncur tunggal yang menyalakan **CLIProxyAPI (port 8317) + server web (port 8318)** sekaligus, sehingga backend AI tidak pernah lagi tertinggal. Mendukung `--stop`.
- `config/cliproxy.yaml`: konfigurasi CLIProxyAPI dengan `host`/`port` eksplisit (8317) — binary ini membaca `PORT` dari file config, bukan env var.
- `check_ai_backend()` di `pulse/web/server.py`: health-check 3 detik ke `/models` saat server start. Bila proxy AI mati, pengguna langsung diberi peringatan + cara menyalakannya, bukan gejala menggantung.
- Provider `cliproxy`/`antigravity`/`local` di `AIClient` dan `Settings.list_models()`.
- `scratch/diag_gantung.py` & `scratch/diag2.py`: skrip diagnosa untuk mengisolasi titik gantung (dipakai saat investigasi deadlock).

### Changed
- `config/pulse.yaml`: `default_model` → `gemini-3-flash`, `available_models` disinkronkan dengan katalog CLIProxyAPI aktual (13 model Antigravity: Gemini 3.x/4.x, Claude Sonnet/Opus, GPT OSS).
- `pulse/web/server.py`: handler import dipindah ke module level.

### Added
- `pulse/web/static/js/chart-markers.js`: **P2 Event Markers & Journal Overlay**. Menandai candle dengan Golden/Death Cross EMA 21/50 (`GC`/`DC`), hasil sinyal jurnal historis (✔ menang / ✖ kalah dengan nilai R / ⏳ masih terbuka), plus **Multi-Timeframe Strip** (chip W1 & D1 bias di dalam chart).
- Endpoint `GET /api/journal/ticker?ticker=XXXX` + method `SignalJournal.for_ticker()`: sinyal historis per-emiten untuk overlay chart, lengkap dengan ringkasan hit-rate nyata (menang/kalah/win-rate).
- Badge hit-rate jurnal (`📓 3W / 5L · 38%`) dengan pewarnaan otomatis sesuai kualitas performa sinyal.
- Helper `timeToCell()` di `chart-markers.js`: normalisasi waktu lintas format (string tanggal dari `/api/history` vs epoch detik) agar marker tidak pernah gagal cocok.

### Fixed
- Potensi bug: overlay marker gagal total bila `time` candle berupa string tanggal (format yang dipakai `/api/history`). Kini `buildMarkers()` memetakan waktu ter-normalisasi kembali ke format asli candle sebelum dikirim ke LightweightCharts.
- `aggregateWeekly()` kini mempertahankan format waktu candle (sebelumnya selalu mengubahnya menjadi epoch sehingga bias W1 selalu `n/a`).

### Added
- `pulse/web/static/js/plan-overlay.js`: **3-Second Trade Idea Layer**. Menggambar garis Entry/SL/TP1/TP2 langsung di kanvas chart (via `createPriceLine`) plus HUD bias badge (tone buy/wait/danger) yang mengonsumsi data orchestrator tanpa fetch tambahan — sesuai doktrin Single Source of Truth.
- **Kalman Equilibrium Corridor**: garis upper/lower stretch band + fair value dari `kalman_atr` digambar di chart sebagai "smart band" khas Pulse.
- **BB Squeeze Badge**: deteksi Bollinger Band Width (persentil ke-20 dari 120 bar) dengan badge `SQUEEZE AKTIF` + indikator durasi kompresi, menggantikan noise garis BB1 mentah.
- **Konteks Volume**: garis rata-rata volume 20D + atenuasi bar di bawah rata-rata sehingga spike (≥1.5× avg) langsung menonjol.
- Bus SSoT `getOrchestratorData()` di `orchestrator.js`: satu fetch orchestrate dibagikan ke semua konsumen (chart, kartu bento) dengan guard anti-race per-ticker.

### Changed
- **Warna candle naik & volume naik disatukan ke hijau mint.** Sebelumnya candle naik memakai lime kekuningan (`#cbfb45`) sedangkan bar volume memakai hijau GitHub (`#2ea043`) — dua sistem warna berbeda yang tampak tidak sinkron. Kini keduanya bersumber dari **satu palet terpusat** (`getChartPalette()`) dengan hijau mint `#86efac` (token `--accent-green`):
  - `getChartPalette()` + `hexToRgba()` di `chart.js`: sumber tunggal warna untuk candle, volume, dan marker; mencakup 3 tema (neon/yellow/earthy).
  - Candle naik kini bergradasi dua tingkat: **body** `#22c55e` (pekat) + **wick/border** `#86efac` (terang) agar tetap kontras dan terlihat premium.
  - Volume memakai `hexToRgba(pal.up, alpha)` — warna RGB identik dengan candle, hanya alpha yang membedakan (spike `1.0`, normal `0.34`).
  - `recolorVolumeVolatility()` mewarnai ulang bar volume saat pengguna berganti tema, sehingga candle & volume tidak pernah lagi menyimpang.
  - Swatch legenda baru (`.legend-candle`) menampilkan pasangan warna candle up/down aktif, diisi otomatis dari palet.
  - Warna awal candle di `createChart()` juga diambil dari palet, bukan hex hardcoded lagi.

### Added
- `scratch/test_candle_volume_color.mjs`: 33 assertion — memverifikasi palet terpusat, konsistensi RGB candle↔volume, sinkronisasi tema, dan membaca nilai palet langsung dari file sumber (bukan hardcoded di test).

  - **Zona kiri (124px, solid berwarna)**: seluruh panel verdict di-tint sesuai aksi — gradien hijau (`--accent-green`) untuk BUY, merah (`--loss`) untuk SELL/AVOID, amber (`--warning`) untuk WAIT. Confidence ditampilkan sebagai **angka besar + progress bar**, bukan sekadar teks.
  - **Zona kanan (ledger monokrom)**: tabel level dengan grid 3 kolom (label · nilai · persen) dan pemisah antar-baris. Hanya **persen** yang berwarna (TP hijau, SL merah) sehingga ledger tetap kalem dan mudah dibaca.
  - Palet beralih dari hex GitHub hardcoded (`#3fb950`/`#f85149`/`#e3b341`) ke **token tema** (`--accent-green`, `--loss`, `--warning`, `--accent`, `--bg-card`, `--border-color`, `--card-shadow`) — panel kini otomatis serasi saat pengguna berganti tema Neon Lime → Yellow Gold → Earthy.
  - Responsif: di viewport ≤650px zona verdict berubah menjadi baris horizontal di atas ledger.

### Fixed
- `resolveHudTone()` tidak mengenali kata kunci **SELL** — aksi seperti `SELL NOW` salah dipetakan ke tone `wait` (kuning) alih-alih `danger` (merah). Kini juga mengenali `CASH`, `REDUCE`, `TRIM`, `STOP`, `BEAR`, `RISK`, `BULL`, `RIDE`, `ADD`. Ini penting agar nuansa merah benar-benar muncul untuk rekomendasi jual.

### Added
- `scratch/test_hud_duozone.mjs`: 34 assertion — validasi struktur ledger dengan data nyata (VKTR/BBCA), pemetaan 17 kata kunci aksi ke tone, dan fallback Kalman stretch.

  - **Status rail bersama** (`.chart-status-rail`): badge SQUEEZE & hit-rate jurnal kini mengalir dalam satu baris, bukan lagi dua elemen `position: absolute` terpisah yang saling menimpa.
  - **HUD redesain** menjadi panel lebar tetap 268px dengan tata letak grid: baris bias+confidence → grid 2×2 level (ENTRY/SL/TP1/TP2 sebagai sel terpisah, angka & persen bertumpuk vertikal) → baris metrik risiko. Tidak ada lagi teks yang pecah ke baris baru (`+11.95%` sebelumnya wrapping).
  - **Label kanan chart dikurangi drastis**: sebelumnya 8 label bertumpuk (BB2, TP2, TP1, BB1 High, ENTRY, SL, BB1 Low, BB2). Kini hanya ENTRY & SL yang berlabel di poros harga; TP1/TP2 digambar tanpa label (informasinya sudah ada di HUD).
  - **Header chart dirapikan**: identitas ticker + harga di satu baris, legend indikator dipindah ke **barisnya sendiri** dengan gaya chip (border, hover, `Indikator` caption). Legend tidak lagi mendorong price metrics.
  - Tipografi diseragamkan: harga 1.6rem, chip 0.62–0.72rem, angka monospace, sudut & warna konsisten dengan token tema.
  - Responsif: HUD mengecil (208px) dan rail menyempit di viewport ≤650px.

### Fixed
- Badge SQUEEZE & jurnal berpotensi saling menimpa karena keduanya `position: absolute` pada koordinat berbeda (`right: 68px` vs `right: 210px`).
- HUD lama memakai `max-width: min(70%, 520px)` sehingga melebar mengikuti panjang konten dan menutupi separuh kanvas.
- Sisa selector CSS yatim (`.chart-hud-action`, `.chart-hud-meta`, `.chart-hud-risk`) dibuang; dead variable (`fair`, `styleDashed`, `styleSolid`) di `renderKalmanCorridor` dibersihkan.

### Added
- `scratch/test_ui_hygiene.mjs`: uji higiene UI (anti tumpang tindih, kelengkapan style HUD, pengurangan label poros, struktur header) — 28 assertion.

### Changed
- **Declutter chart**: `lastValueVisible`/`priceLineVisible` dimatikan pada seluruh series indikator (label kanan turun dari 7 bertumpuk menjadi 1 harga + level plan). Indikator BB1/BB2 kini default OFF (tetap dapat di-toggle, chip legend meredup saat nonaktif).
- Warna dot legend disinkronkan dengan garis aktual (EMA oranye `#f0883e`, BB1 putih transparan) agar tidak lagi menebak warna.
- `loadUnifiedOrchestrator()` memakai bus SSoT alih-alih `fetch` langsung.

### Added
- `pulse/core/screener_funnel.py`: Screener Funnel 4 tahap (vote antar-preset -> orkestrasi engine -> SAPTA -> grade & rencana eksekusi) untuk gaya `intraday` dan `btst`.
- Endpoint `GET /api/screener/funnel?gaya=intraday|btst&preset=all|&refresh=true|false`. Hanya mengonsumsi snapshot preset dari cache in-memory, tanpa fetch tambahan.
- Parameter opsional `df` pada `PulseCoreOrchestrator.get_orchestrated_ticker_state()` dan fungsi baru `get_orchestrated_summary()` sebagai ringkasan padat untuk screening massal.
- Helper fraksi harga BEI di `scalper_radar.py`: `idx_tick_size`, `tick_up`, `tick_down`, `tick_nearest`.

### Changed
- Hilangkan seluruh estimasi CR3 karangan (formula `rel_vol`) di 6 preset screener matrix. CR3 kini hanya berasal dari data broker terverifikasi via orchestrator, atau `null`.
- Hapus fallback enrichment karangan di Scalper Radar (`cr3`, `buyer_seller_ratio`, `bandar_avg`, `top_buyer`). Kandidat tanpa data broker ditandai `data_verified: false` dan skornya dipotong.
- Tambah guardrail ARA/ARB dan kelayakan tick pada matrix maupun radar: tolak `change_pct >= 15%` atau `<= -7%`, dan tolak 1 tick BEI > 1% harga.
- Entry/target/cut loss Scalper Radar dibulatkan ke fraksi BEI dan teks playbook tidak lagi menampilkan angka karangan.

### Added (P3)
- `pulse/core/signal_journal.py`: jurnal sinyal JSONL otomatis (`data/signals/journal.jsonl`) dengan penilaian hasil (settle) berbasis high/low harian yfinance, aturan konservatif (TP & CL tersentuh bersamaan dihitung loss), serta statistik hit-rate dan rata-rata R per gaya, per preset, dan per jam sinyal.
- Endpoint `GET /api/funnel/journal`: settle sinyal open lalu kirim statistik + daftar sinyal terakhir.
- Funnel kini merekam setiap sinyal secara otomatis ke jurnal untuk kalibrasi threshold.
- UI dashboard: tombol **🎯 Funnel Intraday** dan **🌙 Funnel BTST** pada header Screener Matrix, modal hasil funnel (grade, fase Dow, CR3, SAPTA, rencana entry/target/cut loss tick-valid, badge verifikasi data), dan tombol **📊 Statistik Jurnal**.
- `fios_agent_run.sh`: watchdog auto-reload. Perubahan file `.py`/`.yaml` di `pulse/` atau `config/` memicu restart server otomatis (via `launchd` `KeepAlive`), default port launcher menjadi 8402.
- `enforce_char_limit()` di `pulse/ai/client.py`: pemotongan output LLM di batas kalimat/baris utuh (bukan tengah kata), batas default 1200 karakter, dapat dimatikan dengan `char_limit=None`.

### Changed (lanjutan)
- `CHAT_SYSTEM_PROMPT` diberi blok "BATASAN OUTPUT & KERAPATAN": jawaban umum maksimal ~600 karakter dan analisis saham ~900 karakter, dengan struktur verdict → data kunci → level → risiko.
- Funnel memverifikasi engine hanya pada 8 kandidat vote tertinggi; sisanya dilaporkan sebagai `skipped_by_cost` demi kecepatan respons.

### Fixed (deadlock & kualitas sinyal)
- **Deadlock impor dihapus**: `pulse/core/data/__init__.py` tidak lagi mengimpor `StockbitClient`/`DataCache` di level modul, melainkan lazy via `__getattr__` (PEP 562). Ini menghilangkan `_DeadlockError` pada `_ModuleLock('pulse.core.data.stockbit')` yang terjadi saat `MarketUniverseScanner` diimpor dari thread HTTP, dan yang membuat preset gagal dihitung sehingga hasil funnel rusak. Ditambah pre-import di thread utama saat server start.
- Funnel kini melengkapi keenam preset secara otomatis (sebelumnya maksimal 4), sehingga vote antar-preset bermakna dan tidak ada preset yang hilang (`verified_presets` selalu 6).
- `QUALITY_WEIGHT` diselaraskan dengan skala asli `TradingPlanGenerator._assess_trade_quality()` (EXCELLENT/GOOD/FAIR/POOR/CAUTION/AVOID). Sebelumnya label `FAIR` tidak dikenali dan menyumbang 0 poin.
- Skor sinyal kini juga memakai skor mentah SAPTA (0-100) dan rencana eksekusi R:R, plus bonus fase Dow MARKUP dan net smart money positif.
- Model SAPTA yang korup/tidak kompatibel tidak lagi dicoba berulang per request; kegagalan ditandai sekali per proses.

### Changed (R:R & tampilan)
- Rencana eksekusi dijamin **R:R >= 2.5** (target dihitung dari risk aktual setelah pembulatan tick, dengan kenaikan bertahap). Diuji pada 100 kombinasi harga/ATR: nol kasus di bawah 2.5.
- Funnel menampilkan semua grade (A/B/C) dengan ringkasan `grade_counts`, bukan menyembunyikan grade rendah.
- Chart: tampilan awal fokus ~120 bar terakhir dengan candle terakhir di area tengah (`setVisibleLogicalRange` + `rightOffset`), menggantikan `fitContent()` yang menempelkan harga ke tepi kanan.

### Fixed (Stockbit & bandarmology)
- **HTTP 400 pada Stockbit dihapus**: `fetch_broker_summary` dan `fetch_historical` mengirim parameter `from`/`to` bersama `start_date`/`end_date`. Kombinasi itu membuat Stockbit membalas HTTP 400 (bad request), sehingga seluruh bandarmology gagal dan `cr3`/modal bandar selalu kosong. Setelah `from`/`to` dihapus: 10 top buyers terisi, `cr3` BBCA 80.2, modal bandar 5543.8.
- **Bug pembacaan whale**: `get_orchestrated_summary()` membaca `bandarmology.whale.status`, padahal orchestrator menaruh data whale di `result["whale"]`. Akibatnya `whale_status` di funnel selalu "Belum terverifikasi" dan veto distribusi tidak pernah aktif. Kini membaca dari `state["whale"]`.
- Ambang grade B diturunkan dari 60 ke 50 (A tetap >= 75) agar sebaran sinyal lebih informatif.

## [0.1.0] - 2024-01-15

### Added

#### Core Features
- **TUI Application**: Beautiful terminal interface using Textual framework
- **Smart Agent**: True agentic AI flow with data gathering before analysis
- **Natural Language Support**: Indonesian and English language processing
- **Command Palette**: Autocomplete for slash commands

#### Analysis Modules
- **Technical Analysis**: RSI, MACD, SMA, EMA, Bollinger Bands, Stochastic, ATR
- **Fundamental Analysis**: PE, PB, ROE, ROA, Debt/Equity, Dividend Yield
- **Broker Flow Analysis**: Stockbit integration for broker summary data
- **Sector Analysis**: Sector-level aggregation and comparison

#### SAPTA Engine
- **Pre-Markup Detection**: ML-powered detection of accumulation phase
- **6 Analysis Modules**: Absorption, Compression, BB Squeeze, Elliott, Time Projection, Anti-Distribution
- **Trained Model**: XGBoost classifier with learned thresholds
- **Batch Scanning**: Scan multiple stocks for pre-markup candidates

#### Trading Tools
- **Trading Plan Generator**: Complete TP/SL/RR calculations
- **Position Sizing**: Risk-based lot size recommendations
- **Price Forecast**: Statistical price predictions with confidence intervals
- **Chart Generation**: Export charts as PNG files

#### Stock Screening
- **Preset Screeners**: Oversold, Overbought, Bullish, Bearish, Breakout, Momentum
- **Flexible Criteria**: Natural language to technical criteria parsing
- **Multiple Universes**: LQ45, IDX80, Popular, All (955 stocks)

#### Data Sources
- **Yahoo Finance**: Real-time and historical price data
- **Stockbit Integration**: Broker flow and sentiment data
- **Disk Caching**: Reduce API calls with smart caching

#### AI Integration
- **Multiple Models**: Support for various AI models via CLIProxyAPI
- **Conversation History**: Context-aware follow-up questions
- **Stock Analysis Prompts**: Specialized prompts for financial analysis

### Technical
- Python 3.11+ support
- Pydantic v2 for data validation
- Async/await architecture
- Type hints throughout codebase
- pytest test suite

---

## Version History

| Version | Date | Description |
|---------|------|-------------|
| 0.1.0 | 2024-01-15 | Initial alpha release |

---

## Roadmap

### v0.2.0 (Planned)
- [ ] Watchlist management
- [ ] Portfolio tracking
- [ ] Alert notifications
- [ ] Performance improvements

### v0.3.0 (Planned)
- [ ] Backtesting framework
- [ ] Strategy builder
- [ ] Historical performance analysis

### v0.4.0 (Planned)
- [ ] Multi-market support (US stocks)
- [ ] Cryptocurrency support
- [ ] Options analysis

### v1.0.0 (Planned)
- [ ] Stable API
- [ ] Full documentation
- [ ] Production ready

## [Unreleased] — 2026-11-19

### Fixed
- `/overview` tidak lagi berujung pada disclaimer batas token saja. `AIClient.chat()` membatasi budget untuk prompt ringkas (Morning Brew), mendeteksi konten kosong/CJK setelah sanitasi, mencoba satu retry dengan instruksi Latin ketat, dan `server.py` menjaga jalur SSE/JSON agar tidak mengirim respons disclaimer-only.
- Label agent di AI Command Center kini disinkronkan dari `/api/settings`, sehingga UI tidak lagi mengklaim "Performance (DeepSeek-V4)" saat backend memakai model lain (mis. `hy4-flash`).

### Added
- `pulse/ai/response_guard.py`: kontrak respons LLM terpusat (deteksi disclaimer, CJK, budget prompt, guard SSE).
- `pulse/ai/morning_brew_fallback.py`: fallback deterministik `/overview` dari data grounding yang sudah ada di prompt—tanpa LLM/fetch tambahan—bila model tetap gagal setelah retry.
- `pulse/core/decision_gate.py`: 3 gate keputusan dihitung sekali di orchestrator (struktur, flow, provenance) tanpa fetch/LLM tambahan.
- `pulse/web/static/css/arch/decision-gate.css`: **Decision Gate Strip** menggantikan kartu *Trading Thesis & Skenario Taktis* 2-accordion. Angka Entry/SL/TP tetap hanya di chart/decision dock; strip menjawab "kenapa belum entry" dan "apa pemicunya".
- Unit test: `tests/test_ai/test_response_guard.py`, `tests/test_core/test_decision_gate.py`.


## [Unreleased] — MTF Kalman & Zona Entry Konfluensi
- Tambah `pulse/core/analysis/mtf.py`: resolver tren Kalman per timeframe (15m/4H/1D), agregasi 4H dari 15m, serta kontrak `decision` berisi `tf_operational`, `trend`, `hard_veto`, `context_penalty`, `kalman_release`.
- Orkestrator menghitung MTF **sekali** lalu membagikannya ke trading plan, decision gate, summary funnel, dan overlay chart. Data 15m di-fetch sekali per ticker.
- `TradingPlanGenerator` kini menerima `mtf_context`, menaruh entry/SL pada zona konfluensi, mengisi `entry_zone_low/high`, dan menandai `plan_basis = mtf_confluence`. Fallback "entry di last price saat jarak < 1,2%" dihapus.
- `decision_gate` mengikuti tren TF operasional, tidak lagi mencabut veto karena reclaim di TF lain; key `is_healthy` dari orchestrator akhirnya dibaca.
- Screener funnel meneruskan `gaya` ke resolver MTF dan memakai ulang DataFrame 15m untuk gate SMC (menghapus fetch duplikat).
- UI:.strip decision gate menampilkan TF operasional; overlay chart menggambar batas zona entry; tombol `4H` kini benar-benar data 4H.
- Tes baru: `test_mtf.py` dan `test_structure_levels.py` (termasuk kasus daily bearish + 15m bullish). Total 92 tes lulus.

