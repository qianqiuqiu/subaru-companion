import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "path";

export default defineConfig({
  plugins: [react()],
  root: "src/renderer-react",
  base: "./",
  define: {
    "__LOCAL_TTS_ENABLED__": JSON.stringify(process.env.VITE_LOCAL_TTS_ENABLED !== "false"),
  },
  build: {
    outDir: "../../dist/renderer-react",
    emptyOutDir: true,
    rollupOptions: {
      input: {
        main: resolve(__dirname, "src/renderer-react/main-window/index.html"),
        settings: resolve(__dirname, "src/renderer-react/settings-window/index.html"),
        "region-capture": resolve(__dirname, "src/renderer-react/region-capture/index.html"),
      },
    },
  },
  resolve: {
    alias: {
      "@shared": resolve(__dirname, "src/shared"),
      "@renderer": resolve(__dirname, "src/renderer-react"),
    },
  },
});
