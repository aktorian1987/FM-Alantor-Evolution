"""Read-only explanations of completed v2 previews. None means unavailable.

Prepare once per analysis generation. Only the generation owner supplies the
current token and exclusions on lookup. No global cache or engine invocation.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Mapping

from .global_analysis import AnalyticsPlayerRow, build_analytics_rows, is_writer_eligible
from .player_discovery import DiscoveryCategory, DiscoverySummary
from .player_filter import effective_pa

if TYPE_CHECKING:
    from fmde.v2.models import V2PlayerEvaluation
    from fmde.v2.service import V2PreviewBundle


class InsightOutcome(StrEnum):
    INCREASED = "increased"
    DECREASED = "decreased"
    UNCHANGED_ALGORITHM = "unchanged_algorithm"
    UNCHANGED_EXCLUDED = "unchanged_excluded"
    WRITER_INELIGIBLE = "writer_ineligible"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class InsightReason:
    code: str
    params: Mapping[str, int | float | str | None] = field(default_factory=dict)

    def __post_init__(self):
        values = dict(self.params)
        if any(type(k) is not str or type(v) not in (int, float, str, type(None))
               for k, v in values.items()):
            raise TypeError("scalar_params_required")
        object.__setattr__(self, "params", MappingProxyType(values))


@dataclass(frozen=True, slots=True)
class MechanismContribution:
    code: str
    delta: int


@dataclass(frozen=True, slots=True)
class SeasonHistoryItem:
    season_year: int | None
    club_name: str | None
    competition_ref: int | None
    appearances: int | None
    starts: int | None
    subs: int | None
    minutes: int | None
    average_rating: float | None

    @classmethod
    def from_row(cls, row):
        starts = getattr(row, "starts", None)
        subs = getattr(row, "substitute_appearances", getattr(row, "subs", None))
        apps = getattr(row, "appearances", None)
        if apps is None and starts is not None and subs is not None:
            apps = starts + subs
        return cls(getattr(row, "season_year", None), getattr(row, "club_name", None),
                   getattr(row, "competition_reference", getattr(row, "competition_ref", None)),
                   apps, starts, subs, getattr(row, "minutes", None),
                   getattr(row, "average_rating", None))


@dataclass(frozen=True, slots=True)
class Performance:
    """Single season or last evaluation only. Counts are populated on pro/sub paths."""
    path: str
    league_apps: int | None
    league_minutes: int | None
    total_apps: int | None
    total_minutes: int | None
    rating: float | None
    expected_rating: float | None
    diff: float | None
    playing_time_reliability: float | None
    verified_injury_days: int | None


@dataclass(frozen=True, slots=True)
class PlayerEvolutionInsight:
    analysis_generation: int
    uid: int
    name: str
    club_name: str | None
    age: int | None
    ca: int
    current_pa: int | None
    proposed_pa: int | None
    effective_pa: int | None
    proposed_delta: int | None
    effective_delta: int | None
    writer_eligible: bool
    is_excluded: bool
    status: str
    data_confidence: str
    outcome: InsightOutcome
    is_multi_season: bool
    period_fraction: float
    package_max_cap: int
    latest: Performance
    # Package totals (including raw_pro_delta, which also covers substitutes).
    mechanisms: tuple[MechanismContribution, ...]
    raw_pro_delta: int | None
    raw_total_delta: float | None
    unapplied_due_to_caps: float | None
    pre_balance_delta: int | None
    protective_balance_delta: int | None
    base_activity_loss: float | None
    injury_relief_amount: float | None
    reconciled: bool | None
    # Single season only.
    virtual_season_net: int | None
    breakthrough_raw: float | None
    breakthrough_unapplied: float | None
    inactivity_months: float | None
    injury_ratio: float | None
    ca_budget_conflict: bool | None
    primary_reasons: tuple[InsightReason, ...]
    context: tuple[InsightReason, ...]
    warnings: tuple[InsightReason, ...]
    discovery_categories: tuple[DiscoveryCategory, ...] | None
    season_history: tuple[SeasonHistoryItem, ...]

    @property
    def ca_pa_gap(self):
        return None if self.current_pa is None else self.current_pa - self.ca


@dataclass(frozen=True, slots=True)
class PlayerInsightIndex:
    analysis_generation: int
    evaluations: Mapping[int, V2PlayerEvaluation]
    rows: Mapping[int, AnalyticsPlayerRow]
    history: Mapping[int, tuple[SeasonHistoryItem, ...]]
    categories: Mapping[int, tuple[DiscoveryCategory, ...]] | None
    multi: bool
    injury_verified: bool
    fraction: float
    cap: int
    deadband: float
    up_block_ca: int


def prepare_player_insights(bundle: V2PreviewBundle, *, analysis_generation: int,
                            discovery: tuple[int, DiscoverySummary] | None = None) -> PlayerInsightIndex:
    """Bind a completed preview and optionally its generation-tagged Discovery result."""
    pkg = bundle.package_result
    categories = None
    verified = bool(bundle.telemetry.get("injury_data_verified", False))
    if discovery is not None:
        generation, summary = discovery
        if generation != analysis_generation:
            raise ValueError("stale_discovery")
        verified = bundle.telemetry.get("injury_data_verified", summary.injury_data_verified)
        memberships = defaultdict(list)
        for category, entries in summary.by_category.items():
            for entry in entries:
                memberships[entry.row.uid].append(category)
        categories = MappingProxyType({k: tuple(sorted(v, key=lambda c: c.value))
                                       for k, v in memberships.items()})

    history = defaultdict(list)
    for record in bundle.loaded.season_history_rows:
        history[record.player_uid].append(SeasonHistoryItem.from_row(record))
    # Drop unused mutable audit metadata; never retain the bundle itself.
    empty = MappingProxyType({})
    evaluations = {e.uid: replace(e, metadata=empty) for e in pkg.evaluations}
    rows = {r.uid: r if isinstance(r.natural_positions, tuple)
            else replace(r, natural_positions=tuple(r.natural_positions))
            for r in build_analytics_rows(bundle)}
    return PlayerInsightIndex(
        analysis_generation, MappingProxyType(evaluations), MappingProxyType(rows),
        MappingProxyType({k: tuple(v) for k, v in history.items()}), categories,
        len(pkg.seasons_evaluated) > 1, verified, pkg.plan.period_fraction,
        pkg.plan.package_max_cap, pkg.config.deadband, pkg.config.up_block_ca)


def _unchanged(e, index, parts, balanced, reconciled):
    if balanced and reconciled:
        return "protective_balance_zeroed"
    if index.multi or not reconciled:
        return "unknown"
    if any(p.delta for p in parts):
        if e.raw_total_delta == 0:
            return "offsetting_mechanisms"
        if e.ca_budget_conflict:
            return "ca_budget_conflict"
        if e.raw_total_delta < 0 and e.old_pa == e.ca:
            return "ca_floor"
        if e.raw_total_delta > 0 and e.old_pa == 200:
            return "pa_ceiling"
        return "unknown"
    if e.evaluation_path != "professional" or e.old_pa is None:
        return "unknown"
    if e.raw_pro_delta:
        rel = e.playing_time_reliability
        if (index.fraction == 1 and rel is not None and 0 <= rel < 1
                and e.ca <= e.old_pa + e.raw_pro_delta <= 200
                and abs(e.raw_pro_delta) * rel < 0.5):
            return "reliability_rounding"
        return "unknown"
    net = e.virtual_season_net
    # The stored professional diff is rounded to four decimal places.
    # A displayed value on the boundary does not prove the original comparison.
    if net == 0 and e.diff is not None and abs(e.diff) + 0.00005 < index.deadband:
        return "within_deadband"
    if e.age is not None and e.age <= 24:
        if net < 0 and e.ca == e.old_pa:
            return "ca_floor"
        if net > 0 and e.ca < index.up_block_ca and e.old_pa == 200:
            return "pa_ceiling"
    if (e.age is not None and e.age > 24 and net > 0 and e.ca < index.up_block_ca
            and e.ca + net <= e.old_pa):
        return "adult_threshold_not_crossed"
    return "unknown"


def build_player_evolution_insight(
    uid: int, *, index: PlayerInsightIndex, analysis_generation: int,
    excluded_uids: set[int] | frozenset[int] = frozenset(),
) -> PlayerEvolutionInsight | None:
    if index.analysis_generation != analysis_generation:
        raise ValueError("stale_analysis")
    e = index.evaluations.get(uid)
    if e is None:
        return None
    row = index.rows[uid]
    eligible = is_writer_eligible(row)
    excluded = uid in excluded_uids
    applied = effective_pa(row, excluded_uids)
    delta = e.final_delta_pa
    skipped = e.status == "skipped"
    multi = index.multi
    single = not multi and not skipped
    rated = e.evaluation_path in ("professional", "substitute") and not skipped
    before = e.pre_balance_delta_pa
    if before is None and not e.protective_balance_delta:
        before = delta

    parts = () if skipped else tuple(MechanismContribution(code, value) for code, value in (
        ("professional", e.pro_delta), ("substitute", e.sub_delta),
        ("youth", e.youth_delta), ("reserve", e.reserve_delta),
        ("ambiguous_non_competitive", e.ambiguous_delta),
        ("breakthrough", e.breakthrough_delta), ("roll_season", e.roll_season_delta),
        ("inactivity", e.activity_delta), ("injury", e.injury_delta)))
    reconciled = None if skipped else (
        before is not None and sum(p.delta for p in parts) == e.raw_total_delta
        and e.raw_total_delta - e.unapplied_due_to_caps == before
        and before + e.protective_balance_delta == delta
        and e.old_pa is not None and e.old_pa + delta == e.new_pa)
    balanced = before is not None and before < 0 and e.protective_balance_delta > 0

    reasons, context, warnings = [], [], []
    if multi:
        warnings.extend((InsightReason("latest_performance_cumulative_deltas"),
                         InsightReason("expectations_use_current_ca"),
                         InsightReason("single_season_intermediates_unavailable")))
    if not index.injury_verified:
        warnings.append(InsightReason("injury_coverage_unverified"))
    if reconciled is False:
        warnings.append(InsightReason("unreconciled"))
    if rated and e.diff is not None and abs(e.diff) <= index.deadband:
        context.append(InsightReason("reported_diff_within_deadband", {"threshold": index.deadband}))
    if rated and e.playing_time_reliability is not None:
        context.append(InsightReason("latest_reliability", {"value": e.playing_time_reliability}))
    if index.fraction != 1:
        context.append(InsightReason("period_fraction", {"value": index.fraction}))
    if multi or (rated and (index.fraction != 1 or e.evaluation_path == "substitute")):
        warnings.append(InsightReason("reliability_effect_not_isolated"))
    elif rated and e.raw_pro_delta != e.pro_delta:
        context.append(InsightReason("professional_scaling", {
            "raw": e.raw_pro_delta, "applied": e.pro_delta,
        }))
        if (e.playing_time_reliability is None or e.old_pa is None
                or not (e.ca <= e.old_pa + e.raw_pro_delta <= 200)):
            warnings.append(InsightReason("reliability_effect_not_isolated"))
    if not skipped:
        if e.unapplied_due_to_caps:
            context.append(InsightReason("budget_unapplied", {"amount": e.unapplied_due_to_caps}))
        if e.injury_relief_amount:
            context.append(InsightReason("injury_relief_in_activity", {"amount": e.injury_relief_amount}))
        if balanced and reconciled:
            reasons.append(InsightReason("protective_balance", {"before": before, "after": delta,
                                                                "adjustment": e.protective_balance_delta}))
    if skipped:
        outcome = InsightOutcome.SKIPPED
        reasons.append(InsightReason("skipped"))
        if e.old_pa is None:
            context.append(InsightReason("missing_pa"))
        elif row.is_retired:
            context.append(InsightReason("retired"))
        else:
            # Only this activity skip carries DUSUK_KISMI in the frozen engine.
            # It does not explain professional eligibility.
            if not multi and e.evaluation_path == "skipped" and e.data_confidence == "DUSUK_KISMI":
                context.append(InsightReason("activity_unverified_injury_duration"))
            reasons.append(InsightReason("unknown"))
    elif not delta:
        outcome = InsightOutcome.UNCHANGED_ALGORITHM
        if multi:
            context.append(InsightReason("multi_season_net_zero"))
        reasons.append(InsightReason(_unchanged(e, index, parts, balanced, reconciled)))
    else:
        if reconciled:
            reasons.extend(InsightReason(p.code, {"delta": p.delta}) for p in parts if p.delta)
        else:
            reasons.append(InsightReason("unknown"))
        if not eligible:
            outcome = InsightOutcome.WRITER_INELIGIBLE
            reasons.append(InsightReason("writer_ineligible"))
        elif excluded:
            outcome = InsightOutcome.UNCHANGED_EXCLUDED
            reasons.append(InsightReason("user_excluded"))
        else:
            outcome = InsightOutcome.INCREASED if delta > 0 else InsightOutcome.DECREASED

    history = sorted(index.history.get(uid, ()), key=lambda h: (
        h.season_year is None, -(h.season_year or 0), h.club_name or "",
        h.competition_ref is None, h.competition_ref or 0,
        h.club_name is None, *((v is None, v) for v in (
            h.appearances, h.starts, h.subs, h.minutes, h.average_rating))))
    return PlayerEvolutionInsight(
        analysis_generation=analysis_generation, uid=uid, name=row.name, age=row.age,
        club_name=row.club_name, ca=e.ca, current_pa=e.old_pa, proposed_pa=e.new_pa,
        effective_pa=applied, proposed_delta=delta if e.old_pa is not None and e.new_pa is not None else None,
        effective_delta=None if applied is None else applied - e.old_pa,
        writer_eligible=eligible, is_excluded=excluded, status=e.status,
        data_confidence=e.data_confidence, outcome=outcome, is_multi_season=multi,
        period_fraction=index.fraction, package_max_cap=index.cap,
        latest=Performance(e.evaluation_path, e.league_apps if rated else None,
                           e.league_minutes if rated else None, e.total_apps if rated else None,
                           e.total_minutes if rated else None, e.league_rating, e.expected_rating,
                           e.diff, e.playing_time_reliability,
                           e.verified_injury_days if index.injury_verified and not skipped else None),
        mechanisms=parts, raw_pro_delta=e.raw_pro_delta if rated or (multi and not skipped) else None,
        raw_total_delta=None if skipped else e.raw_total_delta,
        unapplied_due_to_caps=None if skipped else e.unapplied_due_to_caps,
        pre_balance_delta=None if skipped else before,
        protective_balance_delta=None if skipped else e.protective_balance_delta,
        base_activity_loss=None if skipped else e.base_activity_loss,
        injury_relief_amount=None if skipped else e.injury_relief_amount,
        reconciled=reconciled, virtual_season_net=e.virtual_season_net if single and rated else None,
        breakthrough_raw=e.breakthrough_raw if single else None,
        breakthrough_unapplied=e.breakthrough_unapplied if single else None,
        inactivity_months=e.inactivity_months if single else None,
        injury_ratio=e.injury_ratio if single and index.injury_verified else None,
        ca_budget_conflict=e.ca_budget_conflict if single else None,
        primary_reasons=tuple(reasons), context=tuple(context), warnings=tuple(warnings),
        discovery_categories=None if index.categories is None else index.categories.get(uid, ()),
        season_history=tuple(history))
