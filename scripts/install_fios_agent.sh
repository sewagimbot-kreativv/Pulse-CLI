#!/bin/bash
# =============================================================================
# Pasang / lepas autostart FIOS (LaunchAgent macOS)
# -----------------------------------------------------------------------------
# Saat login (termasuk setelah reboot), launchd menjalankan scripts/fios_agent_run.sh:
#   - server web dinyalakan di foreground (port FIOS_PORT, default 8402)
#   - browser dibuka ke dashboard saat server siap
# KeepAlive + ThrottleInterval menjamin server dinyalakan ulang bila mati.
# Saat Mac bangun dari sleep, proses server tetap hidup sehingga dashboard
# langsung bisa dipakai tanpa start ulang.
#
# Pemakaian:
#   ./scripts/install_fios_agent.sh              # pasang autostart
#   ./scripts/install_fios_agent.sh --uninstall  # lepas autostart
#   ./scripts/install_fios_agent.sh --status     # cek status
# =============================================================================
set -eu

DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
LABEL="com.fios.web"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/FIOS"
PORT="${FIOS_PORT:-8402}"
UID_NUM="$(id -u)"
DOMAIN="gui/$UID_NUM"

say() { echo "$*"; }

case "${1:-}" in
    --uninstall)
        /bin/launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
        rm -f "$PLIST"
        say "Autostart FIOS dilepas ($PLIST dihapus)."
        exit 0
        ;;
    --status)
        if [ -f "$PLIST" ]; then
            say "Plist: ada ($PLIST)"
        else
            say "Plist: tidak ada"
        fi
        /bin/launchctl print "$DOMAIN/$LABEL" 2>/dev/null | /usr/bin/grep -E 'state =|program =|runs =|last exit code' || say "Job: tidak terdaftar"
        exit 0
        ;;
    "") ;;
    *)
        say "Argumen tidak dikenal: $1 (gunakan --uninstall atau --status)"
        exit 1
        ;;
esac

[ -x "$DIR/run_fios.command" ] || { say "ERROR: $DIR/run_fios.command tidak ada."; exit 1; }

mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR"

cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$DIR/scripts/fios_agent_run.sh</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>WorkingDirectory</key>
    <string>$DIR</string>
    <key>LimitLoadToSessionType</key>
    <string>Aqua</string>
    <key>StandardOutPath</key>
    <string>$LOG_DIR/agent.log</string>
    <key>StandardErrorPath</key>
    <string>$LOG_DIR/agent.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>FIOS_PORT</key>
        <string>$PORT</string>
        <key>FIOS_WATCH</key>
        <string>1</string>
    </dict>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>5</integer>
</dict>
</plist>
PLISTEOF

/usr/bin/plutil -lint "$PLIST" >/dev/null || { say "ERROR: plist tidak valid"; exit 1; }

/bin/launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
/bin/launchctl bootstrap "$DOMAIN" "$PLIST"
/bin/launchctl enable "$DOMAIN/$LABEL" 2>/dev/null || true

say "Autostart FIOS terpasang."
say "  plist  : $PLIST"
say "  proyek : $DIR"
say "  port   : $PORT"
say "  log    : $LOG_DIR/agent.log"
say ""
say "Uji sekarang tanpa logout:  ./scripts/install_fios_agent.sh --status"
say "Matikan autostart:          ./scripts/install_fios_agent.sh --uninstall"