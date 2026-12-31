/** Keyboard shortcuts for the shell (D-3.3): ⌘K / ⌘⇧K, J/K, 1/2/3. */

export type ShortcutHandlers = Readonly<Record<string, () => void>>;

export function shortcutToken(event: KeyboardEvent): string {
  const parts: string[] = [];
  if (event.metaKey || event.ctrlKey) parts.push("mod");
  if (event.shiftKey) parts.push("shift");
  if (event.altKey) parts.push("alt");
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key.toLowerCase();
  parts.push(key);
  return parts.join("+");
}

export function bindShortcuts(target: EventTarget, handlers: ShortcutHandlers): () => void {
  const onKeyDown = (raw: Event): void => {
    const event = raw as KeyboardEvent;
    const el = event.target as HTMLElement | null;
    if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable)) return;
    const action = handlers[shortcutToken(event)];
    if (action === undefined) return;
    event.preventDefault();
    action();
  };
  target.addEventListener("keydown", onKeyDown);
  return () => target.removeEventListener("keydown", onKeyDown);
}
