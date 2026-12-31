"""GitHub bridge (D-4.1): draft PRs, least privilege, never a default-branch push.

The bridge can do exactly three things, and every one of them stops short of the
human's authority under DS-01:

* open a **draft** pull request populated from the verified ``PRPacket``;
* sync that PR's status back onto the ticket so the cockpit sees it;
* push a named non-default branch, refusing the default branch before git runs.

Merge, admin, release and workflow scopes are rejected at construction time, so a
misconfigured token fails loudly instead of quietly holding permissions the studio
promises never to use.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import GITHUB_ALLOWED_SCOPES
from studio_core.errors import StudioError
from studio_db.models import Ticket
from studio_employees.schemas import PRPacket
from studio_workspace.git import run_git

# DS-01. Every scope the bridge requires is also every scope it is allowed to hold.
REQUIRED_SCOPES: frozenset[str] = GITHUB_ALLOWED_SCOPES
PROTECTED_BRANCHES: frozenset[str] = frozenset({"main", "master"})


class GitHubError(StudioError):
    """A GitHub operation was refused or failed."""

    code = "studio.github"


class GitHubScopeError(GitHubError):
    """The configured credentials are broader or narrower than the DS-01 contract."""

    code = "studio.github.scope"


class ProtectedBranchError(GitHubError):
    """A push targeted the default branch; only a human may move ``main``."""

    code = "studio.github.protected_branch"


class GitHubAPIError(GitHubError):
    """GitHub rejected the request."""

    code = "studio.github.api"

    def __init__(self, status: int, message: str) -> None:
        self.status = status
        self.message = message
        super().__init__(f"GitHub API error {status}: {message}")


def normalize_scopes(scopes: Iterable[str]) -> frozenset[str]:
    return frozenset(scope.strip().replace(" ", "").lower() for scope in scopes)


def validate_token_scopes(scopes: Iterable[str]) -> frozenset[str]:
    """Reject any credential that is not exactly the least-privilege scope set."""
    normalized = normalize_scopes(scopes)
    forbidden = sorted(normalized - GITHUB_ALLOWED_SCOPES)
    if forbidden:
        raise GitHubScopeError("DS-01: forbidden GitHub scopes present: " + ", ".join(forbidden))
    missing = sorted(REQUIRED_SCOPES - normalized)
    if missing:
        raise GitHubScopeError("GitHub bridge requires these scopes: " + ", ".join(missing))
    return normalized


def _branch_name(branch: str) -> str:
    return branch.removeprefix("refs/heads/")


def is_protected_branch(branch: str, default_branch: str) -> bool:
    name = _branch_name(branch)
    return name in PROTECTED_BRANCHES or name == _branch_name(default_branch)


def assert_push_allowed(branch: str, default_branch: str) -> str:
    """Return a push-safe branch name or refuse before any git command runs."""
    name = _branch_name(branch)
    if is_protected_branch(name, default_branch):
        raise ProtectedBranchError(
            f"refusing to push directly to protected branch {name!r}; "
            "the human owns the default branch (DS-01)"
        )
    if not name or name.startswith("-") or ".." in name:
        raise GitHubError(f"invalid branch name: {branch!r}")
    return name


def push_branch(
    worktree: Path,
    branch: str,
    *,
    default_branch: str | None = None,
    remote: str = "origin",
) -> str:
    """Push ``branch`` to ``remote`` after refusing any protected target.

    Deliberately never forces: a non-fast-forward push fails and surfaces as a git
    error rather than rewriting history.
    """
    resolved_default = default_branch
    if resolved_default is None:
        from studio_workspace.git import default_branch as detect_default_branch

        resolved_default = detect_default_branch(worktree)
    name = assert_push_allowed(branch, resolved_default)
    check = run_git(worktree, "check-ref-format", "--branch", name, check=False)
    if not check.ok:
        raise GitHubError(f"invalid branch name: {branch!r}")
    result = run_git(
        worktree,
        "push",
        remote,
        f"refs/heads/{name}:refs/heads/{name}",
        check=False,
    )
    if not result.ok:
        raise GitHubError(f"git push failed: {result.stderr.strip()[-500:]}")
    return name


def _cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def check_log_url(log_sha: str, base_url: str) -> str:
    base = base_url.rstrip("/")
    return f"{base}/logs/{log_sha}" if base else f"/logs/{log_sha}"


def render_pr_body(packet: PRPacket, *, log_base_url: str = "") -> str:
    """Markdown PR body: spec checklist, machine gate table, diff stats and caveats."""
    lines: list[str] = ["## Summary", "", packet.summary, ""]
    lines += ["## Spec checklist", ""]
    for item in packet.spec_checklist:
        mark = "x" if item.satisfied else " "
        lines.append(f"- [{mark}] **{_cell(item.requirement_id)}** — {item.evidence}")
    lines += [
        "",
        "## Machine gate",
        "",
        "| Check | Status | Exit code | Log |",
        "| --- | --- | --- | --- |",
    ]
    for check in packet.checks:
        url = check_log_url(check.log_sha, log_base_url)
        lines.append(
            f"| {_cell(check.name)} | {check.status.value} | {check.exit_code} | "
            f"[{check.log_sha[:12]}]({url}) |"
        )
    stats = packet.diff_stats
    lines += [
        "",
        "## Diff",
        "",
        f"{stats.files_changed} files changed, +{stats.insertions} / -{stats.deletions} "
        f"({stats.changed_lines} changed lines)",
        "",
    ]
    if packet.risk_caveats:
        lines += ["## Risk caveats", ""]
        lines += [f"- {caveat}" for caveat in packet.risk_caveats]
        lines.append("")
    lines += [
        "## Rollback",
        "",
        packet.rollback_note,
        "",
        "---",
        "",
        "_Draft PR opened by Dev Studio OS. A human reviews and owns the merge (DS-01)._",
    ]
    return "\n".join(lines)


class GitHubTransport(Protocol):
    """The one HTTP seam; tests inject a fake, production uses ``httpx``."""

    async def request(
        self, method: str, path: str, *, json_body: Mapping[str, Any] | None = None
    ) -> dict[str, Any]: ...


class HttpxGitHubTransport:
    """GitHub REST transport. The token stays in this object and is never logged."""

    def __init__(self, *, base_url: str, token: str, timeout: float = 30.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout

    async def request(
        self, method: str, path: str, *, json_body: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        async with httpx.AsyncClient(
            base_url=self._base_url, headers=headers, timeout=self._timeout
        ) as client:
            payload = dict(json_body) if json_body else None
            response = await client.request(method, path, json=payload)
        if response.status_code >= 400:
            message = response.text[:500]
            raise GitHubAPIError(response.status_code, message)
        return response.json() if response.content else {}


@dataclasses.dataclass(frozen=True, slots=True)
class DraftPR:
    number: int
    html_url: str
    state: str
    draft: bool


@dataclasses.dataclass(frozen=True, slots=True)
class PRStatus:
    number: int
    state: str
    draft: bool
    merged: bool
    head: str
    base: str


class GitHubBridge:
    """Draft-PR client bound to one repository, one transport and one scope set."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        repo_full_name: str,
        transport: GitHubTransport,
        scopes: Iterable[str],
        default_branch: str = "main",
        log_base_url: str = "",
    ) -> None:
        validate_token_scopes(scopes)
        if "/" not in repo_full_name:
            raise GitHubError(f"repository must be owner/name, got {repo_full_name!r}")
        self.session = session
        self.repo_full_name = repo_full_name
        self.transport = transport
        self.default_branch = default_branch
        self.log_base_url = log_base_url

    async def open_draft_pr(
        self,
        ticket: Ticket,
        packet: PRPacket,
        *,
        head: str,
        base: str | None = None,
    ) -> DraftPR:
        """Open a draft PR from ``head`` into ``base`` and store its URL on the ticket."""
        base_branch = base or self.default_branch
        head_name = assert_push_allowed(head, self.default_branch)
        if head_name == _branch_name(base_branch):
            raise GitHubError("head branch must differ from the base branch")
        body = render_pr_body(packet, log_base_url=self.log_base_url)
        response = await self.transport.request(
            "POST",
            f"/repos/{self.repo_full_name}/pulls",
            json_body={
                "title": packet.title,
                "head": head_name,
                "base": base_branch,
                "body": body,
                "draft": True,
            },
        )
        draft = DraftPR(
            number=int(response["number"]),
            html_url=str(response["html_url"]),
            state=str(response.get("state", "open")),
            draft=bool(response.get("draft", True)),
        )
        ticket.pr_url = draft.html_url
        await self.session.flush()
        return draft

    async def sync_pr_status(self, ticket: Ticket, pr_number: int) -> PRStatus:
        """Read the PR back from GitHub and keep the cockpit's ticket link current."""
        response = await self.transport.request(
            "GET", f"/repos/{self.repo_full_name}/pulls/{pr_number}"
        )
        status = PRStatus(
            number=int(response.get("number", pr_number)),
            state=str(response.get("state", "unknown")),
            draft=bool(response.get("draft", False)),
            merged=bool(response.get("merged", False)),
            head=str(response.get("head", {}).get("ref", "")),
            base=str(response.get("base", {}).get("ref", "")),
        )
        html_url = response.get("html_url")
        if isinstance(html_url, str) and html_url:
            ticket.pr_url = html_url
            await self.session.flush()
        return status


__all__ = [
    "GITHUB_ALLOWED_SCOPES",
    "PROTECTED_BRANCHES",
    "REQUIRED_SCOPES",
    "DraftPR",
    "GitHubAPIError",
    "GitHubBridge",
    "GitHubError",
    "GitHubScopeError",
    "GitHubTransport",
    "HttpxGitHubTransport",
    "PRStatus",
    "ProtectedBranchError",
    "assert_push_allowed",
    "check_log_url",
    "is_protected_branch",
    "normalize_scopes",
    "push_branch",
    "render_pr_body",
    "validate_token_scopes",
]
