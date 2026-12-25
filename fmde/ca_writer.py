"""FMAE-CA-02 — Production-Grade Safe Live CA / PA Writer, Transaction Journal & Safe Undo.

Supports CA_ONLY, PA_ONLY, and CA_AND_PA modes with strict fail-closed preflight,
per-player safe write ordering (intermediate CA <= PA never violated), post-write
readback (CA, PA, and 54-byte attribute block), automatic mid-batch rollback on failure,
persistent transaction journaling, and verified same-session Undo.

NON-ATOMICITY DISCLOSURE:
  Writing multiple players to a live Windows game process via WriteProcessMemory is NOT
  OS-level atomic across players (the game process could exit or mutate memory mid-batch).
  To mitigate this:
    1. Every batch passes full read-only preflight before a single byte is written.
    2. Each player write is immediately read back and verified.
    3. Any mid-batch failure triggers automatic best-effort rollback of already-written targets.
    4. CareerCAState is committed ONLY from verified applied items.
    5. A pre-operation .fm save backup remains the authoritative full-career recovery point.
"""
from __future__ import annotations

import json
import struct
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Protocol

from fmde.ca_state import CareerCAState
from fmde.coordinator import ExecutionMode
from fmde.live_memory import DUAL_PLAYER_RTTI_CLASS, PLAYER_RTTI_CLASS, LiveFM27Reader
from fmde.live_profiles import load_object_layout
from fmde.live_writer import ATTR_BLOCK_LEN, ATTR_BLOCK_START, Win32ReadWriteMemoryBackend


@dataclass(frozen=True, slots=True)
class CAWriteTarget:
    """Single validated target for live CA and/or PA update."""

    unique_id: int
    name: str
    expected_old_ca: int
    expected_old_pa: int
    target_ca: int
    target_pa: int
    # Optional state deltas to commit ONLY when this target is verified applied
    new_carry: float | None = None
    eval_minutes: int | None = None
    eval_rating: float | None = None


@dataclass(frozen=True, slots=True)
class CAWriteItemResult:
    unique_id: int
    name: str
    old_ca: int
    old_pa: int
    applied_ca: int
    applied_pa: int
    status: str  # "APPLIED" | "ROLLED_BACK" | "SKIPPED" | "FAILED"
    reason: str
    player_addr: int | None = None


@dataclass(frozen=True, slots=True)
class LiveSessionSnapshot:
    status_code: str
    game_date: date | None
    session_token: str
    build_name: str
    pid: int | None
    career_id: str | None = None


@dataclass(frozen=True, slots=True)
class LivePlayerMemoryView:
    unique_id: int
    addr: int
    rtti_valid: bool
    ca: int
    pa: int
    attrs_54: bytes


class LiveTargetAdapter(Protocol):
    """Testable adapter abstracting live FM27 memory reads and 2-byte CA/PA writes."""

    def probe(self) -> LiveSessionSnapshot: ...
    def locate_players(self, uids: set[int]) -> dict[int, LivePlayerMemoryView]: ...
    def read_player(self, addr: int, expected_uid: int) -> LivePlayerMemoryView | None: ...
    def write_ca(self, addr: int, new_ca: int) -> bool: ...
    def write_pa(self, addr: int, new_pa: int) -> bool: ...
    def open_write_session(self, pid: int) -> None: ...
    def close(self) -> None: ...


class FM27LiveTargetAdapter:
    """Real Windows FM27 adapter built on existing LiveFM27Reader + Win32ReadWriteMemoryBackend."""

    def __init__(self, career_id: str | None = None) -> None:
        self._career_id = career_id
        self._reader = LiveFM27Reader()
        self._rw = Win32ReadWriteMemoryBackend()
        self._lo = load_object_layout()
        self._last_st = None
        self._shift_by_addr: dict[int, int] = {}

    def probe(self) -> LiveSessionSnapshot:
        st = self._reader.probe_status()
        self._last_st = st
        return LiveSessionSnapshot(
            status_code=st.status_code,
            game_date=st.game_date,
            session_token=st.session_token,
            build_name=st.profile.name if st.profile else "UNKNOWN",
            pid=st.pid,
            career_id=self._career_id,
        )

    def locate_players(self, uids: set[int]) -> dict[int, LivePlayerMemoryView]:
        st = self._last_st or self._reader.probe_status()
        self._last_st = st
        if st.status_code != "HAZIR" or st.player_bounds is None or st.pid is None or st.module_base is None:
            return {}
        begin, end = st.player_bounds
        self._reader.backend.open_readonly(st.pid)
        found: dict[int, LivePlayerMemoryView] = {}
        dups: set[int] = set()
        try:
            ptr_bytes = self._reader.backend.read_bytes(begin, end - begin)
            if not ptr_bytes:
                return {}
            for i in range(len(ptr_bytes) // 8):
                addr = struct.unpack_from("<Q", ptr_bytes, i * 8)[0]
                if not 0x10000 <= addr < 2**47 or addr % 8:
                    continue
                shift = 0
                rtti_ok = True
                if st.size_of_image:
                    cls = self._reader._read_rtti(addr, st.module_base, st.size_of_image)
                    if cls == PLAYER_RTTI_CLASS:
                        shift = 0
                    elif cls == DUAL_PLAYER_RTTI_CLASS:
                        shift = self._lo.player_person_shift_dual
                    else:
                        continue
                uid = self._reader._read_u32(addr + self._lo.player_uid + shift)
                if uid is None or uid not in uids:
                    continue
                if uid in found:
                    dups.add(uid)
                    continue
                capa = self._reader.backend.read_bytes(addr + self._lo.player_ca, 4)
                attrs = self._reader.backend.read_bytes(addr + ATTR_BLOCK_START, ATTR_BLOCK_LEN)
                if not capa or len(capa) != 4 or not attrs or len(attrs) != ATTR_BLOCK_LEN:
                    continue
                ca_v, pa_v = struct.unpack("<Hh", capa)
                self._shift_by_addr[addr] = shift
                found[uid] = LivePlayerMemoryView(uid, addr, rtti_ok, int(ca_v), int(pa_v), attrs)
        finally:
            self._reader.backend.close()
        for d in dups:
            found.pop(d, None)
        return found

    def open_write_session(self, pid: int) -> None:
        self._rw.open_readwrite(pid)

    def read_player(self, addr: int, expected_uid: int) -> LivePlayerMemoryView | None:
        shift = self._shift_by_addr.get(addr, 0)
        uid_b = self._rw.read_bytes(addr + self._lo.player_uid + shift, 4)
        capa = self._rw.read_bytes(addr + self._lo.player_ca, 4)
        attrs = self._rw.read_bytes(addr + ATTR_BLOCK_START, ATTR_BLOCK_LEN)
        if not uid_b or len(uid_b) != 4 or not capa or len(capa) != 4 or not attrs or len(attrs) != ATTR_BLOCK_LEN:
            return None
        uid_v = struct.unpack("<I", uid_b)[0]
        ca_v, pa_v = struct.unpack("<Hh", capa)
        return LivePlayerMemoryView(int(uid_v), addr, uid_v == expected_uid, int(ca_v), int(pa_v), attrs)

    def write_ca(self, addr: int, new_ca: int) -> bool:
        return self._rw.write_bytes(addr + self._lo.player_ca, struct.pack("<H", int(new_ca)))

    def write_pa(self, addr: int, new_pa: int) -> bool:
        return self._rw.write_bytes(addr + self._lo.player_pa, struct.pack("<h", int(new_pa)))

    def close(self) -> None:
        self._rw.close()


@dataclass
class CATransactionRecord:
    tx_id: str
    created_at_utc: str
    career_id: str
    branch_id: str
    mode: str
    season_year: int
    period_key: str
    game_date: str
    session_token: str
    status: str  # "APPLIED_VERIFIED" | "FAILED_PREFLIGHT" | "FAILED_ROLLED_BACK" | "PARTIAL_ROLLBACK_FAILED" | "STATE_COMMIT_FAILED" | "UNDONE"
    verification_summary: str
    items: list[dict]
    state_before: dict
    state_after: dict | None = None

    def to_dict(self) -> dict:
        return {
            "tx_id": self.tx_id,
            "created_at_utc": self.created_at_utc,
            "career_id": self.career_id,
            "branch_id": self.branch_id,
            "mode": self.mode,
            "season_year": self.season_year,
            "period_key": self.period_key,
            "game_date": self.game_date,
            "session_token": self.session_token,
            "status": self.status,
            "verification_summary": self.verification_summary,
            "items": self.items,
            "state_before": self.state_before,
            "state_after": self.state_after,
        }

    @classmethod
    def from_dict(cls, d: dict) -> CATransactionRecord:
        return cls(**d)


class CATransactionJournal:
    """JSON-backed transaction journal storing audit trail and Undo state snapshots."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load_all(self) -> list[CATransactionRecord]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return [CATransactionRecord.from_dict(x) for x in raw.get("transactions", [])]

    def save_all(self, records: list[CATransactionRecord]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"transactions": [r.to_dict() for r in records]}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def append(self, rec: CATransactionRecord) -> None:
        recs = self.load_all()
        recs.append(rec)
        self.save_all(recs)

    def get(self, tx_id: str) -> CATransactionRecord | None:
        for r in self.load_all():
            if r.tx_id == tx_id:
                return r
        return None

    def update_status(self, tx_id: str, new_status: str, summary: str, state_after: dict | None = None) -> None:
        recs = self.load_all()
        for r in recs:
            if r.tx_id == tx_id:
                r.status = new_status
                r.verification_summary = summary
                if state_after is not None:
                    r.state_after = state_after
        self.save_all(recs)

    def has_applied_period(self, career_id: str, branch_id: str, period_key: str) -> bool:
        return any(
            r.career_id == career_id and r.branch_id == branch_id and r.period_key == period_key and r.status == "APPLIED_VERIFIED"
            for r in self.load_all()
        )


@dataclass
class CAWriteReport:
    tx_id: str
    status_code: str
    message: str
    mode: ExecutionMode
    requested_count: int
    applied_count: int
    rolled_back_count: int
    failed_count: int
    attributes_unchanged_verified: bool
    state_committed: bool
    elapsed_seconds: float
    items: list[CAWriteItemResult] = field(default_factory=list)


@dataclass
class CAUndoReport:
    tx_id: str
    status_code: str  # "UNDONE" | "UNDO_REJECTED" | "UNDO_PARTIAL_FAILED"
    message: str
    restored_count: int
    failed_count: int
    state_restored: bool
    items: list[CAWriteItemResult] = field(default_factory=list)


def _write_single_player_safe(
    adapter: LiveTargetAdapter,
    addr: int,
    uid: int,
    old_ca: int,
    old_pa: int,
    new_ca: int,
    new_pa: int,
    orig_attrs: bytes,
    mode: ExecutionMode,
) -> tuple[bool, str]:
    """Write CA and/or PA in safe order so intermediate memory NEVER violates CA <= PA."""
    write_ca_needed = (mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA)) and (new_ca != old_ca)
    write_pa_needed = (mode in (ExecutionMode.PA_ONLY, ExecutionMode.CA_AND_PA)) and (new_pa != old_pa)

    # Order: if PA is increasing, write PA first so CA increase never temporarily exceeds PA.
    # If CA is decreasing, write CA first so PA decrease never temporarily drops below CA.
    ops: list[tuple[str, int]] = []
    if write_pa_needed and write_ca_needed:
        if new_pa > old_pa:
            ops = [("pa", new_pa), ("ca", new_ca)]
        else:
            ops = [("ca", new_ca), ("pa", new_pa)]
    elif write_ca_needed:
        ops = [("ca", new_ca)]
    elif write_pa_needed:
        ops = [("pa", new_pa)]

    for kind, val in ops:
        ok = adapter.write_ca(addr, val) if kind == "ca" else adapter.write_pa(addr, val)
        if not ok:
            return False, f"write_{kind}_failed"

    rb = adapter.read_player(addr, uid)
    if rb is None or rb.unique_id != uid:
        return False, "readback_uid_or_read_failed"
    if rb.ca != (new_ca if write_ca_needed else old_ca):
        return False, f"readback_ca_mismatch(got={rb.ca},expected={new_ca if write_ca_needed else old_ca})"
    if rb.pa != (new_pa if write_pa_needed else old_pa):
        return False, f"readback_pa_mismatch(got={rb.pa},expected={new_pa if write_pa_needed else old_pa})"
    if rb.attrs_54 != orig_attrs:
        return False, "readback_attributes_mutated"
    return True, "ok"


class SafeLiveCAWriter:
    """Fail-closed live CA/PA writer with transaction journal, state integrity, and verified Undo."""

    def __init__(self, adapter: LiveTargetAdapter, journal: CATransactionJournal) -> None:
        self.adapter = adapter
        self.journal = journal

    def apply(
        self,
        *,
        targets: list[CAWriteTarget],
        mode: ExecutionMode,
        career_id: str,
        branch_id: str,
        season_year: int,
        period_key: str,
        expected_session_token: str,
        expected_game_date: date,
        state: CareerCAState,
        user_confirmed: bool = False,
        state_persist_fn: Callable[[CareerCAState], None] | None = None,
    ) -> CAWriteReport:
        t0 = time.perf_counter()
        tx_id = f"tx_{uuid.uuid4().hex[:12]}"
        state_before_dict = state.to_dict()

        def fail_preflight(code: str, msg: str) -> CAWriteReport:
            rec = CATransactionRecord(
                tx_id=tx_id, created_at_utc=datetime.now(timezone.utc).isoformat(),
                career_id=career_id, branch_id=branch_id, mode=mode.value,
                season_year=season_year, period_key=period_key,
                game_date=expected_game_date.isoformat(), session_token=expected_session_token,
                status="FAILED_PREFLIGHT", verification_summary=f"{code}: {msg}",
                items=[], state_before=state_before_dict, state_after=state_before_dict,
            )
            self.journal.append(rec)
            return CAWriteReport(
                tx_id=tx_id, status_code=code, message=msg, mode=mode,
                requested_count=len(targets), applied_count=0, rolled_back_count=0,
                failed_count=len(targets), attributes_unchanged_verified=True,
                state_committed=False, elapsed_seconds=round(time.perf_counter() - t0, 3),
            )

        # 1. Explicit confirmation & career isolation check
        if not user_confirmed:
            return fail_preflight("CONFIRMATION_REQUIRED", "Explicit user_confirmed=True required.")
        if state.career_id != career_id:
            return fail_preflight("CAREER_MISMATCH", f"State career_id={state.career_id} != {career_id}")
        if self.journal.has_applied_period(career_id, branch_id, period_key):
            return fail_preflight("DUPLICATE_PERIOD", f"Period {period_key} already applied for {career_id}/{branch_id}.")

        # 2. Live session, game_date, and process probe
        snap = self.adapter.probe()
        if snap.status_code != "HAZIR" or snap.pid is None:
            return fail_preflight("PROCESS_NOT_READY", f"FM27 not ready: {snap.status_code}")
        if snap.session_token != expected_session_token:
            return fail_preflight("SESSION_CHANGED", "Live session token changed since preview.")
        if snap.game_date != expected_game_date:
            return fail_preflight("GAME_DATE_CHANGED", f"Game date {snap.game_date} != expected {expected_game_date}.")

        # 3. Mode & bounds preflight on every target (fail-closed: 0 bytes written if ANY target fails)
        if not targets:
            return fail_preflight("EMPTY_TARGETS", "No write targets provided.")
        seen_uids: set[int] = set()
        for tg in targets:
            if tg.unique_id <= 0 or tg.unique_id in seen_uids:
                return fail_preflight("INVALID_OR_DUP_UID", f"Invalid or duplicate UID: {tg.unique_id}")
            seen_uids.add(tg.unique_id)
            if not (1 <= tg.target_ca <= 200 and 1 <= tg.target_pa <= 200 and tg.target_ca <= tg.target_pa):
                return fail_preflight("BOUNDS_VIOLATION", f"UID {tg.unique_id}: invalid target CA/PA {tg.target_ca}/{tg.target_pa}")
            if mode == ExecutionMode.CA_ONLY and tg.target_pa != tg.expected_old_pa:
                return fail_preflight("MODE_VIOLATION", f"CA_ONLY forbids PA change on UID {tg.unique_id}")
            if mode == ExecutionMode.PA_ONLY and tg.target_ca != tg.expected_old_ca:
                return fail_preflight("MODE_VIOLATION", f"PA_ONLY forbids CA change on UID {tg.unique_id}")

        # 4. Live memory preflight (address, RTTI, UID, unchanged CA/PA since preview)
        located = self.adapter.locate_players(seen_uids)
        for tg in targets:
            mv = located.get(tg.unique_id)
            if mv is None:
                return fail_preflight("UID_NOT_FOUND_LIVE", f"UID {tg.unique_id} not found in live memory.")
            if not mv.rtti_valid or mv.unique_id != tg.unique_id:
                return fail_preflight("STALE_OR_INVALID_ADDR", f"UID {tg.unique_id} failed RTTI/UID check.")
            if mv.ca != tg.expected_old_ca or mv.pa != tg.expected_old_pa:
                return fail_preflight(
                    "CHANGED_SINCE_PREVIEW",
                    f"UID {tg.unique_id} changed since preview: live={mv.ca}/{mv.pa} vs expected={tg.expected_old_ca}/{tg.expected_old_pa}",
                )

        # 5. Controlled write execution with immediate readback & auto-rollback on mid-batch error
        applied_stack: list[tuple[CAWriteTarget, LivePlayerMemoryView]] = []
        item_results: list[CAWriteItemResult] = []
        attrs_ok = True
        failed_reason: str | None = None

        try:
            self.adapter.open_write_session(snap.pid)
            for tg in targets:
                mv = located[tg.unique_id]
                ok, reason = _write_single_player_safe(
                    self.adapter, mv.addr, tg.unique_id,
                    tg.expected_old_ca, tg.expected_old_pa,
                    tg.target_ca, tg.target_pa, mv.attrs_54, mode,
                )
                if ok:
                    applied_stack.append((tg, mv))
                    item_results.append(CAWriteItemResult(
                        tg.unique_id, tg.name, tg.expected_old_ca, tg.expected_old_pa,
                        tg.target_ca, tg.target_pa, "APPLIED", "verified_readback", mv.addr,
                    ))
                else:
                    if "attributes" in reason:
                        attrs_ok = False
                    failed_reason = f"UID {tg.unique_id}: {reason}"
                    item_results.append(CAWriteItemResult(
                        tg.unique_id, tg.name, tg.expected_old_ca, tg.expected_old_pa,
                        tg.expected_old_ca, tg.expected_old_pa, "FAILED", reason, mv.addr,
                    ))
                    break

            # If any target failed mid-batch, roll back all previously applied targets in reverse order!
            if failed_reason is not None:
                rb_ok_count = 0
                rb_fail_count = 0
                rb_items: list[CAWriteItemResult] = []
                for prev_tg, prev_mv in reversed(applied_stack):
                    rok, rmsg = _write_single_player_safe(
                        self.adapter, prev_mv.addr, prev_tg.unique_id,
                        prev_tg.target_ca, prev_tg.target_pa,
                        prev_tg.expected_old_ca, prev_tg.expected_old_pa,
                        prev_mv.attrs_54, mode,
                    )
                    if rok:
                        rb_ok_count += 1
                        rb_items.append(CAWriteItemResult(
                            prev_tg.unique_id, prev_tg.name, prev_tg.expected_old_ca, prev_tg.expected_old_pa,
                            prev_tg.expected_old_ca, prev_tg.expected_old_pa, "ROLLED_BACK", "auto_rollback_verified", prev_mv.addr,
                        ))
                    else:
                        rb_fail_count += 1
                        rb_items.append(CAWriteItemResult(
                            prev_tg.unique_id, prev_tg.name, prev_tg.expected_old_ca, prev_tg.expected_old_pa,
                            prev_tg.target_ca, prev_tg.target_pa, "FAILED", f"rollback_failed:{rmsg}", prev_mv.addr,
                        ))
                status = "FAILED_ROLLED_BACK" if rb_fail_count == 0 else "PARTIAL_ROLLBACK_FAILED"
                rec = CATransactionRecord(
                    tx_id=tx_id, created_at_utc=datetime.now(timezone.utc).isoformat(),
                    career_id=career_id, branch_id=branch_id, mode=mode.value,
                    season_year=season_year, period_key=period_key,
                    game_date=expected_game_date.isoformat(), session_token=expected_session_token,
                    status=status, verification_summary=f"Mid-batch failure ({failed_reason}); rolled_back={rb_ok_count}, rb_failed={rb_fail_count}",
                    items=[asdict(r) for r in rb_items], state_before=state_before_dict, state_after=state_before_dict,
                )
                self.journal.append(rec)
                return CAWriteReport(
                    tx_id=tx_id, status_code=status, message=rec.verification_summary, mode=mode,
                    requested_count=len(targets), applied_count=0, rolled_back_count=rb_ok_count,
                    failed_count=1 + rb_fail_count, attributes_unchanged_verified=attrs_ok,
                    state_committed=False, elapsed_seconds=round(time.perf_counter() - t0, 3),
                    items=rb_items,
                )
        finally:
            self.adapter.close()

        # 6. Commit CareerCAState ONLY from verified applied items (clone-and-swap on persist error)
        next_state = state.clone()
        for tg, _mv in applied_stack:
            if mode in (ExecutionMode.CA_ONLY, ExecutionMode.CA_AND_PA):
                ps = next_state.get_or_create(tg.unique_id)
                ps.ensure_season(season_year)
                dca = tg.target_ca - tg.expected_old_ca
                if dca > 0:
                    ps.pos_budget_used += dca
                elif dca < 0:
                    ps.neg_budget_used += (-dca)
                if tg.new_carry is not None:
                    ps.frac_carry = tg.new_carry
                ps.applied_period_keys.add(period_key)
                if tg.eval_minutes is not None:
                    ps.last_eval_minutes = tg.eval_minutes
                if tg.eval_rating is not None:
                    ps.last_eval_rating = tg.eval_rating
                ps.last_observed_ca = tg.expected_old_ca
                ps.last_mod_delta_ca = dca
                if dca != 0:
                    ps.last_write_date = expected_game_date

        try:
            if state_persist_fn is not None:
                state_persist_fn(next_state)
            # Commit into caller's in-memory state only after persistence succeeds
            state.players = next_state.players
        except Exception as exc:
            # Auto-rollback live memory so live CA/PA and CareerCAState never diverge!
            rb_ok_count = 0
            rb_fail_count = 0
            rb_items: list[CAWriteItemResult] = []
            try:
                self.adapter.open_write_session(snap.pid)
                for prev_tg, prev_mv in reversed(applied_stack):
                    rok, rmsg = _write_single_player_safe(
                        self.adapter, prev_mv.addr, prev_tg.unique_id,
                        prev_tg.target_ca, prev_tg.target_pa,
                        prev_tg.expected_old_ca, prev_tg.expected_old_pa,
                        prev_mv.attrs_54, mode,
                    )
                    if rok:
                        rb_ok_count += 1
                        rb_items.append(CAWriteItemResult(
                            prev_tg.unique_id, prev_tg.name, prev_tg.expected_old_ca, prev_tg.expected_old_pa,
                            prev_tg.expected_old_ca, prev_tg.expected_old_pa, "ROLLED_BACK", "state_persist_fail_auto_rollback", prev_mv.addr,
                        ))
                    else:
                        rb_fail_count += 1
                        rb_items.append(CAWriteItemResult(
                            prev_tg.unique_id, prev_tg.name, prev_tg.expected_old_ca, prev_tg.expected_old_pa,
                            prev_tg.target_ca, prev_tg.target_pa, "FAILED", f"state_persist_rollback_failed:{rmsg}", prev_mv.addr,
                        ))
            except Exception as rb_exc:
                rb_fail_count = max(1, len(applied_stack) - rb_ok_count)
                rb_items = list(item_results)
                exc = RuntimeError(f"{exc}; rollback_session_error={rb_exc}")
            finally:
                self.adapter.close()

            status = "STATE_COMMIT_FAILED_ROLLED_BACK" if rb_fail_count == 0 else "STATE_COMMIT_FAILED_ROLLBACK_PARTIAL"
            rec = CATransactionRecord(
                tx_id=tx_id, created_at_utc=datetime.now(timezone.utc).isoformat(),
                career_id=career_id, branch_id=branch_id, mode=mode.value,
                season_year=season_year, period_key=period_key,
                game_date=expected_game_date.isoformat(), session_token=expected_session_token,
                status=status,
                verification_summary=f"State persist failed ({exc}); live rollback_ok={rb_ok_count}, rollback_failed={rb_fail_count}",
                items=[asdict(r) for r in rb_items], state_before=state_before_dict, state_after=state_before_dict,
            )
            self.journal.append(rec)
            return CAWriteReport(
                tx_id=tx_id, status_code=status, message=rec.verification_summary, mode=mode,
                requested_count=len(targets), applied_count=0 if rb_fail_count == 0 else (len(applied_stack) - rb_ok_count),
                rolled_back_count=rb_ok_count, failed_count=rb_fail_count,
                attributes_unchanged_verified=attrs_ok, state_committed=False,
                elapsed_seconds=round(time.perf_counter() - t0, 3), items=rb_items,
            )

        rec = CATransactionRecord(
            tx_id=tx_id, created_at_utc=datetime.now(timezone.utc).isoformat(),
            career_id=career_id, branch_id=branch_id, mode=mode.value,
            season_year=season_year, period_key=period_key,
            game_date=expected_game_date.isoformat(), session_token=expected_session_token,
            status="APPLIED_VERIFIED",
            verification_summary=f"All {len(applied_stack)} targets applied and readback-verified.",
            items=[asdict(r) for r in item_results], state_before=state_before_dict, state_after=state.to_dict(),
        )
        self.journal.append(rec)
        return CAWriteReport(
            tx_id=tx_id, status_code="APPLIED_VERIFIED", message=rec.verification_summary, mode=mode,
            requested_count=len(targets), applied_count=len(applied_stack), rolled_back_count=0,
            failed_count=0, attributes_unchanged_verified=attrs_ok, state_committed=True,
            elapsed_seconds=round(time.perf_counter() - t0, 3), items=item_results,
        )

    def undo_transaction(
        self,
        *,
        tx_id: str,
        state: CareerCAState,
        state_persist_fn: Callable[[CareerCAState], None] | None = None,
    ) -> CAUndoReport:
        """Verified same-session Undo. Refuses blind overwrite if game date advanced or any player changed."""
        rec = self.journal.get(tx_id)
        if rec is None:
            return CAUndoReport(tx_id, "UNDO_REJECTED", "Transaction not found.", 0, 0, False)
        if rec.status != "APPLIED_VERIFIED":
            return CAUndoReport(tx_id, "UNDO_REJECTED", f"Transaction status {rec.status} is not undoable.", 0, 0, False)
        if state.career_id != rec.career_id:
            return CAUndoReport(tx_id, "UNDO_REJECTED", "Career ID mismatch.", 0, 0, False)

        snap = self.adapter.probe()
        if snap.status_code != "HAZIR" or snap.pid is None:
            return CAUndoReport(tx_id, "UNDO_REJECTED", f"FM27 not ready: {snap.status_code}", 0, 0, False)
        if snap.session_token != rec.session_token:
            return CAUndoReport(tx_id, "UNDO_REJECTED", "Session token changed; use pre-operation .fm backup instead.", 0, 0, False)
        if snap.game_date is None or snap.game_date.isoformat() != rec.game_date:
            return CAUndoReport(tx_id, "UNDO_REJECTED", f"Game date advanced ({snap.game_date} != {rec.game_date}); blind undo refused.", 0, 0, False)

        uids = {int(it["unique_id"]) for it in rec.items}
        located = self.adapter.locate_players(uids)
        # Verify EVERY player still matches applied CA/PA before writing a single byte
        for it in rec.items:
            uid = int(it["unique_id"])
            mv = located.get(uid)
            if mv is None or not mv.rtti_valid or mv.unique_id != uid:
                return CAUndoReport(tx_id, "UNDO_REJECTED", f"UID {uid} missing or invalid in live memory.", 0, 0, False)
            if mv.ca != int(it["applied_ca"]) or mv.pa != int(it["applied_pa"]):
                return CAUndoReport(
                    tx_id, "UNDO_REJECTED",
                    f"UID {uid} changed naturally since apply (live={mv.ca}/{mv.pa} vs applied={it['applied_ca']}/{it['applied_pa']}); blind undo refused.",
                    0, 0, False,
                )

        mode = ExecutionMode(rec.mode)
        restored = 0
        failed = 0
        out_items: list[CAWriteItemResult] = []
        try:
            self.adapter.open_write_session(snap.pid)
            for it in rec.items:
                uid = int(it["unique_id"])
                mv = located[uid]
                ok, reason = _write_single_player_safe(
                    self.adapter, mv.addr, uid,
                    int(it["applied_ca"]), int(it["applied_pa"]),
                    int(it["old_ca"]), int(it["old_pa"]),
                    mv.attrs_54, mode,
                )
                if ok:
                    restored += 1
                    out_items.append(CAWriteItemResult(uid, it["name"], int(it["applied_ca"]), int(it["applied_pa"]), int(it["old_ca"]), int(it["old_pa"]), "ROLLED_BACK", "undo_verified", mv.addr))
                else:
                    failed += 1
                    out_items.append(CAWriteItemResult(uid, it["name"], int(it["applied_ca"]), int(it["applied_pa"]), int(it["applied_ca"]), int(it["applied_pa"]), "FAILED", reason, mv.addr))
        finally:
            self.adapter.close()

        if failed > 0:
            self.journal.update_status(tx_id, "UNDO_PARTIAL_FAILED", f"Undo partial: restored={restored}, failed={failed}")
            return CAUndoReport(tx_id, "UNDO_PARTIAL_FAILED", f"Restored {restored}, failed {failed}.", restored, failed, False, out_items)

        restored_state = CareerCAState.from_dict(rec.state_before)
        if state_persist_fn is not None:
            state_persist_fn(restored_state)
        state.players = restored_state.players
        self.journal.update_status(tx_id, "UNDONE", f"Undo verified ({restored} players) & state restored.", state.to_dict())
        return CAUndoReport(tx_id, "UNDONE", f"Undo verified for {restored} players; state & budgets restored.", restored, 0, True, out_items)
