/** ⌘K quick jump (D-3.9): search tickets and jump to the cockpit. */

export interface JumpTarget {
  readonly id: string;
  readonly title: string;
}

export function filterTargets(targets: ReadonlyArray<JumpTarget>, query: string): JumpTarget[] {
  const q = query.trim().toLowerCase();
  if (q === "") return [...targets];
  return targets.filter((t) => t.title.toLowerCase().includes(q) || t.id.toLowerCase().includes(q));
}

export function openQuickJump(
  targets: ReadonlyArray<JumpTarget>,
  onPick: (target: JumpTarget) => void,
): () => void {
  const overlay = document.createElement("div");
  overlay.className = "quickjump";
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-label", "Quick jump");
  const input = document.createElement("input");
  input.type = "search";
  input.placeholder = "Jump to a ticket…";
  const list = document.createElement("ul");
  overlay.append(input, list);

  let visible = filterTargets(targets, "");
  const draw = (): void => {
    list.replaceChildren();
    for (const t of visible.slice(0, 20)) {
      const li = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${t.title} (${t.id.slice(0, 8)})`;
      button.addEventListener("click", () => { close(); onPick(t); });
      li.append(button);
      list.append(li);
    }
  };
  const close = (): void => {
    overlay.remove();
    input.removeEventListener("keydown", onKey);
    document.removeEventListener("keydown", onEscape);
  };
  const onKey = (e: KeyboardEvent): void => {
    if (e.key === "Enter" && visible[0] !== undefined) { close(); onPick(visible[0]); }
  };
  const onEscape = (e: KeyboardEvent): void => { if (e.key === "Escape") close(); };
  input.addEventListener("input", () => { visible = filterTargets(targets, input.value); draw(); });
  input.addEventListener("keydown", onKey);
  document.addEventListener("keydown", onEscape);
  draw();
  document.body.append(overlay);
  input.focus();
  return close;
}
