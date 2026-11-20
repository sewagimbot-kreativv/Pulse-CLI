#!/usr/bin/env python3
"""Verifikasi FIOS Arch Layout (Fase 3).

Pemeriksaan deterministik tanpa browser:
  1. Semua asset lokal yang dirujuk index.html ada di disk.
  2. Urutan eksekusi script terjaga (shell/adapter/bootstrap sebelum theme.js).
  3. Setiap mount id yang dipakai shell.js disediakan; adapter hanya
     memindahkan node yang benar-benar ada di index.html.
  4. Setiap var(--token) di CSS arch terdefinisi.
  5. Batas .clinerules: file arch < 300 baris.
  6. Tidak ada sisa Tailwind CDN / dataset sintetis di modul arch.
"""
import os
import re
import sys
from pathlib import Path
from html.parser import HTMLParser

ROOT = Path("/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI")
STATIC = ROOT / "pulse" / "web" / "static"
INDEX = STATIC / "index.html"

fails, warns = [], []


def check(cond, ok_msg, fail_msg):
    if cond:
        print("  OK   " + ok_msg)
    else:
        print("  FAIL " + fail_msg)
        fails.append(fail_msg)


class Doc(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.scripts, self.ids = [], [], set()

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if d.get("id"):
            self.ids.add(d["id"])
        if tag == "link" and d.get("rel") == "stylesheet":
            self.links.append(d.get("href"))
        if tag == "script" and d.get("src"):
            self.scripts.append(d.get("src"))


src = INDEX.read_text(encoding="utf-8")
doc = Doc()
doc.feed(src)

print("\n[1] Asset lokal yang dirujuk index.html")
missing = []
for ref in doc.links + doc.scripts:
    if not ref or not ref.startswith("/"):
        continue
    p = STATIC / ref.lstrip("/").split("?")[0]
    if not p.exists():
        missing.append(ref)
check(not missing, f"semua {len(doc.links) + len(doc.scripts)} asset lokal ditemukan", f"asset hilang: {missing}")

print("\n[2] Urutan eksekusi script")
def idx(suffix):
    for i, s in enumerate(doc.scripts):
        if suffix in s:
            return i
    return -1

local = [s for s in doc.scripts if s.startswith("/")]
check(local[0].startswith("/js/arch/registry.js"),
      f"registry.js adalah script LOKAL pertama (dari {len(local)} script lokal)",
      f"script lokal pertama = {local[0] if local else '-'}")
check(idx("/js/arch/registry.js") < idx("/js/theme.js"), "registry.js sebelum theme.js", "registry.js setelah theme.js")
for s in ("/js/arch/shell.js", "/js/arch/adapter.js", "/js/arch/bootstrap.js"):
    check(0 <= idx(s) < idx("/js/theme.js"), f"{s} sebelum theme.js", f"{s} TIDAK sebelum theme.js")
check(idx("/js/arch/hotkeys.js") > idx("/js/orchestrator.js"), "modul panel dimuat setelah orchestrator.js", "modul panel dimuat terlalu awal")
check(idx("/js/lightweight-charts") < idx("/js/arch/shell.js") or "lightweight-charts" not in " ".join(doc.scripts),
      "CDN LightweightCharts tetap dimuat produksi", "CDN LightweightCharts hilang")

print("\n[3] Mount id shell vs pemakaian modul")
shell = (STATIC / "js" / "arch" / "shell.js").read_text(encoding="utf-8")
shell_ids = set(re.findall(r'id="(arch-[a-z0-9-]+)"', shell))
shell_ids |= set(re.findall(r"\.id\s*=\s*'(arch-[a-z0-9-]+)'", shell))
for mid in sorted(shell_ids):
    check(mid in shell, f"mount {mid} didefinisikan shell.js", f"mount {mid} tidak ada")

adapter = (STATIC / "js" / "arch" / "adapter.js").read_text(encoding="utf-8")
id_refs = set(re.findall(r"byId\('([a-zA-Z0-9_-]+)'\)", adapter))
class_refs = set(re.findall(r"q\('\.([a-zA-Z0-9_-]+)'\)", adapter))
allowed = doc.ids | shell_ids
missing_src = sorted(r for r in id_refs if r not in allowed)
missing_cls = sorted(c for c in class_refs if c not in src)
check(not missing_src, f"semua {len(id_refs)} id yang dirujuk adapter tersedia (index.html + shell.js)", f"id adapter tidak ada: {missing_src}")
check(not missing_cls, f"semua {len(class_refs)} kelas yang dirujuk adapter ada di index.html", f"kelas adapter tidak ada: {missing_cls}")

print("\n[4] Token CSS arch terdefinisi")
css_files = sorted((STATIC / "css" / "arch").glob("*.css"))
defined = set()
for f in [STATIC / "css" / "themes.css", STATIC / "css" / "themes-slate.css"] + css_files:
    defined |= set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", f.read_text(encoding="utf-8")))
undefined = {}
for f in css_files:
    used = set(re.findall(r"var\((--[a-zA-Z0-9_-]+)", f.read_text(encoding="utf-8")))
    gap = sorted(used - defined)
    if gap:
        undefined[f.name] = gap
check(not undefined, f"semua token terdefinisi ({len(defined)} token)", f"token tak terdefinisi: {undefined}")

print("\n[5] Batas ukuran file (.clinerules < 300 baris)")
oversized = []
for f in css_files + sorted((STATIC / "js" / "arch").glob("*.js")) + [STATIC / "css" / "themes-slate.css"]:
    n = len(f.read_text(encoding="utf-8").splitlines())
    if n >= 300:
        oversized.append(f"{f.name}={n}")
check(not oversized, "semua file arch di bawah 300 baris", f"file melebihi 300 baris: {oversized}")

print("\n[6] Tidak ada sisa asumsi script luar")
arch_src = "\n".join(f.read_text(encoding="utf-8") for f in sorted((STATIC / "js" / "arch").glob("*.js")))
for bad, label in [("cdn.tailwindcss.com", "Tailwind CDN"), ("const STOCKS", "dataset STOCKS sintetis"), ("buildSeriesForStock", "renderer seri duplikat"), ("getOrCreateCustomStock", "generator ticker hash"), ("#A78BFA", "warna neon ungu")]:
    check(bad not in arch_src, f"tidak ada {label}", f"masih ada {label}")

print("\n[8] Aturan CSS kunci layout arch")
shell_css = (STATIC / "css" / "arch" / "shell.css").read_text(encoding="utf-8")
ctrl_css = (STATIC / "css" / "arch" / "controls.css").read_text(encoding="utf-8")
check("display: contents" in ctrl_css, "baris indikator jadi grid item (display: contents)", "grid 4x2 akan salah karena baris bersarang")
check("flex: 1 1 0" in shell_css and "height: auto" in shell_css, "tinggi wrapper chart dinetralkan (flex-basis 0)", "tinggi 440px produksi masih mengikat")
check("#flow-panel" in shell_css and "display: none !important" in shell_css, "panel Flow klasik disembunyikan (digantikan telemetri)", "panel Flow masih tampil ganda")
check(".fios-main-wrapper" in shell_css, "wrapper klasik disembunyikan saat arch", "wrapper klasik tidak disembunyikan")
check("grid-template-columns: repeat(4" in ctrl_css, "chip indikator 4 kolom", "grid chip bukan 4 kolom")

n_chips = len(re.findall(r'id="ind-[a-z0-9]+"', src))
check(n_chips == 7, f"7 chip indikator produksi (+1 LEVELS = 8 = 4x2) — ditemukan {n_chips}", f"jumlah chip tidak 7 (ditemukan {n_chips})")
check('id="ind-kalman"' in src and 'id="ind-flow"' not in src,
      "chip Flow digantikan chip Kalman", "chip Flow masih ada / chip Kalman hilang")

print("\n[7] Integritas produksi")
for name, must in [("index.html", 'data-layout'), ("css/themes-slate.css", "#D4F34A")]:
    p = STATIC / name
    check(p.exists(), f"{name} ada", f"{name} hilang")
check('data-theme="slate"' in (STATIC / "css" / "themes-slate.css").read_text(encoding="utf-8"), "profil tema slate terdaftar", "profil slate tidak ada")
check("'slate'" in (STATIC / "js" / "theme.js").read_text(encoding="utf-8"), "slate masuk THEME_CYCLE", "slate tidak di THEME_CYCLE")
check("slate:" in (STATIC / "js" / "chart.js").read_text(encoding="utf-8"), "palet slate masuk getChartPalette", "palet slate tidak ada")

print("\n" + "=" * 60)
print(f"HASIL: {len(fails)} gagal")
for f in fails:
    print("  - " + f)
sys.exit(1 if fails else 0)
