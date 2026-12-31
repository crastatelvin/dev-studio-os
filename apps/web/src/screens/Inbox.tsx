import { useEffect, useMemo, useState } from "react";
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

export function Inbox() {
  const [rows, setRows] = useState<EscalationRow[]>([]);
  const [selected, setSelected] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchEscalations()
      .then((items) => {
        if (active) setRows(items);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load open questions");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    setSelected((current) => Math.min(current, Math.max(0, rows.length - 1)));
  }, [rows.length]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "j" || event.key === "J") {
        event.preventDefault();
        setSelected((current) => Math.min(current + 1, Math.max(0, rows.length - 1)));
      }
      if (event.key === "k" || event.key === "K") {
        event.preventDefault();
        setSelected((current) => Math.max(0, current - 1));
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [rows.length]);

  const active = rows[selected] ?? null;
  const activeRecommendation = active ? recommendationOf(active) : null;
  const contextEntries = useMemo(() => {
    if (!active) return [];
    return Object.entries(active.context).filter(([key, value]) => {
      if (key === "recommendation") return false;
      return typeof value === "string" || typeof value === "number" || typeof value === "boolean";
    });
  }, [active]);

  async function onAnswer(row: EscalationRow, answer: string) {
    const token = window.localStorage.getItem("studio.humanToken") ?? "";
    setSubmitting(row.id);
    try {
      const ok = await answerEscalation(row.id, answer, "Dev Crasta", token);
      if (ok) {
        toast.success("Answer recorded", { description: "The studio has your direction and will resume." });
        setRows((current) => current.filter((item) => item.id !== row.id));
        window.dispatchEvent(new Event("studio:escalations"));
      } else {
        toast.error("Could not record answer", { description: "The escalation is still open." });
      }
    } catch (err) {
      toast.error("Could not record answer", { description: err instanceof Error ? err.message : "Network error" });
    } finally {
      setSubmitting(null);
    }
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
            <span className="stat-chip-label">Open questions</span>
            <strong>{rows.length}</strong>
          </div>
          <div className="keyboard-hint">
            <Keyboard size={15} />
            <kbd>J</kbd>
            <kbd>K</kbd>
            <span>navigate</span>
          </div>
        </div>
      </header>

      {error && (
        <div className="inline-banner inline-banner-danger" role="alert">
          <WarningCircle size={18} /> {error}
        </div>
      )}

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
        <div className="empty-state">
          <ChatCircleDots size={28} />
          <h2>No open escalations</h2>
          <p>The studio has no questions waiting on a human. New escalations appear here the moment a case pauses.</p>
        </div>
      )}

      {!loading && rows.length > 0 && (
        <div className="inbox-layout">
          <div className="inbox-list" aria-label="Open escalations">
            {rows.map((row, index) => {
              const recommendation = recommendationOf(row);
              return (
                <motion.article
                  key={row.id}
                  className="escalation"
                  data-selected={String(index === selected)}
                  data-kind={row.kind}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: Math.min(index * 0.04, 0.15), duration: 0.22 }}
                  onClick={() => setSelected(index)}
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
                  <div className="escalation-options">
                    {row.options.slice(0, 3).map((option, optionIndex) => (
                      <button
                        key={option.index}
                        type="button"
                        className="option-pill"
                        disabled={submitting === row.id}
                        onClick={(event) => {
                          event.stopPropagation();
                          setSelected(index);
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
              {activeRecommendation && (
                <div className="recommendation-card">
                  <Lightbulb size={18} weight="fill" />
                  <div>
                    <span className="field-label">AI recommendation</span>
                    <strong>{activeRecommendation}</strong>
                  </div>
                </div>
              )}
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
              <div className="detail-callout">
                <PaperPlaneTilt size={17} />
                <p>Pick an option on the left or choose your own answer. Every answer is written to the audit chain.</p>
              </div>
            </aside>
          )}
        </div>
      )}
    </div>
  );
}
