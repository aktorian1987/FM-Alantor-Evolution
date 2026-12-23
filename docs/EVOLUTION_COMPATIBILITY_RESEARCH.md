# Player evolution and match rating compatibility

**FMAE-018.1–018.4 · v1.2.0 scope · `fmde_v2.2` · source baseline `f10f373`**

The audits found no reason to change the [frozen algorithm](ALGORITHM_FREEZE_v2_2.md) for v1.2.0. Protective balance kept two players at or above PA 160 in one career. Changing the spread of match ratings had the largest effect on PA proposals. Long-term elite PA inflation remains an open question.

## Scope and method

The two offline careers are independent cross-sections. Each Full Season evaluation used one completed season. The season reference is the value recorded by the engine. The save dates do not form a time series.

| Career | Save date | Season reference | Valid players | Evaluated | Skipped |
|---|---|---:|---:|---:|---:|
| Manchester United | 2032-03-28 | 2030 | 14,692 | 8,401 | 6,291 |
| Gençlerbirliği | 2029-01-13 | 2027 | 10,925 | 6,733 | 4,192 |

We compared each player's current PA (P0), proposal before protection (P1), proposal after protection (P2) and effective PA after write eligibility and exclusions (P3). For adjusted players, P1 used the recorded pre-balance delta. For unchanged adjustments the final delta already represented the pre-balance result. With no user exclusions, P2 and P3 matched throughout. Offline eligibility cannot establish live write success.

## Elite PA and protective balance

Counts include skipped players at their unchanged PA. Each cell shows **P0 → P1 → P2**. Thresholds overlap, so their counts cannot be summed.

| Career | 160+ | 170+ | 180+ | 190+ | 200 |
|---|---|---|---|---|---|
| Manchester United | 736 → 736 → 738 | 293 → 290 → 290 | 87 → 88 → 88 | 27 → 28 → 28 | 14 → 14 → 14 |
| Gençlerbirliği | 676 → 684 → 684 | 237 → 238 → 238 | 64 → 65 → 65 | 14 → 14 → 14 | 3 → 3 → 3 |

Manchester United gained 1,160 PA and initially lost 1,331. Protection prevented 171 points of loss across 167 players, bringing net PA from −171 to zero. At 160+, eight players entered and eight would have left. Protection reduced exits to six. Neither career had a player promoted from below a threshold by protection alone.

| Manchester United starting PA | Players | Initial losers | Initial loss | Loss prevented | Share of initial loss prevented | Points per initial loser |
|---|---:|---:|---:|---:|---:|---:|
| Below 160 | 13,956 | 539 | 1,235 | 159 | 12.87% | 0.295 |
| 160+ | 736 | 40 | 96 | 12 | 12.50% | 0.300 |

These rates show no systematic protection advantage for high-PA players in the observed sample. Neither career recorded an initial loss at PA 190+, so a protection rate for that group is unavailable. In Gençlerbirliği, gains of 913 exceeded losses of 696. Protection stayed inactive and net PA remained +217. All eight net additions at 160+ came before protection.

## Match rating sensitivity

The baseline matched the elite audit by player ID. Each synthetic scenario started from independent copies of normalized target-season records. We held prior Roll Season history, players, playing time, injuries and package settings fixed. The production engine rebuilt expectations each time. Applicable league, domestic cup, continental and non-competitive rating inputs were transformed once. Missing ratings stayed missing.

For R5 and R6, each rating's distance from the original unweighted mean of valid normalized player league ratings in its primary league was multiplied by the stated factor. Fields without a league mean stayed unchanged (386 in Manchester United and 268 in Gençlerbirliği). One Manchester United R5 value needed clipping to the 3–10 scale.

The table counts players whose **P2 differed from R0**, including unchanged and skipped players in the denominator. These are differences between proposals, distinct from the number receiving a gain or loss.

| Scenario | Intervention | Manchester United | Gençlerbirliği |
|---|---|---:|---:|
| R1 / R2 | All valid ratings +0.20 / −0.20 | 0 / 0 | Untested |
| R3 | Goalkeepers +0.20 | 50 | Untested |
| R4 | Forwards +0.20 | 165 | Untested |
| R5 | Spread ×1.20 | 661 (4.50%) | 440 (4.03%) |
| R6 | Spread ×0.80 | 599 (4.08%) | 408 (3.73%) |
| R7 | CA 160+ +0.20 | 70 | Untested |
| R8 | Selected league cohort +0.20 | 177 | 0 |
| R9 | Selected club cohort +0.20 | 23 | Untested |

Only the three largest Manchester United effects were checked in the second career. R1 and R2 shifted expected ratings by the same ±0.20. Every recorded performance difference stayed unchanged. Wider ratings increased total gains from 1,160 to 1,546 in Manchester United and from 913 to 1,204 in Gençlerbirliği. Narrower ratings reduced them to 810 and 636. Manchester United's world net stayed at zero in every scenario, concealing individual changes. Its 190+ and 200 counts stayed at 28 and 14.

### Group effects and indirect changes

In Manchester United, the change in group net PA relative to R0 was zero for goalkeepers in R3, +55 for forwards in R4 and +17 for CA 160+ in R7. R9 targeted Juventus FC (33 qualifying players). Eight players with transformed inputs and 15 without them received different proposals. These single-career findings do not establish a persistent positional or club advantage.

R8 targeted the largest qualifying league cohort in each save (competition references 8 and 7, with 424 and 374 qualifying players respectively). Qualification required five league appearances, 270 minutes and a valid rating. The transformation covered the selected players' other eligible ratings too.

In Manchester United, all 7,011 players with comparable actual league ratings retained their recorded performance differences in R8. Another 1,390 evaluated players had no actual league rating in the result. All 161 changed P1 proposals came from the shared unclassified non-competitive group (`ambiguous_non_comp`). Of these, 71 had transformed inputs and 90 had unchanged inputs. A further 16 P2 changes came solely from protective redistribution. Gençlerbirliği did not reproduce this effect. League-only comparisons would miss this distinction.

## Integrity and interpretation

Save and normalized input hashes stayed unchanged. All PA values remained between CA and 200. Protection preserved gains, never increased a loss or turned one into a gain, and reconciled with the recorded totals. Group totals and threshold movements reconciled. No tested player switched directly between positive and negative PA changes or between evaluated and skipped status.

The stress tests used synthetic transformations. No third-party Match Rating mod was tested. Specific compatibility claims require a named version and comparable real modded and unmodded data. Offline newgen classification uses an ID heuristic. Historical CA/PA integration remains unavailable because FMAE-015 found no verified source.

## Decisions for v1.2.0

- Keep `fmde_v2.2`, gain-first protective balance and the expected rating model unchanged.
- Add no high-PA penalty, elite quota, personality inputs or new injury penalty.
- Add no Match Rating compatibility mode or user-specific algorithm coefficients.
- Keep writes limited to PA. Never write CA or player attributes.

New evidence may justify revisiting these decisions in a future release.

## Open follow-up — longitudinal study

This study remains pending and is independent of v1.2.0 release acceptance. Split one starting save into a normal FM control and an FMAE arm receiving one Full Season application per completed season. Match the game build, database, leagues, simulation settings and other mods. Validate the protocol over one season, run a five-season pilot and extend to 10–20 seasons if warranted.

Capture annual snapshots at matching dates, including before and after each application. Track counts and shares at 160+, 170+, 180+, 190+ and 200, CA distributions and PA minus CA. Follow IDs within each career and distinguish newgen arrivals, confirmed retirements and coverage changes. Treat a single pair as exploratory because simulations can diverge. Repeat independent pairs before generalizing.
