import { apiFetch } from "./api";

export interface Me {
  readonly authenticated: boolean;
  readonly actor: string;
  readonly display_name: string;
  readonly email: string | null;
  readonly auth_method: string;
  readonly roles: ReadonlyArray<string>;
  readonly capabilities: ReadonlyArray<string>;
  readonly oidc_enabled: boolean;
  readonly operator_name: string;
}

export const ANONYMOUS_ME: Me = {
  authenticated: false,
  actor: "guest",
  display_name: "Read-only viewer",
  email: null,
  auth_method: "none",
  roles: ["viewer"],
  capabilities: ["read"],
  oidc_enabled: false,
  operator_name: "Human lead",
};

export async function fetchMe(): Promise<Me> {
  return apiFetch<Me>("/api/v1/me", { method: "GET" });
}

export function can(me: Me, capability: string): boolean {
  return me.capabilities.includes(capability);
}
