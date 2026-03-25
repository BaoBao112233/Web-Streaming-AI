import type { NextConfig } from "next";
import path from "path";
import fs from "fs";

const nextConfig: NextConfig = {
  output: "export",          // static export → FastAPI serves /
  trailingSlash: true,
  webpack(config, { isServer }) {
    if (!isServer) {
      // Allow loading .wasm files
      config.resolve.fallback = { ...config.resolve.fallback, fs: false };

      // Copy @ricky0123/vad-react's bundled vad-web assets to /public
      // vad-react bundles its own copy of vad-web; always use that copy.
      const vadPkg = path.dirname(
        // eslint-disable-next-line @typescript-eslint/no-require-imports
        require.resolve("@ricky0123/vad-react/package.json")
      );
      const vadWebDist = path.join(
        vadPkg,
        "node_modules",
        "@ricky0123",
        "vad-web",
        "dist"
      );
      const publicDir = path.resolve(process.cwd(), "public");
      const assets: [string, string][] = [
        [path.join(vadWebDist, "silero_vad_legacy.onnx"), "silero_vad_legacy.onnx"],
        [path.join(vadWebDist, "silero_vad_v5.onnx"), "silero_vad_v5.onnx"],
        [path.join(vadWebDist, "vad.worklet.bundle.min.js"), "vad.worklet.bundle.min.js"],
      ];
      for (const [srcPath, dest] of assets) {
        const destPath = path.join(publicDir, dest);
        if (fs.existsSync(srcPath) && !fs.existsSync(destPath)) {
          fs.mkdirSync(publicDir, { recursive: true });
          fs.copyFileSync(srcPath, destPath);
        }
      }

      // Copy onnxruntime-web WASM binaries
      const ortPkg = path.dirname(
        // eslint-disable-next-line @typescript-eslint/no-require-imports
        require.resolve("onnxruntime-web/package.json")
      );
      const wasmFiles = fs
        .readdirSync(path.join(ortPkg, "dist"))
        .filter((f) => f.endsWith(".wasm") || f.endsWith(".mjs"));
      for (const wf of wasmFiles) {
        const srcPath = path.join(ortPkg, "dist", wf);
        const destPath = path.join(publicDir, wf);
        if (!fs.existsSync(destPath)) {
          fs.copyFileSync(srcPath, destPath);
        }
      }
    }
    return config;
  },
};

export default nextConfig;

