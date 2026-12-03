import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The reference app lives under `old one version/` as read-only inspiration.
// It ships its own dependencies and test runner, so it must not be collected
// by the studio's Vitest project.
export default defineConfig({
  plugins: [react()],
  test: {
    exclude: ["**/node_modules/**", "**/dist/**", "**/old one version/**"],
  },
});
