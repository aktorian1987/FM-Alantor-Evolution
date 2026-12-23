# Changelog

## v1.2.0 — Evolution & Discovery (release candidate)

- Filter players by multiple criteria, drill down from Global Analysis and confirm bulk exclusions. Compare current, proposed and effective PA.
- Explore six Player Discovery categories. Review individual contributions, protective balance and available season performance in Evolution Insights.
- Use Simplified Chinese alongside English and Turkish, or add an external JSON locale. Thanks to WhiskyC88525 for the original Simplified Chinese contribution.
- The PA-only algorithm remains `fmde_v2.2` from v1.1.0. The elite PA and synthetic rating audits are documented separately. Historical CA/PA series remain unavailable.

## v1.1.0 — Global Analysis, Multi-Platform Support & `fmde_v2.2` Algorithm

### Algorithm (`fmde_v2.2` — Frozen)
- **Playing Time Reliability (`fmde_v2.1` → `v2.2`):** Added continuous symmetric playing-time reliability weighting (`250 min → 25%`, `1,800+ min → 100%`, proportionally scaled for short packages) to prevent excessive PA swings on low-minute players while preserving 1,800+ minute full-season results.
- **RollSeason Reliability Integration:** Consecutive bad-season streaks now evaluate reliability-adjusted season performance rather than raw low-minute swings.
- **Historical Injury Coverage Protection (A1):** Fixed multi-season injury verification so completed past seasons without verified injury coverage are never unfairly penalized by Inactivity decay; ongoing live seasons retain verified Inactivity and 60% Injury Relief.
- **Gain-First Protective PA Balance (Model C):** Standard permanent post-package stage using deterministic, order-invariant Bounded Iterative Largest Remainder distribution. Preserves every positive PA gain verbatim, never worsens negative PA changes, leaves `G <= 0`, `L <= 0`, and `G >= L` untouched, and scales excess losses down to `G` when `0 < G < L` while strictly respecting `CA <= PA <= 200` and package caps.

### Desktop UI & Global Analysis
- **Global Analysis Tab (Tab #3, 5 Sub-Views):** Added **Overview** (12 KPIs, horizontal 100% stacked effective change ratio, gained/lost comparison, Protective Balance transparency card), **Potential** (8-bucket Current vs Proposed PA chart + separate cumulative elite thresholds `160+..200`), **Demographics** (age & localized TR/EN position net PA charts and sortable tables), **Geography** (independent player nationality and club country tables with Turkish-aware search and min-player filters), and **Leagues & Clubs** (UID-separated current league and club tables with dynamic UID-based country selector).
- **Non-Blocking Aggregation & Live Exclusions:** Shared read-only `fmde/analytics` layer with 150 ms debounced background `QThread` updates and stale-generation protection; user exclusions dynamically update effective applied totals without modifying other players' proposed PA.
- **Player Detail Transparency:** Shows league vs total stats, playing-time reliability %, raw vs reliability-adjusted pro PA impact, and (for balance-adjusted players) separate `Performance change / Protective balance / Final change` breakdown.
- **Localization & UX:** Auto-selects Turkish on Turkish Windows and English otherwise, remembers saved preference, and preserves analysis results, exclusions, filters, and active sub-views across TR/EN switches.

### Platform Support & Reliability Fixes
- **Epic Games (`27.2.0`, `27.2.1`):** Fully supported and live-verified (single-pass memory reader, live PA writer, save/reload persistence verified on `fmde_v2.2`).
- **Steam & Game Pass (`27.2.1`):** Experimental multi-platform support with shared single-pass reader, per-player injury reader, dynamic RTTI manager discovery, and full PA write safety guards (real-world Steam/Game Pass live write verification pending; back up saves before applying).
- Restored combined youth/reserve/friendly current-season live inputs, fixed custom date range non-overlapping season filtering, and added per-player unreadable injury protection and offline candidate discovery (`--discover-profile`).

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
