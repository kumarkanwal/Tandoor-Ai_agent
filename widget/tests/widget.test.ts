import { afterEach, expect, it, vi } from "vitest";
import { Widget } from "../src/ui/widget";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  document.body.replaceChildren();
});

it.each(["floating", "centered"] as const)("shows a top cart ribbon and closes its dropdown in %s mode", async (mode) => {
  const cart = { lines: [{ menu_item_id: 1, menu_code: "M1", name: "Chicken Tikka", quantity: 1, unit_price: 1200, line_total: 1200, image_url: null, serves_persons: 1, course: "main", note: null }], bill: { subtotal: 1200, gst_rate: .15, gst_amount: 180, delivery_fee: 0, total: 1380, delivery_shortfall: 0, free_delivery_shortfall: 0 } };
  const empty = { lines: [], bill: cart.bill };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const body = url.endsWith("/chat/sessions") ? { session_id: "abc", greeting: "Welcome", quick_replies: [] } :
      url.endsWith("/messages") && init?.method === "POST" ? { reply: "Added", quick_replies: [], cart, stage: "cart", order: null, suggested_items: [] } :
      { session_id: "abc", stage: "cart", branch_id: null, order_type: "dine_in", cart };
    return new Response(JSON.stringify(body), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const host = document.createElement("div");
  document.body.append(host);
  const root = host.attachShadow({ mode: "open" });
  const widget = new Widget(root, { apiBase: "http://localhost:8000", title: "Urban", subtitle: "Hello", primaryColor: "#C2410C", position: "right", open: false, mode });
  await widget.open();
  expect(root.querySelector(".cart-bar")).toBeNull();
  await widget.send("Add Chicken Tikka");
  const area = root.querySelector(".cart-area")!;
  expect(area.previousElementSibling?.classList.contains("header")).toBe(true);
  expect(area.nextElementSibling?.classList.contains("messages")).toBe(true);
  expect(area.querySelector(".cart-bar")?.textContent).toContain("1 item");
  expect(area.querySelector(".cart-bar")?.textContent).not.toContain("Rs");
  expect(area.textContent).toContain("+1 Chicken Tikka");
  (area.querySelector(".cart-bar") as HTMLButtonElement).click();
  expect(area.querySelector(".cart-body")?.textContent).toContain("Delivery fee");
  expect(area.querySelector(".cart-body")?.textContent).toContain("Rs 1,380");
  (root.querySelector(".messages") as HTMLElement).click();
  expect(area.querySelector(".cart-body")).toBeNull();
  expect(empty.lines).toHaveLength(0);
});

it("opens centered mode without launcher or close control", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ session_id: "abc", greeting: "Welcome", quick_replies: [] }), { status: 200 })));
  const root = document.createElement("div").attachShadow({ mode: "open" });
  const widget = new Widget(root, { apiBase: "http://localhost:8000", title: "Urban", subtitle: "Hello", primaryColor: "#C2410C", position: "right", open: false, mode: "centered" });
  await vi.waitFor(() => expect(root.querySelector(".panel")?.hasAttribute("hidden")).toBe(false));
  expect(root.querySelector(".shell")?.classList.contains("centered")).toBe(true);
  expect(root.querySelector(".close")?.hasAttribute("hidden")).toBe(true);
  widget.close();
  expect(root.querySelector(".panel")?.hasAttribute("hidden")).toBe(false);
});

it("sends a greeting quick reply as a guest message", async () => {
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      const body = url.endsWith("/chat/sessions")
        ? { session_id: "abc", greeting: "Welcome", quick_replies: ["🍚 Rice"] }
        : url.endsWith("/messages")
          ? {
              reply: "Please choose a branch",
              quick_replies: [],
              stage: "browsing",
              cart: { lines: [], bill: {} },
              order: null,
              suggested_items: [],
            }
          : {
              session_id: "abc",
              branch_id: null,
              order_type: null,
              cart: { lines: [], bill: {} },
            };
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  const host = document.createElement("div");
  document.body.append(host);
  const root = host.attachShadow({ mode: "open" });
  const widget = new Widget(root, {
    apiBase: "http://localhost:8000",
    title: "Urban",
    subtitle: "Hello",
    primaryColor: "#C2410C",
    position: "right",
    open: false,
  });
  await widget.open();
  (root.querySelector(".chip") as HTMLButtonElement).click();
  await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
  const send = fetchMock.mock.calls.find(([url]) =>
    String(url).endsWith("/messages"),
  );
  expect(send).toBeDefined();
  expect(JSON.parse(String(send?.[1]?.body))).toMatchObject({
    message: "🍚 Rice",
    client_message_id: expect.any(String),
  });
  expect(root.textContent).toContain("🍚 Rice");
});

it("recovers a saved order after a connection failure without resending", async () => {
  const receipt =
    "Your order UTG-PECHS-000123 is placed. Total: PKR 2013.00. Please pay at the counter.";
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/messages") && init?.method === "POST")
        throw new TypeError("connection lost");
      const data = url.endsWith("/chat/sessions")
        ? { session_id: "abc", greeting: "Welcome", quick_replies: [] }
        : url.endsWith("/messages")
          ? [
              {
                role: "assistant",
                content: "Welcome",
                created_at: new Date().toISOString(),
              },
              {
                role: "user",
                content: "yes",
                created_at: new Date().toISOString(),
              },
              {
                role: "assistant",
                content: receipt,
                created_at: new Date().toISOString(),
              },
            ]
          : url.endsWith("/branches/1")
            ? { name: "PECHS" }
            : {
                session_id: "abc",
                stage: "ordered",
                branch_id: 1,
                order_type: "dine_in",
                cart: { lines: [], bill: {} },
              };
      return new Response(JSON.stringify(data), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  const host = document.createElement("div");
  document.body.append(host);
  const root = host.attachShadow({ mode: "open" });
  const widget = new Widget(root, {
    apiBase: "http://localhost:8000",
    title: "Urban",
    subtitle: "Hello",
    primaryColor: "#C2410C",
    position: "right",
    open: false,
  });
  await widget.open();
  await widget.send("yes");
  expect(root.querySelector(".order-card")?.textContent).toContain(
    "UTG-PECHS-000123",
  );
  expect((root.querySelector("textarea") as HTMLTextAreaElement).value).toBe(
    "",
  );
  expect(
    fetchMock.mock.calls.filter(
      ([url, init]) =>
        String(url).endsWith("/messages") && init?.method === "POST",
    ),
  ).toHaveLength(1);
});

it("asks through chat when a dish is added before choosing order details", async () => {
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/cart/items"))
        return new Response('{"code":"order_details_required"}', {
          status: 409,
        });
      const body = url.endsWith("/chat/sessions")
        ? {
            session_id: "abc",
            greeting: "Welcome",
            quick_replies: ["Find food"],
          }
        : url.endsWith("/messages")
          ? {
              reply: "Choose a branch",
              quick_replies: [],
              stage: "browsing",
              cart: { lines: [], bill: {} },
              order: null,
              suggested_items: [
                {
                  menu_code: "M1",
                  name: "Biryani",
                  price_pkr: 500,
                  image_url: null,
                  serves_persons: 1,
                  spice_level: 1,
                  is_vegetarian: false,
                  course: "main",
                },
              ],
            }
          : {
              session_id: "abc",
              branch_id: null,
              order_type: null,
              cart: { lines: [], bill: {} },
            };
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  const host = document.createElement("div");
  document.body.append(host);
  const root = host.attachShadow({ mode: "open" });
  const widget = new Widget(root, {
    apiBase: "http://localhost:8000",
    title: "Urban",
    subtitle: "Hello",
    primaryColor: "#C2410C",
    position: "right",
    open: false,
  });
  await widget.open();
  await widget.send("Find food");
  (
    root.querySelector('[aria-label="Add Biryani"]') as HTMLButtonElement
  ).click();
  await vi.waitFor(() => {
    const calls = fetchMock.mock.calls.filter(
      ([url, init]) =>
        String(url).endsWith("/messages") && init?.method === "POST",
    );
    expect(calls).toHaveLength(2);
    expect(JSON.parse(String(calls[1][1]?.body))).toMatchObject({
      message: "Add 1 Biryani",
    });
  });
});
