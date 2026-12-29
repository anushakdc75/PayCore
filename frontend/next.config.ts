import type { NextConfig } from "next";

const apiTarget = process.env.PAYCORE_API_URL || "http://127.0.0.1:8000";
const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/backend/:path*", destination: `${apiTarget}/:path*` }];
  },
};
export default nextConfig;
