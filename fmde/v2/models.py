"""Canonical data structures for FMDE Algorithm v2.0 Engine (FMD-012)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from fmde.models import PosGroup


@dataclass(frozen=True, slots=True)
class InjuryInterval:
    """A verified realized injury date interval (`start_date <= end_date <= game_date`)."""

    start_date: date
    end_date: date
    severity_code: int | None = None
    source: str = "verified_interval"


@dataclass(frozen=True, slots=True)
class YouthCompetitionRecord:
    """Normalized youth/reserve/ambiguous performance record for a player."""

    player_uid: int
    season_year: int
    competition_uid: int
    competition_name: str
    category: str  # "official_youth", "official_reserve", "ambiguous_non_comp", "verified_friendly"
    club_uid: int | None
    apps: int
    starts: int
    subs: int
    minutes: int
    average_rating: float | None
    is_verified_official: bool = False


@dataclass(frozen=True, slots=True)
class PlayerActivityContext:
    """Verified activity, free-agent, offseason, and injury-relief context for a player."""

    player_uid: int
    unique_total_minutes: int = 0
    friendly_minutes: int = 0
    youth_reserve_minutes: int = 0
    is_free_agent: bool = False
    left_last_club_date: date | None = None
    inactivity_months_verified: float | None = None
    is_offseason_or_not_started: bool = False
    has_match_opportunity_evidence: bool = False
    verified_injury_intervals: tuple[InjuryInterval, ...] = ()
    has_unverified_duration_injury: bool = False  # e.g., historical sev 2/3 without end_date
    season_fraction: float = 1.0
    period_days: float = 365.0


@dataclass(slots=True)
class V2PlayerSeasonState:
    """Per-player state (used inside multi-season packages & RollSeason; NEVER blocks new independent packages)."""

    player_uid: int
    season_year: int
    season_net_applied: int = 0
    pos_perf_applied: int = 0
    pro_applied: int = 0
    youth_applied: int = 0
    reserve_applied: int = 0
    ambiguous_applied: int = 0
    breakthrough_applied: int = 0
    activity_applied: int = 0
    injury_applied: int = 0
    roll_season_applied: int = 0
    activity_residual: float = 0.0
    injury_residual: float = 0.0
    activity_episode_active: bool = False
    activity_episode_loss_applied: float = 0.0
    injury_episode_loss_applied: float = 0.0
    bad_seasons: int = 0
    last_roll_season_year: int | None = None


@dataclass(frozen=True, slots=True)
class V2PlayerEvaluation:
    """Full auditable v2.0 evaluation result for desktop UI, CSV/JSON reports, and PA-only writers."""

    uid: int
    unique_id: int
    name: str
    age: int | None
    club_name: str | None
    pos_group: PosGroup
    season_year: int | None
    competition_ref: int | None
    ca: int
    old_pa: int | None
    new_pa: int | None

    # Per-mechanism PA contributions
    pro_delta: int
    youth_delta: int
    reserve_delta: int
    ambiguous_delta: int
    breakthrough_delta: int
    activity_delta: int
    injury_delta: int  # Always 0 in v2.0 (§10: independent injury penalty removed)
    roll_season_delta: int

    # Raw vs applied accounting
    raw_total_delta: float
    unapplied_due_to_caps: float
    final_delta_pa: int

    # Audit & transparency
    evaluation_path: str  # "professional", "official_youth", "official_reserve", "ambiguous_non_comp", "activity", "skipped"
    data_confidence: str  # "KESIN", "YAKLASIK", "DUSUK_KISMI", "YETERSIZ", "YUKSEK", "ORTA", "BELIRSIZ"
    status: str  # "evaluated_up", "evaluated_down", "evaluated_unchanged", "skipped"
    reason: str
    virtual_season_net: int = 0
    diff: float | None = None
    expected_rating: float | None = None
    league_rating: float | None = None
    league_apps: int = 0
    league_minutes: int = 0
    verified_injury_days: int = 0
    inactivity_months: float | None = None
    base_activity_loss: float = 0.0
    injury_relief_amount: float = 0.0
    injury_ratio: float = 0.0
    sub_delta: int = 0
    total_apps: int = 0
    total_minutes: int = 0
    playing_time_reliability: float | None = None
    raw_pro_delta: int = 0
    breakthrough_raw: float = 0.0
    breakthrough_unapplied: float = 0.0
    ca_budget_conflict: bool = False
    pre_balance_delta_pa: int | None = None
    protective_balance_delta: int = 0
    metadata: dict = field(default_factory=dict)
