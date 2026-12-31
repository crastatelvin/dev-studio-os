import { Dialog } from "./Dialog";

interface ShortcutGroup {
  readonly title: string;
  readonly items: ReadonlyArray<{ readonly keys: string; readonly action: string }>;
}

const GROUPS: ReadonlyArray<ShortcutGroup> = [
  {
    title: "Global",
    items: [
      { keys: "1 – 4", action: "Move between board, inbox, trust, and pod" },
      { keys: "⌘ / Ctrl + K", action: "Open the command palette" },
      { keys: "⌘ / Ctrl + Shift + K", action: "Open the inbox" },
      { keys: "[", action: "Collapse or expand the sidebar" },
      { keys: "?", action: "Open this shortcut sheet" },
      { keys: "Esc", action: "Close a dialog, drawer, or overlay" },
    ],
  },
  {
    title: "Board",
    items: [
      { keys: "Tab", action: "Move through lane filters, cards, and actions" },
      { keys: "Enter", action: "Open the focused ticket or control" },
    ],
  },
  {
    title: "Cockpit",
    items: [
      { keys: "⌘ / Ctrl + Enter", action: "Submit the active decision dialog" },
      { keys: "Esc", action: "Close the evidence drawer or dialog" },
    ],
  },
  {
    title: "Inbox",
    items: [
      { keys: "⌘ / Ctrl + Enter", action: "Send the custom answer" },
      { keys: "Enter", action: "Choose the focused option" },
    ],
  },
  {
    title: "Palette",
    items: [
      { keys: "↑ ↓", action: "Move between commands and tickets" },
      { keys: "Enter", action: "Run the selected command" },
      { keys: "Esc", action: "Close the palette" },
    ],
  },
];

export function ShortcutSheet({ open, onClose }: { readonly open: boolean; readonly onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Keyboard shortcuts" width={560}>
      <div className="shortcut-groups dialog-shortcuts">
        {GROUPS.map((group) => (
          <section key={group.title} className="shortcut-group" aria-label={group.title + " shortcuts"}>
            <h3>{group.title}</h3>
            <div className="shortcut-grid">
              {group.items.map((shortcut) => (
                <div key={shortcut.keys} className="shortcut-row">
                  <kbd>{shortcut.keys}</kbd>
                  <span>{shortcut.action}</span>
                </div>
              ))}
            </div>
          </section>
        ))}
      </div>
    </Dialog>
  );
}
