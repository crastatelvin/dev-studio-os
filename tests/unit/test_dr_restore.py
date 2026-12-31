"""D-5.7: a fresh restore preserves the hash-chained audit ledger."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from studio_db import Database, Repository
from studio_integrity.audit import Ledger, verify_chain_of_record, write_anchor
from studio_orchestrator.tickets import TicketService

pytestmark = pytest.mark.unit


async def test_restored_database_verifies_intact_audit_chain(tmp_path: Path) -> None:
    secret = b"dr-restore-chain-key"
    anchors = tmp_path / "anchors"
    source = tmp_path / "source.db"
    database = Database(f"sqlite+aiosqlite:///{source}")
    try:
        await database.create_all()
        async with database.session() as session:
            repo = Repository(name="dr-demo", local_path="/tmp/dr-demo")
            session.add(repo)
            await session.flush()
            await TicketService(session).create(repo_id=repo.id, title="DR ticket")
            await write_anchor(session, secret, anchor_dir=anchors)
    finally:
        await database.close()

    restore_dir = tmp_path / "fresh-namespace"
    restore_dir.mkdir()
    restored = restore_dir / "source.db"
    shutil.copy2(source, restored)
    shutil.copytree(anchors, restore_dir / "anchors")

    restored_db = Database(f"sqlite+aiosqlite:///{restored}")
    try:
        async with restored_db.session() as session:
            result = await verify_chain_of_record(
                session, secret=secret, anchor_dir=restore_dir / "anchors"
            )
            assert result.ok, result.detail
            assert await Ledger(session).verify() == (True, None)
    finally:
        await restored_db.close()
