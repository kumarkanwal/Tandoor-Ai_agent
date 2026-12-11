import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "../src/api";
import { readConfig } from "../src/config";
import { renderText } from "../src/render";
import { SessionManager } from "../src/session";

describe("configuration", () => {
  it("uses safe defaults and reads script attributes", () => {
    const script = document.createElement("script");
    script.dataset.position = "left";
    script.dataset.open = "true";
    script.dataset.primaryColor = "red;position:fixed";
    expect(readConfig(script)).toMatchObject({ position: "left", open: true, primaryColor: "#C2410C" });
  });
});

describe("safe rendering", () => {
  it("renders markup payloads as text and only creates safe formatting nodes", () => {
    const parent = document.createElement("div");
    parent.append(renderText('<script>alert(1)</script>\n- **Hello**\n<img src=x onerror=alert(1)>'));
    expect(parent.querySelector("script, img")).toBeNull();
    expect(parent.textContent).toContain("<script>alert(1)</script>");
    expect(parent.querySelector("strong")?.textContent).toBe("Hello");
    expect(parent.querySelector("li")).not.toBeNull();
  });
});

describe("API client", () => {
  it("maps rate limits and network failures", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 429 })));
    await expect(new ApiClient("http://localhost").create()).rejects.toMatchObject({ kind: "rate" });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    await expect(new ApiClient("http://localhost").create()).rejects.toMatchObject({ kind: "network" });
    vi.unstubAllGlobals();
  });
  it("maps missing order details", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"code":"order_details_required"}', { status: 409 })));
    await expect(new ApiClient("http://localhost").add("id", "M1")).rejects.toMatchObject({ kind: "details" });
    vi.unstubAllGlobals();
  });
});

describe("session persistence", () => {
  it("clears an expired session rather than creating it eagerly", async () => {
    const storage = { getItem: vi.fn().mockReturnValue("old"), setItem: vi.fn(), removeItem: vi.fn() } as unknown as Storage;
    const api = { state: vi.fn().mockRejectedValue(new ApiError("expired", 410)), history: vi.fn().mockResolvedValue([]), create: vi.fn() } as unknown as ApiClient;
    const session = new SessionManager(api, storage);
    expect(await session.restore()).toBeNull();
    expect(storage.removeItem).toHaveBeenCalledWith("utg_session_id");
    expect(api.create).not.toHaveBeenCalled();
  });
});
