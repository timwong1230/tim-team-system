import path from "node:path";

const api = process.env.M2_API_ORIGIN || "http://127.0.0.1:8020";

export default {
  poweredByHeader: false,
  devIndicators: false,
  outputFileTracingRoot: path.resolve(import.meta.dirname, ".."),
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Referrer-Policy", value: "no-referrer" },
      { key: "X-Content-Type-Options", value: "nosniff" },
    ] }];
  },
};
