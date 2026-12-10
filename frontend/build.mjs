// Bundles src/ into dist/ (served by server.py). Run: npm install && npm run build
import * as esbuild from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.join(here, "dist");
const watch = process.argv.includes("--watch");
fs.rmSync(dist, { recursive: true, force: true });

const options = {
  entryPoints: [path.join(here, "src/main.jsx")],
  bundle: true,
  splitting: true,          // mermaid is loaded only when a diagram appears
  format: "esm",
  outdir: path.join(dist, "assets"),
  entryNames: "[name]-[hash]",
  chunkNames: "chunk-[hash]",
  assetNames: "[name]-[hash]",
  jsx: "automatic",
  minify: !watch,
  sourcemap: false,
  target: ["es2020"],
  loader: { ".woff": "file", ".woff2": "file", ".ttf": "file", ".svg": "file", ".png": "file" },
  define: { "process.env.NODE_ENV": JSON.stringify(watch ? "development" : "production") },
  // lets the build run where packages live in a shared folder (NODE_PATH)
  nodePaths: (process.env.NODE_PATH || "").split(path.delimiter).filter(Boolean),
  metafile: true,
  logLevel: "info",
};

function writeIndex(metafile) {
  const outs = Object.entries(metafile.outputs);
  const entry = outs.find(([, o]) => o.entryPoint && o.entryPoint.endsWith("main.jsx"));
  const js = path.basename(entry[0]);
  const css = entry[1].cssBundle ? path.basename(entry[1].cssBundle) : null;
  const html = fs.readFileSync(path.join(here, "index.html"), "utf8")
    .replace("<!--CSS-->", css ? `<link rel="stylesheet" href="/assets/${css}">` : "")
    .replace("<!--JS-->", `<script type="module" src="/assets/${js}"></script>`);
  fs.writeFileSync(path.join(dist, "index.html"), html);
  // static files served as-is: PWA manifest, service worker, icons
  const pub = path.join(here, "public");
  if (fs.existsSync(pub)) fs.cpSync(pub, dist, { recursive: true });
}

if (watch) {
  const ctx = await esbuild.context({ ...options, plugins: [{ name: "index", setup(b) { b.onEnd(r => r.metafile && writeIndex(r.metafile)); } }] });
  await ctx.watch();
} else {
  const result = await esbuild.build(options);
  writeIndex(result.metafile);
}
