import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "@phosphor-icons/react";

export function HoldToHalt({
  halted,
  busy,
  onRequestHalt,
  onResume,
}: {
  readonly halted: boolean;
  readonly busy: boolean;
  readonly onRequestHalt: () => void;
  readonly onResume: () => void;
}) {
  const [holding, setHolding] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
  }, []);

  function cancel() {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setHolding(false);
  }

  function startHold() {
    if (busy || halted) return;
    setHolding(true);
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      setHolding(false);
      onRequestHalt();
    }, 650);
  }

  if (halted) {
    return (
      <button type="button" className="hold-button resume" onClick={onResume} disabled={busy}>
        <Play size={15} weight="fill" />
        <span>{busy ? "Resuming…" : "Resume studio"}</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      className={"hold-button" + (holding ? " holding" : "")}
      disabled={busy}
      onPointerDown={startHold}
      onPointerUp={cancel}
      onPointerLeave={cancel}
      onPointerCancel={cancel}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (!busy) onRequestHalt();
        }
      }}
    >
      <Pause size={15} weight="fill" />
      <span>{holding ? "Keep holding…" : "Hold to halt"}</span>
    </button>
  );
}
