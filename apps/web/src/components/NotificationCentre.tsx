import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Bell, BellSlash, CircleNotch, WarningCircle } from "@phosphor-icons/react";
import { toast } from "sonner";
const FOCUSABLE =
  "button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";

import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  type NotificationItem,
} from "../lib/notifications";

const GROUPS: ReadonlyArray<{ readonly key: string; readonly label: string }> = [
  { key: "needs_you", label: "Needs you" },
  { key: "studio_activity", label: "Studio activity" },
  { key: "system", label: "System" },
];

function formatTime(value: string | null): string {
  if (!value) return "just now";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "just now" : date.toLocaleString();
}

export function NotificationCentre({
  authenticated,
  onOpen,
  onRequireAuth,
  showNeedsYou,
  showSystem,
}: {
  readonly authenticated: boolean;
  readonly onOpen: (href: string) => void;
  readonly onRequireAuth: () => void;
  readonly showNeedsYou: boolean;
  readonly showSystem: boolean;
}) {
  const [items, setItems] = useState<ReadonlyArray<NotificationItem>>([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const panelRef = useRef<HTMLElement>(null);
  const visibleItems = items.filter(
    (item) =>
      item.category === "studio_activity" ||
      (item.category === "needs_you" && showNeedsYou) ||
      (item.category === "system" && showSystem),
  );
  const visibleUnread = visibleItems.filter((item) => !item.read).length;

  const load = useCallback(() => {
    fetchNotifications()
      .then((payload) => {
        setItems(payload.items);
        setUnread(payload.unread_count);
        setError(null);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Could not load notifications");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 30_000);
    const onChange = () => load();
    window.addEventListener("studio:escalations", onChange);
    window.addEventListener("studio:tickets", onChange);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("studio:escalations", onChange);
      window.removeEventListener("studio:tickets", onChange);
    };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    window.setTimeout(() => panel?.focus(), 0);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        return;
      }
      if (event.key !== "Tab" || !panel) return;
      const items = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) {
        event.preventDefault();
        panel.focus();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (!first || !last) return;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  function toggle() {
    setOpen((value) => !value);
    if (!open) load();
  }

  async function openItem(item: NotificationItem) {
    if (!item.read && authenticated) {
      try {
        const result = await markNotificationRead(item.id);
        setUnread(result.unread_count);
        setItems((current) =>
          current.map((row) => (row.id === item.id ? { ...row, read: true } : row)),
        );
      } catch {
        // The deep link still works if read-state sync is unavailable.
      }
    }
    setOpen(false);
    onOpen(item.href);
  }

  async function markAll() {
    if (!authenticated) {
      onRequireAuth();
      toast.info("Sign in to mark notifications read.");
      return;
    }
    setBusy(true);
    try {
      const result = await markAllNotificationsRead();
      setUnread(result.unread_count);
      setItems((current) => current.map((row) => ({ ...row, read: true })));
      toast.success("All notifications marked read.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not mark notifications read.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="icon-button notification-bell"
        onClick={toggle}
        aria-label={visibleUnread > 0 ? `Notifications, ${visibleUnread} unread` : "Notifications"}
        aria-expanded={open}
        aria-haspopup="dialog"
      >
        <Bell size={18} weight={unread > 0 ? "fill" : "regular"} />
        {visibleUnread > 0 && (
          <span className="notification-count">{visibleUnread > 99 ? "99+" : visibleUnread}</span>
        )}
      </button>
      {open &&
        createPortal(
          <div
            className="notification-overlay"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) setOpen(false);
            }}
          >
            <section
              className="notification-panel"
              role="dialog"
              aria-label="Notifications"
              aria-modal="true"
              tabIndex={-1}
              ref={panelRef}
            >
              <header className="notification-head">
                <div>
                  <p className="eyebrow">Studio signals</p>
                  <h2>Notifications</h2>
                </div>
                <button
                  type="button"
                  className="btn"
                  onClick={markAll}
                  disabled={busy || unread === 0}
                >
                  {busy ? <CircleNotch size={14} className="spin" /> : null}
                  Mark all read
                </button>
              </header>
              {error && (
                <p className="form-error" role="alert">
                  <WarningCircle size={14} /> {error}
                </p>
              )}
              {loading && <p className="loading-state">Checking the studio signals…</p>}
              {!loading && visibleItems.length === 0 && (
                <div className="notification-empty">
                  <BellSlash size={24} />
                  <p>You&apos;re all caught up.</p>
                  <span>No open escalations, review waits, or chain issues.</span>
                </div>
              )}
              {!loading &&
                visibleItems.length > 0 &&
                GROUPS.map((group) => {
                  const rows = visibleItems.filter((item) => item.category === group.key);
                  if (rows.length === 0) return null;
                  return (
                    <div key={group.key} className="notification-group">
                      <h3>{group.label}</h3>
                      <ul>
                        {rows.map((item) => (
                          <li key={item.id}>
                            <button
                              type="button"
                              className={"notification-item" + (item.read ? " is-read" : "")}
                              data-severity={item.severity}
                              onClick={() => void openItem(item)}
                            >
                              <span className="notification-severity">{item.severity}</span>
                              <span className="notification-copy">
                                <strong>{item.title}</strong>
                                <span>{item.body}</span>
                                <small>{formatTime(item.created_at)}</small>
                              </span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })}
              {!authenticated && (
                <p className="settings-note">
                  Sign in to persist read state across your session.
                </p>
              )}
            </section>
          </div>,
          document.body,
        )}
    </>
  );
}
