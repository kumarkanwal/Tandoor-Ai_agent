import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const browser = await chromium.launch({
  headless: true,
  executablePath:
    process.env.CHROME_PATH ||
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
});
let phase = 0;
let quantity = 0;
const dish = {
  menu_code: "M1",
  name: "Chicken Karahi",
  price_pkr: 1600,
  image_url: null,
  serves_persons: 2,
  spice_level: 2,
  is_vegetarian: false,
  course: "main",
};
const bill = {
  subtotal: 1600,
  gst_rate: 0.15,
  gst_amount: 240,
  delivery_fee: 0,
  total: 1840,
  delivery_shortfall: 0,
  free_delivery_shortfall: 0,
};
const getCart = () => ({
  lines: quantity
    ? [
        {
          ...dish,
          menu_item_id: 1,
          quantity,
          unit_price: 1600,
          line_total: 1600,
          note: null,
        },
      ]
    : [],
  bill,
});
const errors = [];
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  page.setDefaultTimeout(6000);
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    let body;
    if (url.pathname.endsWith("/chat/sessions") && method === "POST")
      body = {
        session_id: "demo-session",
        greeting: "Assalam-o-Alaikum! Welcome to Urban Tandoor & Grill 🔥",
        quick_replies: ["🍚 Rice", "⭐ Famous dishes"],
      };
    else if (url.pathname.endsWith("/messages") && method === "POST") {
      if (route.request().postDataJSON().action === "add_item:M1") {
        quantity += 1;
        return route.fulfill({ json: {
          reply: "Added Chicken Karahi.",
          quick_replies: [{label: "2", action: "set_party_size:2"}],
          stage: "cart",
          cart: getCart(),
          order: null,
          suggested_items: [],
        }});
      }
      phase += 1;
      if (phase === 1)
        body = {
          reply: "Ji, try our Chicken Karahi.",
          quick_replies: [],
          stage: "browsing",
          cart: getCart(),
          order: null,
          suggested_items: [dish],
        };
      else if (phase === 2)
        body = {
          reply: "Order review: Chicken Karahi. Please confirm: yes or no?",
          quick_replies: [],
          stage: "review",
          receipt: {...getCart(),branch:"PECHS",order_type:"dine_in",party_size:2},
          cart: getCart(),
          order: null,
          suggested_items: [],
        };
      else {
        quantity = 0;
        body = {
          reply: "Your order is placed.",
          quick_replies: [],
          stage: "ordered",
          cart: getCart(),
          order: {
            order_number: "UTG-PECHS-000123",
            total: 1840,
            status: "placed",
            payment_method: "pay_at_counter",
          },
          suggested_items: [],
        };
      }
    } else if (url.pathname.includes("/cart/items")) {
      quantity =
        method === "DELETE"
          ? 0
          : method === "POST"
            ? quantity + 1
            : route.request().postDataJSON().quantity;
      body = { cart: getCart() };
    } else if (url.pathname.endsWith("/branches/1")) body = { name: "PECHS" };
    else if (url.pathname.endsWith("/messages")) body = [];
    else
      body = {
        session_id: "demo-session",
        branch_id: phase ? 1 : null,
        order_type: phase ? "dine_in" : null,
        stage: phase > 2 ? "ordered" : "cart",
        cart: getCart(),
      };
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
  });
  await page.route("https://widget.test/", route=>route.fulfill({
    contentType:"text/html",
    body:'<!doctype html><meta charset="utf-8"><body><script src="/urban-tandoor-widget.js" data-api-base="https://widget.test"></script></body>'
  }));
  await page.route("https://widget.test/urban-tandoor-widget.js",route=>route.fulfill({path:"dist/urban-tandoor-widget.js",contentType:"application/javascript"}));
  await page.goto("https://widget.test/");
  await page.getByRole("button", { name: "Open chat" }).click();
  await page.getByRole("button", { name: "🍚 Rice" }).click();
  await page.getByRole("button", { name: "Add Chicken Karahi" }).click();
  await page.getByText("✓ Added").waitFor({timeout:1200});
  await page.locator(".cart-bar").click();
  await page.getByRole("button", { name: "Remove one Chicken Karahi" }).click();
  await page
    .getByRole("button", { name: /Chicken Karahi removed. Undo/ })
    .click();
  await page.locator(".cart-bar").click();
  await page.getByRole("button", { name: "Add one Chicken Karahi" }).click();
  await mkdir("test-results", { recursive: true });
  await page.screenshot({ path: "test-results/widget-desktop.png" });
  await page.getByRole("textbox", { name: "Message" }).fill("Please review");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("article",{name:"Order review"}).waitFor();
  await page.getByRole("textbox", { name: "Message" }).fill("yes");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByText("UTG-PECHS-000123", { exact: false }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(300);
  const visible = await page.locator(".order-card").evaluate((card) => {
    const item = card.getBoundingClientRect();
    const bounds = card.closest(".messages").getBoundingClientRect();
    return {
      visible: item.bottom <= bounds.bottom + 1 && item.top >= bounds.top - 1,
      item: { top: item.top, bottom: item.bottom },
      bounds: { top: bounds.top, bottom: bounds.bottom },
      scrollTop: card.closest(".messages").scrollTop,
      scrollHeight: card.closest(".messages").scrollHeight,
    };
  });
  if (!visible.visible)
    throw new Error(
      `The order card did not scroll into view: ${JSON.stringify(visible)}`,
    );
  await page.screenshot({ path: "test-results/widget-mobile.png" });
  if (errors.length) throw new Error(errors.join("; "));
  console.log(
    "Browser smoke passed: launcher, quick reply, dish card, cart controls, review, order card, desktop and mobile.",
  );
} finally {
  await browser.close();
}
