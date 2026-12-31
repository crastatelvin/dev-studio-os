import { useEffect, useState } from "react";
import { Command } from "cmdk";
import { MagnifyingGlass, X } from "@phosphor-icons/react";
import { fetchTickets, type TicketRow } from "../board";

interface QuickJumpProps {
  readonly onClose: () => void;
  readonly onNavigate: (ticket: TicketRow) => void;
}

export function QuickJump({ onClose, onNavigate }: QuickJumpProps) {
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
