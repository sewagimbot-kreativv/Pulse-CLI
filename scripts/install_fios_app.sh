#!/bin/bash
# =============================================================================
# Install / perbaiki FIOS.app (1 klik dari Finder / Dock)
# -----------------------------------------------------------------------------
# Melakukan:
#   1. Menulis path absolut proyek ke FIOS.app/Contents/Resources/project_path
#   2. Membersihkan atribut karantina/provenance
#   3. Ad-hoc codesign bundle (supaya tidak diblokir Gatekeeper)
#   4. Mendaftarkan bundle ke LaunchServices (ikon & Dock langsung benar)
#   5. Verifikasi hasil
#
# Pemakaian:
#   ./scripts/install_fios_app.sh
#   ./scripts/install_fios_app.sh --copy-apps   # sekaligus salin ke /Applications
# =============================================================================
set -eu

# Konteks Dock/Finder/otomasi bisa memberi PATH minimal; pastikan tool inti ketemu.
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:${PATH:-}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
APP="$DIR/FIOS.app"
RES="$APP/Contents/Resources"
EXEC="$APP/Contents/MacOS/FIOS"
LSREGISTER="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"

say() { echo "$*"; }

[ -d "$APP" ] || { say "ERROR: $APP tidak ditemukan."; exit 1; }
[ -f "$EXEC" ] || { say "ERROR: entry point $EXEC tidak ditemukan."; exit 1; }

# 1. Path absolut proyek (agar bundle tetap jalan bila dipindah ke /Applications).
mkdir -p "$RES"
printf '%s' "$DIR" > "$RES/project_path"
FIOS_PORT_VALUE="${FIOS_PORT:-8402}"
printf '%s' "$FIOS_PORT_VALUE" > "$RES/port"
say "1. project_path -> $DIR (port $FIOS_PORT_VALUE)"

# 2. Bersihkan atribut karantina / provenance.
xattr -cr "$APP" 2>/dev/null || true
say "2. Atribut extended dibersihkan."

# 3. Permission + ad-hoc signature.
chmod +x "$EXEC" "$DIR/run_fios.command"
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
if codesign -v "$APP" 2>/dev/null; then
    say "3. Ad-hoc signature: OK"
else
    say "3. PERINGATAN: codesign gagal, bundle tetap bisa dicoba."
fi

# 4. Refresh LaunchServices + mtime bundle agar Dock memuat ikon terbaru.
"$LSREGISTER" -f "$APP" 2>/dev/null || true
touch "$APP"
say "4. LaunchServices didaftarkan ulang."

# 5. Opsional: salin ke /Applications.
if [ "${1:-}" = "--copy-apps" ]; then
    rm -rf "/Applications/FIOS.app"
    cp -R "$APP" "/Applications/FIOS.app"
    xattr -cr "/Applications/FIOS.app" 2>/dev/null || true
    codesign --force --deep --sign - "/Applications/FIOS.app" >/dev/null 2>&1 || true
    "$LSREGISTER" -f "/Applications/FIOS.app" 2>/dev/null || true
    say "5. Disalin ke /Applications/FIOS.app (path proyek tetap: $DIR)"
fi

say ""
say "Selesai. Uji dengan:"
say "  open \"$APP\""
say "Log peluncuran: ~/Library/Logs/FIOS/launcher.log"
say "Log server    : $DIR/data/logs/fios_web.log"