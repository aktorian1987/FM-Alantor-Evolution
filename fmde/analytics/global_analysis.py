"""FMAE-010.2 — Shared Read-Only Analytics Layer & Global Potential Analysis Engine.

Strictly read-only, UI-independent, zero extra memory scans, zero DB/persistence.
Designed to be shared by:
  1. Global Potential Analysis (FMAE-010)
  2. Player Discovery (future)
  3. Player Evolution Insights (future)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from fmde.models import PlayerRecord, PosGroup
from fmde.v2.models import V2PlayerEvaluation
from fmde.v2.service import V2PreviewBundle

PA_BUCKET_LABELS: tuple[str, ...] = (
    "1-99",
    "100-119",
    "120-139",
    "140-159",
    "160-179",
    "180-189",
    "190-199",
    "200",
)

ELITE_THRESHOLDS: tuple[int, ...] = (160, 170, 180, 190, 200)

AGE_GROUP_ORDER: tuple[str, ...] = (
    "<=17",
    "18-20",
    "21-23",
    "24-27",
    "28-31",
    "32+",
    "Unknown",
)

POS_GROUP_ORDER: tuple[str, ...] = ("GK", "DEF", "MID", "ATT", "Unknown")

UNKNOWN_KEY = "unknown"
UNKNOWN_LABEL = "Unknown"


@dataclass(frozen=True, slots=True)
class AnalyticsPlayerRow:
    """Unified immutable player row built once from `V2PreviewBundle` for all analytics views."""

    uid: int
    unique_id: int
    name: str
    age: int | None
    ca: int
    old_pa: int | None
    proposed_pa: int | None
    raw_delta_pa: float
    final_delta_pa: int
    status: str  # "evaluated_up", "evaluated_down", "evaluated_unchanged", "skipped"
    evaluation_path: str
    is_retired: bool
    pos_group: str  # Single primary group: "GK", "DEF", "MID", "ATT", "Unknown"
    natural_positions: tuple[str, ...]
    # Independent metadata fields (never conflate player nation, club country, and current league country)
    nation_uid: int | None
    nation_name: str | None
    club_uid: int | None
    club_name: str | None
    club_reputation: int | None
    club_nation_uid: int | None
    club_nation_name: str | None
    current_comp_uid: int | None
    current_comp_name: str | None
    current_comp_nation_uid: int | None
    current_comp_nation_name: str | None
    # Performance & playing-time transparency (for Discovery & Evolution Insights)
    league_apps: int
    league_minutes: int
    total_apps: int
    total_minutes: int
    league_rating: float | None
    expected_rating: float | None
    diff: float | None
    playing_time_reliability: float | None
    raw_pro_delta: int
    pro_delta: int


@dataclass(frozen=True, slots=True)
class GroupStats:
    """Aggregated CA/PA and effective PA-change metrics for one dimension group."""

    key: str | int
    label: str
    player_count: int
    valid_capa_count: int
    mean_ca: float | None
    mean_old_pa: float | None
    mean_proposed_pa: float | None
    up_count: int
    down_count: int
    unchanged_count: int
    total_gained: int
    total_lost: int
    net_pa: int
    mean_delta_pa: float
    country_key: str | int | None = None
    country_label: str | None = None


@dataclass(frozen=True, slots=True)
class GlobalAnalysisSummary:
    """Complete global world CA/PA analysis reflecting effective writer-eligible changes & exclusions."""

    # Scope counts
    total_readable: int
    valid_capa_count: int
    evaluated_count: int
    skipped_count: int
    proposed_change_count: int
    excluded_count: int
    included_change_count: int

    # Global averages & effective PA changes
    mean_ca: float | None
    mean_old_pa: float | None
    mean_proposed_pa: float | None
    up_count: int
    down_count: int
    unchanged_count: int
    total_gained: int
    total_lost: int
    net_pa: int
    mean_delta_pa: float

    # Distributions (exact PA_BUCKET_LABELS order)
    current_pa_distribution: dict[str, int]
    proposed_pa_distribution: dict[str, int]

    # Elite thresholds ("160+", "170+", "180+", "190+", "200")
    current_elite_counts: dict[str, int]
    proposed_elite_counts: dict[str, int]

    # Dimension breakdowns
    by_age_group: tuple[GroupStats, ...]
    by_position: tuple[GroupStats, ...]
    by_nationality: tuple[GroupStats, ...]
    by_club_country: tuple[GroupStats, ...]
    by_current_league: tuple[GroupStats, ...]
    by_club: tuple[GroupStats, ...]


def is_writer_eligible(row: AnalyticsPlayerRow) -> bool:
    """Exact PA writer eligibility check matching `LiveFM27PAWriter.apply_pa_updates` invariants."""
    if row.is_retired or row.ca <= 0:
        return False
    if row.old_pa is None or row.proposed_pa is None:
        return False
    if not (1 <= row.old_pa <= 200 and 1 <= row.proposed_pa <= 200):
        return False
    if row.proposed_pa < row.ca:
        return False
    return (row.proposed_pa - row.old_pa) != 0 and row.final_delta_pa != 0


def _age_group_label(age: int | None) -> str:
    if age is None or age < 0:
        return "Unknown"
    if age <= 17:
        return "<=17"
    if age <= 20:
        return "18-20"
    if age <= 23:
        return "21-23"
    if age <= 27:
        return "24-27"
    if age <= 31:
        return "28-31"
    return "32+"


def _pa_bucket_index(pa: int) -> int:
    if pa < 100:
        return 0
    if pa < 120:
        return 1
    if pa < 140:
        return 2
    if pa < 160:
        return 3
    if pa < 180:
        return 4
    if pa < 190:
        return 5
    if pa < 200:
        return 6
    return 7


def _normalize_pos_group(pg: PosGroup | str | None) -> str:
    val = pg.value if isinstance(pg, PosGroup) else (str(pg) if pg else "Unknown")
    return val if val in ("GK", "DEF", "MID", "ATT") else "Unknown"


def build_analytics_rows(bundle: V2PreviewBundle) -> list[AnalyticsPlayerRow]:
    """Build unified `AnalyticsPlayerRow` list once from `V2PreviewBundle` (zero extra memory reads)."""
    by_uid: dict[int, PlayerRecord] = bundle.loaded.players_by_uid
    evals: list[V2PlayerEvaluation] = bundle.package_result.evaluations
    rows: list[AnalyticsPlayerRow] = []
    for ev in evals:
        p = by_uid.get(ev.uid)
        rows.append(
            AnalyticsPlayerRow(
                uid=ev.uid,
                unique_id=ev.unique_id or ev.uid,
                name=ev.name,
                age=ev.age if ev.age is not None else (p.age if p else None),
                ca=ev.ca,
                old_pa=ev.old_pa,
                proposed_pa=ev.new_pa,
                raw_delta_pa=float(ev.raw_total_delta),
                final_delta_pa=int(ev.final_delta_pa),
                status=ev.status,
                evaluation_path=ev.evaluation_path,
                is_retired=p.is_retired if p is not None else False,
                pos_group=_normalize_pos_group(ev.pos_group),
                natural_positions=p.natural_positions if p is not None else (),
                nation_uid=p.nation_uid if p is not None else None,
                nation_name=p.nation_name if p is not None else None,
                club_uid=p.club_uid if p is not None else None,
                club_name=ev.club_name or (p.club_name if p is not None else None),
                club_reputation=p.club_reputation if p is not None else None,
                club_nation_uid=p.club_nation_uid if p is not None else None,
                club_nation_name=p.club_nation_name if p is not None else None,
                current_comp_uid=p.current_comp_uid if p is not None else None,
                current_comp_name=p.current_comp_name if p is not None else None,
                current_comp_nation_uid=p.current_comp_nation_uid if p is not None else None,
                current_comp_nation_name=p.current_comp_nation_name if p is not None else None,
                league_apps=ev.league_apps,
                league_minutes=ev.league_minutes,
                total_apps=ev.total_apps,
                total_minutes=ev.total_minutes,
                league_rating=ev.league_rating,
                expected_rating=ev.expected_rating,
                diff=ev.diff,
                playing_time_reliability=ev.playing_time_reliability,
                raw_pro_delta=ev.raw_pro_delta,
                pro_delta=ev.pro_delta,
            )
        )
    return rows


def _finalize_group(
    key: str | int,
    label: str,
    acc: list[int],
    *,
    country_key: str | int | None = None,
    country_label: str | None = None,
) -> GroupStats:
    # Compact 8-slot layout: [cnt, valid_capa, sum_ca, sum_old_pa, up, dn, gained, lost]
    # Exact algebraic identities: unchanged = valid_capa - up - dn; sum_prop_pa = sum_old_pa + gained - lost
    cnt, v_cnt, s_ca, s_old, up, dn, gained, lost = acc
    net = gained - lost
    s_prop = s_old + net
    return GroupStats(
        key=key,
        label=label,
        player_count=cnt,
        valid_capa_count=v_cnt,
        mean_ca=round(s_ca / v_cnt, 2) if v_cnt > 0 else None,
        mean_old_pa=round(s_old / v_cnt, 2) if v_cnt > 0 else None,
        mean_proposed_pa=round(s_prop / v_cnt, 2) if v_cnt > 0 else None,
        up_count=up,
        down_count=dn,
        unchanged_count=v_cnt - up - dn,
        total_gained=gained,
        total_lost=lost,
        net_pa=net,
        mean_delta_pa=round(net / v_cnt, 3) if v_cnt > 0 else 0.0,
        country_key=country_key,
        country_label=country_label,
    )


def compute_global_analysis(
    rows: Iterable[AnalyticsPlayerRow],
    excluded_uids: set[int] | frozenset[int] | None = None,
) -> GlobalAnalysisSummary:
    """Single-pass O(N) global world CA/PA analysis optimized for 150,000+ players."""
    excl = excluded_uids or frozenset()
    has_excl = bool(excl)

    total_readable = 0
    valid_capa = 0
    evaluated_cnt = 0
    skipped_cnt = 0
    proposed_chg_cnt = 0
    excluded_cnt = 0
    included_chg_cnt = 0

    sum_ca = 0
    sum_old_pa = 0
    up_cnt = 0
    dn_cnt = 0
    tot_gained = 0
    tot_lost = 0

    cur_dist = [0] * 8
    prop_dist = [0] * 8
    cur_elite = [0] * 5  # 160+, 170+, 180+, 190+, 200
    prop_elite = [0] * 5

    # Compact 8-slot layout: [cnt, valid_capa, sum_ca, sum_old_pa, up, dn, gained, lost]
    age_acc: list[list[int]] = [[0] * 8 for _ in range(7)]  # <=17, 18-20, 21-23, 24-27, 28-31, 32+, Unknown
    pos_map = {"GK": 0, "DEF": 1, "MID": 2, "ATT": 3}
    pos_acc: list[list[int]] = [[0] * 8 for _ in range(5)]  # GK, DEF, MID, ATT, Unknown
    pos_get = pos_map.get

    nat_acc: dict[str | int, list[int]] = {}
    nat_lbl: dict[str | int, str] = {}
    nat_get = nat_acc.get

    cc_acc: dict[str | int, list[int]] = {}
    cc_lbl: dict[str | int, str] = {}
    cc_get = cc_acc.get

    lg_acc: dict[str | int, list[int]] = {}
    lg_lbl: dict[str | int, str] = {}
    lg_ctry: dict[str | int, tuple[str | int, str]] = {}
    lg_get = lg_acc.get

    cl_acc: dict[str | int, list[int]] = {}
    cl_lbl: dict[str | int, str] = {}
    cl_ctry: dict[str | int, tuple[str | int, str]] = {}
    cl_get = cl_acc.get

    for r in rows:
        total_readable += 1
        if r.status != "skipped":
            evaluated_cnt += 1
        else:
            skipped_cnt += 1

        ca = r.ca
        old_pa = r.old_pa
        eff_delta = 0

        if ca > 0 and old_pa is not None and 1 <= old_pa <= 200:
            valid_capa += 1
            prop_raw = r.proposed_pa
            if (
                not r.is_retired
                and prop_raw is not None
                and 1 <= prop_raw <= 200
                and prop_raw >= ca
                and prop_raw != old_pa
                and r.final_delta_pa != 0
            ):
                proposed_chg_cnt += 1
                if has_excl and r.uid in excl:
                    excluded_cnt += 1
                    eff_pa = old_pa
                else:
                    included_chg_cnt += 1
                    eff_delta = prop_raw - old_pa
                    eff_pa = prop_raw
            else:
                if has_excl and r.uid in excl:
                    excluded_cnt += 1
                eff_pa = old_pa

            sum_ca += ca
            sum_old_pa += old_pa
            if eff_delta > 0:
                up_cnt += 1
                tot_gained += eff_delta
            elif eff_delta < 0:
                dn_cnt += 1
                tot_lost -= eff_delta

            # Inline PA bucket (current)
            if old_pa < 140:
                b_cur = 0 if old_pa < 100 else (1 if old_pa < 120 else 2)
            elif old_pa < 180:
                b_cur = 3 if old_pa < 160 else 4
            else:
                b_cur = 5 if old_pa < 190 else (6 if old_pa < 200 else 7)
            cur_dist[b_cur] += 1

            if eff_pa == old_pa:
                prop_dist[b_cur] += 1
            else:
                if eff_pa < 140:
                    b_prop = 0 if eff_pa < 100 else (1 if eff_pa < 120 else 2)
                elif eff_pa < 180:
                    b_prop = 3 if eff_pa < 160 else 4
                else:
                    b_prop = 5 if eff_pa < 190 else (6 if eff_pa < 200 else 7)
                prop_dist[b_prop] += 1

            if old_pa >= 160:
                cur_elite[0] += 1
                if old_pa >= 170:
                    cur_elite[1] += 1
                    if old_pa >= 180:
                        cur_elite[2] += 1
                        if old_pa >= 190:
                            cur_elite[3] += 1
                            if old_pa == 200:
                                cur_elite[4] += 1
            if eff_pa >= 160:
                prop_elite[0] += 1
                if eff_pa >= 170:
                    prop_elite[1] += 1
                    if eff_pa >= 180:
                        prop_elite[2] += 1
                        if eff_pa >= 190:
                            prop_elite[3] += 1
                            if eff_pa == 200:
                                prop_elite[4] += 1
            is_valid = True
        else:
            if has_excl and r.uid in excl:
                excluded_cnt += 1
            is_valid = False

        # 1. Age group (inline index)
        age = r.age
        if age is None or age < 0:
            a = age_acc[6]
        elif age <= 23:
            a = age_acc[0] if age <= 17 else (age_acc[1] if age <= 20 else age_acc[2])
        else:
            a = age_acc[3] if age <= 27 else (age_acc[4] if age <= 31 else age_acc[5])

        # 2. Position group
        p_a = pos_acc[pos_get(r.pos_group, 4)]

        # 3. Player Nationality (UID-keyed)
        nk: str | int = r.nation_uid if r.nation_uid is not None else (r.nation_name or UNKNOWN_KEY)
        na = nat_get(nk)
        if na is None:
            na = [0] * 8
            nat_acc[nk] = na
            nat_lbl[nk] = r.nation_name or (f"Nation #{r.nation_uid}" if r.nation_uid is not None else UNKNOWN_LABEL)

        # 4. Club Country (UID-keyed)
        cck: str | int = r.club_nation_uid if r.club_nation_uid is not None else (r.club_nation_name or UNKNOWN_KEY)
        cca = cc_get(cck)
        if cca is None:
            cca = [0] * 8
            cc_acc[cck] = cca
            cc_lbl[cck] = r.club_nation_name or (f"Nation #{r.club_nation_uid}" if r.club_nation_uid is not None else UNKNOWN_LABEL)

        # 5. Current League (UID-keyed)
        lgk: str | int = r.current_comp_uid if r.current_comp_uid is not None else (r.current_comp_name or UNKNOWN_KEY)
        lga = lg_get(lgk)
        if lga is None:
            lga = [0] * 8
            lg_acc[lgk] = lga
            if r.current_comp_name and r.current_comp_nation_name:
                lg_lbl[lgk] = f"{r.current_comp_name} ({r.current_comp_nation_name})"
            elif r.current_comp_name:
                lg_lbl[lgk] = r.current_comp_name
            elif r.current_comp_uid is not None:
                lg_lbl[lgk] = f"League #{r.current_comp_uid}"
            else:
                lg_lbl[lgk] = UNKNOWN_LABEL
            l_ck: str | int = r.current_comp_nation_uid if r.current_comp_nation_uid is not None else (r.current_comp_nation_name or UNKNOWN_KEY)
            l_cl = r.current_comp_nation_name or (f"Nation #{r.current_comp_nation_uid}" if r.current_comp_nation_uid is not None else UNKNOWN_LABEL)
            lg_ctry[lgk] = (l_ck, l_cl)

        # 6. Club (UID-keyed)
        clk: str | int = r.club_uid if r.club_uid is not None else (r.club_name or UNKNOWN_KEY)
        cla = cl_get(clk)
        if cla is None:
            cla = [0] * 8
            cl_acc[clk] = cla
            if r.club_name and r.club_nation_name:
                cl_lbl[clk] = f"{r.club_name} ({r.club_nation_name})"
            elif r.club_name:
                cl_lbl[clk] = r.club_name
            elif r.club_uid is not None:
                cl_lbl[clk] = f"Club #{r.club_uid}"
            else:
                cl_lbl[clk] = UNKNOWN_LABEL
            c_ck: str | int = r.club_nation_uid if r.club_nation_uid is not None else (r.club_nation_name or UNKNOWN_KEY)
            c_cl = r.club_nation_name or (f"Nation #{r.club_nation_uid}" if r.club_nation_uid is not None else UNKNOWN_LABEL)
            cl_ctry[clk] = (c_ck, c_cl)

        if is_valid:
            assert old_pa is not None
            a[0] += 1; a[1] += 1; a[2] += ca; a[3] += old_pa
            p_a[0] += 1; p_a[1] += 1; p_a[2] += ca; p_a[3] += old_pa
            na[0] += 1; na[1] += 1; na[2] += ca; na[3] += old_pa
            cca[0] += 1; cca[1] += 1; cca[2] += ca; cca[3] += old_pa
            lga[0] += 1; lga[1] += 1; lga[2] += ca; lga[3] += old_pa
            cla[0] += 1; cla[1] += 1; cla[2] += ca; cla[3] += old_pa
            if eff_delta > 0:
                a[4] += 1; a[6] += eff_delta
                p_a[4] += 1; p_a[6] += eff_delta
                na[4] += 1; na[6] += eff_delta
                cca[4] += 1; cca[6] += eff_delta
                lga[4] += 1; lga[6] += eff_delta
                cla[4] += 1; cla[6] += eff_delta
            elif eff_delta < 0:
                d_abs = -eff_delta
                a[5] += 1; a[7] += d_abs
                p_a[5] += 1; p_a[7] += d_abs
                na[5] += 1; na[7] += d_abs
                cca[5] += 1; cca[7] += d_abs
                lga[5] += 1; lga[7] += d_abs
                cla[5] += 1; cla[7] += d_abs
        else:
            a[0] += 1; p_a[0] += 1; na[0] += 1; cca[0] += 1; lga[0] += 1; cla[0] += 1

    net_pa = tot_gained - tot_lost
    sum_prop_pa = sum_old_pa + net_pa
    unch_cnt = valid_capa - up_cnt - dn_cnt
    elite_keys = ("160+", "170+", "180+", "190+", "200")

    def _sorted_groups(
        acc_map: dict[str | int, list[int]],
        lbl_map: dict[str | int, str],
        ctry_map: dict[str | int, tuple[str | int, str]] | None = None,
    ) -> tuple[GroupStats, ...]:
        if ctry_map is None:
            items = [_finalize_group(k, lbl_map[k], v) for k, v in acc_map.items()]
        else:
            items = [
                _finalize_group(k, lbl_map[k], v, country_key=ctry_map[k][0], country_label=ctry_map[k][1])
                for k, v in acc_map.items()
            ]
        items.sort(key=lambda g: (g.key == UNKNOWN_KEY, -g.player_count, g.label))
        return tuple(items)

    return GlobalAnalysisSummary(
        total_readable=total_readable,
        valid_capa_count=valid_capa,
        evaluated_count=evaluated_cnt,
        skipped_count=skipped_cnt,
        proposed_change_count=proposed_chg_cnt,
        excluded_count=excluded_cnt,
        included_change_count=included_chg_cnt,
        mean_ca=round(sum_ca / valid_capa, 2) if valid_capa > 0 else None,
        mean_old_pa=round(sum_old_pa / valid_capa, 2) if valid_capa > 0 else None,
        mean_proposed_pa=round(sum_prop_pa / valid_capa, 2) if valid_capa > 0 else None,
        up_count=up_cnt,
        down_count=dn_cnt,
        unchanged_count=unch_cnt,
        total_gained=tot_gained,
        total_lost=tot_lost,
        net_pa=net_pa,
        mean_delta_pa=round(net_pa / valid_capa, 3) if valid_capa > 0 else 0.0,
        current_pa_distribution={lbl: cur_dist[i] for i, lbl in enumerate(PA_BUCKET_LABELS)},
        proposed_pa_distribution={lbl: prop_dist[i] for i, lbl in enumerate(PA_BUCKET_LABELS)},
        current_elite_counts={elite_keys[i]: cur_elite[i] for i in range(5)},
        proposed_elite_counts={elite_keys[i]: prop_elite[i] for i in range(5)},
        by_age_group=tuple(_finalize_group(AGE_GROUP_ORDER[i], AGE_GROUP_ORDER[i], age_acc[i]) for i in range(7) if age_acc[i][0] > 0),
        by_position=tuple(_finalize_group(POS_GROUP_ORDER[i], POS_GROUP_ORDER[i], pos_acc[i]) for i in range(5) if pos_acc[i][0] > 0),
        by_nationality=_sorted_groups(nat_acc, nat_lbl),
        by_club_country=_sorted_groups(cc_acc, cc_lbl),
        by_current_league=_sorted_groups(lg_acc, lg_lbl, lg_ctry),
        by_club=_sorted_groups(cl_acc, cl_lbl, cl_ctry),
    )
