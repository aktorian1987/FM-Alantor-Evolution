# Third-Party Notices — FM Alantor Evolution (FMAE)

FM Alantor Evolution (FMAE) is licensed under the **GNU General Public License v3.0 (GPL-3.0)**.
See the `LICENSE` file for the full license text.

---

## 1. Directly Used / Adapted Open-Source Components

### FMDY Dynamic Ability (`ocobayhan/FMDY`)
- **License:** GNU General Public License v3.0 (`third_party/FMDY/LICENSE-GPL-3.0.txt`)
- **Usage & Modification Notice:** Core league OLS regression, team/position/minutes expectations, Reconcile, and RollSeason mathematical concepts were adapted into standalone Python (`fmde/fmdy_pa.py`, `fmde/v2/`) strictly for **Potential Ability (PA)-only** evaluation without modifying CA or player attributes, and extended with FMDE v2.0 calibration (`ReconcileRampStep = 0.05`), potential breakthrough, substitute performance, dynamic non-competitive weights, activity decay, and injury relief (2026, Cem Alantor).

### FMLibreEditor (`tozmoz/FMLibreEditor`)
- **License:** GNU General Public License v3.0 (`third_party/FMLibreEditor/LICENSE`)
- **Usage & Modification Notice:** FM27 object layout offset definitions (`layout.toml`, including per-player injury record offset `+0xF8`) and build profile format — including Steam 27.2.1 read-only profile `steam-27314995.toml` (commit `16b24d93bfdf0d9e16cc87808c571ce003650bb6`) and Game Pass 27.2.1 read-only profile `gamepass-0.9.2701.0.toml` (commit `5a27479a37523275df9185dc2c508ec8d6a6391f`) — were referenced and adapted for external read-only and PA-only live memory access (`fmde/live_profiles.py`, `fmde/live_memory.py`, `fmde/live_writer.py`) for Epic Games FM27 27.2.0/27.2.1, Steam FM27 27.2.1 and Game Pass FM27 27.2.1 under FMAE’s separate RC write policy (2026, Cem Alantor).

### FM OpenEditor (`ElMariones/FM_EDITOR`)
- **Authors:** FM OpenEditor contributors. The upstream project identifies its license as GPL v3.0 or later. The original license accompanies both source and portable packages.
- **License:** GNU General Public License v3.0 (`third_party/FM_EDITOR/LICENSE`)
- **Usage & Modification Notice:** FM27 per-player active injury holder documentation (`addresses.md`: active injuries vector `+0x00` under `ACTUAL_PLAYER + 0xF8`) and RTTI class-name discovery concepts were referenced for FMAE's platform-independent read-only active injury reader (`fmde/live_profiles.py`, `fmde/live_memory.py`) (2026, Cem Alantor).

The injury layout is also cross-referenced against FMLibreEditor. FMAE implements its own reader. No OpenEditor executable, source tree, presets or game data are required.

### fmsave (`rhiever/fmsave`)
- **Copyright:** Copyright (c) 2026 Randal S. Olson
- **License:** MIT License (`third_party/fmsave/LICENSE`)
- **Usage:** The portable build bundles fmsave 0.18.5 (`4a3e4707034dc65c113091ce4409a560b8bd2018`). At runtime, `fmde/live_memory.py` uses its season history layout finder and season line decoder. Development tools use the save reader for offline comparisons and tests. The desktop UI remains live-only.

---

## 2. Runtime & Packaging Dependencies

The Windows x64 candidate ships these notices under `third_party/runtime_notices/`. Build-time copies come from the matching Python installation and installed distributions.

- **CPython 3.12.0** — PSF-2.0. See `Python-LICENSE.txt` for Python and bundled notices including libffi and bzip2. SQLite is public domain. The Windows distribution includes Microsoft Visual C++ and Universal CRT runtime files under Microsoft's redistribution terms.
- **OpenSSL libcrypto 3.0.11** — Copyright 1998–2023 The OpenSSL Authors. All rights reserved. See `Apache-2.0.txt`.
- **PySide6, Shiboken6 and Qt 6.12.1** — The Qt Company Ltd. and contributors. Unmodified, dynamically linked shared libraries under LGPL-3.0. See `LGPL-3.0-only.txt`, the root GPLv3 `LICENSE` and `Qt-Attributions.txt` for third-party notices covering the selected Qt modules. Users may replace these libraries with compatible builds and reverse engineer for debugging such modifications.
- **PyInstaller 6.22.3** — GPL-2.0-or-later with bootloader exception. See `PyInstaller-COPYING.txt`.
- **backports.zstd 1.9.0** — bundled Python compression support, PSF-2.0 (`backports.zstd-LICENSE.txt`), including Zstandard under the BSD license (`backports.zstd-LICENSE_zstd.txt`).

### Matching source and build inputs

When distributing binaries, provide equivalent access to the matching FMAE source and build instructions alongside the download. Include the full application packages, entry point, build script, profiles, vendored fmsave source, required assets, documentation and license files. Preserve the notices and modification history. No game files are included.

Matching upstream sources for the unmodified Qt libraries are available in the [Qt 6.12.1 source directory](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/) (qtbase, qtimageformats, qtsvg, qttranslations) and [PySide6 and Shiboken6 source archive](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz). Keep equivalent access available for the lifetime of the binary download.

---

## 3. Research-Only Inspected Projects (Not Bundled or Linked in FMAE)

The following open-source repositories were inspected during early feasibility research only and are **not** linked, copied, or distributed inside `FMAE.exe`:
- `fm27-live-editor`, `football-manager-27-editor`, `FM26SimpleEditor`.

---

## 4. Non-Affiliation Notice

FM Alantor Evolution (FMAE) is an independent, free, open-source community project by **Cem Alantor**.
It is **not** affiliated with, endorsed by, or sponsored by **Sports Interactive** or **SEGA**.
Football Manager is a registered trademark of Sports Interactive Limited / SEGA.
