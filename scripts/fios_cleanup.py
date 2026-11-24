#!/usr/bin/env python
"""Bersihkan log & cache FIOS sebelum server baru dijalankan.

Dipanggil dari ``scripts/fios_agent_run.sh`` sebelum ``exec`` server, sehingga
semua jalur restart (klik Dock, watchdog pasif, KeepAlive setelah crash)
memperoleh cleanup yang sama. Log diputar dengan copy-then-truncate (bukan
``mv``) karena launchd sudah memegang fd file log.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

MAX_LOG_BYTES = 5 * 1024 * 1024
MAX_LOG_BACKUPS = 2
CACHE_SIZE_LIMIT = 50 * 1024 * 1024
CACHE_MAX_AGE_DAYS = float(os.getenv("FIOS_CACHE_TTL_DAYS", "7"))


def project_root() -> Path:
    """Folder proyek Pulse-CLI (parent dari ``scripts/``)."""
    return Path(__file__).resolve().parents[1]


def _rotate_truncate(path: Path) -> bool:
    """Backup lalu truncate log in-place; fd launchd tetap valid."""
    if not path.is_file() or path.stat().st_size < MAX_LOG_BYTES:
        return False

    backup1 = path.with_name(path.name + ".1")
    backup2 = path.with_name(path.name + ".2")

    if backup2.exists():
        backup2.unlink(missing_ok=True)
    if backup1.exists():
        backup1.replace(backup2)
    shutil.copy2(path, backup1)

    with path.open("r+b") as handle:
        handle.truncate(0)
    return True


def _rotate_named_logs() -> list[str]:
    """Putar log yang diketahui; kembalikan daftar file yang diputar."""
    root = project_root()
    home_logs = Path.home() / "Library" / "Logs" / "FIOS"
    candidates = (
        home_logs / "agent.log",
        home_logs / "launcher.log",
        root / "data" / "logs" / "fios_web.log",
    )
    rotated: list[str] = []
    for path in candidates:
        if _rotate_truncate(path):
            rotated.append(str(path))
    return rotated


def _prune_cache(cache_dir: Path) -> dict[str, int]:
    """Hapus entri kedaluwarsa dan jaga ukuran cache tetap terkendali."""
    result = {"expired": 0, "culled": 0}
    if not cache_dir.is_dir():
        return result

    try:
        import diskcache
    except Exception:  # pragma: no cover - diskcache selalu ada di venv
        return result

    cache = diskcache.Cache(str(cache_dir), size_limit=CACHE_SIZE_LIMIT)
    try:
        result["expired"] = int(cache.expire() or 0)
        result["culled"] = int(cache.cull() or 0)
    finally:
        cache.close()
    return result


def cleanup() -> dict[str, Any]:
    """Jalankan rotasi log + pruning cache, kembalikan ringkasan."""
    root = project_root()
    rotated = _rotate_named_logs()
    cache_stats = _prune_cache(root / "data" / "cache")
    return {
        "rotated": rotated,
        "cache": cache_stats,
        "cache_max_age_days": CACHE_MAX_AGE_DAYS,
    }


def main() -> int:
    try:
        summary = cleanup()
    except Exception as exc:  # pragma: no cover - cleanup tidak boleh matikan server
        print(f"[cleanup] ERROR: {exc}", file=sys.stderr)
        return 1

    for path in summary["rotated"]:
        print(f"[cleanup] rotate+truncate: {path}")
    cache = summary["cache"]
    print(
        f"[cleanup] cache expired={cache['expired']} culled={cache['culled']} "
        f"(max_age_days={summary['cache_max_age_days']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
