"""FMDE Algorithm v2.0 Production Configuration (FMD-012).

Implements all user-confirmed v2.0 parameters while preserving `fmdy_pa_v1.0`
(`reconcile_ramp_step=0.02`, `SeasonCap=12`) untouched as an alternative/fallback.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

V2_ALGORITHM_VERSION = "fmde_v2.2"
V2_CONFIG_VERSION = "v2.2_2026_12_20"


@dataclass(frozen=True, slots=True)
class FMDEV2Config:
    """Complete parameter & feature-toggle configuration for the FMDE v2.0 engine."""

    algorithm_version: str = V2_ALGORITHM_VERSION
    config_version: str = V2_CONFIG_VERSION

    # Independent mechanism toggles
    enable_professional: bool = True
    enable_substitute_perf: bool = True  # FMD-012.2 §3: alternative path for benched (<30 min/app) players
    enable_breakthrough: bool = True
    enable_youth_reserve: bool = True
    enable_ambiguous_youth_friendly: bool = True  # Default ON with dynamic 5%-40% (FMD-012.1)
    enable_activity: bool = True
    enable_injury_relief: bool = True  # Revised §10 + FMD-012.2 §4: injury relieves activity loss ONLY
    enable_injury: bool = False  # Legacy independent injury PA penalty REMOVED from v2.0
    enable_roll_season: bool = True

    # Professional performance core (§3), Playing Time Reliability (v2.1) & Substitute path
    reconcile_ramp_step: float = 0.05
    deadband: float = 0.08
    virtual_season_cap: int = 12
    real_pa_season_cap: int = 12
    up_block_ca: int = 190
    substitute_perf_weight: float = 0.50  # Symmetric %50 weight ceiling for benched-only players
    enable_playing_time_reliability: bool = True
    reliability_min_minutes: float = 250.0
    reliability_full_minutes: float = 1800.0
    reliability_min_weight: float = 0.25
    reliability_max_weight: float = 1.00

    # Potential breakthrough bonus (§7)
    breakthrough_max_bonus: float = 0.20
    breakthrough_max_gap: int = 10
    breakthrough_on_youth_reserve: bool = False
    breakthrough_on_ambiguous: bool = False

    # Youth & Reserve performance (§8 + FMD-012.1 dynamic 5%-40% ambiguous weight)
    youth_weight_base: float = 0.30
    youth_weight_min: float = 0.10
    youth_weight_max: float = 0.50
    ambiguous_dynamic_weight_enabled: bool = True
    ambiguous_weight_min: float = 0.05
    ambiguous_weight_max: float = 0.40
    ambiguous_credit_step: float = 5.0
    ambiguous_weight: float = 0.10  # Fallback only when ambiguous_dynamic_weight_enabled=False
    youth_min_model_players: int = 20
    youth_min_apps: int = 5
    youth_min_minutes: int = 270
    youth_min_minutes_per_app: float = 30.0

    # Revised Activity / Inactivity decay (FMD-012.4 — annual -1 PA default, softened age & minute curve)
    activity_annual_max_loss: float = 1.0
    activity_exempt_below_age: int = 18
    activity_age_18_20: float = 0.10
    activity_age_21_23: float = 0.40
    activity_age_24_30: float = 1.00
    activity_age_31_33: float = 0.50
    activity_age_34_plus: float = 0.25
    # Full-season unique minutes multipliers (451+ -> %0!)
    activity_min_0: float = 1.00
    activity_min_1_90: float = 0.50
    activity_min_91_270: float = 0.25
    activity_min_271_450: float = 0.10
    activity_min_451_900: float = 0.00
    activity_min_over_900: float = 0.00

    # Revised Injury Relief (FMD-012.2 §4 — relieves activity loss ONLY, max %60)
    injury_relief_max: float = 0.60

    # Legacy fields kept strictly for backward compatibility with historical research scripts
    activity_loss_6_9m: float = 1.0
    activity_loss_9_12m: float = 2.0
    activity_loss_12_18m: float = 3.0
    activity_loss_18_24m: float = 4.0
    activity_loss_24m_plus: float = 5.0
    injury_age_multiplier: float = 1.0
    injury_loss_3_6m: float = 0.5
    injury_loss_6_9m: float = 1.0
    injury_loss_9_12m: float = 2.0
    injury_loss_12_18m: float = 3.0
    injury_loss_18_24m: float = 4.0
    injury_loss_24m_plus: float = 5.0

    # RollSeason (§11)
    bad_season_net: int = -3
    roll_drop_2_bad: int = -2
    roll_drop_3_plus_bad: int = -3

    def validate(self) -> list[str]:
        """Validate configuration bounds; return list of Turkish error messages (empty = valid)."""
        errs: list[str] = []
        if not (0.01 <= self.reconcile_ramp_step <= 0.20):
            errs.append("ReconcileRampStep 0.01 ile 0.20 arasında olmalıdır.")
        if not (0.0 <= self.deadband <= 0.30):
            errs.append("Deadband 0.00 ile 0.30 arasında olmalıdır.")
        if not (1 <= self.real_pa_season_cap <= 20):
            errs.append("Tam sezon PA sınırı 1 ile 20 arasında olmalıdır.")
        if not (0.0 <= self.breakthrough_max_bonus <= 0.50):
            errs.append("Potansiyel kırılımı maksimum katsayısı %0 ile %50 arasında olmalıdır.")
        if not (0.05 <= self.youth_weight_base <= 0.80):
            errs.append("Altyapı dinamik taban ağırlığı 0.05 ile 0.80 arasında olmalıdır.")
        if not (0.0 <= self.ambiguous_weight <= 0.50):
            errs.append("Ayrıştırılamayan maç ağırlığı %0 ile %50 arasında olmalıdır.")
        if not (0.05 <= self.ambiguous_weight_min <= self.ambiguous_weight_max <= 0.50):
            errs.append("Dinamik ayrıştırılamayan ağırlık aralığı 0.05 <= min <= max <= 0.50 olmalıdır.")
        if not (1.0 <= self.ambiguous_credit_step <= 20.0):
            errs.append("Dinamik kredi adımı 1.0 ile 20.0 arasında olmalıdır.")
        if not (0.0 <= self.activity_annual_max_loss <= 12.0):
            errs.append("Yıllık temel aktiflik kaybı 0 ile 12 arasında olmalıdır.")
        if not (0.0 <= self.injury_relief_max <= 1.0):
            errs.append("Sakatlık hafifletme katsayısı 0.00 ile 1.00 arasında olmalıdır.")
        if not (0.0 <= self.substitute_perf_weight <= 1.0):
            errs.append("Yedek oyuncu performans ağırlığı 0.00 ile 1.00 arasında olmalıdır.")
        if not (0.0 <= self.reliability_min_minutes < self.reliability_full_minutes <= 5000.0):
            errs.append("Oynama süresi güvenilirlik dakika aralığı geçersiz.")
        if not (0.0 < self.reliability_min_weight <= self.reliability_max_weight <= 1.0):
            errs.append("Oynama süresi güvenilirlik ağırlık aralığı 0.0 < min <= max <= 1.0 olmalıdır.")
        for label, val in (
            ("18-20 yaş katsayısı", self.activity_age_18_20),
            ("21-23 yaş katsayısı", self.activity_age_21_23),
            ("24-30 yaş katsayısı", self.activity_age_24_30),
            ("31-33 yaş katsayısı", self.activity_age_31_33),
            ("34+ yaş katsayısı", self.activity_age_34_plus),
        ):
            if not (0.0 <= val <= 1.5):
                errs.append(f"{label} 0.00 ile 1.50 arasında olmalıdır.")
        return errs

    def playing_time_reliability(self, total_minutes: int, period_fraction: float = 1.0) -> float:
        """Continuous symmetric playing-time reliability multiplier (fmde_v2.1).

        Full season (`period_fraction=1.0`): 250 min -> 0.25, 1800+ min -> 1.00.
        Short periods scale full reference proportionally (e.g. 0.5 -> 900 min, 1/12 -> 150 min)
        with safe zero-division protection when `full_ref <= min_ref`.
        """
        if not self.enable_playing_time_reliability:
            return 1.0
        frac = max(1.0 / 12.0, min(1.0, period_fraction))
        full_ref = self.reliability_full_minutes * frac
        min_ref = min(self.reliability_min_minutes, full_ref)
        if total_minutes >= full_ref:
            return self.reliability_max_weight
        span = full_ref - min_ref
        if span <= 1e-9:
            return self.reliability_max_weight
        progress = max(0.0, min(1.0, (float(total_minutes) - min_ref) / span))
        return self.reliability_min_weight + (self.reliability_max_weight - self.reliability_min_weight) * progress

    def activity_age_mult(self, age: int | None) -> float:
        if age is None or age < self.activity_exempt_below_age:
            return 0.0
        if age <= 20:
            return self.activity_age_18_20
        if age <= 23:
            return self.activity_age_21_23
        if age <= 30:
            return self.activity_age_24_30
        if age <= 33:
            return self.activity_age_31_33
        return self.activity_age_34_plus

    def activity_duration_loss(self, months: float) -> float:
        """Legacy helper retained for backward compatibility."""
        if months < 6.0:
            return 0.0
        if months < 9.0:
            return self.activity_loss_6_9m
        if months < 12.0:
            return self.activity_loss_9_12m
        if months < 18.0:
            return self.activity_loss_12_18m
        if months < 24.0:
            return self.activity_loss_18_24m
        return self.activity_loss_24m_plus

    def activity_minutes_mult(self, unique_minutes: int, season_fraction: float = 1.0) -> float:
        """Pro-rate full-season minute thresholds for partial windows."""
        frac = max(1.0 / 12.0, min(1.0, season_fraction))
        if unique_minutes <= 0:
            return self.activity_min_0
        if unique_minutes <= int(round(90 * frac)):
            return self.activity_min_1_90
        if unique_minutes <= int(round(270 * frac)):
            return self.activity_min_91_270
        if unique_minutes <= int(round(450 * frac)):
            return self.activity_min_271_450
        if unique_minutes <= int(round(900 * frac)):
            return self.activity_min_451_900
        return self.activity_min_over_900

    def injury_duration_loss(self, months: float) -> float:
        """Legacy helper retained for backward compatibility (disabled in v2.0)."""
        if months < 3.0:
            return 0.0
        if months < 6.0:
            return self.injury_loss_3_6m
        if months < 9.0:
            return self.injury_loss_6_9m
        if months < 12.0:
            return self.injury_loss_9_12m
        if months < 18.0:
            return self.injury_loss_12_18m
        if months < 24.0:
            return self.injury_loss_18_24m
        return self.injury_loss_24m_plus

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "FMDEV2Config":
        valid_fields = cls.__dataclass_fields__.keys()
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)

    def save_json(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> "FMDEV2Config":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
