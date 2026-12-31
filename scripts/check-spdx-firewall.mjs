import path from "node:path";
import { scanRootDir } from "./check-agpl3-compat.mjs";

let scanRoot = ".";
const rootFlagIdx = process.argv.indexOf("--root");
if (rootFlagIdx !== -1 && process.argv[rootFlagIdx + 1]) {
  scanRoot = path.resolve(process.argv[rootFlagIdx + 1]);
}

console.log("=== Checking Security-First GPL-3.0-or-later Compatibility & Telemetry Gate ===");
const res = scanRootDir(scanRoot);
if (!res.ok) {
  for (const err of res.errors) {
    console.error(`VIOLATION: ${err}`);
  }
  process.exit(1);
}
console.log("PASS: Zero compatibility, telemetry, or artifact violations detected.");
