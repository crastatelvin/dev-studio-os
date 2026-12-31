import { Dialog } from "./Dialog";

const SHORTCUTS: ReadonlyArray<{ readonly keys: string; readonly action: string }> = [
  { keys: "1 – 4", action: "Move between board, inbox, trust, and pod" },
  { keys: "⌘ / Ctrl + K", action: "Jump to a ticket or page" },
  { keys: "⌘ / Ctrl + Shift + K", action: "Open the inbox" },
  { keys: "⌘ / Ctrl + Enter", action: "Send a decision or answer" },
  { keys: "?", action: "Open this shortcut sheet" },
  { keys: "Esc", action: "Close a dialog or drawer" },
  { keys: "[", action: "Collapse or expand the sidebar" },
];

export function ShortcutSheet({ open, onClose }: { readonly open: boolean; readonly onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Keyboard shortcuts" width={500}>
      <div className="shortcut-grid dialog-shortcuts">
        {SHORTCUTS.map((shortcut) => (
          <div key={shortcut.keys} className="shortcut-row">
            <kbd>{shortcut.keys}</kbd>
            <span>{shortcut.action}</span>
          </div>
        ))}
      </div>
    </Dialog>
  );
}
