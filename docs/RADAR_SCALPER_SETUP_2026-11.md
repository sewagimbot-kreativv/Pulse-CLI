# Radar Scalper 1-Day — Setup Audit & Implementation Contract (2026-11)

> Dokumen ini menyimpan hasil audit dan kontrak implementasi Radar Scalper
> fokus **long / buy 1-day**. Engine yang dipakai adalah engine yang sudah ada:
> `TechnicalAnalyzer`, `build_mtf_context`, `build_regime_context`,
> `calculate_kalman_atr_corridor`, bandarmology, dan trading plan.
> Tidak ada indikator baru yang dihitung ulang di radar.

## 1. Masalah utama hasil audit

1. UI membuka Radar dengan preset **Watchlist Utama**. Delapan ticker di preset itu
   semuanya masuk `SLUGGISH_BIG_CAPS`, sehingga nyaris seluruh kandidat gugur oleh
   guardrail spread 4% / change 4.5% (`server.py:1277-1286`,
   `scalper_radar.py:81-83,191-196`).
2. Fallback radar tidak pernah jalan saat matrix mengembalikan `[]`, karena
   syaratnya `candidate_snapshots is None` (`scalper_radar.py:282`).
3. Radar memakai `relative_volume_10d_calc` sebagai `rel_vol`, bukan rasio
   volume terhadap MA20 (`market_scanner.py:196,249`). Ambang 2.0x hanya bonus
   skor, bukan filter.
4. Engine MTF 15m/4h sudah ada (`mtf.py:236-275`) dan dipakai funnel
   (`screener_funnel.py:188-197`), tetapi belum dipanggil radar.
5. `churning_warning` (Kalman) dan `symmetric_crossing_detected` (bandarmology)
   sudah tersedia, tetapi belum jadi guardrail radar.
6. Timeout UI 15 detik terlalu pendek untuk radar yang memanggil orchestrator
   dan bandarmology (`screener.js:700`).

## 2. Setup awal wajib (Stage 0)

| Rule | Perlakuan | Sumber engine |
|---|---|---|
| IHSG > Kalman | Setup ideal | `regime.ihsg_below_kalman` dari `build_regime_context()` |
| IHSG < Kalman, saham `change > 1%` dan `price > VWAP` | **LANJUT + WARNING**, bukan veto | `regime`, `plan.vwap` |
| Volume Today > 2 x Volume MA20 | Hard filter | `plan.volume_ratio` (`technical.py:190-193`) |
| Value Today >= 100M | Hard floor absolut; filter likuiditas dinamis tetap berlaku | `value_traded` snapshot |
| Current Price > VWAP | Hard filter untuk BUY | `plan.vwap` (`technical.py:195-205`) |

Catatan: `ihsg_change < -0.5%` di `docs/edge_calibration.md:98` tetap dipakai
sebagai label kalibrasi, **bukan gate penolakan**.

### Sumber universe

Screener tidak lagi hanya mengambil komponen preset/watchlist. Setiap preset
menggabungkan universe asal dengan hasil
`MarketUniverseScanner.fetch_volume_surge_20d()`: TradingView dipakai sebagai
prefilter likuid/relative-volume, lalu rasio `Volume Today / Volume MA20`
dikonfirmasi dari OHLCV harian `YFinanceFetcher`. Kode yang sama di universe
utama di-*enrich* dengan rasio 20D, bukan dianggap duplikat. Field yang
diteruskan: `volume_ratio_20d`, `rel_vol`, dan `source`.

## 3. Pipeline final

```text
Stage 0 Setup awal
  -> Stage 1 Filter matematika existing (spread, ARA/ARB, tick, big cap)
  -> Stage 2 Engine confirmation (volume 2x MA20, VWAP, MTF 15m/4h,
     pullback atau golden cross 15m)
  -> Stage 3 Anti-churning (Kalman churning, symmetric crossing, no-progress)
  -> Stage 4 Bandarmology / whale verdict
  -> Stage 5 Execution plan LONG tick-valid (entry, SL, TP, R:R)
  -> BUY hanya bila lolos; selain itu tidak ditampilkan sebagai rekomendasi beli.
```

### Definisi operasional

- **Pullback**: `pullback.is_healthy` dari TechnicalAnalyzer atau status pullback
  pada plan, dengan 15m tidak BEAR.
- **Golden cross jk pendek**: Kalman estimate crossing di atas EMA21 pada 15m
  dalam 3 bar terakhir, memakai `KalmanFilter1D` yang sama dengan chart
  (`chart-markers.js`: `diff = kalman - ema21`, GC saat `diff` menembus nol).
- **MTF**: konteks 15m operasional, 4h konfirmasi (`resample_4h` dari 16 bar
  15m), 1d konteks. `context_penalty > 1` gugur.
- **Churning**: `kalman_atr.churning_warning`,
  `whale.symmetric_crossing_detected`, atau volume 15m naik tetapi harga tidak
  progress (> 0.3%) dalam 6 bar terakhir.
- **Regime warning**: bila IHSG di bawah Kalman tetapi saham relatif kuat,
  tetap BUY dengan sizing 30%, TP cap 2.5%, dan warning tampil di UI.

## 4. Kontrak payload tambahan

```json
{
  "setup_rules": ["IHSG>MA; fallback warning", "Vol>2xMA20", "Value>=100M", "Price>VWAP"],
  "funnel": {"setup_rules": [], "math_candidates": 200, "engine_pass": 1, "rejected": {"volume_lt_2x_ma20": 1}},
  "universe_fallback": false,
  "ihsg_below_kalman": false,
  "regime_warning": null,
  "signal_type": "PULLBACK_15M|GC_15M",
  "engine": {"volume_ratio": 2.31, "vwap": 1230, "mtf_trend": "BULL", "context_penalty": 0},
  "execution": {"entry": 1250, "target": 1280, "cut_loss": 1235, "rr": 2.0}
}
```

## 5. Validasi

- Unit: volume 2.0x lolos / 1.9x gugur; Harga <= VWAP gugur; fallback
  `candidate_snapshots=[]` tetap jalan; 4h+1d BEAR (penalty 2) gugur; GC 15m
  lolos; symmetric crossing gugur; IHSG di bawah Kalman + saham kuat tetap BUY
  dengan warning.
- Backend: `/api/screener/scalper-radar?preset=watchlist` wajib mengembalikan
  diagnostic counts walaupun 0 kandidat.
- Test: `.venv/bin/python -m pytest tests/test_core/test_analysis/test_scalper_radar_1day.py tests/test_core/test_analysis/test_mtf.py tests/test_web -q`.
- Patuh `AGENTS.md`: satu fetch per ticker per siklus, memakai memo
  `YFinanceFetcher` dan cache orchestrator yang sudah ada.
