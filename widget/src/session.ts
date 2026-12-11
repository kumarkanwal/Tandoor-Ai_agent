import {
  ApiClient,
  ApiError,
  type Greeting,
  type Message,
  type SessionState,
} from "./api";

const KEY = "utg_session_id";
export class SessionManager {
  id: string | null = null;
  private creation: Promise<Greeting> | null = null;
  constructor(
    private api: ApiClient,
    private storage: Storage | null = safeStorage(),
  ) {
    try {
      this.id = this.storage?.getItem(KEY) ?? null;
    } catch {
      this.storage = null;
    }
  }
  private save(id: string | null): void {
    this.id = id;
    try {
      if (id) this.storage?.setItem(KEY, id);
      else this.storage?.removeItem(KEY);
    } catch {
      this.storage = null;
    }
  }
  async restore(): Promise<{
    state: SessionState;
    messages: Message[];
  } | null> {
    if (!this.id) return null;
    try {
      const [state, messages] = await Promise.all([
        this.api.state(this.id),
        this.api.history(this.id),
      ]);
      return { state, messages };
    } catch (error) {
      if (error instanceof ApiError && error.kind === "expired") {
        this.save(null);
        return null;
      }
      throw error;
    }
  }
  async create(): Promise<Greeting> {
    if (!this.creation)
      this.creation = this.api
        .create()
        .then((result) => {
          this.save(result.session_id);
          return result;
        })
        .finally(() => {
          this.creation = null;
        });
    return this.creation;
  }
  clear(): void {
    this.save(null);
  }
}
function safeStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}
