import { defineConfig } from "tsdown";

export default defineConfig({
  entry: ["./src/index.ts"],
  platform: "browser",
  dts: {
    sourcemap: true,
    build: true,
  },
  unbundle: true,
  publint: true,

  // Only necessary if vitest contains necessary plugins to
  // run the build. This is most commonly formatjs
  fromVite: "vitest",
});
