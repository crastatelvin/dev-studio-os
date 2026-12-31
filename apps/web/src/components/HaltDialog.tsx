import { useEffect, useState } from "react";
import { Dialog } from "./Dialog";

export function HaltDialog({
  open,
  mode,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  readonly open: boolean;
  readonly mode: "halt" | "resume";
  readonly busy: boolean;
  readonly error: string | null;
  readonly onClose: () => void;
  readonly onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (open) setReason("");
  }, [open, mode]);

  const halting = mode === "halt";

  return (
    <Dialog open={open} onClose={onClose} title={halting ? "Pause the studio" : "Resume the studio"} width={480}>
      <form
        className="form-stack"
        onSubmit={(event) => {
          event.preventDefault();
          onConfirm(reason.trim());
        }}
      >
        <p className="dialog-lede">
          {halting
            ? "New work stops immediately. A stage already running finishes its current process, but no new job is claimed until you resume."
            : "The studio will start claiming queued work again. Any pause on running stages remains untouched."}
        </p>
        <label className="form-field">
          <span>{halting ? "Reason for the pause" : "Reason for resuming"}</span>
          <textarea
            rows={3}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder={halting ? "e.g. Cost review before the next batch" : "e.g. Budget reviewed and approved"}
            disabled={busy}
          />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className={"btn " + (halting ? "btn-danger" : "btn-primary")} disabled={busy}>
            {busy ? "Working…" : halting ? "Pause studio" : "Resume studio"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
