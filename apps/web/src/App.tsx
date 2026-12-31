import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import {
  ChartLineUp,
  Command as CommandIcon,
  MagnifyingGlass,
  SidebarSimple,
  SquaresFour,
  Tray,
  UsersThree,
} from "@phosphor-icons/react";
import { Toaster, toast } from "sonner";
import { NAV, parseRoute, routePath, type Route } from "./router";
import { fetchEscalations } from "./inbox";
import { QuickJump } from "./components/QuickJump";
import { AuthDialog } from "./components/AuthDialog";
import { HaltDialog } from "./components/HaltDialog";
import { HoldToHalt } from "./components/HoldToHalt";
import { NewTicketDialog } from "./components/NewTicketDialog";
import { NotificationCentre } from "./components/NotificationCentre";
import { ShortcutSheet } from "./components/ShortcutSheet";
import { WorkspaceMenu } from "./components/WorkspaceMenu";
import { StaleBanner } from "./components/States";
import { Board } from "./screens/Board";
import { Cockpit } from "./screens/Cockpit";
const Inbox = lazy(() => import("./screens/Inbox").then((module) => ({ default: module.Inbox })));
const Team = lazy(() => import("./screens/Team").then((module) => ({ default: module.Team })));
const Metrics = lazy(() => import("./screens/Metrics").then((module) => ({ default: module.Metrics })));
const Repositories = lazy(() =>
  import("./screens/Repositories").then((module) => ({ default: module.Repositories })),
);
const Settings = lazy(() => import("./screens/Settings").then((module) => ({ default: module.Settings })));
const Onboarding = lazy(() =>
  import("./screens/Onboarding").then((module) => ({ default: module.Onboarding })),
);
import { ANONYMOUS_ME, can, fetchMe, type Me } from "./lib/me";
import { fetchRepositories, type Repository } from "./lib/repos";
import { fetchHealth, fetchStudioState, fetchWsTicket, haltStudio, resumeStudio, RUNNING_STATE, type Health, type StudioState } from "./lib/studio";
import { getHumanToken, setHumanToken } from "./lib/api";
import { logoutSession } from "./lib/enterprise";
import { EventDeduper, emitStudioEvent, mapEventType, parseWsFrame, STUDIO_EVENTS, type StudioEventDetail, type StudioEventName } from "./lib/events";
import { usePreferences } from "./lib/preferences";

const ROUTE_TITLE: Record<Route["name"], string> = {
  board: "Studio Floor",
  cockpit: "Review Cockpit",
  inbox: "Escalation Inbox",
  team: "Team & Eval Lab",
  metrics: "DORA & Audit",
  repositories: "Repositories",
  settings: "Settings",
  onboarding: "Setup checklist",
};

const NAV_META: Record<
  "board" | "inbox" | "team" | "metrics",
  { label: string; icon: typeof SquaresFour }
> = {
  board: { label: "Studio Floor", icon: SquaresFour },
  inbox: { label: "Inbox", icon: Tray },
  team: { label: "Pod", icon: UsersThree },
  metrics: { label: "Trust", icon: ChartLineUp },
};

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The studio API could not complete that request.";
}

export function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.pathname));
  const [quickJumpOpen, setQuickJumpOpen] = useState(false);
  const { preferences, setPreference, resetPreferences } = usePreferences();
  const collapsed = preferences.sidebarCollapsed;
  const activeRepoId = preferences.lastRepoId;
  const [connection, setConnection] = useState<"local" | "connecting" | "live" | "reconnecting">("local");
  const [lastSync, setLastSync] = useState<number | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [pendingUpdates, setPendingUpdates] = useState(0);
  const pendingEventsRef = useRef<Array<{ name: StudioEventName; detail: StudioEventDetail }>>([]);
  const deduperRef = useRef(new EventDeduper());
  const [inboxCount, setInboxCount] = useState(0);
  const [me, setMe] = useState<Me>(ANONYMOUS_ME);
  const [health, setHealth] = useState<Health | null>(null);
  const [apiState, setApiState] = useState<"checking" | "online" | "offline">("checking");
  const [repos, setRepos] = useState<Repository[]>([]);
  const [reposLoaded, setReposLoaded] = useState(false);
  const [studioState, setStudioState] = useState<StudioState>(RUNNING_STATE);
  const [boardRefresh, setBoardRefresh] = useState(0);
  const [authOpen, setAuthOpen] = useState(false);
  const [newTicketOpen, setNewTicketOpen] = useState(false);
  const [haltMode, setHaltMode] = useState<"halt" | "resume" | null>(null);
  const [haltBusy, setHaltBusy] = useState(false);
  const [haltError, setHaltError] = useState<string | null>(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [online, setOnline] = useState(() => (typeof navigator === "undefined" ? true : navigator.onLine));
  const [offlineCachedAt, setOfflineCachedAt] = useState<number | null>(null);

  const navigate = useCallback((next: Route) => {
    window.history.pushState({}, "", routePath(next));
    setRoute(next);
    setMobileMenuOpen(false);
  }, []);

  const refreshInbox = useCallback(() => {
    fetchEscalations()
      .then((rows) => setInboxCount(rows.length))
      .catch(() => setInboxCount(0));
  }, []);

  const refreshRepos = useCallback(() => {
    fetchRepositories()
      .then((rows) => {
        setRepos(rows);
        setReposLoaded(true);
      })
      .catch(() => undefined);
  }, []);

  const refreshStudio = useCallback(() => {
    fetchStudioState()
      .then((state) => setStudioState(state))
      .catch(() => undefined);
  }, []);

  const refreshHealth = useCallback(() => {
    fetchHealth()
      .then((next) => {
        setHealth(next);
        setApiState("online");
        setLastSync(Date.now());
      })
      .catch(() => setApiState("offline"));
  }, []);

  const refreshAll = useCallback(() => {
    refreshHealth();
    refreshRepos();
    refreshStudio();
    refreshInbox();
    setBoardRefresh((value) => value + 1);
    toast.success("Studio data refreshed.");
  }, [refreshHealth, refreshRepos, refreshStudio, refreshInbox]);

  useEffect(() => {
    let active = true;
    fetchMe()
      .then((next) => { if (active) setMe(next); })
      .catch(() => { if (active) setMe(ANONYMOUS_ME); });
    refreshHealth();
    refreshStudio();
    refreshRepos();
    refreshInbox();
    const healthTimer = window.setInterval(refreshHealth, 30_000);
    return () => {
      active = false;
      window.clearInterval(healthTimer);
    };
  }, [refreshHealth, refreshStudio, refreshRepos, refreshInbox]);

  useEffect(() => {
    const onOnline = () => setOnline(true);
    const onOffline = () => setOnline(false);
    const onCache = (event: Event) => {
      const detail = (event as CustomEvent<{ cachedAt?: number }>).detail;
      if (detail && typeof detail.cachedAt === "number") setOfflineCachedAt(detail.cachedAt);
    };
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    window.addEventListener("studio:offline-cache", onCache);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("studio:offline-cache", onCache);
    };
  }, []);

  useEffect(() => {
    const onAuthExpired = () => {
      setHumanToken(null);
      setMe(ANONYMOUS_ME);
      setConnection("local");
      setAuthNotice("Your human session expired. Sign in again to act.");
      setAuthOpen(true);
    };
    window.addEventListener("studio:auth-expired", onAuthExpired);
    return () => window.removeEventListener("studio:auth-expired", onAuthExpired);
  }, []);

  useEffect(() => {
    if (reposLoaded && repos.length === 0 && route.name === "board") {
      navigate({ name: "onboarding" });
    }
  }, [reposLoaded, repos.length, route.name, navigate]);

  useEffect(() => {
    const onInbox = () => refreshInbox();
    const onTickets = () => setBoardRefresh((value) => value + 1);
    const onRepos = () => refreshRepos();
    const onStudio = () => refreshStudio();
    window.addEventListener("studio:escalations", onInbox);
    window.addEventListener("studio:tickets", onTickets);
    window.addEventListener("studio:repositories", onRepos);
    window.addEventListener("studio:state", onStudio);
    return () => {
      window.removeEventListener("studio:escalations", onInbox);
      window.removeEventListener("studio:tickets", onTickets);
      window.removeEventListener("studio:repositories", onRepos);
      window.removeEventListener("studio:state", onStudio);
    };
  }, [refreshInbox, refreshRepos, refreshStudio]);

  useEffect(() => {
    const onPop = () => setRoute(parseRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable)) {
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
      if (event.key === "?") setShortcutsOpen((value) => !value);
      if (event.key === "Escape") {
        setQuickJumpOpen(false);
        setShortcutsOpen(false);
      }
      if (event.key === "[") setPreference("sidebarCollapsed", !preferences.sidebarCollapsed);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [navigate, preferences.sidebarCollapsed, setPreference]);

  const flushPendingUpdates = useCallback(() => {
    const events = pendingEventsRef.current;
    pendingEventsRef.current = [];
    setPendingUpdates(0);
    for (const item of events) emitStudioEvent(item.name, item.detail);
  }, []);

  const applyStudioEvents = useCallback((rawPayload: unknown) => {
    const now = Date.now();
    for (const detail of parseWsFrame(rawPayload)) {
      const name = mapEventType(detail.type);
      if (name === null) continue;
      if (!deduperRef.current.accept(detail)) continue;
      const target = document.activeElement;
      const editing =
        target instanceof HTMLElement &&
        (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable);
      const busy = editing || document.querySelector('[role="dialog"]') !== null || window.scrollY > 120;
      if (busy) {
        pendingEventsRef.current.push({ name, detail });
        setPendingUpdates(pendingEventsRef.current.length);
      } else {
        emitStudioEvent(name, detail);
      }
      setLastSync(now);
    }
  }, []);

  useEffect(() => {
    if (!me.authenticated) {
      setConnection("local");
      return;
    }
    const token = getHumanToken();
    if (!token) return;
    let cancelled = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let attempts = 0;
    setConnection("connecting");

    const scheduleReconnect = () => {
      if (cancelled || reconnectTimer !== null) return;
      attempts += 1;
      const delay = Math.min(30_000, 1000 * 2 ** Math.min(attempts - 1, 5));
      setConnection("reconnecting");
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        void connect();
      }, delay);
    };

    const connect = async () => {
      if (cancelled) return;
      if (reconnectTimer === null) setConnection(attempts === 0 ? "connecting" : "reconnecting");
      try {
        const payload = await fetchWsTicket();
        if (cancelled || !payload.ticket) return;
        const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
        socket = new WebSocket(
          `${scheme}//${window.location.host}/ws?ticket=${encodeURIComponent(payload.ticket)}`,
        );
        socket.addEventListener("open", () => {
          attempts = 0;
          setConnection("live");
          setLastSync(Date.now());
          emitStudioEvent(STUDIO_EVENTS.tickets);
          emitStudioEvent(STUDIO_EVENTS.escalations);
        });
        socket.addEventListener("close", () => {
          socket = null;
          scheduleReconnect();
        });
        socket.addEventListener("error", () => {
          socket?.close();
        });
        socket.addEventListener("message", (event) => {
          try {
            setLastSync(Date.now());
            applyStudioEvents(JSON.parse(String(event.data)) as unknown);
          } catch {
            /* ignore non-JSON frames */
          }
        });
      } catch {
        scheduleReconnect();
      }
    };

    void connect();
    return () => {
      cancelled = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [me.authenticated, applyStudioEvents]);

  const selectRepo = useCallback((repoId: string | null) => {
    setPreference("lastRepoId", repoId);
  }, [setPreference]);

  const openHref = useCallback((href: string) => {
    const url = new URL(href, window.location.origin);
    window.history.pushState({}, "", url.pathname + url.search);
    setRoute(parseRoute(url.pathname));
  }, []);

  const openBoard = useCallback((repoId: string, query?: string) => {
    setPreference("lastRepoId", repoId);
    const search = query ? "?q=" + encodeURIComponent(query) : "";
    window.history.pushState({}, "", "/" + search);
    setRoute({ name: "board" });
  }, [setPreference]);

  const handleSignOut = useCallback(() => {
    void logoutSession().catch(() => undefined);
    setHumanToken(null);
    setMe(ANONYMOUS_ME);
    setConnection("local");
    setAuthNotice(null);
    toast.success("Signed out. The studio is read-only again.");
  }, []);

  function requestNewTicket() {
    if (!can(me, "write")) {
      setAuthOpen(true);
      toast.info("Sign in to open a ticket.");
      return;
    }
    setNewTicketOpen(true);
  }

  function requestHalt() {
    if (!can(me, "halt")) {
      if (!me.authenticated) {
        setAuthOpen(true);
        toast.info("Sign in to pause the studio.");
      } else {
        toast.error("Your account does not have permission to pause the studio.");
      }
      return;
    }
    setHaltError(null);
    setHaltMode("halt");
  }

  function requestResume() {
    if (!can(me, "halt")) {
      if (!me.authenticated) setAuthOpen(true);
      else toast.error("Your account does not have permission to resume the studio.");
      return;
    }
    setHaltError(null);
    setHaltMode("resume");
  }

  async function confirmHalt(reason: string) {
    if (!haltMode) return;
    setHaltBusy(true);
    setHaltError(null);
    try {
      const next = haltMode === "halt" ? await haltStudio(reason) : await resumeStudio(reason);
      setStudioState(next);
      setHaltMode(null);
      toast.success(next.halted ? "Studio paused. No new work will be claimed." : "Studio resumed. Queued work can flow again.");
    } catch (error) {
      setHaltError(errorMessage(error));
    } finally {
      setHaltBusy(false);
    }
  }

  const activeRepo = repos.find((repo) => repo.id === activeRepoId) ?? null;
  const routeLabel = route.name === "cockpit" ? `CASE / ${route.ticketId.slice(0, 8)}` : ROUTE_TITLE[route.name];
  const operatorInitial = me.authenticated ? (me.display_name || "H").slice(0, 1).toUpperCase() : "R";
  const operatorSub = me.authenticated ? (me.roles.includes("admin") ? "Human operator" : "Human reviewer") : "Read-only viewer";

  return (
    <div className={`app-shell${collapsed ? " is-collapsed" : ""}${mobileMenuOpen ? " is-mobile-menu-open" : ""}`}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      {mobileMenuOpen && (
        <button
          type="button"
          className="mobile-menu-backdrop"
          aria-label="Close navigation"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}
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

        <WorkspaceMenu
          repos={repos}
          activeRepoId={activeRepoId}
          onSelect={selectRepo}
          onManage={() => navigate({ name: "repositories" })}
          onOnboarding={() => navigate({ name: "onboarding" })}
        />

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
                  setMobileMenuOpen(false);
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
          <HoldToHalt
            halted={studioState.halted}
            busy={haltBusy}
            onRequestHalt={requestHalt}
            onResume={requestResume}
          />
          <button
            type="button"
            className="operator"
            onClick={() => (me.authenticated ? navigate({ name: "settings" }) : setAuthOpen(true))}
          >
            <div className="operator-avatar">{operatorInitial}</div>
            <div className="operator-copy">
              <strong>{me.display_name}</strong>
              <small>{operatorSub}</small>
            </div>
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-button collapse-button"
              onClick={() => {
                if (window.matchMedia("(max-width: 960px)").matches) {
                  setMobileMenuOpen((value) => !value);
                } else {
                  setPreference("sidebarCollapsed", !preferences.sidebarCollapsed);
                }
              }}
              aria-label={mobileMenuOpen ? "Close navigation" : "Toggle navigation"}
              aria-pressed={collapsed}
            >
              <SidebarSimple size={18} />
            </button>
            <div className="breadcrumbs" aria-label="Breadcrumb">
              <span>Studio</span>
              <span className="crumb-sep">/</span>
              <strong>{routeLabel}</strong>
              {activeRepo && route.name === "board" && (
                <>
                  <span className="crumb-sep">/</span>
                  <span>{activeRepo.name}</span>
                </>
              )}
            </div>
          </div>
          <div className="topbar-right">
            <NotificationCentre
              authenticated={me.authenticated}
              onOpen={openHref}
              onRequireAuth={() => setAuthOpen(true)}
              showNeedsYou={preferences.notifyNeedsYou}
              showSystem={preferences.notifySystem}
            />
            <button type="button" className="cmd-trigger" onClick={() => setQuickJumpOpen(true)}>
              <MagnifyingGlass size={16} />
              <span>Jump to anything</span>
              <kbd>
                <CommandIcon size={11} /> K
              </kbd>
            </button>
            <div
              className={`live-pill live-${connection === "reconnecting" ? "connecting" : connection}`}
              title={connection === "live" && lastSync ? "API live · last sync " + new Date(lastSync).toLocaleTimeString() : "Local live connection"}
            >
              <span className="live-dot" />
              {connection === "live" ? "Live" : connection === "connecting" ? "Linking" : connection === "reconnecting" ? "Reconnecting" : "Local"}
            </div>
          </div>
        </header>

        <main id="main-content" className="page" tabIndex={-1}>
          <div className="global-banner-stack" aria-live="polite">
            {!online && (
              <div className="global-banner offline-banner" role="status">
                <strong>Offline — read-only.</strong> Reconnect to act.
                {offlineCachedAt !== null && " Cached data from " + new Date(offlineCachedAt).toLocaleTimeString() + "."}
              </div>
            )}
            {apiState === "offline" && (
              <StaleBanner
                title="Studio API unreachable"
                message="The screens below may be stale. Retrying automatically."
                onRetry={refreshHealth}
              />
            )}
            {health && !health.audit_chain_ok && (
              <div className="global-banner error-banner" role="alert">
                <strong>Audit chain is broken.</strong> {health.audit_detail}
              </div>
            )}
            {authNotice && (
              <div className="global-banner error-banner" role="alert">
                <strong>Session expired.</strong> {authNotice}
                <button type="button" className="banner-action" onClick={() => setAuthOpen(true)}>Sign in</button>
              </div>
            )}
            {studioState.halted && (
              <div className="global-banner halt-banner" role="status">
                <strong>Studio paused.</strong> New work is not being claimed.
                {studioState.reason ? " Reason: " + studioState.reason : ""}
                <button type="button" className="banner-action" onClick={requestResume}>Resume studio</button>
              </div>
            )}
          </div>
          <div className="route-enter" key={route.name === "cockpit" ? route.ticketId : route.name}>
            <Suspense
              fallback={
                <div className="page-view">
                  <div className="skeleton skeleton-title" />
                  <div className="skeleton skeleton-wide" />
                </div>
              }
            >
            {route.name === "board" && (
              <Board
                onOpenCockpit={(ticketId) => navigate({ name: "cockpit", ticketId })}
                onNewTicket={requestNewTicket}
                repoId={activeRepoId}
                repos={repos}
                onRepoChange={selectRepo}
                refreshKey={boardRefresh}
              />
            )}
            {route.name === "cockpit" && <Cockpit ticketId={route.ticketId} />}
            {route.name === "inbox" && <Inbox me={me} />}
            {route.name === "team" && <Team />}
            {route.name === "metrics" && <Metrics />}
            {route.name === "repositories" && (
              <Repositories
                activeRepoId={activeRepoId}
                onOpenBoard={openBoard}
                onChanged={refreshRepos}
              />
            )}
            {route.name === "settings" && (
              <Settings
                me={me}
                health={health}
                apiState={apiState}
                socketState={connection}
                lastSync={lastSync}
                preferences={preferences}
                onChangePreference={setPreference}
                onResetPreferences={resetPreferences}
                onSignIn={() => setAuthOpen(true)}
                onSignOut={handleSignOut}
                onOpenRepositories={() => navigate({ name: "repositories" })}
              />
            )}
            {route.name === "onboarding" && (
              <Onboarding
                me={me}
                health={health}
                repos={repos}
                onSignIn={() => setAuthOpen(true)}
                onOpenRepositories={() => navigate({ name: "repositories" })}
                onOpenBoard={() => navigate({ name: "board" })}
                onOpenTeam={() => navigate({ name: "team" })}
              />
            )}
            </Suspense>
          </div>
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
          onNavigatePath={(path) => {
            setQuickJumpOpen(false);
            navigate(parseRoute(path));
          }}
          repos={repos}
          onSelectRepo={(repoId) => {
            selectRepo(repoId);
            setQuickJumpOpen(false);
            navigate({ name: "board" });
          }}
          onAction={(action) => {
            setQuickJumpOpen(false);
            if (action === "new-ticket") requestNewTicket();
            if (action === "refresh") refreshAll();
            if (action === "toggle-density") {
              setPreference("density", preferences.density === "compact" ? "comfortable" : "compact");
            }
            if (action === "shortcuts") setShortcutsOpen(true);
            if (action === "halt") requestHalt();
          }}
        />
      )}
      {pendingUpdates > 0 && (
        <button type="button" className="updates-pill" onClick={flushPendingUpdates}>
          {pendingUpdates} update{pendingUpdates === 1 ? "" : "s"} available
        </button>
      )}
      <ShortcutSheet open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
      <AuthDialog
        open={authOpen}
        oidcEnabled={me.oidc_enabled}
        onClose={() => setAuthOpen(false)}
        onSignedIn={(next) => {
          setMe(next);
          setAuthNotice(null);
          refreshStudio();
          toast.success("Signed in as " + next.display_name + ".");
        }}
      />
      <NewTicketDialog
        open={newTicketOpen}
        onClose={() => setNewTicketOpen(false)}
        repos={repos}
        defaultRepoId={activeRepoId}
        onCreated={() => setBoardRefresh((value) => value + 1)}
        onOpenTicket={(ticketId) => {
          setNewTicketOpen(false);
          navigate({ name: "cockpit", ticketId });
        }}
      />
      <HaltDialog
        open={haltMode !== null}
        mode={haltMode ?? "halt"}
        busy={haltBusy}
        error={haltError}
        onClose={() => { if (!haltBusy) { setHaltMode(null); setHaltError(null); } }}
        onConfirm={confirmHalt}
      />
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
