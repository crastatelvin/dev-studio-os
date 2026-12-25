"""Deterministic hashing primitives.

Two hashing concerns live here and they are deliberately different:

* :func:`blob_sha256` -- content addressability (blob store, patches). Plain SHA-256.
* :func:`sealed_manifest_hash` / :func:`chain_row_hash` -- integrity proofs. Domain
  separated with a versioned prefix so a blob hash can never be mistaken for a seal.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Final

SEAL_PREFIX: Final = "studio-seal-v1"
CHAIN_PREFIX: Final = "studio-chain-v1"
GENESIS: Final = "0" * 64

# --- error normalisation (DECISIONS D-07) -------------------------------------

_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_HEX_RE = re.compile(r"\b[0-9a-fA-F]{8,}\b")
_ISO_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b")
_ADDR_RE = re.compile(r"\b0x[0-9a-fA-F]+\b")
_DUR_RE = re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|us|µs|ns|s|sec|secs|seconds)\b")
_TMP_RE = re.compile(r"/(?:tmp|var/folders)/[^\s:]+")
_NUM_RE = re.compile(r"\b\d{3,}\b")


def _strip_paths(text: str) -> str:
    """Reduce absolute paths to their basename so scratch dirs do not change the hash."""
    return re.sub(r"(?<![\w.])/(?:[\w.\-]+/)+([\w.\-]+)", r"\1", text)


def normalize_error(text: str) -> str:
    """Normalise a traceback/error blob so the same root cause hashes identically.

    Order matters: paths first (they contain digits and hex), then the volatile
    tokens, then whitespace. Numbers under three digits are kept -- they are usually
    line numbers near a real signal and help distinguish genuinely different frames.
    """
    s = unicodedata.normalize("NFKC", text)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = _TMP_RE.sub("<tmp>", s)
    s = _strip_paths(s)
    s = _UUID_RE.sub("<uuid>", s)
    s = _ISO_RE.sub("<ts>", s)
    s = _ADDR_RE.sub("<addr>", s)
    s = _DUR_RE.sub("<dur>", s)
    s = _HEX_RE.sub("<hex>", s)
    s = _NUM_RE.sub("N", s)
    lines = [ln.rstrip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def error_hash(text: str) -> str:
    """Stable identity of an error class, for dedupe and retry policy."""
    return blob_sha256(normalize_error(text).encode("utf-8"))


# --- content addressing --------------------------------------------------------


def blob_sha256(data: bytes) -> str:
    """Content address for the blob store and patch files."""
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: str) -> str:
    """Hash a file without loading it entirely into memory."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: object) -> bytes:
    """Byte-stable JSON: sorted keys, no spaces, UTF-8. Used inside every hash."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def sealed_manifest_hash(files: Mapping[str, str]) -> str:
    """Hash a ``{relative_path: file_sha256}`` manifest.

    The relative path is part of the hashed payload, so renaming a sealed test changes
    the seal even when the bytes are identical.
    """
    payload = {"prefix": SEAL_PREFIX, "files": dict(sorted(files.items()))}
    return blob_sha256(canonical_json(payload))


def chain_row_hash(
    *,
    seq: int,
    prev_hash: str,
    ticket_id: str | None,
    event: str,
    actor: str,
    payload: Mapping[str, object],
) -> str:
    """Hash of one audit row, chained to its predecessor."""
    body = {
        "prefix": CHAIN_PREFIX,
        "seq": seq,
        "prev_hash": prev_hash,
        "ticket_id": ticket_id,
        "event": event,
        "actor": actor,
        "payload": dict(payload),
    }
    return blob_sha256(canonical_json(body))


def hmac_sign(secret: bytes, message: bytes) -> str:
    """Detached HMAC-SHA256, hex encoded. Used for external audit anchors."""
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def hmac_verify(secret: bytes, message: bytes, signature: str) -> bool:
    """Constant-time signature check."""
    return hmac.compare_digest(hmac_sign(secret, message), signature)


def digest_lines(lines: Iterable[str]) -> str:
    """Hash a stream of text lines (check output, prompt bodies)."""
    h = hashlib.sha256()
    for line in lines:
        h.update(line.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def short(h: str, n: int = 12) -> str:
    """Abbreviate a hash for display without losing uniqueness in practice."""
    return h[:n]
