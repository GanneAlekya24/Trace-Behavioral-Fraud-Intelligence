import type { NextConfig } from "next";

// Every page is per-user and live, so Next's caching features (cacheComponents) are left off.
const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  devIndicators: false, // hides the round "N" badge while developing
  turbopack: {
    root: import.meta.dirname,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
