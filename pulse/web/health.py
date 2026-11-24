"""Health probe FIOS web server.

Endpoint ``/api/health`` dipakai launcher Dock dan watchdog pasif untuk
memutuskan kapan server perlu di-restart. Payload sengaja tidak menyertakan
token/API key/secret — hanya telemetri proses dan status aset statis.

Pemakaian FD di atas ``FD_WARN_RATIO`` hanya peringatan: server masih melayani
request dan restart justru memutus request yang sedang berjalan. FD_HIGH baru
menjadi alasan 503 bila mendekati batas proses (``FD_CRITICAL_RATIO``).
"""

from __future__ import annotations

import os
import resource
import time
from pathlib import Path
from typing import Any

# Server dianggap stale setelah melewati umur ini (default 24 jam).
MAX_AGE_S = float(os.getenv("FIOS_MAX_AGE_S", "86400"))
# Ambang pemakaian file descriptor (0.80 = 80% dari soft limit).
# 0.80 memberi ruang untuk baseline socket HTTP yang sudah tinggi.
FD_WARN_RATIO = float(os.getenv("FIOS_FD_WARN_RATIO", "0.80"))
# Di bawah ambang ini FD_HIGH hanya warning; di atasnya baru dianggap gagal.
FD_CRITICAL_RATIO = float(os.getenv("FIOS_FD_CRITICAL_RATIO", "0.95"))

# Aset yang wajib ada agar halaman tidak tampil putih/tanpa styling.
_CRITICAL_ASSETS = (
    "index.html",
    "css/styles.css",
    "css/arch/tokens.css",
    "js/chart.js",
    "js/orchestrator.js",
    "js/settings.js",
)


def fd_usage() -> tuple[int, int]:
    """Kembalikan ``(fd_terpakai, fd_soft_limit)``.

    Nilai ``-1`` berarti tidak bisa dibaca pada platform tersebut; caller
    harus melewati pengecekan FD, bukan menganggapnya gagal.
    """
    try:
        # ``/dev/fd`` menyertakan fd yang dipakai untuk membaca direktori itu
        # sendiri, jadi kurangi satu.
        used = max(0, len(os.listdir("/dev/fd")) - 1)
    except OSError:
        used = -1

    try:
        soft_limit, _hard_limit = resource.getrlimit(resource.RLIMIT_NOFILE)
    except (ValueError, OSError):
        soft_limit = -1

    if soft_limit is None or soft_limit < 0 or soft_limit == resource.RLIM_INFINITY:
        soft_limit = -1

    return used, int(soft_limit)


def assets_ok(static_dir: Path) -> bool:
    """True bila semua aset kritis tersedia di folder static."""
    return all((static_dir / rel).is_file() for rel in _CRITICAL_ASSETS)


def health_snapshot(static_dir: Path, started_at: float) -> dict[str, Any]:
    """Bangun payload health tanpa efek samping dan tanpa secret."""
    used, limit = fd_usage()
    ratio = used / limit if used >= 0 and limit > 0 else 0.0
    uptime = max(0.0, time.time() - started_at)
    ok_assets = assets_ok(static_dir)

    warnings: list[str] = []
    reasons: list[str] = []
    if not ok_assets:
        reasons.append("ASSET_MISSING")
    if limit > 0 and ratio >= FD_CRITICAL_RATIO:
        reasons.append("FD_HIGH")
    elif limit > 0 and ratio >= FD_WARN_RATIO:
        warnings.append("FD_HIGH")
    if uptime > MAX_AGE_S:
        reasons.append("STALE")

    return {
        "ok": not reasons,
        "reason": reasons[0] if reasons else "OK",
        "reasons": reasons,
        "warnings": warnings,
        "uptime_s": round(uptime, 3),
        "fd_used": used,
        "fd_limit": limit,
        "fd_ratio": round(ratio, 4),
        "assets_ok": ok_assets,
        "thresholds": {
            "max_age_s": MAX_AGE_S,
            "fd_warn_ratio": FD_WARN_RATIO,
            "fd_critical_ratio": FD_CRITICAL_RATIO,
        },
    }
