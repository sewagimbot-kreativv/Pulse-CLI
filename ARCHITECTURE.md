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
