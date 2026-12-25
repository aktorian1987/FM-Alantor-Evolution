"""FMAE-CA-01 — Per-Career Dynamic CA State, Separate Pos/Neg Annual Budgets & Observer Separation.

Tracks:
- Separate positive and negative annual budget consumption per player/season (prevents +N / -N cancellation abuse).
- Fractional CA carry accumulator (preserves sub-integer signals across monthly/quarterly runs).
- Applied period keys (prevents duplicate rewarding of the same period).
- Last evaluated cumulative minutes/rating (computes true incremental period stats).
- Observer separation: distinguishes natural vanilla CA growth from prior mod-written CA changes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(slots=True)
class PlayerCAState:
    """Mutable per-player state within a single career."""

    unique_id: int
    season_year: int = 0
    pos_budget_used: int = 0
    neg_budget_used: int = 0
    frac_carry: float = 0.0

    # Period deduplication & incremental seasonal stat tracking
    applied_period_keys: set[str] = field(default_factory=set)
    last_eval_season_year: int | None = None
    last_eval_minutes: int = 0
    last_eval_rating: float | None = None

    # Observer separation (natural vanilla CA vs mod-written CA)
    last_observed_ca: int | None = None
    last_mod_delta_ca: int = 0
    last_write_date: date | None = None

    def ensure_season(self, season_year: int) -> None:
        """Reset annual budgets & seasonal stat cursors when advancing to a new season."""
        if self.season_year != season_year:
            self.season_year = season_year
            self.pos_budget_used = 0
            self.neg_budget_used = 0
            self.frac_carry = 0.0
            self.last_eval_season_year = season_year
            self.last_eval_minutes = 0
            self.last_eval_rating = None

    def observed_vanilla_delta(self, current_ca: int) -> int | None:
        """Compute natural FM CA change since last observation, excluding our own prior mod write.

        Returns None when no Observer history exists yet (first run — safe, explainable fallback).
        """
        if self.last_observed_ca is None:
            return None
        expected_post_mod_ca = self.last_observed_ca + self.last_mod_delta_ca
        return current_ca - expected_post_mod_ca

    def days_since_last_write(self, current_date: date | None) -> int | None:
        if current_date is None or self.last_write_date is None:
            return None
        return max(0, (current_date - self.last_write_date).days)

    def clone(self) -> PlayerCAState:
        return PlayerCAState(
            unique_id=self.unique_id,
            season_year=self.season_year,
            pos_budget_used=self.pos_budget_used,
            neg_budget_used=self.neg_budget_used,
            frac_carry=self.frac_carry,
            applied_period_keys=set(self.applied_period_keys),
            last_eval_season_year=self.last_eval_season_year,
            last_eval_minutes=self.last_eval_minutes,
            last_eval_rating=self.last_eval_rating,
            last_observed_ca=self.last_observed_ca,
            last_mod_delta_ca=self.last_mod_delta_ca,
            last_write_date=self.last_write_date,
        )

    def to_dict(self) -> dict:
        return {
            "unique_id": self.unique_id,
            "season_year": self.season_year,
            "pos_budget_used": self.pos_budget_used,
            "neg_budget_used": self.neg_budget_used,
            "frac_carry": round(self.frac_carry, 6),
            "applied_period_keys": sorted(self.applied_period_keys),
            "last_eval_season_year": self.last_eval_season_year,
            "last_eval_minutes": self.last_eval_minutes,
            "last_eval_rating": self.last_eval_rating,
            "last_observed_ca": self.last_observed_ca,
            "last_mod_delta_ca": self.last_mod_delta_ca,
            "last_write_date": self.last_write_date.isoformat() if self.last_write_date else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> PlayerCAState:
        lwd = data.get("last_write_date")
        return cls(
            unique_id=int(data["unique_id"]),
            season_year=int(data.get("season_year", 0)),
            pos_budget_used=int(data.get("pos_budget_used", 0)),
            neg_budget_used=int(data.get("neg_budget_used", 0)),
            frac_carry=float(data.get("frac_carry", 0.0)),
            applied_period_keys=set(data.get("applied_period_keys", ())),
            last_eval_season_year=data.get("last_eval_season_year"),
            last_eval_minutes=int(data.get("last_eval_minutes", 0)),
            last_eval_rating=data.get("last_eval_rating"),
            last_observed_ca=data.get("last_observed_ca"),
            last_mod_delta_ca=int(data.get("last_mod_delta_ca", 0)),
            last_write_date=date.fromisoformat(lwd) if lwd else None,
        )


@dataclass(slots=True)
class CareerCAState:
    """In-memory serializable state store for one FM career."""

    career_id: str
    players: dict[int, PlayerCAState] = field(default_factory=dict)

    def get_or_create(self, unique_id: int) -> PlayerCAState:
        st = self.players.get(unique_id)
        if st is None:
            st = PlayerCAState(unique_id=unique_id)
            self.players[unique_id] = st
        return st

    def clone(self) -> CareerCAState:
        return CareerCAState(
            career_id=self.career_id,
            players={uid: st.clone() for uid, st in self.players.items()},
        )

    def to_dict(self) -> dict:
        return {
            "career_id": self.career_id,
            "players": {str(uid): st.to_dict() for uid, st in sorted(self.players.items())},
        }

    @classmethod
    def from_dict(cls, data: dict) -> CareerCAState:
        return cls(
            career_id=str(data["career_id"]),
            players={int(uid): PlayerCAState.from_dict(st) for uid, st in data.get("players", {}).items()},
        )
