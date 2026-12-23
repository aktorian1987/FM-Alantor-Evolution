# FM Alantor Evolution (FMAE) v1.2.0 — Evolution & Discovery (RC) — English User Guide

**Performance Shapes Potential**

---

## 1. What is FMAE?

**FM Alantor Evolution (FMAE)** is a free, open-source, offline Windows desktop tool for **Football Manager 2027** that dynamically updates **Potential Ability (PA)** worldwide based on real match performance, youth/reserve progression, substitute impact, and playing activity.

### Core Principles
- **PA-Only Updates:** Current Ability (**CA**) and all technical, mental, physical, and goalkeeping attributes are never modified. Football Manager's natural player development system remains untouched.
- **100% Live & Stateless:** No `.fm` save file selection, no background service, and no snapshot database required.
- **No Game Injection or Plugins:** Runs externally without modifying game files.
- **Completely Local & Free:** No internet connection, no telemetry, no accounts, and no paid APIs.

---

## 2. Supported Versions

| Platform | Verified Versions | Status |
|---|---|---|
| **Epic Games** | `27.2.0`, `27.2.1` | Fully Supported & Verified (Live Read + PA Write) |
| Steam / Game Pass | `27.2.1` | Experimental (Live Read + PA Write enabled; real-world write verification pending — back up your save first) |

If an unsupported FM27 version is detected, FMAE automatically disables live writing for safety.

---

## Compatibility, `fmde_v2.2` Algorithm & Safe Use

- **Algorithm (`fmde_v2.2`):** Includes continuous symmetric **Playing Time Reliability** (`250 min → 25%`, `1,800+ min → 100%`), **Historical Injury Coverage Protection** (no unfair inactivity penalties on uncovered completed seasons), and **Gain-First Protective PA Balance** (preserves all positive PA gains verbatim; proportionally reduces excess losses only when `0 < G < L`).
- **Global Analysis Tab:** Displays the active analysis preview across 5 sub-views (*Overview*, *Potential*, *Demographics*, *Geography*, *Leagues & Clubs*) plus the Protective Balance transparency card. Player exclusions dynamically update effective applied totals without altering other players' proposed PA values.

Pause FM and create a separate backup. Save in FM only after full success. Some PA changes may persist after a partial failure or disconnect. There is no automatic rollback. Reload the backup without saving and run a fresh analysis. You can deliberately apply the same package again after a new analysis.

Full Season requires completed history. Short packages are estimates. Long custom ranges use whole July–June seasons overlapping the range. Individual matches are not filtered by date.

For optional discovery on an unknown build, run `.\FMAE.exe --discover-profile candidate.json` in PowerShell from the application folder with FM running. Choose a new filename. The JSON `candidate` section may contain module-relative addresses and evidence levels. `AMBIGUOUS` means multiple candidates and `UNVERIFIED` means insufficient evidence. The application never installs the candidate or enables writing from it. Review the report before sharing. Player CSV/JSON exports can contain career details.

## 3. Installation & Launch

1. Extract `FMAE_v1.2.0_Windows_x64.zip` to any folder on your Windows PC.
2. Run **`FMAE.exe`**.
3. No Python installation or external runtime is required.

---

## 4. Step-by-Step Usage

1. **Back up your save:** Before applying PA updates, create a backup save inside Football Manager 2027.
2. **Launch FM27 and load your career.**
3. **Start FMAE:** The app automatically detects your running FM27 session. If the game is closed, FMAE waits safely and connects automatically once you open it.
4. **Select a Development Package** on the **Overview** tab:
   - `1 Month (±1)`, `2 Months (±2)`, `3 Months (±3)`
   - `6 Months (±6)`, `Half Season (±6)`
   - `Full Season (±12)`, `1 Year (±12)`
   - `2 Years (±24)`, `3 Years (±36)`, `5 Years (±60)`
   - `Custom Date Range`
   - `All Accessible History`
5. Click **Analyze:** FMAE reads all accessible players worldwide and computes a full preview. Nothing is written to the game during analysis.
6. **Inspect the Preview:**
   - **Overview:** Summary KPIs, PA distribution chart, and mechanism breakdown.
   - **Players:** Fast searchable/filterable table of all players with detailed columns.
   - **Reports:** Mechanism summary, exclusion reasons, and CSV/JSON export.
7. Click **Apply PA Changes to Live Game** and confirm the dialog.
8. **Save your career inside FM27** so the updated PA values are persisted to your save file.

---

### Review changes before applying

- In Global Analysis, open a group in Players. Combine age, position, nationality, league and ability filters. Check the count in Bulk Exclusions before confirming. Filtered actions cover all matches, including rows off screen. Clearing all exclusions affects the entire analysis.
- Current PA is the value read from FM27. Proposed PA includes protective balance. Effective PA stays at current PA for excluded or ineligible players. Exclusions do not rerun the algorithm or change Discovery membership.
- Player Discovery groups players into Rising Talents, Hidden Gems, Late Bloomers, Breakthrough Candidates, Underperformers and Unfulfilled Potential. Double-click a player to open Players.
- Open Evolution Insights from either player detail panel. Overview explains the result. Mechanisms separates contributions from supporting values. Season History shows available performance records, including separate clubs in one season. There is no historical CA/PA series. In multi-season previews, contributions are cumulative and the performance panel covers the latest evaluation.
- The PA algorithm is unchanged from v1.1.0. Two independent elite PA snapshots cannot establish long-term inflation. Synthetic rating shifts and changes in spread were tested. No actual third-party Match Rating mod was tested or certified.

## 5. Safety Checks

During live writing, FMAE automatically enforces:
- Version profile and active session verification.
- Automatic preview invalidation if FM27 disconnects, restarts, or switches careers.
- Per-player UID, CA, and PA verification before writing and read-back verification after writing.
- Double-click / duplicate apply protection via single-use transaction tokens.

---

## 6. Settings & Language

In the **Settings** tab, you can:
- Switch between Turkish, English and Simplified Chinese. To add a language, place its JSON file in the `locales` folder beside FMAE.exe and restart. See the [translation guide](docs/TRANSLATION_GUIDE.md).
- Customize `fmde_v2.2` parameters (`ReconcileRampStep`, `Deadband`, `Potential Breakthrough`, `Substitute Performance`, `Annual Activity Loss`, `Injury Relief`, etc.).
- Click **Reset to Defaults** at any time to restore the calibrated fmde_v2.2 defaults.

---

## 7. Known Limitations

- Verified on **Epic Games FM27 27.2.0 and 27.2.1** only. Future FM27 patches may require an updated profile.
- Official youth/reserve matches and friendlies sharing the `non_competitive` category are weighted dynamically (`5%–40%`) when exact separation is not available in memory.
- Players lacking reliable league or activity data are safely excluded rather than given speculative PA changes.

---

## 8. License & Disclaimer

- Distributed free and open-source under **GNU GPL-3.0** ([LICENSE](LICENSE)).
- FM Alantor Evolution is an independent community project by **Cem Alantor** and is not affiliated with or endorsed by Sports Interactive or SEGA.
