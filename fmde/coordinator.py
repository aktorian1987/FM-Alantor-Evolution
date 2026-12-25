"""FMAE-CA-01 — CA / PA Execution Coordinator (CA-only, PA-only, CA+PA).

Guarantees:
1. Both engines evaluate independently from the exact same T0 snapshot.
2. PA-only mode: 100% identical to existing fmde_v2.2 PA results, delta_ca == 0.
3. CA-only mode: PA is NEVER modified (final_pa == old_pa), final_ca <= old_pa.
4. CA+PA mode:
   - final_ca <= final_pa strictly enforced.
   - If PA engine proposes new_pa < old_ca, CA is NOT automatically lowered; final_pa is clamped to >= old_ca.
   - PA is NEVER artificially raised to accommodate a CA increase.
   - PA coordination NEVER causes a CA loss below old_ca (only CA engine's own performance drop can lower CA).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from fmde.ca_config import CAConfig
from fmde.ca_engine import CABatchResult, CAPlayerInput, PlayerCAEvaluation, compute_dynamic_ca_batch
from fmde.ca_state import CareerCAState


class ExecutionMode(str, Enum):
    CA_ONLY = "ca_only"
    PA_ONLY = "pa_only"
    CA_AND_PA = "ca_and_pa"


@dataclass(frozen=True, slots=True)
class PAProposal:
    """Minimal read-only projection of an existing fmde_v2.2 PA evaluation on the same T0 snapshot."""

    unique_id: int
    old_pa: int
    proposed_pa: int
    reason: str = ""


@dataclass(frozen=True, slots=True)
class CoordinatedPlayerResult:
    """Final coordinated CA and PA proposal for one player."""

    unique_id: int
    name: str
    old_ca: int
    old_pa: int | None
    final_ca: int
    final_pa: int | None
    delta_ca: int
    delta_pa: int
    mode: ExecutionMode
    coordination_notes: tuple[str, ...]
    ca_eval: PlayerCAEvaluation | None
    pa_proposal: PAProposal | None


@dataclass(frozen=True, slots=True)
class CoordinatedBatchResult:
    """Complete coordinated batch result for preview or write planning."""

    mode: ExecutionMode
    season_year: int
    period_key: str
    game_date: date | None
    results: tuple[CoordinatedPlayerResult, ...]
    ca_batch: CABatchResult | None


def coordinate_ca_pa(
    *,
    mode: ExecutionMode,
    players_t0: list[CAPlayerInput],
    pa_proposals_t0: dict[int, PAProposal] | None = None,
    ca_config: CAConfig | None = None,
    ca_state: CareerCAState | None = None,
    season_year: int = 2026,
    period_key: str = "2026:season_end",
    game_date: date | None = None,
    commit_ca_state: bool = False,
) -> CoordinatedBatchResult:
    """Coordinate Dynamic CA and Dynamic PA from the exact same T0 snapshot."""
    pa_map = pa_proposals_t0 or {}
    ca_batch: CABatchResult | None = None
    ca_eval_map: dict[int, PlayerCAEvaluation] = {}

    if mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA):
        if ca_config is None or ca_state is None:
            raise ValueError("ca_config and ca_state are required for CA_ONLY and CA_AND_PA modes")
        ca_batch = compute_dynamic_ca_batch(
            players_t0,
            cfg=ca_config,
            state=ca_state,
            season_year=season_year,
            period_key=period_key,
            game_date=game_date,
            commit=commit_ca_state,
        )
        ca_eval_map = {e.unique_id: e for e in ca_batch.evaluations}

    coordinated: list[CoordinatedPlayerResult] = []
    for inp in players_t0:
        uid = inp.unique_id
        old_ca = inp.ca
        old_pa = inp.pa
        pa_prop = pa_map.get(uid)
        ca_ev = ca_eval_map.get(uid)
        notes: list[str] = []

        if mode == ExecutionMode.PA_ONLY:
            final_ca = old_ca
            final_pa = pa_prop.proposed_pa if pa_prop is not None else old_pa
            if final_pa is not None and final_pa < old_ca:
                final_pa = old_ca
                notes.append("pa_clamped_to_old_ca")
            coordinated.append(CoordinatedPlayerResult(
                unique_id=uid, name=inp.name, old_ca=old_ca, old_pa=old_pa,
                final_ca=final_ca, final_pa=final_pa,
                delta_ca=0, delta_pa=(final_pa - old_pa) if (final_pa is not None and old_pa is not None) else 0,
                mode=mode, coordination_notes=tuple(notes), ca_eval=None, pa_proposal=pa_prop,
            ))
            continue

        if mode == ExecutionMode.CA_ONLY:
            final_pa = old_pa  # NEVER modified in CA-only mode
            prop_ca = ca_ev.proposed_ca if ca_ev is not None else old_ca
            final_ca = min(prop_ca, final_pa) if final_pa is not None else prop_ca
            final_ca = max(1, final_ca)
            coordinated.append(CoordinatedPlayerResult(
                unique_id=uid, name=inp.name, old_ca=old_ca, old_pa=old_pa,
                final_ca=final_ca, final_pa=final_pa,
                delta_ca=final_ca - old_ca, delta_pa=0,
                mode=mode, coordination_notes=tuple(notes), ca_eval=ca_ev, pa_proposal=None,
            ))
            continue

        # ExecutionMode.CA_AND_PA
        raw_pa = pa_prop.proposed_pa if pa_prop is not None else old_pa
        prop_ca = ca_ev.proposed_ca if ca_ev is not None else old_ca

        # Rule 1: If PA engine proposes new_pa < old_ca, do NOT automatically reduce CA; clamp PA to old_ca
        if raw_pa is not None and raw_pa < old_ca:
            final_pa = old_ca
            notes.append("pa_proposal_clamped_to_old_ca")
        else:
            final_pa = raw_pa

        # Rule 2: Enforce final_ca <= final_pa WITHOUT raising PA and WITHOUT causing CA loss below old_ca
        if final_pa is not None and prop_ca > final_pa:
            final_ca = max(old_ca, final_pa) if prop_ca >= old_ca else prop_ca
            final_ca = min(final_ca, final_pa)
            notes.append("ca_capped_by_final_pa")
        else:
            final_ca = prop_ca

        final_ca = max(1, final_ca)
        # Final invariant check
        if final_pa is not None:
            assert final_ca <= final_pa, f"Invariant violated for {uid}: {final_ca} > {final_pa}"

        coordinated.append(CoordinatedPlayerResult(
            unique_id=uid, name=inp.name, old_ca=old_ca, old_pa=old_pa,
            final_ca=final_ca, final_pa=final_pa,
            delta_ca=final_ca - old_ca,
            delta_pa=(final_pa - old_pa) if (final_pa is not None and old_pa is not None) else 0,
            mode=mode, coordination_notes=tuple(notes), ca_eval=ca_ev, pa_proposal=pa_prop,
        ))

    return CoordinatedBatchResult(
        mode=mode,
        season_year=season_year,
        period_key=period_key,
        game_date=game_date,
        results=tuple(coordinated),
        ca_batch=ca_batch,
    )
