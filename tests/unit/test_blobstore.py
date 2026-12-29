"""Blob store: concurrent writers must not corrupt each other's blobs.

The store is content-addressed, so two writers putting the same bytes are the normal
case, not an edge case. The original code wrote every blob through one shared
``<digest>.tmp`` next to its target, so concurrent writers of identical content raced on
that single file: whoever renamed second published a truncated body under the address of
the complete one. A silent corruption of a replay artefact -- the read still succeeds and
the digest still looks valid.
"""

from __future__ import annotations

import threading

import pytest
from studio_core.hashing import blob_sha256
from studio_db.blobstore import BlobStore


def test_concurrent_writers_of_identical_content_do_not_corrupt_it(tmp_path) -> None:
    """Every racing writer must end with the full bytes at the digest address.

    A shared temp file let one writer rename another's partially-written inode into
    place. With a unique temp per write, the publish step is always a complete file.
    """
    data = b"x" * (512 * 1024)  # big enough that a torn write is observable
    digest = blob_sha256(data)
    store = BlobStore(tmp_path)

    errors: list[BaseException] = []
    barrier = threading.Barrier(8)

    def worker() -> None:
        try:
            barrier.wait(timeout=10)
            store.put_bytes(data)
        except BaseException as exc:  # pragma: no cover - surfaced via assertion below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors, errors
    assert store.read_bytes(digest) == data


def test_no_temp_files_are_left_behind(tmp_path) -> None:
    """A publish that succeeded must not leave its scratch file in the tree."""
    store = BlobStore(tmp_path)
    store.put_bytes(b"hello")
    leftovers = [p for p in tmp_path.rglob("*") if p.is_file() and p.suffix == ".tmp"]
    assert leftovers == []


@pytest.mark.parametrize(
    "digest",
    [
        "../../etc/passwd",
        "/etc/passwd",
        "abc",
        "g" * 64,  # right length, not hex
        "A" * 64,  # uppercase is not the canonical form written by the hasher
        "",
        "0" * 63 + "\n",
    ],
)
def test_malformed_digest_is_refused(tmp_path, digest: str) -> None:
    """A digest is a path component; a bad one must not be joined to the root.

    Digests reach this module from callers and from stored rows. Treating one as a
    trusted path segment turns a database value into arbitrary filesystem access.
    """
    store = BlobStore(tmp_path)
    with pytest.raises(ValueError, match="not a content digest"):
        store.read_bytes(digest)
    with pytest.raises(ValueError, match="not a content digest"):
        store.key_for(digest)


def test_path_traversal_digest_cannot_escape_the_root(tmp_path) -> None:
    """The concrete exploit the validation prevents, asserted on its own."""
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    root = tmp_path / "blobs"
    store = BlobStore(root)
    with pytest.raises(ValueError):
        store.read_bytes("../outside.txt")
    assert outside.read_bytes() == b"secret"  # untouched


def test_round_trip_reads_what_was_written(tmp_path) -> None:
    store = BlobStore(tmp_path)
    digest = store.put_bytes(b"round trip")
    assert store.read_bytes(digest) == b"round trip"
    assert store.key_for(digest).endswith(digest)
