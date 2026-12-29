"""The audit chain must detect every class of tampering we can perform."""

from __future__ import annotations

import asyncio
import pathlib

import pytest
from sqlalchemy import update
from studio_db import AuditLog, Database, sqlite_memory
from studio_integrity import Ledger, verify_against_anchor, write_anchor

SECRET = b"test-secret-key"


@pytest.fixture
async def db():
    database = await sqlite_memory()
    yield database
    await database.close()


async def test_starts_with_genesis(db: Database) -> None:
    async with db.session() as s:
        head = await Ledger(s).head()
    assert head.seq == 0
    assert head.empty


async def test_chain_links_and_verifies(db: Database) -> None:
    async with db.session() as s:
        ledger = Ledger(s)
        for i in range(5):
            await ledger.append("ticket.transition", "architect", {"i": i}, ticket_id="t1")
    async with db.session() as s:
        ok, bad = await Ledger(s).verify()
        head = await Ledger(s).head()
    assert ok, f"chain should verify, failed at {bad}"
    assert head.seq == 5


async def test_payload_edit_is_detected(db: Database) -> None:
    async with db.session() as s:
        await Ledger(s).append("a", "x", {"v": 1}, ticket_id="t1")
        await Ledger(s).append("b", "x", {"v": 2}, ticket_id="t1")
    async with db.session() as s:
        await s.execute(update(AuditLog).where(AuditLog.seq == 2).values(payload={"v": 999}))
    async with db.session() as s:
        ok, bad = await Ledger(s).verify()
    assert not ok
    assert bad == 2


async def test_deleted_middle_row_is_detected(db: Database) -> None:
    async with db.session() as s:
        for i in range(4):
            await Ledger(s).append("e", "x", {"i": i}, ticket_id="t1")
    async with db.session() as s:
        await s.execute(__import__("sqlalchemy").text("DELETE FROM audit_log WHERE seq = 2"))
    async with db.session() as s:
        ok, bad = await Ledger(s).verify()
    assert not ok
    assert bad == 2


async def test_truncation_detected_by_anchor(db: Database, tmp_path) -> None:
    async with db.session() as s:
        for i in range(3):
            await Ledger(s).append("e", "x", {"i": i}, ticket_id="t1")
        await write_anchor(s, SECRET, anchor_dir=tmp_path)
    async with db.session() as s:
        await s.execute(__import__("sqlalchemy").text("DELETE FROM audit_log WHERE seq = 3"))
    async with db.session() as s:
        ok, detail = await verify_against_anchor(s, SECRET, anchor_dir=tmp_path)
    assert not ok
    assert "truncat" in detail.lower()


async def test_anchor_file_is_written_and_signed(db: Database, tmp_path) -> None:
    async with db.session() as s:
        await Ledger(s).append("e", "x", {}, ticket_id="t1")
        anchor = await write_anchor(s, SECRET, anchor_dir=tmp_path)
    assert anchor.signature
    assert anchor.anchor_path is not None
    import json
    import pathlib

    payload = json.loads(await asyncio.to_thread(pathlib.Path(anchor.anchor_path).read_text))
    assert payload["row_hash"] == anchor.row_hash
    assert payload["seq"] == anchor.seq


async def test_fresh_chain_with_anchor_verifies(db: Database, tmp_path) -> None:
    async with db.session() as s:
        await Ledger(s).append("e", "x", {}, ticket_id="t1")
        await write_anchor(s, SECRET, anchor_dir=tmp_path)
    async with db.session() as s:
        ok, detail = await verify_against_anchor(s, SECRET, anchor_dir=tmp_path)
    assert ok, detail


async def test_deleted_anchor_file_is_detected(db: Database, tmp_path) -> None:
    """Deleting the signed checkpoint must not read as "nothing to check".

    Verification used to return ``True`` when the anchor row pointed at a file that no
    longer existed (and also when the whole directory was gone). That made removing the
    evidence the cheapest way to disable truncation detection, and it reported success
    while doing so.
    """
    async with db.session() as s:
        await Ledger(s).append("e", "x", {}, ticket_id="t1")
        anchor = await write_anchor(s, SECRET, anchor_dir=tmp_path)
    assert anchor.anchor_path is not None
    await asyncio.to_thread(pathlib.Path(anchor.anchor_path).unlink)

    async with db.session() as s:
        ok, detail = await verify_against_anchor(s, SECRET, anchor_dir=tmp_path)
    assert not ok
    assert "gone" in detail


async def test_wiped_anchor_rows_are_detected_from_the_files(db: Database, tmp_path) -> None:
    """Rows deleted while the signed files survive is still trimmable history.

    The check used to consult only the newest ``AuditAnchor`` row, so an attacker who
    truncated the audit log *and* deleted the anchor rows left a shorter chain with no
    anchor at all -- which verified as "no anchors exist yet". The files are the second
    copy of that fact, and they outlive a database compromise.
    """
    async with db.session() as s:
        for i in range(3):
            await Ledger(s).append("e", "x", {"i": i}, ticket_id="t1")
        await write_anchor(s, SECRET, anchor_dir=tmp_path)

    async with db.session() as s:
        await s.execute(__import__("sqlalchemy").text("DELETE FROM audit_anchor"))

    async with db.session() as s:
        ok, detail = await verify_against_anchor(s, SECRET, anchor_dir=tmp_path)
    assert not ok
    assert "anchor row" in detail.lower()


async def test_seq_assigned_to_row_matches_the_hashed_seq(db: Database) -> None:
    """The stored seq must be the one the row hash commits to.

    ``row_hash`` commits to ``seq``, but the column was left to autoincrement. After the
    tail was deleted, SQLite reused the freed rowid, so the row was stored under a seq
    that disagreed with its own hash -- a chain that fails verification forever with no
    attacker involved.
    """
    async with db.session() as s:
        for i in range(3):
            await Ledger(s).append("e", "x", {"i": i}, ticket_id="t1")
    async with db.session() as s:
        await s.execute(__import__("sqlalchemy").text("DELETE FROM audit_log WHERE seq = 3"))

    async with db.session() as s:
        row = await Ledger(s).append("after-truncation", "x", {"i": 9}, ticket_id="t1")
        stored_seq = row.seq
    async with db.session() as s:
        ok, bad = await Ledger(s).verify()
    assert ok, f"chain broke at seq {bad}"
    # And the row is at the sequence the chain expects, not a reused rowid.
    assert stored_seq == 3
