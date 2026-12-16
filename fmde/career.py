"""Filename-independent FM27 Career Identity & Fixture Date Extractor.

Derives a stable Career Identity from save-internal metadata (`game`, `db_version`,
`manager_staff_uid`, `manager_name`) so renaming, moving, or advancing a save file
preserves career identity, while distinct careers get distinct IDs.

Supports explicit user-provided `career_id` override when needed.
"""
from __future__ import annotations

import hashlib
import sys
import warnings
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

_VENDORED_FMSAVE = Path(__file__).resolve().parent.parent / "third_party" / "fmsave" / "src"
if _VENDORED_FMSAVE.is_dir() and str(_VENDORED_FMSAVE) not in sys.path:
    sys.path.insert(0, str(_VENDORED_FMSAVE))

import fmsave


@dataclass(frozen=True, slots=True)
class CareerIdentity:
    career_id: str
    source: str  # "auto_manager_uid", "explicit_override", "fallback_save_name"
    manager_staff_uid: int | None
    manager_name: str | None
    managed_club_name: str | None
    game: str
    db_version: str
    confidence: str  # "high", "explicit", "low"


def detect_career_and_fixtures(
    save_path: str | Path,
    *,
    explicit_career_id: str | None = None,
    read_fixtures: bool = True,
) -> tuple[CareerIdentity, dict[int, date]]:
    """Extract filename-independent CareerIdentity and per-competition max fixture dates."""
    path = Path(save_path).resolve()
    fixture_max: dict[int, date] = {}

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with fmsave.open(path) as save:
            info = save.info
            managed = list(save.managed_clubs())
            if read_fixtures:
                by_comp: dict[int, list[date]] = defaultdict(list)
                for fx in save.fixtures():
                    cid = getattr(fx, "competition_id", None)
                    dt = getattr(fx, "date", None)
                    if cid is not None and dt is not None:
                        by_comp[cid].append(dt)
                fixture_max = {cid: max(dts) for cid, dts in by_comp.items() if dts}

    mgr_uid: int | None = None
    mgr_name: str | None = None
    club_name: str | None = None
    if managed:
        # Sort by manager_staff_uid for deterministic multi-manager career IDs
        managed_sorted = sorted(
            managed,
            key=lambda m: (getattr(m, "manager_staff_uid", 0) or 0, getattr(m, "manager_name", "") or ""),
        )
        primary = managed_sorted[0]
        mgr_uid = getattr(primary, "manager_staff_uid", None)
        mgr_name = getattr(primary, "manager_name", None)
        club_name = getattr(primary, "club_name", None)

    if explicit_career_id:
        cid_clean = explicit_career_id.strip()
        return (
            CareerIdentity(
                career_id=cid_clean,
                source="explicit_override",
                manager_staff_uid=mgr_uid,
                manager_name=mgr_name,
                managed_club_name=club_name,
                game=info.game,
                db_version=info.db_version,
                confidence="explicit",
            ),
            fixture_max,
        )

    if mgr_uid is not None and mgr_uid > 0:
        # Stable across renames, folder moves, date progression, AND club transfers!
        raw_sig = f"{info.game}|{info.db_version}|mgr:{mgr_uid}|name:{(mgr_name or '').strip().lower()}"
        digest = hashlib.sha256(raw_sig.encode("utf-8")).hexdigest()[:16]
        return (
            CareerIdentity(
                career_id=f"career_{digest}",
                source="auto_manager_uid",
                manager_staff_uid=mgr_uid,
                manager_name=mgr_name,
                managed_club_name=club_name,
                game=info.game,
                db_version=info.db_version,
                confidence="high",
            ),
            fixture_max,
        )

    # Low-confidence fallback when no managed club/manager UID exists
    fallback_sig = f"{info.game}|{info.db_version}|unmanaged|{path.stem.lower()}"
    digest = hashlib.sha256(fallback_sig.encode("utf-8")).hexdigest()[:16]
    return (
        CareerIdentity(
            career_id=f"career_unmanaged_{digest}",
            source="fallback_save_name",
            manager_staff_uid=None,
            manager_name=None,
            managed_club_name=None,
            game=info.game,
            db_version=info.db_version,
            confidence="low",
        ),
        fixture_max,
    )
