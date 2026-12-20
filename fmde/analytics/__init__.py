"""Shared read-only analytics layer for Global Potential Analysis, Player Discovery, and Evolution Insights."""
from __future__ import annotations

from fmde.analytics.global_analysis import (
    AGE_GROUP_ORDER,
    ELITE_THRESHOLDS,
    PA_BUCKET_LABELS,
    POS_GROUP_ORDER,
    UNKNOWN_KEY,
    AnalyticsPlayerRow,
    GlobalAnalysisSummary,
    GroupStats,
    build_analytics_rows,
    compute_global_analysis,
    is_writer_eligible,
)

__all__ = [
    "AGE_GROUP_ORDER",
    "ELITE_THRESHOLDS",
    "PA_BUCKET_LABELS",
    "POS_GROUP_ORDER",
    "UNKNOWN_KEY",
    "AnalyticsPlayerRow",
    "GlobalAnalysisSummary",
    "GroupStats",
    "build_analytics_rows",
    "compute_global_analysis",
    "is_writer_eligible",
]
