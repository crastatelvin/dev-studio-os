/**
 * Hold-to-halt: the global stop control must be deliberate (D-3.2, DS-07).
 *
 * A single click is too easy to hit by accident; a hold past `holdMs` is not. The
 * helper is framework-free so it works on the raw DOM and in any component wrapper.
 */

export interface HoldToHaltOptions {
  readonly holdMs?: number;
  readonly onHalt: () => void;
  readonly onProgress?: (fraction: number) => void;
}

const DEFAULT_HOLD_MS = 700;

export function holdToHalt(button: HTMLElement, options: HoldToHaltOptions): () => void {
  const holdMs = options.holdMs ?? DEFAULT_HOLD_MS;
  let timer: number | undefined;
  let frame: number | undefined;

  const clear = (): void => {
    if (timer !== undefined) window.clearTimeout(timer);
    if (frame !== undefined) window.cancelAnimationFrame(frame);
    timer = undefined;
    frame = undefined;
  };

  const start = (): void => {
    clear();
    const startedAt = performance.now();
    const tick = (now: number): void => {
      const fraction = Math.min(1, (now - startedAt) / holdMs);
      options.onProgress?.(fraction);
      if (fraction < 1) frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    timer = window.setTimeout(() => {
      clear();
      options.onHalt();
    }, holdMs);
  };

  button.addEventListener("pointerdown", start);
  button.addEventListener("pointerup", clear);
  button.addEventListener("pointerleave", clear);
  button.addEventListener("pointercancel", clear);

  return () => {
    clear();
    button.removeEventListener("pointerdown", start);
    button.removeEventListener("pointerup", clear);
    button.removeEventListener("pointerleave", clear);
    button.removeEventListener("pointercancel", clear);
  };
}
