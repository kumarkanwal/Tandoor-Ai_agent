import { describe, expect, it, vi } from "vitest";
import type { Cart, Dish, Order } from "../src/api";
import { cartPanel, dishCards, orderCard, reviewReceipt } from "../src/ui/cards";

const cart: Cart = {
  lines: [
    {
      menu_item_id: 1,
      menu_code: "M1",
      name: "Karahi",
      quantity: 2,
      unit_price: 400,
      line_total: 800,
      image_url: null,
      serves_persons: 2,
      course: "main",
      note: null,
    },
  ],
  bill: {
    subtotal: 800,
    gst_rate: 0.15,
    gst_amount: 120,
    delivery_fee: 100,
    total: 1020,
    delivery_shortfall: 0,
    free_delivery_shortfall: 200,
  },
};
describe("cart and dish cards", () => {
  it("displays the backend bill and sends the changed quantity", () => {
    const change = vi.fn();
    const node = cartPanel(
      "http://localhost:8000",
      cart,
      true,
      "delivery",
      vi.fn(),
      change,
      false,
    );
    expect(node.textContent).toContain("Rs 1,020");
    expect(node.textContent).toContain("GST (15%)");
    expect(node.textContent).toContain("Rs 200 until free delivery");
    (
      node.querySelector('[aria-label="Add one Karahi"]') as HTMLButtonElement
    ).click();
    expect(change).toHaveBeenCalledWith(cart.lines[0], 3);
  });
  it("uses a placeholder for missing photos and calls add", () => {
    const dish: Dish = {
      menu_code: "M1",
      name: "Karahi",
      price_pkr: 800,
      image_url: null,
      serves_persons: 2,
      spice_level: 1,
      is_vegetarian: false,
      course: "main",
    };
    const add = vi.fn();
    const node = dishCards("http://localhost:8000", [dish], add, false);
    expect(node.querySelector("img")).toBeNull();
    expect(node.textContent).toContain("🍛");
    node.querySelector("button")!.click();
    expect(add).toHaveBeenCalledWith(dish);
  });
  it("replaces a failed photo with a neutral course placeholder", () => {
    const dish: Dish = {
      menu_code: "M2",
      name: "Salad",
      price_pkr: 100,
      image_url: "/static/menu/M2.webp",
      serves_persons: 1,
      spice_level: 0,
      is_vegetarian: true,
      course: "side",
    };
    const node = dishCards("http://localhost:8000", [dish], vi.fn(), false);
    expect(node.querySelector("img")!.alt).toBe("");
    expect(node.querySelector("img")!.getAttribute("aria-hidden")).toBe("true");
    expect(node.textContent?.match(/Salad/g)).toHaveLength(1);
    node.querySelector("img")!.dispatchEvent(new Event("error"));
    expect(node.querySelector("img")).toBeNull();
    expect(node.textContent).toContain("🥗");
  });
  it("renders order details and track button", () => {
    const order: Order = {
      order_number: "UTG-PECHS-000123",
      total: "1020.00",
      status: "placed",
      payment_method: "pay_at_counter",
    };
    const track = vi.fn();
    const node = orderCard(order, null, "PECHS", track);
    expect(node.textContent).toContain("UTG-PECHS-000123");
    expect(node.textContent).toContain("Pay at counter");
    expect(node.textContent).not.toContain("Rs");
    node.querySelector("button")!.click();
    expect(track).toHaveBeenCalledWith(order.order_number);
  });
});

it("renders the reviewed amounts and item quantities as a receipt", () => {
  const node = reviewReceipt({...cart,branch:"PECHS",order_type:"delivery",party_size:null},"2026-12-18T12:00:00Z");
  expect(node.textContent).toContain("PECHS · Delivery");
  expect(node.textContent).toContain("2 × Rs 400");
  expect(node.textContent).toContain("GST (15%)Rs 120");
  expect(node.textContent).toContain("DeliveryRs 100");
  expect(node.querySelector(".receipt-total")?.textContent).toBe("TotalRs 1,020");
  expect(node.textContent).toContain("Cash on delivery");
});
