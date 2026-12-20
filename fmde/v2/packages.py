"""FMD-012 §4–§6 — User-Controlled Independent Development Packages.

User-confirmed rules:
  - NO mandatory seasonal lock / NO duplicate period blocking: the user can apply ANY package
    at ANY time (even re-applying the same package on the same game date using current CA/PA).
  - State Store is used strictly for audit, reporting, and rollback — NEVER to block a user's
    intentional new package run.
  - Supports all 12 packages with explicit maximum PA caps:
      1m (±1), 2m (±2), 3m (±3), 6m (±6), half_season (±6), full_season (±12),
      1y (±12), 2y (±24), 3y (±36), 5y (±60), custom_range, all_career.
  - Short packages (`1m..half_season`) scale full-season performance proportionally (`cap/12`)
    when date-level match stats are unavailable, clearly labeled `YAKLASIK_DEGERLENDIRME`
    instead of disabling the whole package.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class PeriodMode(str, Enum):
    AUTO_FROM_STATE_STORE = "auto_from_state_store"
    MANUAL_START_DATE = "manual_start_date"
    DEVELOPMENT_PACKAGE = "development_package"


class DevelopmentPackage(str, Enum):
    MONTH_1 = "1m"
    MONTH_2 = "2m"
    MONTH_3 = "3m"
    MONTH_6 = "6m"
    HALF_SEASON = "half_season"
    FULL_SEASON = "full_season"
    YEAR_1 = "1y"
    YEAR_2 = "2y"
    YEAR_3 = "3y"
    YEAR_5 = "5y"
    CUSTOM_RANGE = "custom_range"
    ALL_CAREER = "all_career"


class ReliabilityClass(str, Enum):
    EXACT = "KESIN_DEGERLENDIRME"
    APPROXIMATE = "YAKLASIK_DEGERLENDIRME"
    INSUFFICIENT = "YETERSIZ_VERI"


class OverlapStatus(str, Enum):
    UNPROCESSED = "DEGERLENDIRILMEMIS"
    NO_HISTORY = "GECMIS_KAYIT_YOK"
    PARTIAL_OVERLAP = "KISMEN_CAKISAN"
    FULL_OVERLAP = "TAMAMEN_DEGERLENDIRILMIS"


PACKAGE_LABELS_TR: dict[DevelopmentPackage, str] = {
    DevelopmentPackage.MONTH_1: "1 Aylık (±1 PA)",
    DevelopmentPackage.MONTH_2: "2 Aylık (±2 PA)",
    DevelopmentPackage.MONTH_3: "3 Aylık (±3 PA)",
    DevelopmentPackage.MONTH_6: "6 Aylık (±6 PA)",
    DevelopmentPackage.HALF_SEASON: "Yarım Sezon (±6 PA)",
    DevelopmentPackage.FULL_SEASON: "Tam Sezon (±12 PA)",
    DevelopmentPackage.YEAR_1: "1 Yıllık (±12 PA)",
    DevelopmentPackage.YEAR_2: "2 Yıllık (±24 PA)",
    DevelopmentPackage.YEAR_3: "3 Yıllık (±36 PA)",
    DevelopmentPackage.YEAR_5: "5 Yıllık (±60 PA)",
    DevelopmentPackage.CUSTOM_RANGE: "Özel Tarih Aralığı",
    DevelopmentPackage.ALL_CAREER: "Tüm Erişilebilir Geçmiş",
}

SHORT_WINDOW_DAYS: dict[DevelopmentPackage, int] = {
    DevelopmentPackage.MONTH_1: 30,
    DevelopmentPackage.MONTH_2: 60,
    DevelopmentPackage.MONTH_3: 90,
    DevelopmentPackage.MONTH_6: 180,
    DevelopmentPackage.HALF_SEASON: 180,
}

PACKAGE_MAX_CAPS: dict[DevelopmentPackage, int] = {
    DevelopmentPackage.MONTH_1: 1,
    DevelopmentPackage.MONTH_2: 2,
    DevelopmentPackage.MONTH_3: 3,
    DevelopmentPackage.MONTH_6: 6,
    DevelopmentPackage.HALF_SEASON: 6,
    DevelopmentPackage.FULL_SEASON: 12,
    DevelopmentPackage.YEAR_1: 12,
    DevelopmentPackage.YEAR_2: 24,
    DevelopmentPackage.YEAR_3: 36,
    DevelopmentPackage.YEAR_5: 60,
}

MULTI_SEASON_COUNTS: dict[DevelopmentPackage, int] = {
    DevelopmentPackage.FULL_SEASON: 1,
    DevelopmentPackage.YEAR_1: 1,
    DevelopmentPackage.YEAR_2: 2,
    DevelopmentPackage.YEAR_3: 3,
    DevelopmentPackage.YEAR_5: 5,
}


@dataclass(frozen=True, slots=True)
class PackageResolution:
    mode: PeriodMode
    package: DevelopmentPackage
    label_tr: str
    requested_start: date | None
    requested_end: date
    effective_start: date | None
    effective_end: date
    target_completed_seasons: tuple[int, ...]
    package_max_cap: int
    period_fraction: float  # 1/12..1.0 for single/sub-season; 1.0 per season for multi-season
    uses_ongoing_season: bool
    uses_match_level_stats: bool
    reliability: ReliabilityClass
    requires_user_approval: bool
    missing_data_notes: tuple[str, ...]
    assumptions: tuple[str, ...]
    overlap_status: OverlapStatus
    overlapping_seasons: tuple[int, ...]
    state_store_notice: str | None
    blocked_by_default: bool
    conscious_reeval_eligible: bool


def resolve_user_evaluation_plan(
    *,
    mode: PeriodMode,
    game_date: date,
    available_completed_seasons: list[int],
    package: DevelopmentPackage = DevelopmentPackage.FULL_SEASON,
    manual_start_date: date | None = None,
    custom_end_date: date | None = None,
    has_prior_snapshot: bool = False,
    last_committed_date: date | None = None,
    committed_seasons: set[int] | None = None,
    match_stats_player_pct: float = 0.0,
    ongoing_stats_available: bool = True,
) -> PackageResolution:
    """Resolve any user-controlled period or development package without blocking on prior history."""
    avail = sorted(set(available_completed_seasons))
    committed = committed_seasons or set()
    req_end = custom_end_date if (package == DevelopmentPackage.CUSTOM_RANGE and custom_end_date) else game_date
    if req_end > game_date:
        req_end = game_date

    notice: str | None = None
    missing: list[str] = []
    assumptions: list[str] = []

    eff_pkg = package
    req_start: date | None = manual_start_date

    if mode == PeriodMode.AUTO_FROM_STATE_STORE:
        if last_committed_date is None:
            notice = "Önceki FMDE kaydı yok; varsayılan olarak Tam Sezon önerildi."
            eff_pkg = DevelopmentPackage.FULL_SEASON
        else:
            req_start = last_committed_date
            span_days = max(0, (game_date - last_committed_date).days)
            if span_days <= 40:
                eff_pkg = DevelopmentPackage.MONTH_1
            elif span_days <= 75:
                eff_pkg = DevelopmentPackage.MONTH_2
            elif span_days <= 115:
                eff_pkg = DevelopmentPackage.MONTH_3
            elif span_days <= 210:
                eff_pkg = DevelopmentPackage.MONTH_6
            elif span_days <= 420:
                eff_pkg = DevelopmentPackage.YEAR_1
            else:
                eff_pkg = DevelopmentPackage.CUSTOM_RANGE
            notice = f"Son FMDE işlemi: {last_committed_date.isoformat()} ({span_days} gün önce)."
    elif mode == PeriodMode.MANUAL_START_DATE:
        if manual_start_date is None:
            raise ValueError("MANUAL_START_DATE modu için başlangıç tarihi belirtilmelidir.")
        if manual_start_date > game_date:
            raise ValueError("Başlangıç tarihi mevcut oyun tarihinden ileri olamaz.")
        if last_committed_date is not None and last_committed_date != manual_start_date:
            notice = (
                f"Bilgi: Son işlem tarihi {last_committed_date.isoformat()}, "
                f"kullanıcı beyanı {manual_start_date.isoformat()}. Kullanıcı seçimi esas alındı."
            )
        eff_pkg = DevelopmentPackage.CUSTOM_RANGE
        req_start = manual_start_date

    target_seasons: list[int] = []
    uses_ongoing = False
    uses_match_stats = False
    reliability = ReliabilityClass.EXACT
    req_approval = False
    max_cap = 12
    period_fraction = 1.0

    if eff_pkg in SHORT_WINDOW_DAYS:
        days = SHORT_WINDOW_DAYS[eff_pkg]
        max_cap = PACKAGE_MAX_CAPS[eff_pkg]
        period_fraction = max_cap / 12.0
        if req_start is None:
            req_start = req_end - timedelta(days=days)
        uses_ongoing = ongoing_stats_available
        if not ongoing_stats_available and avail:
            target_seasons = [avail[-1]]
        if has_prior_snapshot:
            reliability = ReliabilityClass.EXACT
            assumptions.append("Önceki FMDE snapshot farkı üzerinden kesin dönemsel değerlendirme.")
        elif ongoing_stats_available or avail:
            reliability = ReliabilityClass.APPROXIMATE
            req_approval = False
            missing.append(
                f"Kesin tarih bazlı maç istatistiği dünya genelinde tam değil (PMS %{match_stats_player_pct:.1f}); "
                f"uygun sezonluk performans verisi dönem oranıyla (×{period_fraction:.2f}, ±{max_cap} PA) ağırlıklandırıldı."
            )
            assumptions.append(
                "Bu sonuç gerçek tarih bazlı alt-dönem istatistiği değil, dönem süresine göre ölçeklenmiş yaklaşık değerlendirmedir."
            )
        else:
            reliability = ReliabilityClass.INSUFFICIENT
            missing.append("Ne devam eden sezon ne de tamamlanmış sezon verisi bulunamadı.")

    elif eff_pkg in MULTI_SEASON_COUNTS:
        n_seasons = MULTI_SEASON_COUNTS[eff_pkg]
        if not avail:
            reliability = ReliabilityClass.INSUFFICIENT
            max_cap = PACKAGE_MAX_CAPS[eff_pkg]
            missing.append("Erişilebilir tamamlanmış sezon geçmişi bulunamadı.")
        else:
            target_seasons = avail[-n_seasons:]
            max_cap = len(target_seasons) * 12
            period_fraction = 1.0
            if req_start is None:
                req_start = date(target_seasons[0], 7, 1)
            if len(target_seasons) == 1:
                reliability = ReliabilityClass.EXACT
                if eff_pkg == DevelopmentPackage.YEAR_1:
                    assumptions.append("1 yıllık paket son tamamlanmış futbol sezonuna (±12 PA) eşlenir.")
            else:
                reliability = ReliabilityClass.APPROXIMATE
                req_approval = True
                missing.append("Geçmiş sezonlara ait gerçek CA/PA değerleri saklanmadığından yaklaşık retrospektif değerlendirme kullanılır.")
                assumptions.append(
                    f"{len(target_seasons)} tamamlanmış sezon ({target_seasons[0]}..{target_seasons[-1]}) kronolojik işlenir; "
                    f"her sezon bağımsız ±12 PA sınırına tabidir (toplam üst sınır ±{max_cap} PA)."
                )
                if len(target_seasons) < n_seasons:
                    missing.append(f"İstenen {n_seasons} sezon yerine kayıt geçmişinde {len(target_seasons)} tamamlanmış sezon mevcut.")

    elif eff_pkg == DevelopmentPackage.ALL_CAREER:
        if not avail:
            reliability = ReliabilityClass.INSUFFICIENT
            max_cap = 12
            missing.append("Kariyerde tamamlanmış sezon geçmişi bulunamadı.")
        else:
            target_seasons = list(avail)
            max_cap = len(target_seasons) * 12
            period_fraction = 1.0
            req_start = date(target_seasons[0], 7, 1)
            if len(target_seasons) == 1:
                reliability = ReliabilityClass.EXACT
            else:
                reliability = ReliabilityClass.APPROXIMATE
                req_approval = True
                missing.append("Çok sezonlu kariyer geçmişinde tarihsel CA/PA değerleri bulunmaz.")
                assumptions.append(
                    f"Erişilebilen tüm {len(target_seasons)} sezon ({target_seasons[0]}..{target_seasons[-1]}) kronolojik değerlendirilir (toplam ±{max_cap} PA)."
                )

    elif eff_pkg == DevelopmentPackage.CUSTOM_RANGE:
        if req_start is None:
            req_start = req_end - timedelta(days=365)
        if req_start > req_end:
            raise ValueError("Başlangıç tarihi bitiş tarihinden ileri olamaz.")
        span_days = max(1, (req_end - req_start).days)
        overlapping = [y for y in avail if date(y, 7, 1) <= req_end and date(y + 1, 6, 30) >= req_start]
        current_start = date(game_date.year - int(game_date.month < 7), 7, 1)
        if span_days < 240:
            months = max(1, min(11, int(round(span_days / 30.4375))))
            max_cap = months
            period_fraction = max_cap / 12.0
            uses_ongoing = ongoing_stats_available and req_end >= current_start
            if not uses_ongoing and overlapping:
                target_seasons = [overlapping[-1]]
            reliability = ReliabilityClass.EXACT if has_prior_snapshot else (
                ReliabilityClass.APPROXIMATE if (uses_ongoing or target_seasons) else ReliabilityClass.INSUFFICIENT
            )
            if reliability == ReliabilityClass.APPROXIMATE:
                missing.append(f"Özel kısa dönem ({span_days} gün ≈ {months} ay, ±{max_cap} PA) için ağırlıklandırılmış yaklaşık değerlendirme kullanılır.")
        else:
            target_seasons = overlapping
            max_cap = max(12, len(target_seasons) * 12)
            period_fraction = 1.0
            if not target_seasons:
                reliability = ReliabilityClass.INSUFFICIENT
                missing.append("Seçilen tarih aralığıyla örtüşen tamamlanmış sezon bulunamadı.")
            elif len(target_seasons) == 1:
                reliability = ReliabilityClass.EXACT
            else:
                reliability = ReliabilityClass.APPROXIMATE
                req_approval = True
                assumptions.append(f"{len(target_seasons)} tamamlanmış sezon kronolojik işlenir (±{max_cap} PA).")

    # Overlap status is purely informational in FMD-012 (§4: NEVER blocks user!)
    if not committed and last_committed_date is None:
        overlap_status = OverlapStatus.NO_HISTORY
        overlapping: tuple[int, ...] = ()
    else:
        ov = tuple(y for y in target_seasons if y in committed)
        overlapping = ov
        if target_seasons and len(ov) == len(target_seasons):
            overlap_status = OverlapStatus.FULL_OVERLAP
        elif ov:
            overlap_status = OverlapStatus.PARTIAL_OVERLAP
        else:
            overlap_status = OverlapStatus.UNPROCESSED

    # Only truly insufficient data blocks evaluation; previous runs NEVER block (§4)!
    blocked_by_default = reliability == ReliabilityClass.INSUFFICIENT

    eff_start = date(target_seasons[0], 7, 1) if target_seasons else req_start

    return PackageResolution(
        mode=mode,
        package=eff_pkg,
        label_tr=PACKAGE_LABELS_TR[eff_pkg],
        requested_start=req_start,
        requested_end=req_end,
        effective_start=eff_start,
        effective_end=req_end,
        target_completed_seasons=tuple(target_seasons),
        package_max_cap=max_cap,
        period_fraction=round(period_fraction, 4),
        uses_ongoing_season=uses_ongoing,
        uses_match_level_stats=uses_match_stats,
        reliability=reliability,
        requires_user_approval=req_approval,
        missing_data_notes=tuple(missing),
        assumptions=tuple(assumptions),
        overlap_status=overlap_status,
        overlapping_seasons=overlapping,
        state_store_notice=notice,
        blocked_by_default=blocked_by_default,
        conscious_reeval_eligible=True,
    )
