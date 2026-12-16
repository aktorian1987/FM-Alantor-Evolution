"""Turkish CSV and JSON Change Reporting for FM Dynamic Evolution (FMDE)."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable

from fmde.models import PlayerPAEvaluation

TURKISH_STATUS_LABELS = {
    "evaluated_up": "PA Artışı",
    "evaluated_down": "PA Azalışı",
    "evaluated_unchanged": "Değişmedi",
    "skipped": "Değerlendirme Dışı",
}

TURKISH_CSV_COLUMNS = [
    "oyuncu_adi",
    "oyuncu_uid",
    "oyuncu_unique_id",
    "yas",
    "kulup",
    "lig",
    "lig_tipi",
    "degerlendirilen_sezon",
    "mac_sayisi",
    "oynanan_dakika",
    "ortalama_puan",
    "mevcut_ca",
    "onceki_pa",
    "yeni_pa",
    "pa_degisimi",
    "beklenen_performans",
    "gerceklesen_performans",
    "roll_season_durumu",
    "durum",
    "gerekce",
]


def _format_roll_status(uid: int, roll_state: dict[int, tuple[int, int, int]] | None) -> str:
    if not roll_state or uid not in roll_state:
        return "Takip Yok (0 kötü sezon)"
    _, bad_cnt, _ = roll_state[uid]
    if bad_cnt == 0:
        return "Normal (0 ardışık kötü sezon)"
    if bad_cnt == 1:
        return "Uyarı (1 kötü sezon)"
    return f"PA Düşüşü Tetiklendi ({bad_cnt} ardışık kötü sezon)"


def build_turkish_rows(
    evaluations: Iterable[PlayerPAEvaluation],
    *,
    roll_state: dict[int, tuple[int, int, int]] | None = None,
    only_changed: bool = False,
) -> list[dict]:
    rows: list[dict] = []
    for ev in evaluations:
        if only_changed and ev.delta_pa == 0:
            continue
        lig_label = f"Müsabaka #{ev.competition_ref}" if ev.competition_ref is not None else "-"
        lig_tipi = "Aktif Lig" if ev.is_active_league else ("Pasif Lig" if ev.competition_ref is not None else "-")
        rows.append(
            {
                "oyuncu_adi": ev.name,
                "oyuncu_uid": ev.uid,
                "oyuncu_unique_id": ev.unique_id if ev.unique_id is not None else "",
                "yas": ev.age if ev.age is not None else "",
                "kulup": ev.club_name or "-",
                "lig": lig_label,
                "lig_tipi": lig_tipi,
                "degerlendirilen_sezon": ev.season_year if ev.season_year is not None else "",
                "mac_sayisi": ev.league_apps,
                "oynanan_dakika": ev.league_minutes,
                "ortalama_puan": f"{ev.league_rating:.2f}" if ev.league_rating is not None else "",
                "mevcut_ca": ev.ca,
                "onceki_pa": ev.old_pa if ev.old_pa is not None else "",
                "yeni_pa": ev.new_pa if ev.new_pa is not None else "",
                "pa_degisimi": ev.delta_pa,
                "beklenen_performans": f"{ev.expected_rating:.3f}" if ev.expected_rating is not None else "",
                "gerceklesen_performans": f"{ev.league_rating:.3f}" if ev.league_rating is not None else "",
                "roll_season_durumu": _format_roll_status(ev.uid, roll_state),
                "durum": TURKISH_STATUS_LABELS.get(ev.status, ev.status),
                "gerekce": ev.reason,
            }
        )
    return rows


def export_turkish_csv(
    path: str | Path,
    evaluations: Iterable[PlayerPAEvaluation],
    *,
    roll_state: dict[int, tuple[int, int, int]] | None = None,
    only_changed: bool = False,
) -> int:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = build_turkish_rows(evaluations, roll_state=roll_state, only_changed=only_changed)
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=TURKISH_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def export_turkish_json(
    path: str | Path,
    metadata: dict,
    evaluations: Iterable[PlayerPAEvaluation],
    *,
    roll_state: dict[int, tuple[int, int, int]] | None = None,
    only_changed: bool = False,
) -> int:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = build_turkish_rows(evaluations, roll_state=roll_state, only_changed=only_changed)
    payload = {"ozet": metadata, "oyuncular": rows}
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(rows)
