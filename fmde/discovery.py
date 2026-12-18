"""Explicit, offline, read-only compatibility survey. No profile installation."""
from __future__ import annotations

import struct
from fmde.live_memory import (LiveFM27Reader, PLAYER_RTTI_CLASS, DUAL_PLAYER_RTTI_CLASS,
                              GAME_UI_RTTI_CLASS)

ARRAYS = {PLAYER_RTTI_CLASS: "players", DUAL_PLAYER_RTTI_CLASS: "players",
          ".?AVACTUAL_NON_PLAYER@db@@": "staff", ".?AVCLUB@db@@": "clubs"}
MANAGERS = {f".?AV{name}{suffix}": name.lower()
            for name in ("PLAYER_STATS_MANAGER", "INJURY_MANAGER")
            for suffix in ("@@", "@db@@")}


def survey(reader: LiveFM27Reader, status) -> dict:
    """Report module-relative evidence only. Never dereference paths from unknown builds."""
    base, size = status.module_base, status.size_of_image
    result = dict(schema=1, live_write_enabled=False, live_write_verified=False,
                  link_timestamp=status.link_timestamp, size_of_image=size, state="UNVERIFIED")
    if status.status_code != "DESTEKLENMEYEN_SURUM" or status.profile or not base or not size:
        return result
    sections = reader._read_pe_data_sections(base, size)
    if not sections or sum(n for _, n in sections) > 64 << 20:
        return result
    fields = {k: {} for k in ("players", "staff", "clubs", "game_ui", "player_stats_manager",
                               "injury_manager", "current_date", "current_stats", "history", "injuries")}
    read = reader.backend.read_bytes

    def pointer(x):
        return 0x10000 <= x < 2**47 and not x % 8 and not base <= x < base + size

    def stats_shape(obj):
        # Probe a hypothesis only. No CMT path, file access or row decoding.
        a = reader._read_u64(obj + 0x20)
        b = reader._read_u64(a) if a and pointer(a) else None
        pair = read(b + 0x78, 16) if b and pointer(b) else None
        if not pair:
            return False
        lo, hi = struct.unpack("<QQ", pair)
        return pointer(lo) and 0 < hi-lo <= 48_000_000 and (hi-lo) % 24 == 0 and bool(read(lo, 24))

    probes = 0
    for start, length in sections:
        if start % 8:
            return result
        for offset in range(0, length, 1 << 20):
            n = min(1 << 20, length-offset)
            # Include the next word so vectors spanning a chunk boundary are visible.
            buf = read(base+start+offset, min(n+8, length-offset))
            if not buf or len(buf) != min(n+8, length-offset):
                return result
            for i in range(0, n-7, 8):
                obj = struct.unpack_from("<Q", buf, i)[0]
                if not pointer(obj):
                    continue
                probes += 1
                if probes > 250_000:
                    return result
                rva = start+offset+i
                cls = reader._read_rtti(obj, base, size)
                if cls == GAME_UI_RTTI_CLASS:
                    fields["game_ui"][rva] = (obj, "RTTI_ONLY")
                if cls in MANAGERS:
                    key = MANAGERS[cls]
                    valid = stats_shape(obj) if key == "player_stats_manager" else reader._validate_injury_manager_ptr(obj)
                    fields[key][rva] = (obj, "RTTI_STRUCTURE" if valid else "RTTI_ONLY")
                if i+16 > len(buf):
                    continue
                end = struct.unpack_from("<Q", buf, i+8)[0]
                if not pointer(end) or not 24 <= end-obj <= 16_000_000:
                    continue
                sample = [reader._read_u64(p) for p in (obj, obj+((end-obj)//16)*8, end-8)]
                if len(set(sample)) != 3 or not all(p and pointer(p) for p in sample):
                    continue
                types = {ARRAYS.get(reader._read_rtti(p, base, size)) for p in sample}
                if len(types) == 1 and None not in types:
                    fields[types.pop()][rva] = ((obj, end), "RTTI_VECTOR_SAMPLE")
    report = {}
    for key, hits in fields.items():
        entry = {"level": "AMBIGUOUS" if hits else "UNVERIFIED"}
        if len(hits) == 1:
            (rva, (expected, level)), = hits.items()
            raw = struct.pack("<QQ", *expected) if isinstance(expected, tuple) else struct.pack("<Q", expected)
            if read(base+rva, len(raw)) != raw:
                return result
            entry = {"level": level}
            if level != "RTTI_ONLY":
                entry["rva"] = rva
        report[key] = entry
    if reader._read_pe_signature(base) == (status.link_timestamp, size):
        result.update(state="CANDIDATE_ONLY", fields=report)
    return result
