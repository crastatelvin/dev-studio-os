export type ActionTone = "approve" | "changes" | "reject" | "neutral" | "danger";

export interface CockpitAction {
  readonly key: string;
  readonly to: string;
  readonly label: string;
  readonly dataDecision: string;
  readonly tone: ActionTone;
  readonly requiresReason: boolean;
  readonly title: string;
  readonly consequence: string;
  readonly confirmLabel: string;
  readonly className: string;
}

const DISPLAY: Record<string, string> = {
  SPEC_DRAFTING: "Send to spec drafting",
  SPEC_APPROVED: "Approve spec",
  TEST_AUTHORING: "Send to test authoring",
  BUILDING: "Send to building",
  CHECKING: "Send to checking",
  HUMAN_REVIEW: "Escalate to human review",
  MERGING: "Approve",
  REJECTED: "Reject",
  MERGED: "Mark merged",
};

export function actionForMove(move: string, status: string): CockpitAction {
  if (status === "HUMAN_REVIEW" && move === "MERGING") {
    return {
      key: "approve",
      to: move,
      label: "Approve",
      dataDecision: "approve",
      tone: "approve",
      requiresReason: false,
      title: "Approve this merge",
      consequence: "This records your human approval. The merge is attributed to you and written to the audit chain.",
      confirmLabel: "Approve merge",
      className: "decision decision-approve",
    };
  }
  if (status === "HUMAN_REVIEW" && move === "BUILDING") {
    return {
      key: "request-changes",
      to: move,
      label: "Request changes",
      dataDecision: "request-changes",
      tone: "changes",
      requiresReason: true,
      title: "Request changes",
      consequence: "The builder receives your note and reworks the patch. Sealed tests stay untouched.",
      confirmLabel: "Request changes",
      className: "decision decision-changes",
    };
  }
  if (status === "HUMAN_REVIEW" && move === "REJECTED") {
    return {
      key: "reject",
      to: move,
      label: "Reject",
      dataDecision: "reject",
      tone: "reject",
      requiresReason: true,
      title: "Reject this ticket",
      consequence: "The ticket closes without merging. The reason is recorded on the audit chain.",
      confirmLabel: "Reject ticket",
      className: "decision decision-reject",
    };
  }
  if (status === "BLOCKED_TAMPER" && move === "TEST_AUTHORING") {
    return {
      key: "reseal",
      to: move,
      label: "Re-seal tests",
      dataDecision: "reseal",
      tone: "danger",
      requiresReason: true,
      title: "Re-seal the tests",
      consequence: "This clears the tamper block and returns the ticket to test authoring. The affected sealed files must be re-verified.",
      confirmLabel: "Confirm re-seal",
      className: "decision decision-changes",
    };
  }
  if (status === "BLOCKED_TAMPER" && move === "REJECTED") {
    return {
      key: "reject",
      to: move,
      label: "Reject",
      dataDecision: "reject",
      tone: "reject",
      requiresReason: true,
      title: "Reject this tampered ticket",
      consequence: "The ticket closes without merging. The tamper evidence remains on the ledger.",
      confirmLabel: "Reject ticket",
      className: "decision decision-reject",
    };
  }
  if (move === "BUILDING" && status !== "HUMAN_REVIEW") {
    return {
      key: "retry-build",
      to: move,
      label: "Retry build",
      dataDecision: "retry",
      tone: "changes",
      requiresReason: true,
      title: "Retry the build",
      consequence: "The ticket returns to building with a fresh attempt. The audit chain records the retry reason.",
      confirmLabel: "Retry build",
      className: "decision decision-changes",
    };
  }
  if (move === "MERGING") {
    return {
      key: "approve",
      to: move,
      label: "Approve",
      dataDecision: "approve",
      tone: "approve",
      requiresReason: false,
      title: "Approve this merge",
      consequence: "This records your human approval. The merge is attributed to you and written to the audit chain.",
      confirmLabel: "Approve merge",
      className: "decision decision-approve",
    };
  }
  if (move === "REJECTED") {
    return {
      key: "reject",
      to: move,
      label: "Reject",
      dataDecision: "reject",
      tone: "reject",
      requiresReason: true,
      title: "Reject this ticket",
      consequence: "The ticket closes without merging. The reason is recorded on the audit chain.",
      confirmLabel: "Reject ticket",
      className: "decision decision-reject",
    };
  }
  const label = DISPLAY[move] ?? "Move to " + move.replaceAll("_", " ").toLowerCase();
  return {
    key: move.toLowerCase(),
    to: move,
    label,
    dataDecision: move.toLowerCase(),
    tone: move === "SPEC_APPROVED" ? "approve" : "neutral",
    requiresReason: move === "SPEC_APPROVED" ? false : true,
    title: label,
    consequence: "The ticket moves to " + move.replaceAll("_", " ").toLowerCase() + ". The transition is recorded with its reason.",
    confirmLabel: label,
    className: "decision" + (move === "SPEC_APPROVED" ? " decision-approve" : ""),
  };
}
