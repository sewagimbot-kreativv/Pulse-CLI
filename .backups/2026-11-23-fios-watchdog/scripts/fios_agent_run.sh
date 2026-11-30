#!/bin/bash
# =============================================================================
# Wrapper LaunchAgent FIOS
# -----------------------------------------------------------------------------
# Dijalankan oleh launchd saat login. Perbedaan penting dengan run_fios.command:
# server dijalankan dengan `exec` (foreground) sehingga proses ini MENJADI
# server. Ini mencegah launchd mematikan server saat job dianggap selesai.
# Browser dibuka otomatis setelah port merespons.
#
# AUTO-RELOAD (default ON, matikan dengan FIOS_WATCH=0):
# Watchdog memantau perubahan file .py/.yaml di folder pulse/ dan config/.
# Saat ada perubahan (stabil 3 detik), proses server di-TTERM; plist
# com.fios.web dengan KeepAlive=true akan menyalakannya ulang dengan kode baru.
# =============================================================================
set -u

export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:${PATH:-}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
cd "$DIR" || { echo "[agent] gagal masuk $DIR"; exit 1; }

PORT="${FIOS_PORT:-8402}"
URL="http://localhost:${PORT}/"
HEALTH_URL="http://localhost:${PORT}/api/settings"
PY="$DIR/.venv/bin/python"
LOG_DIR="$HOME/Library/Logs/FIOS"
mkdir -p "$LOG_DIR"

echo "[agent] $(date '+%Y-%m-%d %H:%M:%S') start port=$PORT dir=$DIR watch=${FIOS_WATCH:-1}"

if [ ! -x "$PY" ]; then
    echo "[agent] ERROR: python venv tidak ditemukan: $PY"
    exit 1
fi

open_browser() {
    if [ "${FIOS_NO_OPEN:-0}" = "1" ]; then
        echo "[agent] FIOS_NO_OPEN=1, browser tidak dibuka"
        return 0
    fi
    /usr/bin/open "$URL" >/dev/null 2>&1 && echo "[agent] browser dibuka: $URL"
}

# Sudah ada server FIOS lain yang melayani port ini? JANGAN exit 0: launchd
# KeepAlive akan menjalankan ulang job tiap ThrottleInterval, dan setiap
# restart membuka browser lagi -> refresh loop tanpa henti. Tunggu port kosong,
# lalu ambil alih server. Browser dibuka oleh pemilik server yang menyalakannya.
if /usr/bin/curl -sf -m 2 -o /dev/null "$HEALTH_URL" 2>/dev/null; then
    echo "[agent] server sudah aktif di $URL (menunggu, browser tidak dibuka ulang)"
    while /usr/bin/curl -sf -m 2 -o /dev/null "$HEALTH_URL" 2>/dev/null; do
        /bin/sleep 2
    done
    echo "[agent] port kosong, mengambil alih server..."
fi

# Buka browser begitu server siap (tanpa memblokir server), hanya untuk server
# yang dinyalakan oleh job ini.
(
    for _ in $(/usr/bin/seq 1 80); do
        if /usr/bin/curl -sf -m 1 -o /dev/null "$HEALTH_URL" 2>/dev/null; then
            open_browser
            break
        fi
        /bin/sleep 0.5
    done
) &

# ---------------------------------------------------------------------------
# Watchdog auto-reload: pantau checksum source; jika berubah, TTERM diri sendiri
# (proses ini = server via exec) dan biarkan launchd KeepAlive me-restart.
# ---------------------------------------------------------------------------
if [ "${FIOS_WATCH:-1}" = "1" ]; then
(
    sig_prev=""
    while true; do
        sig="$(
            /usr/bin/find "$DIR/pulse" "$DIR/config" -type f \( -name '*.py' -o -name '*.yaml' \) \
                -print0 2>/dev/null | /usr/bin/xargs -0 /usr/bin/stat -f '%m %z' 2>/dev/null \
                | /usr/bin/cksum | /usr/bin/awk '{print $1}'
        )"
        if [ -n "$sig_prev" ] && [ "$sig" != "$sig_prev" ]; then
            # Debounce: tunggu agar editor selesai menulis seluruh file.
            /bin/sleep 3
            sig2="$(
                /usr/bin/find "$DIR/pulse" "$DIR/config" -type f \( -name '*.py' -o -name '*.yaml' \) \
                    -print0 2>/dev/null | /usr/bin/xargs -0 /usr/bin/stat -f '%m %z' 2>/dev/null \
                    | /usr/bin/cksum | /usr/bin/awk '{print $1}'
            )"
            if [ "$sig2" = "$sig" ]; then
                echo "[watchdog] $(date '+%H:%M:%S') perubahan kode terdeteksi, restart server..."
                /bin/kill -TERM "$$"
                exit 0
            fi
        fi
        sig_prev="$sig"
        /bin/sleep 5
    done
) &
fi

echo "[agent] menjalankan server (foreground via exec)..."
exec "$PY" -m pulse.web.server