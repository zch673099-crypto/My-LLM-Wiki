// Only the synthetic fixture is bundled. No browser launch or real vault reads here.
import { build } from "esbuild";
import { existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const dir = process.argv[2] || "../.claude/tmp/preview";
if (!dir) throw Error("Pass an approved, project-local .claude/tmp subdirectory.");
const base = resolve("../.claude/tmp");
if (!existsSync(base)) mkdirSync(base, {recursive:true});
const out = resolve(dir);
if (!out.startsWith(base + (process.platform === "win32" ? "\\" : "/")) || realpathSync(base) !== base)
  throw Error("Invalid preview path");
if (!existsSync(out)) mkdirSync(out);
if (realpathSync(out) !== out) throw Error("Redirected preview folder");
const bundle = await build({
  entryPoints: ["tests/browser.mjs"], bundle: true, write: false, platform: "browser",
  alias: { obsidian: resolve("tests/obsidian.mjs") },
});
writeFileSync(resolve(out, "fixture.js"), bundle.outputFiles[0].contents);
const css = readFileSync("styles.css", "utf8");
const shell = '<!doctype html><html lang="zh"><meta charset="utf-8"><title>Workspace test</title><style>' +
  ':root{--background-primary:#fdfdfb;--background-secondary:#f3f5f4;--text-normal:#222c31;--text-muted:#617077;' +
  '--text-accent:#106954;--interactive-accent:#207961;--background-modifier-border:#d5dcda;' +
  '--background-modifier-hover:#e6edeb;--font-small:13px}body{font:14px system-ui;margin:0;background:#d5dcda}' +
  'main{display:grid;grid-template-columns:minmax(0,1fr) 305px;gap:1px;height:100vh}section{min-width:0}' +
  'button,input,select{font:inherit;border-radius:5px;border:1px solid #d5dcda;padding:6px;background:white}' +
  'button.mod-cta{background:#207961;color:white;border:0}output{position:fixed;bottom:0;left:4px;background:white;color:#195541;font:13px monospace;padding:4px 8px}' + css +
  '</style><body><main><section id="center"></section><section id="right"></section></main>' +
  '<output>WAIT</output><script src="fixture.js"></script></body></html>';
writeFileSync(resolve(out, "index.html"), shell);
console.log("Synthetic local preview built.");
