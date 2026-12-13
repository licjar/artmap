import esbuild from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const prod = process.argv[2] === "production";
const outDir = path.resolve(__dirname, "../dist/artmap");

fs.mkdirSync(outDir, { recursive: true });

function bundleStyles() {
  const leafletCssPath = path.resolve(__dirname, "node_modules/leaflet/dist/leaflet.css");
  const pluginCssPath = path.resolve(__dirname, "styles/plugin.css");

  let leafletCss = fs.readFileSync(leafletCssPath, "utf8");
  // Remove relative PNG url() references in stock Leaflet CSS so Obsidian WebView never logs 404s
  leafletCss = leafletCss.replace(/background-image:\s*url\([^)]+\);?/g, "");

  const pluginCss = fs.readFileSync(pluginCssPath, "utf8");
  fs.writeFileSync(
    path.join(outDir, "styles.css"),
    `/* Bundled Leaflet + ArtMap styles */\n${leafletCss}\n\n${pluginCss}\n`,
    "utf8"
  );
  fs.copyFileSync(
    path.resolve(__dirname, "manifest.json"),
    path.join(outDir, "manifest.json")
  );
}

const context = await esbuild.context({
  entryPoints: [path.resolve(__dirname, "src/main.ts")],
  bundle: true,
  external: ["obsidian", "electron"],
  format: "cjs",
  target: "es2020",
  logLevel: "info",
  sourcemap: prod ? false : "inline",
  treeShaking: true,
  minify: prod,
  outfile: path.join(outDir, "main.js"),
});

if (prod) {
  await context.rebuild();
  bundleStyles();
  await context.dispose();
} else {
  bundleStyles();
  await context.watch();
}
