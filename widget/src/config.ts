export interface WidgetConfig {
  apiBase: string;
  title: string;
  subtitle: string;
  primaryColor: string;
  position: "left" | "right";
  open: boolean;
  mode?: "floating" | "centered";
  width?: string;
  height?: string;
}

export function readConfig(script: HTMLScriptElement | null): WidgetConfig {
  const data = script?.dataset;
  const color = data?.primaryColor ?? "#C2410C";
  return {
    apiBase: (data?.apiBase === "auto" ? window.location.origin : data?.apiBase || "http://localhost:8000").replace(/\/+$/, ""),
    title: data?.title || "Urban Tandoor & Grill",
    subtitle: data?.subtitle || "Usually replies instantly",
    primaryColor: /^#[\da-f]{6}$/i.test(color) ? color : "#C2410C",
    position: data?.position === "left" ? "left" : "right",
    open: data?.mode === "centered" || data?.open === "true",
    mode: data?.mode === "centered" ? "centered" : "floating",
    width: data?.width && /^\d+(px|vh|vw|%)$/.test(data.width) ? data.width : undefined,
    height: data?.height && /^\d+(px|vh|vw|%)$/.test(data.height) ? data.height : undefined,
  };
}

export function brandTextColor(hex: string): "#111111" | "#ffffff" {
  const parts = [1, 3, 5].map(
    (index) => parseInt(hex.slice(index, index + 2), 16) / 255,
  );
  const linear = parts.map((value) =>
    value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4,
  );
  const luminance =
    0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
  return luminance > 0.179 ? "#111111" : "#ffffff";
}
