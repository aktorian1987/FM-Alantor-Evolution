"""FMAE-016.2 — Read-Only Player Discovery Analytics Engine.

Strictly read-only, UI-independent, immutable analytics layer that consumes
existing `AnalyticsPlayerRow` (and optional UID-indexed `V2PlayerEvaluation`
references) without modifying any input data, PA proposals, or algorithm state.

Key design invariants:
- Category membership and deterministic sorting are completely independent of
  `final_delta_pa` and user exclusion sets.
- Zero hardcoded TR/EN/ZH user-facing text: every explanation is emitted as a
  structured `DiscoveryReason(code, params)` for JSON i18n rendering in FMAE-016.3.
- True immutability: all collections inside frozen dataclasses are `tuple` or
  `MappingProxyType` (never exposing mutable `dict` or `list`).
- Deterministic multi-criteria sorting (no composite Discovery Score).
- Honest injury and period semantics: never conflates accumulated multi-season
  injury relief with latest-season performance, and never treats missing/unverified
  injury coverage as proof of zero injury.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from fmde.analytics.global_analysis import AnalyticsPlayerRow, build_analytics_rows
from fmde.v2.models import V2PlayerEvaluation
from fmde.v2.service import V2PreviewBundle


class DiscoveryCategory(str, Enum):
    """Canonical FMAE Player Discovery categories."""

    RISING_TALENTS = "rising_talents"
    HIDDEN_GEMS = "hidden_gems"
    LATE_BLOOMERS = "late_bloomers"
    BREAKTHROUGH_CANDIDATES = "breakthrough_candidates"
    UNDERPERFORMERS = "underperformers"
    UNFULFILLED_POTENTIAL = "unfulfilled_potential"


DISCOVERY_CATEGORY_ORDER: tuple[DiscoveryCategory, ...] = (
    DiscoveryCategory.RISING_TALENTS,
    DiscoveryCategory.HIDDEN_GEMS,
    DiscoveryCategory.LATE_BLOOMERS,
    DiscoveryCategory.BREAKTHROUGH_CANDIDATES,
    DiscoveryCategory.UNDERPERFORMERS,
    DiscoveryCategory.UNFULFILLED_POTENTIAL,
)

# Comparable primary league performance evaluation paths (prevents mixing cameo
# substitute, youth, reserve, ambiguous, or activity-only paths into league rankings).
COMPARABLE_PERF_PATHS: frozenset[str] = frozenset({"professional"})

# Full-season baseline minute thresholds
BASE_MIN_MINUTES_RISING: int = 600
BASE_MIN_MINUTES_STANDARD: int = 900
MIN_PARTIAL_PERIOD_SCALE: float = 0.25  # Floor so tiny 1-match samples never enter Discovery

# Club reputation threshold (FM 0..10000 scale)
HIDDEN_GEM_MAX_CLUB_REP: int = 6500

# Verified injury protection threshold (days within the evaluated season)
VERIFIED_INJURY_PROTECTION_DAYS: int = 60

# Honest injury status codes
INJURY_STATUS_VERIFIED_PROTECTED: str = "verified_protected"
INJURY_STATUS_NOT_FLAGGED: str = "not_flagged"
INJURY_STATUS_UNVERIFIED: str = "unverified_or_missing"

# Period scope codes (for UI transparency in FMAE-016.3)
PERIOD_SCOPE_FULL_SEASON: str = "full_season"
PERIOD_SCOPE_MULTI_SEASON_LATEST: str = "multi_season_latest_season"
PERIOD_SCOPE_PARTIAL_ONGOING: str = "partial_ongoing_season"
PERIOD_SCOPE_SHORT_PKG_FULL_STATS: str = "short_package_full_season_stats"

# Structured reason codes (localized via JSON i18n in FMAE-016.3)
REASON_YOUNG_AGE: str = "young_age"
REASON_PRIME_OR_LATE_AGE: str = "prime_or_late_age"
REASON_MODEST_CURRENT_ABILITY: str = "modest_current_ability"
REASON_POSITIVE_PERF_DIFF: str = "positive_perf_diff"
REASON_NEGATIVE_PERF_DIFF: str = "negative_perf_diff"
REASON_HIGH_RELIABILITY: str = "high_reliability"
REASON_VERIFIED_MODEST_CLUB_REP: str = "verified_modest_club_rep"
REASON_NEAR_POTENTIAL_CEILING: str = "near_potential_ceiling"
REASON_LARGE_CA_PA_GAP: str = "large_ca_pa_gap"
REASON_AGE_WITH_REMAINING_GAP: str = "age_with_remaining_gap"
REASON_ACTIVE_MINUTES_RECORDED: str = "active_minutes_recorded"
REASON_INJURY_DATA_UNVERIFIED: str = "injury_data_unverified"


@dataclass(frozen=True, slots=True)
class DiscoveryReason:
    """Immutable, i18n-ready explanation item with verified numeric parameters."""

    code: str
    params: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.params, MappingProxyType):
            object.__setattr__(self, "params", MappingProxyType(dict(self.params)))


@dataclass(frozen=True, slots=True)
class DiscoveryPlayerEntry:
    """Immutable discovery classification record for a single player."""

    row: AnalyticsPlayerRow
    ca_pa_gap: int
    categories: tuple[DiscoveryCategory, ...]
    reasons_by_category: Mapping[DiscoveryCategory, tuple[DiscoveryReason, ...]]
    injury_status: str
    verified_injury_days: int | None = None
    multi_season_injury_relief_present: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.reasons_by_category, MappingProxyType):
            frozen_map = {
                cat: tuple(reasons)
                for cat, reasons in self.reasons_by_category.items()
            }
            object.__setattr__(self, "reasons_by_category", MappingProxyType(frozen_map))

    def reasons_for(self, category: DiscoveryCategory) -> tuple[DiscoveryReason, ...]:
        """Return the ordered explanation reasons specific to `category`."""
        return self.reasons_by_category.get(category, ())


@dataclass(frozen=True, slots=True)
class DiscoverySummary:
    """Immutable result container for all six Player Discovery categories."""

    by_category: Mapping[DiscoveryCategory, tuple[DiscoveryPlayerEntry, ...]]
    counts: Mapping[DiscoveryCategory, int]
    total_input: int
    total_valid: int
    unique_discovered_count: int
    excluded_for_injury_underperformers: int
    excluded_for_injury_unfulfilled: int
    unverified_injury_underperformers: int
    unverified_injury_unfulfilled: int
    period_scope: str
    min_minutes_rising: int
    min_minutes_standard: int
    is_multi_season: bool
    injury_data_verified: bool

    def __post_init__(self) -> None:
        if not isinstance(self.by_category, MappingProxyType):
            frozen_by_cat = {
                cat: tuple(entries)
                for cat, entries in self.by_category.items()
            }
            object.__setattr__(self, "by_category", MappingProxyType(frozen_by_cat))
        if not isinstance(self.counts, MappingProxyType):
            frozen_counts = {cat: int(cnt) for cat, cnt in self.counts.items()}
            object.__setattr__(self, "counts", MappingProxyType(frozen_counts))

    def entries_for(self, category: DiscoveryCategory) -> tuple[DiscoveryPlayerEntry, ...]:
        """Return deterministically sorted entries for `category`."""
        return self.by_category.get(category, ())


def _is_finite_number(val: float | None) -> bool:
    return val is not None and isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _is_valid_age(age: int | None) -> bool:
    return age is not None and isinstance(age, int) and not isinstance(age, bool) and age > 0


def _is_common_eligible(row: AnalyticsPlayerRow) -> bool:
    """Common eligibility gate across all 6 Discovery categories."""
    if not isinstance(row.uid, int) or isinstance(row.uid, bool) or row.uid <= 0:
        return False
    if row.is_retired:
        return False
    if not (1 <= row.ca <= 200):
        return False
    if row.old_pa is None or not (1 <= row.old_pa <= 200):
        return False
    if row.ca > row.old_pa:
        return False
    return True


def _has_comparable_league_performance(row: AnalyticsPlayerRow) -> bool:
    """Verify player has finite, comparable primary league performance signals."""
    if row.evaluation_path not in COMPARABLE_PERF_PATHS:
        return False
    if row.league_minutes < 0:
        return False
    return (
        _is_finite_number(row.league_rating)
        and _is_finite_number(row.expected_rating)
        and _is_finite_number(row.diff)
        and _is_finite_number(row.playing_time_reliability)
    )


def _resolve_period_thresholds(
    *,
    is_multi_season: bool,
    uses_ongoing_season: bool,
    period_fraction: float | None,
) -> tuple[str, int, int]:
    """Determine period scope code and effective minute thresholds.

    - Multi-season packages: latest evaluated season stats -> fixed 600 / 900 min.
    - Short packages backed by full completed season stats (`uses_ongoing_season=False`):
      underlying stats are full-season -> fixed 600 / 900 min (never mislabel as partial).
    - Short packages backed by ongoing partial season stats (`uses_ongoing_season=True`
      and finite `0 < period_fraction < 1.0`): scale minute thresholds proportionally
      with floor `MIN_PARTIAL_PERIOD_SCALE` (reliability thresholds remain unchanged).
    - Full season or unspecified period: fixed 600 / 900 min.
    """
    if is_multi_season:
        return PERIOD_SCOPE_MULTI_SEASON_LATEST, BASE_MIN_MINUTES_RISING, BASE_MIN_MINUTES_STANDARD

    if period_fraction is not None and _is_finite_number(period_fraction) and 0.0 < period_fraction < 0.999:
        if uses_ongoing_season:
            eff_scale = max(MIN_PARTIAL_PERIOD_SCALE, min(1.0, float(period_fraction)))
            min_rising = int(round(BASE_MIN_MINUTES_RISING * eff_scale))
            min_standard = int(round(BASE_MIN_MINUTES_STANDARD * eff_scale))
            return PERIOD_SCOPE_PARTIAL_ONGOING, min_rising, min_standard
        return PERIOD_SCOPE_SHORT_PKG_FULL_STATS, BASE_MIN_MINUTES_RISING, BASE_MIN_MINUTES_STANDARD

    return PERIOD_SCOPE_FULL_SEASON, BASE_MIN_MINUTES_RISING, BASE_MIN_MINUTES_STANDARD


def _assess_injury_status(
    uid: int,
    evals_by_uid: Mapping[int, V2PlayerEvaluation] | None,
    *,
    is_multi_season: bool,
    injury_data_verified: bool,
) -> tuple[str, int | None, bool]:
    """Assess injury protection status honestly without conflating missing data with zero injury.

    Returns `(injury_status, verified_injury_days, multi_season_injury_relief_present)`.
    """
    if evals_by_uid is None:
        return INJURY_STATUS_UNVERIFIED, None, False
    ev = evals_by_uid.get(uid)
    if ev is None:
        return INJURY_STATUS_UNVERIFIED, None, False

    ver_days = int(ev.verified_injury_days) if ev.verified_injury_days is not None else 0
    inj_rel = float(ev.injury_relief_amount) if _is_finite_number(ev.injury_relief_amount) else 0.0
    multi_relief_present = bool(is_multi_season and inj_rel > 0.0)

    # Verified >= 60 injury days in the evaluated season ALWAYS grants protection.
    if ver_days >= VERIFIED_INJURY_PROTECTION_DAYS:
        return INJURY_STATUS_VERIFIED_PROTECTED, ver_days, multi_relief_present

    # In single-season mode, positive injury_relief_amount belongs strictly to this season.
    # In multi-season mode, injury_relief_amount is accumulated across all seasons (`acc_inj_rel`)
    # and must NOT be conflated with latest-season performance metrics.
    if not is_multi_season and inj_rel > 0.0:
        return INJURY_STATUS_VERIFIED_PROTECTED, ver_days, False

    if not injury_data_verified:
        return INJURY_STATUS_UNVERIFIED, ver_days, multi_relief_present

    return INJURY_STATUS_NOT_FLAGGED, ver_days, multi_relief_present


def _sort_key_perf_positive(entry: DiscoveryPlayerEntry) -> tuple[float, float, int, int, int]:
    """Rising Talents / Hidden Gems / Late Bloomers: diff DESC, reliability DESC, league_minutes DESC, CA DESC, UID ASC."""
    r = entry.row
    diff = float(r.diff) if _is_finite_number(r.diff) else float("-inf")
    rel = float(r.playing_time_reliability) if _is_finite_number(r.playing_time_reliability) else float("-inf")
    return (-diff, -rel, -int(r.league_minutes), -int(r.ca), int(r.uid))


def _sort_key_breakthrough(entry: DiscoveryPlayerEntry) -> tuple[float, int, float, int, int]:
    """Breakthrough Candidates: diff DESC, gap ASC, reliability DESC, CA DESC, UID ASC."""
    r = entry.row
    diff = float(r.diff) if _is_finite_number(r.diff) else float("-inf")
    rel = float(r.playing_time_reliability) if _is_finite_number(r.playing_time_reliability) else float("-inf")
    return (-diff, int(entry.ca_pa_gap), -rel, -int(r.ca), int(r.uid))


def _sort_key_underperformers(entry: DiscoveryPlayerEntry) -> tuple[float, float, int, int]:
    """Underperformers: diff ASC, reliability DESC, CA DESC, UID ASC."""
    r = entry.row
    diff = float(r.diff) if _is_finite_number(r.diff) else float("inf")
    rel = float(r.playing_time_reliability) if _is_finite_number(r.playing_time_reliability) else float("-inf")
    return (diff, -rel, -int(r.ca), int(r.uid))


def _sort_key_unfulfilled(entry: DiscoveryPlayerEntry) -> tuple[int, int, int, int]:
    """Unfulfilled Potential: gap DESC, old_pa DESC, age ASC, UID ASC."""
    r = entry.row
    old_pa = int(r.old_pa) if r.old_pa is not None else -1
    age = int(r.age) if _is_valid_age(r.age) else 999
    return (-int(entry.ca_pa_gap), -old_pa, age, int(r.uid))


_SORT_KEYS = {
    DiscoveryCategory.RISING_TALENTS: _sort_key_perf_positive,
    DiscoveryCategory.HIDDEN_GEMS: _sort_key_perf_positive,
    DiscoveryCategory.LATE_BLOOMERS: _sort_key_perf_positive,
    DiscoveryCategory.BREAKTHROUGH_CANDIDATES: _sort_key_breakthrough,
    DiscoveryCategory.UNDERPERFORMERS: _sort_key_underperformers,
    DiscoveryCategory.UNFULFILLED_POTENTIAL: _sort_key_unfulfilled,
}


def compute_player_discovery(
    rows: Iterable[AnalyticsPlayerRow],
    *,
    evals_by_uid: Mapping[int, V2PlayerEvaluation] | None = None,
    is_multi_season: bool = False,
    uses_ongoing_season: bool = False,
    period_fraction: float | None = None,
    injury_data_verified: bool = True,
) -> DiscoverySummary:
    """Classify and deterministically rank players across the 6 Discovery categories.

    Strictly read-only: never mutates `rows`, `evals_by_uid`, or any PA values.
    Independent of user exclusion sets and `final_delta_pa`.
    Complexity: O(N) single-pass classification + O(K log K) per-category sorting.
    """
    period_scope, min_min_rising, min_min_std = _resolve_period_thresholds(
        is_multi_season=is_multi_season,
        uses_ongoing_season=uses_ongoing_season,
        period_fraction=period_fraction,
    )

    buckets: dict[DiscoveryCategory, list[DiscoveryPlayerEntry]] = {
        cat: [] for cat in DISCOVERY_CATEGORY_ORDER
    }

    total_input = 0
    total_valid = 0
    unique_discovered = 0
    excl_inj_under = 0
    excl_inj_unful = 0
    unver_inj_under = 0
    unver_inj_unful = 0

    for row in rows:
        total_input += 1
        if not _is_common_eligible(row):
            continue
        total_valid += 1

        ca = row.ca
        old_pa = row.old_pa  # guaranteed int in 1..200 by _is_common_eligible
        assert old_pa is not None
        gap = old_pa - ca
        age = row.age
        age_ok = _is_valid_age(age)

        has_perf = _has_comparable_league_performance(row)
        cats: list[DiscoveryCategory] = []
        reasons_map: dict[DiscoveryCategory, tuple[DiscoveryReason, ...]] = {}

        injury_assessed = False
        inj_status = INJURY_STATUS_UNVERIFIED
        ver_inj_days: int | None = None
        multi_rel_present = False

        def _get_injury() -> tuple[str, int | None, bool]:
            nonlocal injury_assessed, inj_status, ver_inj_days, multi_rel_present
            if not injury_assessed:
                inj_status, ver_inj_days, multi_rel_present = _assess_injury_status(
                    row.uid,
                    evals_by_uid,
                    is_multi_season=is_multi_season,
                    injury_data_verified=injury_data_verified,
                )
                injury_assessed = True
            return inj_status, ver_inj_days, multi_rel_present

        if has_perf:
            diff = float(row.diff)  # type: ignore[arg-type]
            rel = float(row.playing_time_reliability)  # type: ignore[arg-type]
            lg_rat = float(row.league_rating)  # type: ignore[arg-type]
            exp_rat = float(row.expected_rating)  # type: ignore[arg-type]
            lg_min = int(row.league_minutes)

            # A. Rising Talents
            if (
                age_ok
                and age <= 21  # type: ignore[operator]
                and ca >= 85
                and lg_min >= min_min_rising
                and rel >= 0.50
                and diff >= 0.15
            ):
                cats.append(DiscoveryCategory.RISING_TALENTS)
                reasons_map[DiscoveryCategory.RISING_TALENTS] = (
                    DiscoveryReason(REASON_YOUNG_AGE, {"age": age}),
                    DiscoveryReason(
                        REASON_POSITIVE_PERF_DIFF,
                        {"diff": round(diff, 3), "rating": round(lg_rat, 2), "expected": round(exp_rat, 2)},
                    ),
                    DiscoveryReason(
                        REASON_HIGH_RELIABILITY,
                        {"reliability_pct": int(round(rel * 100)), "minutes": lg_min},
                    ),
                )

            # B. Hidden Gems
            if (
                age_ok
                and age <= 29  # type: ignore[operator]
                and 90 <= ca <= 138
                and (row.club_reputation is None or row.club_reputation <= HIDDEN_GEM_MAX_CLUB_REP)
                and lg_min >= min_min_std
                and rel >= 0.60
                and diff >= 0.20
            ):
                cats.append(DiscoveryCategory.HIDDEN_GEMS)
                hg_reasons: list[DiscoveryReason] = [
                    DiscoveryReason(REASON_MODEST_CURRENT_ABILITY, {"ca": ca}),
                    DiscoveryReason(
                        REASON_POSITIVE_PERF_DIFF,
                        {"diff": round(diff, 3), "rating": round(lg_rat, 2), "expected": round(exp_rat, 2)},
                    ),
                    DiscoveryReason(
                        REASON_HIGH_RELIABILITY,
                        {"reliability_pct": int(round(rel * 100)), "minutes": lg_min},
                    ),
                ]
                # Only emit club reputation reason when club reputation is actually known and verified
                if row.club_reputation is not None and row.club_reputation <= HIDDEN_GEM_MAX_CLUB_REP:
                    hg_reasons.append(
                        DiscoveryReason(REASON_VERIFIED_MODEST_CLUB_REP, {"club_reputation": int(row.club_reputation)})
                    )
                reasons_map[DiscoveryCategory.HIDDEN_GEMS] = tuple(hg_reasons)

            # C. Late Bloomers (no historical CA growth claim!)
            if (
                age_ok
                and 24 <= age <= 32  # type: ignore[operator]
                and 100 <= ca <= 145
                and lg_min >= min_min_std
                and rel >= 0.60
                and diff >= 0.22
            ):
                cats.append(DiscoveryCategory.LATE_BLOOMERS)
                reasons_map[DiscoveryCategory.LATE_BLOOMERS] = (
                    DiscoveryReason(REASON_PRIME_OR_LATE_AGE, {"age": age}),
                    DiscoveryReason(REASON_MODEST_CURRENT_ABILITY, {"ca": ca}),
                    DiscoveryReason(
                        REASON_POSITIVE_PERF_DIFF,
                        {"diff": round(diff, 3), "rating": round(lg_rat, 2), "expected": round(exp_rat, 2)},
                    ),
                    DiscoveryReason(
                        REASON_HIGH_RELIABILITY,
                        {"reliability_pct": int(round(rel * 100)), "minutes": lg_min},
                    ),
                )

            # D. Breakthrough Candidates (PA increase NOT required)
            if (
                age_ok
                and age <= 29  # type: ignore[operator]
                and ca >= 105
                and 0 <= gap <= 8
                and lg_min >= min_min_std
                and rel >= 0.60
                and diff >= 0.20
            ):
                cats.append(DiscoveryCategory.BREAKTHROUGH_CANDIDATES)
                reasons_map[DiscoveryCategory.BREAKTHROUGH_CANDIDATES] = (
                    DiscoveryReason(
                        REASON_NEAR_POTENTIAL_CEILING,
                        {"ca": ca, "old_pa": old_pa, "gap": gap},
                    ),
                    DiscoveryReason(
                        REASON_POSITIVE_PERF_DIFF,
                        {"diff": round(diff, 3), "rating": round(lg_rat, 2), "expected": round(exp_rat, 2)},
                    ),
                    DiscoveryReason(
                        REASON_HIGH_RELIABILITY,
                        {"reliability_pct": int(round(rel * 100)), "minutes": lg_min},
                    ),
                )

            # E. Underperformers (exclude verified injury-protected players)
            if ca >= 105 and lg_min >= min_min_std and rel >= 0.60 and diff <= -0.22:
                st, _, _ = _get_injury()
                if st == INJURY_STATUS_VERIFIED_PROTECTED:
                    excl_inj_under += 1
                else:
                    if st == INJURY_STATUS_UNVERIFIED:
                        unver_inj_under += 1
                    cats.append(DiscoveryCategory.UNDERPERFORMERS)
                    up_reasons: list[DiscoveryReason] = [
                        DiscoveryReason(
                            REASON_NEGATIVE_PERF_DIFF,
                            {"diff": round(diff, 3), "rating": round(lg_rat, 2), "expected": round(exp_rat, 2)},
                        ),
                        DiscoveryReason(
                            REASON_HIGH_RELIABILITY,
                            {"reliability_pct": int(round(rel * 100)), "minutes": lg_min},
                        ),
                    ]
                    if st == INJURY_STATUS_UNVERIFIED:
                        up_reasons.append(DiscoveryReason(REASON_INJURY_DATA_UNVERIFIED, {}))
                    reasons_map[DiscoveryCategory.UNDERPERFORMERS] = tuple(up_reasons)

        # F. Unfulfilled Potential (current CA-PA gap; not proof of failed historical development)
        if (
            age_ok
            and 24 <= age <= 29  # type: ignore[operator]
            and ca >= 95
            and old_pa >= 135
            and gap >= 20
            and row.total_minutes > 0
            and row.status != "skipped"
        ):
            st, _, _ = _get_injury()
            if st == INJURY_STATUS_VERIFIED_PROTECTED:
                excl_inj_unful += 1
            else:
                if st == INJURY_STATUS_UNVERIFIED:
                    unver_inj_unful += 1
                cats.append(DiscoveryCategory.UNFULFILLED_POTENTIAL)
                uf_reasons: list[DiscoveryReason] = [
                    DiscoveryReason(
                        REASON_LARGE_CA_PA_GAP,
                        {"ca": ca, "old_pa": old_pa, "gap": gap},
                    ),
                    DiscoveryReason(
                        REASON_AGE_WITH_REMAINING_GAP,
                        {"age": age, "gap": gap},
                    ),
                    DiscoveryReason(
                        REASON_ACTIVE_MINUTES_RECORDED,
                        {"total_minutes": int(row.total_minutes)},
                    ),
                ]
                if st == INJURY_STATUS_UNVERIFIED:
                    uf_reasons.append(DiscoveryReason(REASON_INJURY_DATA_UNVERIFIED, {}))
                reasons_map[DiscoveryCategory.UNFULFILLED_POTENTIAL] = tuple(uf_reasons)

        if cats:
            unique_discovered += 1
            entry = DiscoveryPlayerEntry(
                row=row,
                ca_pa_gap=gap,
                categories=tuple(cats),
                reasons_by_category=MappingProxyType(reasons_map),
                injury_status=inj_status if injury_assessed else INJURY_STATUS_UNVERIFIED,
                verified_injury_days=ver_inj_days if injury_assessed else None,
                multi_season_injury_relief_present=multi_rel_present if injury_assessed else False,
            )
            for cat in cats:
                buckets[cat].append(entry)

    sorted_by_cat: dict[DiscoveryCategory, tuple[DiscoveryPlayerEntry, ...]] = {}
    counts: dict[DiscoveryCategory, int] = {}
    for cat in DISCOVERY_CATEGORY_ORDER:
        entries = buckets[cat]
        entries.sort(key=_SORT_KEYS[cat])
        sorted_by_cat[cat] = tuple(entries)
        counts[cat] = len(entries)

    return DiscoverySummary(
        by_category=MappingProxyType(sorted_by_cat),
        counts=MappingProxyType(counts),
        total_input=total_input,
        total_valid=total_valid,
        unique_discovered_count=unique_discovered,
        excluded_for_injury_underperformers=excl_inj_under,
        excluded_for_injury_unfulfilled=excl_inj_unful,
        unverified_injury_underperformers=unver_inj_under,
        unverified_injury_unfulfilled=unver_inj_unful,
        period_scope=period_scope,
        min_minutes_rising=min_min_rising,
        min_minutes_standard=min_min_std,
        is_multi_season=is_multi_season,
        injury_data_verified=injury_data_verified,
    )


def compute_player_discovery_from_bundle(
    bundle: V2PreviewBundle,
    rows: Sequence[AnalyticsPlayerRow] | None = None,
) -> DiscoverySummary:
    """Convenience read-only wrapper extracting period and injury metadata from `V2PreviewBundle`."""
    analytics_rows = rows if rows is not None else build_analytics_rows(bundle)
    pkg = bundle.package_result
    plan = pkg.plan
    is_multi = len(pkg.seasons_evaluated) > 1
    uses_ongoing = bool(getattr(plan, "uses_ongoing_season", False))
    period_fraction = float(getattr(plan, "period_fraction", 1.0))

    # Determine whether injury coverage was verified for the evaluated window
    # (check telemetry or missing_data_notes — never assume verified when unverified).
    inj_verified = bool(bundle.telemetry.get("injury_data_verified", False))
    if not inj_verified and bundle.source_kind == "live":
        # Live sessions without explicit False telemetry: check if unverified warning was added
        notes = getattr(plan, "missing_data_notes", ()) or ()
        has_unver_note = any("Sakatlık verisi doğrulanamadığı" in str(n) for n in notes)
        inj_verified = not has_unver_note

    evals_by_uid = {ev.uid: ev for ev in pkg.evaluations}
    return compute_player_discovery(
        analytics_rows,
        evals_by_uid=evals_by_uid,
        is_multi_season=is_multi,
        uses_ongoing_season=uses_ongoing,
        period_fraction=period_fraction,
        injury_data_verified=inj_verified,
    )
