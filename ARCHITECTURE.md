# Peta Modul & Arsitektur (ARCHITECTURE.md)

Dokumen ini menjelaskan struktur direktori, peta modul, serta alur data dari aplikasi **Pulse-CLI**.

---

## 1. Peta Direktori & Modul

```
Pulse-CLI/
├── .env                      # File konfigurasi lokal (API keys & token)
├── AGENTS.md                 # Aturan kerja agen AI
├── ARCHITECTURE.md           # Peta modul & dokumen arsitektur ini
├── DECISIONS.md              # Log keputusan desain teknis
├── ROADMAP.md                # Peta jalan milestone proyek
├── pulse/
│   ├── __init__.py           # Inisialisasi package & export settings
│   ├── core/                 # Modul logika inti & konfigurasi
│   │   ├── __init__.py
│   │   ├── config.py         # Skema Pydantic untuk konfigurasi Pulse
│   │   └── data/             # Modul integrasi pihak ketiga (Stockbit)
│   │       ├── __init__.py
│   │       ├── cache.py      # Mekanisme cache dengan diskcache
│   │       └── stockbit.py   # Klien API Stockbit & validasi JWT
│   ├── ai/                   # Modul interaksi LLM
│   │   ├── __init__.py
│   │   └── client.py         # Klien API dinamis (Google AI / DeepSeek)
│   ├── cli/                  # Aplikasi Terminal (TUI)
│   │   ├── __init__.py
│   │   ├── app.py            # Aplikasi TUI utama berbasis Textual
│   │   └── commands/         # Registrasi perintah slash bot
│   │       ├── __init__.py
│   │       └── registry.py   # Registry & eksekutor perintah bot
│   └── web/                  # Server web & dashboard visualisasi
│       ├── __init__.py
│       ├── server.py         # Server HTTP lokal & handler API
│       └── static/           # Berkas statis frontend
│           └── index.html    # Antarmuka dashboard (Lightweight Charts & Command Center)
```

---

## 2. Deskripsi Modul Utama

### A. Core & Data Layer (`pulse/core/`)
* **`config.py`**: Mengatur seluruh konfigurasi aplikasi dengan Pydantic. Memetakan properti environment (`PULSE_*`) ke sub-kelas seperti `AISettings`, `StockbitSettings`, dan lain-lain.
* **`stockbit.py`**: Berfungsi untuk membaca berkas rahasia token, memvalidasi masa kedaluwarsa JWT secara lokal tanpa request eksternal, dan mengembalikan durasi sisa waktu token.

### B. AI Engine Layer (`pulse/ai/`)
* **`client.py`**: Menyediakan abstraksi panggil model. Modul ini mendeteksi provider terpilih (Google AI atau DeepSeek) dan mengarahkan endpoint API serta header secara dinamis untuk meminta hasil analisa.

### C. CLI App TUI (`pulse/cli/`)
* **`app.py` & `registry.py`**: Menyediakan antarmuka terminal utama. Pengguna dapat mengetikkan perintah slash (`/analyze`, `/technical`, dll.) yang diproses secara asynchronous oleh parser registrasi.

### D. Web UI & API Server (`pulse/web/`)
* **`server.py`**: Menjalankan server HTTP multi-route sederhana. Menyediakan API untuk mengambil data chart, memperbarui token/keys (.env), serta menjalankan command bot secara remote.

#### D.1 Layout "Arch" (FIOS 2.0) — opsional, aktif dengan `?layout=arch`

```
pulse/web/static/
├── index.html                 # shell tipis (default layout classic)
├── css/
│   ├── themes.css             # 3 profil tema (produksi)
│   ├── themes-slate.css       # profil ke-4 "slate" (FIOS 2.0)
│   ├── styles.css             # komponen produksi (tidak diubah)
│   └── arch/
│       ├── tokens.css         # alias token tema → nama arsitektural
│       ├── shell.css          # kerangka 3-zona zero-scroll
│       ├── panels.css         # rail, asset header, telemetri 6-kolom
│       ├── controls.css       # bar, timeframe, chip indikator 4x2
│       ├── hud.css            # HUD OHLCV, quick-pill, scrollbar
│       ├── decision.css       # decision dock + level 2x2 + sizing
│       ├── overlays.css       # reservoir analitik, tab screener/MULTI-TF
│       └── responsive.css     # semua aturan @media layout arch
├── js/
│   ├── arch/
│   │   ├── registry.js        # ?layout= + localStorage (dipanggil di <head>)
│   │   ├── shell.js           # pembangun kerangka
│   │   ├── adapter.js         # RELOCATION ADAPTER (pindahkan node produksi)
│   │   ├── bootstrap.js       # orkestrator urutan init
│   │   ├── bar.js             # command bar, tab view, toggle panel
│   │   ├── indicator.js       # chip LEVELS (7 chip lain milik chart.js)
│   │   ├── hud.js             # readout OHLCV dari series LightweightCharts
│   │   ├── telemetry.js       # 6 kolom konsumen orchestrator
│   │   ├── position-size.js   # SATU tempat matematika sizing
│   │   ├── decision.js        # decision dock (konsumsi plan/verdict)
│   │   ├── watchlist.js       # rail dari dropdown cepat + tabel screener
│   │   ├── multitf.js         # konteks 5m/15m/4h/1W (/api/history; 1W = mingguan)
│   │   ├── palette.js         # peta semantik (bukan palet kedua)
│   │   └── hotkeys.js         # pintasan → aksi produksi
│   └── … (12 modul produksi, tidak diubah)
└── designs/design1/           # ARSIP immutable design lama + DESIGN.md
```

Alur layout arch: `registry` (di `<head>`, hanya set `data-layout`) →
`shell` + `adapter` (relokasi node SEBELUM modul produksi dievaluasi) →
`bootstrap` (init modul panel saat `window.load`). Modul panel **hanya membaca**
`getOrchestratorData()`, `activeIndicators`, `applyPlanOverlay()`, dan series
LightweightCharts — nol fetch tambahan, nol perhitungan indikator baru.

* **`index.html`**: Antarmuka berbasis browser yang memadukan visualisasi pergerakan harga saham (TradingView Lightweight Charts) dengan asisten virtual interaktif (Pulse Command Center).

---

## 3. Alur Hubungan Komponen (Data Flow)

```mermaid
graph TD
    UI[Web /static/index.html] -- 1. Kirim Pesan/Perintah --> API_Server[Web Server server.py]
    API_Server -- 2. Panggil Registry --> Reg[Command Registry registry.py]
    Reg -- 3. Minta Analisa --> Agent[Smart Agent / AI Client]
    Agent -- 4. Butuh Data Saham --> Stockbit[Stockbit API / YFinance]
    Agent -- 5. Prompting ke AI --> LLM[Gemini / DeepSeek API]
    LLM -- 6. Response Teks --> Agent
    Agent -- 7. Kembalikan Jawaban --> Reg
    Reg -- 8. Kirim JSON --> API_Server
    API_Server -- 9. Tampilkan di Chat Log --> UI
```

### D.2 Response Guard & Decision Gate (FIOS 2.1)
* **`pulse/ai/response_guard.py`**: kontrak murni untuk membedakan analisis sah dari disclaimer token, konten CJK, dan respons kosong. Dipakai `AIClient.chat()`, `server.py` (SSE/JSON), dan unit test.
* **`pulse/core/decision_gate.py`**: turunan ringan dari state orchestrator (struktur, flow, provenance) yang menghasilkan `decision_gate`. Tidak menghitung ulang level TP/SL.
* **`pulse/web/static/css/arch/decision-gate.css`**: gaya untuk *Decision Gate Strip* di AI Command Center; menggantikan selector `.ai-scenario-*` yang sudah dihapus.


### D.3 Resolver MTF & Zona Entry (FIOS 2.2)
```
fetcher.get_history_df (1x, daily) ─┐
fetcher.get_intraday_df (1x, 15m) ─┼─> analysis/mtf.py
                                    │     resample_4h(15m) -> 4H
                                    │     resolve_trend_state(tf) -> Kalman + BOS
                                    │     build_mtf_context(style) -> decision
                                    └─> orchestrator (result["mtf"])
                                          ├─> TradingPlanGenerator.generate(mtf_context)
                                          │     └─> analysis/structure_levels.py
                                          │           collect_levels() -> cluster -> entry/SL
                                          ├─> decision_gate.build_decision_gate()
                                          ├─> ScreenerFunnel (veto TF operasional)
                                          └─> UI: plan-overlay.js + decision gate strip
```
Modul `mtf.py` dan `structure_levels.py` murni: tidak fetch, tidak menghitung ulang
indikator yang sudah ada. Satu kontrak `mtf` dikonsumsi semua lapisan, sesuai
doktrin *Calculate Once, Consume Everywhere* (`AGENTS.md`).

`resample_ohlcv()` di `mtf.py` kini juga dipakai `/api/history` (chart), sehingga
agregasi 4H di UI dan di engine berasal dari resolver yang sama. Chart menambah
TF `1m/5m/15m/1H/4H`; resolver server memiliki rantai fallback + cache + label
`degraded`/`stale` (lihat `DECISIONS.md §0c`).

### D.4 Garis Kalman untuk UI (FIOS 2.3)
`/api/history` menyertakan `kalman: [{time, value}]` yang dihitung sekali dari
`KalmanFilter1D` (engine yang sama dengan orchestrator), tersimpan di cache
payload yang sama, lalu dikonsumsi read-only oleh `js/chart.js` (garis fair
value di chart harga) dan `js/arch/multitf.js` (garis per TF + skala waktu +
badge tren). Payload lama tanpa field ini disembuhkan otomatis oleh
`_ensure_payload_kalman()` tanpa fetch tambahan. Telemetri 6 kolom di
`js/arch/telemetry.js` selalu tampil — tidak ada jalur OFF yang mengubah
nilainya menjadi `—`.

Dock kanan `#arch-dock` punya dua slot (`#arch-decision-slot`,
`#arch-screener-slot`) yang aktif bergantian lewat `PulseArchBar.setDockMode()`.
`#ai-assistant-card` dan `#screener-matrix-card` tetap merupakan node produksi
tunggal hasil relokasi adapter — bukan duplikat, dan tidak membuka view baru.

