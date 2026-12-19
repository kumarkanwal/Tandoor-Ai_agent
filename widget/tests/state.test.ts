import { describe, expect, it } from "vitest";
import { restoreOrder } from "../src/state";

describe("restoring placed orders", () => {
  it.each([
    ["Your order UTG-PECHS-000123 is placed. Please pay at the counter.", "pay_at_counter"],
    ["Aap ka order UTG-PECHS-000123 ho gaya. Delivery par cash ada karein.", "cash_on_delivery"],
  ])("restores the order card without a chat total", (message, payment) => {
    expect(restoreOrder(message)).toEqual({
      order_number: "UTG-PECHS-000123",
      status: "placed",
      payment_method: payment,
    });
  });

  it("still restores older order messages", () => {
    expect(restoreOrder(
      "Your order UTG-PECHS-000123 is placed. Total: PKR 2013.00. Please pay at the counter.",
    )?.order_number).toBe("UTG-PECHS-000123");
  });
});
