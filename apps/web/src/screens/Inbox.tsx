import { useEffect, useMemo, useState, type FormEvent } from "react";
import { motion } from "motion/react";
import {
  ArrowRight,
  ChatCircleDots,
  CircleNotch,
  Keyboard,
  Lightbulb,
  PaperPlaneTilt,
  WarningCircle,
} from "@phosphor-icons/react";
import { toast } from "sonner";
import {
  answerEscalation,
  fetchEscalations,
  recommendationOf,
  type EscalationRow,
} from "../inbox";
import { emitStudioEvent, STUDIO_EVENTS } from "../lib/events";
import type { Me } from "../lib/me";
import { EmptyState, ErrorState } from "../components/States";

type InboxTab = "open" | "answered";

function readTabFromUrl(): InboxTab {
  return new URLSearchParams(window.location.search).get("tab") === "answered" ? "answered" : "open";
}

function readSelectedFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("id");
}

function writeInboxUrl(tab: InboxTab, id: string | null): void {
  const params = new URLSearchParams();
  if (tab === "answered") params.set("tab", "answered");
  if (id) params.set("id", id);
  const search = params.toString();
  window.history.replaceState({}, "", window.location.pathname + (search ? "?" + search : ""));
}

function formatTime(value: string | null | undefined): string {
  if (!value) return "time not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "time not recorded" : date.toLocaleString();
}

export function Inbox({ me }: { readonly me: Me }) {
  const [tab, setTab] = useState<InboxTab>(readTabFromUrl);
  const [rows, setRows] = useState<EscalationRow[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(readSelectedFromUrl);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<string | null>(null);
  const [customAnswer, setCustomAnswer] = useState("");
  const [customError, setCustomError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchEscalations(tab)
      .then((items) => {
        if (!active) return;
        setRows(items);
        setSelectedId((current) => (current && items.some((row) => row.id === current) ? current : items[0]?.id ?? null));
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load questions");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tab, reload]);

  const selectedIndex = useMemo(
    () => rows.findIndex((row) => row.id === selectedId),
    [rows, selectedId],
  );
  const active = selectedIndex >= 0 ? rows[selectedIndex] ?? null : rows[0] ?? null;
  const activeRecommendation = active ? recommendationOf(active) : null;
  const contextEntries = useMemo(() => {
    if (!active) return [];
    return Object.entries(active.context).filter(([key, value]) => {
      if (key === "recommendation") return false;
      return typeof value === "string" || typeof value === "number" || typeof value === "boolean";
    });
  }, [active]);

  function selectRow(id: string | null) {
    setSelectedId(id);
    writeInboxUrl(tab, id);
    setCustomAnswer("");
    setCustomError(null);
  }

  function switchTab(next: InboxTab) {
    setTab(next);
    setSelectedId(null);
    setRows([]);
    setCustomAnswer("");
    setCustomError(null);
    writeInboxUrl(next, null);
  }

  async function onAnswer(row: EscalationRow, answer: string) {
    const previousRows = rows;
    const previousSelected = selectedId;
    const remaining = rows.filter((item) => item.id !== row.id);
    const nextSelected = selectedId === row.id ? remaining[0]?.id ?? null : selectedId;
    setSubmitting(row.id);
    setCustomError(null);
    setRows(remaining);
    if (selectedId === row.id) {
      setSelectedId(nextSelected);
      writeInboxUrl(tab, nextSelected);
    }
    try {
      await answerEscalation(row.id, answer, me.display_name || "Human operator");
      setCustomAnswer("");
      toast.success("Answer recorded", { description: "The studio has your direction and will resume." });
      emitStudioEvent(STUDIO_EVENTS.escalations);
    } catch (err) {
      setRows(previousRows);
      setSelectedId(previousSelected);
      writeInboxUrl(tab, previousSelected);
      toast.error("Could not record answer", { description: err instanceof Error ? err.message : "Network error. The question is still open." });
    } finally {
      setSubmitting(null);
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable)) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const inList = target?.closest?.(".inbox-list") !== null && target?.closest?.(".inbox-list") !== undefined;
      if (inList && tab === "open" && (event.key === "1" || event.key === "2" || event.key === "3")) {
        const row = active;
        const option = row?.options[Number(event.key) - 1];
        if (row && option) {
          event.preventDefault();
          event.stopImmediatePropagation();
          void onAnswer(row, option.text);
          return;
        }
      }
      if (event.key === "j" || event.key === "J") {
        event.preventDefault();
        const next = rows[Math.min((selectedIndex < 0 ? 0 : selectedIndex) + 1, Math.max(0, rows.length - 1))];
        if (next) selectRow(next.id);
      }
      if (event.key === "k" || event.key === "K") {
        event.preventDefault();
        const next = rows[Math.max((selectedIndex < 0 ? 0 : selectedIndex) - 1, 0)];
        if (next) selectRow(next.id);
      }
    }
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  });

  function submitCustomAnswer(event: FormEvent) {
    event.preventDefault();
    if (!active) return;
    const value = customAnswer.trim();
    if (!value) {
      setCustomError("Write an answer before sending.");
      return;
    }
    void onAnswer(active, value);
  }

  return (
    <div className="page-view">
      <header className="page-header">
        <div>
          <p className="eyebrow">Human judgment queue / escalations</p>
          <h1>Escalation Inbox</h1>
          <p className="lede">The studio pauses here for the questions only you can answer.</p>
        </div>
        <div className="header-actions">
          <div className="stat-chip">
            <span className="stat-chip-label">{tab === "open" ? "Open questions" : "Answered"}</span>
            <strong>{rows.length}</strong>
          </div>
          <div className="keyboard-hint">
            <Keyboard size={15} />
            <kbd>J</kbd>
            <kbd>K</kbd>
            <span>navigate · 1-3 inside a card</span>
          </div>
        </div>
      </header>

      <div className="inbox-tabs" role="tablist" aria-label="Escalation status">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "open"}
          className={tab === "open" ? "is-active" : undefined}
          onClick={() => switchTab("open")}
        >
          Open
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "answered"}
          className={tab === "answered" ? "is-active" : undefined}
          onClick={() => switchTab("answered")}
        >
          Answered
        </button>
      </div>

      {error && <ErrorState message={error} onRetry={() => setReload((value) => value + 1)} />}

      {loading && (
        <div className="inbox-layout" aria-busy="true">
          <div className="inbox-list">
            <div className="skeleton skeleton-card" />
            <div className="skeleton skeleton-card" />
          </div>
          <div className="skeleton skeleton-panel" />
        </div>
      )}

      {!loading && rows.length === 0 && (
        <EmptyState
          icon={<ChatCircleDots size={28} />}
          title={tab === "open" ? "No open escalations" : "No answered escalations yet"}
          description={
            tab === "open"
              ? "The studio has no questions waiting on a human. New escalations appear here the moment a case pauses."
              : "Answered questions will collect here with their answer, author, and timestamp."
          }
        />
      )}

      {!loading && rows.length > 0 && (
        <div className="inbox-layout">
          <div className="inbox-list" aria-label={tab === "open" ? "Open escalations" : "Answered escalations"}>
            {rows.map((row, index) => {
              const recommendation = recommendationOf(row);
              const selected = active?.id === row.id;
              return (
                <motion.article
                  key={row.id}
                  className="escalation"
                  tabIndex={0}
                  data-selected={String(selected)}
                  data-kind={row.kind}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: Math.min(index * 0.04, 0.15), duration: 0.22 }}
                  onClick={() => selectRow(row.id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      selectRow(row.id);
                    }
                  }}
                >
                  <div className="escalation-head">
                    <span className="escalation-index">{String(index + 1).padStart(2, "0")}</span>
                    <span className="escalation-kind">{row.kind}</span>
                    <span className="escalation-ticket">{row.ticket_id.slice(0, 8)}</span>
                  </div>
                  <h2>{row.question}</h2>
                  <p className="recommendation">
                    <Lightbulb size={14} weight="fill" />
                    {recommendation ? `AI recommendation: ${recommendation}` : "No recommendation"}
                  </p>
                  {tab === "open" ? (
                    <div className="escalation-options">
                      {row.options.slice(0, 3).map((option, optionIndex) => (
                        <button
                          key={option.index}
                          type="button"
                          className="option-pill"
                          disabled={submitting === row.id}
                          onClick={(event) => {
                            event.stopPropagation();
                            selectRow(row.id);
                            void onAnswer(row, option.text);
                          }}
                        >
                          <span className="option-number">{optionIndex + 1}.</span>{" "}
                          <span>{option.text}</span>
                          {submitting === row.id ? (
                            <CircleNotch size={14} className="spin" />
                          ) : (
                            <ArrowRight size={14} />
                          )}
                        </button>
                      ))}
                    </div>
                  ) : (
                    <div className="escalation-answered">
                      <p><strong>Answer:</strong> {row.human_answer ?? "No answer recorded"}</p>
                      <p className="escalation-answered-meta">
                        <span>Answered by {row.answered_by ?? "unknown"}</span>
                        <span>{formatTime(row.answered_at)}</span>
                      </p>
                      <a className="ticket-deep-link" href={`/t/${encodeURIComponent(row.ticket_id)}`}>
                        Open ticket <ArrowRight size={13} />
                      </a>
                    </div>
                  )}
                </motion.article>
              );
            })}
          </div>

          {active && (
            <aside className="inbox-detail" aria-label="Selected escalation context">
              <div className="detail-head">
                <span className="eyebrow">Selected question</span>
                <span className="detail-kind">{active.kind}</span>
              </div>
              <h2>{active.question}</h2>
              {tab === "answered" ? (
                <div className="recommendation-card">
                  <PaperPlaneTilt size={18} />
                  <div>
                    <span className="field-label">Recorded answer</span>
                    <strong>{active.human_answer ?? "No answer recorded"}</strong>
                    <small className="answered-meta">
                      {active.answered_by ?? "Unknown operator"} · {formatTime(active.answered_at)}
                    </small>
                  </div>
                </div>
              ) : activeRecommendation ? (
                <div className="recommendation-card">
                  <Lightbulb size={18} weight="fill" />
                  <div>
                    <span className="field-label">AI recommendation</span>
                    <strong>{activeRecommendation}</strong>
                  </div>
                </div>
              ) : null}
              {contextEntries.length > 0 && (
                <dl className="context-grid">
                  {contextEntries.map(([key, value]) => (
                    <div key={key}>
                      <dt>{key.replaceAll("_", " ")}</dt>
                      <dd>{String(value)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {tab === "open" ? (
                <>
                  <div className="detail-callout">
                    <PaperPlaneTilt size={17} />
                    <p>Pick an option on the left, or write your own answer below. Every answer is written to the audit chain.</p>
                  </div>
                  <form className="custom-answer" onSubmit={submitCustomAnswer}>
                    <label className="form-field">
                      <span>Your own answer</span>
                      <textarea
                        rows={3}
                        value={customAnswer}
                        onChange={(event) => {
                          setCustomAnswer(event.target.value);
                          setCustomError(null);
                        }}
                        onKeyDown={(event) => {
                          if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                            event.preventDefault();
                            event.currentTarget.form?.requestSubmit();
                          }
                        }}
                        placeholder="Write the direction the studio should follow…"
                        disabled={submitting === active.id}
                      />
                    </label>
                    {customError && <p className="form-error" role="alert">{customError}</p>}
                    <button type="submit" className="btn btn-primary" disabled={submitting === active.id}>
                      {submitting === active.id ? <CircleNotch size={14} className="spin" /> : <PaperPlaneTilt size={14} />}
                      Send answer
                    </button>
                  </form>
                </>
              ) : (
                <div className="detail-callout">
                  <ChatCircleDots size={17} />
                  <p>This question is closed. The answer remains visible for precedent and audit.</p>
                </div>
              )}
            </aside>
          )}
        </div>
      )}
    </div>
  );
}
