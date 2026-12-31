import { useEffect, useState } from "react";
import { Dialog } from "./Dialog";
import type { CockpitAction } from "../lib/cockpitActions";
import type { GateCheckRow } from "../cockpit";

export function DecisionDialog({
  action,
  nodeTitle,
  spend,
  maxCost,
  checks,
  tamperLines,
  signoff,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  readonly action: CockpitAction | null;
  readonly nodeTitle: string;
  readonly spend: number;
  readonly maxCost: number;
  readonly checks: ReadonlyArray<GateCheckRow>;
  readonly tamperLines: ReadonlyArray<string>;
  readonly signoff: ReadonlyArray<{ readonly label: string; readonly ok: boolean }>;
  readonly busy: boolean;
  readonly error: string | null;
  readonly onClose: () => void;
  readonly onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (action) {
      setReason("");
      setLocalError(null);
    }
  }, [action]);

  const passing = checks.filter((check) => check.status === "pass").length;

  return (
    <Dialog open={action !== null} onClose={onClose} title={action?.title ?? "Decision"} width={520}>
      {action && (
        <form
          className="form-stack"
          onSubmit={(event) => {
            event.preventDefault();
            if (action.requiresReason && !reason.trim()) {
              setLocalError("Write a short reason before confirming. It becomes part of the audit record.");
              return;
            }
            setLocalError(null);
            onConfirm(reason.trim());
          }}
        >
          <p className="dialog-lede">{action.consequence}</p>
          <div className="decision-summary">
            <div><span>Ticket</span><strong>{nodeTitle}</strong></div>
            <div><span>Spend</span><strong>${spend.toFixed(4)} / ${maxCost.toFixed(2)}</strong></div>
            <div><span>Checks</span><strong>{passing} / {checks.length} green</strong></div>
            <div><span>Move</span><strong>{action.to.replaceAll("_", " ")}</strong></div>
          </div>
          <div className="signoff-checklist" aria-label="Review sign-off checklist">
            <span className="field-label">Review checklist</span>
            <ul>
              {signoff.map((item) => (
                <li key={item.label} className={item.ok ? "is-ok" : "is-missing"}>
                  <span aria-hidden="true">{item.ok ? "✓" : "!"}</span> {item.label}
                </li>
              ))}
            </ul>
            <p className="settings-note">
              Advisory only. The explicit decision below records your sign-off; nothing is blocked by the checklist.
            </p>
          </div>
          {action.key === "reseal" && tamperLines.length > 0 && (
            <div className="decision-evidence">
              <span className="field-label">Affected sealed files</span>
              <ul>
                {tamperLines.map((line) => <li key={line}>{line}</li>)}
              </ul>
            </div>
          )}
          <label className="form-field">
            <span>{action.requiresReason ? "Reason" : "Review note (optional)"}</span>
            <textarea
              rows={3}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              onKeyDown={(event) => {
                if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder={action.requiresReason ? "Explain the decision for the audit record" : "Add context for the ledger (optional)"}
              disabled={busy}
            />
          </label>
          {(localError || error) && <p className="form-error" role="alert">{localError ?? error}</p>}
          <div className="dialog-actions">
            <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
            <button type="submit" className={"btn " + (action.tone === "approve" ? "btn-primary" : action.tone === "reject" || action.tone === "danger" ? "btn-danger" : "")} disabled={busy}>
              {busy ? "Recording…" : action.confirmLabel}
            </button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
