import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { idGenerator } from "@workiva/w_intl_ts";

export default defineConfig({
  plugins: [
    react({
      babel: {
        plugins: [["formatjs", { ast: true, overrideIdFn: idGenerator }]],
      },
    }),
  ],
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          vendor: ["react", "react-dom"],
        },
      },
    },
  },
});
