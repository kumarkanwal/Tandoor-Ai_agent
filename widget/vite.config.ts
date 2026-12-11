import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  build: {
    lib: {
      entry: fileURLToPath(new URL("./src/index.ts", import.meta.url)),
      name: "UrbanTandoorWidgetBundle",
      formats: ["iife"],
      fileName: () => "urban-tandoor-widget.js",
    },
  },
  test: { environment: "jsdom", restoreMocks: true },
});
