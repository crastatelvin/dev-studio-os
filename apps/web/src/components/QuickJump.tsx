import { useEffect, useState } from "react";
import { Command } from "cmdk";
import { MagnifyingGlass, X } from "@phosphor-icons/react";
import { fetchTickets, type TicketRow } from "../board";
import type { Repository } from "../lib/repos";

export type QuickJumpAction =
  | "new-ticket"
  | "refresh"
  | "toggle-density"
  | "shortcuts"
  | "halt";

interface QuickJumpProps {
  readonly onClose: () => void;
  readonly onNavigate: (ticket: TicketRow) => void;
  readonly onNavigatePath: (path: string) => void;
  readonly repos: ReadonlyArray<Repository>;
  readonly onSelectRepo: (repoId: string) => void;
  readonly onAction: (action: QuickJumpAction) => void;
}

const NAV_ITEMS: ReadonlyArray<{ readonly label: string; readonly path: string; readonly shortcut: string }> = [
  { label: "Studio Floor", path: "/", shortcut: "1" },
  { label: "Escalation Inbox", path: "/inbox", shortcut: "2" },
  { label: "Trust & Telemetry", path: "/metrics", shortcut: "3" },
  { label: "Team & Eval Lab", path: "/team", shortcut: "4" },
  { label: "Repositories", path: "/repositories", shortcut: "" },
  { label: "Settings", path: "/settings", shortcut: "" },
  { label: "Setup checklist", path: "/onboarding", shortcut: "" },
];

const ACTIONS: ReadonlyArray<{ readonly action: QuickJumpAction; readonly label: string; readonly shortcut: string }> = [
  { action: "new-ticket", label: "New ticket", shortcut: "" },
  { action: "refresh", label: "Refresh data", shortcut: "" },
  { action: "toggle-density", label: "Toggle density", shortcut: "" },
  { action: "shortcuts", label: "Open shortcuts", shortcut: "?" },
  { action: "halt", label: "Halt studio", shortcut: "" },
];

export function QuickJump({
  onClose,
  onNavigate,
  onNavigatePath,
  repos,
  onSelectRepo,
  onAction,
}: QuickJumpProps) {
  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  useEffect(() => {
    let active = true;
    fetchTickets()
      .then((rows) => {
        if (active) setTickets(rows);
      })
      .catch(() => {
        if (active) setTickets([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const recents = tickets.slice(0, 3);

  return (
    <div
      className="cmd-overlay"
      role="dialog"
      aria-label="Quick jump"
      aria-modal="true"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="cmd-panel">
        <Command label="Quick jump">
          <div className="cmd-input-row">
            <MagnifyingGlass size={19} aria-hidden="true" />
            <Command.Input autoFocus placeholder="Jump to a ticket…" />
            <button type="button" className="icon-button" onClick={onClose} aria-label="Close quick jump">
              <X size={16} />
            </button>
          </div>
          <Command.List>
            <Command.Empty>No matching commands or tickets.</Command.Empty>
            <Command.Group heading="Navigate">
              {NAV_ITEMS.map((item) => (
                <Command.Item
                  key={item.path}
                  value={`navigate ${item.label} ${item.path}`}
                  onSelect={() => onNavigatePath(item.path)}
                >
                  <span className="cmd-item-title">{item.label}</span>
                  {item.shortcut && <kbd className="cmd-chip">{item.shortcut}</kbd>}
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading="Act">
              {ACTIONS.map((item) => (
                <Command.Item
                  key={item.action}
                  value={`action ${item.label}`}
                  onSelect={() => onAction(item.action)}
                >
                  <span className="cmd-item-title">{item.label}</span>
                  {item.shortcut && <kbd className="cmd-chip">{item.shortcut}</kbd>}
                </Command.Item>
              ))}
            </Command.Group>
            {repos.length > 0 && (
              <Command.Group heading="Repositories">
                {repos.map((repo) => (
                  <Command.Item
                    key={repo.id}
                    value={`repository ${repo.name} ${repo.github_full_name ?? ""}`}
                    onSelect={() => onSelectRepo(repo.id)}
                  >
                    <span className="cmd-item-title">{repo.name}</span>
                    <span className="cmd-item-meta">{repo.tickets_active} active</span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}
            {recents.length > 0 && (
              <Command.Group heading="Recent">
                {recents.map((ticket) => (
                  <Command.Item
                    key={`recent-${ticket.id}`}
                    value={`recent ${ticket.title} ${ticket.id}`}
                    onSelect={() => onNavigate(ticket)}
                  >
                    <span className="cmd-item-title">{ticket.title}</span>
                    <span className="cmd-item-meta">recent · {ticket.id.slice(0, 8)}</span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}
            {loading && <div className="cmd-empty">Reading the studio roster…</div>}
            {!loading && tickets.length === 0 && (
              <Command.Empty>No tickets in the studio yet.</Command.Empty>
            )}
            {!loading && tickets.length > 0 && (
              <Command.Group heading="Tickets">
                {tickets.map((ticket) => (
                  <Command.Item
                    key={ticket.id}
                    value={`${ticket.title} ${ticket.id} ${ticket.status}`}
                    onSelect={() => onNavigate(ticket)}
                  >
                    <span className="cmd-item-title">{ticket.title}</span>
                    <span className="cmd-item-meta">
                      {ticket.id.slice(0, 8)} · {ticket.status.replaceAll("_", " ")}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            )}
          </Command.List>
        </Command>
        <div className="cmd-footer">
          <span>
            <kbd>↑</kbd> <kbd>↓</kbd> navigate
          </span>
          <span>
            <kbd>↵</kbd> open
          </span>
          <span>
            <kbd>esc</kbd> close
          </span>
        </div>
      </div>
    </div>
  );
}
