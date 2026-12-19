import type {
  Cart,
  Dish,
  Message,
  Order,
  QuickReply,
  SessionState,
} from "./api";

export interface DisplayMessage extends Message {
  quickReplies?: QuickReply[];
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

/** Rebuild a card only from the backend's deterministic placed-order receipt. */
export function restoreOrder(content: string): Order | undefined {
  const receipt = content.match(
    /^Your order (UTG-[A-Z0-9-]+) is placed\. Total: (?:PKR|Rs) ([\d,]+(?:\.\d{1,2})?)\. Please (pay cash on delivery|pay at the counter)\.$/,
  ) ?? content.match(/^Aap ka order (UTG-[A-Z0-9-]+) ho gaya\. Total: Rs ([\d,]+(?:\.\d{1,2})?)\. (Delivery par cash|Counter par) ada karein\.$/);
  if (!receipt) {
    const placed = content.match(
      /^Your order (UTG-[A-Z0-9-]+) is placed\. Please (pay cash on delivery|pay at the counter)\.$/,
    ) ?? content.match(
      /^Aap ka order (UTG-[A-Z0-9-]+) ho gaya\. (Delivery par cash|Counter par) ada karein\.$/,
    );
    if (!placed) return undefined;
    return {
      order_number: placed[1],
      status: "placed",
      payment_method:
        placed[2] === "pay cash on delivery" || placed[2] === "Delivery par cash"
          ? "cash_on_delivery"
          : "pay_at_counter",
    };
  }
  return {
    order_number: receipt[1],
    total: receipt[2].replace(/,/g, ""),
    status: "placed",
    payment_method:
      receipt[3] === "pay cash on delivery" || receipt[3] === "Delivery par cash"
        ? "cash_on_delivery"
        : "pay_at_counter",
  };
}
