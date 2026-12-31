"""The ``studio`` command: a thin, scriptable client for the control plane.

The CLI is a peer of the HTTP API, not a back door around it. Both drive the same
:class:`TicketService`, so the state machine and the audit chain apply identically
whether a human is typing a command or a UI is clicking a button.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Coroutine
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy.ext.asyncio import AsyncSession
from studio_core.config import Settings, load_settings
from studio_core.enums import TicketState
from studio_db import Database, Repository
from studio_integrity.audit import Ledger, Verification, verify_chain_of_record
from studio_orchestrator.tickets import TicketService

app = typer.Typer(
    add_completion=False,
    help="Dev Studio OS control plane.",
    no_args_is_help=True,
)
tickets_app = typer.Typer(help="Work with tickets.", no_args_is_help=True)
audit_app = typer.Typer(help="Inspect the audit chain.", no_args_is_help=True)
app.add_typer(tickets_app, name="tickets")
app.add_typer(audit_app, name="audit")

console = Console()
err_console = Console(stderr=True)


def _settings(config: str | None) -> Settings:
    return load_settings(config) if config else load_settings()


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


async def _with_session[T](settings: Settings, fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Open the database, run ``fn`` in one committed session, close cleanly.

    Ticket mutation happens in a single transaction, so a torn-off CLI call can
    never leave a half-applied state change behind in the ledger.
    """
    database = Database(str(settings.db_url))
    try:
        async with database.session() as session:
            return await fn(session)
    finally:
        await database.close()


# --- lifecycle ----------------------------------------------------------------


@app.command()
def init(
    config: str | None = typer.Option(None, "--config", "-c", help="Path to studio.config.yaml"),
    demo_repo: bool = typer.Option(False, "--demo-repo", help="Also register a demo repository"),
    demo_path: Path = typer.Option(
        Path("./demo-repo"),
        "--demo-path",
        help="Local checkout to register as the demo repository",
    ),
) -> None:
    """Create the database schema."""
    settings = _settings(config)

    async def _create() -> None:
        database = Database(str(settings.db_url))
        try:
            await database.create_all()
        finally:
            await database.close()

    _run(_create())
    console.print(f"[green]schema ready[/green] at {settings.db_url}")

    if demo_repo:
        _run(_add_demo_repo(settings, demo_path))


async def _add_demo_repo(settings: Settings, local_path: Path) -> None:
    database = Database(str(settings.db_url))
    try:
        async with database.session() as session:
            session.add(Repository(name="demo", local_path=str(local_path), default_branch="main"))
            await session.flush()
    finally:
        await database.close()
    console.print(f"[green]registered[/green] repository 'demo' at {local_path}")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on source change"),
) -> None:
    """Run the HTTP control plane."""
    import uvicorn

    uvicorn.run("studio_api.app:app", host=host, port=port, reload=reload)


# --- tickets ------------------------------------------------------------------


@tickets_app.command("new")
def ticket_new(
    repo_id: str = typer.Argument(..., help="Repository id"),
    title: str = typer.Argument(..., help="What needs doing"),
    body: str = typer.Option("", "--body", "-b"),
    lane: str = typer.Option("L1", "--lane"),
    priority: int = typer.Option(100, "--priority"),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Open a ticket."""
    settings = _settings(config)
    appetite = settings.appetite_defaults

    async def _create(session: Any) -> str:
        ticket = await TicketService(session).create(
            repo_id=repo_id,
            title=title,
            body=body,
            lane=lane,
            priority=priority,
            max_cost_usd=appetite.max_cost_usd,
            max_attempts=appetite.max_attempts,
            max_diff_lines=appetite.max_diff_lines,
            max_wall_minutes=appetite.max_wall_minutes,
        )
        return ticket.id

    ticket_id = _run(_with_session(settings, _create))
    console.print(ticket_id)


@tickets_app.command("list")
def ticket_list(
    state: str | None = typer.Option(None, "--state", "-s"),
    lane: str | None = typer.Option(None, "--lane"),
    limit: int = typer.Option(50, "--limit"),
    json_out: bool = typer.Option(False, "--json", help="Machine-readable output"),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """List tickets, most urgent first."""
    from sqlalchemy import select
    from studio_db import Ticket

    settings = _settings(config)

    async def _list(session: Any) -> list[Ticket]:
        stmt = select(Ticket)
        if state is not None:
            stmt = stmt.where(Ticket.status == TicketState(state).value)
        if lane is not None:
            stmt = stmt.where(Ticket.lane == lane)
        stmt = stmt.order_by(Ticket.priority.asc(), Ticket.created_at.asc()).limit(limit)
        return list((await session.execute(stmt)).scalars().all())

    rows = _run(_with_session(settings, _list))
    if json_out:
        console.print_json(
            json.dumps(
                [
                    {
                        "id": t.id,
                        "title": t.title,
                        "status": t.status,
                        "lane": t.lane,
                        "priority": t.priority,
                    }
                    for t in rows
                ]
            )
        )
        return

    if not rows:
        console.print("[dim]no tickets[/dim]")
        return
    table = Table(show_header=True, header_style="bold")
    for column in ("id", "status", "lane", "prio", "title"):
        table.add_column(column)
    for t in rows:
        table.add_row(t.id, t.status, t.lane, str(t.priority), t.title[:60])
    console.print(table)


@tickets_app.command("show")
def ticket_show(
    ticket_id: str = typer.Argument(...),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Show one ticket and what may happen to it next."""
    settings = _settings(config)

    async def _show(session: Any) -> tuple[Any, list[str], list[str]]:
        service = TicketService(session)
        ticket = await service.get(ticket_id)
        human = await service.legal_moves(ticket_id, role="human")
        machine = await service.legal_moves(ticket_id, role="system")
        return ticket, human, machine

    ticket, human, machine = _run(_with_session(settings, _show))
    table = Table(show_header=False, title=ticket.title)
    table.add_column(style="bold")
    table.add_column()
    for row in (
        ("id", ticket.id),
        ("status", ticket.status),
        ("lane", ticket.lane),
        ("risk", ticket.risk_tier),
        ("attempts", f"{ticket.attempt_count}/{ticket.max_attempts}"),
        ("cost", f"${ticket.cost_spent_usd:.4f} / ${ticket.max_cost_usd:.2f}"),
        ("diff cap", str(ticket.max_diff_lines)),
        ("branch", ticket.branch_name or "-"),
        ("human moves", ", ".join(human) or "-"),
        ("machine moves", ", ".join(machine) or "-"),
    ):
        table.add_row(row[0], str(row[1]))
    console.print(table)


@tickets_app.command("move")
def ticket_move(
    ticket_id: str = typer.Argument(...),
    to: str = typer.Argument(..., help="Destination state"),
    actor: str = typer.Option("human", "--actor", help="Role driving the transition"),
    reason: str | None = typer.Option(None, "--reason", "-r"),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Transition a ticket. Refused transitions exit non-zero."""
    settings = _settings(config)

    async def _move(session: Any) -> tuple[str, str, str, int]:
        result = await TicketService(session).transition(
            ticket_id, TicketState(to), actor=actor, reason=reason
        )
        resumable = {
            TicketState.SPEC_APPROVED,
            TicketState.SPEC_DRAFTING,
            TicketState.BUILDING,
        }
        if result.dst in resumable:
            from studio_orchestrator.queue import DurableQueue

            await DurableQueue(session).enqueue(ticket_id)
        return result.src.value, result.dst.value, result.event, result.seq

    try:
        src, dst, event, seq = _run(_with_session(settings, _move))
    except Exception as exc:  # noqa: BLE001 - reported to the operator, then exits 1
        err_console.print(f"[red]refused:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]{src} -> {dst}[/green] ({event}, audit seq {seq})")


# --- audit --------------------------------------------------------------------


@audit_app.command("verify")
def audit_verify(config: str | None = typer.Option(None, "--config", "-c")) -> None:
    """Verify the ledger against its anchors. Exits non-zero if it does not verify.

    Uses the anchor-checking path rather than a bare chain walk. A chain walk only asks
    whether the stored rows agree with each other, which a truncation survives, so it
    cannot answer the question an operator is actually asking. An unconfigured signing
    key is a failure here for the same reason: the check did not happen.
    """
    settings = _settings(config)

    async def _verify(session: Any) -> Verification:
        return await verify_chain_of_record(
            session,
            secret=settings.audit_chain_key_bytes(),
            anchor_dir=settings.anchor_path(),
        )

    result = _run(_with_session(settings, _verify))
    if result.ok:
        # `anchored` is stated explicitly: "internally consistent" and "provably not
        # truncated" are different claims, and the operator should know which one won.
        suffix = "against an anchor" if result.anchored else "with no anchor to check"
        console.print(f"[green]audit chain verified[/green] ({suffix})")
        return
    if result.first_bad_seq is not None:
        err_console.print(f"[red]audit chain broken at seq {result.first_bad_seq}[/red]")
    err_console.print(f"[red]audit chain unverified:[/red] {result.detail}")
    raise typer.Exit(code=1)


@audit_app.command("tail")
def audit_tail(
    ticket_id: str = typer.Argument(...),
    limit: int = typer.Option(200, "--limit"),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Print a ticket's audited history."""
    settings = _settings(config)

    async def _tail(session: Any) -> list[Any]:
        return list(await Ledger(session).rows_for_ticket(ticket_id))[:limit]

    rows = _run(_with_session(settings, _tail))
    if not rows:
        console.print("[dim]no audit rows[/dim]")
        return
    table = Table(show_header=True, header_style="bold")
    for column in ("seq", "ts", "event", "actor"):
        table.add_column(column)
    for row in rows:
        table.add_row(str(row.seq), row.ts.isoformat(timespec="seconds"), row.event, row.actor)
    console.print(table)


# --- run ----------------------------------------------------------------------


class ScriptedProvider:
    """Offline provider for the demo: returns the scripted answer for the role.

    The role is read from the system prompt (each template names its role), so the
    answers file is keyed by role rather than by call order.
    """

    _MARKERS = (
        ("builder", "You are the Builder"),
        ("qa_pre", "You are the QA engineer"),
        ("reviewer", "You are the independent Reviewer"),
        ("scribe", "You are the Scribe"),
    )

    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers

    @staticmethod
    def role_for(system: str) -> str:
        for role, marker in ScriptedProvider._MARKERS:
            if marker in system:
                return role
        return "architect"

    @staticmethod
    def fill(text: str, system: str) -> str:
        """Substitute the evidence placeholders a scripted answer may cite.

        The reviewer must cite the diff digest the prompt named, and the Scribe must
        quote the gate rows it was handed -- so a script cannot hardcode either. It
        names the placeholder and the provider reads the value from the prompt.
        """
        if '"{{gate_checks}}"' in text:
            rows = [
                {
                    "name": m.group("name").strip(),
                    "status": m.group("status"),
                    "exit_code": int(m.group("code")),
                    "log_sha": m.group("sha"),
                }
                for m in re.finditer(
                    r"^- (?P<name>[^:]+): status=(?P<status>\w+) "
                    r"exit_code=(?P<code>-?\d+) log_sha=(?P<sha>\w+)",
                    system,
                    re.MULTILINE,
                )
            ]
            text = text.replace('"{{gate_checks}}"', json.dumps(rows))
        if '"{{diff_stats}}"' in text:
            m = re.search(r"files_changed=(\d+) insertions=(\d+) deletions=(\d+)", system)
            if m is not None:
                stats = {
                    "files_changed": int(m.group(1)),
                    "insertions": int(m.group(2)),
                    "deletions": int(m.group(3)),
                }
                text = text.replace('"{{diff_stats}}"', json.dumps(stats))
        if '"{{base_commit}}"' in text:
            m = re.search(r'"base_commit": "([^"]+)"', system)
            if m is not None:
                text = text.replace('"{{base_commit}}"', json.dumps(m.group(1)))
        if '"{{diff_sha}}"' in text:
            m = re.search(r'"reviewed_diff_sha": "([0-9a-f]{64})"', system)
            if m is not None:
                text = text.replace('"{{diff_sha}}"', json.dumps(m.group(1)))
        return text

    async def complete(
        self, *, system: str, user: str, model: Any, max_usd: float | None = None
    ) -> Any:
        from studio_routing.provider import Completion

        role = self.role_for(system)
        if role not in self.answers:
            raise KeyError(f"no scripted answer for role {role!r}")
        text = self.fill(self.answers[role], system)
        return Completion(
            text=text,
            model_id=model.model_id,
            provider=model.provider,
            input_tokens=(len(system) + len(user)) // 4 + 1,
            output_tokens=len(text) // 4 + 1,
            usd_cost=0.0,
            latency_ms=0,
            raw={},
        )


@app.command()
def run(
    ticket_id: str = typer.Option(..., "--ticket", "-t", help="Ticket id to run"),
    worktree: Path = typer.Option(..., "--worktree", "-w", help="The ticket's worktree path"),
    answers: Path = typer.Option(..., "--answers", help="JSON role -> answer script file"),
    auto_approve: bool = typer.Option(
        False,
        "--auto-approve/--no-auto-approve",
        help="Approve the spec as the human (offline demo only)",
    ),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Drive a ticket through the offline pipeline until it reaches the human gate."""
    from studio_db.blobstore import BlobStore
    from studio_evals.gate import LocalRunner
    from studio_orchestrator.pipeline import Pipeline

    settings = _settings(config)
    script = json.loads(answers.read_text())

    async def _drive(session: Any) -> Any:
        pipeline = Pipeline(
            session,
            settings=settings,
            provider=ScriptedProvider(script),
            blobs=BlobStore(settings.blob_dir),
            worktree=worktree,
            runner=LocalRunner(),
            auto_approve=auto_approve,
        )
        return await pipeline.run(ticket_id)

    try:
        result = _run(_with_session(settings, _drive))
    except Exception as exc:  # noqa: BLE001 - reported to the operator, then exits 1
        err_console.print(f"[red]pipeline failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(f"[green]{ticket_id} -> {result.state.value}[/green]")
    console.print("stages: " + " -> ".join(result.stages))
    if result.packet is not None:
        console.print(f"packet: {result.packet.title}")


@app.command()
def smoke(
    repo: Path = typer.Option(
        Path("tests/fixtures/sample_repo"),
        "--repo",
        help="Fixture or sandbox repository to run the three smoke tickets against",
    ),
    work_dir: Path = typer.Option(Path(".worktrees/live-smoke"), "--work-dir"),
    out: Path = typer.Option(Path("EVAL_BASELINE.md"), "--out"),
    budget: float = typer.Option(2.00, "--budget", help="Hard total cap (max $2.00)"),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Opt-in real-model smoke run of 3 tickets, hard-capped at $2.00."""
    from studio_evals.gate import make_sandbox_runner
    from studio_evals.smoke import SmokeDisabledError, SmokeError, require_live_opt_in, run_smoke
    from studio_routing.provider import LiteLLMProvider

    settings = _settings(config)
    try:
        require_live_opt_in()
    except SmokeDisabledError as exc:
        err_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    async def _smoke() -> Any:
        database = Database(str(settings.db_url))
        try:
            await database.create_all()
            return await run_smoke(
                database,
                settings,
                repo_source=repo,
                work_area=work_dir,
                provider=LiteLLMProvider(settings),
                runner=make_sandbox_runner(settings.sandbox, work_dir),
                budget_cap_usd=budget,
            )
        finally:
            await database.close()

    try:
        report = _run(_smoke())
    except SmokeError as exc:
        err_console.print(f"[red]smoke run refused:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    out.write_text(report.markdown(), encoding="utf-8")
    console.print(
        f"[green]smoke complete[/green]: ${report.total_cost_usd:.4f} of "
        f"${report.budget_cap_usd:.2f} cap; baseline written to {out}"
    )


@app.command()
def worker(
    worker_id: str = typer.Option("studio-worker", "--worker-id"),
    once: bool = typer.Option(False, "--once", help="Process at most one job and exit"),
    lease_seconds: int = typer.Option(60, "--lease-seconds"),
    config: str | None = typer.Option(None, "--config", "-c"),
) -> None:
    """Process durable queue jobs, resuming tickets from their persisted state."""
    from studio_evals.gate import make_sandbox_runner
    from studio_orchestrator.worker import QueueWorker
    from studio_routing.provider import LiteLLMProvider

    settings = _settings(config)

    async def _work() -> list[Any]:
        database = Database(str(settings.db_url))
        try:
            queue_worker = QueueWorker(
                database,
                settings,
                provider=LiteLLMProvider(settings),
                runner=make_sandbox_runner(settings.sandbox, Path(settings.worktree_root)),
                worktree_root=Path(settings.worktree_root),
                lease_seconds=lease_seconds,
            )
            results: list[Any] = []
            while True:
                result = await queue_worker.process_one(worker_id)
                if result is None:
                    break
                results.append(result)
                console.print(
                    f"[green]{result.ticket_id}[/green] -> {result.final_state}"
                    + (f" ([red]{result.error}[/red])" if result.error else "")
                )
                if once:
                    break
            return results
        finally:
            await database.close()

    results = _run(_work())
    console.print(f"processed {len(results)} job(s)")


if __name__ == "__main__":
    app()
