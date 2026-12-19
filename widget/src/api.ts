export type Money = string | number;
export type QuickReply = string | { label: string; action: string };
export interface Dish {
  menu_code: string;
  name: string;
  price_pkr: Money | null;
  image_url: string | null;
  serves_persons: number;
  spice_level: number | null;
  is_vegetarian: boolean;
  course: string | null;
}
export interface CartLine {
  menu_item_id: number;
  menu_code: string;
  name: string;
  quantity: number;
  unit_price: Money;
  line_total: Money;
  image_url: string | null;
  serves_persons: number;
  course: string | null;
  note: string | null;
}
export interface Bill {
  subtotal: Money;
  gst_rate: Money;
  gst_amount: Money;
  delivery_fee: Money;
  total: Money;
  delivery_shortfall: Money;
  free_delivery_shortfall: Money;
}
export interface Cart {
  lines: CartLine[];
  bill: Bill;
}
export interface Order {
  order_number: string;
  status: string;
  total?: Money;
  payment_method: string;
}
export interface SessionState {
  session_id: string;
  stage: string;
  language: string | null;
  branch_id: number | null;
  order_type: string | null;
  party_size: number | null;
  cart: Cart;
}
export interface Receipt {
  branch: string | null;
  order_type: string;
  party_size: number | null;
  lines: Pick<CartLine,"name"|"quantity"|"unit_price"|"line_total">[];
  bill: Bill;
}
export interface Message {
  receipt?: Receipt | null;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}
export interface Greeting {
  session_id: string;
  greeting: string;
  quick_replies: QuickReply[];
}
export interface Turn {
  receipt?: Receipt | null;
  reply: string;
  quick_replies: QuickReply[];
  stage: string;
  cart: Cart;
  order: Order | null;
  suggested_items: Dish[];
}
export type ErrorKind =
  "network" | "rate" | "busy" | "expired" | "details" | "other";
export class ApiError extends Error {
  constructor(
    public kind: ErrorKind,
    public status = 0,
  ) {
    super(kind);
  }
}

export class ApiClient {
  constructor(
    public base: string,
    private timeout = 20_000,
  ) {}
  async request<T>(
    path: string,
    options: RequestInit = {},
    timeout = this.timeout,
  ): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(`${this.base}/api/v1${path}`, {
        ...options,
        headers: { "Content-Type": "application/json", ...options.headers },
        signal: controller.signal,
      });
      if (!response.ok) {
        if (response.status === 404 || response.status === 410)
          throw new ApiError("expired", response.status);
        if (response.status === 429)
          throw new ApiError("rate", response.status);
        if (response.status >= 500) throw new ApiError("busy", response.status);
        if (response.status === 409) {
          const body: unknown = await response.json().catch(() => ({}));
          if (
            typeof body === "object" &&
            body !== null &&
            "code" in body &&
            body.code === "order_details_required"
          )
            throw new ApiError("details", 409);
        }
        throw new ApiError("other", response.status);
      }
      return (await response.json()) as T;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new ApiError("network");
    } finally {
      clearTimeout(timer);
    }
  }
  create(): Promise<Greeting> {
    return this.request("/chat/sessions", { method: "POST" });
  }
  state(id: string): Promise<SessionState> {
    return this.request(`/chat/sessions/${encodeURIComponent(id)}`);
  }
  history(id: string): Promise<Message[]> {
    return this.request(`/chat/sessions/${encodeURIComponent(id)}/messages`);
  }
  send(
    id: string,
    message: string,
    action?: string,
    clientMessageId?: string,
  ): Promise<Turn> {
    return this.request(
      `/chat/sessions/${encodeURIComponent(id)}/messages`,
      {
        method: "POST",
        body: JSON.stringify({
          message,
          action,
          client_message_id: clientMessageId,
        }),
      },
      60_000,
    );
  }
  add(id: string, menuCode: string, quantity = 1): Promise<{ cart: Cart }> {
    return this.request(`/chat/sessions/${encodeURIComponent(id)}/cart/items`, {
      method: "POST",
      body: JSON.stringify({ menu_code: menuCode, quantity }),
    });
  }
  update(
    id: string,
    menuCode: string,
    quantity: number,
  ): Promise<{ cart: Cart }> {
    return this.request(
      `/chat/sessions/${encodeURIComponent(id)}/cart/items/${encodeURIComponent(menuCode)}`,
      { method: "PATCH", body: JSON.stringify({ quantity }) },
    );
  }
  remove(id: string, menuCode: string): Promise<{ cart: Cart }> {
    return this.request(
      `/chat/sessions/${encodeURIComponent(id)}/cart/items/${encodeURIComponent(menuCode)}`,
      { method: "DELETE" },
    );
  }
  branch(id: number): Promise<{ name: string }> {
    return this.request(`/branches/${id}`);
  }
}

export function imageUrl(base: string, url: string | null): string | null {
  if (!url) return null;
  try {
    const resolved = new URL(url, `${base}/`);
    const origin = new URL(base).origin;
    return (resolved.protocol === "https:" || resolved.protocol === "http:") &&
      resolved.origin === origin
      ? resolved.href
      : null;
  } catch {
    return null;
  }
}
