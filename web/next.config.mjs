import path from "node:path";

const api = process.env.M2_API_ORIGIN || "http://127.0.0.1:8020";
const staging = process.env.NEXT_PUBLIC_M2_STAGING === "1";

export default {
  poweredByHeader: false,
  devIndicators: false,
  outputFileTracingRoot: path.resolve(import.meta.dirname, ".."),
  // In staging, FastAPI serves the export and owns /api on the same origin.
  ...(staging ? { output: "export" } : {
    async rewrites() {
      return [
        { source: "/healthz", destination: `${api}/healthz` },
        { source: "/api/:path*", destination: `${api}/api/:path*` },
      ];
    },
    async headers() {
      return [{ source: "/:path*", headers: [
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "X-Content-Type-Options", value: "nosniff" },
      ] }];
    },
  }),
};
