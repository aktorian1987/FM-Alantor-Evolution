"""FMD-011.8 — Backward-Compatible SQLite State Store for FMDE Algorithm v2.0.

Adds isolated `v2_*` tables alongside existing `v1.0` `SeasonStateStore` tables:
  - `v2_runs`: Transaction/run metadata, algorithm_version, config_version, period_key, rollback link.
  - `v2_player_season_state`: Per-player season budget, mechanism deltas, fractional residuals,
    activity/injury episodes, and RollSeason streak.
  - `v2_evaluation_ledger`: Full per-player auditable mechanism breakdown per committed run.

NEVER mutates or drops existing `v1.0` tables. Detects v1.0 overlap on migration.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fmde.v2.config import FMDEV2Config
from fmde.v2.models import V2PlayerEvaluation, V2PlayerSeasonState


class V2StateStore:
    """Persistent SQLite state store for FMDE v2.0 experimental engine."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS v2_runs (
                    run_id TEXT PRIMARY KEY,
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    season_year INTEGER NOT NULL,
                    period_key TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    game_date TEXT NOT NULL,
                    data_fingerprint TEXT NOT NULL,
                    algorithm_version TEXT NOT NULL,
                    config_version TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    rolled_back_by TEXT,
                    players_evaluated INTEGER NOT NULL DEFAULT 0,
                    players_changed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_v2_runs_career_branch_period
                    ON v2_runs (career_id, branch_id, season_year, period_key, status);

                CREATE TABLE IF NOT EXISTS v2_player_season_state (
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    player_uid INTEGER NOT NULL,
                    season_year INTEGER NOT NULL,
                    season_net_applied INTEGER NOT NULL DEFAULT 0,
                    pos_perf_applied INTEGER NOT NULL DEFAULT 0,
                    pro_applied INTEGER NOT NULL DEFAULT 0,
                    youth_applied INTEGER NOT NULL DEFAULT 0,
                    reserve_applied INTEGER NOT NULL DEFAULT 0,
                    ambiguous_applied INTEGER NOT NULL DEFAULT 0,
                    breakthrough_applied INTEGER NOT NULL DEFAULT 0,
                    activity_applied INTEGER NOT NULL DEFAULT 0,
                    injury_applied INTEGER NOT NULL DEFAULT 0,
                    roll_season_applied INTEGER NOT NULL DEFAULT 0,
                    activity_residual REAL NOT NULL DEFAULT 0.0,
                    injury_residual REAL NOT NULL DEFAULT 0.0,
                    activity_episode_active INTEGER NOT NULL DEFAULT 0,
                    activity_episode_loss_applied REAL NOT NULL DEFAULT 0.0,
                    injury_episode_loss_applied REAL NOT NULL DEFAULT 0.0,
                    bad_seasons INTEGER NOT NULL DEFAULT 0,
                    last_roll_season_year INTEGER,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (career_id, branch_id, player_uid, season_year)
                );

                CREATE TABLE IF NOT EXISTS v2_evaluation_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    career_id TEXT NOT NULL,
                    branch_id TEXT NOT NULL,
                    player_uid INTEGER NOT NULL,
                    unique_id INTEGER NOT NULL,
                    season_year INTEGER,
                    evaluation_path TEXT NOT NULL,
                    data_confidence TEXT NOT NULL,
                    ca INTEGER NOT NULL,
                    old_pa INTEGER,
                    new_pa INTEGER,
                    pro_delta INTEGER NOT NULL,
                    youth_delta INTEGER NOT NULL,
                    reserve_delta INTEGER NOT NULL,
                    ambiguous_delta INTEGER NOT NULL,
                    breakthrough_delta INTEGER NOT NULL,
                    activity_delta INTEGER NOT NULL,
                    injury_delta INTEGER NOT NULL,
                    roll_season_delta INTEGER NOT NULL,
                    raw_total_delta REAL NOT NULL,
                    unapplied_due_to_caps REAL NOT NULL,
                    final_delta_pa INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES v2_runs(run_id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()

    def has_committed_period(self, career_id: str, branch_id: str, season_year: int, period_key: str) -> bool:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT 1 FROM v2_runs
                WHERE career_id=? AND branch_id=? AND season_year=? AND period_key=? AND status='COMMITTED'
                LIMIT 1
                """,
                (career_id, branch_id, season_year, period_key),
            ).fetchone()
            return row is not None

    def check_v1_season_overlap(self, career_id: str, branch_id: str, season_year: int) -> int:
        """Detect if legacy v1.0 `applied_pa_changes` already processed players in this career/branch/season."""
        with closing(self._connect()) as conn:
            tbl = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='applied_pa_changes'"
            ).fetchone()
            if not tbl:
                return 0
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM applied_pa_changes WHERE career_id=? AND branch_id=? AND season_year=?",
                (career_id, branch_id, season_year),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def load_player_states(
        self, career_id: str, branch_id: str, season_year: int
    ) -> dict[int, V2PlayerSeasonState]:
        """Load per-player states for `season_year`, carrying forward persistent episodes & RollSeason from prior season."""
        states: dict[int, V2PlayerSeasonState] = {}
        with closing(self._connect()) as conn:
            # First carry forward multi-season persistent fields (episodes + bad_seasons) from latest prior season
            prior_rows = conn.execute(
                """
                SELECT s.* FROM v2_player_season_state s
                INNER JOIN (
                    SELECT player_uid, MAX(season_year) AS max_yr
                    FROM v2_player_season_state
                    WHERE career_id=? AND branch_id=? AND season_year < ?
                    GROUP BY player_uid
                ) m ON s.player_uid = m.player_uid AND s.season_year = m.max_yr
                WHERE s.career_id=? AND s.branch_id=?
                """,
                (career_id, branch_id, season_year, career_id, branch_id),
            ).fetchall()
            for r in prior_rows:
                # Fractional residuals and season caps NEVER carry into a new season (Design §10)!
                states[int(r["player_uid"])] = V2PlayerSeasonState(
                    player_uid=int(r["player_uid"]),
                    season_year=season_year,
                    activity_episode_active=bool(r["activity_episode_active"]),
                    activity_episode_loss_applied=float(r["activity_episode_loss_applied"]),
                    injury_episode_loss_applied=float(r["injury_episode_loss_applied"]),
                    bad_seasons=int(r["bad_seasons"]),
                    last_roll_season_year=r["last_roll_season_year"],
                )

            # Overlay current season rows (exact intra-season budget & residuals)
            cur_rows = conn.execute(
                """
                SELECT * FROM v2_player_season_state
                WHERE career_id=? AND branch_id=? AND season_year=?
                """,
                (career_id, branch_id, season_year),
            ).fetchall()
            for r in cur_rows:
                states[int(r["player_uid"])] = V2PlayerSeasonState(
                    player_uid=int(r["player_uid"]),
                    season_year=season_year,
                    season_net_applied=int(r["season_net_applied"]),
                    pos_perf_applied=int(r["pos_perf_applied"]),
                    pro_applied=int(r["pro_applied"]),
                    youth_applied=int(r["youth_applied"]),
                    reserve_applied=int(r["reserve_applied"]),
                    ambiguous_applied=int(r["ambiguous_applied"]),
                    breakthrough_applied=int(r["breakthrough_applied"]),
                    activity_applied=int(r["activity_applied"]),
                    injury_applied=int(r["injury_applied"]),
                    roll_season_applied=int(r["roll_season_applied"]),
                    activity_residual=float(r["activity_residual"]),
                    injury_residual=float(r["injury_residual"]),
                    activity_episode_active=bool(r["activity_episode_active"]),
                    activity_episode_loss_applied=float(r["activity_episode_loss_applied"]),
                    injury_episode_loss_applied=float(r["injury_episode_loss_applied"]),
                    bad_seasons=int(r["bad_seasons"]),
                    last_roll_season_year=r["last_roll_season_year"],
                )
        return states

    def list_runs(self, career_id: str | None = None, branch_id: str | None = None, limit: int = 50) -> list[dict]:
        """List committed & rolled-back v2.0 runs for History tab and audit reporting."""
        with closing(self._connect()) as conn:
            if career_id and branch_id:
                rows = conn.execute(
                    """
                    SELECT r.*,
                           COALESCE((SELECT SUM(final_delta_pa) FROM v2_evaluation_ledger l WHERE l.run_id = r.run_id), 0) AS net_pa_delta
                    FROM v2_runs r
                    WHERE r.career_id=? AND r.branch_id=?
                    ORDER BY r.created_at DESC LIMIT ?
                    """,
                    (career_id, branch_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT r.*,
                           COALESCE((SELECT SUM(final_delta_pa) FROM v2_evaluation_ledger l WHERE l.run_id = r.run_id), 0) AS net_pa_delta
                    FROM v2_runs r
                    ORDER BY r.created_at DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_last_committed_date(self, career_id: str, branch_id: str) -> str | None:
        """Return latest committed game_date ISO string (informational only; never blocks)."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT game_date FROM v2_runs
                WHERE career_id=? AND branch_id=? AND status='COMMITTED'
                ORDER BY created_at DESC LIMIT 1
                """,
                (career_id, branch_id),
            ).fetchone()
            return str(row["game_date"]) if row else None

    def commit_run(
        self,
        *,
        career_id: str,
        branch_id: str,
        season_year: int,
        period_key: str,
        source_kind: str,
        game_date: str,
        data_fingerprint: str,
        cfg: FMDEV2Config,
        evaluations: list[V2PlayerEvaluation],
        next_states: dict[int, V2PlayerSeasonState],
        allow_repeat: bool = False,
        run_id_override: str | None = None,
    ) -> str:
        """Persist a committed v2.0 run atomically.

        When `allow_repeat=True` (FMD-012 independent packages), repeating the same
        `(season_year, period_key)` is allowed while duplicate `run_id_override`
        (technical double-write / double-click) is still strictly rejected by PRIMARY KEY.
        """
        if not allow_repeat and self.has_committed_period(career_id, branch_id, season_year, period_key):
            raise ValueError(f"Mükerrer dönem engellendi: {career_id}/{branch_id}/{season_year}/{period_key}")

        run_id = run_id_override or f"v2_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        ev_cnt = sum(1 for e in evaluations if e.status != "skipped")
        chg_cnt = sum(1 for e in evaluations if e.final_delta_pa != 0)

        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO v2_runs (
                    run_id, career_id, branch_id, season_year, period_key, source_kind,
                    game_date, data_fingerprint, algorithm_version, config_version,
                    config_json, status, players_evaluated, players_changed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'COMMITTED', ?, ?, ?)
                """,
                (
                    run_id, career_id, branch_id, season_year, period_key, source_kind,
                    game_date, data_fingerprint, cfg.algorithm_version, cfg.config_version,
                    json.dumps(cfg.to_dict(), ensure_ascii=False), ev_cnt, chg_cnt, now,
                ),
            )
            conn.executemany(
                """
                INSERT INTO v2_evaluation_ledger (
                    run_id, career_id, branch_id, player_uid, unique_id, season_year,
                    evaluation_path, data_confidence, ca, old_pa, new_pa,
                    pro_delta, youth_delta, reserve_delta, ambiguous_delta,
                    breakthrough_delta, activity_delta, injury_delta, roll_season_delta,
                    raw_total_delta, unapplied_due_to_caps, final_delta_pa, reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id, career_id, branch_id, e.uid, e.unique_id, e.season_year,
                        e.evaluation_path, e.data_confidence, e.ca, e.old_pa, e.new_pa,
                        e.pro_delta, e.youth_delta, e.reserve_delta, e.ambiguous_delta,
                        e.breakthrough_delta, e.activity_delta, e.injury_delta, e.roll_season_delta,
                        e.raw_total_delta, e.unapplied_due_to_caps, e.final_delta_pa, e.reason,
                    )
                    for e in evaluations
                    if e.final_delta_pa != 0
                ],
            )
            conn.executemany(
                """
                INSERT INTO v2_player_season_state (
                    career_id, branch_id, player_uid, season_year,
                    season_net_applied, pos_perf_applied, pro_applied, youth_applied,
                    reserve_applied, ambiguous_applied, breakthrough_applied,
                    activity_applied, injury_applied, roll_season_applied,
                    activity_residual, injury_residual, activity_episode_active,
                    activity_episode_loss_applied, injury_episode_loss_applied,
                    bad_seasons, last_roll_season_year, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(career_id, branch_id, player_uid, season_year) DO UPDATE SET
                    season_net_applied=excluded.season_net_applied,
                    pos_perf_applied=excluded.pos_perf_applied,
                    pro_applied=excluded.pro_applied,
                    youth_applied=excluded.youth_applied,
                    reserve_applied=excluded.reserve_applied,
                    ambiguous_applied=excluded.ambiguous_applied,
                    breakthrough_applied=excluded.breakthrough_applied,
                    activity_applied=excluded.activity_applied,
                    injury_applied=excluded.injury_applied,
                    roll_season_applied=excluded.roll_season_applied,
                    activity_residual=excluded.activity_residual,
                    injury_residual=excluded.injury_residual,
                    activity_episode_active=excluded.activity_episode_active,
                    activity_episode_loss_applied=excluded.activity_episode_loss_applied,
                    injury_episode_loss_applied=excluded.injury_episode_loss_applied,
                    bad_seasons=excluded.bad_seasons,
                    last_roll_season_year=excluded.last_roll_season_year,
                    updated_at=excluded.updated_at
                """,
                [
                    (
                        career_id, branch_id, st.player_uid, st.season_year,
                        st.season_net_applied, st.pos_perf_applied, st.pro_applied, st.youth_applied,
                        st.reserve_applied, st.ambiguous_applied, st.breakthrough_applied,
                        st.activity_applied, st.injury_applied, st.roll_season_applied,
                        st.activity_residual, st.injury_residual, int(st.activity_episode_active),
                        st.activity_episode_loss_applied, st.injury_episode_loss_applied,
                        st.bad_seasons, st.last_roll_season_year, now,
                    )
                    for st in next_states.values()
                ],
            )
            conn.commit()
        return run_id

    def mark_rolled_back(self, run_id: str) -> bool:
        """Mark a committed v2.0 run as ROLLED_BACK and reverse its season budget contributions."""
        with closing(self._connect()) as conn:
            run = conn.execute("SELECT * FROM v2_runs WHERE run_id=? AND status='COMMITTED'", (run_id,)).fetchone()
            if not run:
                return False
            ledger = conn.execute("SELECT * FROM v2_evaluation_ledger WHERE run_id=?", (run_id,)).fetchall()
            for row in ledger:
                pos_rev = max(0, int(row["pro_delta"]) + int(row["youth_delta"]) + int(row["reserve_delta"]) + int(row["ambiguous_delta"])) + max(0, int(row["breakthrough_delta"]))
                conn.execute(
                    """
                    UPDATE v2_player_season_state
                    SET season_net_applied = season_net_applied - ?,
                        pos_perf_applied = MAX(0, pos_perf_applied - ?),
                        pro_applied = pro_applied - ?,
                        youth_applied = youth_applied - ?,
                        reserve_applied = reserve_applied - ?,
                        ambiguous_applied = ambiguous_applied - ?,
                        breakthrough_applied = breakthrough_applied - ?,
                        activity_applied = activity_applied - ?,
                        injury_applied = injury_applied - ?,
                        roll_season_applied = roll_season_applied - ?
                    WHERE career_id=? AND branch_id=? AND player_uid=? AND season_year=?
                    """,
                    (
                        int(row["final_delta_pa"]), pos_rev, int(row["pro_delta"]), int(row["youth_delta"]),
                        int(row["reserve_delta"]), int(row["ambiguous_delta"]), int(row["breakthrough_delta"]),
                        int(row["activity_delta"]), int(row["injury_delta"]), int(row["roll_season_delta"]),
                        run["career_id"], run["branch_id"], int(row["player_uid"]), int(run["season_year"]),
                    ),
                )
            conn.execute("UPDATE v2_runs SET status='ROLLED_BACK', rolled_back_by=? WHERE run_id=?", (datetime.now(timezone.utc).isoformat(), run_id))
            conn.commit()
            return True
