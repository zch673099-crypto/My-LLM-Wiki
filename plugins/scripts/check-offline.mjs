// Static offline check — verifies plugin source does not contain network/system calls.
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, extname } from "node:path";
import { fileURLToPath } from "node:url";

const SRC_DIR = fileURLToPath(new URL("../src", import.meta.url));

const FORBIDDEN = [
  /\bfetch\s*\(/,
  /\brequestUrl\s*\(/,
  /\bXMLHttpRequest\b/,
  /\bWebSocket\b/,
  /\bnode:http\b/,
  /\bnode:https\b/,
  /\bnode:net\b/,
  /\bnode:tls\b/,
  /\bchild_process\b/,
  /\belectron\b/,
  /["'](?:node:)?(?:fs(?:\/promises)?|net|tls|https?|dgram|vm|worker_threads)["']/,
  /\b(?:eval|Function|import|sendBeacon|openExternal)\s*\(/,
  /\brequire\s*\(\s*(?!["']obsidian["']\s*\))/,
];

let violations = 0;

function check(full) {
  const content = readFileSync(full, "utf-8");
  for (const re of FORBIDDEN) {
    if (re.test(content)) {
      console.error(`OFFLINE VIOLATION: ${full}: ${re.source}`);
      violations++;
    }
  }
}

function scan(dir) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (entry === "node_modules") continue;
      scan(full);
    } else if (extname(entry) === ".ts" || extname(entry) === ".tsx") {
      check(full);
    }
  }
}

scan(SRC_DIR);
const built = fileURLToPath(new URL("../dist/main.js", import.meta.url));
if (existsSync(built)) check(built);
else if (process.argv.includes("--built")) throw Error("Build not found");

if (violations > 0) {
  console.error(`\n${violations} offline violation(s) found.`);
  process.exit(1);
}

console.log("Offline check passed — no network/system calls detected.");
process.exit(0);
