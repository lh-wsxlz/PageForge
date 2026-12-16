import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      "@contracts": fileURLToPath(new URL("../contracts", import.meta.url)),
    },
  },
  server: {
    watch: {
      ignored: [
        "**/.code-sandbox/**",
        "**/.export-build-*/**",
      ],
    },
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
    fs: {
      allow: [fileURLToPath(new URL("..", import.meta.url))],
    },
  },
});

