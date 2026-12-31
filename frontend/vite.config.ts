import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  // Use the same TURNCOAT_PORT setting as the backend.
  const backendPort = loadEnv(mode, ".", "TURNCOAT_").TURNCOAT_PORT ?? "5000";

  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      // The browser sees one address, so the backend needs no CORS rules.
      proxy: {
        "/api": {
          target: `http://127.0.0.1:${backendPort}`,
          // Send the backend's own address as Host, because it rejects others.
          changeOrigin: true,
        },
      },
    },
  };
});
