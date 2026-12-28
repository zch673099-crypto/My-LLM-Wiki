import esbuild from "esbuild";
import process from "process";

import { mkdirSync, copyFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { hashes, root, dist, regular } from "./scripts/artifacts.mjs";

const prod = process.argv.includes("production");

mkdirSync(dist, { recursive: true });
regular(root, "dist");
const ctx = await esbuild.context({
  entryPoints: ["src/main.ts"],
  bundle: true,
  external: ["obsidian", "electron"],
  format: "cjs",
  target: "ES2020",
  platform: "browser",
  outfile: "dist/main.js",
  sourcemap: prod ? false : "inline",
  treeShaking: true,
  logLevel: "info",
});

if (prod) {
  await ctx.rebuild();
  await ctx.dispose();
  for (const file of ["manifest.json", "styles.css"]) {
    copyFileSync(regular(root, file), resolve(dist, file));
  }
  writeFileSync(resolve(dist, "checksums.json"), JSON.stringify(hashes(), null, 2) + "\n");
} else {
  await ctx.watch();
  console.log("Watching for changes...");
}
