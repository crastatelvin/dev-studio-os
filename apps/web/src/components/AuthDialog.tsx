import { useEffect, useState, type FormEvent } from "react";
import { Key, ShieldCheck } from "@phosphor-icons/react";
import { Dialog } from "./Dialog";
import { setHumanToken } from "../lib/api";
import { fetchMe, type Me } from "../lib/me";
import { ssoLoginUrl } from "../lib/enterprise";

export function AuthDialog({
  open,
  onClose,
  onSignedIn,
  oidcEnabled,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly onSignedIn: (me: Me) => void;
  readonly oidcEnabled: boolean;
}) {
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setToken("");
      setError(null);
    }
  }, [open]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const value = token.trim();
    if (!value) {
      setError("Enter your operator token to continue.");
      return;
    }
    setBusy(true);
    setError(null);
    setHumanToken(value);
    try {
      const me = await fetchMe();
      if (!me.authenticated) {
        setHumanToken(null);
        setError("That credential was not accepted. Check the token and try again.");
        return;
      }
      onSignedIn(me);
      onClose();
    } catch {
      setHumanToken(null);
      setError("The studio API could not verify that token.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Sign in to act" width={460}>
      <form className="form-stack" onSubmit={submit}>
        <div className="dialog-lede">
          <span className="dialog-icon"><ShieldCheck size={21} weight="fill" /></span>
          <p>
            Reading the studio is open. Approving, answering, creating, and halting work
            require a human credential. No AI can make those decisions.
          </p>
        </div>
        <label className="form-field">
          <span>Operator token</span>
          <input
            type="password"
            autoComplete="current-password"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            placeholder="Paste STUDIO_HUMAN_TOKEN"
            disabled={busy}
          />
        </label>
        {oidcEnabled && (
          <div className="sso-panel">
            <a className="btn" href={ssoLoginUrl(window.location.pathname + window.location.search)}>
              Sign in with SSO
            </a>
            <p className="form-hint">
              Or paste a provider token above for this local client.
            </p>
          </div>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Keep reading
          </button>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            <Key size={15} />
            {busy ? "Checking…" : "Sign in"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
