#!/usr/bin/env python
"""Perbaiki path absolut lama di dalam venv setelah folder proyek dipindahkan.

Shebang pada console script (pip, pulse, playwright, dll.) dan file `activate`
menyimpan path absolut venv. Setelah folder proyek dipindah, semua itu harus
diarahkan ke lokasi baru.

Pemakaian:
    .venv/bin/python scripts/fix_venv_paths.py
    .venv/bin/python scripts/fix_venv_paths.py /path/lama /path/baru
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OLD = sys.argv[1] if len(sys.argv) > 1 else "/Users/alindyasaputra/Desktop/Pulse_Bot"
NEW = sys.argv[2] if len(sys.argv) > 2 else str(ROOT.parent)


def candidate_files() -> list[Path]:
    files: list[Path] = []

    bin_dir = ROOT / ".venv" / "bin"
    if bin_dir.is_dir():
        files.extend(p for p in bin_dir.iterdir() if p.is_file() and not p.is_symlink())

    for pth in sorted((ROOT / ".venv" / "lib").glob("python*/site-packages/*.pth")):
        files.append(pth)

    for extra in (ROOT / "scratch",):
        if extra.is_dir():
            files.extend(p for p in extra.rglob("*") if p.is_file() and not p.is_symlink())

    return files


def main() -> None:
    print(f"OLD = {OLD}")
    print(f"NEW = {NEW}")
    changed = 0
    scanned = 0
    for path in candidate_files():
        scanned += 1
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if OLD not in text:
            continue
        path.write_text(text.replace(OLD, NEW), encoding="utf-8")
        changed += 1
        try:
            shown = path.relative_to(ROOT)
        except ValueError:
            shown = path
        print(f"patched: {shown}")

    print(f"scanned={scanned} changed={changed}")

    pip = ROOT / ".venv" / "bin" / "pip"
    if pip.is_file():
        first_line = pip.read_text(encoding="utf-8").splitlines()[0]
        print(f"pip shebang: {first_line}")
        if OLD in first_line:
            print("PERINGATAN: masih ada path lama pada shebang pip")


if __name__ == "__main__":
    main()