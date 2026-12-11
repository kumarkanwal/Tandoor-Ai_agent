import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError, imageUrl } from "../src/api";
import { brandTextColor, readConfig } from "../src/config";
import { renderText } from "../src/render";
import { SessionManager } from "../src/session";

describe("configuration", () => {
  it("uses safe defaults and reads script attributes", () => {
    const script = document.createElement("script");
    script.dataset.position = "left";
    script.dataset.open = "true";
    script.dataset.primaryColor = "red;position:fixed";
    expect(readConfig(script)).toMatchObject({
      position: "left",
      open: true,
      primaryColor: "#C2410C",
    });
    expect(brandTextColor("#ffffff")).toBe("#111111");
    expect(brandTextColor("#000000")).toBe("#ffffff");
    expect(
      imageUrl("https://example.com", "https://evil.example/image.jpg"),
    ).toBeNull();
    expect(imageUrl("https://example.com", "/static/menu/a.webp")).toBe(
      "https://example.com/static/menu/a.webp",
    );
  });
});

describe("safe rendering", () => {
  it("renders markup payloads as text and only creates safe formatting nodes", () => {
    const parent = document.createElement("div");
    parent.append(
      renderText(
        "<script>alert(1)</script>\n- **Hello**\n<img src=x onerror=alert(1)>",
      ),
    );
    expect(parent.querySelector("script, img")).toBeNull();
    expect(parent.textContent).toContain("<script>alert(1)</script>");
    expect(parent.querySelector("strong")?.textContent).toBe("Hello");
    expect(parent.querySelector("li")).not.toBeNull();
  });
});

describe("API client", () => {
  it("maps rate limits and network failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("{}", { status: 429 })),
    );
    await expect(
      new ApiClient("http://localhost").create(),
    ).rejects.toMatchObject({ kind: "rate" });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    await expect(
      new ApiClient("http://localhost").create(),
    ).rejects.toMatchObject({ kind: "network" });
    vi.unstubAllGlobals();
  });
  it("maps missing order details", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response('{"code":"order_details_required"}', { status: 409 }),
        ),
    );
    await expect(
      new ApiClient("http://localhost").add("id", "M1"),
    ).rejects.toMatchObject({ kind: "details" });
    vi.unstubAllGlobals();
  });
  it("maps service errors without exposing the raw body", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("private error", { status: 503 })),
    );
    await expect(
      new ApiClient("http://localhost").create(),
    ).rejects.toMatchObject({ kind: "busy" });
    vi.unstubAllGlobals();
  });
  it("times out a stalled request", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url, options: RequestInit) =>
          new Promise((_resolve, reject) => {
            options.signal?.addEventListener("abort", () =>
              reject(new Error("aborted")),
            );
          }),
      ),
    );
    const assertion = expect(
      new ApiClient("http://localhost", 20_000).create(),
    ).rejects.toMatchObject({ kind: "network" });
    await vi.advanceTimersByTimeAsync(20_000);
    await assertion;
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});

describe("session persistence", () => {
  it("clears an expired session rather than creating it eagerly", async () => {
    const storage = {
      getItem: vi.fn().mockReturnValue("old"),
      setItem: vi.fn(),
      removeItem: vi.fn(),
    } as unknown as Storage;
    const api = {
      state: vi.fn().mockRejectedValue(new ApiError("expired", 410)),
      history: vi.fn().mockResolvedValue([]),
      create: vi.fn(),
    } as unknown as ApiClient;
    const session = new SessionManager(api, storage);
    expect(await session.restore()).toBeNull();
    expect(storage.removeItem).toHaveBeenCalledWith("utg_session_id");
    expect(api.create).not.toHaveBeenCalled();
  });
  it("restores stored state and history", async () => {
    const storage = {
      getItem: vi.fn().mockReturnValue("old"),
      setItem: vi.fn(),
      removeItem: vi.fn(),
    } as unknown as Storage;
    const api = {
      state: vi.fn().mockResolvedValue({ stage: "cart" }),
      history: vi
        .fn()
        .mockResolvedValue([{ role: "assistant", content: "Hello" }]),
    } as unknown as ApiClient;
    const result = await new SessionManager(api, storage).restore();
    expect(result?.state.stage).toBe("cart");
    expect(result?.messages[0].content).toBe("Hello");
  });
});
