import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  output: "standalone",
  typedRoutes: false,

  async rewrites() {
    const backend = process.env.BACKEND_URL;

    return backend
      ? [
          {
            source: "/api/:path*",
            destination: `${backend}/api/:path*`,
          },
        ]
      : [];
  },
};

export default nextConfig;