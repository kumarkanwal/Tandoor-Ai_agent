import { afterEach, expect, it, vi } from "vitest";
import { Widget } from "../src/ui/widget";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  document.body.replaceChildren();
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
  expect(JSON.parse(String(send?.[1]?.body))).toEqual({ message: "🍚 Rice" });
  expect(root.textContent).toContain("🍚 Rice");
});
