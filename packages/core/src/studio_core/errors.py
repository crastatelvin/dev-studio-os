"""Exception hierarchy. Every error carries enough context to become an audit row."""

from __future__ import annotations


class StudioError(Exception):
    """Base class for all Dev Studio errors."""

    code: str = "studio.error"

    def __init__(self, message: str, **context: object) -> None:
        self.context = context
        super().__init__(message)

    def as_dict(self) -> dict[str, object]:
        return {"code": self.code, "message": str(self), **self.context}


class ConfigError(StudioError):
    code = "studio.config"


class NotFoundError(StudioError):
    code = "studio.not_found"


class ForbiddenError(StudioError):
    """The caller is not entitled to the action it asked for (DS-01)."""

    code = "studio.forbidden"


class ConflictError(StudioError):
    code = "studio.conflict"


class BudgetExceededError(StudioError):
    code = "studio.budget"


class TamperDetectedError(StudioError):
    code = "studio.tamper"


class GateFailureError(StudioError):
    code = "studio.gate"


class SandboxError(StudioError):
    code = "studio.sandbox"


class ProviderError(StudioError):
    code = "studio.provider"


class RateLimitedError(ProviderError):
    code = "studio.provider.rate_limited"
