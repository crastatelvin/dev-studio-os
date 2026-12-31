/** Live WebSocket store: one socket per tab, coalesced frames fanned out to listeners (D-3.3). */

export type HubFrame = {
  readonly type: string;
  readonly events: ReadonlyArray<Record<string, unknown>>;
};

export type ConnectionState = "closed" | "connecting" | "open";

export class LiveStore {
  #socket: WebSocket | null = null;
  #state: ConnectionState = "closed";
  #listeners = new Set<(frame: HubFrame) => void>();
  #stateListeners = new Set<(state: ConnectionState) => void>();
  #retry = 0;
  #url: string | null = null;
  #timer: ReturnType<typeof setTimeout> | null = null;
  #disposed = false;

  connect(url: string): void {
    this.#url = url;
    this.#disposed = false;
    this.#open();
  }

  close(): void {
    this.#disposed = true;
    if (this.#timer !== null) clearTimeout(this.#timer);
    this.#socket?.close();
    this.#socket = null;
    this.#setState("closed");
  }

  get state(): ConnectionState {
    return this.#state;
  }

  subscribe(listener: (frame: HubFrame) => void): () => void {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  onStateChange(listener: (state: ConnectionState) => void): () => void {
    this.#stateListeners.add(listener);
    return () => this.#stateListeners.delete(listener);
  }

  #open(): void {
    if (this.#url === null) return;
    this.#setState("connecting");
    const socket = new WebSocket(this.#url);
    this.#socket = socket;
    socket.addEventListener("open", () => {
      this.#retry = 0;
      this.#setState("open");
    });
    socket.addEventListener("message", (event: MessageEvent<string>) => {
      let frame: HubFrame;
      try {
        frame = JSON.parse(event.data) as HubFrame;
      } catch {
        return;
      }
      if (!Array.isArray(frame.events)) return;
      for (const listener of this.#listeners) listener(frame);
    });
    socket.addEventListener("close", () => {
      if (this.#disposed) return;
      this.#setState("closed");
      const delay = Math.min(5000, 250 * 2 ** this.#retry);
      this.#retry += 1;
      this.#timer = setTimeout(() => this.#open(), delay);
    });
  }

  #setState(state: ConnectionState): void {
    this.#state = state;
    for (const listener of this.#stateListeners) listener(state);
  }
}
