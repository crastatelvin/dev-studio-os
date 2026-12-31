import { useEffect, useRef, useState } from "react";
import { CaretDown, Check, FolderSimple, GearSix, ListChecks, Stack } from "@phosphor-icons/react";
import type { Repository } from "../lib/repos";

export function WorkspaceMenu({
  repos,
  activeRepoId,
  onSelect,
  onManage,
  onOnboarding,
}: {
  readonly repos: ReadonlyArray<Repository>;
  readonly activeRepoId: string | null;
  readonly onSelect: (repoId: string | null) => void;
  readonly onManage: () => void;
  readonly onOnboarding: () => void;
}) {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const active = repos.find((repo) => repo.id === activeRepoId) ?? null;

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!wrapperRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("pointerdown", onPointer);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="workspace-menu" ref={wrapperRef}>
      <button
        type="button"
        className="workspace-button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="workspace-mark"><FolderSimple size={15} weight="fill" /></span>
        <span className="workspace-copy">
          <small>Workspace</small>
          <strong>{active ? active.name : repos.length > 0 ? "All repositories" : "No repositories"}</strong>
        </span>
        <CaretDown size={13} className={open ? "caret-open" : ""} />
      </button>
      {open && (
        <div className="workspace-popover" role="menu" aria-label="Workspace">
          <button
            type="button"
            role="menuitemradio"
            aria-checked={activeRepoId === null}
            className="menu-item"
            onClick={() => { onSelect(null); setOpen(false); }}
          >
            <Stack size={15} />
            <span>All repositories</span>
            {activeRepoId === null && <Check size={14} className="menu-check" />}
          </button>
          {repos.map((repo) => (
            <button
              key={repo.id}
              type="button"
              role="menuitemradio"
              aria-checked={activeRepoId === repo.id}
              className="menu-item"
              onClick={() => { onSelect(repo.id); setOpen(false); }}
            >
              <FolderSimple size={15} />
              <span>
                {repo.name}
                <small>{repo.tickets_active} open · {repo.cost_spent_usd.toFixed(2)} spent</small>
              </span>
              {activeRepoId === repo.id && <Check size={14} className="menu-check" />}
            </button>
          ))}
          <div className="menu-separator" />
          <button
            type="button"
            role="menuitem"
            className="menu-item"
            onClick={() => { setOpen(false); onManage(); }}
          >
            <GearSix size={15} />
            <span>Manage repositories</span>
          </button>
          <button
            type="button"
            role="menuitem"
            className="menu-item"
            onClick={() => { setOpen(false); onOnboarding(); }}
          >
            <ListChecks size={15} />
            <span>Setup checklist</span>
          </button>
        </div>
      )}
    </div>
  );
}
