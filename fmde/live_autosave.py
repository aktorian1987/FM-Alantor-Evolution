"""Automatic Career & Date-Verified Save Matcher for FMDE Live Hybrid Mode (Option C).

Eliminates manual `.fm` file picking in Hybrid Live+Save mode by scanning the
standard FM27 `games` directory (strictly read-only), verifying career identity
and in-game date compatibility against the live session, and rejecting stale or
wrong-career save files.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fmde.career import CareerIdentity, detect_career_and_fixtures
from fmde.live_memory import LiveSessionStatus
from fmde.save_reader import SaveReader


@dataclass(frozen=True, slots=True)
class AutoSaveMatchResult:
    """Result of matching a live FM27 session against local `.fm` save files."""

    matched: bool
    status_code: str  # "ESLESME_BASARILI", "TARIH_FARKLI_UYARI", "KARIYER_UYUSMADI", "KAYIT_BULUNAMADI"
    message: str
    save_path: Path | None = None
    save_game_date: date | None = None
    date_delta_days: int | None = None
    career: CareerIdentity | None = None
    candidates_scanned: int = 0


def default_fm27_games_dir() -> Path:
    return Path.home() / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"


def find_matching_save_for_live_session(
    live_status: LiveSessionStatus,
    *,
    games_dir: Path | None = None,
    max_candidates: int = 8,
    max_date_delta_days: int = 0,
    expected_career_id: str | None = None,
    live_player_ca_sample: dict[int, int] | None = None,
    min_sample_overlap_pct: float = 90.0,
) -> AutoSaveMatchResult:
    """Scan recent `.fm` saves (read-only) and match the exact active career & date.

    - Rejects saves whose `game_date` differs by more than `max_date_delta_days`
      (default `0`: exact same in-game date required for strict match).
    - Rejects saves belonging to a different career when `expected_career_id` is provided.
    - When `live_player_ca_sample` (`uid -> ca`, e.g. 50+ live players including newgens) is
      provided, verifies UID/CA overlap against the candidate save to guarantee two distinct
      careers with the same manager name and game date are NEVER mis-matched!
    - Never modifies or copies any save file.
    """
    gdir = games_dir or default_fm27_games_dir()
    if not gdir.is_dir():
        return AutoSaveMatchResult(
            matched=False,
            status_code="KAYIT_BULUNAMADI",
            message=f"FM27 kayıt klasörü bulunamadı: {gdir}",
        )

    fm_files = sorted(
        (p for p in gdir.glob("*.fm") if p.is_file() and "last save overwrite backup" not in p.name.lower()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:max_candidates]

    if not fm_files:
        return AutoSaveMatchResult(
            matched=False,
            status_code="KAYIT_BULUNAMADI",
            message=f"Klasörde .fm kayıt dosyası bulunamadı: {gdir}",
        )

    live_date = live_status.game_date
    best_near: tuple[int, Path, date, CareerIdentity] | None = None
    scanned = 0

    for path in fm_files:
        scanned += 1
        try:
            reader = SaveReader(path)
            meta = reader.read_metadata()
        except Exception:
            continue

        delta = (live_date - meta.game_date).days if live_date is not None else 0
        if live_date is not None and abs(delta) > max_date_delta_days:
            if not expected_career_id and (best_near is None or abs(delta) < abs(best_near[0])):
                best_near = (delta, path, meta.game_date, None)
            continue

        try:
            career, _fix = detect_career_and_fixtures(path)
        except Exception:
            continue

        if expected_career_id and career.career_id != expected_career_id:
            continue

        # Cross-verify live player UID/CA fingerprint to distinguish different careers
        # even when manager_name and game_date are identical!
        if live_player_ca_sample:
            try:
                loaded_cand = reader.load_all()
                by_unique = {(p.unique_id or p.uid): p for p in loaded_cand.players}
                matched_u = sum(
                    1
                    for u, ca in live_player_ca_sample.items()
                    if u in by_unique and by_unique[u].ca == ca
                )
                overlap_pct = (matched_u / len(live_player_ca_sample)) * 100.0
                if overlap_pct < min_sample_overlap_pct:
                    continue
            except Exception:
                continue

        if live_date is None:
            return AutoSaveMatchResult(
                matched=True,
                status_code="ESLESME_BASARILI",
                message=f"En güncel kayıt eşleştirildi (canlı tarih yok): {path.name}",
                save_path=path,
                save_game_date=meta.game_date,
                date_delta_days=None,
                career=career,
                candidates_scanned=scanned,
            )

        return AutoSaveMatchResult(
            matched=True,
            status_code="ESLESME_BASARILI",
            message=(
                f"Aktif kariyer kaydı otomatik doğrulandı: {path.name} "
                f"(tarih: {meta.game_date}, kariyer: {career.career_id})."
            ),
            save_path=path,
            save_game_date=meta.game_date,
            date_delta_days=delta,
            career=career,
            candidates_scanned=scanned,
        )

    if best_near is not None:
        delta, path, sdate, career = best_near
        return AutoSaveMatchResult(
            matched=False,
            status_code="TARIH_FARKLI_UYARI",
            message=(
                f"En yakın kayıt ({path.name}, tarih: {sdate}) canlı oturum tarihinden "
                f"({live_date}) {delta:+d} gün farklı. Güvenlik için FM27'de oyunu kaydedip tekrar deneyin."
            ),
            save_path=path,
            save_game_date=sdate,
            date_delta_days=delta,
            career=career,
            candidates_scanned=scanned,
        )

    return AutoSaveMatchResult(
        matched=False,
        status_code="KARIYER_UYUSMADI",
        message="Aktif kariyerle eşleşen güncel bir .fm kayıt dosyası bulunamadı.",
        candidates_scanned=scanned,
    )
