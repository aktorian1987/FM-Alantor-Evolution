"""FMAE-013.2 — Shared UI-Independent Player Filter Core & Bulk Exclusion Preview.

Strictly read-only, UI-independent, zero extra memory scans, zero algorithm mutation.
Designed to be shared by:
  1. Players Tab (FMAE-013)
  2. Global Potential Analysis drill-down (FMAE-013.4)
  3. Player Discovery (future FMAE-016)
  4. Player Evolution Insights (future FMAE-017)

Data semantics verified against `fmde/v2/package_runner.py`:
  - `old_pa`       : Current PA before analysis.
  - `proposed_pa`  : Original algorithm final PA proposal (after protective balance; never altered by exclusions).
  - `effective_pa` : PA that will actually apply after writer eligibility and user exclusions.
  - `total_minutes`: Total playing minutes in the evaluated season (or latest evaluated season in
                     multi-season packages — NOT a multi-season sum). Falls back to `league_minutes`
                     when `total_minutes == 0`.
  - `league_rating`: Average league match rating in the evaluated season (or latest evaluated season
                     in multi-season packages); `None` when unavailable (never estimated).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from fmde.analytics.global_analysis import (
    UNKNOWN_KEY,
    AnalyticsPlayerRow,
    is_writer_eligible,
)

STATUS_ALL = "ALL"
STATUS_UP = "evaluated_up"
STATUS_DOWN = "evaluated_down"
STATUS_UNCHANGED = "evaluated_unchanged"
STATUS_SKIPPED = "skipped"
STATUS_CHANGED = "changed"

EXCLUSION_ALL = "ALL"
EXCLUSION_EXCLUDED = "EXCLUDED"
EXCLUSION_INCLUDED = "INCLUDED"

BULK_EXCLUDE_ALL_CHANGES = "exclude_all_changes"
BULK_EXCLUDE_NEGATIVE = "exclude_negative"
BULK_EXCLUDE_POSITIVE = "exclude_positive"
BULK_REMOVE_FILTERED = "remove_filtered_exclusions"
BULK_CLEAR_ALL = "clear_all_exclusions"

VALID_BULK_ACTIONS: frozenset[str] = frozenset(
    {
        BULK_EXCLUDE_ALL_CHANGES,
        BULK_EXCLUDE_NEGATIVE,
        BULK_EXCLUDE_POSITIVE,
        BULK_REMOVE_FILTERED,
        BULK_CLEAR_ALL,
    }
)


def tr_fold(text: str) -> str:
    """Turkish-aware case-insensitive folding (`İ -> i`, `I -> ı`, etc.)."""
    return text.replace("İ", "i").replace("I", "ı").lower()


# ---------------------------------------------------------------------------
# Canonical PA & Group Key Helpers (100% consistent with GlobalAnalysisSummary)
# ---------------------------------------------------------------------------


def current_pa(row: AnalyticsPlayerRow) -> int | None:
    """Pre-analysis Current PA."""
    return row.old_pa


def proposed_pa(row: AnalyticsPlayerRow) -> int | None:
    """Original algorithm Proposed PA (after protective balance; unaffected by exclusions)."""
    return row.proposed_pa


def effective_pa(
    row: AnalyticsPlayerRow,
    excluded_uids: set[int] | frozenset[int] | None = None,
) -> int | None:
    """PA that will actually apply after writer eligibility and user exclusions.

    Matches `compute_global_analysis` in `fmde/analytics/global_analysis.py` exactly.
    """
    if row.old_pa is None:
        return None
    if is_writer_eligible(row) and (not excluded_uids or row.uid not in excluded_uids):
        return row.proposed_pa
    return row.old_pa


def effective_delta_pa(
    row: AnalyticsPlayerRow,
    excluded_uids: set[int] | frozenset[int] | None = None,
) -> int:
    """Effective PA delta after writer eligibility and user exclusions."""
    if is_writer_eligible(row) and (not excluded_uids or row.uid not in excluded_uids):
        assert row.proposed_pa is not None and row.old_pa is not None
        return row.proposed_pa - row.old_pa
    return 0


def row_playing_minutes(row: AnalyticsPlayerRow) -> int:
    """Playing minutes for the evaluated season (latest evaluated season in multi-season packages)."""
    return row.total_minutes if row.total_minutes > 0 else row.league_minutes


def row_nation_key(row: AnalyticsPlayerRow) -> str | int:
    """UID-first player nationality key matching `GlobalAnalysisSummary.by_nationality`."""
    return row.nation_uid if row.nation_uid is not None else (row.nation_name or UNKNOWN_KEY)


def row_club_nation_key(row: AnalyticsPlayerRow) -> str | int:
    """UID-first club country key matching `GlobalAnalysisSummary.by_club_country`."""
    return row.club_nation_uid if row.club_nation_uid is not None else (row.club_nation_name or UNKNOWN_KEY)


def row_league_key(row: AnalyticsPlayerRow) -> str | int:
    """UID-first current club league key matching `GlobalAnalysisSummary.by_current_league`."""
    return row.current_comp_uid if row.current_comp_uid is not None else (row.current_comp_name or UNKNOWN_KEY)


def row_club_key(row: AnalyticsPlayerRow) -> str | int:
    """UID-first club key matching `GlobalAnalysisSummary.by_club`."""
    return row.club_uid if row.club_uid is not None else (row.club_name or UNKNOWN_KEY)


def is_valid_capa(row: AnalyticsPlayerRow) -> bool:
    """Exact valid CA/PA domain check matching `GlobalAnalysisSummary.valid_capa_count`."""
    return row.ca > 0 and row.old_pa is not None and 1 <= row.old_pa <= 200


# ---------------------------------------------------------------------------
# Immutable Filter Criteria & Pre-Compiled Fast Matcher
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlayerFilterCriteria:
    """Immutable 15-criteria player filter combined with strict logical AND.

    - `nation_key` and `club_nation_key` are strictly independent.
    - `club_key` and `league_key` distinguish same-named entities via UID.
    - `current_pa_*`, `proposed_pa_*`, and `effective_pa_*` are strictly separated.
    - Missing values (`None`) are never estimated; unknown categories match via `UNKNOWN_KEY`
      or `age_unknown_only=True`.
    """

    # 1. Player name / UID
    search_text: str = ""
    # 2. Age range (or Unknown age group)
    age_min: int | None = None
    age_max: int | None = None
    age_unknown_only: bool = False
    # 3. Position group ("ALL", "GK", "DEF", "MID", "ATT", "Unknown")
    pos_group: str = "ALL"
    # 4. Player nationality (UID / name / UNKNOWN_KEY; None = unfiltered)
    nation_key: str | int | None = None
    # 5. Club country (independent from nationality; UID / name / UNKNOWN_KEY; None = unfiltered)
    club_nation_key: str | int | None = None
    # 6. Current club league (UID / name / UNKNOWN_KEY; plus optional text search)
    league_key: str | int | None = None
    league_text: str = ""
    # 7. Club (UID / name / UNKNOWN_KEY; plus optional text search)
    club_key: str | int | None = None
    club_text: str = ""
    # 8. CA range
    ca_min: int | None = None
    ca_max: int | None = None
    # 9. Current PA range (pre-analysis old_pa)
    current_pa_min: int | None = None
    current_pa_max: int | None = None
    # 10. Proposed PA range (algorithm's original post-balance proposal)
    proposed_pa_min: int | None = None
    proposed_pa_max: int | None = None
    # 10b. Effective PA range (post-exclusion & eligibility PA; for Global Analysis parity)
    effective_pa_min: int | None = None
    effective_pa_max: int | None = None
    # 11. PA delta range (original final_delta_pa)
    delta_pa_min: int | None = None
    delta_pa_max: int | None = None
    # 12. PA direction / evaluation status ("ALL", "evaluated_up", "evaluated_down",
    #     "evaluated_unchanged", "skipped", "changed")
    status_filter: str = STATUS_ALL
    # 13. Playing time (evaluated-season minutes; latest season in multi-season packages)
    minutes_min: int | None = None
    minutes_max: int | None = None
    # 14. Average league match rating (evaluated-season; None never estimated)
    rating_min: float | None = None
    rating_max: float | None = None
    # 15. Exclusion state ("ALL", "EXCLUDED", "INCLUDED")
    exclusion_filter: str = EXCLUSION_ALL
    # Optional Global Analysis valid-CA/PA domain guard (e.g. PA distribution / elite drill-down)
    require_valid_capa: bool = False

    def requires_metadata(self) -> bool:
        """True if any active criterion depends on `AnalyticsPlayerRow` extended metadata."""
        return (
            self.nation_key is not None
            or self.club_nation_key is not None
            or self.league_key is not None
            or bool(self.league_text.strip())
            or self.club_key is not None
        )

    def active_filter_count(self) -> int:
        """Number of active logical filter groups (useful for compact UI badges)."""
        n = 0
        if self.search_text.strip():
            n += 1
        if self.age_unknown_only or self.age_min is not None or self.age_max is not None:
            n += 1
        if self.pos_group != "ALL":
            n += 1
        if self.nation_key is not None:
            n += 1
        if self.club_nation_key is not None:
            n += 1
        if self.league_key is not None or self.league_text.strip():
            n += 1
        if self.club_key is not None or self.club_text.strip():
            n += 1
        if self.ca_min is not None or self.ca_max is not None:
            n += 1
        if self.current_pa_min is not None or self.current_pa_max is not None:
            n += 1
        if self.proposed_pa_min is not None or self.proposed_pa_max is not None:
            n += 1
        if self.effective_pa_min is not None or self.effective_pa_max is not None:
            n += 1
        if self.delta_pa_min is not None or self.delta_pa_max is not None:
            n += 1
        if self.status_filter != STATUS_ALL:
            n += 1
        if self.minutes_min is not None or self.minutes_max is not None:
            n += 1
        if self.rating_min is not None or self.rating_max is not None:
            n += 1
        if self.exclusion_filter != EXCLUSION_ALL:
            n += 1
        if self.require_valid_capa:
            n += 1
        return n

    def is_empty(self) -> bool:
        return self.active_filter_count() == 0


@dataclass(frozen=True, slots=True)
class CompiledFilterCriteria:
    """Pre-folded version of `PlayerFilterCriteria` for zero-overhead 150k-row evaluation."""

    raw: PlayerFilterCriteria
    search_folded: str
    club_folded: str
    league_folded: str
    has_age_range: bool
    has_ca_range: bool
    has_current_pa_range: bool
    has_proposed_pa_range: bool
    has_effective_pa_range: bool
    has_delta_range: bool
    has_minutes_range: bool
    has_rating_range: bool


def compile_filter_criteria(criteria: PlayerFilterCriteria) -> CompiledFilterCriteria:
    """Pre-compute folded search strings and boolean guards once per filter evaluation."""
    return CompiledFilterCriteria(
        raw=criteria,
        search_folded=tr_fold(criteria.search_text.strip()) if criteria.search_text else "",
        club_folded=tr_fold(criteria.club_text.strip()) if criteria.club_text else "",
        league_folded=tr_fold(criteria.league_text.strip()) if criteria.league_text else "",
        has_age_range=criteria.age_min is not None or criteria.age_max is not None,
        has_ca_range=criteria.ca_min is not None or criteria.ca_max is not None,
        has_current_pa_range=criteria.current_pa_min is not None or criteria.current_pa_max is not None,
        has_proposed_pa_range=criteria.proposed_pa_min is not None or criteria.proposed_pa_max is not None,
        has_effective_pa_range=criteria.effective_pa_min is not None or criteria.effective_pa_max is not None,
        has_delta_range=criteria.delta_pa_min is not None or criteria.delta_pa_max is not None,
        has_minutes_range=criteria.minutes_min is not None or criteria.minutes_max is not None,
        has_rating_range=criteria.rating_min is not None or criteria.rating_max is not None,
    )


def matches_compiled_filter(
    row: AnalyticsPlayerRow,
    compiled: CompiledFilterCriteria,
    excluded_uids: set[int] | frozenset[int] | None = None,
    *,
    name_folded: str | None = None,
    uid_str: str | None = None,
    club_folded: str | None = None,
    league_folded: str | None = None,
) -> bool:
    """Fast hot-loop matcher using pre-compiled criteria and optional pre-folded strings."""
    c = compiled.raw

    # Fast domain / status / position / exclusion checks first (cheapest integer/string comparisons)
    if c.require_valid_capa:
        if row.ca <= 0 or row.old_pa is None or not (1 <= row.old_pa <= 200):
            return False

    st_f = c.status_filter
    if st_f != STATUS_ALL:
        if st_f == STATUS_CHANGED:
            if row.final_delta_pa == 0:
                return False
        elif row.status != st_f:
            return False

    if c.pos_group != "ALL" and row.pos_group != c.pos_group:
        return False

    ex_f = c.exclusion_filter
    if ex_f != EXCLUSION_ALL:
        is_ex = bool(excluded_uids) and row.uid in excluded_uids
        if ex_f == EXCLUSION_EXCLUDED and not is_ex:
            return False
        if ex_f == EXCLUSION_INCLUDED and is_ex:
            return False

    # UID-keyed metadata checks
    if c.nation_key is not None:
        nk = row.nation_uid if row.nation_uid is not None else (row.nation_name or UNKNOWN_KEY)
        if nk != c.nation_key:
            return False

    if c.club_nation_key is not None:
        cck = row.club_nation_uid if row.club_nation_uid is not None else (row.club_nation_name or UNKNOWN_KEY)
        if cck != c.club_nation_key:
            return False

    if c.league_key is not None:
        lgk = row.current_comp_uid if row.current_comp_uid is not None else (row.current_comp_name or UNKNOWN_KEY)
        if lgk != c.league_key:
            return False

    if c.club_key is not None:
        clk = row.club_uid if row.club_uid is not None else (row.club_name or UNKNOWN_KEY)
        if clk != c.club_key:
            return False

    # Numeric ranges
    if c.age_unknown_only:
        if row.age is not None and row.age >= 0:
            return False
    elif compiled.has_age_range:
        age = row.age
        if age is None or age < 0:
            return False
        if c.age_min is not None and age < c.age_min:
            return False
        if c.age_max is not None and age > c.age_max:
            return False

    if compiled.has_ca_range:
        ca = row.ca
        if c.ca_min is not None and ca < c.ca_min:
            return False
        if c.ca_max is not None and ca > c.ca_max:
            return False

    if compiled.has_current_pa_range:
        opa = row.old_pa
        if opa is None:
            return False
        if c.current_pa_min is not None and opa < c.current_pa_min:
            return False
        if c.current_pa_max is not None and opa > c.current_pa_max:
            return False

    if compiled.has_proposed_pa_range:
        ppa = row.proposed_pa
        if ppa is None:
            return False
        if c.proposed_pa_min is not None and ppa < c.proposed_pa_min:
            return False
        if c.proposed_pa_max is not None and ppa > c.proposed_pa_max:
            return False

    if compiled.has_effective_pa_range:
        epa = effective_pa(row, excluded_uids)
        if epa is None:
            return False
        if c.effective_pa_min is not None and epa < c.effective_pa_min:
            return False
        if c.effective_pa_max is not None and epa > c.effective_pa_max:
            return False

    if compiled.has_delta_range:
        d = row.final_delta_pa
        if c.delta_pa_min is not None and d < c.delta_pa_min:
            return False
        if c.delta_pa_max is not None and d > c.delta_pa_max:
            return False

    if compiled.has_minutes_range:
        mins = row.total_minutes if row.total_minutes > 0 else row.league_minutes
        if c.minutes_min is not None and mins < c.minutes_min:
            return False
        if c.minutes_max is not None and mins > c.minutes_max:
            return False

    if compiled.has_rating_range:
        rat = row.league_rating
        if rat is None:
            return False
        if c.rating_min is not None and rat < c.rating_min:
            return False
        if c.rating_max is not None and rat > c.rating_max:
            return False

    # Text searches (Turkish-aware)
    if compiled.search_folded:
        nf = name_folded if name_folded is not None else tr_fold(row.name)
        if compiled.search_folded not in nf:
            us = uid_str if uid_str is not None else str(row.unique_id if row.unique_id is not None else row.uid)
            if compiled.search_folded not in us and compiled.search_folded not in str(row.uid):
                return False

    if compiled.club_folded:
        cf = club_folded if club_folded is not None else tr_fold(row.club_name or "")
        if compiled.club_folded not in cf:
            return False

    if compiled.league_folded:
        lf = league_folded if league_folded is not None else tr_fold(row.current_comp_name or "")
        if compiled.league_folded not in lf:
            return False

    return True


def matches_player_filter(
    row: AnalyticsPlayerRow,
    criteria: PlayerFilterCriteria,
    excluded_uids: set[int] | frozenset[int] | None = None,
) -> bool:
    """Evaluate all 15 criteria (strict AND) against one `AnalyticsPlayerRow`."""
    return matches_compiled_filter(row, compile_filter_criteria(criteria), excluded_uids)


def filter_player_rows(
    rows: Iterable[AnalyticsPlayerRow],
    criteria: PlayerFilterCriteria,
    excluded_uids: set[int] | frozenset[int] | None = None,
) -> list[AnalyticsPlayerRow]:
    """Return all `AnalyticsPlayerRow` objects matching `criteria` in original order."""
    if criteria.is_empty():
        return list(rows)
    compiled = compile_filter_criteria(criteria)
    return [r for r in rows if matches_compiled_filter(r, compiled, excluded_uids)]


# ---------------------------------------------------------------------------
# Filtered Scope Summary & Bulk Exclusion Preview
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilteredScopeSummary:
    """Exact counts for the players matching the active filter criteria."""

    matched_count: int
    eligible_change_count: int
    eligible_positive_count: int
    eligible_negative_count: int
    already_excluded_count: int
    included_change_count: int
    new_exclude_positive_count: int = 0
    new_exclude_negative_count: int = 0


@dataclass(frozen=True, slots=True)
class BulkExclusionPreview:
    """Exact pre-execution impact preview for one bulk exclusion action."""

    action: str
    matched_count: int
    target_uids: frozenset[int]
    newly_affected_count: int
    total_excluded_before: int
    total_excluded_after: int


def summarize_filtered_scope(
    rows: Sequence[AnalyticsPlayerRow],
    criteria: PlayerFilterCriteria,
    excluded_uids: set[int] | frozenset[int] | None = None,
    *,
    name_folded: Sequence[str] | None = None,
    uid_strs: Sequence[str] | None = None,
    club_folded: Sequence[str] | None = None,
    league_folded: Sequence[str] | None = None,
) -> FilteredScopeSummary:
    """Single-pass O(N) summary of the filtered player scope."""
    excl = excluded_uids or frozenset()
    compiled = compile_filter_criteria(criteria)
    is_empty = criteria.is_empty()

    matched = 0
    elig_chg = 0
    elig_pos = 0
    elig_neg = 0
    already_excl = 0
    new_excl_pos = 0
    new_excl_neg = 0

    for i, r in enumerate(rows):
        if not is_empty:
            ok = matches_compiled_filter(
                r,
                compiled,
                excl,
                name_folded=name_folded[i] if name_folded is not None else None,
                uid_str=uid_strs[i] if uid_strs is not None else None,
                club_folded=club_folded[i] if club_folded is not None else None,
                league_folded=league_folded[i] if league_folded is not None else None,
            )
            if not ok:
                continue
        matched += 1
        if is_writer_eligible(r):
            elig_chg += 1
            is_ex = r.uid in excl
            if is_ex:
                already_excl += 1
            if r.final_delta_pa > 0:
                elig_pos += 1
                if not is_ex:
                    new_excl_pos += 1
            elif r.final_delta_pa < 0:
                elig_neg += 1
                if not is_ex:
                    new_excl_neg += 1

    return FilteredScopeSummary(
        matched_count=matched,
        eligible_change_count=elig_chg,
        eligible_positive_count=elig_pos,
        eligible_negative_count=elig_neg,
        already_excluded_count=already_excl,
        included_change_count=elig_chg - already_excl,
        new_exclude_positive_count=new_excl_pos,
        new_exclude_negative_count=new_excl_neg,
    )


def preview_bulk_exclusion(
    rows: Sequence[AnalyticsPlayerRow],
    criteria: PlayerFilterCriteria,
    action: str,
    excluded_uids: set[int] | frozenset[int] | None = None,
    *,
    name_folded: Sequence[str] | None = None,
    uid_strs: Sequence[str] | None = None,
    club_folded: Sequence[str] | None = None,
    league_folded: Sequence[str] | None = None,
) -> BulkExclusionPreview:
    """Compute exact target UIDs and before/after impact for a bulk exclusion action.

    - Only writer-eligible players (`is_writer_eligible(r)`) can ever be added to exclusions.
    - Existing exclusions outside the filtered scope are strictly preserved (except `clear_all_exclusions`).
    - Never mutates `rows`, `proposed_pa`, `final_delta_pa`, or `excluded_uids`.
    """
    if action not in VALID_BULK_ACTIONS:
        raise ValueError(f"Unsupported bulk exclusion action: {action!r}")

    excl = frozenset(excluded_uids) if excluded_uids else frozenset()
    before_cnt = len(excl)

    if action == BULK_CLEAR_ALL:
        return BulkExclusionPreview(
            action=action,
            matched_count=len(rows),
            target_uids=excl,
            newly_affected_count=before_cnt,
            total_excluded_before=before_cnt,
            total_excluded_after=0,
        )

    compiled = compile_filter_criteria(criteria)
    is_empty = criteria.is_empty()
    matched = 0
    targets: set[int] = set()

    for i, r in enumerate(rows):
        if not is_empty:
            ok = matches_compiled_filter(
                r,
                compiled,
                excl,
                name_folded=name_folded[i] if name_folded is not None else None,
                uid_str=uid_strs[i] if uid_strs is not None else None,
                club_folded=club_folded[i] if club_folded is not None else None,
                league_folded=league_folded[i] if league_folded is not None else None,
            )
            if not ok:
                continue
        matched += 1
        if action == BULK_REMOVE_FILTERED:
            if r.uid in excl:
                targets.add(r.uid)
        else:
            if not is_writer_eligible(r):
                continue
            if action == BULK_EXCLUDE_ALL_CHANGES:
                targets.add(r.uid)
            elif action == BULK_EXCLUDE_NEGATIVE and r.final_delta_pa < 0:
                targets.add(r.uid)
            elif action == BULK_EXCLUDE_POSITIVE and r.final_delta_pa > 0:
                targets.add(r.uid)

    frozen_targets = frozenset(targets)
    if action == BULK_REMOVE_FILTERED:
        newly_affected = len(frozen_targets)
        after_cnt = before_cnt - newly_affected
    else:
        newly_affected = len(frozen_targets - excl)
        after_cnt = before_cnt + newly_affected

    return BulkExclusionPreview(
        action=action,
        matched_count=matched,
        target_uids=frozen_targets,
        newly_affected_count=newly_affected,
        total_excluded_before=before_cnt,
        total_excluded_after=after_cnt,
    )
