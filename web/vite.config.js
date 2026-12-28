import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
  },
  server: {
    proxy: {
      "/auth": "http://127.0.0.1:8000",
      "/cart": "http://127.0.0.1:8000",
      "/catalog": "http://127.0.0.1:8000",
      "/groups": "http://127.0.0.1:8000",
      "/orders": "http://127.0.0.1:8000",
      "/voice": "http://127.0.0.1:8000",
    },
  },
});
