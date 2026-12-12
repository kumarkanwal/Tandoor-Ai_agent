import css from "./styles.css?inline";
import { brandTextColor, readConfig } from "./config";
import { Widget } from "./ui/widget";

declare global {
  interface Window {
    UrbanTandoorChat?: {
      open(): void;
      close(): void;
      toggle(): void;
      reset(): void;
    };
  }
}

const script =
  document.currentScript instanceof HTMLScriptElement
    ? document.currentScript
    : document.querySelector<HTMLScriptElement>(
        'script[src*="urban-tandoor-widget"]',
      );
const config = readConfig(script);
const host = document.createElement("div");
host.id = "urban-tandoor-chat";
const root = host.attachShadow({ mode: "open" });
const style = document.createElement("style");
style.textContent = css;
root.append(style);
host.style.setProperty("--brand", config.primaryColor);
host.style.setProperty("--brand-text", brandTextColor(config.primaryColor));
if (config.width) host.style.setProperty("--widget-width", config.width);
if (config.height) host.style.setProperty("--widget-height", config.height);
document.body.append(host);
const widget = new Widget(root, config);
window.UrbanTandoorChat = {
  open: () => {
    void widget.open();
  },
  close: () => widget.close(),
  toggle: () => {
    void widget.toggle();
  },
  reset: () => {
    void widget.reset();
  },
};
