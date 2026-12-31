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


# Wire formats the adapter knows how to speak. A provider that is not one of these
# needs a new adapter, so this stays a closed set even though provider *names* are open.
WireFormat = Literal["openai-completions", "anthropic-messages", "google-generative"]


class ProviderSpec(BaseModel):
    """How to reach one inference provider.

    Providers are configuration, not code: adding FreePi, or a direct Anthropic key,
    must not mean editing the adapter. Only a genuinely new wire protocol does.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str
    api: WireFormat = "openai-completions"
    # Name of the environment variable holding the credential. The value is never
    # stored in configuration, so a config file stays safe to commit.
    api_key_env: str | None = None
    api_key_file: str | None = None
    # Dotted key inside ``api_key_file`` when that file is structured (YAML). Required
    # to read such a file: a credential file holding a whole document is not a key, and
    # sending its bytes as a bearer token sends a path and three other vendors' secrets
    # to whichever provider is called.
    api_key_file_key: str | None = None

    @field_validator("base_url")
    @classmethod
    def _no_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    # A key into ``Settings.providers``. Open on purpose: a new provider is a config
    # entry, not a code change.
    provider: str
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_output_tokens: int = 8000
    # Procurement family. DS-03 needs builder and reviewer to differ by *family*, and
    # two resellers of the same underlying model are not a real cross-check.
    family: str | None = None
    # Declared price per million tokens. Required, not optional: letting a model be
    # "free because nobody priced it" silently disables the budget appetite, since
    # every call would record $0.00 and no pre-flight check could ever fire. An
    # explicit zero is a legitimate choice; an absent price is not.
    input_usd_per_mtok: float = Field(ge=0)
    output_usd_per_mtok: float = Field(ge=0)

    def cost_for(self, input_tokens: int, output_tokens: int) -> float:
        """Dollar cost of a call, from the declared table rather than a vendor guess."""
        return (
            input_tokens * self.input_usd_per_mtok + output_tokens * self.output_usd_per_mtok
        ) / 1_000_000


class ModelsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    architect: ModelSpec
    builder: ModelSpec
    qa: ModelSpec
    reviewer: ModelSpec
    scribe: ModelSpec

    def family(self, role: str) -> str:
        """Procurement family for ``role``. Drives the DS-03 cross-check.

        Falls back to the provider key when no explicit family is declared, so the
        invariant still has something meaningful to compare.
        """
        spec: ModelSpec = getattr(self, role)
        return spec.family or spec.provider


class VerificationRoute(BaseModel):
    """One provider route the live integration test exercises.

    Kept separate from ``models`` on purpose: a verification model is not an
    employee. Declaring routes here lets the live test run against free tiers while
    production roles keep their real vendors, and makes each test target explicit
    rather than inherited from whichever role happens to be configured.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model_id: str
    # Substring the reply must contain. Defaults to the PONG probe; a route whose
    # model answers differently declares its own expectation instead of being
    # dropped from verification.
    expect: str = "PONG"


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
    # Firecracker tier needs a kernel, root filesystem and (optionally) a warm
    # snapshot to restore instead of cold-booting the VM. Configuration names the
    # artifacts; the runner refuses to start without them rather than degrade.
    firecracker_kernel: str | None = None
    firecracker_rootfs: str | None = None
    firecracker_snapshot: str | None = None
    firecracker_binary: str = "firecracker"

    @field_validator("network")
    @classmethod
    def _network_must_be_none(cls, v: str) -> str:
        if v != "none":
            raise ValueError(
                f"DS-04: sandbox network must be 'none', got {v!r}; "
                "a networked sandbox lets a compromised build phone home"
            )
        return v


# DS-01: the bot may open/update pull requests, push non-default branches and read
# issues. Merge, admin, release and workflow permissions are never granted.
GITHUB_ALLOWED_SCOPES: frozenset[str] = frozenset(
    {"pull_requests:write", "contents:write", "issues:read"}
)


class GitHubConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app_id: str | None = None
    poll_interval_s: int = 60
    labels: dict[str, str] = Field(
        default_factory=lambda: {
            "todo": "studio:todo",
            "ready": "studio:ready",
            "building": "studio:building",
        }
    )
    webhook_secret: str | None = None
    api_url: str = "https://api.github.com"
    token_env: str = "GITHUB_TOKEN"  # noqa: S105 - env var name, not a value
    scopes: list[str] = Field(default_factory=lambda: sorted(GITHUB_ALLOWED_SCOPES))

    @field_validator("scopes")
    @classmethod
    def _least_privilege_only(cls, value: list[str]) -> list[str]:
        normalized = {scope.strip().replace(" ", "").lower() for scope in value}
        forbidden = sorted(normalized - GITHUB_ALLOWED_SCOPES)
        if forbidden:
            raise ValueError(
                f"DS-01: GitHub credentials must be least-privilege; forbidden scopes: {forbidden}"
            )
        return sorted(normalized)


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
    providers: dict[str, ProviderSpec] = Field(default_factory=dict)
    # Routes the marked live test exercises. Empty means no live target, which is a
    # valid deployment (offline CI) rather than a broken config.
    verification: list[VerificationRoute] = Field(default_factory=list)
    checks: ChecksConfig
    sandbox: SandboxConfig = SandboxConfig()
    github: GitHubConfig = GitHubConfig()

    # --- runtime, from environment (not YAML) ---
    db_url: str = "sqlite+aiosqlite:///./studio.db"
    blob_dir: str = "./.blobs"
    worktree_root: str = "./.worktrees"
    # Where signed audit anchors are checkpointed. Unset means the database anchor row
    # is the only proof, which is enough for a self-check but cannot detect a wipe of
    # both tables -- so production sets it and verification then also reads the files.
    anchor_dir: str | None = None
    hmac_secret: str | None = None
    audit_chain_key: str | None = None
    # Bearer token a caller must present to drive a ``human`` transition over HTTP.
    # Unset means no human transition may be made through the API at all (DS-01):
    # anyone who can reach the port would otherwise be able to approve a merge.
    human_token: str | None = None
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
        """DS-03 tripwire: builder and reviewer must be different model families.

        Family alone is not enough. Two resellers of one underlying model declare
        different families while returning the same model's answers, so a cross-family
        review between them is a second opinion that costs money and buys nothing. The
        model id must differ too, and so must the concrete model behind any alias.
        """
        builder, reviewer = self.models.builder, self.models.reviewer
        if self.models.family("builder") == self.models.family("reviewer"):
            return False
        if builder.model_id == reviewer.model_id:
            return False
        # An alias on the same route is still the same model, whatever it is called.
        return not (builder.provider == reviewer.provider and builder.family == reviewer.family)

    def validate_invariants(self, *, require_signing_key: bool = False) -> list[str]:
        """Return a list of violated invariants. Empty means the config is sound.

        ``require_signing_key`` is for a real startup. The check is opt-in because a
        process that never touches the ledger (a codegen run, a test that only renders
        routes) has no reason to demand a key, while the server that does serve the
        ledger must refuse to start without one -- an unset key means unsigned anchors
        that anyone with write access could recompute.
        """
        problems: list[str] = []
        if not self.reviewer_family_differs():
            problems.append(
                "DS-03: builder and reviewer resolve to the same provider family "
                f"({self.models.family('builder')}); a cross-family review is impossible"
            )
        if require_signing_key and not self.audit_chain_key:
            problems.append(
                "DS-09: audit_chain_key is unset; anchors would be unsigned and the "
                "ledger could be rewritten without detection"
            )
        if not self.sealed_globs:
            problems.append("DS-02: sealed_globs is empty; nothing is sealed")
        if self.sandbox.network != "none":
            problems.append("DS-04: sandbox.network must be 'none'")
        if self.sandbox.driver == "none":
            problems.append("DS-04: sandbox.driver must not be 'none'")
        if self.providers:
            declared = set(self.providers)
            for role in ("architect", "builder", "qa", "reviewer", "scribe"):
                key = getattr(self.models, role).provider
                if key not in declared:
                    problems.append(f"models.{role}.provider {key!r} is not declared in providers")
            for i, route in enumerate(self.verification):
                if route.provider not in declared:
                    problems.append(
                        f"verification[{i}].provider {route.provider!r} "
                        "is not declared in providers"
                    )
        return problems

    def provider_for(self, role: str) -> ProviderSpec:
        """Resolve the provider spec for a role, or raise ``ConfigError``."""
        spec = getattr(self.models, role)
        try:
            return self.providers[spec.provider]
        except KeyError as exc:
            raise ConfigError(
                f"models.{role}.provider {spec.provider!r} is not configured under providers"
            ) from exc

    def audit_chain_key_bytes(self) -> bytes | None:
        """The anchor signing key as bytes, or ``None`` when none is configured.

        Returning ``None`` rather than raising keeps "there is no key" a fact the
        verifier can report, instead of an exception a caller might swallow and turn
        into a pass.
        """
        if not self.audit_chain_key:
            return None
        return self.audit_chain_key.encode()

    def anchor_path(self) -> Path | None:
        """Where signed anchors live, or ``None`` when the directory is not configured."""
        if not self.anchor_dir:
            return None
        return Path(self.anchor_dir)


_ENV_MAP = {
    "STUDIO_DB_URL": "db_url",
    "STUDIO_BLOB_DIR": "blob_dir",
    "STUDIO_WORKTREE_ROOT": "worktree_root",
    "STUDIO_ANCHOR_DIR": "anchor_dir",
    "STUDIO_HMAC_SECRET": "hmac_secret",
    "STUDIO_AUDIT_CHAIN_KEY": "audit_chain_key",
    "STUDIO_HUMAN_TOKEN": "human_token",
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

    webhook_secret = os.environ.get("GITHUB_WEBHOOK_SECRET")
    if webhook_secret:
        github_section = dict(raw.get("github") or {})
        github_section["webhook_secret"] = webhook_secret
        raw["github"] = github_section

    try:
        return Settings.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError, re-typed for callers
        raise ConfigError(f"invalid configuration in {p}: {exc}") from exc


@lru_cache(maxsize=4)
def get_settings(path: str = "studio.config.yaml") -> Settings:
    """Cached settings lookup for the running process."""
    return load_settings(path)
