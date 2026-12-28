import { build } from "esbuild";
import { resolve } from "node:path";

const bundle = await build({
  entryPoints: ["tests/scenarios.mjs"], write: false, bundle: true,
  alias: { obsidian: resolve("tests/obsidian.mjs") },
  platform: "node", target: "node24", format: "esm",
});
try {
  await import("data:text/javascript;base64," + Buffer.from(bundle.outputFiles[0].contents).toString("base64"));
} catch (err) {
  console.error(err.stack.replace(/data:text[^)]+?:(\d+):(\d+)/g, "bundle:$1:$2").slice(0, 1000));
  process.exitCode = 1;
}
