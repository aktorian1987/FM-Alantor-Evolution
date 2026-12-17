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
- **Usage & Modification Notice:** FM27 object layout offset definitions (`layout.toml`, including per-player injury record offset `+0xF8`) and build profile format — including Steam 27.2.1 read-only profile `steam-27314995.toml` (commit `16b24d93bfdf0d9e16cc87808c571ce003650bb6`) and Game Pass 27.2.1 read-only profile `gamepass-0.9.2701.0.toml` (commit `5a27479a37523275df9185dc2c508ec8d6a6391f`) — were referenced and adapted for external read-only and PA-only live memory access (`fmde/live_profiles.py`, `fmde/live_memory.py`, `fmde/live_writer.py`) for Epic Games FM27 27.2.0/27.2.1, Steam FM27 27.2.1 Read-Only Beta, and Game Pass FM27 27.2.1 Read-Only Beta (2026, Cem Alantor).

### FM OpenEditor (`ElMariones/FM_EDITOR`)
- **License:** GNU General Public License v3.0 (`third_party/FM_EDITOR/LICENSE`)
- **Usage & Modification Notice:** FM27 per-player active injury holder documentation (`addresses.md`: active injuries vector `+0x00` under `ACTUAL_PLAYER + 0xF8`) and RTTI class-name discovery concepts were referenced for FMAE's platform-independent read-only active injury reader (`fmde/live_profiles.py`, `fmde/live_memory.py`) (2026, Cem Alantor).

### fmsave (`rhiever/fmsave`)
- **Copyright:** Copyright (c) 2026 Randal S. Olson
- **License:** MIT License (`third_party/fmsave/LICENSE`)
- **Usage:** Used strictly for offline `.fm` save parsing in development verification and reference test suites; offline mode is not exposed in the live-only FMAE v1.0.0 desktop UI.

---

## 2. Runtime & Packaging Dependencies

- **Python 3.12** — Python Software Foundation License v2.0 (PSF-2.0)
- **PySide6 / Qt for Python (Qt 6)** — GNU Lesser General Public License v3.0 (LGPL-3.0), dynamically linked via Qt shared libraries.
- **PyInstaller** — GNU General Public License v2.0 with Bootloader Exception.
- **backports.zstd** — MIT License (dev/offline save reference dependency).

---

## 3. Research-Only Inspected Projects (Not Bundled or Linked in FMAE)

The following open-source repositories were inspected during early feasibility research only and are **not** linked, copied, or distributed inside `FMAE.exe`:
- `FM_EDITOR`, `fm27-live-editor`, `football-manager-27-editor`, `FM26SimpleEditor`.

---

## 4. Non-Affiliation Notice

FM Alantor Evolution (FMAE) is an independent, free, open-source community project by **Cem Alantor**.
It is **not** affiliated with, endorsed by, or sponsored by **Sports Interactive** or **SEGA**.
Football Manager is a registered trademark of Sports Interactive Limited / SEGA.
