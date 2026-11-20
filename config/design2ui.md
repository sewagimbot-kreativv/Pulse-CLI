# FIOS Design 2 UI — "Arch" Layout Specification (FIOS 2.0)

## 0. Design Intent

FIOS 2.0 (`layout=arch`) adalah **lapisan layout** di atas design existing —
bukan aplikasi kedua. Nada visual:

> 7-Hour Eye-Comfort · Matte Slate · Architectural Grid · Zero-Scroll Workspace

Prinsip operasional:

1. **Data tetap satu sumber.** Tidak ada angka pasar yang dikarang. Semua angka
   berasal dari `/api/v2/ticker-orchestrate`, `/api/screener/matrix`,
   `/api/broker-summary`, dan candle `lastFetchedCandles`.
2. **Teknikal tidak dihitung ulang.** HA, EMA, BB, RSI, OBV, VPD, squeeze tetap
   dihitung di `js/chart-mode.js` dan `js/chart.js` (doktrin *Calculate Once,
   Consume Everywhere*).
3. **Layout tidak menyalin node.** Layout memakai **Relocation Adapter**: node
   teknis yang sudah hidup (`#chart-container`, `#chart-controls`, modals,
   toast) dipindahkan ke grid baru, bukan diduplikasi.

---

## 1. Aktifasi

| Cara | Perintah |
|---|---|
| **Default** | `http://localhost:8402/` — tanpa parameter apa pun (FIOS.app juga) |
| URL eksplisit | `http://localhost:8402/?layout=arch` |
| Kembali ke classic | `?layout=classic` atau tombol **CLASSIC** di command bar |
| Persist | `PulseLayout.set()` → `localStorage['fios_layout']` |
| Tombol penemuan | **▦ ARCH** disuntikkan ke sidebar layout classic (tanpa ubah markup) |

Sejak FIOS 2.0 layout Arch adalah **default**; layout klasik tetap utuh dan dapat
dibuka kapan saja. `index.html` produksi hanya ditambah blok `<link>`/`<script>`
(±32 baris) + 1 opsi tema di drawer.

### 1a. Aturan default tema

Default tema **mengikuti layout**: Arch → `slate`, Classic → `neon`.

Pilihan pengguna ditandai eksplisit di `localStorage['fios_theme_explicit']`
(setiap kali tombol TEMA atau dropdown Settings dipakai) dan **selalu menang**
di layout mana pun. Bila pengguna belum pernah memilih, nilai `fios_theme`
yang hanya hasil default otomatis tidak dianggap sebagai pilihan, sehingga
perpindahan layout tetap membawa tema default yang sesuai.

Reset ke default otomatis: `PulseTheme.clearExplicit()`.

---

## 2. Struktur 3 Zona (Zero-Scroll, 100vh)

```
┌──────────────────────────────────────────────────────────────────────┐
│ COMMAND BAR 38px   FIOS · [TERMINAL|MULTI-TF]   TF   SCREENER   tools│
├────────────┬───────────────────────────────────────┬─────────────────┤
│ WATCHLIST  │ ASSET HEADER (ticker · sektor · harga)│ KEPUTUSAN       │
│ RAIL       ├───────────────────────────────────────┤ 5-DETIK         │
│ 205px      │ INDIKATOR 4×2 (8 chip)                │ plan · verdict  │
│            ├───────────────────────────────────────┤                 │
│            │ TELEMETRI 6-KOLOM                     │ LEVEL EKSEKUSI  │
│            ├───────────────────────────────────────┤ (entry/SL/TP)   │
│            │ HUD OHLCV                             │                 │
│            ├───────────────────────────────────────┤ POSITION &      │
│            │ CHART (LightweightCharts, existing)    │ RISK SIZING     │
├────────────┴───────────────────────────────────────┴─────────────────┤
│ FOOTER 24px  hotkeys · feed status                                   │
└──────────────────────────────────────────────────────────────────────┘
```

Catatan: panel kanan (dock, 315px / 280px di layar sedang) berisi **satu slot
aktif** — `decision` (default) bergantian dengan `screener`. Tombol `SCREENER`
di command bar (hotkey `s`) mengganti isi dock; chart di tengah tidak berpindah
halaman dan lebar dock tidak berubah. Tab bawah hanya `TERMINAL | MULTI-TF`.

---

## 3. Token Contract

Layout `arch` **tidak** mendefinisikan warna baru sendiri. `css/arch/tokens.css`
memetakan token tema aktif (`themes.css` / `themes-slate.css`) ke nama
arsitektural:

```
--canvas      ← --bg-outer        --tx-primary ← --text-main
--panel       ← --bg-card         --tx-body    ← --text-muted
--elevated    ← --bg-card-hover   --tx-muted   ← --text-dim
--grid-line   ← --border-color    --chartreuse ← --accent
--pos/--neg/--warn ← --profit/--loss/--warning
```

Konsekuensi: **toggle tema existing tetap berlaku di layout arch** (4 profil:
`neon`, `yellow`, `earthy`, `slate`).

### Profil baru `slate` (tema FIOS 2.0)

| Peran | Hex |
|---|---|
| canvas / surface / elevated | `#0B0D10` / `#101318` / `#161A22` |
| grid line / focus | `#1E222B` / `#2D3442` |
| text primary / body / muted | `#E6EAF0` / `#D1D6DF` / `#7E8694` |
| accent (chartreuse) | `#D4F34A` |
| positive / negative / warning | `#34D399` / `#F87171` / `#FBBF24` |
| radius arsitektural | `2px` |

Warna indikator arsitektural **mengikuti legenda produksi** agar chip tidak
berbohong terhadap garis di chart: `EMA21 #38bdf8`, `EMA50 #f0883e`,
`BB1 rgba(255,255,255,.55)` (putus-putus + zona tipis),
`BB2 #fbbf24`, `RSI #f97316`, `OBV #38bdf8`, `VPD #22d3ee`,
`KALMAN #8B5CF6`.

**Kalman = `#8B5CF6`** (ungu gelap matte, bukan neon) menggantikan warna teal
chip Flow lama — sesuai larangan kartu/aksen neon ungu `AGENTS.md §6`.
Warna yang sama dipakai garis fair value di chart dan garis Kalman di panel
MULTI-TF, sehingga chip tidak pernah berbohong terhadap visualisasi dan garis
mudah dibedakan dari candle hijau/merah maupun garis cyan.

---

## 4. Peta Adaptasi Teknikal

| Elemen Design 2 | Modul existing yang dipakai ulang |
|---|---|
| Candle ↔ Heikin Ashi | `chart-mode.js` → `setChartMode()` |
| Sumber Indikator Aktual ↔ HA | `chart-mode.js` → `setIndicatorSource()` |
| 8 chip indikator | `chart.js` → `toggleIndicator()` (chip Flow diganti `KALMAN`); LEVELS → `plan-overlay.js` → `applyPlanOverlay()` |
| Timeframe 4H/1M/3M/6M/1Y | `chart.js` → `.tf-btn[data-period]`, `loadStockData()` |
| MULTI-TF 5m/15m/4H/1W | `js/arch/multitf.js` → `/api/history` (deret `kalman` dari server); garis harga + Kalman, sumbu waktu awal/tengah/akhir, badge BULLISH/BEARISH; 1W = candle mingguan (W1) |
| Chart | `chart.js` → LightweightCharts di `#chart-container` |
| Telemetri 6 kolom | `getOrchestratorData()` (`.dow`, `.verdict`) + `detectOBVDivergence()` / `detectVPDivergence()` — **selalu tampil, tanpa toggle**; markup & CSS identik |
| Decision 5-detik | `plan-overlay.js` (`.plan`, `.verdict`, `.kalman_atr`) |
| Position & Risk Sizing | `js/arch/position-size.js` (modul baru, mengonsumsi `.plan`) |
| Watchlist rail | `orchestrator.js` → `selectQuickStock()` |
| Screener tab | `screener.js` → `loadScreenerMatrix()` + `#screener-matrix-card` |
| Command palette | `commands.js` → `toggleCommandPalette()` |
| Vision / Backup | `#vision-btn` / `/api/backup-github` |

Yang **tidak** dipakai: renderer SVG mandiri, dataset `STOCKS` sintetis,
generator ticker berbasis hash, dan Tailwind CDN.

---

## 5. Larangan

* Tidak ada angka pasar hardcoded di layout arch.
* Tidak ada perhitungan indikator/level baru di layout arch. Deret Kalman yang
  digambar di chart dan MULTI-TF dihitung sekali di server
  (`pulse/core/analysis/kalman.py` → `/api/history.kalman`), bukan di modul arch.
* Tidak ada `#chart-container` kedua (node asli dipindah, bukan dikloning).
* Tidak ada neon ungu (`AGENTS.md §6`).
* Tidak ada file >300 baris (`AGENTS.md` / `.clinerules`).
