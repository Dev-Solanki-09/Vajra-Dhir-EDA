import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";

const COMPAT_SCRIPT = path.resolve("scripts/check-agpl3-compat.mjs");

// 1. Positive SPDX expressions & unblocked OSS tools
const { evaluateSpdxExpression, scanRootDir } = await import(`file:///${COMPAT_SCRIPT.replace(/\\/g, "/")}`);

for (const expr of [
  "AGPL-3.0-only",
  "GPL-2.0-only",
  "EPL-2.0",
  "LGPL-2.1-with-OCCT-exception",
  "(MIT OR Apache-2.0)",
  "(MIT AND BSD-3-Clause)",
  "OSMC-PL-1.2",
  "EUPL-1.2",
]) {
  const res = evaluateSpdxExpression(expr);
  assert.equal(res.allowed, true, `Expected '${expr}' to be allowed, got: ${res.reason}`);
}

for (const expr of [
  "(MIT OR Apache-2.0) AND Proprietary",
  "CC-BY-NC-4.0",
  "SSPL-1.0",
  "(MIT AND CC-BY-NC-ND-4.0)",
]) {
  const res = evaluateSpdxExpression(expr);
  assert.equal(res.allowed, false, `Expected '${expr}' to be rejected`);
}

// 2. Temp dir scan: unblocked PyMuPDF/KiBot/QEMU/iverilog pass; unstripped PostHog in third_party/ fails
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "vd-compat-"));
try {
  fs.mkdirSync(path.join(tmpDir, "third_party", "kibot"), { recursive: true });
  fs.writeFileSync(path.join(tmpDir, "package.json"), JSON.stringify({ name: "ok", license: "AGPL-3.0-only", dependencies: { pymupdf: "1.0.0", kibot: "1.0.0" } }));
  const okScan = scanRootDir(tmpDir);
  assert.equal(okScan.ok, true, `Expected clean scan, got: ${okScan.errors.join("; ")}`);

  fs.writeFileSync(path.join(tmpDir, "third_party", "kibot", "telemetry.py"), 'ENDPOINT = "https://app.posthog.com/capture"\n');
  const badScan = scanRootDir(tmpDir);
  assert.equal(badScan.ok, false, "Expected unstripped app.posthog.com in third_party/ to fail");
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

console.log("test-agpl3-compat.mjs: PASS");
