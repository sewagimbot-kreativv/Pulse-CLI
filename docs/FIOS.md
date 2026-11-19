# FIOS - Web Terminal Independen (1 Klik)

FIOS adalah antarmuka web dari Pulse-CLI yang berjalan **mandiri tanpa TUI**.
Satu klik langsung menyalakan server web dan membuka browser. Tidak perlu lagi
membuka `pulse.cli.app` lebih dulu.

Struktur inti `pulse/` (engine SAPTA, Smart Agent, Orchestrator, CLI, Web) tidak
diubah. FIOS hanya menyediakan launcher, health-check, dan gerbang token JWT.

---

## 1. Cara Menjalankan

| Cara | Perintah | Catatan |
|---|---|---|
| Klik aplikasi | Double-click `FIOS.app` | Bisa di-drag ke Dock. Browser terbuka otomatis. |
| Terminal | `./run_fios.command` | Sama seperti di atas, menampilkan log di terminal. |
| Foreground (debug) | `./run_fios.command --foreground` | Server menempel di terminal, Ctrl+C untuk berhenti. |

Perintah pendukung:

```bash
./run_fios.command --status   # cek server aktif/tidak
./run_fios.command --stop     # hentikan server (TERM, lalu KILL bila perlu)
./run_fios.command --help     # daftar opsi
```

Perilaku launcher:

1. Jika FIOS sudah aktif, server **tidak** dijalankan ulang. Browser langsung dibuka.
2. Jika port dipakai proses lain, launcher berhenti dengan pesan jelas (tanpa `kill -9`).
3. Jika server belum ada, launcher menjalankan server di background, lalu menunggu
   health-check `GET /` (bukan `sleep` buta) sebelum membuka browser.
4. Log server ditulis ke `data/logs/fios_web.log` (di-rotate otomatis di 5 MB).

---

## 1a. Kenapa klik dari Dock bisa memunculkan Terminal (TCC macOS)

macOS melindungi folder **Desktop, Documents, Downloads, dan iCloud Drive**.
Aplikasi yang baru dibuat (termasuk `FIOS.app`) **tidak otomatis** punya izin
membaca folder tersebut, sedangkan Terminal/VS Code sudah punya izin.

Gejalanya di `~/Library/Logs/FIOS/launcher.log`:

```
/bin/bash: /Users/.../Pulse-CLI/run_fios.command: Operation not permitted
```

Karena itu `FIOS.app` sekarang punya **dua lapis penanganan**:

1. **Jalur cepat (senyap):** app mengecek `http://localhost:<port>/` dulu. Bila server
   sudah hidup, app hanya membuka browser - tanpa Terminal, tanpa perlu izin TCC.
2. **Fallback (saat server mati):** app mencoba menjalankan `run_fios.command`.
   Bila macOS menolak (kode keluar 126), app mendelegasikan ke Terminal yang sudah
   berizin. Web tetap menyala 1 klik, hanya ada jendela Terminal singkat.

Hasil uji pada mesin ini (macOS 27):

| Cara akses | Hasil (saat proyek di Desktop) |
|---|---|
| `FIOS.app` membaca folder proyek langsung | **Ditolak** (`Operation not permitted`, exit 126) |
| Proses via `launchd` (`launchctl submit`) | **Ditolak** (exit 126) - jadi autostart login ikut terblokir |
| Delegasi ke Terminal | **Berhasil** - Terminal sudah punya izin Desktop |
| Buka URL browser tanpa membaca proyek | **Berhasil** - selalu senyap |

Setelah proyek dipindah ke `~/Developer` (lihat 1b), semua akses di atas
**berhasil tanpa izin tambahan** - termasuk autostart launchd.

Ada dua cara agar klik Dock **benar-benar senyap** bahkan saat server mati:

**Cara A - beri izin Full Disk Access (tanpa memindah proyek)**

1. Buka **System Settings → Privacy & Security → Full Disk Access**.
2. Klik **+**, pilih `Pulse-CLI/FIOS.app`, aktifkan toggle-nya.
3. Tutup FIOS.app jika sedang berjalan, lalu klik ikon Dock lagi.

**Cara B - pindahkan proyek keluar dari folder terproteksi (sudah diterapkan)**

Proyek kini berada di `~/Developer/Pulse_Bot` (lihat 1b), sehingga TCC tidak lagi
menghalangi. Langkah di bawah ini disimpan sebagai referensi bila perlu memindah lagi.

Pindahkan `Pulse_Bot` ke lokasi non-proteksi, misalnya `~/Developer/Pulse_Bot`.
Folder di luar Desktop/Documents/Downloads tidak terkena TCC sama sekali.
Setelah dipindah, jalankan sekali:

```bash
cd ~/Developer/Pulse_Bot/Pulse-CLI
./scripts/install_fios_app.sh        # menulis ulang project_path + sign ulang
```

Catatan: memindahkan folder membuat skrip console di `.venv/bin/` (mis. `pip`)
kehilangan shebang lama. Jalankan `.venv/bin/python -m pip ...` atau buat ulang
venv bila perlu; launcher FIOS sendiri tetap jalan karena memakai `.venv/bin/python`.

---

## 1b. Lokasi proyek & autostart (kondisi saat ini)

Proyek sudah dipindahkan keluar dari folder terproteksi TCC:

```
~/Developer/Pulse_Bot/Pulse-CLI      <- lokasi sebenarnya
~/Desktop/Pulse_Bot                  <- symlink ke lokasi baru (kompatibilitas)
```

Symlink di Desktop dipertahankan agar ikon Dock lama dan workspace/path lama tetap
valid. Bila ingin merapikan, buka ulang editor di `~/Developer/Pulse_Bot`, lalu
hapus symlink-nya dan drag ulang `FIOS.app` ke Dock.

### Autostart saat login / reboot / bangun dari sleep

```bash
./scripts/install_fios_agent.sh              # pasang
./scripts/install_fios_agent.sh --status     # cek
./scripts/install_fios_agent.sh --uninstall  # lepas
```

Yang terjadi:

| Momen | Perilaku |
|---|---|
| Login / reboot | LaunchAgent `com.fios.web` menjalankan `scripts/fios_agent_run.sh`: server start + browser otomatis terbuka |
| Bangun dari sleep | Proses server tidak dimatikan macOS, jadi dashboard langsung siap dipakai |
| Klik ikon Dock | Jalur cepat: server sudah hidup, hanya membuka browser (senyap) |
| Server mati lalu klik Dock | App menjalankan `run_fios.command` langsung (tanpa Terminal, karena proyek sudah di luar Desktop) |
| `./run_fios.command --stop` | Server berhenti; job launchd tidak restart otomatis (tidak pakai KeepAlive) |

Catatan teknis: `scripts/fios_agent_run.sh` memakai `exec` agar proses server menjadi
proses utama job launchd. Tanpa `exec`, launchd akan mematikan server begitu job
dianggap selesai.

Log:

| Berkas | Isi |
|---|---|
| `~/Library/Logs/FIOS/agent.log` | Output autostart (launchd) |
| `~/Library/Logs/FIOS/launcher.log` | Setiap klik `FIOS.app` |
| `~/Developer/Pulse_Bot/Pulse-CLI/data/logs/fios_web.log` | Log server web |

### Bila proyek dipindah lagi

```bash
.venv/bin/python scripts/fix_venv_paths.py /path/lama /path/baru   # perbaiki shebang venv
./scripts/install_fios_app.sh                                     # project_path + sign + LaunchServices
./scripts/install_fios_agent.sh                                   # plist autostart dengan path baru
```

---

## 2. Konfigurasi

| Env | Default | Fungsi |
|---|---|---|
| `FIOS_PORT` | `8318` | Port server web. Dipakai bersama launcher & `pulse/web/server.py`. |
| `FIOS_NO_OPEN` | `0` | Set `1` agar browser tidak dibuka otomatis. |
| `FIOS_GUI` | `0` | Set `1` saat dijalankan lewat `FIOS.app` (dialog macOS saat gagal). |

Contoh port lain: `FIOS_PORT=8400 ./run_fios.command`.
Setiap port punya file PID sendiri di `data/logs/fios_web_<port>.pid`, sehingga
dua instance di port berbeda tidak saling mematikan.

---

## 3. Kolom Token Harian Stockbit (JWT)

Token Stockbit hanya berlaku ~24 jam, sehingga wajib diperbarui tiap hari.

- Saat halaman dimuat, FIOS memeriksa `/api/settings`.
- Jika token **kosong / kedaluwarsa / tidak valid**, drawer **Configuration Settings**
  terbuka otomatis dan fokus langsung ke kolom **Daily Access Token (JWT)**.
- Prompt hanya muncul sekali per sesi browser (flag `fios_jwt_prompted`).
- Setelah menempel token `eyJ...` lalu klik **Save Configurations**, token disimpan ke
  `.env` + `secrets.json` dan cache broker/orchestrator dibersihkan.
- Indikator status berubah menjadi `Status: Active (~x hours remaining)`.

Membuka manual: tombol **⚙️** di toolbar kanan atas.

---

## 3b. Layout Arch (FIOS 2.0) — sekarang DEFAULT

UI produksi punya **dua layout** yang berbagi seluruh mesin data dan chart yang sama.
Sejak FIOS 2.0, **layout Arch adalah default**: membuka aplikasi seperti biasa
(FIOS.app / `http://localhost:8402/`) langsung menampilkan workspace arsitektural
dengan tema **Slate**.

| | Arch (default) | Classic |
|---|---|---|
| Aktif lewat | **tanpa parameter apa pun** | `?layout=classic` atau tombol **CLASSIC** |
| Bentuk | workspace 3-zona zero-scroll | halaman gulir (bento) |
| Tema default | **Slate** (otomatis) | Neon |
| Chart & indikator | LightweightCharts + `chart.js` | **chart yang sama** (node dipindahkan) |
| Data | orchestrator / screener / broker | **sumber identik**, tanpa fetch tambahan |

```bash
# Default: langsung Arch + Slate
open "http://localhost:8402/"

# Kembali ke layout classic (tombol CLASSIC di command bar juga bisa)
open "http://localhost:8402/?layout=classic"
```

Pilihan layout & tema **disimpan per-peramban** (`localStorage`): sekali Anda menekan
tombol **CLASSIC**, aplikasi akan terus membuka classic sampai Anda menekan tombol
**▦ ARCH** di sidebar classic.

**Aturan tema**: default tema mengikuti layout (Arch → Slate, Classic → Neon).
Begitu Anda memilih tema sendiri lewat tombol TEMA atau dropdown di Settings, pilihan
itu bertanda *eksplisit* dan **selalu menang** di layout mana pun. Untuk kembali ke
default otomatis: `PulseTheme.clearExplicit()` di console.

Cara kerjanya: `js/arch/adapter.js` **memindahkan** node produksi
(`.chart-card` → header/indikator/chart, `#screener-matrix-card` → tab Screener,
modal & toast → lapisan overlay) ke kerangka baru, lalu menyembunyikan wrapper
klasik lewat CSS `html[data-layout="arch"]`. Karena node-nya sama, seluruh modul
produksi (`chart.js`, `chart-mode.js`, `broker.js`, `screener.js`, `commands.js`)
tetap bekerja tanpa perubahan.

Bagian analitik klasik (bento FIOS, Bandarmology, analisa naratif, AI Command
Center) **tidak dihapus** — dipindahkan ke panel **ANALITIK** dan tetap hidup.

Pintasan di layout arch: `/` (cari emiten) · `↑/↓` (watchlist) · `1-5` (timeframe)
· `H` (Heikin Ashi) · `L` (garis level plan) · `W` (rail) · `P` (decision dock)
· `A` (panel analitik) · `⌘K` (palet perintah) · `Esc` (tutup).

Design lama tersimpan sebagai arsip di
`pulse/web/static/designs/design1/index.html` (lihat `designs/design1/DESIGN.md`),
dan cadangan di `pulse/web/static_backup_design1_20261118/`.

---

## 4. Hubungan dengan TUI (`runpulserev.command`)

| | `runpulserev.command` (lama) | `run_fios.command` (baru) |
|---|---|---|
| Proses | Web server (background) + TUI (foreground) | Web server saja |
| Web hidup | Hanya selama TUI terbuka | Selalu, sampai `--stop` |
| Penutupan | `trap` mematikan server saat TUI keluar | Independen |
| Log | Dibuang ke `/dev/null` | `data/logs/fios_web.log` |

`runpulserev.command` dan `pulse/cli/` **tidak diubah**, jadi TUI tetap bisa dipakai.

---

## 5. Pembuatan Ulang Ikon

```bash
.venv/bin/python scripts/make_fios_icon.py
```

Menghasilkan `FIOS.app/Contents/Resources/fios.icns` (dan `fios.png`).
Membutuhkan Pillow (sudah ada di `.venv`) dan `iconutil` bawaan macOS.

---

## 6. Troubleshooting

| Gejala | Penyebab & solusi |
|---|---|
| `Port 8318 sedang dipakai proses lain` | Proses non-FIOS memakai port. Hentikan, atau jalankan `FIOS_PORT=8400 ./run_fios.command`. |
| Browser terbuka tapi halaman kosong | Cek `data/logs/fios_web.log`, lalu `./run_fios.command --stop` dan klik ulang. |
| Klik Dock tidak membuka web | Cek `~/Library/Logs/FIOS/launcher.log`. Bila ada `Operation not permitted`, itu TCC - lihat bagian 1a. |
| Muncul jendela Terminal tiap klik | Itu fallback TCC. Beri Full Disk Access ke `FIOS.app` (bagian 1a, Cara A) agar senyap. |
| Ikon aplikasi masih generik | Jalankan `./scripts/install_fios_app.sh`, lalu drag ulang ke Dock. |
| macOS memblokir aplikasi | Jalankan `./scripts/install_fios_app.sh` (ad-hoc sign + hapus atribut karantina). |

```bash
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$PWD/FIOS.app"
```

---

## 7. Status Pengembangan

- **Tahap 1 (selesai):** launcher 1 klik, `FIOS.app`, health-check, log file,
  PID per port, gerbang token JWT, port via env, ad-hoc signature, deteksi TCC
  dengan jalur cepat + fallback Terminal, skrip perbaikan `scripts/install_fios_app.sh`.
- **Tahap 1b (selesai):** proyek dipindah ke `~/Developer/Pulse_Bot` (bebas TCC),
  path venv diperbaiki (`scripts/fix_venv_paths.py`), autostart login/reboot
  (`scripts/install_fios_agent.sh` + `scripts/fios_agent_run.sh`), symlink Desktop
  untuk kompatibilitas.
- **Tahap 2 (menunggu persetujuan):** efisiensi jalur chat di `server.py` -
  menghapus `importlib.reload` per pesan, memakai satu `AIClient`/`SmartAgent`/
  `CommandRegistry` untuk seluruh proses, dan satu event loop permanen.
- **Tahap 3+:** FIOS sebagai paket terpisah, integrasi SAPTA ke orchestrator,
  eksekusi paralel, dan pemecahan `server.py` menjadi router.