import type { Cart, Dish, Message, Order, SessionState } from "./api";

export interface DisplayMessage extends Message {
  quickReplies?: string[];
  dishes?: Dish[];
  order?: Order;
}
export interface WidgetState {
  messages: DisplayMessage[];
  session: SessionState | null;
  cart: Cart | null;
  busy: boolean;
  error: string | null;
}
export function initialState(): WidgetState {
  return { messages: [], session: null, cart: null, busy: false, error: null };
}
