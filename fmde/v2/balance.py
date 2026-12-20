"""FMAE-011.5 — Gain-First Protective PA Balance (`fmde_v2.2`, Model C).

Standard, permanent post-package balancing stage applied ONCE to final package evaluations
after all performance calculations, multi-season accumulations, and individual bounds:
  - Preserves every positive PA gain 100% verbatim (never modifies positive or neutral players).
  - Never worsens any negative PA change (`allow_increase=False`).
  - Zero-gain safety: if `G <= 0`, `L <= 0`, or `G >= L`, leaves all results untouched.
  - When `0 < G < L`, scales negative PA losses down to target `G` via Bounded Iterative
    Largest Remainder Method (deterministic, input-order-invariant, integer-exact, respecting
    `CA <= new_pa <= 200`, `|delta| <= package_cap`, and `0 <= new_loss <= orig_loss`).
  - Idempotent: refuses to apply a second time if any evaluation already carries
    `protective_balance_delta != 0`.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

from fmde.v2.models import V2PlayerEvaluation


@dataclass(frozen=True, slots=True)
class ProtectiveBalanceReport:
    """Summary of Gain-First Protective Balance execution on a package result."""

    applied: bool
    pre_gained: int
    pre_lost: int
    post_lost: int
    prevented_loss: int
    scale_factor: float
    net_before: int
    net_after: int
    adjusted_players: int
    zeroed_players: int

    def to_dict(self) -> dict:
        return asdict(self)


def apply_gain_first_protective_balance(
    evaluations: list[V2PlayerEvaluation],
    package_cap: int,
) -> tuple[list[V2PlayerEvaluation], ProtectiveBalanceReport]:
    """Apply Gain-First Protective Balance (Model C) once to final package evaluations."""
    # Idempotency guard: never apply protective balance twice to the same evaluation list
    if any(e.protective_balance_delta != 0 for e in evaluations):
        g_cur = sum(e.final_delta_pa for e in evaluations if e.status != "skipped" and e.final_delta_pa > 0)
        l_cur = sum(-e.final_delta_pa for e in evaluations if e.status != "skipped" and e.final_delta_pa < 0)
        return evaluations, ProtectiveBalanceReport(
            applied=False,
            pre_gained=g_cur,
            pre_lost=l_cur,
            post_lost=l_cur,
            prevented_loss=0,
            scale_factor=1.0,
            net_before=g_cur - l_cur,
            net_after=g_cur - l_cur,
            adjusted_players=0,
            zeroed_players=0,
        )

    pre_gained = sum(e.final_delta_pa for e in evaluations if e.status != "skipped" and e.final_delta_pa > 0)
    neg_indices: list[int] = [
        idx
        for idx, e in enumerate(evaluations)
        if e.status != "skipped" and e.final_delta_pa < 0 and e.old_pa is not None
    ]
    pre_lost = sum(-evaluations[idx].final_delta_pa for idx in neg_indices)

    # Zero-gain safety & protective rule: G <= 0, L <= 0, or G >= L -> untouched
    if pre_gained <= 0 or pre_lost <= 0 or pre_gained >= pre_lost:
        return evaluations, ProtectiveBalanceReport(
            applied=False,
            pre_gained=pre_gained,
            pre_lost=pre_lost,
            post_lost=pre_lost,
            prevented_loss=0,
            scale_factor=1.0,
            net_before=pre_gained - pre_lost,
            net_after=pre_gained - pre_lost,
            adjusted_players=0,
            zeroed_players=0,
        )

    # 0 < G < L: Bounded Iterative Largest Remainder Method (allow_increase=False)
    cap = max(1, int(package_cap))
    orig_loss: dict[int, int] = {}
    max_loss: dict[int, int] = {}
    uid_by_idx: dict[int, int] = {}
    for idx in neg_indices:
        e = evaluations[idx]
        assert e.old_pa is not None
        ol = -e.final_delta_pa
        bound = min(cap, ol, max(0, e.old_pa - e.ca))
        orig_loss[idx] = ol
        max_loss[idx] = bound
        uid_by_idx[idx] = e.uid

    max_possible = sum(max_loss.values())
    eff_target = min(pre_gained, max_possible)

    active = [idx for idx in neg_indices if max_loss[idx] > 0]
    assigned: dict[int, int] = {idx: 0 for idx in neg_indices}
    rem_target = eff_target

    # Water-filling pass for any player whose quota reaches individual upper bound
    while active and rem_target > 0:
        sum_w = sum(orig_loss[idx] for idx in active)
        if sum_w <= 0:
            break
        newly_locked = [
            idx for idx in active if (rem_target * (orig_loss[idx] / sum_w)) >= max_loss[idx] - 1e-12
        ]
        if not newly_locked:
            break
        for idx in newly_locked:
            assigned[idx] = max_loss[idx]
            rem_target -= max_loss[idx]
        locked_set = set(newly_locked)
        active = [idx for idx in active if idx not in locked_set]

    # Largest Remainder integer allocation on remaining active players
    if active and rem_target > 0:
        sum_w = sum(orig_loss[idx] for idx in active)
        quotas = {idx: rem_target * (orig_loss[idx] / sum_w) for idx in active}
        fracs: list[tuple[float, int, int, int]] = []
        base_sum = 0
        for idx in active:
            fl = min(max_loss[idx], int(math.floor(quotas[idx])))
            assigned[idx] = fl
            base_sum += fl
            if fl < max_loss[idx]:
                # Deterministic, order-independent key: (-remainder, -orig_loss, uid)
                fracs.append((quotas[idx] - fl, orig_loss[idx], uid_by_idx[idx], idx))
        leftover = rem_target - base_sum
        fracs.sort(key=lambda t: (-t[0], -t[1], t[2]))
        for _, _, _, idx in fracs[:leftover]:
            assigned[idx] += 1

    # Apply balanced negative deltas without touching any positive or neutral player
    out = list(evaluations)
    adjusted = 0
    zeroed = 0
    post_lost = 0
    for idx in neg_indices:
        e = out[idx]
        assert e.old_pa is not None
        new_loss = assigned[idx]
        post_lost += new_loss
        new_delta = -new_loss
        orig_delta = e.final_delta_pa
        relief = new_delta - orig_delta  # >= 0
        if relief > 0:
            adjusted += 1
            if new_delta == 0:
                zeroed += 1
            new_pa = max(e.ca, min(200, e.old_pa + new_delta))
            actual_delta = new_pa - e.old_pa
            actual_relief = actual_delta - orig_delta
            new_status = "evaluated_down" if actual_delta < 0 else "evaluated_unchanged"
            note = f"koruyucu denge ({orig_delta:+d} → {actual_delta:+d}, +{actual_relief} PA)"
            new_reason = f"{e.reason} | {note}" if e.reason else note
            out[idx] = replace(
                e,
                pre_balance_delta_pa=orig_delta,
                protective_balance_delta=actual_relief,
                final_delta_pa=actual_delta,
                new_pa=new_pa,
                status=new_status,
                reason=new_reason,
            )

    prevented = pre_lost - post_lost
    scale = round(post_lost / pre_lost, 6) if pre_lost > 0 else 1.0
    report = ProtectiveBalanceReport(
        applied=True,
        pre_gained=pre_gained,
        pre_lost=pre_lost,
        post_lost=post_lost,
        prevented_loss=prevented,
        scale_factor=scale,
        net_before=pre_gained - pre_lost,
        net_after=pre_gained - post_lost,
        adjusted_players=adjusted,
        zeroed_players=zeroed,
    )
    return out, report
