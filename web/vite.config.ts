import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// En dev, l'API tourne sur :8000 ; le build est servi par l'API elle-même.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"] },
});
