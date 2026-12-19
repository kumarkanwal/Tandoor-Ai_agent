export type Row = Record<string, any>;
export type Staff = {
  id: number;
  name: string;
  email: string;
  role: "owner" | "manager" | "kitchen";
  branch_id: number | null;
  must_change_password: boolean;
  is_active?: boolean;
};
export const base = "/api/v1";
let refreshPromise: Promise<boolean> | null = null;
async function refresh() {
  if (!refreshPromise)
    refreshPromise = fetch(base + "/auth/refresh", {
      method: "POST",
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    })
      .then((r) => r.ok)
      .catch(() => false)
      .finally(() => {
        refreshPromise = null;
      });
  return refreshPromise;
}
export async function api<T = Row>(
  path: string,
  options: RequestInit = {},
  retry = true,
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("X-Requested-With", "XMLHttpRequest");
  if (options.body && !(options.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const r = await fetch(base + path, {
    ...options,
    headers,
    credentials: "same-origin",
  });
  if (
    r.status === 401 &&
    retry &&
    (!path.startsWith("/auth/") || path === "/auth/me") &&
    (await refresh())
  )
    return api<T>(path, options, false);
  if (!r.ok) {
    const data = await r.json().catch(() => ({ detail: r.statusText }));
    if (r.status === 401 && !path.startsWith("/auth/"))
      window.dispatchEvent(new Event("staff-expired"));
    throw new Error(
      typeof data.detail === "string" ? data.detail : "Request failed",
    );
  }
  if (r.status === 204) return undefined as T;
  return r.json();
}
export const send = <T = Row>(path: string, method: string, data?: unknown) =>
  api<T>(path, {
    method,
    body: data === undefined ? undefined : JSON.stringify(data),
  });
export const panel = (path: string) => "/admin/panel" + path;
export const money = (n: unknown) =>
  "Rs " +
  Number(n ?? 0).toLocaleString("en-PK", {
    maximumFractionDigits: 2,
    minimumFractionDigits: 0,
  });
export const dateTime = (v: string | null) =>
  v
    ? new Date(v).toLocaleString("en-GB", {
        timeZone: "Asia/Karachi",
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
export const day = (offset = 0) => {
  const d = new Date(Date.now() + offset * 86400000);
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(d);
  const part = (k: string) => parts.find((p) => p.type === k)!.value;
  return part("year") + "-" + part("month") + "-" + part("day");
};
export const label = (s: string) =>
  s.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const moves: Record<string, string[]> = {
  placed: ["accepted", "cancelled"],
  accepted: ["preparing", "cancelled"],
  preparing: ["ready"],
  ready: ["served", "picked_up", "out_for_delivery"],
  out_for_delivery: ["delivered"],
  served: ["completed"],
  picked_up: ["completed"],
  delivered: ["completed"],
};
export function nextMoves(order: Row) {
  return (moves[order.status] ?? []).filter((s) =>
    s === "served"
      ? order.order_type === "dine_in"
      : s === "picked_up"
        ? order.order_type === "takeaway"
        : s === "out_for_delivery"
          ? order.order_type === "delivery"
          : true,
  );
}
