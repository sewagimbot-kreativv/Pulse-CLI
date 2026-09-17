# FIOS Screener Engine — Framework Architecture (v2)

> **Status:** Revisi menyeluruh dari framework.md lama. `moneyflow.md` dijadikan
> sumber kebenaran untuk lapisan bandarmologi. Seluruh kriteria di bawah sudah
> disesuaikan dengan perilaku aktual `dowtheory.py` dan realita sumber data
> (Stockbit scraper EOD, yfinance, LLM web search) — bukan lagi kriteria
> aspirasional yang belum tentu bisa dipenuhi.

FIOS (Financial Intelligence & Order-flow System) adalah *screener engine*
berbasis **Dow Theory Market Phase**, sekarang diperkaya lapisan
**bandarmologi 5-fase** dari `moneyflow.md`. FIOS mendeteksi fase alami
siklus pasar — akumulasi senyap, pegas tertekan, tren naik, distribusi,
sampai panic/markdown — dengan prioritas: **pakai data broker EOD kalau ada,
fallback ke proxy OHLCV kalau tidak ada, jangan pernah bergantung ke LLM
search untuk keputusan kuantitatif.**

---

## 0. Prinsip Desain

1. **Realisme data di atas kelengkapan konsep.** Modul yang butuh data yang
   tidak reliably tersedia dari setup kita (Stockbit scraper + yfinance)
   tidak boleh jadi *hard gate* — kalau gagal, seluruh fase jadi buta untuk
   ticker itu.
2. **Broker flow diprioritaskan saat tersedia, tapi selalu opsional.** Data
   broker cuma update end-of-day, jadi dicek sekali per hari sebagai sinyal
   utama; kalau tidak ada, sistem harus tetap bisa jalan pakai proxy OHLCV.
3. **LLM web search tidak pernah gating.** Hasilnya terlalu tidak
   lengkap/tidak konsisten untuk threshold kuantitatif apa pun.
4. **Threshold fixed itu berbahaya di IDX.** Saham blue-chip likuid dan
   saham lapis 3/gorengan tidak boleh diukur pakai angka yang sama.

---

## 1. Tier Keandalan Data

| Tier | Sumber | Sifat dalam Pipeline | Contoh Modul |
| :--- | :--- | :--- | :--- |
| **A — Always-on** | yfinance OHLCV | Wajib, boleh jadi *hard gate* | OBV/A-D divergence, Near Resistance, PANIC_MARKDOWN, RSI/MACD/SMA/Volume Ratio, SAPTA (compression/squeeze/absorption) |
| **B — Broker EOD (Stockbit)** | Scraper, update akhir hari saja | *Additive/confidence booster* — WAJIB graceful degradation | `broker_net_position`, `foreign_flow_status` |
| **C — Deep-dive per ticker** | Scraper tick/order-book | HANYA di tampilan detail satu saham, TIDAK dipakai bulk screener | `lot_size_ratio`, `bid_ask_absorption` |
| **D — LLM/web search** | Pencarian internet | Konteks/catatan saja, TIDAK PERNAH gating fase | ringkasan katalis berita |

---

## 2. Alur Evaluasi Money-Flow (Priority Cascade) — Inti Utama

Sebelum masuk kriteria teknikal per-fase (Bagian 4–8), FIOS mengevaluasi
sinyal *money-flow* dengan urutan prioritas berikut untuk tiap ticker:

```
STEP 1 — Broker Flow Check (Tier B, EOD)
  └─ Kalau data broker Stockbit tersedia & fresh (bukan stale) untuk ticker ini:
       pakai broker_net_position + foreign_flow_status sebagai sinyal
       money-flow utama.

STEP 2 — Fallback OHLCV (Tier A, kalau Step 1 kosong/gagal/stale)
  └─ obv_ad_divergence   → proxy pengganti broker flow untuk Accumulation/Distribution
  └─ near_resistance     → proxy untuk kesiapan Pre-Markup
  └─ panic_markdown_check→ dicek independen, prioritas tertinggi (lihat §7)

STEP 3 — Lapisan Teknikal Umum (existing)
  └─ SAPTA: compression, bb_squeeze, absorption, anti_distribution
  └─ Screener: RSI, MACD, SMA20/50, volume_ratio
```

Urutan evaluasi fase di `_evaluate_phase` yang disarankan (beda dari kode
lama yang mengevaluasi Distribution duluan tanpa cek Panic sama sekali):

1. **PANIC_MARKDOWN** — dicek paling awal. Alasan: kode lama tidak punya
   fase ini, sehingga saham yang sedang crash jatuh ke `UNKNOWN` dan
   **hilang dari hasil screener** (`scan_market` men-skip `UNKNOWN`). Ini
   bug perilaku nyata, bukan cuma gap dokumentasi.
2. **DISTRIBUTION** — logika existing (`has_false_breakout OR (is_extended
   AND rsi>70)`), diperkaya broker net-sell/OBV bearish divergence sebagai
   *confidence booster* (bukan trigger baru).
3. **EARLY_MARKUP / PRE_MARKUP** — logika existing, ditambah `near_resistance`
   sebagai syarat baru (lihat §5), plus broker/OBV sebagai confidence.
4. **MARKUP** — logika existing dipertahankan (lihat §6 soal kontradiksi
   angka yang belum diresolusi).
5. **ACCUMULATION** — logika existing, dengan `broker_net_position=BULLISH`
   ATAU `obv_ad_divergence=positive` (kalau broker kosong) menggantikan
   `BrokerFlowModule` yang di dokumen lama ditulis seolah wajib.

---

## 3. Fase 1 — Accumulation (revisi)

**Tujuan User:** Kandidat awal *Position Trading*. **Status FIOS:** `WATCHLIST`

**Core Triggers (Tier A, wajib):**
* `SupplyAbsorptionModule` = **TRUE**
* `AntiDistributionModule` = **TRUE** (bukti sehat positif, bukan sekadar "belum gagal")
* `Volume` < rata-rata (`vol_ratio < 1.0`, disesuaikan per liquidity tier — §9)
* `RSI` < 60

**Confirmation (additive score, TIDAK menggagalkan klasifikasi kalau kosong):**
* Broker net-buy (Tier B) kalau data Stockbit EOD tersedia & fresh
* **Fallback:** OBV/A-D Line divergence positif (Tier A) kalau broker kosong

> Perubahan dari dokumen lama: `BrokerFlowModule = BULLISH` **bukan lagi
> AND-gate**. Kalau scraper gagal/rate-limited/layout berubah — yang pasti
> akan terjadi — fase Accumulation tetap bisa terklasifikasi lewat OBV
> divergence sebagai fallback, alih-alih membuat ticker itu buta total.

---

## 4. Fase 2 — Pre-Markup (revisi)

**Tujuan User:** Entry risiko terendah (*Swing Trading*). **Status FIOS:**
`LOW-RISK ENTRY` / `PRE_MARKUP` (SAPTA Score ≥ 80)

**Core Triggers:**
* `CompressionModule` = **TRUE**
* `BBSqueezeModule` = **TRUE**
* **`Near Resistance` = TRUE** — sebelumnya cuma didokumentasikan tanpa
  implementasi nyata. Sekarang dihitung murni dari OHLCV (Tier A): pivot
  high / rolling swing-high N-hari terakhir. Tidak butuh data tambahan apa
  pun, jadi prioritas quick-win.
* Volume *dry up* sebelum breakout

**Syarat tambahan (memperbaiki celah urutan evaluasi):** Pre-Markup hanya
valid kalau akumulasi sudah "matang" — jangan sampai compression yang
muncul di *tengah* proses akumulasi (bukan di ujungnya) langsung dilabeli
"siap breakout, low risk". Ini kontradiksi nyata di kode lama: Pre-Markup
dicek sebelum Accumulation, jadi bisa salah label kalau squeeze muncul
dini.

---

## 5. Fase 2.5 — Early Markup (BARU — resmi didokumentasikan)

Fase ini sudah ada di `dowtheory.py` (`DowPhase.EARLY_MARKUP`) tapi tidak
pernah tercatat di dokumen manapun. Bukan fase Dow Theory/Wyckoff klasik —
murni state "dua sumber sinyal belum sepakat":

* SAPTA masih menandai status Pre-Markup/Compression, **TAPI**
* Price-action screener sudah penuhi syarat penuh Markup (price>SMA20>SMA50,
  MACD bullish, volume_ratio>1.2, RSI<70)

**Status FIOS:** `CONFIRM FIRST (PARTIAL SIZE)` — entry ukuran kecil dulu,
tunggu 1-2 candle konfirmasi sebelum full-size.

---

## 6. Fase 3 — Markup (dipertahankan, ada kontradiksi belum diresolusi)

**Core Triggers (state saat ini di kode, dipertahankan sebagai source of
truth):**
* `Price` > `SMA20` > `SMA50`
* `MACD` bullish (state `macd > macd_signal`, **bukan** event crossover
  diskrit)
* `Volume Ratio` > **1.2x** rata-rata
* `RSI` < **70** (tanpa batas bawah)

> **Kontradiksi dengan dokumen lama (belum diresolusi — lihat Backlog §11):**
> dokumen lama menulis volume >1.5x dan RSI band 50–65. Nilai kode saat ini
> dipertahankan apa adanya karena mengubah angka tanpa backtest berisiko
> sama seperti `PENALTY_SCORE_THRESHOLD` yang sudah ditandai di kode sendiri
> perlu tuning — jangan mengunci angka baru tanpa data historis.

---

## 7. Fase 4 — Distribution (revisi, koreksi kontradiksi utama)

**Trigger aktual (bukan lagi sesuai dokumen lama):**
```
has_false_breakout OR (is_extended AND RSI > 70)
```
`AntiDistributionModule = FALSE` **sendirian bukan lagi trigger valid.**
Ini perubahan paling penting dari dokumen lama: "belum lolos check sehat"
≠ "terbukti distribusi" — bisa juga netral (belum ada konfirmasi apa pun).

**Perbaikan yang diusulkan (Tier A, tidak butuh scraper — prioritas
tinggi karena dokumen lama sudah menyiratkan ini):**
* Tambahkan syarat volume tinggi/spike bersamaan dengan RSI>70 — ini
  persis pola *churning* yang dijelaskan `moneyflow.md` Fase 3 (volume
  tinggi, harga stagnan = sinyal distribusi klasik). Kode saat ini
  `is_extended and rsi > 70` sama sekali tidak mengecek volume.
* Threshold ekstensi 15% dari SMA20 perlu disesuaikan per liquidity tier
  (§9) — 15% adalah noise harian biasa untuk saham lapis 3.

**Confirmation (Tier B, additive):** broker net-sell / foreign outflow
kalau data Stockbit tersedia.

---

## 8. Fase 5 — Panic / Markdown (BARU — mengisi gap `moneyflow.md` §6)

**Prioritas implementasi tertinggi**: murni Tier A (yfinance saja, tidak
butuh scraper sama sekali) dan memperbaiki bug nyata — saat ini saham yang
sedang crash jatuh ke `UNKNOWN` dan hilang total dari hasil screener.

**Core Triggers:**
* Breakdown struktural (harga tembus support/lower-low signifikan,
  sequence higher-high/higher-low rusak jadi lower-low/lower-high)
* `RSI` < 30 (oversold ekstrem)
* Volume climax (`vol_ratio` jauh di atas rata-rata bersamaan dengan price
  collapse — signature capitulation)

**Urutan evaluasi:** dicek **paling awal**, sebelum Distribution, supaya
saham yang sedang capitulation tidak lolos ke fase lain atau hilang ke
`UNKNOWN`.

**Status FIOS:** `PANIC / DO NOT CATCH FALLING KNIFE`

**Pesan FIOS:** *"Sedang crash/capitulation. Jangan tangkap pisau jatuh —
tunggu tanda stabilisasi (volume climax mereda, RSI mulai naik dari
oversold) sebelum masuk watchlist Accumulation."*

---

## 9. Tiering Likuiditas untuk Threshold (BARU)

Bucket ticker berdasarkan rata-rata nilai transaksi harian (`close *
volume`, rolling — 100% bisa dihitung dari yfinance saja, tidak butuh data
tambahan):

| Tier Likuiditas | Karakteristik | Implikasi Threshold |
| :--- | :--- | :--- |
| Blue-chip (mis. LQ45-ish) | Volume/value harian tinggi & stabil | Threshold volume-ratio & ekstensi SMA bisa lebih ketat — pergerakan besar lebih bermakna |
| Mid-cap | Volume moderat, kadang spike | Threshold menengah |
| Small-cap / gorengan | Volume rendah, gap 15%+ intraday bukan hal aneh | Threshold volume-ratio & ekstensi SMA harus dilonggarkan, atau butuh syarat tambahan (mis. minimum nilai transaksi absolut) supaya tidak banjir false-positive |

> Angka pasti per tier **belum ditentukan** — perlu riset distribusi
> volume/value historis lintas tier IDX dulu sebelum dikunci. Masuk
> backlog (§11), jangan menebak angka.

---

## 10. Field `data_completeness` (BARU)

Ditambahkan ke `MarketPhaseResult` supaya user tahu kekuatan sinyal per
ticker (karena kelengkapan data Stockbit tidak seragam — blue-chip
biasanya lebih lengkap dibanding saham lapis 3):

| Nilai | Arti |
| :--- | :--- |
| `FULL` | Broker EOD + teknikal sejalan/dicek keduanya |
| `TECHNICAL_ONLY` | Data broker kosong/gagal scrape — klasifikasi murni fallback OHLCV (§2 Step 2) |
| `STALE_BROKER` | Data broker ada tapi lebih tua dari N hari — downgrade confidence |

Ditampilkan di report/UI, mis.: *"PRE_MARKUP (Technical Only — belum ada
konfirmasi broker)"*.

---

## 11. Status Modul Bandarmologi (gabungan revisi dari `moneyflow.md` §6)

| Modul | Status | Rasional |
| :--- | :--- | :--- |
| `obv_divergence` (OBV/A-D Line) | **Bulk screener — Tier A wajib** | Murni OHLCV, tidak butuh scraper, indikator money-flow terkuat yang bisa langsung diimplementasi |
| `broker_net_position` | **Bulk screener — additive/Tier B** | EOD only, graceful degradation wajib |
| `foreign_flow_status` | **Bulk screener — additive/Tier B** | Sama seperti broker_net_position |
| `lot_size_ratio` | **Per-ticker detail only** | Butuh tick data granular — scraping massal untuk ratusan ticker tiap scan terlalu rapuh/lambat |
| `bid_ask_absorption` | **Per-ticker detail only / kandidat drop** | Butuh data L2 real-time yang kemungkinan besar tidak terekspos untuk scraping massal di Stockbit |

---

## 12. LLM / Web Search — Aturan Pemakaian (ditegaskan)

* **Tidak pernah** jadi boolean gating untuk fase apa pun.
* Kalau dipakai: taruh sebagai field/catatan konteks terpisah (mis.
  ringkasan katalis berita), dilabeli eksplisit **"belum terverifikasi"**,
  ditampilkan berdampingan dengan hasil fase — tidak pernah memengaruhi
  klasifikasi.

---

## 13. Matriks Hirarki Tier Screener (dipertahankan)

| Tier | Kategori | Deskripsi & Fokus Preset |
| :--- | :--- | :--- |
| **Tier 1 — Wajib** | *Core Market Phase* | Pre-Markup, Before the Crowd, Breakout Ready, Confirmed Breakout, Accumulation, Compression → Expansion, **Panic/Markdown (baru)** |
| **Tier 2 — Valuable** | *Themes & Fundamentals* | Growth + Momentum, Value + Momentum, Smart Money + Fundamental, Early Trend Reversal |
| **Tier 3 — Risk Mgmt** | *Avoidance & Warning* | Too Late/Extended, Distribution/False Breakout, **Panic — Falling Knife (baru)** |

---

## 14. Backlog Terbuka (Belum Diresolusi — jangan asal kunci angka)

1. RSI band Markup: 50–65 (dokumen lama) vs `<70` (kode aktual) — perlu
   backtest sebelum dipilih satu.
2. Volume spike Markup: `>1.5x` (dokumen lama) vs `>1.2x` (kode aktual) —
   sama, perlu backtest.
3. `PENALTY_SCORE_THRESHOLD = 1.0` — sudah ditandai di kode sendiri perlu
   tuning berdasarkan distribusi `penalty_score` riil.
4. Angka threshold per liquidity tier (§9) — belum ada, perlu riset
   distribusi volume/value historis IDX per tier dulu.
5. Definisi presisi "fresh" vs "stale" untuk data broker EOD (§10) — berapa
   hari sebelum broker data dianggap stale? Belum ditentukan.

---

## 15. UI/UX Messaging Guidelines (dipertahankan + tambahan)

* **Accumulation:** *"Terdeteksi akumulasi senyap. Smart money sedang
  bekerja, belum waktunya masuk."*
* **Pre-Markup:** *"Pegas tertekan maksimal. Kopinya sedang naik kelas dan
  siap breakout. Low Risk."*
* **Early Markup:** *"Sinyal belum sepakat — struktur mirip Markup tapi
  SAPTA belum konfirmasi. Entry ukuran kecil dulu."*
* **Markup:** *"Tren terkonfirmasi dengan volume solid. Momentum masih
  sehat."*
* **Distribution:** *"Sudah jalan terlalu jauh. Tanda distribusi mulai
  terlihat. Rawan False Breakout."*
* **Panic/Markdown (baru):** *"Sedang crash/capitulation. Jangan tangkap
  pisau jatuh."*
* **Tambahan saat `data_completeness = TECHNICAL_ONLY`:** tempelkan sufiks
  *"(belum ada konfirmasi broker/asing — sinyal murni teknikal)"* di semua
  pesan di atas.
