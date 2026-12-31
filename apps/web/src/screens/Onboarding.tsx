import { ArrowRight, CheckCircle, Circle, Key, FolderPlus, GitBranch } from "@phosphor-icons/react";
import type { Me } from "../lib/me";
import type { Health } from "../lib/studio";
import type { Repository } from "../lib/repos";

export function Onboarding({
  me,
  health,
  repos,
  onSignIn,
  onOpenRepositories,
  onOpenBoard,
}: {
  readonly me: Me;
  readonly health: Health | null;
  readonly repos: ReadonlyArray<Repository>;
  readonly onSignIn: () => void;
  readonly onOpenRepositories: () => void;
  readonly onOpenBoard: () => void;
}) {
  const steps: ReadonlyArray<{
    readonly title: string;
    readonly body: string;
    readonly done: boolean;
    readonly action?: { readonly label: string; readonly run: () => void } | undefined;
  }> = [
    {
      title: "Connect the studio API",
      body: health?.status === "ok" ? "The API answered and its audit chain is intact." : "Waiting for the API to answer at /api/v1/healthz.",
      done: health?.status === "ok",
    },
    {
      title: "Register a repository",
      body: repos.length > 0 ? repos.length + " repository workspace" + (repos.length === 1 ? "" : "s") + " ready." : "Add a local path, default branch, and spend ceiling.",
      done: repos.length > 0,
      action: { label: repos.length > 0 ? "Manage repositories" : "Add repository", run: onOpenRepositories },
    },
    {
      title: "Sign in as the human operator",
      body: me.authenticated ? me.display_name + " can act on human decisions." : "Read-only is the default. Sign in when you are ready to create, answer, or approve.",
      done: me.authenticated,
      action: me.authenticated ? undefined : { label: "Sign in", run: onSignIn },
    },
    {
      title: "Open the first ticket",
      body: "Give the crew a title, a lane, and a budget. The flow board is the daily home.",
      done: false,
      action: { label: "Open Flow Board", run: onOpenBoard },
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

      <ol className="onboarding-steps">
        {steps.map((step, index) => (
          <li key={step.title} className={"onboarding-step panel" + (step.done ? " done" : "")}>
            <span className="step-number">{step.done ? <CheckCircle size={20} weight="fill" /> : String(index + 1).padStart(2, "0")}</span>
            <div className="step-copy">
              <h2>{step.title}</h2>
              <p>{step.body}</p>
            </div>
            {step.action && (
              <button type="button" className={"btn" + (index === 2 && !me.authenticated ? " btn-primary" : "")} onClick={step.action.run}>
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
          <span className="status-pill idle"><Circle size={13} /> Cost ceilings</span>
        </div>
      </div>
    </section>
  );
}
