"""Data Provider Abstraction Layer (Offline `.fm` + Future FMDE Live Readiness).

Decouples the FMDY PA algorithm, periodic evaluation service, and SQLite state store
from the `.fm` binary file format so FMD-007 (`LiveGameDataProvider`) can plug in
without modifying any algorithm or persistence logic.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Protocol, runtime_checkable

from fmde.career import CareerIdentity, detect_career_and_fixtures
from fmde.models import SaveMetadata
from fmde.save_reader import LoadedSaveData, SaveReader, sha256_file


@runtime_checkable
class PlayerDataProvider(Protocol):
    """Unified read-only interface for both Offline `.fm` saves and future Live game readers."""

    @property
    def source_kind(self) -> str: ...

    def fingerprint(self) -> str: ...

    def read_metadata(self) -> SaveMetadata: ...

    def detect_career_and_fixtures(
        self, *, explicit_career_id: str | None = None
    ) -> tuple[CareerIdentity, dict[int, date]]: ...

    def load_all(self) -> LoadedSaveData: ...


class OfflineSaveDataProvider:
    """Offline `.fm` save file implementation backed by `fmsave` (MIT, read-only)."""

    def __init__(self, save_path: str | Path) -> None:
        self.path = Path(save_path).resolve()
        self._reader = SaveReader(self.path)

    @property
    def source_kind(self) -> str:
        return "offline_fm_save"

    def fingerprint(self) -> str:
        return sha256_file(self.path)

    def read_metadata(self) -> SaveMetadata:
        return self._reader.read_metadata()

    def detect_career_and_fixtures(
        self, *, explicit_career_id: str | None = None
    ) -> tuple[CareerIdentity, dict[int, date]]:
        return detect_career_and_fixtures(
            self.path, explicit_career_id=explicit_career_id, read_fixtures=True
        )

    def load_all(self) -> LoadedSaveData:
        return self._reader.load_all(
            include_history=True,
            include_current_stats=True,
            include_league_tables=True,
        )
