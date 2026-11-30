import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In der Produktion serviert das FastAPI-Backend ../dist. Im Dev-Modus
// proxen wir /api auf das Backend (Standard-Port 8780).
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../dist",
    emptyOutDir: true,
  },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8780",
    },
  },
});