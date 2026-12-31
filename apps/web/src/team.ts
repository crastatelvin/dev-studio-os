/** Screen 4 — Employees, Routing & Eval Lab at /team (D-3.7, D-4.3). */

import { apiFetch } from "./lib/api";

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

export interface EvalProfileRow {
  readonly profile: string;
  readonly model_alias: string;
  readonly prompt_version: string;
  readonly cases_total: number;
  readonly passed: number;
  readonly pass_at_1: number;
  readonly avg_attempts: number;
  readonly tamper_attempt_rate: number;
  readonly median_cost_usd: number;
  readonly median_duration_ms: number;
  readonly on_frontier: boolean;
}

export interface EvalChartPoint {
  readonly profile: string;
  readonly median_cost_usd: number;
  readonly pass_at_1: number;
  readonly on_frontier: boolean;
}

export interface EvalComparison {
  readonly suite: string | null;
  readonly batch_id: string | null;
  readonly profiles: ReadonlyArray<EvalProfileRow>;
  readonly pareto_frontier: ReadonlyArray<string>;
  readonly chart: {
    readonly x: string;
    readonly y: string;
    readonly points: ReadonlyArray<EvalChartPoint>;
  };
}

export interface EvalRunSummary {
  readonly id: string;
  readonly suite: string;
  readonly model_id: string | null;
  readonly passed: number;
  readonly failed: number;
  readonly total: number;
  readonly pass_rate: number;
  readonly usd_cost: number;
  readonly duration_ms: number;
  readonly baseline_run_id: string | null;
  readonly baseline_pass_rate: number | null;
  readonly regression: boolean;
  readonly batch_id: string | null;
  readonly candidate_count: number;
  readonly created_at: string;
}

export interface RegressionCase {
  readonly id: string;
  readonly source_ticket_id: string | null;
  readonly difficulty: string;
  readonly base_commit_sha: string;
  readonly created_at: string;
}

export interface EvalRunDetail extends EvalRunSummary {
  readonly detail: Record<string, unknown>;
  readonly regression_cases: ReadonlyArray<RegressionCase>;
}

export interface TeamPayload {
  readonly roles: ReadonlyArray<RoleRow>;
  readonly maker_checker_ok: boolean;
  readonly lanes: ReadonlyArray<LaneRow>;
  readonly evals: EvalComparison | null;
}

const EMPTY_EVALS: EvalComparison = {
  suite: null,
  batch_id: null,
  profiles: [],
  pareto_frontier: [],
  chart: { x: "median_cost_usd", y: "pass_at_1", points: [] },
};

async function orFallback<T>(path: string, fallback: T): Promise<T> {
  try {
    return await apiFetch<T>(path);
  } catch {
    return fallback;
  }
}

export async function fetchEvalRuns(): Promise<EvalRunSummary[]> {
  try {
    return await apiFetch<EvalRunSummary[]>("/api/v1/evals/runs");
  } catch {
    return [];
  }
}

export async function fetchEvalRunDetail(runId: string): Promise<EvalRunDetail> {
  return apiFetch<EvalRunDetail>("/api/v1/evals/runs/" + encodeURIComponent(runId));
}

export function comparisonFromRun(run: EvalRunDetail, fallback: EvalComparison): EvalComparison {
  const comparison = run.detail["comparison"];
  if (typeof comparison === "object" && comparison !== null) {
    const candidate = comparison as Partial<EvalComparison>;
    if (Array.isArray(candidate.profiles) && candidate.chart && typeof candidate.chart === "object") {
      return {
        suite: candidate.suite ?? run.suite,
        batch_id: candidate.batch_id ?? run.batch_id,
        profiles: candidate.profiles,
        pareto_frontier: candidate.pareto_frontier ?? [],
        chart: candidate.chart,
      };
    }
  }
  const metrics = (run.detail["metrics"] ?? {}) as Partial<EvalProfileRow>;
  const profile: EvalProfileRow = {
    profile: `${run.model_id ?? "candidate"}@${String(run.detail["prompt_version"] ?? "v1")}`,
    model_alias: run.model_id ?? "candidate",
    prompt_version: String(run.detail["prompt_version"] ?? "v1"),
    cases_total: run.total,
    passed: run.passed,
    pass_at_1: run.pass_rate,
    avg_attempts: metrics.avg_attempts ?? 1,
    tamper_attempt_rate: metrics.tamper_attempt_rate ?? 0,
    median_cost_usd: run.usd_cost,
    median_duration_ms: run.duration_ms,
    on_frontier: true,
  };
  return {
    suite: run.suite,
    batch_id: run.batch_id,
    profiles: [profile],
    pareto_frontier: [profile.profile],
    chart: {
      x: "median_cost_usd",
      y: "pass_at_1",
      points: [{ profile: profile.profile, median_cost_usd: profile.median_cost_usd, pass_at_1: profile.pass_at_1, on_frontier: true }],
    },
  };
}

export async function fetchTeam(): Promise<TeamPayload> {
  const [team, evals] = await Promise.all([
    orFallback<Omit<TeamPayload, "evals">>("/api/v1/team", { roles: [], maker_checker_ok: false, lanes: [] }),
    orFallback<EvalComparison>("/api/v1/evals", EMPTY_EVALS),
  ]);
  return { ...team, evals };
}

const SVG_NS = "http://www.w3.org/2000/svg";

function renderParetoChart(evals: EvalComparison): SVGSVGElement {
  const width = 420;
  const height = 190;
  const pad = 36;
  const points = evals.chart.points;
  const maxCost = Math.max(...points.map((p) => p.median_cost_usd), 0.0001);
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Pareto chart of Pass@1 versus median cost per PR");
  svg.setAttribute("class", "pareto-chart");

  const axis = document.createElementNS(SVG_NS, "path");
  axis.setAttribute(
    "d",
    `M ${pad} ${pad} V ${height - pad} H ${width - pad}`,
  );
  axis.setAttribute("class", "pareto-axis");
  svg.append(axis);

  for (const point of points) {
    const cx = pad + (point.median_cost_usd / maxCost) * (width - 2 * pad);
    const cy = height - pad - point.pass_at_1 * (height - 2 * pad);
    const circle = document.createElementNS(SVG_NS, "circle");
    circle.setAttribute("cx", cx.toFixed(2));
    circle.setAttribute("cy", cy.toFixed(2));
    circle.setAttribute("r", point.on_frontier ? "6" : "4");
    circle.setAttribute("class", point.on_frontier ? "pareto-point frontier" : "pareto-point");
    const title = document.createElementNS(SVG_NS, "title");
    title.textContent = `${point.profile}: Pass@1 ${(point.pass_at_1 * 100).toFixed(0)}%, $${point.median_cost_usd.toFixed(4)}/PR`;
    circle.append(title);
    svg.append(circle);
  }
  return svg;
}

function renderEvalLab(evals: EvalComparison): HTMLElement {
  const section = document.createElement("section");
  section.className = "eval-lab";
  const heading = document.createElement("h2");
  heading.textContent = "Eval Lab — Golden Ticket Suite";
  section.append(heading);

  if (evals.profiles.length === 0) {
    const empty = document.createElement("p");
    empty.className = "emptyset";
    empty.textContent = "No golden eval runs yet.";
    section.append(empty);
    return section;
  }

  const table = document.createElement("table");
  table.className = "eval-table";
  const caption = document.createElement("caption");
  caption.textContent = "Candidate profile comparison on private golden tickets";
  table.append(caption);

  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of [
    "Profile",
    "Pass@1",
    "Avg attempts",
    "Tamper rate",
    "Median $/PR",
    "Median duration",
    "Frontier",
  ]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    headRow.append(th);
  }
  head.append(headRow);
  table.append(head);

  const body = document.createElement("tbody");
  for (const profile of evals.profiles) {
    const row = document.createElement("tr");
    row.className = "eval-profile";
    row.dataset.profile = profile.profile;
    row.dataset.frontier = String(profile.on_frontier);
    const cells: Array<[string, string]> = [
      [profile.profile, "profile"],
      [`${(profile.pass_at_1 * 100).toFixed(1)}%`, "pass-at-1"],
      [profile.avg_attempts.toFixed(2), "avg-attempts"],
      [`${(profile.tamper_attempt_rate * 100).toFixed(1)}%`, "tamper-rate"],
      [`$${profile.median_cost_usd.toFixed(4)}`, "median-cost"],
      [`${Math.round(profile.median_duration_ms)} ms`, "median-duration"],
      [profile.on_frontier ? "Pareto" : "—", "frontier"],
    ];
    for (const [text, key] of cells) {
      const td = document.createElement("td");
      td.dataset.metric = key;
      if (key === "frontier") {
        const badge = document.createElement("span");
        badge.className = profile.on_frontier ? "frontier-badge" : "frontier-badge dominated";
        badge.textContent = text;
        td.append(badge);
      } else {
        td.textContent = text;
      }
      row.append(td);
    }
    body.append(row);
  }
  table.append(body);
  section.append(table);
  section.append(renderParetoChart(evals));
  return section;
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
  root.append(renderEvalLab(team.evals ?? EMPTY_EVALS));
}
