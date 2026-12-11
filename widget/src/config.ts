export interface WidgetConfig {
  apiBase: string;
  title: string;
  subtitle: string;
  primaryColor: string;
  position: "left" | "right";
  open: boolean;
}

export function readConfig(script: HTMLScriptElement | null): WidgetConfig {
  const data = script?.dataset;
  const color = data?.primaryColor ?? "#C2410C";
  return {
    apiBase: (data?.apiBase || "http://localhost:8000").replace(/\/+$/, ""),
    title: data?.title || "Urban Tandoor & Grill",
    subtitle: data?.subtitle || "Usually replies instantly",
    primaryColor: /^#[\da-f]{6}$/i.test(color) ? color : "#C2410C",
    position: data?.position === "left" ? "left" : "right",
    open: data?.open === "true",
  };
}
