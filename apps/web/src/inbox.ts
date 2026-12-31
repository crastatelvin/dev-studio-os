/** Screen 3 — Escalation Inbox at /inbox (D-3.6): answer the studio's open questions. */

import { apiFetch } from "./lib/api";

export interface EscalationRow {
  readonly id: string;
  readonly ticket_id: string;
  readonly kind: string;
  readonly question: string;
  readonly options: ReadonlyArray<{ readonly index: number; readonly text: string }>;
  readonly context: Record<string, unknown>;
  readonly status: string;
  readonly human_answer?: string | null;
  readonly answered_by?: string | null;
  readonly answered_at?: string | null;
}

export async function fetchEscalations(status = "open"): Promise<EscalationRow[]> {
  return apiFetch<EscalationRow[]>(
    `/api/v1/escalations?status=${encodeURIComponent(status)}`,
    { method: "GET" },
  );
}

export async function answerEscalation(
  id: string, answer: string, answeredBy: string, _token?: string
): Promise<boolean> {
  await apiFetch(`/api/v1/escalations/${encodeURIComponent(id)}/answer`, {
    method: "POST",
    body: { answer, answered_by: answeredBy },
  });
  return true;
}

export function recommendationOf(row: EscalationRow): string | null {
  const rec = row.context["recommendation"];
  return typeof rec === "string" ? rec : null;
}

export function renderInbox(
  root: HTMLElement,
  rows: ReadonlyArray<EscalationRow>,
  selected: number,
  onSelect: (index: number) => void,
  onAnswer: (row: EscalationRow, answer: string) => void,
): void {
  root.replaceChildren();
  if (rows.length === 0) {
    const empty = document.createElement("p");
    empty.textContent = "No open escalations.";
    root.append(empty);
    return;
  }
  rows.forEach((row, index) => {
    const card = document.createElement("article");
    card.className = "escalation";
    card.dataset.selected = String(index === selected);
    card.addEventListener("click", () => onSelect(index));
    const question = document.createElement("h2");
    question.textContent = row.question;
    const rec = recommendationOf(row);
    const recLine = document.createElement("p");
    recLine.textContent = rec ? `AI recommendation: ${rec}` : "No recommendation";
    card.append(question, recLine);
    row.options.slice(0, 3).forEach((option, i) => {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.textContent = `${i + 1}. ${option.text}`;
      pill.addEventListener("click", (event) => {
        event.stopPropagation();
        onAnswer(row, option.text);
      });
      card.append(pill);
    });
    root.append(card);
  });
}
