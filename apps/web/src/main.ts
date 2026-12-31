/** Dev Studio OS — Review Cockpit shell (D-3.3). */
import { fetchTickets, renderBoard, type TicketRow } from "./board";
import { fetchCockpit, renderCockpit } from "./cockpit";
import { answerEscalation, fetchEscalations, renderInbox, type EscalationRow } from "./inbox";
import { fetchMetrics, renderMetrics, verifyChain } from "./metrics";
import { openQuickJump } from "./quickjump";
import { fetchTeam, renderTeam } from "./team";
import { NAV, parseRoute, routePath, type Route } from "./router";
import "./styles.css";
import { bindShortcuts } from "./shortcuts";
import { LiveStore } from "./store";

export const APP_NAME = "Dev Studio OS";

const store = new LiveStore();

async function wsUrl(): Promise<string | null> {
  const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
  const token = window.localStorage.getItem("studio.humanToken") ?? "";
  if (!token) return null;
  const response = await fetch("/api/v1/ws-ticket", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) return null;
  const payload = (await response.json()) as { ticket?: string };
  if (typeof payload.ticket !== "string") return null;
  return `${scheme}//${window.location.host}/ws?ticket=${encodeURIComponent(payload.ticket)}`;
}

function render(root: HTMLElement, route: Route): void {
  root.replaceChildren();
  const nav = document.createElement("nav");
  nav.setAttribute("aria-label", "Primary");
  for (const item of NAV) {
    const link = document.createElement("a");
    link.href = item.path;
    link.textContent = item.label;
    link.setAttribute("aria-current", route.name === item.name ? "page" : "false");
    nav.append(link);
  }
  const main = document.createElement("main");
  const heading = document.createElement("h1");
  heading.textContent = route.name === "cockpit" ? `Ticket ${route.ticketId}` : route.name;
  main.append(heading);
  root.append(nav, main);
  if (route.name === "board") {
    void fetchTickets()
      .then((tickets: TicketRow[]) => renderBoard(main, tickets))
      .catch((error: unknown) => showError(main, error));
  }
  if (route.name === "cockpit") {
    void fetchCockpit(route.ticketId)
      .then(({ ticket, stages, tamper, visual, spec, diff, checks }) =>
        renderCockpit(main, ticket, stages, tamper, visual, spec, diff, checks, () =>
          render(document.body, route),
        ),
      )
      .catch((error: unknown) => showError(main, error));
  }
  if (route.name === "inbox") {
    void loadInbox(main).catch((error: unknown) => showError(main, error));
  } else {
    inboxState = null;
  }
  if (route.name === "team") {
    void fetchTeam()
      .then((team) => renderTeam(main, team))
      .catch((error: unknown) => showError(main, error));
  }
  if (route.name === "metrics") {
    void Promise.all([fetchMetrics(), verifyChain()])
      .then(([m, chain]) => renderMetrics(main, m, chain))
      .catch((error: unknown) => showError(main, error));
  }
}

function showError(main: HTMLElement, error: unknown): void {
  const node = document.createElement("p");
  node.className = "emptyset";
  node.textContent = `Failed to load: ${error instanceof Error ? error.message : String(error)}`;
  main.append(node);
}

function navigate(route: Route): void {
  window.history.pushState({}, "", routePath(route));
  render(document.body, route);
}

interface InboxState {
  readonly main: HTMLElement;
  readonly rows: EscalationRow[];
  index: number;
}

let inboxState: InboxState | null = null;

function drawInbox(): void {
  const state = inboxState;
  if (state === null) return;
  renderInbox(
    state.main,
    state.rows,
    state.index,
    (i) => { state.index = i; drawInbox(); },
    (row, answer) => {
      const token = window.localStorage.getItem("studio.humanToken") ?? "";
      void answerEscalation(row.id, answer, "human", token).then(() => loadInbox(state.main));
    },
  );
}

async function loadInbox(main: HTMLElement): Promise<void> {
  const rows = await fetchEscalations();
  const previous = inboxState?.main === main ? inboxState.index : 0;
  inboxState = { main, rows, index: Math.min(previous, Math.max(0, rows.length - 1)) };
  drawInbox();
}

function moveInboxSelection(delta: number): void {
  const state = inboxState;
  if (state === null || state.rows.length === 0) return;
  state.index = Math.max(0, Math.min(state.rows.length - 1, state.index + delta));
  drawInbox();
}

export function start(): void {
  const current = parseRoute(window.location.pathname);
  render(document.body, current);
  window.addEventListener("popstate", () => render(document.body, parseRoute(window.location.pathname)));
  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest("a") : null;
    if (!(target instanceof HTMLAnchorElement)) return;
    if (target.target && target.target !== "_self") return;
    const href = target.getAttribute("href");
    if (!href || !href.startsWith("/") || href.startsWith("//") || href.startsWith("/api/")) return;
    event.preventDefault();
    navigate(parseRoute(new URL(target.href).pathname));
  });
  bindShortcuts(window, {
    "mod+k": () => {
      void fetchTickets().then((tickets) => {
        openQuickJump(tickets, (t) => navigate({ name: "cockpit", ticketId: t.id }));
      });
    },
    "mod+shift+k": () => navigate({ name: "inbox" }),
    j: () => { moveInboxSelection(1); },
    k: () => { moveInboxSelection(-1); },
    "1": () => navigate({ name: "board" }),
    "2": () => navigate({ name: "inbox" }),
    "3": () => navigate({ name: "metrics" }),
  });
  store.onStateChange((state) => {
    document.body.dataset.connection = state;
  });
  void wsUrl()
    .then((url) => {
      if (url) store.connect(url);
      else document.body.dataset.connection = "closed";
    })
    .catch(() => {
      document.body.dataset.connection = "closed";
    });
}

if (typeof window !== "undefined") start();
