import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    rollupOptions: {
      output: {
        assetFileNames: asset => asset.names.some(name => name.endsWith(".svg"))
          ? "assets/flags/[name]-[hash][extname]"
          : "assets/[name]-[hash][extname]",
      },
    },
    chunkSizeWarningLimit: 1100,
  },
});
