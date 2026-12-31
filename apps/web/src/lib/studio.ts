import { apiFetch } from "./api";

export interface StudioState {
  readonly halted: boolean;
  readonly reason: string | null;
  readonly changed_by: string | null;
  readonly changed_at: string | null;
  readonly seq: number | null;
}

export const RUNNING_STATE: StudioState = {
  halted: false,
  reason: null,
  changed_by: null,
  changed_at: null,
  seq: null,
};

export async function fetchStudioState(): Promise<StudioState> {
  return apiFetch<StudioState>("/api/v1/studio/state", { method: "GET" });
}

export async function haltStudio(reason: string): Promise<StudioState> {
  return apiFetch<StudioState>("/api/v1/studio/halt", { method: "POST", body: { reason } });
}

export async function resumeStudio(reason: string): Promise<StudioState> {
  return apiFetch<StudioState>("/api/v1/studio/resume", { method: "POST", body: { reason } });
}

export async function fetchWsTicket(): Promise<{ readonly ticket: string }> {
  return apiFetch<{ readonly ticket: string }>("/api/v1/ws-ticket", { method: "POST" });
}

export interface Health {
  readonly status: string;
  readonly database: boolean;
  readonly audit_chain_ok: boolean;
  readonly audit_detail: string;
  readonly config_violations: ReadonlyArray<string>;
  readonly version: string;
}

export async function fetchHealth(): Promise<Health> {
  return apiFetch<Health>("/api/v1/healthz", { method: "GET", auth: false });
}
