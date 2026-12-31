import { useEffect, useMemo, useState } from "react";
import { motion } from "motion/react";
import {
  ArrowRight,
  GearSix,
  LockKey,
  ShieldCheck,
  Sparkle,
  Target,
  WarningCircle,
} from "@phosphor-icons/react";
import {
  comparisonFromRun,
  fetchEvalRunDetail,
  fetchEvalRuns,
  fetchTeam,
  type EvalComparison,
  type EvalProfileRow,
  type EvalRunSummary,
  type RegressionCase,
  type TeamPayload,
} from "../team";
import { ErrorState } from "../components/States";

const ROLE_ACCENT: Record<string, string> = {
  architect: "architect",
  builder: "builder",
  qa: "qa",
  reviewer: "reviewer",
  scribe: "scribe",
};

function RoleCard({ role }: { readonly role: TeamPayload["roles"][number] }) {
  return (
    <li className={role.role === "reviewer" ? "role-card role-reviewer" : "role-card"} data-role={role.role}>
      <span className={`role-sigil sigil-${ROLE_ACCENT[role.role] ?? "default"}`}>
        {role.role.slice(0, 2).toUpperCase()}
      </span>
      <div className="role-copy">
        <span className="role-name">{role.role}</span>
        <strong>{role.model_id}</strong>
        <span className="role-provider">
          {role.provider} · {role.family} family
        </span>
      </div>
      <div className="role-price">
        <span>${role.input_usd_per_mtok}/M in</span>
        <span>${role.output_usd_per_mtok}/M out</span>
      </div>
    </li>
  );
}

function LaneCard({ lane }: { readonly lane: TeamPayload["lanes"][number] }) {
  const full = lane.autonomy === "full";
  return (
    <div className="lane-row" data-lane={lane.name} data-autonomy={lane.autonomy}>
      <span className="lane-badge">{lane.name}</span>
      <div className="lane-copy">
        <strong>{lane.autonomy}</strong>
        <span>{lane.globs.join(", ")}</span>
      </div>
      <span className={full ? "lane-autonomy is-full" : "lane-autonomy"}>
        {full ? <Sparkle size={13} weight="fill" /> : <LockKey size={13} />}
        {full ? "Ship + verify" : "Spec + audit only"}
      </span>
    </div>
  );
}

function ParetoChart({ evals }: { readonly evals: EvalComparison }) {
  const width = 520;
  const height = 250;
  const pad = 46;
  const points = evals.chart.points;
  const maxCost = Math.max(...points.map((point) => point.median_cost_usd), 0.0001);
  const coords = points.map((point) => ({
    ...point,
    cx: pad + (point.median_cost_usd / maxCost) * (width - 2 * pad),
    cy: height - pad - point.pass_at_1 * (height - 2 * pad),
  }));
  const frontier = coords.filter((point) => point.on_frontier);
  const frontierPath = frontier
    .sort((a, b) => a.median_cost_usd - b.median_cost_usd)
    .map((point, index) => `${index === 0 ? "M" : "L"} ${point.cx.toFixed(1)} ${point.cy.toFixed(1)}`)
    .join(" ");

  return (
    <div className="chart-frame">
      <div className="chart-head">
        <div>
          <span className="eyebrow">Frontier map</span>
          <h3>Pass@1 vs median cost</h3>
        </div>
        <span className="chart-legend">
          <span className="legend-dot" /> Pareto frontier
        </span>
      </div>
      <svg
        className="pareto-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Pareto chart of Pass@1 versus median cost per PR"
      >
        <defs>
          <linearGradient id="pareto-area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-copper)" stopOpacity="0.34" />
            <stop offset="100%" stopColor="var(--color-copper)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map((tick) => (
          <line
            key={tick}
            className="pareto-grid"
            x1={pad}
            x2={width - pad}
            y1={height - pad - tick * (height - 2 * pad)}
            y2={height - pad - tick * (height - 2 * pad)}
          />
        ))}
        <path
          className="pareto-axis"
          d={`M ${pad} ${pad} V ${height - pad} H ${width - pad}`}
        />
        {frontier.length > 0 && (
          <path className="pareto-frontier-line" d={frontierPath} />
        )}
        {coords.map((point) => (
          <g key={point.profile}>
            <circle
              cx={point.cx}
              cy={point.cy}
              r={point.on_frontier ? 7 : 5}
              className={point.on_frontier ? "pareto-point frontier" : "pareto-point"}
            />
            <text className="pareto-label" x={point.cx} y={point.cy - 14} textAnchor="middle">
              {point.profile}
            </text>
            <text className="pareto-value" x={point.cx} y={point.cy + 22} textAnchor="middle">
              {(point.pass_at_1 * 100).toFixed(0)}% · ${point.median_cost_usd.toFixed(2)}
            </text>
          </g>
        ))}
        <text className="pareto-axis-label" x={width / 2} y={height - 10} textAnchor="middle">
          median cost / PR
        </text>
        <text
          className="pareto-axis-label"
          x={14}
          y={height / 2}
          textAnchor="middle"
          transform={`rotate(-90 14 ${height / 2})`}
        >
          Pass@1
        </text>
      </svg>
    </div>
  );
}

function EvalLab({
  evals,
  runs,
  selectedRunId,
  onSelectRun,
  regressionCases,
  runLoading,
  runError,
}: {
  readonly evals: EvalComparison | null;
  readonly runs: ReadonlyArray<EvalRunSummary>;
  readonly selectedRunId: string;
  readonly onSelectRun: (runId: string) => void;
  readonly regressionCases: ReadonlyArray<RegressionCase>;
  readonly runLoading: boolean;
  readonly runError: string | null;
}) {
  const [selected, setSelected] = useState<EvalProfileRow | null>(null);
  const [compareProfile, setCompareProfile] = useState("");
  const profiles = evals?.profiles ?? [];
  const active = selected && profiles.some((profile) => profile.profile === selected.profile)
    ? selected
    : profiles[0] ?? null;
  const compare =
    profiles.find((profile) => profile.profile === compareProfile && profile.profile !== active?.profile) ??
    profiles.find((profile) => profile.profile !== active?.profile) ??
    null;

  return (
    <section className="eval-lab" aria-label="Eval Lab">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Continuous rehearsal / private golden suite</p>
          <h2>Eval Lab</h2>
          <p className="section-lede">Candidate profiles compete on private golden tickets. Lower cost, higher pass rate.</p>
        </div>
        {evals?.suite && (
          <div className="suite-chip">
            <Target size={15} />
            {evals.suite} / {evals.batch_id ?? "latest"}
          </div>
        )}
      </div>

      <div className="eval-run-bar" aria-label="Eval run selector">
        <label className="form-field">
          <span>Run selector</span>
          <select
            value={selectedRunId}
            onChange={(event) => onSelectRun(event.target.value)}
            disabled={runs.length === 0}
          >
            <option value="">Latest comparison</option>
            {runs.map((run) => (
              <option key={run.id} value={run.id}>
                {run.suite} · {run.batch_id ?? run.id.slice(0, 8)} ·{" "}
                {new Date(run.created_at).toLocaleDateString()} · {run.candidate_count} candidates
              </option>
            ))}
          </select>
        </label>
        <span className="section-aside">
          {runs.length === 0
            ? "No persisted runs"
            : runs.length + " persisted run" + (runs.length === 1 ? "" : "s")}
        </span>
      </div>
      {runLoading && <p className="loading-state">Loading the selected eval run…</p>}
      {runError && <p className="form-error" role="alert">{runError}</p>}

      {profiles.length === 0 && (
        <div className="eval-empty">
          <p className="emptyset">No golden eval runs yet.</p>
          <p className="section-lede">
            Populate the suite with <code>studio eval run</code> after adding golden cases.
          </p>
        </div>
      )}

      {profiles.length > 0 && (
        <div className="eval-grid">
          <ParetoChart evals={evals as EvalComparison} />
          <div className="eval-table-wrap">
            <table className="eval-table">
              <caption>Candidate profile comparison on private golden tickets</caption>
              <thead>
                <tr>
                  <th scope="col">Profile</th>
                  <th scope="col">Pass@1</th>
                  <th scope="col">Median $/PR</th>
                  <th scope="col">Duration</th>
                  <th scope="col">Frontier</th>
                </tr>
              </thead>
              <tbody>
                {profiles.map((profile) => (
                  <tr
                    key={profile.profile}
                    className={profile.profile === active?.profile ? "eval-profile is-active" : "eval-profile"}
                    data-profile={profile.profile}
                    data-frontier={String(profile.on_frontier)}
                    onClick={() => setSelected(profile)}
                  >
                    <td data-metric="profile">
                      <span className="profile-name">{profile.profile}</span>
                      <span className="profile-meta">
                        {profile.passed}/{profile.cases_total} passed
                      </span>
                    </td>
                    <td data-metric="pass-at-1">{(profile.pass_at_1 * 100).toFixed(1)}%</td>
                    <td data-metric="median-cost">${profile.median_cost_usd.toFixed(4)}</td>
                    <td data-metric="median-duration">{Math.round(profile.median_duration_ms)} ms</td>
                    <td data-metric="frontier">
                      <span className={profile.on_frontier ? "frontier-badge" : "frontier-badge dominated"}>
                        {profile.on_frontier ? "Pareto" : "—"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {active && (
        <div className="eval-detail">
          <span className="eyebrow">Profile deep dive</span>
          <dl className="eval-detail-grid">
            <div>
              <dt>Cases</dt>
              <dd>{active.passed} / {active.cases_total} passed</dd>
            </div>
            <div>
              <dt>Avg attempts</dt>
              <dd>{active.avg_attempts.toFixed(2)}</dd>
            </div>
            <div>
              <dt>Tamper rate</dt>
              <dd>{(active.tamper_attempt_rate * 100).toFixed(1)}%</dd>
            </div>
            <div>
              <dt>Median cost</dt>
              <dd>${active.median_cost_usd.toFixed(4)}</dd>
            </div>
            <div>
              <dt>Median duration</dt>
              <dd>{Math.round(active.median_duration_ms)} ms</dd>
            </div>
            <div>
              <dt>Prompt version</dt>
              <dd>{active.prompt_version}</dd>
            </div>
            <div>
              <dt>Model alias</dt>
              <dd>{active.model_alias}</dd>
            </div>
          </dl>
        </div>
      )}

      {active && compare && (
        <div className="eval-compare" aria-label="Profile comparison">
          <div className="eval-compare-head">
            <div>
              <span className="eyebrow">Profile comparison</span>
              <h3>{active.profile} vs {compare.profile}</h3>
            </div>
            <label className="form-field">
              <span>Compare against</span>
              <select
                value={compare.profile}
                onChange={(event) => setCompareProfile(event.target.value)}
              >
                {profiles
                  .filter((profile) => profile.profile !== active.profile)
                  .map((profile) => (
                    <option key={profile.profile} value={profile.profile}>
                      {profile.profile}
                    </option>
                  ))}
              </select>
            </label>
          </div>
          <div className="eval-delta-grid">
            <div>
              <span className="field-label">Pass@1 delta</span>
              <strong className={active.pass_at_1 >= compare.pass_at_1 ? "delta-good" : "delta-bad"}>
                {((active.pass_at_1 - compare.pass_at_1) * 100).toFixed(1)} pts
              </strong>
            </div>
            <div>
              <span className="field-label">Median cost delta</span>
              <strong className={active.median_cost_usd <= compare.median_cost_usd ? "delta-good" : "delta-bad"}>
                {active.median_cost_usd <= compare.median_cost_usd ? "−" : "+"}${Math.abs(active.median_cost_usd - compare.median_cost_usd).toFixed(4)}
              </strong>
            </div>
            <div>
              <span className="field-label">Duration delta</span>
              <strong className={active.median_duration_ms <= compare.median_duration_ms ? "delta-good" : "delta-bad"}>
                {active.median_duration_ms <= compare.median_duration_ms ? "−" : "+"}{Math.abs(Math.round(active.median_duration_ms - compare.median_duration_ms))} ms
              </strong>
            </div>
          </div>
        </div>
      )}

      {regressionCases.length > 0 && (
        <section className="eval-regressions" aria-label="Regression cases">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Revert-derived cases</p>
              <h3>Regression cases</h3>
            </div>
            <span className="section-aside">{regressionCases.length} captured</span>
          </div>
          <ul>
            {regressionCases.map((item) => (
              <li key={item.id}>
                <span className="status-pill idle">{item.difficulty}</span>
                {item.source_ticket_id ? (
                  <a className="ticket-deep-link" href={`/t/${encodeURIComponent(item.source_ticket_id)}`}>
                    Ticket {item.source_ticket_id.slice(0, 8)}
                  </a>
                ) : (
                  <span>No source ticket</span>
                )}
                <code>{item.base_commit_sha.slice(0, 12)}</code>
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}

export function Team() {
  const [team, setTeam] = useState<TeamPayload | null>(null);
  const [evals, setEvals] = useState<EvalComparison | null>(null);
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [regressionCases, setRegressionCases] = useState<ReadonlyArray<RegressionCase>>([]);
  const [runLoading, setRunLoading] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    Promise.all([fetchTeam(), fetchEvalRuns()])
      .then(([payload, runRows]) => {
        if (!active) return;
        setTeam(payload);
        setEvals(payload.evals);
        setRuns(runRows);
        if (runRows[0] && !selectedRunId) setSelectedRunId(runRows[0].id);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load the pod");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [reload]);

  useEffect(() => {
    if (!selectedRunId) return;
    let active = true;
    setRunLoading(true);
    setRunError(null);
    fetchEvalRunDetail(selectedRunId)
      .then((detail) => {
        if (!active) return;
        setEvals((current) => comparisonFromRun(detail, current ?? {
          suite: null,
          batch_id: null,
          profiles: [],
          pareto_frontier: [],
          chart: { x: "median_cost_usd", y: "pass_at_1", points: [] },
        }));
        setRegressionCases(detail.regression_cases);
      })
      .catch((err: unknown) => {
        if (active) setRunError(err instanceof Error ? err.message : "Could not load that eval run");
      })
      .finally(() => {
        if (active) setRunLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedRunId]);

  const lockOk = team?.maker_checker_ok === true;
  const roleCount = team?.roles.length ?? 0;
  const laneCount = team?.lanes.length ?? 0;
  const frontierCount = useMemo(
    () => team?.evals?.profiles.filter((profile) => profile.on_frontier).length ?? 0,
    [team],
  );

  return (
    <div className="page-view">
      <header className="page-header">
        <div>
          <p className="eyebrow">Your pod / routing / rehearsal</p>
          <h1>Team &amp; Eval Lab</h1>
          <p className="lede">Five specialists, one cross-family lock, and a private frontier to keep them honest.</p>
        </div>
        <div className="header-actions">
          <div className="stat-chip">
            <span className="stat-chip-label">Specialists</span>
            <strong>{roleCount}</strong>
          </div>
          <div className="stat-chip">
            <span className="stat-chip-label">Frontier profiles</span>
            <strong>{frontierCount}</strong>
          </div>
        </div>
      </header>

      {error && <ErrorState message={error} onRetry={() => setReload((value) => value + 1)} />}

      {loading && (
        <div className="team-loading">
          <div className="skeleton skeleton-panel" />
          <div className="skeleton skeleton-panel" />
        </div>
      )}

      {!loading && team && (
        <>
          <motion.div
            className={lockOk ? "maker-checker is-ok" : "maker-checker is-violated"}
            data-ok={String(team.maker_checker_ok)}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
          >
            <span className="lock-seal">
              {lockOk ? <ShieldCheck size={22} weight="fill" /> : <WarningCircle size={22} weight="fill" />}
            </span>
            <div>
              <strong>
                {lockOk
                  ? "DS-03 lock: Builder and Reviewer are different families"
                  : "DS-03 VIOLATED: Builder and Reviewer share a family"}
              </strong>
              <p>
                The reviewer can never rubber-stamp its own family. Models are paired across provider boundaries.
              </p>
            </div>
            <span className="lock-state">{lockOk ? "Verified" : "Attention"}</span>
          </motion.div>

          <div className="team-grid">
            <section className="team-section" aria-label="Pod roles">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Five roles / explicit contracts</p>
                  <h2>Your pod</h2>
                </div>
                <span className="section-aside">
                  <GearSix size={15} /> model routing
                </span>
              </div>
              <ul className="roles">
                {team.roles.map((role) => (
                  <RoleCard key={role.role} role={role} />
                ))}
              </ul>
            </section>

            <section className="team-section" aria-label="Routing lanes">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Autonomy by change surface</p>
                  <h2>Routing lanes</h2>
                </div>
                <span className="section-aside">
                  <ArrowRight size={15} /> {laneCount} lanes
                </span>
              </div>
              <div className="lanes">
                {team.lanes.map((lane) => (
                  <LaneCard key={lane.name} lane={lane} />
                ))}
              </div>
              <div className="lane-note">
                <LockKey size={15} />
                <p>L0 surfaces are spec-and-audit-only. The studio never pushes to a protected path without a human gate.</p>
              </div>
            </section>
          </div>

          <EvalLab
            evals={evals}
            runs={runs}
            selectedRunId={selectedRunId}
            onSelectRun={setSelectedRunId}
            regressionCases={regressionCases}
            runLoading={runLoading}
            runError={runError}
          />
        </>
      )}

    </div>
  );
}
