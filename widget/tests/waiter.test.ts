import { afterEach, expect, it, vi } from "vitest";
import { Widget } from "../src/ui/widget";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  document.body.replaceChildren();
});

it("sends the done chip action and shows the checkout question", async () => {
  const requests: Record<string, unknown>[] = [];
  const cart = { lines: [], bill: { subtotal: 0, total: 0 } };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    let body: unknown;
    if (url.endsWith("/chat/sessions")) {
      body = { session_id: "abc", greeting: "Welcome",
        quick_replies: [{ label: "✅ Bas itna hi", action: "done_adding" }] };
    } else if (url.endsWith("/messages") && init?.method === "POST") {
      requests.push(JSON.parse(String(init.body)));
      body = { reply: "Order ke liye apna naam aur number bata dein.",
        quick_replies: [], cart, stage: "cart", order: null, suggested_items: [] };
    } else body = { session_id: "abc", stage: "cart", branch_id: null, order_type: "dine_in", cart };
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  const root = document.createElement("div").attachShadow({ mode: "open" });
  const widget = new Widget(root, { apiBase: "http://localhost:8000", title: "Urban",
    subtitle: "Hello", primaryColor: "#C2410C", position: "right", open: false });
  await widget.open();
  const chip = [...root.querySelectorAll<HTMLButtonElement>(".chip")]
    .find(button => button.textContent === "✅ Bas itna hi");
  expect(chip).toBeDefined();
  chip!.click();
  await vi.waitFor(() => expect(root.textContent).toContain("Order ke liye apna naam aur number bata dein."));
  expect(requests[0]).toMatchObject({ message: "✅ Bas itna hi", action: "done_adding" });
});

it("shows both side cards and sends the selected quantity action", async () => {
  const requests: Record<string, unknown>[] = [];
  const cart = { lines: [], bill: { subtotal: 0, total: 0 } };
  const dishes = ["Raita", "Salad"].map(name => ({ menu_code: "SIDE-" + name.toUpperCase(),
    name, price_pkr: 80, image_url: null, serves_persons: 1, spice_level: 0,
    is_vegetarian: true, course: "side" }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    let body: unknown;
    if (url.endsWith("/chat/sessions")) body = { session_id: "abc", greeting: "Welcome",
      quick_replies: [{ label: "Sides", action: "browse_category:sides:0" }] };
    else if (url.endsWith("/messages") && init?.method === "POST") {
      const request = JSON.parse(String(init.body));
      requests.push(request);
      body = request.action === "add_item:SIDE-RAITA"
        ? { reply: "Aap 4 log hain, Raita kitne?", quick_replies: [
            { label: "2", action: "waiter_qty:SIDE-RAITA:2" },
            { label: "Khud batata hoon", action: "waiter_custom" }], suggested_items: [], cart }
        : { reply: "Raita aur salad dono le aaun?", quick_replies: [
            { label: "✅ Dono (2 raita + 2 salad)", action: "waiter_bundle:both" }],
            suggested_items: dishes, cart };
    } else body = { session_id: "abc", stage: "cart", branch_id: null, order_type: "dine_in", cart };
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  const root = document.createElement("div").attachShadow({ mode: "open" });
  const widget = new Widget(root, { apiBase: "http://localhost:8000", title: "Urban",
    subtitle: "Hello", primaryColor: "#C2410C", position: "right", open: false });
  await widget.open();
  (root.querySelector(".chip") as HTMLButtonElement).click();
  await vi.waitFor(() => expect(root.querySelectorAll(".dish-card")).toHaveLength(2));
  (root.querySelector('[aria-label="Add Raita"]') as HTMLButtonElement).click();
  await vi.waitFor(() => expect(root.textContent).toContain("Raita kitne?"));
  ([...root.querySelectorAll<HTMLButtonElement>(".chip")].find(b => b.textContent === "2"))!.click();
  await vi.waitFor(() => expect(requests).toHaveLength(3));
  expect(requests[2]).toMatchObject({ action: "waiter_qty:SIDE-RAITA:2" });
});
