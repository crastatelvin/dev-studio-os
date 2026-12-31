"""pgvector semantic symbol search alongside the Tree-sitter AST map (D-5.1).

The AST map gives exact file/line/signature facts. This module adds a vector index over
those symbols so an Agent can retrieve the symbols most likely related to a ticket's
wording. Embeddings are deterministic hashed token vectors: no external embedding API is
required for the local proof, while the Postgres path uses the real pgvector ``<=>``
cosine operator and indexable ``vector(64)`` column.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from studio_db.base import new_id
from studio_db.models import EMBEDDING_DIM, SymbolEmbedding

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


class SymbolLike(Protocol):
    name: str
    kind: str
    signature: str
    file: str
    line: int


@dataclass(frozen=True, slots=True)
class SymbolMatch:
    """One vector-search hit, ordered by descending cosine similarity."""

    symbol_key: str
    name: str
    kind: str
    file: str
    line: int
    signature: str
    score: float


def embed_text(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic feature-hashing embedding, L2-normalised for cosine search."""
    vector = [0.0] * dim
    for token in _TOKEN_RE.findall(text.lower()):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [round(value / norm, 6) for value in vector]


def symbol_key(symbol: SymbolLike) -> str:
    return f"{symbol.file}:{symbol.line}:{symbol.kind}:{symbol.name}"[:600]


def _vector_literal(values: Iterable[float]) -> str:
    return "[" + ",".join(f"{value:.6f}" for value in values) + "]"


def _cosine(left: list[float], right: list[float]) -> float:
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)


def _dialect_name(session: AsyncSession) -> str:
    bind = session.get_bind()
    return str(bind.dialect.name)


async def replace_symbols(
    session: AsyncSession, repo_id: str, symbols: Iterable[SymbolLike]
) -> int:
    """Upsert the vector index for one repository's extracted symbols."""
    items = list(symbols)
    if _dialect_name(session) == "postgresql":
        for symbol in items:
            key = symbol_key(symbol)
            embedding_literal = _vector_literal(embed_text(f"{symbol.name} {symbol.signature}"))
            await session.execute(
                text(
                    """
                    INSERT INTO symbol_embeddings
                        (id, repo_id, symbol_key, name, kind, file, line, signature,
                         embedding, created_at, updated_at)
                    VALUES
                        (:id, :repo_id, :key, :name, :kind, :file, :line, :signature,
                         CAST(:embedding AS vector), now(), now())
                    ON CONFLICT (repo_id, symbol_key) DO UPDATE SET
                        name = EXCLUDED.name,
                        kind = EXCLUDED.kind,
                        file = EXCLUDED.file,
                        line = EXCLUDED.line,
                        signature = EXCLUDED.signature,
                        embedding = EXCLUDED.embedding,
                        updated_at = now()
                    """
                ),
                {
                    "id": new_id(),
                    "repo_id": repo_id,
                    "key": key,
                    "name": symbol.name,
                    "kind": symbol.kind,
                    "file": symbol.file,
                    "line": symbol.line,
                    "signature": symbol.signature,
                    "embedding": embedding_literal,
                },
            )
        return len(items)

    existing = {
        row.symbol_key: row
        for row in (
            await session.scalars(select(SymbolEmbedding).where(SymbolEmbedding.repo_id == repo_id))
        ).all()
    }
    for symbol in items:
        key = symbol_key(symbol)
        vector = embed_text(f"{symbol.name} {symbol.signature}")
        row = existing.get(key)
        if row is None:
            session.add(
                SymbolEmbedding(
                    repo_id=repo_id,
                    symbol_key=key,
                    name=symbol.name,
                    kind=symbol.kind,
                    file=symbol.file,
                    line=symbol.line,
                    signature=symbol.signature,
                    embedding=vector,
                )
            )
        else:
            row.name = symbol.name
            row.kind = symbol.kind
            row.file = symbol.file
            row.line = symbol.line
            row.signature = symbol.signature
            row.embedding = vector
    await session.flush()
    return len(items)


async def search_symbols(
    session: AsyncSession, repo_id: str, query: str, *, limit: int = 10
) -> list[SymbolMatch]:
    """Return the symbols whose embeddings are closest to the query."""
    if limit <= 0:
        return []
    query_vector = embed_text(query)
    if _dialect_name(session) == "postgresql":
        pg_rows = (
            await session.execute(
                text(
                    """
                    SELECT symbol_key, name, kind, file, line, signature,
                           1 - (embedding <=> CAST(:query AS vector)) AS score
                    FROM symbol_embeddings
                    WHERE repo_id = :repo_id
                    ORDER BY embedding <=> CAST(:query AS vector), symbol_key
                    LIMIT :limit
                    """
                ),
                {
                    "query": _vector_literal(query_vector),
                    "repo_id": repo_id,
                    "limit": limit,
                },
            )
        ).mappings()
        return [
            SymbolMatch(
                symbol_key=str(pg_row["symbol_key"]),
                name=str(pg_row["name"]),
                kind=str(pg_row["kind"]),
                file=str(pg_row["file"]),
                line=int(pg_row["line"]),
                signature=str(pg_row["signature"]),
                score=float(pg_row["score"]),
            )
            for pg_row in pg_rows
        ]

    rows = (
        await session.scalars(select(SymbolEmbedding).where(SymbolEmbedding.repo_id == repo_id))
    ).all()
    scored = [
        SymbolMatch(
            symbol_key=row.symbol_key,
            name=row.name,
            kind=row.kind,
            file=row.file,
            line=row.line,
            signature=row.signature,
            score=_cosine(query_vector, [float(v) for v in row.embedding]),
        )
        for row in rows
    ]
    scored.sort(key=lambda match: (-match.score, match.symbol_key))
    return scored[:limit]


async def count_symbols(session: AsyncSession, repo_id: str) -> int:
    count = await session.scalar(
        select(func.count()).select_from(SymbolEmbedding).where(SymbolEmbedding.repo_id == repo_id)
    )
    return int(count or 0)


__all__ = [
    "SymbolLike",
    "SymbolMatch",
    "count_symbols",
    "embed_text",
    "replace_symbols",
    "search_symbols",
    "symbol_key",
]
