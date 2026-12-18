# Changelog

## v1.1.0-rc.2 - Multi-Platform Update

- Retained the 12 packages and calibrated fmde_v2.0 engine. Custom dates now exclude non-overlapping seasons.
- Restored combined youth, reserve and friendly statistics in current-season live inputs. Existing weights and performance priorities are unchanged.
- Kept exclusions across language switches. Added per-player protection for unreadable injury holders and checked the session throughout PA writes.
- Added offline candidate reports for unknown builds. Ambiguous evidence cannot authorize writes.
- Epic 27.2.0/27.2.1 and Steam/Game Pass 27.2.1 retain RC permissions. Steam and Game Pass live writes still await verification.

## v1.0.2 — Live PA Write Fix & Initial Public Release
- Fixed `expected_game_date` parameter mismatch in `LiveFM27PAWriter.apply_pa_updates()` and enforced pre-write in-game date verification before opening a read-write process handle.
- Added clean error recovery in the desktop UI (`progress_bar` reset and button state restoration on live write errors).
- Verified end-to-end live PA updates, player exclusion, and in-game save/reload persistence on Epic Games FM27 `27.2.1`.

## v1.0.1 — UI Polish & Red-Black Theme Consistency
- Standardized player and report table cells to flat, uniform dark rows (`_NoFocusDelegate`, `Fusion` style) and switched table selection/hover from OS blue to Alantor Red.
- Switched the main **Apply to Live Game** button from green to Alantor Red (`#ApplyButton`).
- Simplified Turkish and English UI titles and button labels.

## v1.0.0 — FM Alantor Evolution (FMAE) Rebrand & Stateless Live Edition

### Brand & Visual Identity
- Rebranded as **FM Alantor Evolution (FMAE)** by **Cem Alantor** (*Performance Shapes Potential / Performans Potansiyeli Şekillendirir*).
- Added the original **Alantor Shield** vector brand identity (`SVG`, `1024×1024` & `512×512` PNG, multi-resolution Windows `ICO`, and GitHub banner).
- Redesigned the desktop UI with the **Alantor Red-Black** dark theme (`#101012` / `#1C1C20` / `#B91C24` / `#EF3340`).

### Desktop Application (Live-Only & Stateless)
- Streamlined the desktop app to **Live-Only, Stateless** mode: removed Offline UI, Careers/History tab, snapshots, rollback UI, and legacy V1/V2 selector.
- Implemented automatic live FM27 session detection, safe waiting when closed, automatic reconnection, and stale-preview invalidation on disconnect or session change.
- Added full **Turkish / English** instant UI switching.
- Consolidated into 5 tabs: **Overview**, **Players**, **Reports**, **Settings**, and **About**.
- Preserved all live PA write safety guards (version profile check, UID/CA/PA pre-write & post-write verification, single-use transaction token).

### Algorithm (`fmde_v2.0` — Frozen from v0.9.3)
- Calibrated professional performance engine (`ReconcileRampStep = 0.05`, `Deadband = 0.08`, `SeasonCap = ±12`).
- Potential breakthrough (`20%`), substitute performance (`50%`), dynamic non-competitive weighting (`5%–40%`), youth/reserve league progression, calibrated activity (`-1 PA/year` max with `60%` injury relief), and `RollSeason`.
- 12 independent user-controlled development packages (`1 Month` to `5 Years`, `Custom Range`, `All Accessible History`).
- Strictly **PA-only** — Current Ability (`CA`) and player attributes are never modified.

### Packaging & Legal
- Verified **GNU GPL-3.0** license compatibility across all components; added `LICENSE`, `THIRD_PARTY_NOTICES.md`, and `CREDITS.md`.
- Added Turkish and English user guides (`USER_GUIDE_TR.md`, `USER_GUIDE_EN.md`) and `README.md`.
- Packaged portable Windows x64 distribution (`FMAE.exe` + `FMAE_v1.0.0_Windows_x64.zip`) and clean GPL-3.0 source package (`FMAE_v1.0.0_Source.zip`).
