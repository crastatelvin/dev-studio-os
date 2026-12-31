export const STUDIO_EVENTS = {
  tickets: "studio:tickets",
  escalations: "studio:escalations",
  state: "studio:state",
  repositories: "studio:repositories",
  audit: "studio:audit",
  evals: "studio:evals",
  updates: "studio:updates",
} as const;

export type StudioEventName = (typeof STUDIO_EVENTS)[keyof typeof STUDIO_EVENTS];

export interface StudioEventDetail {
  readonly type: string;
  readonly ticket_id?: string;
  readonly escalation_id?: string;
  readonly seq?: number;
  readonly status?: string;
  readonly reason?: string;
  readonly event?: string;
}

export function emitStudioEvent(name: StudioEventName, detail: StudioEventDetail | null = null): void {
  window.dispatchEvent(new CustomEvent(name, { detail }));
}

export function onStudioEvent(
  name: StudioEventName,
  handler: (detail: StudioEventDetail | null) => void,
): () => void {
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<StudioEventDetail | null>).detail ?? null;
    handler(detail);
  };
  window.addEventListener(name, listener);
  return () => window.removeEventListener(name, listener);
}

export function parseWsFrame(payload: unknown): StudioEventDetail[] {
  if (typeof payload !== "object" || payload === null) return [];
  const record = payload as Record<string, unknown>;
  if (record.type === "events" && Array.isArray(record.events)) {
    return record.events.filter(
      (event): event is StudioEventDetail =>
        typeof event === "object" &&
        event !== null &&
        typeof (event as { type?: unknown }).type === "string",
    );
  }
  if (typeof record.type === "string") return [record as unknown as StudioEventDetail];
  if (Array.isArray(payload)) {
    return payload.filter(
      (event): event is StudioEventDetail =>
        typeof event === "object" &&
        event !== null &&
        typeof (event as { type?: unknown }).type === "string",
    );
  }
  return [];
}

export function mapEventType(type: string): StudioEventName | null {
  switch (type) {
    case "ticket.updated":
    case "ticket.created":
    case "ticket.transitioned":
      return STUDIO_EVENTS.tickets;
    case "escalation.created":
    case "escalation.answered":
      return STUDIO_EVENTS.escalations;
    case "audit.appended":
      return STUDIO_EVENTS.audit;
    case "eval.completed":
      return STUDIO_EVENTS.evals;
    case "studio.halted":
    case "studio.resumed":
      return STUDIO_EVENTS.state;
    case "repository.updated":
      return STUDIO_EVENTS.repositories;
    default:
      return null;
  }
}

export class EventDeduper {
  private readonly seen = new Set<string>();
  private readonly order: string[] = [];

  constructor(private readonly max = 80) {}

  accept(event: StudioEventDetail): boolean {
    const key = [
      event.type,
      event.ticket_id ?? event.escalation_id ?? "",
      event.seq ?? "",
      event.status ?? "",
      event.event ?? "",
    ].join(":");
    if (this.seen.has(key)) return false;
    this.seen.add(key);
    this.order.push(key);
    while (this.order.length > this.max) {
      const oldest = this.order.shift();
      if (oldest !== undefined) this.seen.delete(oldest);
    }
    return true;
  }
}
