# FMDE Algorithm Freeze Record — `fmde_v2.2`

- **Freeze Date:** 2026-12-20
- **Task:** FMAE-011.6 — Final Acceptance & Algorithm Freeze
- **Branch / Reference Commit:** `feat/fmae-010-global-analysis` / `96b61be`
- **Algorithm Version:** `fmde_v2.2` (`V2_CONFIG_VERSION = "v2.2_2026_12_20"`)
- **Application Version:** `v1.1.0-rc.3`
- **Status:** **COMPLETED & FROZEN (PASS)**

## Frozen Components

1. **Performance & Multi-Season Core (`fmde_v2.0` / `fmde_v2.1`):**
   - Professional Performance (`reconcile_ramp_step=0.05`, `deadband=0.08`, `season_cap=12`, `up_block_ca=190`)
   - Playing-Time Reliability (`250 min -> 0.25`, `1800+ min -> 1.00`, proportional short-period scaling)
   - Substitute Performance (`min(0.50, reliability)`), Youth / Reserve / Ambiguous, Breakthrough, RollSeason, Inactivity (`-1.0 PA/yr`), Injury Relief (`max 60%`)
2. **A1 Historical Injury Coverage Protection (FMAE-011.3, `6017af2`):**
   - Uncovered completed past seasons are protected from Inactivity PA penalties (`verified_injury_seasons` explicit opt-in; season-window clamping).
3. **Gain-First Protective PA Balance — Model C (FMAE-011.5, `96b61be`):**
   - Permanent standard post-package stage applied once to final package evaluations (`fmde/v2/balance.py`).
   - Preserves all positive PA gains verbatim; never worsens negative PA changes; zero-gain guard (`G <= 0`, `L <= 0`, or `G >= L` -> untouched); deterministic, order-invariant Bounded Iterative Largest Remainder distribution respecting `CA <= PA <= 200` and `±package_cap`.

## Live Real-Write Acceptance Summary (FMAE-011.6)

- **Test Career:** `FMAE_011_6_TEST.fm` (disposable copy of Man Utd 2032, `FM27 Epic Games 27.2.1`, `14,752` players, `2032-04-10`)
- **Package:** `Full Season` (`+1,149 / -1,149`, `net 0`, `ProtectiveBalanceReport: applied=True, prevented_loss=+197 PA, scale=0.854`)
- **Controlled Write:** `6` targeted players written (`2 UP`, `2 DOWN unadjusted`, `2 DOWN protective-balance adjusted`), `1,136` other changed players excluded (`2` explicitly tracked excluded controls).
- **Pre/Post Write Memory Integrity:** `6/6` written PA values exact match; `2/2` excluded controls untouched; `8/8` `CA` and non-PA `0x420` memory block SHA-256 bit-for-bit identical.
- **Post Save & Reload Persistence:** `8/8` tracked players (`6` written + `2` excluded) 100% verified persistent with unchanged `CA`, age, position, and club metadata after saving and reloading in FM27.
- **UI Transparency:** Protective balance card verified consistent across `1,136` exclusions and TR/EN language switching.
