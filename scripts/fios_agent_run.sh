#!/bin/bash
# =============================================================================
# Wrapper LaunchAgent FIOS
# -----------------------------------------------------------------------------
# Dijalankan oleh launchd saat login. Perbedaan penting dengan run_fios.command:
# server dijalankan dengan `exec` (foreground) sehingga proses ini MENJADI
# server. Ini mencegah launchd mematikan server saat job dianggap selesai.
# Browser dibuka otomatis setelah health endpoint merespons 200.
#
# CLEANUP: setiap start wrapper menjalankan scripts/fios_cleanup.py sebelum
# server di-exec. Semua jalur restart (klik Dock, watchdog, KeepAlive) dapat
# rotasi log + pruning cache yang sama.
#
# AUTO-RELOAD + WATCHDOG PASIF (default ON, matikan dengan FIOS_WATCH=0):
# 1. Watchdog memantau perubahan file .py/.yaml di folder pulse/ dan config/.
# 2. Health probe /api/health tiap ~30 detik; setelah 2 kegagalan, restart
#    maksimal 3x dengan cooldown 60 detik, lalu alert sekali.
# 3. Restart internal (auto-reload/health/KeepAlive) menandai flag supaya
#    wrapper baru TIDAK membuka browser lagi. Tab hanya dibuka saat user
#    benar-benar membuka FIOS (FIOS.app / run_fios.command).
# =============================================================================
set -u

export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:${PATH:-}"

# launchd memberi soft limit maxfiles=256. Halaman arch memuat banyak aset dan
# watchdog butuh ruang socket; naikkan ke 4096 bila belum lebih besar.
_current_fd_limit="$(ulimit -n 2>/dev/null || echo 0)"
case "$_current_fd_limit" in
    ''|*[!0-9]*) _current_fd_limit=0 ;;
esac
if [ "$_current_fd_limit" -lt 4096 ]; then
    ulimit -n 4096 2>/dev/null || \
        echo "[agent] WARNING: gagal naikkan ulimit -n (saat ini $_current_fd_limit)"
fi
unset _current_fd_limit

DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
cd "$DIR" || { echo "[agent] gagal masuk $DIR"; exit 1; }

PORT="${FIOS_PORT:-8402}"
URL="http://localhost:${PORT}/"
UP_URL="http://localhost:${PORT}/api/settings"
HEALTH_URL="http://localhost:${PORT}/api/health"
PY="$DIR/.venv/bin/python"
LOG_DIR="$HOME/Library/Logs/FIOS"
RESTART_LOCK="$LOG_DIR/.restart.lock"
WATCHDOG_STATE="$LOG_DIR/.watchdog_state"
INTERNAL_RESTART_FLAG="$LOG_DIR/.internal_restart"
RESTART_FLAG_TTL_S=120
SUPPRESS_BROWSER=0
mkdir -p "$LOG_DIR"

# Flag restart internal dipakai wrapper baru untuk melewati open_browser().
consume_internal_restart_flag() {
    [ -f "$INTERNAL_RESTART_FLAG" ] || return 0
    local marked now
    marked="$(/bin/cat "$INTERNAL_RESTART_FLAG" 2>/dev/null || echo 0)"
    now="$(/bin/date +%s)"
    case "$marked" in
        ''|*[!0-9]*) marked=0 ;;
    esac
    /bin/rm -f "$INTERNAL_RESTART_FLAG"
    if [ "$marked" -ge $((now - RESTART_FLAG_TTL_S)) ] && [ "$marked" -le "$now" ]; then
        SUPPRESS_BROWSER=1
    fi
}

mark_internal_restart() {
    /bin/date +%s > "$INTERNAL_RESTART_FLAG" 2>/dev/null || true
}

consume_internal_restart_flag

echo "[agent] $(date '+%Y-%m-%d %H:%M:%S') start port=$PORT dir=$DIR watch=${FIOS_WATCH:-1} suppress_browser=$SUPPRESS_BROWSER fd_limit=$(ulimit -n)"

if [ ! -x "$PY" ]; then
    echo "[agent] ERROR: python venv tidak ditemukan: $PY"
    exit 1
fi

touch_restart_lock() {
    /bin/date +%s > "$RESTART_LOCK" 2>/dev/null || true
}

# Setiap wrapper start dianggap restart: tandai lock bersama supaya watchdog
# dan klik Dock tidak saling menggandakan restart dalam jeda <60 detik.
touch_restart_lock

# Cleanup log/cache sebelum server menulis ke file yang sama.
if [ -f "$DIR/scripts/fios_cleanup.py" ]; then
    "$PY" "$DIR/scripts/fios_cleanup.py" || true
fi

open_browser() {
    if [ "$SUPPRESS_BROWSER" = "1" ]; then
        echo "[agent] browser tidak dibuka (restart internal)"
        return 0
    fi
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
if /usr/bin/curl -sf -m 2 -o /dev/null "$UP_URL" 2>/dev/null; then
    echo "[agent] server sudah aktif di $URL (menunggu, browser tidak dibuka ulang)"
    while /usr/bin/curl -sf -m 2 -o /dev/null "$UP_URL" 2>/dev/null; do
        /bin/sleep 2
    done
    echo "[agent] port kosong, mengambil alih server..."
fi

# Buka browser begitu server sehat (tanpa memblokir server), hanya untuk server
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
# Watchdog: auto-reload kode + health probe pasif. Keduanya memakai satu loop
# yang sudah berjalan, jadi tidak ada proses/timer tambahan.
# ---------------------------------------------------------------------------
if [ "${FIOS_WATCH:-1}" = "1" ]; then
(
    sig_prev=""
    probe_i=0
    fails=0
    attempts=0
    alerted=0

    # State bertahan lintas restart: attempts dan alert tidak reset hanya karena
    # proses server menyala ulang; keduanya di-reset saat health kembali 200.
    if [ -f "$WATCHDOG_STATE" ]; then
        read -r attempts alerted < "$WATCHDOG_STATE" 2>/dev/null || true
    fi
    attempts="${attempts:-0}"
    alerted="${alerted:-0}"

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
                mark_internal_restart
                /bin/kill -TERM "$$"
                exit 0
            fi
        fi
        sig_prev="$sig"

        # Health probe tiap ~30 detik (6 iterasi x sleep 5 detik).
        probe_i=$((probe_i + 1))
        if [ "$probe_i" -ge 6 ]; then
            probe_i=0
            code="$(/usr/bin/curl -s -o /dev/null -w '%{http_code}' -m 1 "$HEALTH_URL" 2>/dev/null || true)"
            if [ "$code" = "200" ]; then
                if [ "$attempts" -ne 0 ] || [ "$alerted" -ne 0 ]; then
                    echo "[watchdog] $(date '+%H:%M:%S') health kembali 200, reset status"
                fi
                attempts=0
                alerted=0
                printf '%s %s\n' "$attempts" "$alerted" > "$WATCHDOG_STATE" 2>/dev/null || true
            else
                fails=$((fails + 1))
                now="$(/bin/date +%s)"
                last="$(/usr/bin/cat "$RESTART_LOCK" 2>/dev/null || echo 0)"

                if [ "$fails" -ge 2 ] && [ $((now - last)) -ge 60 ] && [ "$attempts" -lt 3 ]; then
                    attempts=$((attempts + 1))
                    printf '%s %s\n' "$attempts" "$alerted" > "$WATCHDOG_STATE" 2>/dev/null || true
                    echo "[watchdog] $(date '+%H:%M:%S') health=$code gagal $fails kali, restart pasif ke-$attempts/3..."
                    mark_internal_restart
                    /bin/kill -TERM "$$"
                    exit 0
                fi

                if [ "$fails" -ge 2 ] && [ "$attempts" -ge 3 ] && [ "$alerted" -eq 0 ]; then
                    alerted=1
                    printf '%s %s\n' "$attempts" "$alerted" > "$WATCHDOG_STATE" 2>/dev/null || true
                    echo "[watchdog] $(date '+%H:%M:%S') ALERT: health tetap gagal ($code) setelah 3 percobaan restart; auto-restart dihentikan."
                fi
            fi
        fi

        /bin/sleep 5
    done
) &
fi

echo "[agent] menjalankan server (foreground via exec)..."
exec "$PY" -m pulse.web.server