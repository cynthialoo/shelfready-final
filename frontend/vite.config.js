import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the frontend runs on port 5173 and the backend on port 8000.
// Requests starting with /api are forwarded to the backend, with the /api prefix removed.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
