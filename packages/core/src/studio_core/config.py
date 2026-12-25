"""Typed configuration, loaded from YAML and environment.

Precedence: explicit argument > ``STUDIO_*`` environment variable > ``studio.config.yaml``
> hard-coded default. Unknown keys are a hard error so a typo cannot silently disable a lane.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from studio_core.errors import ConfigError


class AppetiteDefaults(BaseModel):
    """DS-07. Every one of these is a hard cap, not a hint."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_cost_usd: float = Field(default=2.50, gt=0)
    max_attempts: int = Field(default=3, ge=1, le=10)
    max_diff_lines: int = Field(default=500, ge=1)
    max_wall_minutes: int = Field(default=60, ge=1)


class LaneRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    globs: list[str]
    autonomy: Literal["full", "spec-and-audit-only", "human-required"]


class TrustPromotionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    min_clean_prs: int = 50
    max_reverts: int = 0
    max_tampers: int = 0
    mode: Literal["suggest", "auto"] = "suggest"


class StudioSection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    wip_review_cap: int = 5
    halt_budget_ms: int = 250
    ws_coalesce_ms: int = 16


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    provider: Literal["anthropic", "openai", "google", "local"]
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_output_tokens: int = 8000


class ModelsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    architect: ModelSpec
    builder: ModelSpec
    qa: ModelSpec
    reviewer: ModelSpec
    scribe: ModelSpec

    def family(self, role: str) -> str:
        """Provider family of the model assigned to ``role``. Drives DS-03."""
        spec: ModelSpec = getattr(self, role)
        return spec.provider


class ChecksConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    order: list[str]
    timeout_s: int = 900


class SandboxConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    driver: Literal["docker", "runsc", "firecracker", "none"] = "docker"
    # Deliberately ``str`` rather than ``Literal["none"]``: a Literal makes the DS-04
    # guard in ``validate_invariants`` statically dead code, so the check could never
    # fire on a misconfigured file. The validator below enforces the only legal value.
    network: str = "none"
    image: str = "studio/dev-exec:dev"
    seccomp_profile: str | None = None
    memory_mb: int = 2048
    cpus: float = 2.0
    pids_limit: int = 512

    @field_validator("network")
    @classmethod
    def _network_must_be_none(cls, v: str) -> str:
        if v != "none":
            raise ValueError(
                f"DS-04: sandbox network must be 'none', got {v!r}; "
                "a networked sandbox lets a compromised build phone home"
            )
        return v


class GitHubConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app_id: str | None = None
    poll_interval_s: int = 60
    labels: dict[str, str] = Field(
        default_factory=lambda: {"todo": "studio:todo", "building": "studio:building"}
    )


class Settings(BaseModel):
    """The whole validated configuration tree."""

    model_config = ConfigDict(extra="forbid")

    version: int = 1
    lanes: dict[str, LaneRule]
    trust_promotion: TrustPromotionConfig = TrustPromotionConfig()
    studio: StudioSection = StudioSection()
    appetite_defaults: AppetiteDefaults = AppetiteDefaults()
    sealed_globs: list[str]
    models: ModelsConfig
    checks: ChecksConfig
    sandbox: SandboxConfig = SandboxConfig()
    github: GitHubConfig = GitHubConfig()

    # --- runtime, from environment (not YAML) ---
    db_url: str = "sqlite+aiosqlite:///./studio.db"
    blob_dir: str = "./.blobs"
    worktree_root: str = "./.worktrees"
    hmac_secret: str | None = None
    audit_chain_key: str | None = None
    log_level: str = "INFO"

    @field_validator("lanes")
    @classmethod
    def _lanes_present(cls, v: dict[str, LaneRule]) -> dict[str, LaneRule]:
        if not v:
            raise ValueError("at least one lane must be defined")
        return v

    def lane_for_path(self, path: str) -> LaneRule:
        """Most specific lane whose glob matches ``path``.

        Ties break toward the glob with the most path segments and the longest
        literal prefix, so ``docs/**/*.md`` (L3) beats a broader catch-all.
        """
        from studio_core.globs import matches, specificity

        best: tuple[int, str, LaneRule] | None = None
        for key in sorted(self.lanes):
            rule = self.lanes[key]
            for glob in rule.globs:
                if matches(path, glob):
                    score = (specificity(glob), key)
                    if best is None or score > (best[0], best[1]):
                        best = (specificity(glob), key, rule)
        if best is not None:
            return best[2]
        # Unmatched paths are the risky ones: treat them as full-pipeline L1.
        return self.lanes.get("L1") or next(iter(self.lanes.values()))

    def is_sealed(self, path: str) -> bool:
        """DS-02: is ``path`` one the Builder may not modify?"""
        from studio_core.globs import matches_any

        return matches_any(path, self.sealed_globs)

    def reviewer_family_differs(self) -> bool:
        """DS-03 tripwire: builder and reviewer must be different model families."""
        return self.models.family("builder") != self.models.family("reviewer")

    def validate_invariants(self) -> list[str]:
        """Return a list of violated invariants. Empty means the config is sound."""
        problems: list[str] = []
        if not self.reviewer_family_differs():
            problems.append(
                "DS-03: builder and reviewer resolve to the same provider family "
                f"({self.models.family('builder')}); a cross-family review is impossible"
            )
        if not self.sealed_globs:
            problems.append("DS-02: sealed_globs is empty; nothing is sealed")
        if self.sandbox.network != "none":
            problems.append("DS-04: sandbox.network must be 'none'")
        return problems


_ENV_MAP = {
    "STUDIO_DB_URL": "db_url",
    "STUDIO_BLOB_DIR": "blob_dir",
    "STUDIO_WORKTREE_ROOT": "worktree_root",
    "STUDIO_HMAC_SECRET": "hmac_secret",
    "STUDIO_AUDIT_CHAIN_KEY": "audit_chain_key",
    "STUDIO_LOG_LEVEL": "log_level",
}


def load_settings(path: str | Path = "studio.config.yaml") -> Settings:
    """Load, merge and validate configuration. Raises :class:`ConfigError` on failure."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file not found: {p}")
    try:
        raw: dict[str, Any] = yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {p}: {exc}") from exc

    for env, field in _ENV_MAP.items():
        value = os.environ.get(env)
        if value:
            raw[field] = value

    try:
        return Settings.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError, re-typed for callers
        raise ConfigError(f"invalid configuration in {p}: {exc}") from exc


@lru_cache(maxsize=4)
def get_settings(path: str = "studio.config.yaml") -> Settings:
    """Cached settings lookup for the running process."""
    return load_settings(path)
