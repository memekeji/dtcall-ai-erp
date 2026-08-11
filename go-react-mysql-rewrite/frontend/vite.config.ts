import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom"],
          icons: ["lucide-react"]
        }
      }
    }
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts"
  },
  server: {
    port: Number(process.env.FRONTEND_PORT ?? 5173),
    proxy: {
      "/api": "http://127.0.0.1:8080",
      "/user": "http://127.0.0.1:8080",
      "/system": "http://127.0.0.1:8080",
      "/position": "http://127.0.0.1:8080",
      "/personal": "http://127.0.0.1:8080",
      "/logout": "http://127.0.0.1:8080"
    }
  }
});

