import { defineConfig } from "vite";
const local = { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8000" } };
export default defineConfig({
  server: local,
  preview: local,
  esbuild: { jsx: "automatic" },
});
