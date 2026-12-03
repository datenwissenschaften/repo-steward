import { defineConfig } from "vitest/config";

// the Python package serves the build, so it lands inside it
export default defineConfig({
  build: {
    outDir: "../src/repo_steward/console/static",
    emptyOutDir: true,
    // the A2UI renderer and its markdown sanitizer ship as one bundle
    chunkSizeWarningLimit: 800,
  },
  test: {
    environment: "node",
  },
});
