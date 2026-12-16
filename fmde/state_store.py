"""Persistent SQLite Career Isolation, Transactional History, and RollSeason Store.

Supports:
- Career isolation via filename-independent `career_id` plus explicit user create/select/rename.
- Branch & save-lineage tracking (`input_sha256`, `output_sha256`, `game_date`).
- Transactional two-phase commit (`PENDING` -> `COMMITTED` / `FAILED` / `ROLLED_BACK`)
  with automatic crash recovery on startup.
- Persistent FMDY `RollSeason` tracking (`bad_seasons` per `(career_id, branch_id, player_uid)`).
- Transaction report links (CSV/JSON paths) and pre/post PA summary statistics.
"""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

from fmde.career import CareerIdentity
from fmde.models import PlayerPAEvaluation

ALGORITHM_VERSION = "fmdy_pa_v1.0"


@dataclass(frozen=True, slots=True)
class BranchResolution:
    career_id: str
    branch_id: str
    parent_tx_id: str | None
    lineage_mode: str  # "new_career", "continuation", "same_input_reselect", "reverted_older_save", "explicit_branch"
    notes: str


class SeasonStateStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.recovered_pending_count = self.recover_incomplete_transactions()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_column(self, conn: sqlite3.Connection, table: str, col: str, ddl: str) -> None:
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if col not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS careers (
                    career_id TEXT PRIMARY KEY,
                    label TEXT,
                    source TEXT NOT NULL,
                    manager_staff_uid INTEGER,
                    manager_name TEXT,
                    managed_club_name TEXT,
                    game TEXT NOT NULL,
                    db_version TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    tx_id TEXT PRIMARY KEY,
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    parent_tx_id TEXT,
                    input_path TEXT NOT NULL,
                    input_sha256 TEXT NOT NULL,
                    output_path TEXT,
                    output_sha256 TEXT,
                    game_date TEXT NOT NULL,
                    algorithm_version TEXT NOT NULL,
                    impact_profile TEXT NOT NULL,
                    status TEXT NOT NULL,
                    players_evaluated INTEGER NOT NULL DEFAULT 0,
                    players_changed INTEGER NOT NULL DEFAULT 0,
                    pa_up_count INTEGER NOT NULL DEFAULT 0,
                    pa_down_count INTEGER NOT NULL DEFAULT 0,
                    old_mean_pa REAL,
                    new_mean_pa REAL,
                    csv_report_path TEXT,
                    json_report_path TEXT,
                    error_message TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    FOREIGN KEY (career_id) REFERENCES careers(career_id)
                );

                CREATE TABLE IF NOT EXISTS applied_pa_changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tx_id TEXT NOT NULL,
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    player_uid INTEGER NOT NULL,
                    unique_id INTEGER,
                    season_year INTEGER NOT NULL,
                    competition_ref INTEGER NOT NULL,
                    old_pa INTEGER NOT NULL,
                    new_pa INTEGER NOT NULL,
                    delta_pa INTEGER NOT NULL,
                    virtual_season_net INTEGER NOT NULL,
                    bad_seasons_after INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    FOREIGN KEY (tx_id) REFERENCES transactions(tx_id) ON DELETE CASCADE
                );

                CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_season_per_branch
                    ON applied_pa_changes (career_id, branch_id, player_uid, season_year, competition_ref);

                CREATE TABLE IF NOT EXISTS roll_season_state (
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    player_uid INTEGER NOT NULL,
                    last_season_year INTEGER NOT NULL,
                    bad_seasons INTEGER NOT NULL,
                    last_virtual_net INTEGER NOT NULL,
                    updated_tx_id TEXT NOT NULL,
                    PRIMARY KEY (career_id, branch_id, player_uid),
                    FOREIGN KEY (career_id) REFERENCES careers(career_id)
                );

                CREATE TABLE IF NOT EXISTS period_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tx_id TEXT NOT NULL,
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    period_mode TEXT NOT NULL,
                    period_start_date TEXT NOT NULL,
                    period_end_date TEXT NOT NULL,
                    data_source TEXT NOT NULL,
                    algorithm_version TEXT NOT NULL,
                    reconciled INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (career_id) REFERENCES careers(career_id)
                );

                CREATE TABLE IF NOT EXISTS player_periodic_state (
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    player_uid INTEGER NOT NULL,
                    season_year INTEGER,
                    snapshot_date TEXT NOT NULL,
                    apps INTEGER NOT NULL DEFAULT 0,
                    minutes INTEGER NOT NULL DEFAULT 0,
                    rating_sum REAL NOT NULL DEFAULT 0.0,
                    cont_apps INTEGER NOT NULL DEFAULT 0,
                    club_apps INTEGER NOT NULL DEFAULT 0,
                    cup_apps INTEGER NOT NULL DEFAULT 0,
                    cup_rating_sum REAL NOT NULL DEFAULT 0.0,
                    club_uid INTEGER,
                    acc REAL NOT NULL DEFAULT 0.0,
                    virtual_season_net INTEGER NOT NULL DEFAULT 0,
                    streak_count INTEGER NOT NULL DEFAULT 0,
                    streak_dir INTEGER NOT NULL DEFAULT 0,
                    streak_near INTEGER NOT NULL DEFAULT 0,
                    streak_sum REAL NOT NULL DEFAULT 0.0,
                    trial_net INTEGER NOT NULL DEFAULT 0,
                    pa_cut INTEGER NOT NULL DEFAULT 0,
                    season_pa_raised INTEGER NOT NULL DEFAULT 0,
                    bad_seasons INTEGER NOT NULL DEFAULT 0,
                    last_reconcile_date TEXT,
                    windows_json TEXT NOT NULL DEFAULT '[]',
                    updated_tx_id TEXT NOT NULL,
                    PRIMARY KEY (career_id, branch_id, player_uid),
                    FOREIGN KEY (career_id) REFERENCES careers(career_id)
                );
                """
            )
            # Safe schema migrations for existing databases
            self._ensure_column(conn, "careers", "label", "TEXT")
            self._ensure_column(conn, "careers", "default_period_mode", "TEXT DEFAULT 'seasonal'")
            self._ensure_column(conn, "transactions", "pa_up_count", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "transactions", "pa_down_count", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "transactions", "old_mean_pa", "REAL")
            self._ensure_column(conn, "transactions", "new_mean_pa", "REAL")
            self._ensure_column(conn, "transactions", "tx_mode", "TEXT NOT NULL DEFAULT 'offline'")
            self._ensure_column(conn, "transactions", "game_build", "TEXT")
            self._ensure_column(conn, "transactions", "period_mode", "TEXT DEFAULT 'seasonal'")
            self._ensure_column(conn, "transactions", "session_token", "TEXT")
            self._ensure_column(conn, "transactions", "csv_report_path", "TEXT")
            self._ensure_column(conn, "transactions", "json_report_path", "TEXT")
            conn.commit()

    def recover_incomplete_transactions(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            pending = conn.execute(
                "SELECT tx_id FROM transactions WHERE status = 'PENDING'"
            ).fetchall()
            if not pending:
                return 0
            for row in pending:
                tx_id = row["tx_id"]
                conn.execute("DELETE FROM applied_pa_changes WHERE tx_id = ?", (tx_id,))
                conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'ROLLED_BACK',
                        error_message = COALESCE(error_message, 'Beklenmedik kapanma sonrası otomatik geri alındı'),
                        finished_at = ?
                    WHERE tx_id = ?
                    """,
                    (now, tx_id),
                )
            conn.commit()
            return len(pending)

    def ensure_career(self, identity: CareerIdentity, label: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        default_label = label or (
            f"{identity.manager_name} - {identity.managed_club_name}"
            if identity.manager_name and identity.managed_club_name
            else (identity.manager_name or identity.career_id)
        )
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO careers
                (career_id, label, source, manager_staff_uid, manager_name, managed_club_name, game, db_version, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    identity.career_id,
                    default_label,
                    identity.source,
                    identity.manager_staff_uid,
                    identity.manager_name,
                    identity.managed_club_name,
                    identity.game,
                    identity.db_version,
                    now,
                ),
            )
            conn.commit()

    def create_career(self, label: str, base_identity: CareerIdentity | None = None) -> str:
        """Explicitly create a new isolated career (avoids any auto-ID collision)."""
        career_id = f"career_usr_{uuid.uuid4().hex[:12]}"
        ident = CareerIdentity(
            career_id=career_id,
            source="user_created",
            manager_staff_uid=base_identity.manager_staff_uid if base_identity else None,
            manager_name=base_identity.manager_name if base_identity else None,
            managed_club_name=base_identity.managed_club_name if base_identity else None,
            game=base_identity.game if base_identity else "FM27",
            db_version=base_identity.db_version if base_identity else "27.0.0+0",
            confidence="explicit",
        )
        self.ensure_career(ident, label=label.strip() or career_id)
        return career_id

    def rename_career(self, career_id: str, new_label: str) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                "UPDATE careers SET label = ? WHERE career_id = ?",
                (new_label.strip(), career_id),
            )
            conn.commit()

    def resolve_branch(
        self,
        career_id: str,
        input_sha256: str,
        game_date: date,
        *,
        explicit_branch_id: str | None = None,
    ) -> BranchResolution:
        if explicit_branch_id:
            return BranchResolution(
                career_id=career_id,
                branch_id=explicit_branch_id,
                parent_tx_id=None,
                lineage_mode="explicit_branch",
                notes=f"Kullanıcı tarafından seçilen dal: {explicit_branch_id}",
            )

        gdate_str = game_date.isoformat()
        with closing(self._connect()) as conn:
            out_match = conn.execute(
                """
                SELECT tx_id, branch_id, game_date FROM transactions
                WHERE career_id = ? AND status = 'COMMITTED' AND output_sha256 = ?
                ORDER BY finished_at DESC LIMIT 1
                """,
                (career_id, input_sha256),
            ).fetchone()
            if out_match:
                return BranchResolution(
                    career_id=career_id,
                    branch_id=out_match["branch_id"],
                    parent_tx_id=out_match["tx_id"],
                    lineage_mode="continuation",
                    notes=f"Önceki güncellenmiş kayıtla eşleşti (tx={out_match['tx_id'][:8]})",
                )

            in_match = conn.execute(
                """
                SELECT tx_id, branch_id, game_date FROM transactions
                WHERE career_id = ? AND status = 'COMMITTED' AND input_sha256 = ?
                ORDER BY finished_at DESC LIMIT 1
                """,
                (career_id, input_sha256),
            ).fetchone()
            if in_match:
                return BranchResolution(
                    career_id=career_id,
                    branch_id=in_match["branch_id"],
                    parent_tx_id=in_match["tx_id"],
                    lineage_mode="same_input_reselect",
                    notes=f"Aynı girdi kayıt dosyası tekrar seçildi (tx={in_match['tx_id'][:8]})",
                )

            latest = conn.execute(
                """
                SELECT tx_id, branch_id, game_date FROM transactions
                WHERE career_id = ? AND status = 'COMMITTED'
                ORDER BY game_date DESC, finished_at DESC LIMIT 1
                """,
                (career_id,),
            ).fetchone()
            if not latest:
                return BranchResolution(
                    career_id=career_id,
                    branch_id="main",
                    parent_tx_id=None,
                    lineage_mode="new_career",
                    notes="Kariyer için ilk kayıt: 'main' dalı oluşturuldu",
                )

            if gdate_str >= latest["game_date"]:
                return BranchResolution(
                    career_id=career_id,
                    branch_id=latest["branch_id"],
                    parent_tx_id=latest["tx_id"],
                    lineage_mode="continuation",
                    notes=f"Kariyerin ileri tarihli kaydı ({latest['game_date']} -> {gdate_str})",
                )

            branch_tag = f"branch_{gdate_str}_{input_sha256[:8].lower()}"
            ancestor = conn.execute(
                """
                SELECT tx_id FROM transactions
                WHERE career_id = ? AND status = 'COMMITTED' AND game_date <= ?
                ORDER BY game_date DESC, finished_at DESC LIMIT 1
                """,
                (career_id, gdate_str),
            ).fetchone()
            return BranchResolution(
                career_id=career_id,
                branch_id=branch_tag,
                parent_tx_id=ancestor["tx_id"] if ancestor else None,
                lineage_mode="reverted_older_save",
                notes=f"Eski tarihli kayda dönüldü ({gdate_str} < {latest['game_date']}); izole dal '{branch_tag}' önerildi",
            )

    def get_applied_season_keys(self, career_id: str, branch_id: str) -> set[tuple[int, int, int]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.player_uid, c.season_year, c.competition_ref
                FROM applied_pa_changes c
                JOIN transactions t ON t.tx_id = c.tx_id
                WHERE c.career_id = ? AND c.branch_id = ? AND t.status = 'COMMITTED'
                """,
                (career_id, branch_id),
            ).fetchall()
            return {(r["player_uid"], r["season_year"], r["competition_ref"]) for r in rows}

    def get_processed_seasons(self, career_id: str, branch_id: str) -> list[tuple[int, int]]:
        """Return sorted list of `(season_year, changed_players_count)` committed on this branch."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.season_year, COUNT(*) AS cnt
                FROM applied_pa_changes c
                JOIN transactions t ON t.tx_id = c.tx_id
                WHERE c.career_id = ? AND c.branch_id = ? AND t.status = 'COMMITTED'
                GROUP BY c.season_year
                ORDER BY c.season_year DESC
                """,
                (career_id, branch_id),
            ).fetchall()
            return [(int(r["season_year"]), int(r["cnt"])) for r in rows]

    def list_branches(self, career_id: str) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT branch_id, COUNT(*) AS tx_count, MAX(game_date) AS latest_game_date,
                       SUM(players_changed) AS total_changes
                FROM transactions
                WHERE career_id = ? AND status = 'COMMITTED'
                GROUP BY branch_id
                ORDER BY latest_game_date DESC
                """,
                (career_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_roll_season_map(self, career_id: str, branch_id: str) -> dict[int, tuple[int, int]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT player_uid, bad_seasons, last_season_year
                FROM roll_season_state
                WHERE career_id = ? AND branch_id = ?
                """,
                (career_id, branch_id),
            ).fetchall()
            return {r["player_uid"]: (r["bad_seasons"], r["last_season_year"]) for r in rows}

    def begin_transaction(
        self,
        *,
        identity: CareerIdentity,
        branch: BranchResolution,
        input_path: Path,
        input_sha256: str,
        output_path: Path,
        game_date: date,
        impact_profile: str,
        players_evaluated: int,
    ) -> str:
        self.ensure_career(identity)
        tx_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO transactions (
                    tx_id, career_id, branch_id, parent_tx_id, input_path, input_sha256,
                    output_path, output_sha256, game_date, algorithm_version, impact_profile,
                    status, players_evaluated, players_changed, started_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, 'PENDING', ?, 0, ?)
                """,
                (
                    tx_id,
                    identity.career_id,
                    branch.branch_id,
                    branch.parent_tx_id,
                    str(input_path),
                    input_sha256,
                    str(output_path),
                    game_date.isoformat(),
                    ALGORITHM_VERSION,
                    impact_profile,
                    players_evaluated,
                    now,
                ),
            )
            conn.commit()
        return tx_id

    def fail_transaction(self, tx_id: str, error_message: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM applied_pa_changes WHERE tx_id = ?", (tx_id,))
            conn.execute(
                """
                UPDATE transactions
                SET status = 'FAILED', error_message = ?, finished_at = ?
                WHERE tx_id = ?
                """,
                (error_message[:1000], now, tx_id),
            )
            conn.commit()

    def commit_transaction(
        self,
        *,
        tx_id: str,
        career_id: str,
        branch_id: str,
        output_sha256: str,
        applied_evals: Iterable[PlayerPAEvaluation],
        roll_updates: dict[int, tuple[int, int, int]],
        old_mean_pa: float | None = None,
        new_mean_pa: float | None = None,
        csv_report_path: str | None = None,
        json_report_path: str | None = None,
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        change_rows = []
        pa_up = 0
        pa_down = 0
        for ev in applied_evals:
            if ev.delta_pa == 0 or ev.season_year is None or ev.competition_ref is None:
                continue
            if ev.delta_pa > 0:
                pa_up += 1
            else:
                pa_down += 1
            bad_after = roll_updates.get(ev.uid, (ev.season_year, 0, ev.virtual_season_net))[1]
            change_rows.append(
                (
                    tx_id,
                    career_id,
                    branch_id,
                    ev.uid,
                    ev.unique_id,
                    ev.season_year,
                    ev.competition_ref,
                    ev.old_pa,
                    ev.new_pa,
                    ev.delta_pa,
                    ev.virtual_season_net,
                    bad_after,
                    ev.reason,
                )
            )

        roll_rows = [
            (career_id, branch_id, puid, syr, bcnt, vnet, tx_id)
            for puid, (syr, bcnt, vnet) in roll_updates.items()
        ]

        with closing(self._connect()) as conn:
            if change_rows:
                conn.executemany(
                    """
                    INSERT INTO applied_pa_changes (
                        tx_id, career_id, branch_id, player_uid, unique_id,
                        season_year, competition_ref, old_pa, new_pa, delta_pa,
                        virtual_season_net, bad_seasons_after, reason
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    change_rows,
                )
            if roll_rows:
                conn.executemany(
                    """
                    INSERT INTO roll_season_state (
                        career_id, branch_id, player_uid, last_season_year,
                        bad_seasons, last_virtual_net, updated_tx_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(career_id, branch_id, player_uid) DO UPDATE SET
                        last_season_year = excluded.last_season_year,
                        bad_seasons = excluded.bad_seasons,
                        last_virtual_net = excluded.last_virtual_net,
                        updated_tx_id = excluded.updated_tx_id
                    """,
                    roll_rows,
                )
            conn.execute(
                """
                UPDATE transactions
                SET status = 'COMMITTED',
                    output_sha256 = ?,
                    players_changed = ?,
                    pa_up_count = ?,
                    pa_down_count = ?,
                    old_mean_pa = ?,
                    new_mean_pa = ?,
                    csv_report_path = ?,
                    json_report_path = ?,
                    finished_at = ?
                WHERE tx_id = ?
                """,
                (
                    output_sha256,
                    len(change_rows),
                    pa_up,
                    pa_down,
                    old_mean_pa,
                    new_mean_pa,
                    csv_report_path,
                    json_report_path,
                    now,
                    tx_id,
                ),
            )
            conn.commit()
        return len(change_rows)

    def attach_report_paths(self, tx_id: str, csv_path: str | None, json_path: str | None) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                "UPDATE transactions SET csv_report_path = ?, json_report_path = ? WHERE tx_id = ?",
                (csv_path, json_path, tx_id),
            )
            conn.commit()

    def list_careers(self) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT c.*,
                       COALESCE(c.label, c.career_id) AS display_label,
                       (SELECT COUNT(*) FROM transactions t WHERE t.career_id = c.career_id AND t.status = 'COMMITTED') AS committed_tx_count
                FROM careers c
                ORDER BY c.created_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def set_transaction_live_meta(
        self, tx_id: str, *, tx_mode: str, game_build: str, period_mode: str, session_token: str | None = None
    ) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                UPDATE transactions
                SET tx_mode = ?, game_build = ?, period_mode = ?, session_token = ?
                WHERE tx_id = ?
                """,
                (tx_mode, game_build, period_mode, session_token, tx_id),
            )
            conn.commit()

    def get_transaction_changes(self, tx_id: str) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT player_uid, old_pa, new_pa, delta_pa, season_year
                FROM applied_pa_changes
                WHERE tx_id = ?
                """,
                (tx_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_transaction_rolled_back(self, tx_id: str, note: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM applied_pa_changes WHERE tx_id = ?", (tx_id,))
            conn.execute("DELETE FROM period_runs WHERE tx_id = ?", (tx_id,))
            conn.execute(
                """
                UPDATE transactions
                SET status = 'ROLLED_BACK', error_message = ?, finished_at = ?
                WHERE tx_id = ?
                """,
                (note, now, tx_id),
            )
            conn.commit()

    def list_transactions(self, career_id: str | None = None, limit: int = 50) -> list[dict]:
        with closing(self._connect()) as conn:
            if career_id:
                rows = conn.execute(
                    "SELECT * FROM transactions WHERE career_id = ? ORDER BY started_at DESC LIMIT ?",
                    (career_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM transactions ORDER BY started_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]
