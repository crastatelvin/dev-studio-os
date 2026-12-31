import { Component, type ReactNode } from "react";

interface ErrorBoundaryState {
  readonly error: Error | null;
  readonly reference: string;
  readonly copied: boolean;
}

function makeReference(): string {
  try {
    return "ERR-" + crypto.randomUUID().slice(0, 8).toUpperCase();
  } catch {
    return "ERR-" + Date.now().toString(36).toUpperCase();
  }
}

export class ErrorBoundary extends Component<{ readonly children: ReactNode }, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { error: null, reference: "", copied: false };

  static getDerivedStateFromError(error: unknown): Partial<ErrorBoundaryState> {
    return {
      error: error instanceof Error ? error : new Error(String(error)),
      reference: makeReference(),
      copied: false,
    };
  }

  async copyReference(): Promise<void> {
    try {
      await navigator.clipboard.writeText(this.state.reference);
      this.setState({ copied: true });
    } catch {
      this.setState({ copied: false });
    }
  }

  override render() {
    if (this.state.error === null) return this.props.children;
    return (
      <div className="error-boundary" role="alert">
        <div className="error-boundary-card">
          <p className="eyebrow">View error</p>
          <h1>The studio view stopped unexpectedly</h1>
          <p>
            Nothing was sent and no work was changed. Reload the view, or share the
            reference below with the person who runs this studio.
          </p>
          <p className="error-boundary-ref">
            Reference <code>{this.state.reference}</code>
          </p>
          <div className="error-boundary-actions">
            <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
              Reload studio
            </button>
            <button type="button" className="btn" onClick={() => void this.copyReference()}>
              {this.state.copied ? "Copied reference" : "Copy reference"}
            </button>
          </div>
        </div>
      </div>
    );
  }
}
