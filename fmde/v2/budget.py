"""FMD-012 §11–§12 — Package/Season PA Budget & RollSeason Reconciliation.

Invariants:
  - Enforces the active package or season cap (`-cap <= delta <= +cap`, e.g. ±1, ±2, ±3, ±6, ±12).
  - RollSeason (`-2` on 2nd consecutive bad pro season, `-3` on 3rd+) is INCLUDED inside the cap.
  - Potential breakthrough bonus NEVER pushes positive performance past `+cap`.
  - Independent injury PA penalty is 0 in v2.0 (§10); injury only relieves activity loss.
  - Hard final PA invariant: `CA <= new_pa <= 200`.
  - Independent package runs NEVER get blocked by prior State Store season budgets (§4).
"""
from __future__ import annotations

from dataclasses import dataclass

from fmde.v2.config import FMDEV2Config
from fmde.v2.models import V2PlayerSeasonState


@dataclass(frozen=True, slots=True)
class BudgetReconcileResult:
    roll_season_delta: int
    raw_total: int
    final_delta_pa: int
    new_pa: int
    unapplied_due_to_caps: int
    new_season_net: int
    new_pos_perf_applied: int
    ca_budget_conflict: bool
    conflict_note: str


def reconcile_shared_pa_budget(
    *,
    ca: int,
    old_pa: int,
    base_perf_delta: int,
    breakthrough_delta: int,
    activity_delta: int,
    injury_delta: int,
    consecutive_bad_pro_seasons: int,
    state: V2PlayerSeasonState,
    cfg: FMDEV2Config,
    package_cap: int | None = None,
    allow_roll_season: bool = True,
) -> BudgetReconcileResult:
    """Apply RollSeason + package/season ±cap + CA..200 bounds."""
    cap = package_cap if package_cap is not None else cfg.real_pa_season_cap

    # Detect pre-existing CA > PA anomaly (never silently corrupt!)
    if old_pa < ca or old_pa <= 0 or old_pa > 200 or ca <= 0:
        return BudgetReconcileResult(
            roll_season_delta=0,
            raw_total=0,
            final_delta_pa=0,
            new_pa=old_pa,
            unapplied_due_to_caps=0,
            new_season_net=state.season_net_applied,
            new_pos_perf_applied=state.pos_perf_applied,
            ca_budget_conflict=True,
            conflict_note=f"CA/PA tutarsızlığı tespit edildi (CA={ca}, PA={old_pa}); güvenli red",
        )

    # 1. RollSeason (§11 — only on completed seasons, only from consecutive bad pro seasons, inside cap!)
    roll_delta = 0
    if allow_roll_season and cfg.enable_roll_season and consecutive_bad_pro_seasons >= 2:
        roll_delta = cfg.roll_drop_3_plus_bad if consecutive_bad_pro_seasons >= 3 else cfg.roll_drop_2_bad

    # 2. Enforce positive performance + breakthrough cap independently of negative effects
    pos_perf = max(0, base_perf_delta) + max(0, breakthrough_delta)
    max_pos_room = max(0, cap - state.pos_perf_applied)
    allowed_pos = min(pos_perf, max_pos_room)
    neg_perf = min(0, base_perf_delta)

    # Independent injury_delta is 0 in v2.0 (§10), kept in signature for legacy compatibility
    eff_inj = injury_delta if cfg.enable_injury else 0

    raw_total = base_perf_delta + breakthrough_delta + activity_delta + eff_inj + roll_delta
    combined_before_net_cap = allowed_pos + neg_perf + activity_delta + eff_inj + roll_delta

    # 3. Enforce package/season ±cap
    min_delta_budget = -cap - state.season_net_applied
    max_delta_budget = cap - state.season_net_applied
    budgeted_delta = max(min_delta_budget, min(max_delta_budget, combined_before_net_cap))

    # 4. Enforce hard PA bounds: CA <= new_pa <= 200
    proposed_pa = old_pa + budgeted_delta
    clamped_pa = max(ca, min(200, proposed_pa))
    final_delta = clamped_pa - old_pa

    new_net = state.season_net_applied + final_delta
    conflict = not (-cap <= new_net <= cap)
    if conflict:
        return BudgetReconcileResult(
            roll_season_delta=roll_delta,
            raw_total=raw_total,
            final_delta_pa=0,
            new_pa=old_pa,
            unapplied_due_to_caps=raw_total,
            new_season_net=state.season_net_applied,
            new_pos_perf_applied=state.pos_perf_applied,
            ca_budget_conflict=True,
            conflict_note=f"CA tabanı (CA={ca}) ile paket bütçesi (±{cap}) çakıştı; güvenli red",
        )

    unapplied = raw_total - final_delta
    new_pos_applied = state.pos_perf_applied + allowed_pos

    return BudgetReconcileResult(
        roll_season_delta=roll_delta,
        raw_total=raw_total,
        final_delta_pa=final_delta,
        new_pa=clamped_pa,
        unapplied_due_to_caps=unapplied,
        new_season_net=new_net,
        new_pos_perf_applied=min(cap, new_pos_applied),
        ca_budget_conflict=False,
        conflict_note="",
    )
