import { useCallback, useEffect, useState } from "react";
import { motion } from "motion/react";
import {
  ChartLineUp,
  Command as CommandIcon,
  MagnifyingGlass,
  SidebarSimple,
  SquaresFour,
  Tray,
  UsersThree,
} from "@phosphor-icons/react";
import { Toaster } from "sonner";
import { NAV, parseRoute, routePath, type Route } from "./router";
import { fetchEscalations } from "./inbox";
import { QuickJump } from "./components/QuickJump";
import { Board } from "./screens/Board";
import { Cockpit } from "./screens/Cockpit";
import { Inbox } from "./screens/Inbox";
import { Team } from "./screens/Team";
import { Metrics } from "./screens/Metrics";

const ROUTE_TITLE: Record<Route["name"], string> = {
  board: "Studio Floor",
  cockpit: "Review Cockpit",
  inbox: "Escalation Inbox",
  team: "Team & Eval Lab",
  metrics: "DORA & Audit",
};

const NAV_META: Record<
  Exclude<Route["name"], "cockpit">,
  { label: string; icon: typeof SquaresFour }
> = {
  board: { label: "Studio Floor", icon: SquaresFour },
  inbox: { label: "Inbox", icon: Tray },
  team: { label: "Pod", icon: UsersThree },
  metrics: { label: "Trust", icon: ChartLineUp },
};

export function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.pathname));
  const [quickJumpOpen, setQuickJumpOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [connection, setConnection] = useState<"local" | "connecting" | "live">("local");
  const [inboxCount, setInboxCount] = useState(0);

  const navigate = useCallback((next: Route) => {
    window.history.pushState({}, "", routePath(next));
    setRoute(next);
  }, []);

  useEffect(() => {
    let active = true;
    const refresh = () => {
      fetchEscalations()
        .then((rows) => {
          if (active) setInboxCount(rows.length);
        })
        .catch(() => {
          if (active) setInboxCount(0);
        });
    };
    refresh();
    window.addEventListener("studio:escalations", refresh);
    return () => {
      active = false;
      window.removeEventListener("studio:escalations", refresh);
    };
  }, []);

  useEffect(() => {
    const onPop = () => setRoute(parseRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        if (event.key === "Escape") setQuickJumpOpen(false);
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setQuickJumpOpen(true);
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.shiftKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        navigate({ name: "inbox" });
        return;
      }
      if (event.key === "1") navigate({ name: "board" });
      if (event.key === "2") navigate({ name: "inbox" });
      if (event.key === "3") navigate({ name: "metrics" });
      if (event.key === "4") navigate({ name: "team" });
      if (event.key === "Escape") setQuickJumpOpen(false);
      if (event.key === "[") setCollapsed((value) => !value);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate]);

  useEffect(() => {
    const token = window.localStorage.getItem("studio.humanToken") ?? "";
    if (!token) return;
    let cancelled = false;
    let socket: WebSocket | null = null;
    setConnection("connecting");
    void fetch("/api/v1/ws-ticket", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (response) => (response.ok ? ((await response.json()) as { ticket?: string }) : null))
      .then((payload) => {
        if (cancelled || !payload?.ticket) return;
        const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
        socket = new WebSocket(
          `${scheme}//${window.location.host}/ws?ticket=${encodeURIComponent(payload.ticket)}`,
        );
        socket.addEventListener("open", () => setConnection("live"));
        socket.addEventListener("close", () => setConnection("local"));
        socket.addEventListener("error", () => setConnection("local"));
      })
      .catch(() => {
        if (!cancelled) setConnection("local");
      });
    return () => {
      cancelled = true;
      socket?.close();
    };
  }, []);

  const routeLabel = route.name === "cockpit" ? `CASE / ${route.ticketId.slice(0, 8)}` : ROUTE_TITLE[route.name];

  return (
    <div className={`app-shell${collapsed ? " is-collapsed" : ""}`}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <aside className="sidebar" aria-label="Studio navigation">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            DS
          </div>
          <div className="brand-copy">
            <span className="brand-name">Dev Studio</span>
            <span className="brand-sub">OS / v1.0</span>
          </div>
        </div>

        <div className="workspace-switcher">
          <div className="workspace-orb" aria-hidden="true" />
          <div className="workspace-copy">
            <span className="workspace-label">Workspace</span>
            <span className="workspace-name">atelier / local</span>
          </div>
          <span className="workspace-status" aria-hidden="true" />
        </div>

        <nav className="side-nav" aria-label="Primary">
          {NAV.map((item) => {
            const meta = NAV_META[item.name];
            const Icon = meta.icon;
            const active = route.name === item.name;
            return (
              <a
                key={item.name}
                href={item.path}
                className={`nav-item${active ? " is-active" : ""}`}
                aria-current={active ? "page" : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  navigate({ name: item.name });
                }}
              >
                <Icon size={19} weight={active ? "fill" : "regular"} />
                <span>{meta.label}</span>
                {item.name === "inbox" && inboxCount > 0 && <span className="nav-count">{inboxCount}</span>}
              </a>
            );
          })}
        </nav>

        <div className="sidebar-spacer" />

        <div className="sidebar-bottom">
          <button
            type="button"
            className="halt-button"
            onClick={() => setQuickJumpOpen(false)}
          >
            <span className="halt-dot" />
            <span>
              <strong>Hold to halt</strong>
              <small>emergency studio pause</small>
            </span>
          </button>
          <div className="operator">
            <div className="operator-avatar">DC</div>
            <div className="operator-copy">
              <strong>Dev Crasta</strong>
              <small>Human lead</small>
            </div>
          </div>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-button collapse-button"
              onClick={() => setCollapsed((value) => !value)}
              aria-label="Toggle navigation"
            >
              <SidebarSimple size={18} />
            </button>
            <div className="breadcrumbs" aria-label="Breadcrumb">
              <span>Studio</span>
              <span className="crumb-sep">/</span>
              <strong>{routeLabel}</strong>
            </div>
          </div>
          <div className="topbar-right">
            <button type="button" className="cmd-trigger" onClick={() => setQuickJumpOpen(true)}>
              <MagnifyingGlass size={16} />
              <span>Jump to anything</span>
              <kbd>
                <CommandIcon size={11} /> K
              </kbd>
            </button>
            <div className={`live-pill live-${connection}`} title="Local live connection">
              <span className="live-dot" />
              {connection === "live" ? "Live" : connection === "connecting" ? "Linking" : "Local"}
            </div>
          </div>
        </header>

        <main id="main-content" className="page" tabIndex={-1}>
          <motion.div
            key={route.name === "cockpit" ? route.ticketId : route.name}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
          >
            {route.name === "board" && <Board onOpenCockpit={(ticketId) => navigate({ name: "cockpit", ticketId })} />}
            {route.name === "cockpit" && <Cockpit ticketId={route.ticketId} />}
            {route.name === "inbox" && <Inbox />}
            {route.name === "team" && <Team />}
            {route.name === "metrics" && <Metrics />}
          </motion.div>
        </main>

        <nav className="mobile-nav" aria-label="Mobile navigation">
          {NAV.map((item) => {
            const active = route.name === item.name;
            const meta = NAV_META[item.name];
            return (
              <a
                key={item.name}
                href={item.path}
                className={active ? "is-active" : undefined}
                aria-current={active ? "page" : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  navigate({ name: item.name });
                }}
              >
                {meta.label}
              </a>
            );
          })}
        </nav>
      </div>

      {quickJumpOpen && (
        <QuickJump
          onClose={() => setQuickJumpOpen(false)}
          onNavigate={(target) => {
            setQuickJumpOpen(false);
            navigate({ name: "cockpit", ticketId: target.id });
          }}
        />
      )}
      <Toaster
        theme="dark"
        position="bottom-right"
        toastOptions={{
          style: {
            background: "var(--color-surface-2)",
            color: "var(--color-fg)",
            border: "1px solid var(--color-border)",
            boxShadow: "var(--shadow-overlay)",
            fontFamily: "var(--font-sans)",
          },
        }}
      />
    </div>
  );
}
