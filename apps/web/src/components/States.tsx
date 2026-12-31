import type { ReactNode } from "react";
import { ArrowClockwise, WarningCircle } from "@phosphor-icons/react";

export function LoadingState({ label = "Loading…" }: { readonly label?: string }) {
  return (
    <div className="state-panel" role="status" aria-live="polite">
      <span className="loading-dot" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon,
  action,
}: {
  readonly title: string;
  readonly description: string;
  readonly icon?: ReactNode;
  readonly action?: { readonly label: string; readonly onClick: () => void } | undefined;
}) {
  return (
    <div className="empty-state state-panel">
      {icon}
      <h2>{title}</h2>
      <p>{description}</p>
      {action && (
        <button type="button" className="btn" onClick={action.onClick}>
          {action.label}
        </button>
      )}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  retryLabel = "Try again",
}: {
  readonly message: string;
  readonly onRetry?: (() => void) | undefined;
  readonly retryLabel?: string;
}) {
  return (
    <div className="inline-banner inline-banner-danger state-error" role="alert">
      <WarningCircle size={18} />
      <span>{message}</span>
      {onRetry && (
        <button type="button" className="state-retry" onClick={onRetry}>
          <ArrowClockwise size={14} /> {retryLabel}
        </button>
      )}
    </div>
  );
}

export function StaleBanner({
  title = "Stale data",
  message,
  onRetry,
  retryLabel = "Retry now",
}: {
  readonly title?: string;
  readonly message: string;
  readonly onRetry?: (() => void) | undefined;
  readonly retryLabel?: string;
}) {
  return (
    <div className="global-banner error-banner" role="alert">
      <strong>{title}.</strong> {message}
      {onRetry && (
        <button type="button" className="banner-action" onClick={onRetry}>
          {retryLabel}
        </button>
      )}
    </div>
  );
}
