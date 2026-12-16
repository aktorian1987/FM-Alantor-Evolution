"""Permanent PA-Only FM27 Save Writer.

Strictly modifies ONLY the 2-byte Potential Ability (`<h`) field of explicitly targeted
players in `game_db.dat` and writes a verified new `.fm` copy.

Hard Safety Invariants:
1. NEVER writes to the source `.fm` file (`source == output` raises ValueError).
2. NEVER modifies CA, technical/mental/physical/GK attributes, positions, or any other field.
3. Refuses negative/special PA values (`orig_pa <= 0` or `new_pa < 1` or `new_pa > 200`).
4. Refuses `new_pa < current_ca` (PA cannot drop below CA).
5. Verifies post-write that:
   - Every target player's PA matches `new_pa`.
   - Every changed byte in `game_db.dat` falls strictly inside a target player's 2-byte PA slot.
   - All CA bytes, all 54 attribute bytes, and all non-target PA bytes are 100% identical.
   - Source file SHA-256 is unchanged.
"""
from __future__ import annotations

import os
import struct
import sys
import tempfile
import time
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

_VENDORED_FMSAVE = Path(__file__).resolve().parent.parent / "third_party" / "fmsave" / "src"
if _VENDORED_FMSAVE.is_dir() and str(_VENDORED_FMSAVE) not in sys.path:
    sys.path.insert(0, str(_VENDORED_FMSAVE))

if sys.version_info >= (3, 14):
    from compression import zstd
else:
    from backports import zstd

import fmsave
from fmsave._container import walk_frame_headers

from fmde.models import PAEdit, PARewriteReport
from fmde.save_reader import sha256_file

FILE_MAGIC = b"\x02\x01fmf."
HEADER_SIZE = 26
TRAILER_POINTER_AT = 9
TRAILER_HEADER_SIZE = 9
FRAME_BASE = 26
MAX_TRAILER_DECOMPRESSED = 64 * 1024 * 1024
MIN_VALID_PA = 1
MAX_VALID_PA = 200


@dataclass(frozen=True, slots=True)
class _ManifestRecord:
    tail_offset: int
    full_name: str
    frame_offset: int
    compressed_size: int
    decompressed_size: int


def _zstd_compress(data: bytes | bytearray | memoryview, level: int = 3) -> bytes:
    options = {
        zstd.CompressionParameter.compression_level: level,
        zstd.CompressionParameter.content_size_flag: 0,
    }
    compressor = zstd.ZstdCompressor(options=options)
    chunks: list[bytes] = []
    block_size = 4 * 1024 * 1024
    mv = memoryview(data)
    for start in range(0, len(mv), block_size):
        chunks.append(compressor.compress(mv[start : start + block_size]))
    chunks.append(compressor.flush())
    return b"".join(chunks)


def _zstd_decompress(data: bytes | memoryview, max_size: int) -> bytes:
    decompressor = zstd.ZstdDecompressor()
    out = decompressor.decompress(data, max_length=max_size + 1)
    if len(out) > max_size:
        raise ValueError(f"Decompressed payload exceeded limit ({max_size} bytes)")
    if not decompressor.eof or decompressor.unused_data:
        raise ValueError("Zstandard frame is truncated or has trailing bytes")
    return out


def _scan_manifest_records(payload: bytes | bytearray) -> list[_ManifestRecord]:
    records: list[_ManifestRecord] = []
    limit = len(payload) - 60
    allowed_ext = set(b".abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
    for at in range(limit):
        name_len = struct.unpack_from("<I", payload, at)[0]
        if not 1 <= name_len <= 256:
            continue
        name = payload[at + 4 : at + 4 + name_len]
        if not name or not all(32 <= b < 127 for b in name):
            continue
        ext_at = at + 4 + name_len
        ext_len = struct.unpack_from("<I", payload, ext_at)[0]
        if not 2 <= ext_len <= 10:
            continue
        ext = payload[ext_at + 4 : ext_at + 4 + ext_len]
        if not ext.startswith(b".") or not all(b in allowed_ext for b in ext):
            continue
        tail = ext_at + 4 + ext_len
        if tail + 40 > len(payload):
            continue
        rel_offset, comp_size, decomp_size, _, _ = struct.unpack_from("<5Q", payload, tail)
        if not 1 <= comp_size < 2**32 or not 1 <= decomp_size <= 1024**3:
            continue
        records.append(
            _ManifestRecord(
                tail_offset=tail,
                full_name=(bytes(name) + bytes(ext)).decode("ascii"),
                frame_offset=FRAME_BASE + rel_offset,
                compressed_size=comp_size,
                decompressed_size=decomp_size,
            )
        )
    return records


def _validate_archive_frames(
    path: Path,
    blob: bytes,
    trailer_start: int,
    trailer_payload: bytes | bytearray,
    *,
    verify_payload_sizes: bool = True,
) -> list[_ManifestRecord]:
    records = _scan_manifest_records(trailer_payload)
    with path.open("rb") as stream:
        frames = walk_frame_headers(stream, FRAME_BASE, trailer_start, path.name)
    by_offset = {f.offset: f for f in frames}
    if len(records) != len(frames) or len({r.frame_offset for r in records}) != len(records):
        raise ValueError(
            f"Manifest/frame count mismatch: {len(records)} manifest records vs {len(frames)} frames"
        )
    for rec in records:
        frame = by_offset.get(rec.frame_offset)
        if frame is None or frame.skippable or frame.size != rec.compressed_size:
            raise ValueError(f"Frame header mismatch for {rec.full_name} at offset {rec.frame_offset}")
        if verify_payload_sizes:
            raw = _zstd_decompress(
                memoryview(blob)[rec.frame_offset : rec.frame_offset + rec.compressed_size],
                rec.decompressed_size,
            )
            if len(raw) != rec.decompressed_size:
                raise ValueError(
                    f"Decompressed size mismatch for {rec.full_name}: {len(raw)} != {rec.decompressed_size}"
                )
    return records


def write_pa_edits(
    source_path: str | Path,
    output_path: str | Path,
    edits: Iterable[PAEdit],
    *,
    verify_all_frames: bool = True,
) -> PARewriteReport:
    """Apply PA-only edits to `game_db.dat` and write a verified new `.fm` save."""
    t0 = time.perf_counter()
    src = Path(source_path).resolve()
    dst = Path(output_path).resolve()
    if src == dst:
        raise ValueError("Refusing to overwrite the original save file. Provide a distinct output path.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_sha_before = sha256_file(src)

    edit_list = list(edits)
    seen_uids: set[int] = set()
    for e in edit_list:
        if e.uid in seen_uids:
            raise ValueError(f"Duplicate PA edit for uid={e.uid}")
        seen_uids.add(e.uid)
        if not (MIN_VALID_PA <= e.new_pa <= MAX_VALID_PA):
            raise ValueError(f"Invalid PA {e.new_pa} for uid={e.uid} (must be {MIN_VALID_PA}..{MAX_VALID_PA})")

    allowed_changed_offsets: set[int] = set()
    expected_checks: list[tuple[int, int, int, int, int]] = []  # (uid, rec_start, pa_at, ca, new_pa)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with fmsave.open(src) as save:
            container_index = save._container_index
            with save._context.section("game_db") as raw_db:
                records = save._context.player_records()
                layout = records.layout
                orig_db_bytes = bytes(raw_db)
                db_buf = bytearray(orig_db_bytes)

                # If any edit specifies expected_unique_id, build a fast uid -> unique_id map only when needed
                uid_to_unique_id: dict[int, int | None] = {}
                if any(e.expected_unique_id is not None for e in edit_list):
                    uid_to_unique_id = {p.uid: p.unique_id for p in save.players()}

                for e in edit_list:
                    pos = records.position_by_uid.get(e.uid)
                    if pos is None:
                        raise KeyError(f"Player uid={e.uid} not found in save")
                    if e.expected_unique_id is not None:
                        actual_uid = uid_to_unique_id.get(e.uid)
                        if actual_uid != e.expected_unique_id:
                            raise ValueError(
                                f"unique_id mismatch for uid={e.uid}: expected {e.expected_unique_id}, got {actual_uid}"
                            )
                    rec_start = records.record_offsets[pos]
                    ca_at = rec_start + layout.current_ability_offset
                    pa_at = rec_start + layout.potential_ability_offset

                    orig_ca = struct.unpack_from("<H", db_buf, ca_at)[0]
                    orig_pa = struct.unpack_from("<h", db_buf, pa_at)[0]

                    # Safe refusal for special/negative/uninitialized PA values
                    if orig_pa <= 0 or orig_pa > MAX_VALID_PA:
                        raise ValueError(
                            f"Refusing PA edit for uid={e.uid}: existing PA is special/invalid ({orig_pa})"
                        )
                    if orig_ca <= 0 or orig_ca > MAX_VALID_PA:
                        raise ValueError(
                            f"Refusing PA edit for uid={e.uid}: existing CA is invalid/retired ({orig_ca})"
                        )
                    if e.new_pa < orig_ca:
                        raise ValueError(
                            f"Refusing PA edit for uid={e.uid}: new_pa ({e.new_pa}) < current CA ({orig_ca})"
                        )

                    struct.pack_into("<h", db_buf, pa_at, e.new_pa)
                    allowed_changed_offsets.add(pa_at)
                    allowed_changed_offsets.add(pa_at + 1)
                    expected_checks.append((e.uid, rec_start, pa_at, orig_ca, e.new_pa))

                all_record_offsets = list(records.record_offsets)
                ca_off = layout.current_ability_offset
                pa_off = layout.potential_ability_offset
                attr_off = layout.attributes_offset
                attr_cnt = layout.attribute_count

    # Verify byte-level isolation BEFORE compressing (chunked for C-speed over 111MB buffer)
    changed_positions: list[int] = []
    chunk_sz = 65536
    mv_orig = memoryview(orig_db_bytes)
    mv_new = memoryview(db_buf)
    for base in range(0, len(orig_db_bytes), chunk_sz):
        end = min(len(orig_db_bytes), base + chunk_sz)
        if mv_orig[base:end] != mv_new[base:end]:
            for pos in range(base, end):
                if orig_db_bytes[pos] != db_buf[pos]:
                    changed_positions.append(pos)
    unrelated_ok = all(pos in allowed_changed_offsets for pos in changed_positions)
    if not unrelated_ok:
        raise RuntimeError("Internal safety violation: modified byte outside target PA slots!")

    # Read container & validate manifest
    blob = src.read_bytes()
    if blob[: len(FILE_MAGIC)] != FILE_MAGIC:
        raise ValueError("Source file does not have valid FM save magic header")
    trailer_start = TRAILER_POINTER_AT + struct.unpack_from("<Q", blob, TRAILER_POINTER_AT)[0]
    if trailer_start != container_index.trailer_offset:
        raise ValueError("Source file trailer offset changed during read")
    trailer_raw = bytearray(
        _zstd_decompress(memoryview(blob)[trailer_start + TRAILER_HEADER_SIZE :], MAX_TRAILER_DECOMPRESSED)
    )
    manifest = _validate_archive_frames(
        src, blob, trailer_start, trailer_raw, verify_payload_sizes=verify_all_frames
    )

    db_entries = [m for m in manifest if m.full_name == "game_db.dat"]
    if len(db_entries) != 1:
        raise ValueError(f"Expected 1 game_db.dat manifest entry, found {len(db_entries)}")
    db_entry = db_entries[0]
    if len(db_buf) != db_entry.decompressed_size:
        raise ValueError("Patched game_db length differs from original decompressed length")

    new_db_frame = _zstd_compress(db_buf, level=3)
    if _zstd_decompress(new_db_frame, len(db_buf)) != db_buf:
        raise ValueError("Round-trip decompression check of new game_db.dat failed")

    delta = len(new_db_frame) - db_entry.compressed_size
    db_end = db_entry.frame_offset + db_entry.compressed_size

    for rec in manifest:
        if rec.full_name == "game_db.dat":
            struct.pack_into("<QQ", trailer_raw, rec.tail_offset + 8, len(new_db_frame), len(db_buf))
        elif rec.frame_offset >= db_end:
            struct.pack_into("<Q", trailer_raw, rec.tail_offset, rec.frame_offset - FRAME_BASE + delta)

    new_header = bytearray(blob[:HEADER_SIZE])
    struct.pack_into("<Q", new_header, TRAILER_POINTER_AT, trailer_start + delta - TRAILER_POINTER_AT)
    trailer_header = blob[trailer_start : trailer_start + TRAILER_HEADER_SIZE]
    new_trailer = trailer_header + _zstd_compress(trailer_raw, level=3)

    fd, tmp_name = tempfile.mkstemp(prefix="fmde_pa_", suffix=".fm", dir=dst.parent)
    tmp_path = Path(tmp_name)
    verified_players: list[dict] = []
    ca_ok = False
    attrs_ok = False
    non_target_pa_ok = False

    try:
        with os.fdopen(fd, "wb") as out_f:
            out_f.write(new_header)
            out_f.write(memoryview(blob)[HEADER_SIZE : db_entry.frame_offset])
            out_f.write(new_db_frame)
            out_f.write(memoryview(blob)[db_end:trailer_start])
            out_f.write(new_trailer)

        out_blob = tmp_path.read_bytes()
        new_trailer_start = trailer_start + delta
        out_trailer_raw = _zstd_decompress(
            memoryview(out_blob)[new_trailer_start + TRAILER_HEADER_SIZE :], MAX_TRAILER_DECOMPRESSED
        )
        out_manifest = _validate_archive_frames(
            tmp_path, out_blob, new_trailer_start, out_trailer_raw, verify_payload_sizes=verify_all_frames
        )
        if len(out_manifest) != len(manifest) or out_trailer_raw != trailer_raw:
            raise ValueError("Output archive manifest verification failed")

        # Post-write full binary + fmsave verification
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with fmsave.open(tmp_path) as check_save:
                with check_save._context.section("game_db") as check_db:
                    if bytes(check_db) != bytes(db_buf):
                        raise ValueError("Re-opened game_db bytes do not match patched buffer")

                    # Verify every target player's PA and CA
                    target_rec_starts = set()
                    for uid, rec_start, pa_at, orig_ca, exp_pa in expected_checks:
                        target_rec_starts.add(rec_start)
                        actual_ca = struct.unpack_from("<H", check_db, rec_start + ca_off)[0]
                        actual_pa = struct.unpack_from("<h", check_db, pa_at)[0]
                        if actual_ca != orig_ca or actual_pa != exp_pa:
                            raise ValueError(
                                f"Post-write check failed for uid={uid}: CA={actual_ca}/{orig_ca}, PA={actual_pa}/{exp_pa}"
                            )
                        verified_players.append({"uid": uid, "ca": actual_ca, "pa": actual_pa})

                    # Verify ALL players: CA unchanged, attributes unchanged, non-target PA unchanged
                    ca_ok = True
                    attrs_ok = True
                    non_target_pa_ok = True
                    for rec_start in all_record_offsets:
                        if check_db[rec_start + ca_off : rec_start + ca_off + 2] != orig_db_bytes[rec_start + ca_off : rec_start + ca_off + 2]:
                            ca_ok = False
                            break
                        if check_db[rec_start + attr_off : rec_start + attr_off + attr_cnt] != orig_db_bytes[rec_start + attr_off : rec_start + attr_off + attr_cnt]:
                            attrs_ok = False
                            break
                        if rec_start not in target_rec_starts:
                            if check_db[rec_start + pa_off : rec_start + pa_off + 2] != orig_db_bytes[rec_start + pa_off : rec_start + pa_off + 2]:
                                non_target_pa_ok = False
                                break

                    if not (ca_ok and attrs_ok and non_target_pa_ok):
                        raise RuntimeError(
                            f"Integrity check failed: ca_ok={ca_ok}, attrs_ok={attrs_ok}, non_target_pa_ok={non_target_pa_ok}"
                        )

        os.replace(tmp_path, dst)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    src_sha_after = sha256_file(src)
    if src_sha_after != src_sha_before:
        raise RuntimeError("CRITICAL: Source file hash changed during write!")

    return PARewriteReport(
        source_path=src,
        output_path=dst,
        source_sha256_before=src_sha_before,
        source_sha256_after=src_sha_after,
        edited_count=len(edit_list),
        db_decompressed_size=len(db_buf),
        orig_db_compressed=db_entry.compressed_size,
        new_db_compressed=len(new_db_frame),
        manifest_entries=len(manifest),
        changed_bytes_count=len(changed_positions),
        ca_unchanged_verified=ca_ok,
        attributes_unchanged_verified=attrs_ok,
        non_target_pa_unchanged_verified=non_target_pa_ok,
        unrelated_bytes_unchanged_verified=unrelated_ok,
        elapsed_seconds=round(time.perf_counter() - t0, 3),
        verified_players=verified_players,
    )
