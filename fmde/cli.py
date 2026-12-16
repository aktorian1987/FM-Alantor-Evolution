"""FM Dynamic Evolution (FMDE) — Permanent PA-Only CLI (FMD-004/005).

Note: CA and player attribute editing are intentionally NOT exposed in any user-facing command.

Usage:
    python -m fmde.cli inspect <save.fm>
    python -m fmde.cli players <save.fm> [--limit 20] [--search TEXT] [--club TEXT]
    python -m fmde.cli dry-run <save.fm> [--state-db db.sqlite] [--career-id ID] [--csv out.csv] [--json out.json]
    python -m fmde.cli apply-pa <save.fm> --output <out.fm> [--state-db db.sqlite] [--career-id ID] [--yes]
    python -m fmde.cli edit-pa <save.fm> --output <out.fm> --uid <UID> --pa <PA>
    python -m fmde.cli careers --state-db db.sqlite
    python -m fmde.cli history --state-db db.sqlite [--career-id ID]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from fmde.career import detect_career_and_fixtures
from fmde.models import PAEdit
from fmde.reporting import export_turkish_csv, export_turkish_json
from fmde.save_reader import SaveReader
from fmde.save_writer import write_pa_edits
from fmde.service import SeasonalEvolutionService
from fmde.state_store import ALGORITHM_VERSION, SeasonStateStore


def cmd_inspect(args: argparse.Namespace) -> int:
    reader = SaveReader(args.save)
    meta = reader.read_metadata()
    career, _ = detect_career_and_fixtures(args.save, read_fixtures=False)
    print(
        json.dumps(
            {
                "dosya": str(meta.path),
                "boyut_bayt": meta.file_size,
                "oyun": meta.game,
                "build": meta.build,
                "veritabani_surumu": meta.db_version,
                "oyun_ici_tarih": str(meta.game_date),
                "bolum_sayisi": meta.section_count,
                "kariyer_id": career.career_id,
                "kariyer_kaynagi": career.source,
                "menajer": career.manager_name,
                "yonetilen_kulup": career.managed_club_name,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def cmd_players(args: argparse.Namespace) -> int:
    reader = SaveReader(args.save)
    loaded = reader.load_all(include_history=False, include_current_stats=False, include_league_tables=False)
    search_q = (args.search or "").casefold()
    club_q = (args.club or "").casefold()
    filtered = [
        p
        for p in loaded.players
        if (not search_q or search_q in p.name.casefold())
        and (not club_q or club_q in (p.club_name or "").casefold())
    ]
    filtered.sort(key=lambda p: (p.pa or 0, p.ca), reverse=True)
    shown = filtered[: args.limit]
    print(f"Eşleşen {len(filtered)} oyuncu (ilk {len(shown)}):")
    print(f"{'UID':>10} {'UniqueID':>12} {'Oyuncu':<26} {'Yaş':>3} {'Kulüp':<24} {'Mevki':<6} {'CA':>3} {'PA':>4}")
    print("-" * 96)
    for p in shown:
        print(
            f"{p.uid:>10} {str(p.unique_id or '-'):>12} {p.name[:26]:<26} "
            f"{str(p.age if p.age is not None else '-'):>3} {(p.club_name or '-')[:24]:<24} "
            f"{p.pos_group.value:<6} {p.ca:>3} {str(p.pa if p.pa is not None else p.pa_range_code):>4}"
        )
    return 0


def _preview_summary_dict(preview) -> dict:
    evals = preview.all_evaluations
    up = [e for e in evals if e.delta_pa > 0]
    down = [e for e in evals if e.delta_pa < 0]
    unchanged = [e for e in evals if e.status == "evaluated_unchanged"]
    skipped = [e for e in evals if e.status == "skipped"]
    return {
        "algoritma_surumu": ALGORITHM_VERSION,
        "oyun_ici_tarih": str(preview.metadata.game_date),
        "build": preview.metadata.build,
        "kariyer_id": preview.career.career_id,
        "dal_id": preview.branch.branch_id,
        "dal_durumu": preview.branch.lineage_mode,
        "dal_notu": preview.branch.notes,
        "etki_profili": preview.impact_profile,
        "split_year_sezon": preview.normalization.split_year_completed,
        "takvim_yili_sezon": preview.normalization.calendar_year_completed,
        "belirsiz_dislanan_ligler": len(preview.normalization.ambiguous_competitions),
        "toplam_oyuncu": len(evals),
        "degerlendirilen": len(up) + len(down) + len(unchanged),
        "pa_artisi": len(up),
        "pa_azalisi": len(down),
        "pa_degismeyen": len(unchanged),
        "atlanan": len(skipped),
        "uygulanabilir_yeni_degisiklik": len(preview.applicable_changes),
        "tekrar_sezon_atlanan": preview.skipped_duplicate_season_count,
    }


def cmd_dry_run(args: argparse.Namespace) -> int:
    svc = SeasonalEvolutionService(args.state_db)
    preview = svc.preview_season(
        args.save,
        impact=args.impact,
        explicit_career_id=args.career_id,
        explicit_branch_id=args.branch_id,
    )
    summary = _preview_summary_dict(preview)

    if args.csv:
        export_turkish_csv(
            args.csv,
            preview.all_evaluations,
            roll_state=preview.next_roll_state,
            only_changed=args.only_changed,
        )
    if args.json:
        export_turkish_json(
            args.json,
            summary,
            preview.all_evaluations,
            roll_state=preview.next_roll_state,
            only_changed=args.only_changed,
        )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_apply_pa(args: argparse.Namespace) -> int:
    svc = SeasonalEvolutionService(args.state_db)
    preview = svc.preview_season(
        args.save,
        impact=args.impact,
        explicit_career_id=args.career_id,
        explicit_branch_id=args.branch_id,
    )
    summary = _preview_summary_dict(preview)
    if not args.yes:
        print(json.dumps({"onizleme": summary, "durum": "ONAY_BEKLENIYOR (--yes ile uygulayın)"}, indent=2, ensure_ascii=False))
        return 0

    res = svc.apply_season(preview, args.output)
    if args.csv:
        export_turkish_csv(
            args.csv, preview.applicable_changes, roll_state=preview.next_roll_state, only_changed=True
        )
    if args.json:
        export_turkish_json(
            args.json, summary, preview.applicable_changes, roll_state=preview.next_roll_state, only_changed=True
        )
    print(
        json.dumps(
            {
                "durum": "BASARILI",
                "tx_id": res.tx_id,
                "kariyer_id": res.career.career_id,
                "dal_id": res.branch.branch_id,
                "cikti_dosyasi": str(res.rewrite_report.output_path),
                "cikti_sha256": res.output_sha256,
                "uygulanan_pa_degisikligi": res.committed_changes_count,
                "tekrar_sezon_atlanan": res.skipped_duplicate_season_count,
                "ca_degismedi_dogrulandi": res.rewrite_report.ca_unchanged_verified,
                "nitelikler_degismedi_dogrulandi": res.rewrite_report.attributes_unchanged_verified,
                "sure_saniye": res.rewrite_report.elapsed_seconds,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def cmd_edit_pa(args: argparse.Namespace) -> int:
    edit = PAEdit(uid=args.uid, new_pa=args.pa, expected_unique_id=args.unique_id, reason="manuel_cli_pa_duzenleme")
    rep = write_pa_edits(args.save, args.output, [edit])
    print(
        json.dumps(
            {
                "durum": "BASARILI",
                "cikti_dosyasi": str(rep.output_path),
                "duzenlenen_oyuncu": rep.edited_count,
                "degisen_bayt": rep.changed_bytes_count,
                "ca_degismedi_dogrulandi": rep.ca_unchanged_verified,
                "nitelikler_degismedi_dogrulandi": rep.attributes_unchanged_verified,
                "sure_saniye": rep.elapsed_seconds,
                "dogrulanan": rep.verified_players,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def cmd_careers(args: argparse.Namespace) -> int:
    store = SeasonStateStore(args.state_db)
    print(json.dumps(store.list_careers(), indent=2, ensure_ascii=False))
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    store = SeasonStateStore(args.state_db)
    print(json.dumps(store.list_transactions(career_id=args.career_id, limit=args.limit), indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fmde", description="FM Dynamic Evolution — PA-Only CLI (FMD-004/005)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Kayıt dosyası ve kariyer bilgilerini incele")
    p_ins.add_argument("save")
    p_ins.set_defaults(func=cmd_inspect)

    p_pl = sub.add_parser("players", help="Oyuncuları salt-okunur listele")
    p_pl.add_argument("save")
    p_pl.add_argument("--limit", type=int, default=20)
    p_pl.add_argument("--search", default="")
    p_pl.add_argument("--club", default="")
    p_pl.set_defaults(func=cmd_players)

    p_dry = sub.add_parser("dry-run", help="Durum değiştirmeden sezonluk PA önizlemesi ve Türkçe rapor")
    p_dry.add_argument("save")
    p_dry.add_argument("--impact", default="standard", choices=("standard", "stronger"))
    p_dry.add_argument("--state-db", default=None)
    p_dry.add_argument("--career-id", default=None)
    p_dry.add_argument("--branch-id", default=None)
    p_dry.add_argument("--csv", default=None)
    p_dry.add_argument("--json", default=None)
    p_dry.add_argument("--only-changed", action="store_true")
    p_dry.set_defaults(func=cmd_dry_run)

    p_ap = sub.add_parser("apply-pa", help="Sezonluk PA güncellemesini yeni .fm dosyasına uygula")
    p_ap.add_argument("save")
    p_ap.add_argument("--output", required=True)
    p_ap.add_argument("--impact", default="standard", choices=("standard", "stronger"))
    p_ap.add_argument("--state-db", default=None)
    p_ap.add_argument("--career-id", default=None)
    p_ap.add_argument("--branch-id", default=None)
    p_ap.add_argument("--csv", default=None)
    p_ap.add_argument("--json", default=None)
    p_ap.add_argument("--yes", action="store_true", help="Önizleme onayı (olmadan yazmaz)")
    p_ap.set_defaults(func=cmd_apply_pa)

    p_ed = sub.add_parser("edit-pa", help="Tek oyuncunun PA değerini yeni .fm kopyasına yaz")
    p_ed.add_argument("save")
    p_ed.add_argument("--output", required=True)
    p_ed.add_argument("--uid", type=int, required=True)
    p_ed.add_argument("--unique-id", type=int, default=None)
    p_ed.add_argument("--pa", type=int, required=True)
    p_ed.set_defaults(func=cmd_edit_pa)

    p_car = sub.add_parser("careers", help="Kayıtlı kariyerleri listele")
    p_car.add_argument("--state-db", required=True)
    p_car.set_defaults(func=cmd_careers)

    p_hist = sub.add_parser("history", help="İşlem geçmişini listele")
    p_hist.add_argument("--state-db", required=True)
    p_hist.add_argument("--career-id", default=None)
    p_hist.add_argument("--limit", type=int, default=20)
    p_hist.set_defaults(func=cmd_history)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
