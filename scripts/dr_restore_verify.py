"""Restore a SQLite control-plane backup into a fresh directory and verify the ledger.

Usage: uv run python scripts/dr_restore_verify.py <source.db> <restore-dir>
The source DB must be quiescent (the caller stops the API/worker first).
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

from studio_db import Database
from studio_integrity.audit import verify_chain_of_record


def restore(source: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / source.name
    source_conn = sqlite3.connect(source)
    try:
        target_conn = sqlite3.connect(target)
        try:
            source_conn.backup(target_conn)
        finally:
            target_conn.close()
    finally:
        source_conn.close()
    return target


async def verify(db_path: Path, secret: bytes, anchor_dir: Path | None = None) -> bool:
    database = Database(f"sqlite+aiosqlite:///{db_path}")
    try:
        async with database.session() as session:
            result = await verify_chain_of_record(session, secret=secret, anchor_dir=anchor_dir)
            print(f"ok={result.ok} anchored={result.anchored} detail={result.detail}")
            return result.ok
    finally:
        await database.close()


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    source = Path(argv[1])
    destination = Path(argv[2])
    target = restore(source, destination)
    secret = (os.environ.get("STUDIO_AUDIT_CHAIN_KEY") or "").encode()
    ok = asyncio.run(verify(target, secret))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
