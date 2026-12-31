"""Content-addressed storage for anything a stage run needs to be replayable.

A stage run records a hash of its prompt and response rather than the text itself, so
the same prompt sent in a hundred tickets is stored once and a run can be replayed
exactly. This module is the writer that makes those hashes mean something.

Blobs are written to disk before the row that points at them. An orphaned file costs
disk and is harmless; a row pointing at a missing file is a broken replay, which is the
failure that matters. Re-putting existing content is a no-op rather than an error: two
tickets asking the same question must not collide on the primary key.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.hashing import blob_sha256

from studio_db.models import Blob

# Text from a repository or a model is attacker-influenced by construction, so it is
# marked untrusted unless the caller says otherwise. The UI must not render it as HTML.
DEFAULT_MEDIA_TYPE = "text/plain; charset=utf-8"

# A digest is a path component, so it is validated before it is ever joined to the root.
# Without this, a digest of ``../../etc/passwd`` reads and writes outside the blob store:
# the value arrives from callers and from stored rows, neither of which is trusted.
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def _validate_digest(digest: str) -> str:
    if not _DIGEST.match(digest):
        raise ValueError(f"not a content digest: {digest!r}")
    return digest


def _path_for(root: Path, digest: str) -> Path:
    """Shard on the first two hex characters.

    Thousands of blobs in one directory makes every lookup a directory scan on some
    filesystems; two levels of 256 keeps the fan-out flat.
    """
    return root / _validate_digest(digest)[:2] / digest[2:4] / digest


class BlobStore:
    """Writes content-addressed blobs and their metadata rows."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def key_for(self, digest: str) -> str:
        return str(_path_for(self.root, digest))

    def put_bytes(self, data: bytes, *, media_type: str = DEFAULT_MEDIA_TYPE) -> str:
        """Write bytes to disk and return their digest.

        Deliberately synchronous: it is a local file write, and pretending otherwise
        would push the blocking work into the event loop later anyway.
        """
        digest = blob_sha256(data)
        path = _path_for(self.root, digest)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            # Write beside the target, then rename: a reader never sees a half-written
            # blob at its final address, even if the process dies mid-write.
            #
            # The temp name must be unique per *write*, not per digest. Two writers that
            # put the same content concurrently shared one ``<digest>.tmp``: writer A
            # finished its write while writer B was still filling the same file, then
            # renamed B's half-written inode into place -- a truncated blob stored under
            # the address of the full one, i.e. silent corruption of a replay artefact.
            fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{digest}.", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    # Durability before publication: a rename can survive a crash that
                    # the file contents do not, leaving an empty blob at a real address.
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, path)
            except BaseException:
                # Leave no debris behind on failure; the rename is the publish step.
                tmp = Path(tmp_name)
                if tmp.exists():
                    tmp.unlink()
                raise
        return digest

    def read_bytes(self, digest: str) -> bytes:
        return _path_for(self.root, digest).read_bytes()

    async def put_text(
        self,
        session: AsyncSession,
        text: str,
        *,
        media_type: str = DEFAULT_MEDIA_TYPE,
        untrusted: bool = True,
    ) -> str:
        """Store text and its metadata row, returning the content address."""
        data = text.encode("utf-8")
        digest = self.put_bytes(data, media_type=media_type)

        existing = await session.scalar(select(Blob).where(Blob.sha256 == digest))
        if existing is None:
            session.add(
                Blob(
                    sha256=digest,
                    size_bytes=len(data),
                    media_type=media_type,
                    backend="local",
                    key=self.key_for(digest),
                    ref_count=1,
                    untrusted=untrusted,
                )
            )
        else:
            # Every additional reference is what lets a future GC know the blob is
            # still needed; the bytes were deduplicated above.
            existing.ref_count += 1
        await session.flush()
        return digest

    async def put_binary(
        self,
        session: AsyncSession,
        data: bytes,
        *,
        media_type: str,
        untrusted: bool = True,
    ) -> str:
        """Store binary bytes (for example PNG evidence) and its metadata row."""
        digest = self.put_bytes(data, media_type=media_type)
        existing = await session.scalar(select(Blob).where(Blob.sha256 == digest))
        if existing is None:
            session.add(
                Blob(
                    sha256=digest,
                    size_bytes=len(data),
                    media_type=media_type,
                    backend="local",
                    key=self.key_for(digest),
                    ref_count=1,
                    untrusted=untrusted,
                )
            )
        else:
            existing.ref_count += 1
        await session.flush()
        return digest

    async def get_text(self, session: AsyncSession, digest: str) -> str:
        """Read text back, refusing a digest with no metadata row.

        Reading the file alone would happily return content whose row was deleted,
        which is exactly the inconsistency content addressing is meant to rule out.
        """
        blob = await session.scalar(select(Blob).where(Blob.sha256 == digest))
        if blob is None:
            raise KeyError(f"no blob row for {digest}")
        return self.read_bytes(digest).decode("utf-8")


__all__ = ["BlobStore", "DEFAULT_MEDIA_TYPE"]
