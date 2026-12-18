import {
  imageUrl,
  type Cart,
  type CartLine,
  type Dish,
  type Money,
  type Order,
  type Receipt,
  type SessionState,
} from "../api";
import { element } from "../render";

export function money(value: Money | null): string {
  if (value === null) return "Price unavailable";
  const raw = String(value);
  const [whole, decimal] = raw.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `Rs ${grouped}${decimal && !/^0+$/.test(decimal) ? `.${decimal}` : ""}`;
}
const icons: Record<string, string> = {
  starter: "🍢",
  main: "🍛",
  side: "🥗",
  bread: "🫓",
  drink: "🥤",
  dessert: "🍮",
};

export function photo(
  base: string,
  url: string | null,
  course: string | null,
  name: string,
): HTMLElement {
  const tile = element("div", "photo");
  const fallback = () => {
    tile.replaceChildren(document.createTextNode(icons[course ?? ""] ?? "🍽️"));
    tile.classList.add("photo-placeholder");
  };
  const src = imageUrl(base, url);
  if (!src) fallback();
  else {
    const image = document.createElement("img");
    image.loading = "lazy";
    image.alt = "";
    image.addEventListener("error", fallback, { once: true });
    image.src = src;
    tile.append(image);
  }
  return tile;
}

export function dishCards(
  base: string,
  dishes: Dish[],
  add: (dish: Dish) => void,
  busy: boolean,
  recentlyAdded = new Set<string>(),
): HTMLElement {
  const row = element("div", "dish-row");
  row.setAttribute("aria-label", "Suggested dishes");
  for (const dish of dishes) {
    const card = element("article", "dish-card");
    card.append(photo(base, dish.image_url, dish.course, dish.name));
    card.append(
      element("strong", "dish-name", dish.name),
      element("span", "dish-price", money(dish.price_pkr)),
    );
    const details = element(
      "span",
      "dish-meta",
      `Serves ${dish.serves_persons}${dish.spice_level ? ` · 🌶 ${dish.spice_level}` : ""}${dish.is_vegetarian ? " · Veg" : ""}`,
    );
    const button = element("button", "add-dish", recentlyAdded.has(dish.menu_code) ? "✓ Added" : "+ Add");
    button.type = "button";
    button.disabled = busy;
    button.setAttribute("aria-label", `Add ${dish.name}`);
    button.addEventListener("click", () => add(dish));
    card.append(details, button);
    row.append(card);
  }
  return row;
}

function billRow(
  label: string,
  amount: Money,
  className = "bill-row",
): HTMLElement {
  const row = element("div", className);
  row.append(element("span", "", label), element("strong", "", money(amount)));
  return row;
}
function positive(value: Money): boolean {
  return Number(value) > 0;
}
export function paymentLabel(type: string | null, method?: string): string {
  return method === "cash_on_delivery" || type === "delivery"
    ? "Cash on delivery"
    : "Pay at counter";
}
export function cartPanel(
  base: string,
  cart: Cart,
  expanded: boolean,
  type: string | null,
  toggle: () => void,
  change: (line: CartLine, quantity: number) => void,
  busy: boolean,
): HTMLElement {
  const wrapper = element("div", "cart-wrap");
  const count = cart.lines.reduce((sum, line) => sum + line.quantity, 0);
  const bar = element("button", "cart-bar");
  bar.type = "button";
  bar.setAttribute("aria-expanded", String(expanded));
  bar.append(
    element(
      "span",
      "",
      `🛒  ${count} ${count === 1 ? "item" : "items"} · ${money(cart.bill.subtotal)}`,
    ),
    element("span", "chevron", expanded ? "⌃" : "⌄"),
  );
  bar.addEventListener("click", toggle);
  wrapper.append(bar);
  if (!expanded) return wrapper;
  const body = element("div", "cart-body");
  for (const line of cart.lines) {
    const row = element("div", "cart-line");
    row.append(photo(base, line.image_url, line.course, line.name));
    const info = element("div", "line-info");
    info.append(
      element("strong", "", line.name),
      element("span", "line-meta", `Serving for ${line.serves_persons}`),
    );
    const controls = element("div", "quantity");
    const minus = element("button", "qty-button", "−");
    minus.type = "button";
    minus.disabled = busy;
    minus.setAttribute("aria-label", `Remove one ${line.name}`);
    minus.addEventListener("click", () => change(line, line.quantity - 1));
    const plus = element("button", "qty-button", "+");
    plus.type = "button";
    plus.disabled = busy || line.quantity >= 20;
    plus.setAttribute("aria-label", `Add one ${line.name}`);
    plus.addEventListener("click", () => change(line, line.quantity + 1));
    controls.append(
      minus,
      element("span", "qty-value", String(line.quantity)),
      plus,
    );
    row.append(
      info,
      controls,
      element("strong", "line-total", money(line.line_total)),
    );
    body.append(row);
  }
  const bill = element("div", "bill");
  bill.append(
    billRow("Subtotal", cart.bill.subtotal),
    billRow(`GST (${Number(cart.bill.gst_rate) * 100}%)`, cart.bill.gst_amount),
  );
  bill.append(billRow("Delivery fee", cart.bill.delivery_fee));
  bill.append(billRow("Total", cart.bill.total, "bill-row bill-total"));
  if (positive(cart.bill.delivery_shortfall))
    bill.append(
      element(
        "p",
        "bill-hint",
        `Add ${money(cart.bill.delivery_shortfall)} to meet the delivery minimum.`,
      ),
    );
  else if (positive(cart.bill.free_delivery_shortfall) && type === "delivery")
    bill.append(
      element(
        "p",
        "bill-hint",
        `${money(cart.bill.free_delivery_shortfall)} until free delivery.`,
      ),
    );
  bill.append(element("p", "payment", `Payment: ${paymentLabel(type)}`));
  body.append(bill);
  wrapper.append(body);
  return wrapper;
}
export function orderCard(
  order: Order,
  state: SessionState | null,
  branchName: string | null,
  track: (number: string) => void,
): HTMLElement {
  const card = element("article", "order-card");
  card.append(
    element("strong", "order-title", `✓  Order placed · ${order.order_number}`),
  );
  const type = (state?.order_type ?? "").replace("_", "-");
  card.append(
    element(
      "div",
      "order-details",
      [
        branchName,
        type,
        money(order.total),
        paymentLabel(type, order.payment_method),
        `Status: ${order.status}`,
      ]
        .filter(Boolean)
        .join(" · "),
    ),
  );
  const button = element("button", "track", "Track order");
  button.type = "button";
  button.addEventListener("click", () => track(order.order_number));
  card.append(button);
  return card;
}

export function reviewReceipt(receipt: Receipt, createdAt: string): HTMLElement {
  const card = element("article", "receipt");
  card.setAttribute("aria-label", "Order review");
  const { bill, lines, order_type: type, party_size: guests } = receipt;
  const issued = new Date(createdAt).toLocaleString("en-GB", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    timeZone: "Asia/Karachi",
  });
  const mode = type === "dine_in" ? "Dine-in" : type === "delivery" ? "Delivery" : "Takeaway";
  card.append(
    element("div", "receipt-brand", "Urban Tandoor & Grill"),
    element("strong", "receipt-title", "Order review"),
    element("div", "receipt-meta", [receipt.branch, mode, guests ? guests + (guests === 1 ? " guest" : " guests") : ""].filter(Boolean).join(" · ")),
    element("div", "receipt-time", issued + " PKT"),
  );
  const items = element("div", "receipt-items");
  for (const line of lines) {
    const row = billRow(line.name, line.line_total, "receipt-row");
    row.append(element("small", "", line.quantity + " × " + money(line.unit_price)));
    items.append(row);
  }
  const rate = Number((Number(bill.gst_rate) * 100).toFixed(2));
  card.append(items, billRow("Subtotal",bill.subtotal,"receipt-row"),
    billRow("GST ("+rate+"%)",bill.gst_amount,"receipt-row"));
  if (type === "delivery" || positive(bill.delivery_fee))
    card.append(billRow("Delivery", bill.delivery_fee, "receipt-row"));
  card.append(billRow("Total",bill.total,"receipt-row receipt-total"),
    element("div", "receipt-payment", paymentLabel(type)));
  return card;
}
