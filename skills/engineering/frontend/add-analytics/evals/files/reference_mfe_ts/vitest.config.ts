import { defineConfig } from "vitest/config";
import { idGenerator } from "@workiva/w_intl_ts";
import formatjs from "@formatjs/unplugin/vite";

export default defineConfig({
  plugins: [formatjs({ ast: true, overrideIdFn: idGenerator })],
  test: {
    globals: true,
    environment: "jsdom",
    include: ["src/**/*.spec.{ts,tsx}", "src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      reporter: ["text", "html", "lcov"],
    },
  },
});
