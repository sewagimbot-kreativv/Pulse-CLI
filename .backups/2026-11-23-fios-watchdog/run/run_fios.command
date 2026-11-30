#!/bin/bash
# =============================================================================
# FIOS - Independent Web Launcher (1 klik)
# -----------------------------------------------------------------------------
# Menjalankan FIOS web dashboard secara mandiri TANPA perlu membuka TUI
# (pulse.cli.app). Engine Pulse-CLI dipakai apa adanya sebagai library.
#
# Pemakaian:
#   ./run_fios.command              # nyalakan server (jika belum) + buka browser
#   ./run_fios.command --stop       # hentikan server FIOS
#   ./run_fios.command --status     # cek status server
#   ./run_fios.command --foreground # jalankan server di foreground (debug)
#
# Environment opsional:
#   FIOS_PORT=8402   port server (default)
#   FIOS_GUI=1       mode .app (tampilkan dialog macOS saat gagal)
#   FIOS_NO_OPEN=1   jangan buka browser otomatis
# =============================================================================
set -u

# Konteks Dock/Finder memberi PATH minimal; pastikan tool inti selalu ketemu.
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:${PATH:-}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
cd "$DIR" || exit 1

PORT="${FIOS_PORT:-8402}"
export FIOS_PORT="$PORT"
BIND_HOST="127.0.0.1"
URL="http://localhost:${PORT}/"
LOG_DIR="$DIR/data/logs"
LOG_FILE="$LOG_DIR/fios_web.log"
PID_FILE="$LOG_DIR/fios_web_${PORT}.pid"
MAX_LOG_BYTES=$((5 * 1024 * 1024))
PY="$DIR/.venv/bin/python"
GUI_MODE="${FIOS_GUI:-0}"
NO_OPEN="${FIOS_NO_OPEN:-0}"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
say() { echo "$*"; }

fail() {
    say "ERROR: $1"
    if [ "$GUI_MODE" = "1" ] && command -v osascript >/dev/null 2>&1; then
        osascript -e "display alert \"FIOS\" message \"${1//\"/\'}\" as critical" >/dev/null 2>&1
    fi
    exit 1
}

port_pids() {
    /usr/sbin/lsof -ti "tcp:${PORT}" 2>/dev/null | tr '\n' ' '
}

is_up() {
    # Cek API, bukan "/": halaman statis bisa 404 sementara API hidup.
    /usr/bin/curl -sf -m 2 -o /dev/null "http://${BIND_HOST}:${PORT}/api/settings" 2>/dev/null
}

is_fios_process() {
    local pid cmd
    for pid in $(port_pids); do
        cmd="$(/bin/ps -p "$pid" -o command= 2>/dev/null)"
        case "$cmd" in
            *pulse/web/server.py*|*pulse.web.server*) return 0 ;;
        esac
    done
    return 1
}

open_ui() {
    if [ "$NO_OPEN" = "1" ]; then
        say "Browser tidak dibuka otomatis (FIOS_NO_OPEN=1)."
        say "Buka manual: $URL"
        return 0
    fi
    say "Membuka browser: $URL"
    /usr/bin/open "$URL" >/dev/null 2>&1 || say "Silakan buka manual: $URL"
}

rotate_log() {
    [ -f "$LOG_FILE" ] || return 0
    local size
    size=$(wc -c < "$LOG_FILE" 2>/dev/null | tr -d ' ')
    if [ -n "${size:-}" ] && [ "$size" -gt "$MAX_LOG_BYTES" ]; then
        mv -f "$LOG_FILE" "${LOG_FILE}.1" 2>/dev/null
    fi
}

stop_server() {
    local pids="" pid i
    if [ -f "$PID_FILE" ]; then
        pid="$(cat "$PID_FILE" 2>/dev/null | tr -d '[:space:]')"
        if [ -n "$pid" ] && /bin/ps -p "$pid" >/dev/null 2>&1; then
            pids="$pid"
        fi
    fi
    if [ -z "$pids" ] && is_fios_process; then
        pids="$(port_pids)"
    fi
    if [ -z "$pids" ]; then
        rm -f "$PID_FILE"
        say "FIOS tidak sedang berjalan."
        return 0
    fi

    say "Menghentikan server FIOS (PID: ${pids})..."
    for pid in $pids; do
        kill -TERM "$pid" 2>/dev/null
    done
    i=0
    while [ "$i" -lt 20 ]; do
        if ! is_up; then break; fi
        sleep 0.25
        i=$((i + 1))
    done
    if is_up; then
        for pid in $pids; do
            kill -KILL "$pid" 2>/dev/null
        done
        sleep 0.3
    fi
    rm -f "$PID_FILE"
    say "Server FIOS dihentikan."
}

status_server() {
    if is_up; then
        say "FIOS AKTIF di $URL (PID: $(port_pids))"
        return 0
    fi
    say "FIOS TIDAK aktif (port ${PORT} kosong)."
    return 1
}

start_server() {
    [ -d "$DIR/.venv" ] || fail "Virtual environment .venv tidak ditemukan di $DIR"
    [ -x "$PY" ] || fail "Python .venv tidak ditemukan: $PY"

    mkdir -p "$LOG_DIR" || fail "Tidak bisa membuat folder log: $LOG_DIR"
    rotate_log

    say "Menjalankan server web FIOS pada port ${PORT}..."
    say "Log: $LOG_FILE"

    /usr/bin/nohup "$PY" -m pulse.web.server >> "$LOG_FILE" 2>&1 &
    local pid=$!
    echo "$pid" > "$PID_FILE"

    local i=0
    while [ "$i" -lt 80 ]; do
        if is_up; then
            say "Server siap (PID: $pid)."
            return 0
        fi
        if ! /bin/ps -p "$pid" >/dev/null 2>&1; then
            rm -f "$PID_FILE"
            say "----- 40 baris terakhir log -----"
            tail -n 40 "$LOG_FILE" 2>/dev/null
            say "---------------------------------"
            fail "Server gagal start. Periksa log di $LOG_FILE"
        fi
        sleep 0.25
        i=$((i + 1))
    done

    say "----- 40 baris terakhir log -----"
    tail -n 40 "$LOG_FILE" 2>/dev/null
    say "---------------------------------"
    fail "Server tidak merespons dalam 20 detik (port ${PORT}). Periksa $LOG_FILE"
}

# ---------------------------------------------------------------------------
# CLI arguments
# ---------------------------------------------------------------------------
ACTION="start"
case "${1:-}" in
    --stop|-s)       ACTION="stop" ;;
    --status|-i)     ACTION="status" ;;
    --foreground|-f) ACTION="foreground" ;;
    --help|-h)
        say "FIOS launcher - pemakaian: ${0##*/} [--stop|--status|--foreground]"
        exit 0
        ;;
    "")              ACTION="start" ;;
    *)               fail "Argumen tidak dikenal: $1 (gunakan --help)" ;;
esac

if [ "$ACTION" = "stop" ]; then
    stop_server
    exit 0
fi

if [ "$ACTION" = "status" ]; then
    status_server
    exit $?
fi

if [ "$ACTION" = "foreground" ]; then
    [ -x "$PY" ] || fail "Python .venv tidak ditemukan: $PY"
    say "Server FIOS foreground di $URL (Ctrl+C untuk berhenti)"
    exec "$PY" -m pulse.web.server
fi

# ---------------------------------------------------------------------------
# Start flow (1 klik)
# ---------------------------------------------------------------------------
say "============================================="
say " FIOS - Market Intelligence Web Terminal"
say "============================================="

# 1. Sudah aktif? Langsung buka browser (tanpa start ulang).
if is_up; then
    say "FIOS sudah aktif di $URL"
    open_ui
    exit 0
fi

# 2. Port dipakai proses lain? Jangan kill buta.
if [ -n "$(port_pids)" ]; then
    if is_fios_process; then
        say "Server FIOS terdeteksi sedang booting (PID: $(port_pids)), menunggu..."
        i=0
        while [ "$i" -lt 40 ]; do
            if is_up; then break; fi
            sleep 0.25
            i=$((i + 1))
        done
        if is_up; then
            open_ui
            exit 0
        fi
        fail "Server FIOS ada di port ${PORT} tetapi tidak merespons. Coba: ${0##*/} --stop"
    fi
    for pid in $(port_pids); do
        say "Port ${PORT} dipakai proses lain PID $pid: $(/bin/ps -p "$pid" -o command= 2>/dev/null)"
    done
    fail "Port ${PORT} sedang dipakai proses lain. Hentikan proses tersebut atau jalankan dengan FIOS_PORT=port-lain."
fi

# 3. Start server + tunggu siap (health check, bukan sleep buta).
start_server

# 4. Buka browser.
open_ui
exit 0