# Changelog

## v2.0.0 — Dynamic CA + Dynamic PA Standalone Release (2026-12-26)

### Highlights
- **New Dynamic CA Engine (`ca_v1.0` — Vanilla-Aware Hybrid):** Performance-driven permanent Current Ability (CA) evolution and regression with age curves, playing-time reliability, separate positive/negative annual budgets, fractional carry accumulation, Natural Development Observer, and optional soft Database Balancing (default ON). Never writes directly to the 54 player attributes; FM27 naturally rebalances attributes around the updated CA.
- **Independent or Coordinated Execution:** Run **Dynamic PA only** (`fmde_v2.2`, frozen and 100% equivalent to v1.2.0), **Dynamic CA only** (`ca_v1.0`), or **Dynamic CA + PA** coordinated on the exact same `T0` snapshot (`1 <= CA <= PA <= 200` strictly enforced).
- **Unified Development Period Selector:** One shared period selector on Overview (`Monthly`, `Bimonthly`, `Quarterly`, `Semiannual`, `Transfer Windows`, `Mid & End Season`, `Full Season`, plus PA-only multi-season historical & custom date ranges) with clear UI explanation when CA is unavailable for historical multi-season periods.
- **CA Intensity Profiles:** Low (`0.65`, ±5 CA/yr), Balanced (`1.00`, ±10 CA/yr, default), High (`1.35`, ±15 CA/yr).
- **Safe Live Writer & Same-Session Undo:** Preflight validation, safe CA/PA write ordering, post-write readback of CA, PA, and all 54 raw attribute bytes, automatic rollback on mid-batch error, persistent per-career state, Transaction History, and verified same-session Undo.
- **Persistent Native-Newgen Career Identity:** PID-free career fingerprinting ([fmde/career_identity.py](fmde/career_identity.py)) using FM27's verified native newgen flag (`player_made_by_game & 0x08`) — no `UID >= 2,000,000,000` heuristic; fail-closed on ambiguous careers.
- **Standalone Zero-Dependency Windows Portable App:** Flat `FMAE_v2.0.0/FMAE.exe` layout with no Python, no BepInEx, no game injection, and no background workers.
- **Full CA/PA UI Parity & Localization:** Equal 3x3 CA/PA KPIs and charts on Overview, unified Players scope & CA/PA filters, Global Analysis `Dynamic CA` sub-view, 5 CA columns in Player Discovery, 4-tab Player Evolution Insights, Reports, and 100% 3-language parity across Turkish, English, and Simplified Chinese.
- **New Slogan:** **Performance Shapes Ability / Performans Yeteneği Şekillendirir / 表现塑造能力**.

## v2.0.0-rc.4 — Standalone Manual Evolution Architecture & Final Release Candidate

- **Standalone Manual Architecture:** Removed BepInEx automation (`Automation` tab, `AlantorEvolutionBridge`, `FMAE_Worker`, IPC, and scheduler — archived on branch `archive/fmae-ca-04-automation`). FMAE v2.0.0 runs as a pure, zero-dependency standalone Windows portable application (`FMAE.exe`).
- **Unified Development Period Selector:** Consolidated Overview period selection into a single shared dropdown (`Monthly`, `Bimonthly`, `Quarterly`, `Semiannual`, `Transfer Windows`, `Mid & End Season`, `Full Season`, plus PA-only multi-season historical & custom date ranges) cleanly mapped to both `ca_v1.0` and `fmde_v2.2` with clear UI explanation when CA is unavailable for historical multi-season periods.
- **Persistent Native-Newgen Career Identity:** Added PID-free persistent career fingerprinting ([fmde/career_identity.py](fmde/career_identity.py)) using FM27's verified native newgen flag (`player_made_by_game & 0x08`) without any `UID >= 2,000,000,000` heuristic, preserving CA annual budgets, Observer baselines, and duplicate-period protection across FM27 restarts, Save As, and old-save reloads (fail-closed on ambiguous careers).
- **New Slogan:** Updated across UI, TR/EN/zh-CN locales, and docs to **Performance Shapes Ability / Performans Yeteneği Şekillendirir / 表现塑造能力**.
- **Unchanged Algorithms:** `ca_v1.0` (Dynamic CA) and `fmde_v2.2` (Frozen Dynamic PA) remain mathematically untouched.

## v2.0.0-rc.3 — Final UI Consistency, CA/PA Parity & Release Readiness

- **Unified CA/PA Parity Across All Tabs:** Equal 3x3 CA & PA summary KPI grids and dual distribution charts on Overview; unified Players scope bar (fixing the PA-only vs CA+PA count mismatch); explicit `PA Apps / PA Mins / PA Rat. / PA Status` vs `CA Mins / CA Rat. / CA Status` columns; CA/PA engine filters; dedicated `Dynamic CA` sub-view in Global Analysis with localized DB balancing and nested Elite CA note; 5 CA columns in Player Discovery; 4-tab Player Evolution Insights with friendly period & CA reason translations; 3-section Settings tab; Markdown-rendered About/Credits with accurate v2.0.0 CA+PA description; localized transaction statuses and PE-verified Bridge semantic version detection.

## v2.0.0-rc.1 — Dynamic CA, Coordinated CA+PA & Optional BepInEx Automation

### Dynamic CA Engine (`Option C — Vanilla-Aware Hybrid`)
- **Three Modes in One App:** Run **Dynamic PA only** (default for migrating v1.2.0 users), **Dynamic CA only**, or **Dynamic CA + PA** coordinated on the exact same `T0` snapshot (`CA <= PA` strictly enforced, PA never artificially raised for CA).
- **Three Intensity Profiles:** Low (`0.65`, ±5 CA/year), Balanced (`1.00`, ±10 CA/year, default), High (`1.35`, ±15 CA/year) with separate positive/negative annual budgets, fractional carry accumulation, Observer separation, and optional soft Database Balancing (default ON).
- **8 Update Periods:** Monthly, Bi-Monthly, Quarterly, Semi-Annual, Transfer Windows, Mid & End of Season, End of Season, and Manual.
- **Safe Live Writer & Same-Session Undo:** `SafeLiveCAWriter` with preflight validation, safe per-player write ordering, post-write readback of CA, PA, and all 54 raw attribute bytes (attributes are never directly written), automatic rollback on mid-batch or state-persist errors, persistent per-career state (`CAStateStore`), transaction history (`CATransactionJournal`), and verified same-session Undo.
- **SaveReader Improvements:** Removed the legacy `UID >= 2,000,000,000` newgen heuristic (`newgen_status = "UNKNOWN"` on disk, native `player_made_by_game & 0x08` bit on live memory) and made `league_tables()` resilient to `fmsave` `ReaderCheckError` on Day-1 saves (`468,146` players verified).

### Optional BepInEx Automatic Evolution (`AlantorEvolutionBridge` + `FMAE_Worker`)
- **Three Operation Modes:** Manual (default — automatic live writing is OFF on first install), Auto Preview (user approval required), and Fully Automatic (requires safe game state + SHA-256 verified pre-operation `.fm` backup).
- **Independent CA & PA Schedules:** Configure separate automatic periods for CA and PA; shared cross-process lock prevents manual/auto collisions and duplicate-period rewards.
- **One-Click GUI Bridge Setup:** Auto-detects FM27 install folder, shows BepInEx & Bridge status, and installs/updates/removes `AlantorEvolutionBridge.dll` without PowerShell or terminal while keeping **AlantorMatchVision (AMV)** and BepInEx completely independent.
- **Headless Worker Lifecycle:** Auto-starts with FM27 when automation is enabled (`~42 MB` RAM), communicates via local Windows Named Pipe, and exits cleanly when FM27 closes.
- **Localization:** Complete 653-key parity across **Turkish**, **English**, and **Simplified Chinese**.
- **Unchanged PA Core:** `fmde_v2.2` PA algorithm remains strictly frozen and 100% equivalent in PA-only mode.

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
