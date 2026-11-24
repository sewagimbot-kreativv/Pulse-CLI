#!/bin/bash
# =============================================================================
# start_fios.command — Peluncur FIOS lengkap (Proxy AI + Server Web)
# -----------------------------------------------------------------------------
# Menyalakan KEDUA komponen yang diperlukan:
#   1. CLIProxyAPI (backend AI) di port 8317
#   2. Server web Pulse/FIOS di port 8402
#
# Kenapa satu skrip? Proxy AI dulu dijalankan terpisah/manual. Jika lupa
# dinyalakan, semua perintah AI akan menggantung tanpa pesan error. Skrip ini
# memastikan keduanya selalu hidup bersama.
#
# Pakai:
#   ./start_fios.command          # nyalakan (proxy + server) + buka browser
#   ./start_fios.command --stop   # hentikan keduanya
# =============================================================================
set -u

# Headroom FD untuk server web (launchd memberi soft limit 256).
_current_fd_limit="$(ulimit -n 2>/dev/null || echo 0)"
case "$_current_fd_limit" in
    ''|*[!0-9]*) _current_fd_limit=0 ;;
esac
if [ "$_current_fd_limit" -lt 4096 ]; then
    ulimit -n 4096 2>/dev/null || true
fi
unset _current_fd_limit

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

PROXY_PORT="${CLIPROXY_PORT:-8317}"
WEB_PORT="${FIOS_PORT:-8402}"
PROXY_BIN="$DIR/cliproxyapi"
PROXY_CFG="$DIR/config/cliproxy.yaml"
PY="$DIR/.venv/bin/python"
LOG_DIR="$DIR/data/logs"
mkdir -p "$LOG_DIR"

port_pid() { lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null | head -1; }

if [ "${1:-}" = "--stop" ]; then
    for p in "$PROXY_PORT" "$WEB_PORT"; do
        pid="$(port_pid "$p")"
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null && echo "dihentikan: port $p (pid $pid)"; fi
    done
    exit 0
fi

# --- 1. Proxy AI ------------------------------------------------------------
if [ -z "$(port_pid "$PROXY_PORT")" ]; then
    if [ ! -x "$PROXY_BIN" ]; then
        echo "PERINGATAN: $PROXY_BIN tidak ada / tidak executable."
        echo "  Salin binary CLIProxyAPI ke folder proyek lalu: chmod +x cliproxyapi"
    else
        echo "Menyalakan CLIProxyAPI di port $PROXY_PORT..."
        nohup "$PROXY_BIN" --config "$PROXY_CFG" > "$LOG_DIR/cliproxy.log" 2>&1 &
        for _ in $(seq 1 20); do
            [ -n "$(port_pid "$PROXY_PORT")" ] && break
            sleep 1
        done
        if [ -n "$(port_pid "$PROXY_PORT")" ]; then
            echo "  OK: proxy AI aktif di http://localhost:$PROXY_PORT"
        else
            echo "  GAGAL: proxy AI tidak menyala. Cek $LOG_DIR/cliproxy.log"
        fi
    fi
else
    echo "OK: proxy AI sudah aktif di port $PROXY_PORT"
fi

# --- 2. Server web ----------------------------------------------------------
if [ -z "$(port_pid "$WEB_PORT")" ]; then
    echo "Menyalakan server FIOS di port $WEB_PORT..."
    FIOS_PORT="$WEB_PORT" nohup "$PY" -m pulse.web.server > "$LOG_DIR/fios_web.log" 2>&1 &
    for _ in $(seq 1 40); do
        [ -n "$(port_pid "$WEB_PORT")" ] && break
        sleep 1
    done
else
    echo "OK: server FIOS sudah aktif di port $WEB_PORT"
fi

PROXY_STATE=$([ -n "$(port_pid "$PROXY_PORT")" ] && echo AKTIF || echo MATI)
echo
echo "=========================================================="
echo " FIOS siap : http://localhost:$WEB_PORT"
echo " Proxy AI  : http://localhost:$PROXY_PORT  [$PROXY_STATE]"
echo "=========================================================="
open "http://localhost:$WEB_PORT" 2>/dev/null || true
