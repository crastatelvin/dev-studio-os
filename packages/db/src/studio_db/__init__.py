"""Dev Studio OS — database layer: models, sessions, and query helpers."""

from studio_db.base import Base, utcnow
from studio_db.blobstore import BlobStore
from studio_db.guards import StatusGuardError, install_status_guard, is_installed
from studio_db.locks import acquire_path_locks, release_path_locks
from studio_db.models import (
    AuditAnchor,
    AuditLog,
    Blob,
    CheckResult,
    CostLedger,
    Escalation,
    EvalCase,
    EvalRun,
    HumanDecision,
    PathLock,
    ProviderReservation,
    QueueJob,
    Repository,
    Review,
    ReviewComment,
    SpecClaim,
    StageRun,
    SymbolEmbedding,
    Ticket,
    VisualDiff,
)
from studio_db.semantic import (
    SymbolMatch,
    count_symbols,
    embed_text,
    replace_symbols,
    search_symbols,
)
from studio_db.session import Database, sqlite_memory

__version__ = "0.0.1"

__all__ = [
    "AuditAnchor",
    "AuditLog",
    "Base",
    "Blob",
    "BlobStore",
    "CheckResult",
    "CostLedger",
    "Database",
    "Escalation",
    "EvalCase",
    "EvalRun",
    "HumanDecision",
    "PathLock",
    "ProviderReservation",
    "QueueJob",
    "Repository",
    "Review",
    "ReviewComment",
    "SpecClaim",
    "StageRun",
    "StatusGuardError",
    "SymbolEmbedding",
    "SymbolMatch",
    "Ticket",
    "VisualDiff",
    "acquire_path_locks",
    "count_symbols",
    "embed_text",
    "install_status_guard",
    "is_installed",
    "release_path_locks",
    "replace_symbols",
    "search_symbols",
    "sqlite_memory",
    "utcnow",
]
