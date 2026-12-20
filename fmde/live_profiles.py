"""Version-isolated FM27 Live Memory Build Profiles & Layout Loader (GPL-3.0).

Loads build-specific RVAs (`profiles/fm27/*.toml`) and shared object layouts
(`layout.toml`) sourced from `tozmoz/FMLibreEditor` (GPL-3.0-or-later).

Keeping build profiles separate from the core engine ensures FM27 patches only
require adding a small TOML profile rather than rewriting FMDE's core logic.
"""
from __future__ import annotations

import hashlib
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path


def _base_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


LOCAL_PROFILES_DIR = _base_root() / "fmde" / "profiles" / "fm27"
DEFAULT_PROFILES_DIR = _base_root() / "third_party" / "FMLibreEditor" / "profiles" / "fm27"


@dataclass(frozen=True, slots=True)
class LiveBuildProfile:
    """Verified per-build RVAs inside `game_plugin.dll`."""

    profile_file: str
    name: str
    edition: int
    storefront: str
    link_timestamp: int
    size_of_image: int
    players_rva: int
    staff_rva: int | None
    clubs_rva: int | None
    game_ui_rva: int | None
    current_date_rva: int | None
    player_stats_mgr_rva: int | None = None
    injury_mgr_rva: int | None = None
    live_write_verified: bool = False
    live_write_enabled: bool = False


@dataclass(frozen=True, slots=True)
class LiveObjectLayout:
    """Stable field offsets inside FM27 `game_plugin.dll` heap objects."""

    # db::ACTUAL_PLAYER offsets
    player_injuries: int = 0xF8
    player_stats: int = 0x108
    player_uid: int = 0x294
    player_ca: int = 0x264
    player_pa: int = 0x266
    player_dob: int = 0x310
    player_made_by_game: int = 0x2A0
    player_positions: int = 0x150
    player_team: int = 0x130
    player_full_name: int = 0x2C8
    player_first_name: int = 0x2D8
    player_last_name: int = 0x2E0
    player_common_name: int = 0x2E8
    player_nation: int = 0x2F0
    player_history_selector: int = 0x374
    player_left_last_club: int = 0x3A4
    player_person_shift_dual: int = 0xF8

    # Per-player injury holder & entry offsets (FMLibreEditor layout.toml & FM OpenEditor addresses.md, GPL-3.0)
    injury_holder_active: int = 0x00
    injury_holder_past: int = 0x68
    injury_entry_started: int = 0x20
    injury_entry_longest: int = 0x28
    injury_entry_shortest: int = 0x2A

    # Live current-season stat pointer slots inside *(ACTUAL_PLAYER + 0x108)
    stats_slot_non_comp: int = 0x20
    stats_slot_league: int = 0x28
    stats_slot_cup: int = 0x30
    stats_slot_continental: int = 0x38
    stats_slot_international: int = 0x40
    stats_slot_overall: int = 0x48

    # game_plugin::GAME_UI offsets
    game_ui_loads: int = 0x100

    # Cluster fallback offset relative to players_rva
    cluster_current_date_rel: int = 0x848

    # Team & Club offsets
    team_kind: int = 0x28
    team_age_limit: int = 0x2C
    team_club: int = 0x30
    team_reputation: int = 0xA8
    team_competition: int = 0x50
    club_uid: int = 0x0C
    club_name: int = 0xC0
    club_short_name: int = 0xC8
    club_nation: int = 0xE8
    nation_uid: int = 0x0C
    nation_name: int = 0x18
    competition_uid: int = 0x0C
    competition_name: int = 0x40
    competition_short_name: int = 0x48
    competition_nation: int = 0x60


# A TOML flag alone cannot promote a discovered build to write access.
# Review changes to the four authorized profiles separately, normalizing line endings.
_WRITE_PROFILES = {
    "epic-27.2.0.toml": "c3d82e244898fb08e736d5b8d706a68a8abc1b5c65125614cec2eb4965e6830a",
    "epic-27.2.1.toml": "6e3e83c522c6da927c14b6e76d9d21cf7623fe8be7688b3bc35221c53948f0fb",
    "gamepass-27.2.1.toml": "76f6c9e4e08a5309cd3b23fbb646b5f00ff1cc3b1d3864fa9a10c640eec3844b",
    "steam-27.2.1.toml": "4e2a52ceb02d5cecaab17c6c81f473530e66c356acd5790f63b45e761e7b0289",
}


def load_windows_profiles(profiles_dir: Path | None = None) -> list[LiveBuildProfile]:
    """Load all Windows x86_64 FM27 build profiles from FMDE local profiles + FMLibreEditor profiles."""
    dirs = [profiles_dir] if profiles_dir is not None else [LOCAL_PROFILES_DIR, DEFAULT_PROFILES_DIR]
    profiles: list[LiveBuildProfile] = []
    for pdir in dirs:
        if not pdir.is_dir():
            continue
        for path in sorted(pdir.glob("*.toml")):
            lname = path.name.lower()
            if "layout" in lname or "macos" in lname:
                continue
            try:
                raw = path.read_text(encoding="utf-8")
                data = tomllib.loads(raw)
            except Exception:
                continue
            plugin = data.get("plugin") or {}
            arrays = data.get("arrays") or {}
            if not isinstance(plugin, dict) or not isinstance(arrays, dict) or data.get("edition", 27) != 27:
                continue
            trusted = hashlib.sha256(raw.encode()).hexdigest() == _WRITE_PROFILES.get(path.name)
            ts = plugin.get("link_timestamp")
            sz = plugin.get("size_of_image")
            pl = arrays.get("players")
            if ts is None or sz is None or pl is None:
                continue
            fields = [ts, sz, pl, *(arrays[k] for k in ("clubs", "staff") if k in arrays),
                      *(data[k] for k in ("game_ui", "current_date", "injury_manager", "player_stats_manager") if k in data)]
            if any(type(x) is not int or not 0 < x <= 0xFFFFFFFF for x in fields):
                continue
            if any(x + 16 > sz for x in fields[2:]) or pl % 8:
                continue
            profiles.append(
                LiveBuildProfile(
                    profile_file=path.name,
                    name=str(data.get("name", path.stem)),
                    edition=int(data.get("edition", 27)),
                    storefront=str(data.get("storefront", "unknown")),
                    link_timestamp=int(ts),
                    size_of_image=int(sz),
                    players_rva=int(pl),
                    staff_rva=int(arrays["staff"]) if "staff" in arrays else None,
                    clubs_rva=int(arrays["clubs"]) if "clubs" in arrays else None,
                    game_ui_rva=int(data["game_ui"]) if "game_ui" in data else None,
                    current_date_rva=int(data["current_date"]) if "current_date" in data else None,
                    player_stats_mgr_rva=int(data["player_stats_manager"]) if "player_stats_manager" in data else None,
                    injury_mgr_rva=int(data["injury_manager"]) if "injury_manager" in data else None,
                    live_write_verified=trusted and data.get("live_write_verified") is True,
                    live_write_enabled=trusted and data.get("live_write_enabled", data.get("live_write_verified")) is True,
                )
            )
    return profiles


def load_object_layout(profiles_dir: Path | None = None) -> LiveObjectLayout:
    """Load shared Windows object layout offsets from `layout.toml` (with safe defaults)."""
    pdir = profiles_dir or DEFAULT_PROFILES_DIR
    lpath = pdir / "layout.toml"
    if not lpath.is_file():
        return LiveObjectLayout()
    data = tomllib.loads(lpath.read_text(encoding="utf-8"))
    pl = data.get("player") or {}
    inj = data.get("injury") or {}
    gm = data.get("game") or {}
    cl = data.get("cluster") or {}
    tm = data.get("team") or {}
    cb = data.get("club") or {}
    nt = data.get("nation") or {}
    cp = data.get("competition") or {}
    return LiveObjectLayout(
        player_injuries=int(pl.get("injuries", 0xF8)),
        player_uid=int(pl.get("uid", 0x294)),
        player_ca=int(pl.get("current_ability", 0x264)),
        player_pa=int(pl.get("potential_ability", 0x266)),
        player_dob=int(pl.get("date_of_birth", 0x310)),
        player_made_by_game=int(pl.get("made_by_game", 0x2A0)),
        player_positions=int(pl.get("positions", 0x150)),
        player_team=int(pl.get("team", 0x130)),
        player_full_name=int(pl.get("full_name", 0x2C8)),
        player_first_name=int(pl.get("first_name", 0x2D8)),
        player_last_name=int(pl.get("last_name", 0x2E0)),
        player_common_name=int(pl.get("common_name", 0x2E8)),
        player_nation=int(pl.get("nation", 0x2F0)),
        injury_entry_started=int(inj.get("started", 0x20)),
        injury_entry_longest=int(inj.get("longest", 0x28)),
        injury_entry_shortest=int(inj.get("shortest", 0x2A)),
        game_ui_loads=int(gm.get("loads", 0x100)),
        cluster_current_date_rel=int(cl.get("current_date", 0x848)),
        team_club=int(tm.get("club", 0x30)),
        team_reputation=int(tm.get("reputation", 0xA8)),
        team_competition=int(tm.get("competition", 0x50)),
        club_uid=int(cb.get("uid", 0x0C)),
        club_name=int(cb.get("name", 0xC0)),
        club_short_name=int(cb.get("short_name", 0xC8)),
        club_nation=int(cb.get("nation", 0xE8)),
        nation_uid=int(nt.get("uid", 0x0C)),
        nation_name=int(nt.get("name", 0x18)),
        competition_uid=int(cp.get("uid", 0x0C)),
        competition_name=int(cp.get("name", 0x40)),
        competition_short_name=int(cp.get("short_name", 0x48)),
        competition_nation=int(cp.get("nation", 0x60)),
    )


def match_build_profile(
    link_timestamp: int,
    size_of_image: int,
    profiles: list[LiveBuildProfile] | None = None,
) -> LiveBuildProfile | None:
    """Strictly match `(link_timestamp, size_of_image)` against verified FM27 profiles."""
    pool = profiles if profiles is not None else load_windows_profiles()
    matches = [p for p in pool if (p.link_timestamp, p.size_of_image) == (link_timestamp, size_of_image)]
    return matches[0] if len(matches) == 1 else None
