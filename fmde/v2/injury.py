"""FMD-011.6 — Independent Injury PA Decay Module (Design §8).

Rules (K/D):
  - Completely independent of performance (a player can gain +5 from performance AND lose -1 from injury -> +4).
  - Under-18 inactivity exemption does NOT automatically carry over to injury (`injury_age_multiplier = 1.0` default).
  - Merges overlapping `(start_date, end_date)` injury intervals so overlapping days are counted ONCE.
  - Cumulative loss targets: <3m: 0, 3-6m: 0.5, 6-9m: 1, 9-12m: 2, 12-18m: 3, 18-24m: 4, >=24m: 5.
  - Multi-season continuous injuries apply ONLY the incremental delta (`max(0, target - prev_applied)`).
  - NEVER fabricates duration for old injury records lacking an `end_date` (reports uncertainty instead).
  - NEVER refunds PA on recovery.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from fmde.models import PlayerRecord
from fmde.v2.config import FMDEV2Config
from fmde.v2.models import InjuryInterval, V2PlayerSeasonState


@dataclass(frozen=True, slots=True)
class InjuryEvalResult:
    verified_days: int
    verified_months: float
    target_loss: float
    incremental_raw_loss: float
    delta_pa: int  # <= 0
    new_episode_loss_applied: float
    new_residual: float
    has_unverified_records: bool
    data_confidence: str
    reason: str


def merge_injury_intervals(intervals: tuple[InjuryInterval, ...] | list[InjuryInterval]) -> tuple[list[tuple[date, date]], int]:
    """Merge overlapping/adjacent injury intervals so overlapping days are counted strictly ONCE."""
    valid = sorted(
        ((iv.start_date, iv.end_date) for iv in intervals if iv.start_date <= iv.end_date),
        key=lambda x: (x[0], x[1]),
    )
    if not valid:
        return [], 0
    merged: list[tuple[date, date]] = [valid[0]]
    for st, en in valid[1:]:
        prev_st, prev_en = merged[-1]
        if st <= prev_en:
            merged[-1] = (prev_st, max(prev_en, en))
        else:
            merged.append((st, en))
    total_days = sum((en - st).days for st, en in merged)
    return merged, total_days


def evaluate_player_injury_v2(
    player: PlayerRecord,
    intervals: tuple[InjuryInterval, ...] | list[InjuryInterval],
    *,
    has_unverified_duration_records: bool,
    state: V2PlayerSeasonState,
    cfg: FMDEV2Config,
) -> InjuryEvalResult:
    """Evaluate independent injury PA impact with overlap deduplication and multi-season tracking."""
    if not cfg.enable_injury:
        return InjuryEvalResult(0, 0.0, 0.0, 0.0, 0, state.injury_episode_loss_applied, state.injury_residual, has_unverified_duration_records, "YUKSEK", "sakatlık modülü kapalı")
    if player.is_retired or player.ca <= 0 or player.pa is None or player.pa <= 0 or player.pa > 200:
        return InjuryEvalResult(0, 0.0, 0.0, 0.0, 0, state.injury_episode_loss_applied, state.injury_residual, has_unverified_duration_records, "BELIRSIZ", "geçersiz/emekli oyuncu")

    _merged, total_days = merge_injury_intervals(intervals)
    months = total_days / 30.4375
    if total_days <= 0:
        if has_unverified_duration_records:
            return InjuryEvalResult(
                0, 0.0, 0.0, 0.0, 0,
                state.injury_episode_loss_applied, state.injury_residual,
                True, "DUSUK_KISMI", "geçmiş sakatlık kaydı var ancak kesin bitiş/süre yok (tahmini ceza uygulanmadı)",
            )
        return InjuryEvalResult(0, 0.0, 0.0, 0.0, 0, state.injury_episode_loss_applied, state.injury_residual, False, "YUKSEK", "doğrulanmış uzun sakatlık yok")

    target_loss = cfg.injury_duration_loss(months) * cfg.injury_age_multiplier
    inc_raw = max(0.0, target_loss - state.injury_episode_loss_applied)
    total_with_res = inc_raw + state.injury_residual
    int_loss = int(math.floor(total_with_res + 1e-9))
    new_residual = round(total_with_res - int_loss, 4)

    delta_pa = -int_loss
    new_applied = state.injury_episode_loss_applied + inc_raw
    conf = "ORTA" if has_unverified_duration_records else "YUKSEK"
    if delta_pa < 0:
        reason = f"bağımsız sakatlık etkisi ({total_days} gün / {months:.1f} ay): PA {delta_pa:+d}"
    elif months < 3.0:
        reason = f"kısa süreli sakatlık ({total_days} gün < 3 ay): PA kaybı yok"
    else:
        reason = f"sakatlık ({total_days} gün / {months:.1f} ay): hedef daha önce uygulandı veya kesir birikti ({new_residual:.2f})"

    return InjuryEvalResult(
        verified_days=total_days,
        verified_months=round(months, 2),
        target_loss=round(target_loss, 4),
        incremental_raw_loss=round(inc_raw, 4),
        delta_pa=delta_pa,
        new_episode_loss_applied=round(new_applied, 4),
        new_residual=new_residual,
        has_unverified_records=has_unverified_duration_records,
        data_confidence=conf,
        reason=reason,
    )
