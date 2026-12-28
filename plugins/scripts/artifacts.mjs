import { createHash } from "node:crypto";
import { readFileSync, existsSync, readdirSync, realpathSync } from "node:fs";
import { resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";

export const root = fileURLToPath(new URL("../", import.meta.url));
export const dist = resolve(root, "dist");
export const vault = resolve(root, "../vault");
export const plugin = ".obsidian/plugins/my-llm-wiki-literature-tracker";
export const assets = ["main.js", "manifest.json", "styles.css"];

export function regular(base, path) {
  const target = resolve(base, path);
  if (relative(base, target).startsWith("..") || realpathSync(target) !== target)
    throw Error("Missing or redirected plugin path: " + path);
  return target;
}
export function hash(file) {
  return existsSync(file) ? createHash("sha256").update(readFileSync(file)).digest("hex") : null;
}
export function hashes() {
  const files = ["esbuild.config.mjs", "package.json", "package-lock.json", "manifest.json",
    "tsconfig.json", "styles.css", "scripts/artifacts.mjs",
    ...readdirSync(resolve(root, "src"), { recursive: true }).filter(n => n.endsWith(".ts"))
      .map(n => "src/" + n.replaceAll("\\", "/"))].sort();
  return {
    source: Object.fromEntries(files.map(name => [name, hash(regular(root, name))])),
    build: Object.fromEntries(assets.map(name => [name, hash(regular(dist, name))])),
  };
}
