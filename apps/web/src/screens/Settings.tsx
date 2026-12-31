import {
  ArrowCounterClockwise,
  ArrowSquareOut,
  Bell,
  Info,
  Key,
  Plug,
  ShieldCheck,
  SignOut,
  SlidersHorizontal,
  UserCircle,
} from "@phosphor-icons/react";
import type { Me } from "../lib/me";
import type { Health } from "../lib/studio";
import type { Preferences } from "../lib/preferences";

const SHORTCUTS: ReadonlyArray<{ readonly keys: string; readonly action: string }> = [
  { keys: "1 – 4", action: "Move between board, inbox, team, and metrics" },
  { keys: "⌘ / Ctrl + K", action: "Jump to a ticket or page" },
  { keys: "⌘ / Ctrl + Enter", action: "Send a decision or answer" },
  { keys: "?", action: "Open the shortcut sheet" },
  { keys: "Esc", action: "Close a dialog or drawer" },
];

function syncLabel(timestamp: number | null): string {
  if (timestamp === null) return "No sync yet";
  return new Date(timestamp).toLocaleTimeString();
}

function socketLabel(state: "local" | "connecting" | "live" | "reconnecting"): string {
  if (state === "live") return "Connected";
  if (state === "connecting") return "Connecting…";
  if (state === "reconnecting") return "Reconnecting…";
  return "Offline";
}

export function Settings({
  me,
  health,
  apiState,
  socketState,
  lastSync,
  preferences,
  onChangePreference,
  onResetPreferences,
  onSignIn,
  onSignOut,
  onOpenRepositories,
}: {
  readonly me: Me;
  readonly health: Health | null;
  readonly apiState: "checking" | "online" | "offline";
  readonly socketState: "local" | "connecting" | "live" | "reconnecting";
  readonly lastSync: number | null;
  readonly preferences: Preferences;
  readonly onChangePreference: <K extends keyof Preferences>(key: K, value: Preferences[K]) => void;
  readonly onResetPreferences: () => void;
  readonly onSignIn: () => void;
  readonly onSignOut: () => void;
  readonly onOpenRepositories: () => void;
}) {
  return (
    <section className="screen settings-screen">
      <header className="screen-head">
        <div>
          <p className="eyebrow">Studio</p>
          <h1>Settings</h1>
          <p className="screen-lede">Your identity, this studio’s health, and the shortcuts that keep it fast.</p>
        </div>
      </header>

      <div className="settings-grid">
        <section className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon"><UserCircle size={20} weight="duotone" /></span>
            <div>
              <h2>Operator</h2>
              <p>{me.authenticated ? "You can take human decisions." : "You are reading the studio without acting."}</p>
            </div>
          </div>
          <div className="identity-row">
            <span className="avatar avatar-lg">{me.display_name.slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{me.display_name}</strong>
              <p>{me.authenticated ? me.actor + (me.email ? " · " + me.email : "") : "Guest reader"}</p>
            </div>
            <span className={"status-pill " + (me.authenticated ? "done" : "idle")}>
              {me.authenticated ? "Human operator" : "Read-only"}
            </span>
          </div>
          <dl className="detail-list">
            <div><dt>Auth method</dt><dd>{me.auth_method}</dd></div>
            <div><dt>Roles</dt><dd>{me.roles.join(", ") || "viewer"}</dd></div>
            <div><dt>Capabilities</dt><dd>{me.capabilities.join(", ")}</dd></div>
          </dl>
          <div className="settings-actions">
            {me.authenticated ? (
              <button type="button" className="btn" onClick={onSignOut}><SignOut size={15} /> Sign out</button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={onSignIn}><Key size={15} /> Sign in to act</button>
            )}
            <button type="button" className="btn" onClick={onOpenRepositories}><ArrowSquareOut size={15} /> Manage repositories</button>
          </div>
          <p className="settings-note"><ShieldCheck size={14} /> Only a human credential can approve, answer, halt, or create work. AI agents cannot make those decisions.</p>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon"><Plug size={20} weight="duotone" /></span>
            <div>
              <h2>Connections</h2>
              <p>Live signals from the studio.</p>
            </div>
          </div>
          <dl className="detail-list">
            <div>
              <dt>API</dt>
              <dd><span className={"status-dot " + apiState} />{apiState === "online" ? "Online" : apiState === "checking" ? "Checking…" : "Offline"}</dd>
            </div>
            <div>
              <dt>Live updates</dt>
              <dd><span className={"status-dot " + (socketState === "live" ? "online" : socketState === "local" ? "offline" : "checking")} />{socketLabel(socketState)}</dd>
            </div>
            <div><dt>Last sync</dt><dd>{syncLabel(lastSync)}</dd></div>
            <div><dt>Audit chain</dt><dd>{health ? (health.audit_chain_ok ? "Verified" : "Broken") : "—"}</dd></div>
            <div><dt>Database</dt><dd>{health ? (health.database ? "Connected" : "Unavailable") : "—"}</dd></div>
          </dl>
          {health && health.config_violations.length > 0 && (
            <div className="alert-banner" role="alert">
              <strong>Configuration needs attention.</strong> {health.config_violations.join(" · ")}
            </div>
          )}
        </section>

        <section className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon"><SlidersHorizontal size={20} weight="duotone" /></span>
            <div>
              <h2>Appearance</h2>
              <p>Preferences are stored locally on this device.</p>
            </div>
          </div>
          <div className="preference-row">
            <div>
              <strong>Density</strong>
              <p>Comfortable keeps extra breathing room; compact fits more work on screen.</p>
            </div>
            <div className="segmented" role="group" aria-label="Density">
              {(["comfortable", "compact"] as const).map((density) => (
                <button
                  key={density}
                  type="button"
                  className={preferences.density === density ? "is-active" : undefined}
                  aria-pressed={preferences.density === density}
                  onClick={() => onChangePreference("density", density)}
                >
                  {density === "comfortable" ? "Comfortable" : "Compact"}
                </button>
              ))}
            </div>
          </div>
          <div className="preference-row">
            <div>
              <strong>Motion</strong>
              <p>System follows this device. Reduce motion disables transitions immediately.</p>
            </div>
            <div className="segmented" role="group" aria-label="Motion">
              {(["system", "reduced"] as const).map((motion) => (
                <button
                  key={motion}
                  type="button"
                  className={preferences.motion === motion ? "is-active" : undefined}
                  aria-pressed={preferences.motion === motion}
                  onClick={() => onChangePreference("motion", motion)}
                >
                  {motion === "system" ? "System" : "Reduce motion"}
                </button>
              ))}
            </div>
          </div>
          <div className="preference-row">
            <div>
              <strong>Sidebar</strong>
              <p>{preferences.sidebarCollapsed ? "Starts collapsed into icons." : "Starts expanded with labels."}</p>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => onChangePreference("sidebarCollapsed", !preferences.sidebarCollapsed)}
            >
              {preferences.sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            </button>
          </div>
          <div className="settings-actions">
            <button type="button" className="btn" onClick={onResetPreferences}>
              <ArrowCounterClockwise size={15} /> Reset preferences
            </button>
          </div>
          <p className="settings-note">Last workspace: {preferences.lastRepoId ?? "not selected yet"}.</p>
        </section>

        <section className="panel settings-card">
          <div className="settings-card-head">
            <span className="settings-icon"><Bell size={20} weight="duotone" /></span>
            <div>
              <h2>Notifications</h2>
              <p>Notification channels arrive later in the upgrade.</p>
            </div>
          </div>
          <p className="settings-note">The notification centre and routing rules arrive in Phase 2. Nothing is switchable here yet, so there are no dead switches.</p>
          <p className="settings-note">Today the live connection and the inbox badge keep you current.</p>
        </section>

        <section className="panel settings-card settings-span">
          <h2>Keyboard</h2>
          <p className="settings-card-sub">Fast hands, no hidden gates.</p>
          <div className="shortcut-grid">
            {SHORTCUTS.map((shortcut) => (
              <div key={shortcut.keys} className="shortcut-row">
                <kbd>{shortcut.keys}</kbd>
                <span>{shortcut.action}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="panel settings-card settings-span">
          <div className="settings-card-head">
            <span className="settings-icon"><Info size={20} weight="duotone" /></span>
            <div>
              <h2>About</h2>
              <p>Dev Studio OS · {health?.version ?? "version unavailable"}</p>
            </div>
          </div>
          <dl className="detail-list">
            <div><dt>Operator name</dt><dd>{me.operator_name}</dd></div>
            <div><dt>OIDC</dt><dd>{me.oidc_enabled ? "Configured" : "Not configured"}</dd></div>
            <div><dt>Mode</dt><dd>{me.auth_method === "none" ? "Read-only local" : "Human authenticated"}</dd></div>
          </dl>
        </section>
      </div>
    </section>
  );
}
