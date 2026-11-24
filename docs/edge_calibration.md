# Kalibrasi Edge (Screener Funnel) — Hasil Pengukuran, Bukan Asumsi

Dokumen ini mencatat **hasil pengukuran** yang dipakai untuk mengubah default
`GAYA_SKALPING` dan `MIN_RR` di `pulse/core/screener_funnel.py`.

Semua angka di bawah diukur ulang dengan **metode tanpa look-ahead**: untuk setiap
titik waktu, hanya bar sampai titik itu yang dipakai (`d.iloc[:i+1]`), hasil diukur
dari bar **sesudahnya**.

- **Fee roundtrip IDX** yang diasumsikan: **0.4%** (broker ~0.15%/0.25% + levy).
- **Aturan ambiguitas**: bila TP dan SL tersentuh pada bar yang sama, sampel dibuang.
- Sumber harga: Yahoo Finance (`*.JK`), 15 ticker likuid (BBCA, BBRI, TLKM, ANTM,
  ADRO, MEDC, ICBP, INDF, KLBF, PGAS, BRIS, MDKA, INCO, SMGR, ASII).

---

## 1. Timeframe 15 menit (intraday) — fee tidak tertutup

Sampel **3.885 titik waktu**, horizon 26 bar (~1 hari) & 52 bar (~2 hari).

| Kelompok | Sampel | Hit (TP 2%/SL 1%) |
|---|---|---|
| `smc_pass` (gate SMC lolos) | 34 | **38.2%** |
| `other` (netral) | 2.920 | 35.3% |
| `extended` (harga >3% di atas EMA21 **dan** >2% di atas VWAP) | 40 | **20.0%** |

Grid TP/SL penuh (1.5%/1.0% … 6%/2%, horizon 26 & 52):

> **Tidak ada satu pun konfigurasi yang net-positif setelah fee 0.4%.**
> Gross terbaik hanya **+0.13%** (extended, TP 5%/SL 2.5%, h=52) → net **−0.27%**.

**Kesimpulan:** scalping 15m di saham big-cap IDX **kalah oleh fee**. Ini juga
membantah asumsi lama "TP +2%/SL −1% hit-rate ~70%" — pengukuran tanpa look-ahead
menunjukkan hit-rate 30–37%, bukan 70%. (Angka 70% kemungkinan berasal dari
evaluasi same-day atas sinyal yang dicatat setelah jam bursa tutup = look-ahead.)

Namun sinyal penting tetap berlaku: **entry "extended" intraday adalah kelompok
terburuk (20%)** → penalti `is_extended_peak` / `rsi >= 72` di `grade()` valid.

## 2. Timeframe harian (swing 1–10 hari) — ada profil positif

Sampel **8.060 titik waktu**, 20 ticker, periode 2 tahun.

| Kelompok | TP/SL | Horizon | n | Hit | Gross | **Net (fee 0.4%)** |
|---|---|---|---|---|---|---|
| `extended` | 8% / 4% | 10 hari | 418 | 40.9% | +0.909% | **+0.509%** |
| `extended` | 10% / 5% | 10 hari | 399 | 39.8% | +0.977% | **+0.577%** |
| `extended` | 8% / 4% | 5 hari | 366 | 39.3% | +0.721% | **+0.321%** |
| `extended` | 5% / 3% | 10 hari | 432 | 41.9% | +0.352% | −0.048% |
| `mid` | 5% / 3% | 10 hari | 2.945 | 39.7% | +0.173% | −0.227% |
| `pullback` | 3% / 2% | 10 hari | 3.972 | 41.0% | +0.049% | −0.351% |

Aturan identifikasi kelompok `extended` di daily: `close > EMA21 × 1.08`.

**Kesimpulan:** satu-satunya profil yang lolos biaya adalah **momentum kuat
dengan target asimetris & horizon 5–10 hari** (R:R 2.0). Semua konfigurasi
R:R < 2.0 net-negatif → `MIN_RR` global dinaikkan ke **2.0**.

## 3. Implikasi ke kode

- `GAYA_SKALPING["swing"]` ditambahkan: `min_rr 2.0`, `sl_pct 4.0`, `tp_pct 8.0`,
  `hold_days 10` — profil yang terukur positif.
- `GAYA_SKALPING["intraday"]` dipertahankan sebagai **screening**, dengan
  `net_edge` eksplisit menyatakan status negatif. Geometri (SL ≥ 3 tick, SL di
  bawah entry, TP ≥ 1.1R) tetap diperbaiki karena bug SL-di-atas-pasar adalah
  cacat teknis, lepas dari besar edge.
- Gate SMC (`evaluate_smc_gate`) dijalankan **soft** (bonus +12 / penalti −8),
  bukan veto. Alasannya terukur: pass-rate hanya **0.3%** dari 684 titik waktu
  (2/684), sehingga veto keras akan mengosongkan funnel setiap hari.
  Gate tetap berguna karena `smc_pass` (38.2%) mengalahkan `other` (35.3%) dan
  jauh mengalahkan `extended` (20.0%) pada TF 15m.

## 4. Cara mereproduksi

Skrip pengukuran bersifat *scratch* (tidak dikomit). Urutan yang dipakai:
unduh OHLCV → untuk tiap titik waktu bangun `hist = d.iloc[:i+1]` → klasifikasikan
kelompok (SMC gate / extended / other) → ukur `high`/`low` bar ke depan untuk
TP/SL → hitung `net = p·TP − (1−p)·SL − fee`.

**Ini bukan jaminan kinerja masa depan.** Sampel terbatas pada 2 tahun dan
20 ticker likuid; rezim pasar berubah. Angka ini dipakai untuk memilih default
yang *tidak* secara sistematis dirugikan oleh fee — bukan untuk menjanjikan profit.

## 5. Riset H+1 (Run 6 — belum dikalibrasi, bukan klaim edge)

Riset di atas menjawab horizon 5–10 hari (swing) dan 1 hari intraday. Produk juga
ditanya soal "naik hari ini atau besok", karena itu perlu label **H+1** eksplisit:

```
y_H+1      = 1 bila high[H+1] / close[H] − 1 ≥ k setelah fee 0,4% + slippage
return_H+1 = close[H+1] / close[H] − 1
```

Aturan pengukuran (point-in-time, tanpa look-ahead):
- fitur hanya memakai bar sampai `H`; label diambil dari bar `H+1`;
- `k` minimal 1,5% agar net after fee masih positif untuk TP 2% / SL 1%;
- dipisah per `regime_label` (BEAR/RANGE/BULL), `setup_id`, dan gaya;
- subsampel kritis: `ihsg_change < −0,5%` — di sinilah "jeli di regime bearish"
  diuji, bukan di rata-rata seluruh sampel.

Status saat ini: **belum ada angka H+1 yang terukur**. `expected_net` dan
`p_hit` di funnel masih memakai prior konservatif (0,35) yang digeser oleh
`flow_score`/`rs_z`. Jurnal Run 6 sekarang merekam `regime_label`, `setup_id`,
`flow_score`, `vpd_state`, `rs_z`, `below_kalman`, dan `ihsg_change_pct` supaya
kalibrasi H+1 bisa dilakukan setelah sampel memadai (n ≥ 100, OOS).

Kriteria terima: `expected_net > 0` pada subsampel bearish dengan n ≥ 100 dan
`precision@3` stabil di dua periode OOS. Bila tidak terpenuhi, engine harus
menampilkan "tidak ada setup layak" — bukan memaksa tiga rekomendasi.
