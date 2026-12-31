import { apiFetch } from "./api";

export interface Repository {
  readonly id: string;
  readonly name: string;
  readonly local_path: string;
  readonly default_branch: string;
  readonly github_full_name: string | null;
  readonly budget_ceiling_usd: number | null;
  readonly reviewer_assignee: string | null;
  readonly tickets_total: number;
  readonly tickets_active: number;
  readonly cost_spent_usd: number;
  readonly merged_tickets: number;
  readonly rejected_tickets: number;
  readonly success_rate: number | null;
}

export interface GlobTrust {
  readonly path_glob: string;
  readonly lane: string;
  readonly clean_merged_prs: number;
  readonly consecutive_clean_prs: number;
  readonly reverts: number;
  readonly tampers: number;
  readonly locked: boolean;
  readonly suggested_lane: string | null;
  readonly required_clean_prs: number;
  readonly reason: string;
}

export interface TrustReport {
  readonly repo_id: string;
  readonly mode: string;
  readonly globs: ReadonlyArray<GlobTrust>;
  readonly suggestions: ReadonlyArray<GlobTrust>;
}

export interface RepositoryCreate {
  readonly name: string;
  readonly local_path: string;
  readonly default_branch: string;
  readonly github_full_name?: string | null;
}

export interface RepositoryUpdate {
  readonly budget_ceiling_usd?: number | null;
  readonly reviewer_assignee?: string | null;
}

export async function fetchRepositories(): Promise<Repository[]> {
  return apiFetch<Repository[]>("/api/v1/repositories", { method: "GET" });
}

export async function createRepository(input: RepositoryCreate): Promise<Repository> {
  return apiFetch<Repository>("/api/v1/repositories", { method: "POST", body: input });
}

export async function updateRepository(id: string, input: RepositoryUpdate): Promise<Repository> {
  return apiFetch<Repository>("/api/v1/repositories/" + encodeURIComponent(id), {
    method: "PATCH",
    body: input,
  });
}

export async function fetchRepositoryTrust(id: string): Promise<TrustReport> {
  return apiFetch<TrustReport>("/api/v1/repositories/" + encodeURIComponent(id) + "/trust", { method: "GET" });
}
