"""Strictly Read-Only CLI Prototype for FMDE Live (FMD-007).

Usage:
  python -m fmde.live_cli status
  python -m fmde.live_cli players --limit 20
  python -m fmde.live_cli dry-run --save <companion.fm> [--json out.json] [--csv out.csv]
  python -m fmde.live_cli compare --save <companion.fm>

Never writes to the running FM27 process or any original `.fm` save file.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict
from pathlib import Path

from fmde.data_provider import OfflineSaveDataProvider
from fmde.fmdy_pa import FMDYSettings, evaluate_all_players
from fmde.live_memory import LiveConnectionError
from fmde.live_provider import LiveGameDataProvider, compare_live_vs_offline
from fmde.normalizer import normalize_completed_seasons
from fmde.reporting import export_turkish_csv, export_turkish_json


def _cmd_status(args: argparse.Namespace) -> int:
    prov = LiveGameDataProvider()
    try:
        st = prov.probe_status()
        payload = {
            "status_code": st.status_code,
            "message": st.message,
            "pid": st.pid,
            "process_name": st.process_name,
            "profile": st.profile.name if st.profile else None,
            "storefront": st.profile.storefront if st.profile else None,
            "link_timestamp": f"0x{st.link_timestamp:08X}" if st.link_timestamp is not None else None,
            "size_of_image": f"0x{st.size_of_image:08X}" if st.size_of_image is not None else None,
            "game_date": st.game_date.isoformat() if st.game_date else None,
            "game_ui_loads": st.game_ui_loads,
            "player_count": st.player_count,
            "read_only_enforced": True,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0 if st.status_code == "HAZIR" else 2
    finally:
        prov.reader.close()


def _cmd_players(args: argparse.Namespace) -> int:
    prov = LiveGameDataProvider()
    try:
        st = prov.probe_status()
        if st.status_code != "HAZIR":
            print(f"[{st.status_code}] {st.message}", file=sys.stderr)
            return 2
        players, stats = prov.reader.read_players_readonly(st, limit=args.limit)
        print(f"Canlı FM27 ({st.profile.name}) — {len(players)} oyuncu listeleniyor (taranan: {stats['scanned']}):")
        for p in players:
            print(f"  UID={p.uid:<10} | {p.name:<28} | Yaş={str(p.age or '-'):<3} | CA={p.ca:<3} | PA={str(p.pa or p.pa_range_code):<4} | Kulüp={p.club_name or '-'}")
        if args.csv:
            with Path(args.csv).open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["UID", "Ad", "Yas", "CA", "PA", "Kulup", "Newgen"])
                for p in players:
                    w.writerow([p.uid, p.name, p.age or "", p.ca, p.pa if p.pa is not None else p.pa_range_code, p.club_name or "", p.is_newgen])
            print(f"CSV kaydedildi: {args.csv}")
        return 0
    finally:
        prov.reader.close()


def _cmd_dry_run(args: argparse.Namespace) -> int:
    prov = LiveGameDataProvider(companion_save_path=args.save)
    try:
        loaded = prov.load_snapshot()
        by_comp, _latest, _norm = normalize_completed_seasons(loaded)
        evals, _roll = evaluate_all_players(loaded.players, by_comp, settings=FMDYSettings())
        up = sum(1 for e in evals if e.delta_pa > 0)
        down = sum(1 for e in evals if e.delta_pa < 0)
        summary = {
            "mode": "live_readonly_dry_run",
            "build": loaded.metadata.build,
            "game_date": loaded.metadata.game_date.isoformat(),
            "total_players": len(evals),
            "pa_up": up,
            "pa_down": down,
            "warnings": loaded.warnings,
            "live_write_enabled": False,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        if args.json:
            export_turkish_json(args.json, summary, evals)
        if args.csv:
            export_turkish_csv(args.csv, evals)
        return 0
    except LiveConnectionError as exc:
        print(f"[{exc.status_code}] {exc.message}", file=sys.stderr)
        return 2
    finally:
        prov.reader.close()


def _cmd_compare(args: argparse.Namespace) -> int:
    prov = LiveGameDataProvider(companion_save_path=args.save)
    try:
        live_loaded = prov.load_snapshot()
        off_loaded = OfflineSaveDataProvider(args.save).load_snapshot()
        rep = compare_live_vs_offline(live_loaded, off_loaded)
        print(json.dumps(asdict(rep), indent=2, ensure_ascii=False))
        return 0
    except LiveConnectionError as exc:
        print(f"[{exc.status_code}] {exc.message}", file=sys.stderr)
        return 2
    finally:
        prov.reader.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fmde-live", description="FMDE Live Salt-Okunur Prototip CLI (FMD-007)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Çalışan FM27 sürecini, sürümünü ve aktif kariyeri kontrol et")

    p_pl = sub.add_parser("players", help="Canlı bellekteki oyuncuları salt-okunur listele")
    p_pl.add_argument("--limit", type=int, default=20)
    p_pl.add_argument("--csv", type=str, default=None)

    p_dr = sub.add_parser("dry-run", help="Ortak FMDY PA algoritması ile salt-okunur önizleme çalıştır")
    p_dr.add_argument("--save", type=str, default=None, help="Sezonluk performans istatistikleri için eşlik eden .fm kayıt dosyası")
    p_dr.add_argument("--json", type=str, default=None)
    p_dr.add_argument("--csv", type=str, default=None)

    p_cmp = sub.add_parser("compare", help="Canlı bellek ile Offline .fm kaydını karşılaştır")
    p_cmp.add_argument("--save", type=str, required=True)

    args = parser.parse_args(argv)
    if args.cmd == "status":
        return _cmd_status(args)
    if args.cmd == "players":
        return _cmd_players(args)
    if args.cmd == "dry-run":
        return _cmd_dry_run(args)
    if args.cmd == "compare":
        return _cmd_compare(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
