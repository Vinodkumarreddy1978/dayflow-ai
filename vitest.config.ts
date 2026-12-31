import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  // `tsconfig.json` sets `jsx: preserve`, because Next compiles the JSX itself.
  // esbuild reads that and falls back to the classic transform, which emits
  // `React.createElement` against a global that nothing imports. Only the tests
  // are affected: the build never goes through here.
  esbuild: { jsx: "automatic" },
  test: {
    environment: "node",
    include: ["src/**/*.test.{ts,tsx}"],
    globals: false,
  },
});
