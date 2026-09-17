# Money Flow & Bandarmologi Framework — FIOS Engine

Dokumen ini menyusun logika bandarmologi 4-fase (gaya Wyckoff) sebagai referensi
konseptual untuk `DowTheoryScreener` di `dowtheory.py`. Isinya: posisi tiap pelaku
pasar per fase, siapa jual-siapa beli, dan cara studi teknikal membacanya lewat
price, volume, price action, market structure, dan indikator anomali alur dana.

---

## 1. Ringkasan Posisi Pelaku per Fase

| | 1. Akumulasi | 2. Partisipasi Publik (Markup) | 3. Distribusi | 4. Panic / Despair |
|---|---|---|---|---|
| **Bandar / Smart Money** | Net Buyer — serok diam-diam, order dipecah kecil-kecil | Hold, sedikit profit taking di awal reli | Net Seller — jual ke kekuatan reli (sell into strength) | Absent/observing — sudah keluar sejak fase 3, mulai intai untuk siklus akumulasi berikutnya |
| **Institusi Lokal** | Mulai masuk bertahap (value-based), volume moderat | Menambah posisi ikut tren (momentum/trend follower) | Mulai trim posisi, defensif | Defensif/keluar, sebagian ikut jual saat breakdown terkonfirmasi |
| **Retail** | Mostly absent — sisa panic selling terakhir dari cycle sebelumnya | Mulai masuk (FOMO), jumlah transaksi kecil meningkat tajam | Net Buyer — FOMO di harga tinggi, all-in, margin/leverage naik | Net Seller (forced) — panic selling, cut loss massal, margin call |
| **"Bandar" (pengendali)** | Akumulasi float sebanyak mungkin dengan harga rata-rata rendah | Markup harga bertahap untuk menarik partisipan lebih banyak | Distribusi float ke publik yang euforia | Sudah tidak aktif — supply sudah lepas ke tangan lemah (retail) |

> Catatan istilah: "bandar" dan "smart money" sering dianggap sama, tapi beda nuansa.
> Smart money = informed capital secara umum (bisa asing, bisa institusi). Bandar =
> pihak spesifik yang secara aktif mengendalikan supply-demand satu saham (kadang
> institusi lokal/grup tertentu dengan porsi float besar).

---

## 2. Fase 1 — Akumulasi

**Kondisi makro/sentimen:** bad news, pesimis, harga di titik jenuh bawah.

**Siapa jual:** sisa retail yang capitulation-selling final, bandar lama (cycle
sebelumnya) yang keluar rugi.

**Siapa beli:** bandar/smart money mulai serok, institusi lokal mulai masuk
bertahap.

### Cara teknikal membaca

- **Price** — sideways/basing range di level rendah multi-bulan/tahun; ada
  *spring* (harga sempat tembus support lalu direbut cepat — shakeout, jebak
  short seller).
- **Volume** — leg turun terakhir volumenya makin mengecil (selling exhaustion)
  → lalu ada lonjakan volume tanpa harga turun lebih jauh (climax/stopping
  volume) → disusul volume moderat konsisten saat sideways.
- **Price action** — candle dengan lower wick panjang di support
  (hammer/pin bar), range menyempit, tidak ada breakdown baru meski berita
  masih jelek (tanda absorpsi supply).
- **Market structure** — higher lows mulai terbentuk perlahan meski belum ada
  higher high jelas; range-bound; false breakdown yang cepat gagal.
- **Indikator anomali / alur dana:**
  - OBV / Accumulation-Distribution Line naik meski harga masih flat/turun →
    divergence positif, sinyal klasik akumulasi tersembunyi.
  - Broker summary: broker tertentu (asing/lokal besar) net buy konsisten
    meski harga stagnan.
  - Foreign flow mulai net buy meski index masih lemah.
  - Bid-ask imbalance: order book tebal di level support tertentu
    ("absorption wall") — sell order besar diserap tanpa harga turun.
  - Frekuensi transaksi: banyak transaksi kecil-kecil dalam waktu berdekatan
    (order dipecah) — indikasi akumulasi algo/manual yang disamarkan.

---

## 3. Fase 2 — Partisipasi Publik (Markup)

**Kondisi makro/sentimen:** berita ekonomi membaik, harga naik cepat.

**Siapa jual:** minimal — sedikit profit taking dari early entrants.

**Siapa beli:** retail mulai FOMO, institusi lokal ikut tren, bandar
hold/tambah kecil sambil markup harga bertahap.

### Cara teknikal membaca

- **Price** — breakout dari range akumulasi dengan candle bullish kuat,
  higher-highs & higher-lows jelas, trend channel naik terbentuk.
- **Volume** — volume breakout jauh di atas rata-rata (konfirmasi), lalu
  terus naik seiring makin banyak partisipan.
- **Price action** — pullback dangkal saja di tiap koreksi, kadang gap up
  (berita positif), higher low tetap terjaga.
- **Market structure** — uptrend channel confirmed, breakout dari pola
  konsolidasi sebelumnya (flag, cup-handle), sequence HH-HL solid.
- **Indikator anomali / alur dana:**
  - MACD bullish crossover, histogram membesar; RSI naik ke zona 50–70
    (momentum sehat, belum ekstrem).
  - Golden cross MA20 > MA50 > MA200.
  - OBV naik seiring harga (confirmasi, bukan divergence — beda dengan fase
    distribusi).
  - Foreign/institutional net buy makin deras.
  - Small-lot transaction ratio naik tajam — jumlah transaksi retail (lot
    kecil) mendominasi *count*, meski *value* tetap didominasi big player.
    Indikator kunci bandarmologi untuk mendeteksi partisipasi publik mulai
    masuk.

---

## 4. Fase 3 — Distribusi

**Kondisi makro/sentimen:** euforia, berita ekonomi sangat positif, banyak
yang percaya trend akan terus naik.

**Siapa jual:** bandar/smart money profit taking bertahap (jual ke kekuatan
reli), institusi lokal trim posisi.

**Siapa beli:** retail FOMO all-in di harga tinggi, sering pakai
leverage/margin.

### Cara teknikal membaca

- **Price** — choppy sideways di area tinggi meski berita masih positif;
  gagal bikin higher high baru meski ada usaha breakout (**upthrust**); pola
  top (head-and-shoulders, double top, rounding top).
- **Volume** — volume tetap tinggi/naik tapi harga stagnan/turun tipis
  (**churning** — banyak transaksi, harga tidak progress = tanda distribusi
  klasik); lonjakan volume di rally-rally kecil yang gagal breakout
  (**UTAD — Upthrust After Distribution**).
- **Price action** — upper wick panjang di resistance (rejection berulang),
  beberapa kali gagal breakout (fakeout).
- **Market structure** — lower highs mulai muncul meski higher lows masih
  bertahan sementara (range top); struktur mulai break dari trend channel
  naik sebelumnya.
- **Indikator anomali / alur dana:**
  - OBV/A-D Line divergence negatif — harga masih tinggi/flat, tapi OBV
    mulai turun (distribusi tersembunyi).
  - RSI bearish divergence — harga higher-high, RSI lower-high.
  - Broker summary berbalik: broker yang sebelumnya net buy besar saat
    akumulasi kini jadi net seller.
  - Mismatch count vs value: banyak transaksi kecil beli (retail ramai) tapi
    *value* transaksi didominasi sell besar — sinyal khas distribusi
    bandarmologi.
  - Foreign outflow mulai muncul meski harga masih di level tinggi.

---

## 5. Fase 4 — Panic / Despair (Excess Berakhir)

**Kondisi makro/sentimen:** sentimen berbalik dari euforia ke ketakutan,
harga jatuh tajam dari puncak.

**Siapa jual:** retail panic selling, margin call, forced liquidation.

**Siapa beli:** nyaris tidak ada — bandar sudah keluar duluan di fase
distribusi; bottom-fishing kecil dari smart money baru muncul di ujung fase
ini (menandai awal siklus Akumulasi berikutnya).

### Cara teknikal membaca

- **Price** — breakdown tajam dari support struktural, gap down, sequence
  higher-high/higher-low rusak total menjadi lower-low/lower-high.
- **Volume** — volume sangat tinggi saat crash (panic/capitulation volume),
  sering ada climax volume di titik terendah baru.
- **Price action** — lower wick panjang tapi tetap ditutup rendah (bukan
  reversal, murni volatilitas panik), gap down berturut, dead-cat-bounce
  yang gagal.
- **Market structure** — downtrend channel curam, break of structure (BOS)
  ke bawah berturut-turut, tidak ada higher low yang bertahan.
- **Indikator anomali / alur dana:**
  - RSI oversold ekstrem (<30, bisa <20).
  - ATR/volatility melonjak tajam — regime shift ke high volatility.
  - Volume spike ekstrem + price collapse = signature capitulation.
  - Data margin/leverage (kalau ada): lonjakan forced-selling wave.
  - Data derivatif (kalau ada): put/call ratio atau fear index melonjak.

---

## 6. Kaitan ke Engine `dowtheory.py`

**Gap fase.** Enum `DowPhase` saat ini (`Accumulation → Pre-Markup →
Early-Markup → Markup → Distribution`) **belum punya fase ke-4 (Panic/
Despair)**. Engine berhenti di Distribution sebagai "High risk warning" —
belum ada state terpisah yang secara eksplisit mendeteksi fase
crash/markdown itu sendiri.

**Gap data.** Indikator "alur dana & anomali frekuensi transaksi" yang
disebut di tiap fase di atas — foreign flow, broker summary net position,
small-lot vs big-lot transaction ratio, bid-ask imbalance/absorption wall,
OBV/A-D Line divergence, block trade detection — **belum ada satupun** di
`SaptaResult`/`ScreenResult` sejauh terlihat dari kode. Klasifikasi fase saat
ini murni dari price/SMA/RSI/MACD/volume ratio + skor SAPTA (compression,
squeeze, absorption, anti-distribution) yang black-box dari sisi
`dowtheory.py`.

### Opsi tindak lanjut

1. **Tambah fase ke-5** `PANIC_MARKDOWN` di `DowPhase` enum + kriteria
   deteksi (breakdown struktural, RSI oversold ekstrem, volume
   climax + price collapse) — perluasan langsung dari `_evaluate_phase`.
2. **Tambah field bandarmologi ke `SaptaResult`** supaya sinyal alur dana
   riil (bukan proxy dari price/volume biasa) bisa masuk sebagai bukti
   tambahan di `_evaluate_phase`, misalnya:
   - `foreign_flow_status` (net buy/sell + magnitude)
   - `broker_net_position` (broker mana net buy/sell, historis vs sekarang)
   - `lot_size_ratio` (rasio jumlah transaksi lot kecil vs lot besar —
     proxy partisipasi retail vs bandar)
   - `bid_ask_absorption` (order book imbalance di level kunci)
   - `obv_divergence` (status divergence OBV/A-D Line vs price)
