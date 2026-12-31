/** Screen 3 — Escalation Inbox at /inbox (D-3.6): answer the studio's open questions. */

export interface EscalationRow {
  readonly id: string;
  readonly ticket_id: string;
  readonly kind: string;
  readonly question: string;
  readonly options: ReadonlyArray<{ readonly index: number; readonly text: string }>;
  readonly context: Record<string, unknown>;
  readonly status: string;
}

export async function fetchEscalations(): Promise<EscalationRow[]> {
  const response = await fetch("/api/v1/escalations?status=open");
  return response.ok ? ((await response.json()) as EscalationRow[]) : [];
}

export async function answerEscalation(
  id: string, answer: string, answeredBy: string, token: string
): Promise<boolean> {
  const response = await fetch(`/api/v1/escalations/${encodeURIComponent(id)}/answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ answer, answered_by: answeredBy }),
  });
  return response.ok;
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
