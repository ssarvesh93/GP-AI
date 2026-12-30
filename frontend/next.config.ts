import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // The browser talks only to this origin, so the sign-in cookie stays first-party.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Permissions-Policy", value: "camera=(self), microphone=(self), geolocation=()" },
        ],
      },
    ];
  },
  // Other devices on your network, for example DEV_ORIGINS=192.168.1.20
  allowedDevOrigins: process.env.DEV_ORIGINS?.split(",").filter(Boolean),
  experimental: { agentUpgrade: false, proxyTimeout: 180_000, proxyClientMaxBodySize: "64mb" }, // AI answers can take longer than the 30-second default
  poweredByHeader: false,
  agentRules: false,
  devIndicators: false, // it covers the navigation on phones
};

export default config;
