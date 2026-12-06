import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const backend = env.VITE_ECHOLOOP_BACKEND || "http://127.0.0.1:8765";
  return {
    base: "/static/modern/",
    cacheDir: process.env.ECHOLOOP_VITE_CACHE_DIR || undefined,
    plugins: [react(), tailwindcss()],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    server: {
      host: "127.0.0.1",
      proxy: {
        "/api": {
          target: backend, changeOrigin: true,
          configure(proxy) {
            // Preserve Python's origin checks. Only rewrite a same-origin
            // request from the loopback Vite development server.
            proxy.on("proxyReq", (proxyReq, req) => {
              const host = req.headers.host;
              const origin = req.headers.origin;
              if (host && /^(127\.0\.0\.1|localhost)(:\d+)?$/.test(host) && origin === `http://${host}`) {
                proxyReq.setHeader("Origin", new URL(backend).origin);
              }
            });
          },
        },
      },
    },
    build: { outDir: "../src/echoloop/static/modern", emptyOutDir: true },
  };
});
