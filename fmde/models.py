"""Canonical domain models for FM Dynamic Evolution (FMDE) — PA-only scope."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path


class PosGroup(str, Enum):
    UNKNOWN = "Unknown"
    GK = "GK"
    DEF = "DEF"
    MID = "MID"
    ATT = "ATT"


@dataclass(frozen=True, slots=True)
class SaveMetadata:
    path: Path
    file_size: int
    game: str
    build: str
    build_number: int
    db_version: str
    game_date: date
    section_count: int


@dataclass(frozen=True, slots=True)
class PlayerRecord:
    uid: int
    unique_id: int | None
    name: str
    age: int | None
    birth_date: date | None
    club_uid: int | None
    club_name: str | None
    club_reputation: int | None
    natural_positions: tuple[str, ...]
    pos_group: PosGroup
    ca: int
    pa: int | None
    pa_range_code: int | None
    on_loan: bool
    loan_parent_club_uid: int | None
    is_newgen: bool
    is_retired: bool
    # Optional read-only metadata for analytics (FMAE-010.2, independent fields; never alters PA math)
    nation_uid: int | None = None
    nation_name: str | None = None
    club_nation_uid: int | None = None
    club_nation_name: str | None = None
    current_comp_uid: int | None = None
    current_comp_name: str | None = None
    current_comp_nation_uid: int | None = None
    current_comp_nation_name: str | None = None
    # Verified newgen classification: "REAL" | "NEWGEN" (live player_made_by_game bit) | "UNKNOWN" (disk save)
    newgen_status: str = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class SeasonLeagueRecord:
    """Normalized performance record for one player in one completed season & league."""

    player_uid: int
    season_year: int
    competition_ref: int
    club_uid: int | None
    club_name: str | None
    is_active_league: bool
    league_apps: int
    league_starts: int
    league_subs: int
    league_minutes: int
    league_rating: float | None
    cont_apps: int
    cont_rating: float | None
    cup_apps: int
    cup_rating: float | None
    club_total_apps: int
    club_total_minutes: int
    transferred_in_season: bool
    stint_count: int


@dataclass(frozen=True, slots=True)
class PAEdit:
    """Validated PA-only edit request targeting one player by internal `uid`."""

    uid: int
    new_pa: int
    expected_unique_id: int | None = None
    reason: str = ""


@dataclass(frozen=True, slots=True)
class PlayerPAEvaluation:
    """Result of evaluating one player with the standalone FMDY PA algorithm."""

    uid: int
    unique_id: int | None
    name: str
    age: int | None
    club_name: str | None
    pos_group: PosGroup
    is_newgen: bool
    season_year: int | None
    competition_ref: int | None
    is_active_league: bool
    ca: int
    old_pa: int | None
    new_pa: int | None
    delta_pa: int
    virtual_season_net: int
    league_apps: int
    league_minutes: int
    league_rating: float | None
    expected_rating: float | None
    diff: float | None
    status: str  # "evaluated_up", "evaluated_down", "evaluated_unchanged", "skipped"
    reason: str
    club_total_apps: int = 0
    club_total_minutes: int = 0


@dataclass(frozen=True, slots=True)
class PARewriteReport:
    source_path: Path
    output_path: Path
    source_sha256_before: str
    source_sha256_after: str
    edited_count: int
    db_decompressed_size: int
    orig_db_compressed: int
    new_db_compressed: int
    manifest_entries: int
    changed_bytes_count: int
    ca_unchanged_verified: bool
    attributes_unchanged_verified: bool
    non_target_pa_unchanged_verified: bool
    unrelated_bytes_unchanged_verified: bool
    elapsed_seconds: float
    verified_players: list[dict] = field(default_factory=list)
