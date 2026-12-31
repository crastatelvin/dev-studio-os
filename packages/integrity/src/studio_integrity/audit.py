"""Append-only, hash-chained audit ledger (DS-09).

Every row commits to its predecessor, so any edit to history breaks the chain from the
edit onward. The chain alone cannot detect wholesale truncation -- an attacker who
deletes the tail leaves a valid chain -- which is why :func:`write_anchor` periodically
checkpoints the head to a signed file outside the database (DECISIONS D-09).
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.hashing import GENESIS, chain_row_hash, hmac_sign, hmac_verify
from studio_db.base import utcnow
from studio_db.models import AuditAnchor, AuditLog


@dataclasses.dataclass(frozen=True, slots=True)
class ChainHead:
    """The current tip of the chain."""

    seq: int
    row_hash: str

    @property
    def empty(self) -> bool:
        return self.seq == 0 and self.row_hash == GENESIS


@dataclasses.dataclass(frozen=True, slots=True)
class Ledger:
    """Write/verify facade over ``audit_log``."""

    session: AsyncSession

    async def head(self) -> ChainHead:
        """Read the newest row. Called inside the caller's transaction."""
        row = await self.session.scalar(select(AuditLog).order_by(AuditLog.seq.desc()).limit(1))
        if row is None:
            return ChainHead(seq=0, row_hash=GENESIS)
        return ChainHead(seq=row.seq, row_hash=row.row_hash)

    async def append(
        self,
        event: str,
        actor: str,
        payload: Mapping[str, Any] | None = None,
        *,
        ticket_id: str | None = None,
        ts: dt.datetime | None = None,
    ) -> AuditLog:
        """Append one row, chaining it to the current head.

        The head must be read inside the same transaction as the insert; a concurrent
        writer would otherwise build two rows on the same predecessor.

        The head read is deliberately autoflush-free. Without that, reading the head
        first pushes any pending (uncommitted) change to the database -- including a
        ticket status change -- before this row exists to justify it, which the status
        guard correctly refuses. Suppressing the flush keeps the status change and its
        audit row in one atomic flush.

        Concurrent writers may race on ``seq`` (two read the same head). On a UNIQUE
        constraint failure we roll back, re-read head, recompute the hash, and retry.
        """
        max_retries = 10
        for attempt in range(max_retries):
            savepoint = f"studio_audit_{attempt}"
            with self.session.no_autoflush:
                await self.session.execute(text(f"SAVEPOINT {savepoint}"))
            try:
                with self.session.no_autoflush:
                    head = await self.head()
                body = dict(payload or {})
                moment = ts or utcnow()
                # The timestamp is hashed in canonical string form stored *in the payload*.
                # A database column would lose the timezone and microseconds on some drivers,
                # making an untampered chain fail verification after a round trip.
                stamp = moment.astimezone(dt.UTC).isoformat(timespec="microseconds")
                body["_ts"] = stamp
                row_hash = chain_row_hash(
                    seq=head.seq + 1,
                    prev_hash=head.row_hash,
                    ticket_id=ticket_id,
                    event=event,
                    actor=actor,
                    payload=body,
                )
                row = AuditLog(
                    seq=head.seq + 1,
                    ticket_id=ticket_id,
                    event=event,
                    actor=actor,
                    payload=body,
                    prev_hash=head.row_hash,
                    row_hash=row_hash,
                    ts=moment,
                )
                self.session.add(row)
                await self.session.flush()
                with self.session.no_autoflush:
                    await self.session.execute(text(f"RELEASE SAVEPOINT {savepoint}"))
                return row
            except IntegrityError:
                with self.session.no_autoflush:
                    await self.session.execute(text(f"ROLLBACK TO SAVEPOINT {savepoint}"))
                if attempt == max_retries - 1:
                    raise
                await asyncio.sleep(0.001 * (attempt + 1))
        raise RuntimeError("unreachable")

    async def verify(self, *, stop_at: int | None = None) -> tuple[bool, int | None]:
        """Recompute the whole chain.

        Returns ``(ok, first_bad_seq)``. A non-``None`` second element identifies the
        first row whose stored hash no longer matches its content or predecessor.
        """
        rows = list(
            (await self.session.scalars(select(AuditLog).order_by(AuditLog.seq.asc()))).all()
        )
        prev = GENESIS
        expected_seq = 1
        for row in rows:
            if row.seq != expected_seq:
                return False, expected_seq
            expected = chain_row_hash(
                seq=row.seq,
                prev_hash=prev,
                ticket_id=row.ticket_id,
                event=row.event,
                actor=row.actor,
                payload=dict(row.payload),
            )
            if expected != row.row_hash:
                return False, row.seq
            if row.prev_hash != prev:
                return False, row.seq
            prev = row.row_hash
            expected_seq += 1
            if stop_at is not None and row.seq >= stop_at:
                break
        return True, None

    async def rows_for_ticket(self, ticket_id: str) -> Sequence[AuditLog]:
        return (
            await self.session.scalars(
                select(AuditLog).where(AuditLog.ticket_id == ticket_id).order_by(AuditLog.seq.asc())
            )
        ).all()


def anchor_payload(seq: int, row_hash: str) -> bytes:
    """Canonical bytes that get signed. Stable across processes and versions."""
    return json.dumps(
        {"seq": seq, "row_hash": row_hash, "prefix": "studio-anchor-v1"},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


async def write_anchor(
    session: AsyncSession,
    secret: bytes,
    *,
    anchor_dir: Path | None = None,
) -> AuditAnchor:
    """Checkpoint the chain head to a signed file plus a database row.

    The file is the authority: it is written before the row, so a crash leaves an
    unrecorded anchor (harmless) rather than a recorded anchor with no proof.
    """
    ledger = Ledger(session)
    head = await ledger.head()
    if head.empty:
        raise ValueError("cannot anchor an empty audit chain")

    signature = hmac_sign(secret, anchor_payload(head.seq, head.row_hash))
    stored_path: str | None = None
    if anchor_dir is not None:
        stored_path = await asyncio.to_thread(
            _write_anchor_file, anchor_dir, head.seq, head.row_hash, signature
        )

    anchor = AuditAnchor(
        seq=head.seq, row_hash=head.row_hash, signature=signature, anchor_path=stored_path
    )
    session.add(anchor)
    await session.flush()
    return anchor


async def verify_against_anchor(
    session: AsyncSession,
    secret: bytes,
    *,
    anchor_dir: Path | None = None,
) -> tuple[bool, str]:
    """Verify the database chain *and* prove the chain was not truncated.

    Returns ``(ok, detail)`` where ``detail`` explains the first failure.

    Two independent records guard against truncation: the newest ``AuditAnchor`` row and
    the signed anchor files on disk. Checking only the row means an attacker who deletes
    the database's tail *and* the anchor rows leaves a chain that verifies against
    nothing; the files exist precisely so that one of the two survives a compromise of
    the other. An anchor that cannot be cross-checked is therefore a failure, not a
    pass -- a verifier that returns True when its evidence is missing is reporting
    "nothing went wrong" when the truthful answer is "I cannot tell".
    """
    ledger = Ledger(session)
    ok, bad_seq = await ledger.verify()
    if not ok:
        return False, f"chain broken at seq {bad_seq}"

    anchor = await session.scalar(select(AuditAnchor).order_by(AuditAnchor.seq.desc()).limit(1))
    if anchor is None:
        # No row proves nothing about the files, which may still exist and disagree.
        if anchor_dir is not None:
            highest = await asyncio.to_thread(_highest_anchor_file, anchor_dir)
            if highest is not None:
                return False, (
                    f"anchor files exist up to seq {highest} but no anchor row remains "
                    "(audit_anchor was wiped?)"
                )
        return True, "no anchors exist yet; chain is internally consistent"

    expected = hmac_sign(secret, anchor_payload(anchor.seq, anchor.row_hash))
    if not hmac_verify(secret, anchor_payload(anchor.seq, anchor.row_hash), anchor.signature):
        return False, f"anchor at seq {anchor.seq} has an invalid signature"

    row = await session.scalar(select(AuditLog).where(AuditLog.seq == anchor.seq))
    if row is None:
        return False, f"anchored history is missing: seq {anchor.seq} not found (truncation?)"
    if row.row_hash != anchor.row_hash:
        return False, f"anchored row {anchor.seq} was rewritten"

    head = await ledger.head()
    if head.seq < anchor.seq:
        return False, f"chain was truncated: head {head.seq} < anchored {anchor.seq}"

    if anchor_dir is not None:
        # The directory is the evidence store. If the operator configured one, an anchor
        # that is not in it means the evidence was removed -- pass only when nothing was
        # ever anchored to disk and nothing is there to contradict that.
        highest = await asyncio.to_thread(_highest_anchor_file, anchor_dir)
        if highest is not None and highest > anchor.seq:
            return False, (
                f"anchor file at seq {highest} is newer than the newest anchor row "
                f"({anchor.seq}); anchor rows were removed (truncation?)"
            )
        if anchor.anchor_path:
            exists, on_disk_signature, dir_exists = await asyncio.to_thread(
                _read_anchor_file, Path(anchor.anchor_path)
            )
            if not exists:
                # A recorded path with no file is a deleted checkpoint, whether or not
                # the directory survived. Treating it as acceptable made deleting the
                # signed evidence a way to disable truncation detection.
                where = "directory missing" if not dir_exists else "file missing"
                return False, (
                    f"anchor file for seq {anchor.seq} is gone ({where}); the signed "
                    "checkpoint was removed"
                )
            if on_disk_signature != expected:
                return False, "on-disk anchor disagrees with the database anchor"

    return True, f"verified {head.seq} rows against anchor {anchor.seq}"


_ANCHOR_FILE = re.compile(r"^anchor-(\d{10})\.json$")


@dataclasses.dataclass(frozen=True, slots=True)
class Verification:
    """The result of verifying the chain of record, and how far that went.

    ``anchored`` is the part that matters to a caller making a decision: a chain that is
    internally consistent but has never been checkpointed cannot prove it was not
    truncated, so reporting a bare ``ok: true`` for it overstates the evidence.
    """

    ok: bool
    anchored: bool
    detail: str
    first_bad_seq: int | None = None


async def verify_chain_of_record(
    session: AsyncSession,
    *,
    secret: bytes | None,
    anchor_dir: Path | None = None,
) -> Verification:
    """The one entry point callers should use to answer "is the ledger trustworthy?".

    Every caller previously reached for :meth:`Ledger.verify`, which recomputes the
    chain and stops there. That check is circular by construction: it asks whether the
    rows agree with each other, so an attacker who deletes the tail -- rows *and* anchor
    rows -- leaves a shorter chain that verifies perfectly. The anchor is the external
    evidence that makes truncation visible, so verification has to consult it.

    Without a signing key the anchor cannot be checked. That is reported as a failure
    rather than downgraded to success: an integrity check that answers "fine" when it
    could not look is worse than no check, because callers cannot tell the two apart.
    The message names the missing setting so the fix is obvious.
    """
    if secret is None:
        return Verification(
            ok=False,
            anchored=False,
            detail=(
                "audit_chain_key is not configured (set STUDIO_AUDIT_CHAIN_KEY); "
                "anchor signatures cannot be verified, so the ledger is unverified"
            ),
        )

    ok, detail = await verify_against_anchor(session, secret, anchor_dir=anchor_dir)
    anchored = ok and await _has_anchor(session)
    first_bad = None
    if not ok:
        # Only pay for the row walk when the result is a failure and the caller wants to
        # know *where*; the anchor path already walked the chain once.
        _ok, first_bad = await Ledger(session).verify()
    return Verification(ok=ok, anchored=anchored, detail=detail, first_bad_seq=first_bad)


async def _has_anchor(session: AsyncSession) -> bool:
    anchor = await session.scalar(select(AuditAnchor.id).limit(1))
    return anchor is not None


def _highest_anchor_file(anchor_dir: Path) -> int | None:
    """The highest seq present in ``anchor_dir``, or ``None`` if there are no files.

    The filenames are the index: they are written by this module and read back only to
    answer "how far was this chain ever checkpointed". Parsing the name avoids opening
    every file just to count them.
    """
    if not anchor_dir.exists():
        return None
    highest: int | None = None
    for path in anchor_dir.iterdir():
        match = _ANCHOR_FILE.match(path.name)
        if match is None:
            continue
        seq = int(match.group(1))
        if highest is None or seq > highest:
            highest = seq
    return highest


def _write_anchor_file(anchor_dir: Path, seq: int, row_hash: str, signature: str) -> str:
    """Sync helper; called through :func:`asyncio.to_thread` so the loop never blocks."""
    anchor_dir.mkdir(parents=True, exist_ok=True)
    path = anchor_dir / f"anchor-{seq:010d}.json"
    path.write_text(
        json.dumps(
            {
                "seq": seq,
                "row_hash": row_hash,
                "signature": signature,
                "written_at": utcnow().isoformat(),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    return str(path)


def _read_anchor_file(path: Path) -> tuple[bool, str | None, bool]:
    """Return ``(exists, signature, parent_dir_exists)`` for on-disk verification."""
    if not path.exists():
        return False, None, path.parent.exists()
    data = json.loads(path.read_text())
    return True, data.get("signature"), True
