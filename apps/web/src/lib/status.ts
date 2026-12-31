import { apiFetch } from "./api";

export interface QueueHealth {
  readonly pending: number;
  readonly running: number;
  readonly failed: number;
  readonly done: number;
  readonly oldest_pending_age_seconds: number | null;
  readonly oldest_lease_age_seconds: number | null;
}

export interface WorkerHealth {
  readonly status: string;
  readonly active_leases: number;
  readonly lease_owners: ReadonlyArray<string>;
  readonly last_lease_expires_at: string | null;
}

export interface ProviderHealth {
  readonly name: string;
  readonly state: string;
  readonly configured: boolean;
}

export interface SystemStatus {
  readonly checked_at: string;
  readonly status: string;
  readonly api: string;
  readonly database: boolean;
  readonly audit_chain_ok: boolean;
  readonly audit_anchored: boolean;
  readonly audit_detail: string;
  readonly audit_first_bad_seq: number | null;
  readonly queue: QueueHealth;
  readonly worker: WorkerHealth;
  readonly providers: ReadonlyArray<ProviderHealth>;
}

export async function fetchSystemStatus(): Promise<SystemStatus | null> {
  try {
    return await apiFetch<SystemStatus>("/api/v1/status");
  } catch {
    return null;
  }
}
