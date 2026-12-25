"""Persistent, PID-free Career Fingerprint & Registry for FM27 Manual Evolution.

Design invariants:
- NEVER uses PID, `game_ui_loads`, or `player_count` in the persistent `career_id`.
- NEVER uses the unreliable `unique_id >= 2_000_000_000` heuristic.
- Uses ONLY the verified native FM27 `player_made_by_game & 0x08` newgen flag
  (`is_newgen == True`) to extract immutable career-unique `(unique_id, birth_date)`
  anchors, matched via `career_registry.json` overlap (`>= 0.50` and `>= 4` shared anchors).
- Fail-closed on ambiguity: if a career has fewer than `MIN_VERIFIED_NEWGEN_ANCHORS`
  native newgens (e.g., an unprogressed Day-1 database), NEVER falsely merges it with
  an existing registered career; returns a clearly marked low-confidence ID instead.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from fmde.live_memory import LiveFM27Reader, LiveSessionStatus, PLAYER_RTTI_CLASS, decode_fm_date

DEFAULT_MAX_ANCHORS = 64
MIN_VERIFIED_NEWGEN_ANCHORS = 8
MIN_SHARED_ANCHORS_TO_MATCH = 4
OVERLAP_MATCH_THRESHOLD = 0.50


def default_fmae_data_dir() -> Path:
    """Return the per-user local data directory for FMAE state, journal, and career registry."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    d = Path(base) / "FMAE"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass(frozen=True, slots=True)
class CareerResolution:
    career_id: str
    confidence: str  # "high" | "low"
    source: str      # "native_newgen_registry_match" | "native_newgen_registered" | "ambiguous_insufficient_newgens"
    anchor_count: int
    overlap_ratio: float


def format_anchor(uid: int, birth_date_iso: str | None) -> str:
    return f"{int(uid)}:{birth_date_iso or 'none'}"


def extract_native_newgen_anchors(
    records: Iterable[tuple[int, str | None, bool]],
    *,
    max_anchors: int = DEFAULT_MAX_ANCHORS,
) -> list[str]:
    """Select deterministic career-unique anchors from `(unique_id, birth_date_iso, is_newgen)` tuples.

    Strictly requires `is_newgen is True` (native `player_made_by_game & 0x08` flag).
    NEVER infers newgen status from `unique_id` numeric thresholds.
    """
    newgens: list[tuple[int, str | None]] = []
    seen: set[int] = set()
    for uid, dob, is_newgen in records:
        if not is_newgen or uid <= 0 or uid in seen:
            continue
        seen.add(uid)
        newgens.append((uid, dob))
    newgens.sort(key=lambda x: x[0])
    return [format_anchor(u, d) for u, d in newgens[:max_anchors]]


def sample_live_native_newgen_anchors(
    reader: LiveFM27Reader,
    status: LiveSessionStatus,
    *,
    max_anchors: int = DEFAULT_MAX_ANCHORS,
) -> list[str]:
    """Read-only fast scan of live FM27 `ACTUAL_PLAYER` array using native `player_made_by_game & 0x08`."""
    if (
        status.status_code != "HAZIR"
        or status.profile is None
        or status.module_base is None
        or not status.player_bounds
    ):
        return []
    begin, end = status.player_bounds
    if end <= begin or (end - begin) > 16_000_000:
        return []
    ptr_bytes = reader.backend.read_bytes(begin, end - begin)
    if not ptr_bytes:
        return []

    total_ptrs = len(ptr_bytes) // 8
    lo = reader.layout
    min_off = min(lo.player_uid, lo.player_dob, lo.player_made_by_game)
    max_off = max(lo.player_uid + 4, lo.player_dob + 4, lo.player_made_by_game + 1)
    span = max_off - min_off
    uid_rel = lo.player_uid - min_off
    dob_rel = lo.player_dob - min_off
    ng_rel = lo.player_made_by_game - min_off

    stride = max(1, total_ptrs // 25_000) if total_ptrs > 50_000 else 1
    found: list[tuple[int, str | None, bool]] = []
    seen: set[int] = set()

    for idx in range(0, total_ptrs, stride):
        addr = struct.unpack_from("<Q", ptr_bytes, idx * 8)[0]
        if addr < 0x10000:
            continue
        if status.size_of_image:
            cls = reader._read_rtti(addr, status.module_base, status.size_of_image)
            if cls != PLAYER_RTTI_CLASS:
                continue
        chunk = reader.backend.read_bytes(addr + min_off, span)
        if not chunk or len(chunk) < span:
            continue
        is_newgen = bool(chunk[ng_rel] & 0x08)
        if not is_newgen:
            continue
        uid = struct.unpack_from("<I", chunk, uid_rel)[0]
        if uid == 0 or uid in seen:
            continue
        seen.add(uid)
        dob = decode_fm_date(chunk[dob_rel : dob_rel + 4])
        found.append((uid, dob.isoformat() if dob else None, True))

    return extract_native_newgen_anchors(found, max_anchors=max_anchors)


class CareerFingerprintRegistry:
    """Persists native-newgen career fingerprints in `career_registry.json` (fail-closed on ambiguity)."""

    def __init__(self, registry_path: Path) -> None:
        self.path = Path(registry_path)

    def _load(self) -> dict[str, dict]:
        if not self.path.is_file():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def _save(self, data: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def resolve_or_register(
        self,
        anchors: list[str],
        *,
        profile_name: str = "fm27",
        game_date_iso: str | None = None,
        threshold: float = OVERLAP_MATCH_THRESHOLD,
    ) -> CareerResolution:
        """Resolve persistent `career_id` via native newgen anchor overlap; fail-closed if ambiguous."""
        clean_anchors = sorted(set(a for a in anchors if a))
        if len(clean_anchors) < MIN_VERIFIED_NEWGEN_ANCHORS:
            # Fail-closed: never risk falsely merging an ambiguous / Day-1 career into another career
            sig = f"ambiguous|{profile_name}|{game_date_iso or 'unknown'}|" + "|".join(clean_anchors)
            amb_cid = "career_unverified_" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
            return CareerResolution(
                career_id=amb_cid,
                confidence="low",
                source="ambiguous_insufficient_newgens",
                anchor_count=len(clean_anchors),
                overlap_ratio=0.0,
            )

        cur_set = set(clean_anchors)
        reg = self._load()
        best_cid: str | None = None
        best_score = 0.0
        best_shared = 0

        for cid, entry in reg.items():
            if not isinstance(entry, dict):
                continue
            reg_anchors = set(entry.get("anchors") or [])
            if len(reg_anchors) < MIN_VERIFIED_NEWGEN_ANCHORS:
                continue
            shared = len(cur_set & reg_anchors)
            denom = max(1, min(len(cur_set), len(reg_anchors)))
            score = shared / denom
            if score > best_score:
                best_score = score
                best_shared = shared
                best_cid = cid

        now_iso = datetime.now(timezone.utc).isoformat()
        if best_cid is not None and best_score >= threshold and best_shared >= MIN_SHARED_ANCHORS_TO_MATCH:
            entry = reg[best_cid]
            merged = sorted(set(entry.get("anchors") or []) | cur_set)[:96]
            entry["anchors"] = merged
            entry["last_seen_utc"] = now_iso
            self._save(reg)
            return CareerResolution(
                career_id=best_cid,
                confidence="high",
                source="native_newgen_registry_match",
                anchor_count=len(clean_anchors),
                overlap_ratio=best_score,
            )

        raw_sig = f"{profile_name}|" + "|".join(clean_anchors)
        new_cid = "career_fp_" + hashlib.sha256(raw_sig.encode("utf-8")).hexdigest()[:16]
        reg[new_cid] = {
            "career_id": new_cid,
            "profile": profile_name,
            "anchors": clean_anchors,
            "first_seen_utc": now_iso,
            "last_seen_utc": now_iso,
        }
        self._save(reg)
        return CareerResolution(
            career_id=new_cid,
            confidence="high",
            source="native_newgen_registered",
            anchor_count=len(clean_anchors),
            overlap_ratio=1.0,
        )
