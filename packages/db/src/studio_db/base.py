"""Declarative base, naming conventions, and shared column helpers."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import DateTime, MetaData, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from studio_core.ids import new_id as _new_id

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base for every ORM model. Explicit constraint names keep Alembic diffs clean."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    type_annotation_map: dict[Any, Any] = {
        dict[str, Any]: __import__("sqlalchemy").JSON,
    }


def utcnow() -> dt.datetime:
    """Timezone-aware UTC now. Every timestamp in the system is stored in UTC."""
    return dt.datetime.now(dt.UTC)


def new_id() -> str:
    """Time-sortable ULID primary key."""
    return _new_id()


class TimestampMixin:
    """Created/updated timestamps maintained by the database, not the application."""

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def short_str(n: int = 64) -> Mapped[str]:
    """Indexed short string column."""
    return mapped_column(String(n), nullable=False)
