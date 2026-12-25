"""FMAE-CA-01 — Versioned Configuration for Dynamic CA Engine (Option C: Vanilla-Aware Hybrid).

Central, immutable, versioned configuration. Does NOT alter fmde_v2.2 PA algorithm.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


CA_CONFIG_VERSION = "ca_v1.0"


class CAIntensity(str, Enum):
    LOW = "low"
    BALANCED = "balanced"
    HIGH = "high"


class CAFrequency(str, Enum):
    MONTHLY = "monthly"
    BIMONTHLY = "bimonthly"
    QUARTERLY = "quarterly"
    SEMIANNUAL = "semiannual"
    TRANSFER_WINDOWS = "transfer_windows"
    MID_AND_END_SEASON = "mid_and_end_season"
    SEASON_END = "season_end"
    MANUAL = "manual"


@dataclass(frozen=True, slots=True)
class IntensityProfile:
    multiplier: float
    annual_cap: int  # Maximum annual mod-driven CA change per direction (+cap and -cap tracked separately)


INTENSITY_PROFILES: dict[CAIntensity, IntensityProfile] = {
    CAIntensity.LOW: IntensityProfile(multiplier=0.65, annual_cap=5),
    CAIntensity.BALANCED: IntensityProfile(multiplier=1.00, annual_cap=10),
    CAIntensity.HIGH: IntensityProfile(multiplier=1.35, annual_cap=15),
}


@dataclass(frozen=True, slots=True)
class FrequencyProfile:
    period_fraction: float          # Fraction of a full season represented by one evaluation slice
    min_minutes: int                # Minimum incremental minutes required to evaluate
    reliability_full_minutes: float # Minutes at which reliability reaches 1.0
    observer_vanilla_threshold: float  # Vanilla CA delta threshold to activate anti-double-reward dampener
    default_write_cooldown_days: int   # Minimum days between actual CA writes (observation still accumulates)


FREQUENCY_PROFILES: dict[CAFrequency, FrequencyProfile] = {
    CAFrequency.MONTHLY: FrequencyProfile(
        period_fraction=1.0 / 12.0,
        min_minutes=45,
        reliability_full_minutes=150.0,
        observer_vanilla_threshold=1.0,
        default_write_cooldown_days=30,
    ),
    CAFrequency.BIMONTHLY: FrequencyProfile(
        period_fraction=1.0 / 6.0,
        min_minutes=75,
        reliability_full_minutes=300.0,
        observer_vanilla_threshold=1.5,
        default_write_cooldown_days=45,
    ),
    CAFrequency.QUARTERLY: FrequencyProfile(
        period_fraction=0.25,
        min_minutes=115,
        reliability_full_minutes=450.0,
        observer_vanilla_threshold=2.0,
        default_write_cooldown_days=45,
    ),
    CAFrequency.SEMIANNUAL: FrequencyProfile(
        period_fraction=0.50,
        min_minutes=225,
        reliability_full_minutes=900.0,
        observer_vanilla_threshold=2.5,
        default_write_cooldown_days=45,
    ),
    CAFrequency.TRANSFER_WINDOWS: FrequencyProfile(
        period_fraction=0.50,
        min_minutes=225,
        reliability_full_minutes=900.0,
        observer_vanilla_threshold=2.5,
        default_write_cooldown_days=45,
    ),
    CAFrequency.MID_AND_END_SEASON: FrequencyProfile(
        period_fraction=0.50,
        min_minutes=225,
        reliability_full_minutes=900.0,
        observer_vanilla_threshold=2.5,
        default_write_cooldown_days=45,
    ),
    CAFrequency.SEASON_END: FrequencyProfile(
        period_fraction=1.0,
        min_minutes=450,
        reliability_full_minutes=1800.0,
        observer_vanilla_threshold=4.0,
        default_write_cooldown_days=0,
    ),
    CAFrequency.MANUAL: FrequencyProfile(
        period_fraction=1.0,
        min_minutes=450,
        reliability_full_minutes=1800.0,
        observer_vanilla_threshold=4.0,
        default_write_cooldown_days=0,
    ),
}


@dataclass(frozen=True, slots=True)
class CAConfig:
    """Immutable, versioned configuration for the Option C Dynamic CA Engine."""

    config_version: str = CA_CONFIG_VERSION
    intensity: CAIntensity = CAIntensity.BALANCED
    frequency: CAFrequency = CAFrequency.SEASON_END
    db_balance_enabled: bool = True
    deterministic_seed: int = 2026
    enable_micro_randomness: bool = True

    # Core Option C performance coefficients (annualized baseline)
    k_pos: float = 14.5
    k_neg: float = 13.5
    deadzone: float = 0.14
    micro_noise_annual_scale: float = 0.60

    # Expected rating model parameters
    exp_base_rating: float = 6.76
    exp_ca_pivot: float = 95.0
    exp_ca_slope: float = 0.0048
    exp_env_slope: float = 0.0040
    exp_min_rating: float = 6.55
    exp_max_rating: float = 7.35
    default_club_rep: int = 5500

    # Environment (league/club rep) multiplier bounds
    env_mult_base: float = 0.65
    env_mult_slope: float = 0.45
    env_mult_min: float = 0.70
    env_mult_max: float = 1.10

    # Elite underperformance multiplier
    elite_neg_ca_threshold: int = 150
    elite_neg_mult: float = 1.15

    # Injury relief (reduces negative CA penalties only)
    injury_relief_start_days: int = 45
    injury_relief_span_days: float = 180.0
    injury_relief_floor: float = 0.25

    # Observer anti-double-reward / anti-double-penalty dampeners
    observer_pos_dampen: float = 0.65
    observer_neg_dampen: float = 0.50

    # Soft database balancing thresholds (annualized mean drift tolerance)
    db_balance_soft_mean_band: float = 0.60
    db_balance_min_scale: float = 0.55

    # Optional override for write cooldown days (None = use frequency profile default)
    write_cooldown_days_override: int | None = None

    @property
    def intensity_profile(self) -> IntensityProfile:
        return INTENSITY_PROFILES[self.intensity]

    @property
    def frequency_profile(self) -> FrequencyProfile:
        return FREQUENCY_PROFILES[self.frequency]

    @property
    def effective_write_cooldown_days(self) -> int:
        if self.write_cooldown_days_override is not None:
            return max(0, self.write_cooldown_days_override)
        return self.frequency_profile.default_write_cooldown_days

    def age_weights(self, age: int | None) -> tuple[float, float]:
        """Return (w_pos, w_neg) calibrated to RND-004 12-month Vanilla FM27 benchmark."""
        if age is None:
            return (0.75, 0.75)
        if age <= 17:
            return (0.35, 0.55)
        if age <= 20:
            return (0.55, 0.80)
        if age <= 26:
            return (1.15, 1.05)
        if age <= 29:
            return (0.95, 1.10)
        if age <= 32:
            return (0.45, 0.55)
        return (0.25, 0.25)
