import type { NextConfig } from "next";

// El navegador solo habla con el portal; las rutas internas se resuelven aquí.
const gateway = process.env.GATEWAY_URL ?? "http://gateway:8000";
const auth = process.env.AUTH_URL ?? "http://auth:8001";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${gateway}/:path*` },
      { source: "/auth/:path*", destination: `${auth}/:path*` },
    ];
  },
};

export default config;
