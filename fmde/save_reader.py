"""Permanent FM27 Save Reader built on `fmsave` (MIT License).

Strictly read-only. Extracts players, clubs, competitions, active league tables,
current-season stats, and completed-season history into canonical FMDE models.
"""
from __future__ import annotations

import hashlib
import logging
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

_VENDORED_FMSAVE = Path(__file__).resolve().parent.parent / "third_party" / "fmsave" / "src"
if _VENDORED_FMSAVE.is_dir() and str(_VENDORED_FMSAVE) not in sys.path:
    sys.path.insert(0, str(_VENDORED_FMSAVE))

import fmsave
from fmsave._errors import ReaderCheckError

from fmde.models import PlayerRecord, PosGroup, SaveMetadata

logger = logging.getLogger(__name__)
NEWGEN_UID_THRESHOLD = 2_000_000_000  # Deprecated legacy constant; NOT used for newgen classification (FMAE-CA-02)


def map_pos_group(natural_positions: tuple[str, ...]) -> PosGroup:
    """Map FM position codes to FMDY's 4 PosGroups (GK, DEF, MID, ATT)."""
    if not natural_positions:
        return PosGroup.UNKNOWN
    primary = natural_positions[0].upper()
    if primary == "GK":
        return PosGroup.GK
    if primary.startswith(("D", "WB")):
        return PosGroup.DEF
    if primary.startswith(("ST", "F")):
        return PosGroup.ATT
    if primary.startswith(("DM", "M", "AM")):
        return PosGroup.MID
    return PosGroup.UNKNOWN


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


@dataclass
class LoadedSaveData:
    metadata: SaveMetadata
    players: list[PlayerRecord]
    players_by_uid: dict[int, PlayerRecord]
    active_club_uids: set[int]
    club_reputations: dict[int, int]
    season_history_rows: list
    season_stats_rows: list
    warnings: list[str]


class SaveReader:
    """Read-only FM27 save loader."""

    def __init__(self, save_path: str | Path) -> None:
        self.path = Path(save_path).resolve()
        if not self.path.is_file():
            raise FileNotFoundError(f"Save file not found: {self.path}")

    def read_metadata(self) -> SaveMetadata:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with fmsave.open(self.path) as save:
                info = save.info
                return SaveMetadata(
                    path=self.path,
                    file_size=self.path.stat().st_size,
                    game=info.game,
                    build=info.build,
                    build_number=info.build_number,
                    db_version=info.db_version,
                    game_date=info.game_date,
                    section_count=len(info.section_schemas),
                )

    def load_all(
        self,
        *,
        include_history: bool = True,
        include_current_stats: bool = True,
        include_league_tables: bool = True,
    ) -> LoadedSaveData:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with fmsave.open(self.path) as save:
                info = save.info
                meta = SaveMetadata(
                    path=self.path,
                    file_size=self.path.stat().st_size,
                    game=info.game,
                    build=info.build,
                    build_number=info.build_number,
                    db_version=info.db_version,
                    game_date=info.game_date,
                    section_count=len(info.section_schemas),
                )

                raw_players = list(save.players())
                players: list[PlayerRecord] = []
                club_reps: dict[int, int] = {}

                for p in raw_players:
                    nat_pos = tuple(p.natural_positions or ())
                    ca = int(p.ability.current) if p.ability and p.ability.current is not None else 0
                    pa = int(p.ability.potential) if p.ability and p.ability.potential is not None else None
                    pa_rc = (
                        int(p.ability.potential_range_code)
                        if p.ability and p.ability.potential_range_code is not None
                        else None
                    )
                    if p.club_uid is not None and p.club_reputation is not None:
                        club_reps[p.club_uid] = int(p.club_reputation)

                    # Retired heuristic: CA == 0
                    is_retired = ca <= 0
                    # FMAE-CA-02: Do NOT classify newgens via UID >= 2_000_000_000
                    # (verified 62.95% of real FM27 Day-1 players have UID >= 2B).
                    # Disk saves do not expose FM27's live player_made_by_game bit -> UNKNOWN.
                    is_newgen = False
                    newgen_status = "UNKNOWN"

                    players.append(
                        PlayerRecord(
                            uid=p.uid,
                            unique_id=p.unique_id,
                            name=p.name or f"Player#{p.uid}",
                            age=p.age,
                            birth_date=p.birth_date,
                            club_uid=p.club_uid,
                            club_name=p.club_name,
                            club_reputation=p.club_reputation,
                            natural_positions=nat_pos,
                            pos_group=map_pos_group(nat_pos),
                            ca=ca,
                            pa=pa,
                            pa_range_code=pa_rc,
                            on_loan=bool(p.on_loan),
                            loan_parent_club_uid=p.loan_parent_club_uid,
                            is_newgen=is_newgen,
                            newgen_status=newgen_status,
                            is_retired=is_retired,
                        )
                    )

                active_club_uids: set[int] = set()
                extra_warnings: list[str] = []
                if include_league_tables:
                    try:
                        for table in save.league_tables():
                            for row in getattr(table, "rows", ()) or ():
                                cuid = getattr(row, "club_uid", None)
                                if cuid is not None:
                                    active_club_uids.add(cuid)
                    except ReaderCheckError as exc:
                        msg = (
                            f"league_tables skipped due to fmsave ReaderCheckError "
                            f"(non-fatal for player extraction): {exc}"
                        )
                        logger.warning(msg)
                        extra_warnings.append(msg)

                history_rows = list(save.player_season_history()) if include_history else []
                stats_rows = list(save.player_season_stats()) if include_current_stats else []

        return LoadedSaveData(
            metadata=meta,
            players=players,
            players_by_uid={p.uid: p for p in players},
            active_club_uids=active_club_uids,
            club_reputations=club_reps,
            season_history_rows=history_rows,
            season_stats_rows=stats_rows,
            warnings=[f"{w.category.__name__}: {w.message}" for w in caught] + extra_warnings,
        )
