import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  ClipboardText,
  Eye,
  LockKey,
  MagnifyingGlass,
  Play,
  Plus,
  ShieldCheck,
  Sparkle,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { toast } from "sonner";
import { ANONYMOUS_ME, can, fetchMe, type Me } from "../lib/me";
import { bulkTransition, createSavedView, fetchSavedViews, type SavedView } from "../lib/enterprise";
import {
  fetchTicketsPage,
  LANES,
  reviewLoad,
  ticketsByLane,
  WIP_REVIEW_CAP,
  type TicketRow,
} from "../board";
import { fetchLegalMoves, transitionTicket } from "../lib/tickets";
import { fetchCockpit, type TicketDetail } from "../cockpit";
import { fetchTicketAudit, type AuditRow } from "../lib/audit";
import { Drawer } from "../components/Drawer";
import type { Repository } from "../lib/repos";
import { ErrorState } from "../components/States";

const LANDING_STAGES = ["intake", "spec", "tests", "build", "check", "review", "human"] as const;
const PAGE_SIZE = 30;

const STATUS_LABEL: Record<string, string> = {
  INTAKE: "Intake",
  SPEC_DRAFTING: "Drafting spec",
  SPEC_REVIEW: "Spec review",
  SPEC_APPROVED: "Spec approved",
  TEST_AUTHORING: "Authoring tests",
  TESTS_SEALED: "Sealed",
  BUILDING: "Building",
  CHECKING: "Checking",
  REVIEWING: "Review",
  MERGING: "Merging",
  HUMAN_REVIEW: "Human judgment",
  BLOCKED_HUMAN: "Blocked",
  BLOCKED_TAMPER: "Tamper flagged",
  MERGED: "Merged",
  REJECTED: "Rejected",
  REVERTED: "Reverted",
};

interface BoardFilters {
  readonly q: string;
  readonly lane: string;
  readonly risk: string;
  readonly state: string;
  readonly sort: string;
  readonly needsHuman: boolean;
}

const DEFAULT_FILTERS: BoardFilters = {
  q: "",
  lane: "",
  risk: "",
  state: "",
  sort: "priority",
  needsHuman: false,
};

function displayStatus(status: string): string {
  return STATUS_LABEL[status] ?? status.replaceAll("_", " ");
}

function readFiltersFromUrl(): BoardFilters {
  const params = new URLSearchParams(window.location.search);
  return {
    q: params.get("q") ?? "",
    lane: params.get("lane") ?? "",
    risk: params.get("risk") ?? "",
    state: params.get("state") ?? "",
    sort: params.get("sort") ?? "priority",
    needsHuman: params.get("view") === "needs-human",
  };
}

function writeFiltersToUrl(filters: BoardFilters): void {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.lane) params.set("lane", filters.lane);
  if (filters.risk) params.set("risk", filters.risk);
  if (filters.state) params.set("state", filters.state);
  if (filters.sort && filters.sort !== "priority") params.set("sort", filters.sort);
  if (filters.needsHuman) params.set("view", "needs-human");
  const search = params.toString();
  const next = window.location.pathname + (search ? "?" + search : "");
  if (window.location.pathname + window.location.search !== next) {
    window.history.replaceState({}, "", next);
  }
}

function activeFilterEntries(filters: BoardFilters): Array<{ key: keyof BoardFilters; label: string; value: string }> {
  const entries: Array<{ key: keyof BoardFilters; label: string; value: string }> = [];
  if (filters.q) entries.push({ key: "q", label: "Search", value: filters.q });
  if (filters.lane) entries.push({ key: "lane", label: "Lane", value: filters.lane });
  if (filters.risk) entries.push({ key: "risk", label: "Risk", value: filters.risk });
  if (filters.state) entries.push({ key: "state", label: "Status", value: displayStatus(filters.state) });
  if (filters.sort !== "priority") entries.push({ key: "sort", label: "Sort", value: filters.sort.replaceAll("_", " ") });
  if (filters.needsHuman) entries.push({ key: "needsHuman", label: "View", value: "Needs human" });
  return entries;
}

function TicketCard({
  ticket,
  onOpenCockpit,
  onInspect,
  onStart,
  index,
  busy,
}: {
  readonly ticket: TicketRow;
  readonly onOpenCockpit: (ticketId: string) => void;
  readonly onInspect: (ticketId: string) => void;
  readonly onStart: (ticketId: string) => void;
  readonly index: number;
  readonly busy: boolean;
}) {
  const caseNumber = ticket.id.slice(-4).toUpperCase();
  const canStart = ticket.status === "INTAKE";
  return (
    <article className="card" style={{ animationDelay: `${Math.min(index * 35, 180)}ms` }}>
      <div className="card-topline">
        <span className="case-serial">CASE / {caseNumber}</span>
        <span className={`card-status status-${ticket.status.toLowerCase()}`}>
          <span className="status-dot" />
          {displayStatus(ticket.status)}
        </span>
      </div>
      <a
        href={`/t/${encodeURIComponent(ticket.id)}`}
        className="card-title"
        onClick={(event) => {
          event.preventDefault();
          onOpenCockpit(ticket.id);
        }}
      >
        {ticket.title}
        <ArrowUpRight size={14} aria-hidden="true" />
      </a>
      <div className="card-meta">
        <span className="cost">{`$${ticket.cost_spent_usd.toFixed(4)} / $${ticket.max_cost_usd.toFixed(2)}`}</span>
        <span className="lock">
          <LockKey size={12} aria-hidden="true" />
          {ticket.branch_name ? `branch ${ticket.branch_name}` : "unlocked"}
        </span>
      </div>
      <div className="card-progress" aria-hidden="true">
        <span
          style={{
            width: `${Math.min(100, (ticket.cost_spent_usd / Math.max(ticket.max_cost_usd, 0.01)) * 100)}%`,
          }}
        />
      </div>
      <div className="card-actions">
        <button type="button" className="card-action" onClick={() => onInspect(ticket.id)}>
          <Eye size={13} /> Inspect
        </button>
        <button type="button" className="card-action" onClick={() => onOpenCockpit(ticket.id)}>
          Open
        </button>
        <button
          type="button"
          className="card-action"
          onClick={() => {
            void navigator.clipboard?.writeText(ticket.id).then(() => toast.success("Case ID copied.")).catch(() => toast.error("Could not copy the case ID."));
          }}
        >
          <ClipboardText size={13} /> Copy ID
        </button>
        {canStart && (
          <button type="button" className="card-action card-action-primary" disabled={busy} onClick={() => onStart(ticket.id)}>
            <Play size={13} weight="fill" /> Start
          </button>
        )}
      </div>
    </article>
  );
}

function TicketInspector({
  ticketId,
  onClose,
  onOpenCockpit,
}: {
  readonly ticketId: string;
  readonly onClose: () => void;
  readonly onOpenCockpit: (ticketId: string) => void;
}) {
  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [specGoal, setSpecGoal] = useState<string | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [moves, setMoves] = useState<ReadonlyArray<string>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      fetchCockpit(ticketId),
      fetchTicketAudit(ticketId).catch(() => []),
      fetchLegalMoves(ticketId, "human").catch(() => null),
    ])
      .then(([cockpitData, auditRows, legal]) => {
        if (!active) return;
        setTicket(cockpitData.ticket);
        setSpecGoal(cockpitData.spec?.goal ?? null);
        setAudit(auditRows);
        setMoves(legal?.moves ?? []);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load this case preview.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [ticketId, reload]);

  async function startTicket() {
    setBusy(true);
    try {
      await transitionTicket(ticketId, "SPEC_DRAFTING", "human", "Started from ticket inspector");
      toast.success("Spec work started.");
      setReload((value) => value + 1);
    } catch (err) {
      toast.error("Could not start ticket", { description: err instanceof Error ? err.message : "Network error" });
    } finally {
      setBusy(false);
    }
  }

  const latestEvent = audit.length > 0 ? audit[audit.length - 1] : null;
  const canStart = ticket?.status === "INTAKE" && moves.includes("SPEC_DRAFTING");

  return (
    <Drawer open={true} onClose={onClose} title="Ticket preview" width={480}>
      {loading ? (
        <div className="drawer-loading">
          <div className="skeleton skeleton-title" />
          <div className="skeleton skeleton-wide" />
          <div className="skeleton skeleton-wide" />
        </div>
      ) : error ? (
        <div className="inline-banner inline-banner-danger" role="alert">
          <WarningCircle size={18} /> {error}
        </div>
      ) : ticket === null ? (
        <p className="loading-state">Ticket unavailable.</p>
      ) : (
        <div className="inspector-stack">
          <div>
            <p className="eyebrow">CASE / {ticket.id.slice(-4).toUpperCase()}</p>
            <h3>{ticket.title}</h3>
            <div className="ticket-meta">
              <span className={`status-chip status-${ticket.status.toLowerCase()}`}>{displayStatus(ticket.status)}</span>
              <span className="chip">{ticket.lane}</span>
              <span className="chip">Risk · {ticket.risk_tier}</span>
            </div>
          </div>
          <dl className="detail-list">
            <div><dt>Spend</dt><dd>${ticket.cost_spent_usd.toFixed(4)} / ${ticket.max_cost_usd.toFixed(2)}</dd></div>
            <div><dt>Legal next moves</dt><dd>{moves.length > 0 ? moves.join(", ") : "None"}</dd></div>
            <div><dt>Last event</dt><dd>{latestEvent ? latestEvent.event + " · seq " + latestEvent.seq : "No audit rows yet"}</dd></div>
          </dl>
          {specGoal && (
            <div className="inspector-block">
              <span className="field-label">Spec goal</span>
              <p>{specGoal}</p>
            </div>
          )}
          <div className="dialog-actions">
            {canStart && (
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void startTicket()}>
                <Play size={14} weight="fill" /> {busy ? "Starting…" : "Start spec work"}
              </button>
            )}
            <button type="button" className="btn" onClick={() => onOpenCockpit(ticket.id)}>
              Open review cockpit <ArrowUpRight size={14} />
            </button>
          </div>
        </div>
      )}
    </Drawer>
  );
}

export function Board({
  onOpenCockpit,
  onNewTicket,
  repoId,
  repos,
  onRepoChange,
  refreshKey = 0,
}: {
  readonly onOpenCockpit: (ticketId: string) => void;
  readonly onNewTicket: () => void;
  readonly repoId: string | null;
  readonly repos: ReadonlyArray<Repository>;
  readonly onRepoChange: (repoId: string | null) => void;
  readonly refreshKey?: number;
}) {
  const [filters, setFilters] = useState<BoardFilters>(readFiltersFromUrl);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [items, setItems] = useState<TicketRow[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inspectingId, setInspectingId] = useState<string | null>(null);
  const [busyStart, setBusyStart] = useState<string | null>(null);
  const [manualRefresh, setManualRefresh] = useState(0);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [bulkTarget, setBulkTarget] = useState("HUMAN_REVIEW");
  const [bulkReason, setBulkReason] = useState("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkReport, setBulkReport] = useState<string | null>(null);
  const [savedViews, setSavedViews] = useState<SavedView[]>([]);
  const [viewName, setViewName] = useState("");
  const [me, setMe] = useState<Me>(ANONYMOUS_ME);

  useEffect(() => {
    fetchMe().then(setMe).catch(() => undefined);
    fetchSavedViews().then(setSavedViews).catch(() => undefined);
  }, []);

  function toggleSelected(ticketId: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(ticketId)) next.delete(ticketId);
      else next.add(ticketId);
      return next;
    });
  }

  async function applyBulk() {
    if (selected.size === 0 || !bulkReason.trim()) {
      toast.error("Bulk move needs a reason");
      return;
    }
    setBulkBusy(true);
    setBulkReport(null);
    try {
      const result = await bulkTransition({
        ticket_ids: Array.from(selected),
        to: bulkTarget,
        reason: bulkReason.trim(),
      });
      const summary = "Applied " + result.applied + ", skipped " + result.skipped + ".";
      setBulkReport(summary);
      toast.success("Bulk move complete", { description: summary });
      setSelected(new Set());
      setBulkReason("");
      setManualRefresh((value) => value + 1);
    } catch (err) {
      toast.error("Bulk move failed", { description: err instanceof Error ? err.message : "Try again." });
    } finally {
      setBulkBusy(false);
    }
  }

  async function saveCurrentView() {
    if (!viewName.trim()) return;
    try {
      const created = await createSavedView({
        name: viewName.trim(),
        scope: "board",
        filters: {
          q: filters.q,
          lane: filters.lane,
          risk: filters.risk,
          state: filters.state,
          sort: filters.sort,
          needsHuman: filters.needsHuman,
        },
      });
      setSavedViews((rows) => [created, ...rows]);
      setViewName("");
    } catch (err) {
      toast.error("Could not save view", { description: err instanceof Error ? err.message : "Try again." });
    }
  }

  const query = useMemo(
    () => ({
      repoId,
      q: filters.q.trim() || undefined,
      lane: filters.lane || undefined,
      risk: filters.risk || undefined,
      state: filters.state || undefined,
      sort: filters.sort,
      needsHuman: filters.needsHuman || undefined,
      limit: PAGE_SIZE,
    }),
    [repoId, filters],
  );

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchTicketsPage({ ...query, offset: 0 })
      .then((page) => {
        if (!active) return;
        setItems(page.items);
        setTotal(page.total);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Could not load the studio floor");
        setItems([]);
        setTotal(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [query, refreshKey, manualRefresh]);

  useEffect(() => {
    writeFiltersToUrl(filters);
  }, [filters]);

  useEffect(() => {
    const onPop = () => setFilters(readFiltersFromUrl());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const load = useMemo(() => reviewLoad(items), [items]);
  const byLane = useMemo(() => ticketsByLane(items), [items]);
  const activeCount = items.filter((ticket) => !["MERGED", "REJECTED", "REVERTED"].includes(ticket.status)).length;
  const spend = items.reduce((sum, ticket) => sum + ticket.cost_spent_usd, 0);
  const chips = activeFilterEntries(filters);
  const hasFilters = chips.length > 0;

  function setFilter<K extends keyof BoardFilters>(key: K, value: BoardFilters[K]) {
    setFilters((current) => ({ ...current, [key]: value }));
  }

  function clearFilter(key: keyof BoardFilters) {
    setFilter(key, key === "needsHuman" ? false : key === "sort" ? "priority" : "");
  }

  async function loadMore() {
    if (loadingMore) return;
    setLoadingMore(true);
    try {
      const page = await fetchTicketsPage({ ...query, offset: items.length });
      setItems((current) => {
        const merged = new Map<string, TicketRow>();
        for (const item of current) merged.set(item.id, item);
        for (const item of page.items) merged.set(item.id, item);
        return Array.from(merged.values());
      });
      setTotal(page.total);
    } catch (err) {
      toast.error("Could not load more tickets", { description: err instanceof Error ? err.message : "Network error" });
    } finally {
      setLoadingMore(false);
    }
  }

  const startTicket = useCallback(async (ticketId: string) => {
    setBusyStart(ticketId);
    try {
      await transitionTicket(ticketId, "SPEC_DRAFTING", "human", "Started from studio floor");
      toast.success("Spec work started.");
      setManualRefresh((value) => value + 1);
    } catch (err) {
      toast.error("Could not start ticket", { description: err instanceof Error ? err.message : "Network error" });
    } finally {
      setBusyStart(null);
    }
  }, []);

  return (
    <div className="page-view">
      <header className="page-header">
        <div>
          <p className="eyebrow">Studio / live operations</p>
          <h1>Studio Floor</h1>
          <p className="lede">Every case, every proof, one human in command.</p>
        </div>
        <div className="header-actions">
          <div className="stat-chip">
            <span className="stat-chip-label">Active</span>
            <strong>{activeCount}</strong>
          </div>
          <div className="stat-chip">
            <span className="stat-chip-label">Spend</span>
            <strong>${spend.toFixed(2)}</strong>
          </div>
          <button type="button" className="btn btn-primary" onClick={onNewTicket}>
            <Plus size={15} weight="bold" />
            New ticket
          </button>
        </div>
      </header>

      <section className="board-toolbar" aria-label="Studio health">
        <div className="board-pressure">
          <div className="wip-meter" data-wip={String(load.count)}>
            WIP review load: {load.count} / {WIP_REVIEW_CAP}
          </div>
          <div className="wip-bar" aria-hidden="true">
            {Array.from({ length: WIP_REVIEW_CAP }, (_, index) => (
              <span key={index} className={index < load.count ? "is-filled" : undefined} />
            ))}
          </div>
        </div>
        <div className="board-legend">
          <span>
            <ShieldCheck size={14} weight="fill" /> Evidence-gated
          </span>
          <span>
            <Sparkle size={14} weight="fill" /> Cross-family review
          </span>
          <span className="legend-live">
            <span className="live-dot" /> Human-led
          </span>
        </div>
      </section>

      <section className={`board-filters${filtersOpen ? " is-open" : ""}`} aria-label="Ticket filters">
        <div className="filter-sheet-head">
          <strong>Filters</strong>
          <button type="button" className="icon-button" aria-label="Close filters" onClick={() => setFiltersOpen(false)}>
            <X size={16} />
          </button>
        </div>
        <label className="filter-search">
          <MagnifyingGlass size={15} aria-hidden="true" />
          <span className="sr-only">Search tickets</span>
          <input
            value={filters.q}
            onChange={(event) => setFilter("q", event.target.value)}
            placeholder="Search title or brief…"
            aria-label="Search tickets"
          />
        </label>
        <select aria-label="Repository filter" value={repoId ?? ""} onChange={(event) => onRepoChange(event.target.value || null)}>
          <option value="">All repositories</option>
          {repos.map((repo) => <option key={repo.id} value={repo.id}>{repo.name}</option>)}
        </select>
        <select aria-label="Lane filter" value={filters.lane} onChange={(event) => setFilter("lane", event.target.value)}>
          <option value="">All lanes</option>
          <option value="L0">L0</option>
          <option value="L1">L1</option>
          <option value="L2">L2</option>
          <option value="L3">L3</option>
        </select>
        <select aria-label="Risk filter" value={filters.risk} onChange={(event) => setFilter("risk", event.target.value)}>
          <option value="">Any risk</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
        </select>
        <select aria-label="Status filter" value={filters.state} onChange={(event) => setFilter("state", event.target.value)}>
          <option value="">Any status</option>
          <option value="INTAKE">Intake</option>
          <option value="SPEC_DRAFTING">Drafting spec</option>
          <option value="SPEC_REVIEW">Spec review</option>
          <option value="SPEC_APPROVED">Spec approved</option>
          <option value="TEST_AUTHORING">Authoring tests</option>
          <option value="TESTS_SEALED">Sealed</option>
          <option value="BUILDING">Building</option>
          <option value="CHECKING">Checking</option>
          <option value="REVIEWING">Review</option>
          <option value="MERGING">Merging</option>
          <option value="HUMAN_REVIEW">Human judgment</option>
          <option value="BLOCKED_HUMAN">Blocked</option>
          <option value="BLOCKED_TAMPER">Tamper flagged</option>
          <option value="MERGED">Merged</option>
          <option value="REJECTED">Rejected</option>
        </select>
        <select aria-label="Sort order" value={filters.sort} onChange={(event) => setFilter("sort", event.target.value)}>
          <option value="priority">Priority</option>
          <option value="priority_desc">Priority (high first)</option>
          <option value="newest">Newest</option>
          <option value="oldest">Oldest</option>
          <option value="cost">Most spend</option>
          <option value="cost_asc">Least spend</option>
        </select>
        <button
          type="button"
          className={"btn filter-needs-human" + (filters.needsHuman ? " is-active" : "")}
          aria-pressed={filters.needsHuman}
          onClick={() => setFilter("needsHuman", !filters.needsHuman)}
        >
          Needs human
        </button>
        <button type="button" className="btn" disabled={!hasFilters} onClick={() => setFilters(DEFAULT_FILTERS)}>
          Clear all
        </button>
      </section>

      <div className="filter-summary">
        <span className="result-count" aria-live="polite">
          {loading ? "Loading tickets…" : total === null ? items.length + " tickets" : "Showing " + items.length + " of " + total}
        </span>
        <button
          type="button"
          className="btn mobile-filter-toggle"
          aria-expanded={filtersOpen}
          onClick={() => setFiltersOpen((value) => !value)}
        >
          Filters{chips.length > 0 ? " (" + chips.length + ")" : ""}
        </button>
        {hasFilters && (
          <div className="filter-chips" aria-label="Active filters">
            {chips.map((chip) => (
              <button key={chip.key + chip.value} type="button" className="filter-chip" onClick={() => clearFilter(chip.key)}>
                <span>{chip.label}: {chip.value}</span>
                <X size={12} aria-hidden="true" />
                <span className="sr-only">Remove {chip.label} filter</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="saved-views-row" aria-label="Saved views">
        {savedViews.map((view) => (
          <button
            key={view.id}
            type="button"
            className="filter-chip"
            onClick={() => setFilters({ ...DEFAULT_FILTERS, ...(view.filters as Partial<BoardFilters>) })}
          >
            {view.name}
          </button>
        ))}
        <label className="sr-only" htmlFor="saved-view-name">Saved view name</label>
        <input
          id="saved-view-name"
          className="saved-view-input"
          value={viewName}
          onChange={(event) => setViewName(event.target.value)}
          placeholder="Save current filters…"
          disabled={!can(me, "write")}
        />
        <button type="button" className="btn" onClick={() => void saveCurrentView()} disabled={!can(me, "write") || !viewName.trim()}>
          Save view
        </button>
      </div>

      {selected.size > 0 && (
        <section className="panel bulk-bar" aria-label="Bulk actions">
          <strong>{selected.size} selected</strong>
          <label className="form-field">
            <span>Move to</span>
            <select value={bulkTarget} onChange={(event) => setBulkTarget(event.target.value)}>
              <option value="HUMAN_REVIEW">Human review</option>
              <option value="REJECTED">Rejected</option>
              <option value="BLOCKED_HUMAN">Blocked human</option>
            </select>
          </label>
          <label className="form-field">
            <span>Reason (required)</span>
            <input value={bulkReason} onChange={(event) => setBulkReason(event.target.value)} placeholder="Why these tickets move" />
          </label>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void applyBulk()}
            disabled={bulkBusy || !can(me, "bulk") || !bulkReason.trim()}
            title={!can(me, "bulk") ? "Bulk capability required" : "Apply this legal-only move"}
          >
            {bulkBusy ? "Applying…" : "Preview and move"}
          </button>
          <button type="button" className="btn" onClick={() => setSelected(new Set())}>Clear</button>
          <p className="settings-note">Only legal transitions apply; skipped tickets are reported individually.</p>
        </section>
      )}
      {bulkReport && <p className="form-hint" role="status">{bulkReport}</p>}

      {error && <ErrorState message={error} onRetry={() => setManualRefresh((value) => value + 1)} />}

      <section className="flow-board" aria-label="Studio flow board" aria-busy={loading}>
        {LANDING_STAGES.map((stageKey, stageIndex) => {
          const lane = LANES.find((entry) => entry.key === stageKey);
          const stageItems = byLane[stageKey] ?? [];
          if (!lane) return null;
          return (
            <div
              key={lane.key}
              className={`lane lane--${lane.key}`}
              data-lane={lane.key}
              style={{ animationDelay: `${stageIndex * 25}ms` }}
            >
              <header className="lane-head">
                <span className="lane-index">{String(stageIndex + 1).padStart(2, "0")}</span>
                <h2>
                  {lane.label}
                  <span className="lane-count">({stageItems.length})</span>
                </h2>
              </header>
              {loading && <div className="skeleton skeleton-card" />}
              {!loading && stageItems.length === 0 && (
                <p className="lane-empty">
                  {hasFilters ? "No tickets match these filters." : stageIndex === 0 ? "Quiet. New work lands here." : "No cases in this stage."}
                </p>
              )}
              {!loading &&
                stageItems.map((ticket, index) => (
                  <div key={ticket.id} className="card-select-wrap">
                    <label className="card-select">
                      <input
                        type="checkbox"
                        checked={selected.has(ticket.id)}
                        onChange={() => toggleSelected(ticket.id)}
                        aria-label={"Select " + ticket.title}
                      />
                    </label>
                    <TicketCard
                      ticket={ticket}
                      index={index}
                      onOpenCockpit={onOpenCockpit}
                      onInspect={setInspectingId}
                      onStart={(ticketId) => void startTicket(ticketId)}
                      busy={busyStart === ticket.id}
                    />
                  </div>
                ))}
            </div>
          );
        })}
      </section>

      {total !== null && items.length < total && (
        <div className="load-more-row">
          <button type="button" className="btn" disabled={loadingMore} onClick={() => void loadMore()}>
            {loadingMore ? "Loading…" : "Load more"}
          </button>
        </div>
      )}

      {inspectingId !== null && (
        <TicketInspector
          ticketId={inspectingId}
          onClose={() => setInspectingId(null)}
          onOpenCockpit={(ticketId) => {
            setInspectingId(null);
            onOpenCockpit(ticketId);
          }}
        />
      )}
    </div>
  );
}
