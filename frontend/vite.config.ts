import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import pkg from "./package.json" with { type: "json" };

// The production security headers (nginx, security-headers.conf), read from that one file, so the
// preview the end-to-end tests run against has the same Content-Security-Policy: a violation shows
// up in the tests, not first in production (0.9.3).
const securityHeaders = Object.fromEntries(
  [...readFileSync(new URL("./security-headers.conf", import.meta.url), "utf8").matchAll(/^add_header\s+(\S+)\s+"?(.+?)"?\s+always;$/gm)]
    .map((m) => [m[1], m[2]]),
);

// In development the API runs on 127.0.0.1:8000; in production nginx proxies /api.
export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  preview: { proxy: { "/api": "http://127.0.0.1:8000" }, headers: securityHeaders },
});
