import formatjs from "@formatjs/unplugin/vite";
import { idGenerator } from "@workiva/w_intl_ts";
import { checker } from "vite-plugin-checker";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [
    checker({
      typescript: {
        buildMode: true,
      },
    }),
    formatjs({ ast: true, overrideIdFn: idGenerator }),
  ],

  test: {
    globals: true,
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      reporter: ["text", "html", "lcov"],
    },
  },
});
