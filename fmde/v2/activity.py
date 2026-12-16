"""FMD-012 §9–§10 — Revised Per-Season Activity Decay & Injury-Relief Module.

Rules (confirmed by user in FMD-012):
  - Replaces lifetime -5 cap with per-season base max `-5 PA` (`6m: -2.5`, `1y: -5`,
    `2y: -10`, `3y: -15`, `5y: -25`, evaluated per season in multi-season packages).
  - ONLY evaluates players NOT evaluated by professional, youth, reserve, or ambiguous performance.
  - Under-18 strictly EXEMPT (0 decay).
  - Age multipliers: <18: 0%, 18-20: 25%, 21-23: 60%, 24-30: 100%, 31-33: 75%, 34+: 50%.
  - Minutes multipliers (pro-rated for partial periods): 0: 100%, 1-90: 90%, 91-270: 75%,
    271-450: 50%, 451-900: 25%, >900: 0%.
  - Missing statistics / missing history row NEVER interpreted as verified 0 minutes.
  - Offseason / season-not-started players strictly protected (0 decay).
  - Unverified long-injury duration (`severity 2/3` without `end_date`) protects player from
    unverified activity penalty (`DUSUK_KISMI`).
  - Revised Injury Relief (§10):
      `final_activity_loss = base_activity_loss * (1 - injury_relief_max * injury_ratio)`
      where `injury_relief_max = 0.40` (default) and `injury_ratio ∈ [0, 1]` from verified
      realized overlap-merged injury days. NEVER produces positive PA!
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from fmde.models import PlayerRecord
from fmde.v2.config import FMDEV2Config
from fmde.v2.injury import merge_injury_intervals
from fmde.v2.models import PlayerActivityContext, V2PlayerSeasonState


def round_half_away(val: float) -> int:
    """Sign-independent symmetric rounding (+0.5 -> +1, -0.5 -> -1)."""
    if val == 0.0:
        return 0
    return int(math.copysign(math.floor(abs(val) + 0.5 + 1e-12), val))


@dataclass(frozen=True, slots=True)
class ActivityEvalResult:
    eligible: bool
    effective_months: float | None
    age_mult: float
    minutes_mult: float
    base_activity_loss: float
    injury_ratio: float
    injury_relief_amount: float
    final_activity_loss_raw: float
    delta_pa: int  # <= 0
    verified_injury_days: int
    data_confidence: str
    reason: str
    # Backward-compatible fields kept for V2PlayerSeasonState
    target_episode_loss: float = 0.0
    incremental_raw_loss: float = 0.0
    new_episode_loss_applied: float = 0.0
    new_residual: float = 0.0
    episode_active_after: bool = False


def evaluate_player_activity_v2(
    player: PlayerRecord,
    ctx: PlayerActivityContext | None,
    state: V2PlayerSeasonState,
    *,
    evaluated_by_performance: bool,
    verified_injury_days: int = 0,
    cfg: FMDEV2Config,
) -> ActivityEvalResult:
    """Compute per-period activity PA loss with injury relief (strictly <= 0)."""
    if not cfg.enable_activity:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "YUKSEK", "aktiflik modülü kapalı"
        )
    if evaluated_by_performance:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "YUKSEK",
            "performans yolunda değerlendirildi (aktiflik cezası yok)",
        )
    if player.is_retired or player.ca <= 0 or player.pa is None or player.pa <= 0 or player.pa > 200:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "BELIRSIZ", "geçersiz/emekli oyuncu"
        )
    if player.age is None:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "BELIRSIZ", "yaş bilgisi eksik"
        )
    if player.age < cfg.activity_exempt_below_age:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "YUKSEK",
            f"{cfg.activity_exempt_below_age} yaş altı aktiflik muafiyeti",
        )
    if ctx is None:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "BELIRSIZ", "aktiflik verisi yok"
        )
    if ctx.is_offseason_or_not_started:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "YUKSEK",
            "sezon başlamamış / sezon arası koruması",
        )
    if ctx.has_unverified_duration_injury:
        return ActivityEvalResult(
            False, None, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "DUSUK_KISMI",
            "süresi doğrulanamayan uzun sakatlık kaydı (korumalı atlama)",
        )

    frac = max(1.0 / 12.0, min(1.0, ctx.season_fraction))
    min_mult = cfg.activity_minutes_mult(ctx.unique_total_minutes, frac)
    age_mult = cfg.activity_age_mult(player.age)

    if min_mult <= 0.0:
        return ActivityEvalResult(
            False, 0.0, age_mult, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, "YUKSEK",
            f"yeterli toplam dakika ({ctx.unique_total_minutes} dk, aktif)",
        )

    # Require verified evidence: either verified free-agent duration OR verified match opportunity (e.g. modeled 0-min row)
    has_verified_fa = ctx.is_free_agent and ctx.inactivity_months_verified is not None
    if not has_verified_fa and not ctx.has_match_opportunity_evidence:
        return ActivityEvalResult(
            False, None, age_mult, min_mult, 0.0, 0.0, 0.0, 0.0, 0, 0, "BELIRSIZ",
            "doğrulanmış maç fırsatı / kulüpsüzlük süresi kanıtı yok",
        )
    if ctx.is_free_agent and ctx.inactivity_months_verified is not None and ctx.inactivity_months_verified < 3.0 and not ctx.has_match_opportunity_evidence:
        return ActivityEvalResult(
            False, ctx.inactivity_months_verified, age_mult, min_mult, 0.0, 0.0, 0.0, 0.0, 0, 0, "YUKSEK",
            f"kısa kulüpsüzlük süresi ({ctx.inactivity_months_verified:.1f} ay): aktiflik kaybı yok",
        )

    # Compute verified overlap-merged injury days (from context intervals or passed value)
    if ctx.verified_injury_intervals:
        _, inj_days = merge_injury_intervals(ctx.verified_injury_intervals)
    else:
        inj_days = max(0, verified_injury_days)

    period_days = max(30.0, ctx.period_days if ctx.period_days > 0 else 365.0 * frac)
    injury_ratio = min(1.0, max(0.0, inj_days / period_days))

    # Effective duration fraction (free agents with verified months scale proportionally up to frac)
    eff_frac = frac
    if ctx.is_free_agent and ctx.inactivity_months_verified is not None and not ctx.has_match_opportunity_evidence:
        eff_frac = min(frac, max(0.0, ctx.inactivity_months_verified / 12.0))

    # Base activity loss: annual_max_loss (5.0) * eff_frac * age_mult * min_mult
    base_loss = cfg.activity_annual_max_loss * eff_frac * age_mult * min_mult

    # Revised Injury Relief (§10): final_loss = base_loss * (1 - injury_relief_max * injury_ratio)
    relief_amount = 0.0
    if cfg.enable_injury_relief and base_loss > 0.0 and injury_ratio > 0.0:
        relief_amount = base_loss * (cfg.injury_relief_max * injury_ratio)

    final_loss_raw = max(0.0, base_loss - relief_amount)
    int_loss = round_half_away(final_loss_raw)
    delta_pa = -int_loss  # strictly <= 0

    conf = "KESIN" if (ctx.has_match_opportunity_evidence or ctx.is_free_agent) else "YAKLASIK"
    tag = "kulüpsüzlük aktiflik kaybı" if ctx.is_free_agent else "düşük aktiflik kaybı"
    if delta_pa < 0:
        if relief_amount > 0.01:
            reason = (
                f"{tag} (temel -{base_loss:.2f}, sakatlık hafifletmesi +{relief_amount:.2f} "
                f"[{inj_days}g/%{injury_ratio*100:.0f}], yaş×{age_mult:.2f}, dk={ctx.unique_total_minutes}): PA {delta_pa:+d}"
            )
        else:
            reason = (
                f"{tag} (temel -{base_loss:.2f}, yaş×{age_mult:.2f}, dk={ctx.unique_total_minutes}×{min_mult:.2f}): PA {delta_pa:+d}"
            )
    else:
        reason = f"{tag} eşik altında (-{final_loss_raw:.2f}): PA değişmedi"

    return ActivityEvalResult(
        eligible=True,
        effective_months=round(eff_frac * 12.0, 2),
        age_mult=age_mult,
        minutes_mult=min_mult,
        base_activity_loss=round(base_loss, 4),
        injury_ratio=round(injury_ratio, 4),
        injury_relief_amount=round(relief_amount, 4),
        final_activity_loss_raw=round(final_loss_raw, 4),
        delta_pa=delta_pa,
        verified_injury_days=inj_days,
        data_confidence=conf,
        reason=reason,
        target_episode_loss=round(final_loss_raw, 4),
        incremental_raw_loss=round(final_loss_raw, 4),
        new_episode_loss_applied=round(final_loss_raw, 4),
        new_residual=0.0,
        episode_active_after=True,
    )
