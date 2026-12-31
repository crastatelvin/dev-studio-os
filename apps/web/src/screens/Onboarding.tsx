import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle, Circle, FolderPlus, GitBranch, Key, ShieldCheck } from "@phosphor-icons/react";
import { apiFetch } from "../lib/api";
import type { Me } from "../lib/me";
import type { Health } from "../lib/studio";
import type { Repository } from "../lib/repos";
import { fetchTickets } from "../board";

const DOCS_BASE = "https://github.com/crastatelvin/dev-studio-os/blob/main/docs/";

function DocLink({ file, children }: { readonly file: string; readonly children: string }) {
  return (
    <a className="step-doc" href={DOCS_BASE + file} target="_blank" rel="noreferrer">
      {children} <ArrowRight size={12} />
    </a>
  );
}

export function Onboarding({
  me,
  health,
  repos,
  onSignIn,
  onOpenRepositories,
  onOpenBoard,
  onOpenTeam,
}: {
  readonly me: Me;
  readonly health: Health | null;
  readonly repos: ReadonlyArray<Repository>;
  readonly onSignIn: () => void;
  readonly onOpenRepositories: () => void;
  readonly onOpenBoard: () => void;
  readonly onOpenTeam: () => void;
}) {
  const [ticketCount, setTicketCount] = useState<number | null>(null);
  const [makerCheckerOk, setMakerCheckerOk] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    fetchTickets()
      .then((rows) => { if (active) setTicketCount(rows.length); })
      .catch(() => { if (active) setTicketCount(null); });
    apiFetch<{ maker_checker_ok: boolean }>("/api/v1/team")
      .then((team) => { if (active) setMakerCheckerOk(team.maker_checker_ok); })
      .catch(() => { if (active) setMakerCheckerOk(null); });
    return () => { active = false; };
  }, []);

  const steps: ReadonlyArray<{
    readonly title: string;
    readonly body: string;
    readonly done: boolean;
    readonly doc: { readonly file: string; readonly label: string };
    readonly action?: { readonly label: string; readonly run: () => void; readonly primary?: boolean } | undefined;
  }> = [
    {
      title: "Sign in as the human operator",
      body: me.authenticated
        ? me.display_name + " can make human decisions."
        : "Read-only is the default. Sign in when you are ready to create, answer, or approve.",
      done: me.authenticated,
      doc: { file: "DECISIONS.md", label: "Why human gates exist" },
      action: me.authenticated ? undefined : { label: "Sign in", run: onSignIn, primary: true },
    },
    {
      title: "Register a repository",
      body: repos.length > 0
        ? repos.length + " repository workspace" + (repos.length === 1 ? "" : "s") + " ready."
        : "Add a local path, default branch, and spend ceiling. The first workspace unlocks the studio floor.",
      done: repos.length > 0,
      doc: { file: "UI_PREMIUM_UPGRADE_PLAN.md", label: "Repository setup notes" },
      action: { label: repos.length > 0 ? "Manage repositories" : "Add repository", run: onOpenRepositories, primary: repos.length === 0 },
    },
    {
      title: "Confirm model mode",
      body: makerCheckerOk === true
        ? "Builder and Reviewer are different model families. The cross-family lock is active."
        : makerCheckerOk === false
          ? "Builder and Reviewer are not separated yet. Fix the model configuration before running work."
          : "Checking the cross-family lock and role configuration.",
      done: makerCheckerOk === true,
      doc: { file: "DEV_STUDIO_PLAN.md", label: "Cross-family review rules" },
      action: { label: "Review model mode", run: onOpenTeam },
    },
    {
      title: "Open the first ticket",
      body: ticketCount !== null && ticketCount > 0
        ? ticketCount + " ticket" + (ticketCount === 1 ? " is" : "s are") + " already in the studio. Open the floor to continue."
        : "Give the crew a title, a lane, and a budget. The flow board is the daily home.",
      done: (ticketCount ?? 0) > 0,
      doc: { file: "DEV_STUDIO_CHECKLIST.md", label: "Sealed-test and review checklist" },
      action: { label: "Open Studio Floor", run: onOpenBoard, primary: true },
    },
  ];

  return (
    <section className="screen onboarding-screen">
      <header className="screen-head">
        <div>
          <p className="eyebrow">First run</p>
          <h1>Set up the studio</h1>
          <p className="screen-lede">Four checks, in order. You can return here from the workspace menu at any time.</p>
        </div>
        <span className="status-pill idle"><GitBranch size={13} /> Operator guide</span>
      </header>

      {health?.status !== "ok" && (
        <div className="alert-banner" role="alert">
          <strong>Studio API is not answering yet.</strong> Start the API and refresh this checklist before acting.
        </div>
      )}

      <ol className="onboarding-steps">
        {steps.map((step, index) => (
          <li key={step.title} className={"onboarding-step panel" + (step.done ? " done" : "")}>
            <span className="step-number">{step.done ? <CheckCircle size={20} weight="fill" /> : String(index + 1).padStart(2, "0")}</span>
            <div className="step-copy">
              <h2>{step.title}</h2>
              <p>{step.body}</p>
              <DocLink file={step.doc.file}>{step.doc.label}</DocLink>
            </div>
            {step.action && (
              <button
                type="button"
                className={"btn" + (step.action.primary && !step.done ? " btn-primary" : "")}
                onClick={step.action.run}
              >
                {step.action.label} <ArrowRight size={14} />
              </button>
            )}
            {!step.action && step.done && <span className="step-check"><CheckCircle size={18} /></span>}
          </li>
        ))}
      </ol>

      <div className="onboarding-footer panel">
        <div>
          <h2>What the studio promises</h2>
          <p>Builder and Reviewer are separate model families. A green check is not a merge. Every state change is audited and the chain can be verified from the evidence drawer.</p>
        </div>
        <div className="onboarding-badges">
          <span className="status-pill idle"><FolderPlus size={13} /> Maker/checker</span>
          <span className="status-pill idle"><Key size={13} /> Human gates</span>
          <span className="status-pill idle"><ShieldCheck size={13} /> Sealed tests</span>
        </div>
      </div>
    </section>
  );
}
