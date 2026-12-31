/** Screen 4 — Employees, Routing & Eval Lab at /team (D-3.7). */

export interface RoleRow {
  readonly role: string;
  readonly model_id: string;
  readonly provider: string;
  readonly family: string;
  readonly input_usd_per_mtok: number;
  readonly output_usd_per_mtok: number;
}

export interface LaneRow {
  readonly name: string;
  readonly autonomy: string;
  readonly globs: ReadonlyArray<string>;
}

export interface TeamPayload {
  readonly roles: ReadonlyArray<RoleRow>;
  readonly maker_checker_ok: boolean;
  readonly lanes: ReadonlyArray<LaneRow>;
}

export async function fetchTeam(): Promise<TeamPayload> {
  const response = await fetch("/api/v1/team");
  if (!response.ok) return { roles: [], maker_checker_ok: false, lanes: [] };
  return (await response.json()) as TeamPayload;
}

export function renderTeam(root: HTMLElement, team: TeamPayload): void {
  root.replaceChildren();
  const lock = document.createElement("p");
  lock.className = "maker-checker";
  lock.dataset.ok = String(team.maker_checker_ok);
  lock.textContent = team.maker_checker_ok
    ? "DS-03 lock: Builder and Reviewer are different families"
    : "DS-03 VIOLATED: Builder and Reviewer share a family";
  root.append(lock);

  const roles = document.createElement("ul");
  roles.className = "roles";
  for (const role of team.roles) {
    const item = document.createElement("li");
    item.textContent = `${role.role}: ${role.model_id} (${role.provider}, ${role.family}) — $${role.input_usd_per_mtok}/M in, $${role.output_usd_per_mtok}/M out`;
    item.dataset.usd = String(role.output_usd_per_mtok);
    roles.append(item);
  }
  root.append(roles);

  const lanes = document.createElement("section");
  lanes.className = "lanes";
  for (const lane of team.lanes) {
    const row = document.createElement("div");
    row.className = "lane-row";
    row.dataset.lane = lane.name;
    row.textContent = `${lane.name} — ${lane.autonomy} — ${lane.globs.join(", ")}`;
    lanes.append(row);
  }
  root.append(lanes);
}
