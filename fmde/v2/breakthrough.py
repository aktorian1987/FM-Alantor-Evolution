"""FMD-011.3 — Potential Breakthrough Bonus Module for FMDE v2.0 (Design §4).

Rules (all K):
  - `gap = old_pa - ca` (pre-evaluation verified values).
  - `bonus_factor = max_bonus * max(0, 1 - gap / max_gap)` (linear 20% at gap=0 -> 0% at gap>=10).
  - Applied ONLY to positive base PA delta (`base_positive_pa > 0`).
  - Age-independent eligibility; respects existing age & elite protections (`ca < up_block_ca`).
  - Never creates duplicate breakthrough on top of FMDY's ceiling breakthrough when `base_positive_pa == 0`.
  - Cannot exceed remaining positive performance budget (`real_pa_season_cap - already_applied_pos - base_positive_pa`).
  - If `base_positive_pa >= 12` -> bonus is strictly 0. If `base_positive_pa == 11` -> max bonus is +1.
  - Negative effects (injury/activity) NEVER unlock extra breakthrough headroom beyond +12.
"""
from __future__ import annotations

from dataclasses import dataclass

from fmde.v2.activity import round_half_away
from fmde.v2.config import FMDEV2Config


@dataclass(frozen=True, slots=True)
class BreakthroughResult:
    bonus_factor: float
    bonus_raw: float
    bonus_rounded: int
    bonus_applied: int
    unapplied_rounding: float
    unapplied_cap: int
    reason: str


def compute_potential_breakthrough(
    *,
    ca: int,
    old_pa: int | None,
    base_positive_pa: int,
    already_applied_pos_season: int,
    cfg: FMDEV2Config,
    source_path: str = "professional",
    package_cap: int | None = None,
) -> BreakthroughResult:
    """Compute auditable potential breakthrough bonus."""
    if not cfg.enable_breakthrough:
        return BreakthroughResult(0.0, 0.0, 0, 0, 0.0, 0, "potansiyel kırılımı kapalı")
    if source_path in ("official_youth", "official_reserve") and not cfg.breakthrough_on_youth_reserve:
        return BreakthroughResult(0.0, 0.0, 0, 0, 0.0, 0, "altyapı/rezerv yolunda kırılım kapalı (A)")
    if source_path == "ambiguous_non_comp" and not cfg.breakthrough_on_ambiguous:
        return BreakthroughResult(0.0, 0.0, 0, 0, 0.0, 0, "belirsiz müsabaka yolunda kırılım kapalı (A)")
    if old_pa is None or old_pa <= 0 or old_pa >= 200 or ca >= cfg.up_block_ca:
        return BreakthroughResult(0.0, 0.0, 0, 0, 0.0, 0, "elit/tavan koruması")
    if base_positive_pa <= 0:
        return BreakthroughResult(0.0, 0.0, 0, 0, 0.0, 0, "pozitif temel PA değişimi yok")

    gap = old_pa - ca
    if gap < 0 or gap >= cfg.breakthrough_max_gap:
        return BreakthroughResult(0.0, 0.0, 0, 0, 0.0, 0, f"PA-CA farkı eşik dışı (gap={gap})")

    factor = cfg.breakthrough_max_bonus * max(0.0, 1.0 - (gap / float(cfg.breakthrough_max_gap)))
    raw = base_positive_pa * factor
    rounded = round_half_away(raw)
    rounding_diff = round(raw - rounded, 4)

    # Positive performance budget cannot exceed package_cap (e.g. 6 half-season, 12 full-season)
    cap = package_cap if package_cap is not None else cfg.real_pa_season_cap
    remaining_pos_cap = max(0, cap - already_applied_pos_season - base_positive_pa)
    remaining_pa_200 = max(0, 200 - (old_pa + base_positive_pa))
    max_allowed = min(remaining_pos_cap, remaining_pa_200)

    applied = min(rounded, max_allowed)
    unapplied_cap = max(0, rounded - applied)

    if applied > 0:
        reason = f"potansiyel kırılımı (gap={gap}, %{factor*100:.0f}, ham +{raw:.2f} → +{applied})"
    elif rounded > 0 and max_allowed == 0:
        reason = f"potansiyel kırılımı paket +{cap}/200 sınırında engellendi (ham +{raw:.2f})"
    else:
        reason = f"potansiyel kırılımı yuvarlama altında (ham +{raw:.2f})"

    return BreakthroughResult(
        bonus_factor=round(factor, 4),
        bonus_raw=round(raw, 4),
        bonus_rounded=rounded,
        bonus_applied=applied,
        unapplied_rounding=rounding_diff,
        unapplied_cap=unapplied_cap,
        reason=reason,
    )
