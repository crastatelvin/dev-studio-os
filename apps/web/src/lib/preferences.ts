import { useCallback, useEffect, useState } from "react";

export type Density = "comfortable" | "compact";
export type MotionPreference = "system" | "reduced";

export interface Preferences {
  readonly sidebarCollapsed: boolean;
  readonly density: Density;
  readonly motion: MotionPreference;
  readonly lastRepoId: string | null;
}

export const DEFAULT_PREFERENCES: Preferences = {
  sidebarCollapsed: false,
  density: "comfortable",
  motion: "system",
  lastRepoId: null,
};

const STORAGE_KEY = "studio.preferences.v1";

function normalize(raw: unknown): Preferences {
  if (typeof raw !== "object" || raw === null) return DEFAULT_PREFERENCES;
  const record = raw as Record<string, unknown>;
  return {
    sidebarCollapsed: record.sidebarCollapsed === true,
    density: record.density === "compact" ? "compact" : "comfortable",
    motion: record.motion === "reduced" ? "reduced" : "system",
    lastRepoId: typeof record.lastRepoId === "string" && record.lastRepoId ? record.lastRepoId : null,
  };
}

export function loadPreferences(): Preferences {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (!stored) return DEFAULT_PREFERENCES;
    return normalize(JSON.parse(stored) as unknown);
  } catch {
    return DEFAULT_PREFERENCES;
  }
}

export function savePreferences(preferences: Preferences): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(preferences));
  } catch {
    // A locked-down browser still keeps the in-memory preference for this tab.
  }
}

export function applyPreferences(preferences: Preferences): void {
  const root = document.documentElement;
  root.dataset.density = preferences.density;
  root.dataset.motion = preferences.motion;
}

export function usePreferences(): {
  readonly preferences: Preferences;
  readonly setPreference: <K extends keyof Preferences>(key: K, value: Preferences[K]) => void;
  readonly resetPreferences: () => void;
} {
  const [preferences, setPreferences] = useState<Preferences>(() => loadPreferences());

  useEffect(() => {
    applyPreferences(preferences);
  }, [preferences]);

  const setPreference = useCallback(<K extends keyof Preferences>(key: K, value: Preferences[K]) => {
    setPreferences((current) => {
      const next = { ...current, [key]: value };
      savePreferences(next);
      return next;
    });
  }, []);

  const resetPreferences = useCallback(() => {
    setPreferences(DEFAULT_PREFERENCES);
    savePreferences(DEFAULT_PREFERENCES);
  }, []);

  return { preferences, setPreference, resetPreferences };
}
