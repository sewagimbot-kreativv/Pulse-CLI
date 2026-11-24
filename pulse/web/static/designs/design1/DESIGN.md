# Design 1 — Snapshot Arsip (FIOS Classic)

Folder ini adalah **arsip immutable** dari UI produksi FIOS sebelum penambahan
layout `arch` (FIOS 2.0). Tujuannya: design lama tetap dapat dibuka kapan saja
tanpa mengubah UI produksi di `pulse/web/static/index.html`.

## Cara membuka

```
http://localhost:8402/designs/design1/index.html?ticker=IHSG&period=3mo
```

Folder ini berada **di dalam** `pulse/web/static/`, sehingga otomatis tersaji
oleh `SimpleHTTPRequestHandler(directory=STATIC_DIR)` di `pulse/web/server.py`
tanpa route tambahan.

## Metadata Snapshot

| Item | Nilai |
|---|---|
| Tanggal snapshot | 2026-11-18 |
| Commit git saat snapshot | `62cab95927fdf4f4536d20aeede1cdd3b8d0b203` (`Auto backup: 2026-09-17 20:47:40`) |
| Sumber | salinan byte-identik dari `pulse/web/static/` |
| Status | ARSIP — jangan diedit; perubahan hanya lewat snapshot baru |

## Checksum Baseline (SHA-256)

```
23c052e5b26f97550ee467ed6daee1b118f484d6c60072213308591487c47663  index.html
cb62214e5814e77ee0bde4b59604fceb4ba1d133eb60357d25fea1a5e4cccc7d  css/themes.css
3f2a490a92e2cde4fce91c394bdd4a611c32d2e71a113ca061f454e075492cf3  css/styles.css
630f44b04b58b3b4c2928e58632610cbefab78556318d49600788c55225ff49f  js/broker.js
0de1095d2ca4f6cbc5d2637bca986154d7a4f95074861d9b21c1f5603b4782c5  js/chart-markers.js
ed926b8006f0a0d647997405ed91a9fac367add69baa6274c750858731a7b3f0  js/chart-mode.js
57c29cc9909528964c87c54a854909fd24ceddfd275a03e0012b5ae55ccd4d1d  js/chart.js
2f20259c85b21d39b944dea1df372371c2a9bcde5001521fdc3ae0e0ad97864e  js/commands.js
5bcdac4cb2e5c0751519aa10139b0b004c6369677f1eb584f1b4451efc1aff09  js/orchestrator.js
abe909d43e08ce3884610e5825f8c1f5b8540babc6533fc1236ab6e7f9817e8d  js/plan-overlay.js
ca4836d34370a33bffb683df230b04ce6ea662a55222bff6cd18424271c92e5e  js/screener.js
b53d7f6a7de2b4fa583c76dcf8c578dd87bdaf9fc27ba58e706d8818c272c64e  js/settings.js
065fc1434d9da0cf38175643e2140c2ad7504a8f756946bc7116986543d0dbb6  js/terminal.js
cda0d73eac89a548de340e335a2e88a1f5b7f6628f0e47206deb79a93f6a5a1e  js/theme.js
```

Baseline lengkap tersimpan di `/tmp/fios_design1_baseline.sha256` saat snapshot
dibuat, dan salinan cadangan ada di `pulse/web/static_backup_design1_20261118/`.

## Catatan

* Arsitektur visual Design 1 dijelaskan di `config/design1ui.md`.
* Layout baru (FIOS 2.0 "Arch") dijelaskan di `config/design2ui.md`. Sejak
  FIOS 2.0 layout itu menjadi **default** pada `index.html` produksi; arsip di
  folder ini tetap menyajikan layout classic apa adanya dan tidak pernah diubah.
* Rollback total: hapus folder `pulse/web/static/css/arch/`,
  `pulse/web/static/js/arch/`, `pulse/web/static/css/themes-slate.css`, lalu
  kembalikan baris tambahan di `pulse/web/static/index.html`. Cara paling cepat
  kembali ke classic harian: tombol **CLASSIC** di command bar layout Arch.
