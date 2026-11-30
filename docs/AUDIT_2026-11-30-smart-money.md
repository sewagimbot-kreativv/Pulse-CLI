# Audit Smart Money `0.0` & Regresi Orchestrator — 30 November 2026

Source of truth: `python -m pulse.web.server` → `http://localhost:8402`
(PID 36192, CWD `/Users/alindyasaputra/Developer/Pulse_Bot/Pulse-CLI`).
Log proses aktif: `/private/tmp/fios_web_restart3.log`.

## Temuan

### T1 — Token Stockbit tidak kedaluwarsa
`data/stockbit/secrets.json` dan `.env` berisi token identik, diverifikasi
30 Nov 10:22 WIB. Klaim JWT `exp` = 1 Des 2026 09:52 WIB (≈16 jam tersisa
saat audit). `GET /api/settings`: `has_token: true`, `is_valid: true`,
`hours_remaining: 16.29`, fingerprint `eyJhbG...E5Yg`. Tidak ada satu pun
`Token expired!` / `TOKEN_REJECTED` / HTTP 401 dari `exodus.stockbit.com`
di log aktif. Hipotesis "key expired" **gugur**.

### T2 — Suffix `.JK` bocor ke endpoint Stockbit
Rantai: `#symbol-display` = `BBTN.JK` → `telemetry.js:160` →
`orchestrator.js:182` → `/api/v2/ticker-orchestrate?ticker=BBTN.JK` →
`orchestrator.py:408` → `BandarmologyEngine.analyze('BBTN.JK')` →
`FlowTracker.fetch_historical` → `/marketdetectors/BBTN.JK` → kosong.
Log: `Fetched 0 days of broker data for BBTN.JK` dan
`No broker data found for BBTN.JK` (17:26). Semua ticker bersuffix `.JK`
menghasilkan 0 hari; ticker polos (`BBTN`, `DEWA`, `CMRY`, `BINA`, `MIKA`)
menghasilkan 10 hari.

### T3 — `0.0` berarti "tanpa data", bukan net buy nol
`bm_res = None` → `orchestrator.py:658-663` mengirim `smart_money_net: 0.0`
dan `foreign_net: 0.0` dengan `data_availability: TECHNICAL_ONLY`.
`telemetry.js:102-108` `fmtFlow(0)` merender `Net Buy Rp 0.0M`, padahal
kartu PROVENANCE berkata "Broker belum tersedia".

### T4 — Data CC kemarin sebenarnya ada
Cache `sb_bs_BBTN_2026-11-27` (tersimpan 30 Nov 14:11) berisi
`CC Mandiri Sekuritas net +Rp 6.255.684.500` sebagai pembeli tunggal
terbesar; `AK +682,7M`, `ZP +198,1M`, `BK −1.616,2M`.

### T5 — Definisi Smart Money mengecualikan CC
`flow_tracker.py:105` hanya menjumlahkan profil `SMART_MONEY_FOREIGN`
(`AK, BK, ZP, YU, AI, RX, KZ, CS, MS, BB, ML`). `CC` masuk
`LOCAL_INSTITUTIONAL` (`broker_profiles.py:98`). Rekomputasi 27 Nov:
`smart_money_net = −Rp 735.379.500`,
`local_inst_net = +Rp 5.667.854.500`,
`foreign_net = −Rp 735.379.500`.

### T6 — Satu kegagalan hari ini membuang 10 hari EOD
`stockbit.py:846-887` memulai loop dari tanggal hari ini; `401/403`
langsung `break` sebelum cache hari-hari lampau dibaca.

### T7 — Agregat institusi 10 hari justru positif
Dari 18 entri cache BBTN: `total_smart_money_net −Rp 6,17B`,
`total_local_inst_net +Rp 37,86B` → `institutional_net +Rp 31,68B`.

### T8 — Status `locked: false` menyesatkan
`LOCK_VERIFY_MAX_AGE_S = 1800` membuat `verified_at` 10:22 dianggap
`VERIFY_STALE` pada 17:34. Ini hanya status Settings dan tidak meng-gate
fetch broker.

## Regresi berikutnya: "Orchestrator belum merespons"
Server **tidak mati**: `GET /api/health` → `ok: true`. Probe langsung:
- `?ticker=BBTN` → `success: true`, `FULL`, `smart_money_net −11,46B`,
  `bandarmology` ada, `data_verified: true`.
- `?ticker=BBTN.JK` → `success: true`, `TECHNICAL_ONLY`, semua flow `0.0`,
  `data_verified: false`.

Penyebab panel kosong: `orchestrator.js` meng-cache promise yang gagal
(`{success:false}` akibat rate-limit Yahoo sesaat) dan tidak pernah
menghapusnya, sehingga semua konsumen (`decision.js`, `telemetry.js`,
`chart.js`) terus menerima payload gagal sampai hard refresh.
`server.py` juga membalas exception dengan `success:false` tanpa payload
terakhir. Log dipenuhi `429 Too Many Requests` / `401 Invalid Crumb`
dari **Yahoo Finance** (OHLC/fundamentals), bukan Stockbit.

## Keputusan perbaikan
1. Satu fungsi `normalize_broker_ticker()` dipakai di batas Stockbit dan di
   `BandarmologyEngine.analyze()` (Calculate Once), sehingga `BBTN` dan
   `BBTN.JK` memakai satu RAM cache entry yang sama.
2. `401/403/429/5xx` tidak lagi membuang cache EOD; `network_blocked`
   menghentikan request jaringan lanjutan tetapi tetap membaca `sb_bs_*`.
3. Modul baru `pulse/core/analysis/dow/telemetry_contract.py` menghasilkan
   payload `dow`: flow = `null` saat `TECHNICAL_ONLY`, plus
   `local_inst_net`, `institutional_net`, dan `latest_eod`.
   `smart_money_net` tetap big fund asing agar kontrak `decision_gate`
   tidak berubah.
4. UI: `fmtFlow(null)` → `—`; kartu SMART MONEY menampilkan
   `institutional_net` (CC ikut terhitung); deskripsi menyebut "10 hari EOD".
5. Frontend: buang suffix `.JK` sebelum orchestrate, hapus entri cache yang
   gagal agar retry dapat terjadi kembali, dan `smfi` null-safe.
6. Server: stale fallback (`stale: true`, `degraded: true`, `warning`),
   `?refresh=true` tetap menampilkan error asli.
7. `LOCK_VERIFY_MAX_AGE_S` → 24 jam (env-configurable).
