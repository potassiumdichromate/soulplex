import { mkdirSync, readdirSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

/** When a page breaks, the server turns "index-abc.js, column 48213" back into a line of our source (backend/app/errors.py).
 *  The maps it needs go to dist/maps, which is never served, without the source text or the libraries' own large ones. */
const mapsAside = (): Plugin => ({
  name: "maps-aside",
  apply: "build",
  writeBundle({ dir }) {
    const from = join(dir!, "assets"), to = join(dir!, "maps");
    mkdirSync(to, { recursive: true });
    for (const file of readdirSync(from).filter((f) => f.endsWith(".map"))) {
      const { version, sources, mappings } = JSON.parse(readFileSync(join(from, file), "utf8"));
      if (file.endsWith(".js.map") && !file.startsWith("three-")) writeFileSync(join(to, file), JSON.stringify({ version, sources, mappings }));
      unlinkSync(join(from, file));
    }
  },
});

export default defineConfig({
  plugins: [react(), mapsAside()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { sourcemap: "hidden", assetsInlineLimit: 0, chunkSizeWarningLimit: 800, rollupOptions: { output: { manualChunks: { three: ["three"] } } } },
});
