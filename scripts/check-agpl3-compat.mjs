import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ALLOWED_LICENSE_PREFIXES = [
  "MIT",
  "Apache-2.0",
  "BSD-",
  "ISC",
  "Unlicense",
  "CC0-1.0",
  "BSL-1.0",
  "EPL-2.0",
  "EUPL-1.2",
  "LGPL-",
  "GPL-2.0",
  "GPL-3.0",
  "AGPL-3.0",
  "OSMC-PL-1.2",
  "MPL-2.0",
  "PSF-2.0",
  "Zlib",
  "CC-BY-4.0",
  "CC-BY-SA-",
];

const BLOCKED_LICENSES = new Set([
  "Proprietary",
  "PROPRIETARY",
  "SSPL-1.0",
  "BUSL-1.1",
]);

function isAllowedAtom(rawAtom) {
  const atom = String(rawAtom || "").trim();
  if (!atom) return { allowed: false, reason: "Empty license atom" };
  if (BLOCKED_LICENSES.has(atom) || atom.toUpperCase().includes("CC-BY-NC")) {
    return { allowed: false, reason: `Blocked license '${atom}'` };
  }
  const base = atom.split(/\s+WITH\s+/i)[0].trim();
  const ok = ALLOWED_LICENSE_PREFIXES.some((prefix) => base === prefix || base.startsWith(prefix));
  return ok
    ? { allowed: true, reason: "OK" }
    : { allowed: false, reason: `Unrecognized or disallowed license '${atom}'` };
}

function tokenizeSpdx(expr) {
  const tokens = [];
  const re = /\(|\)|\bAND\b|\bOR\b|\bWITH\b|[^\s()]+/gi;
  let m;
  while ((m = re.exec(expr)) !== null) {
    tokens.push(m[0]);
  }
  return tokens;
}

export function evaluateSpdxExpression(expr) {
  const tokens = tokenizeSpdx(String(expr || "").trim());
  if (tokens.length === 0) {
    return { allowed: false, reason: "Empty SPDX expression" };
  }
  let pos = 0;

  function peek() {
    return tokens[pos];
  }
  function consume() {
    return tokens[pos++];
  }

  function parseOr() {
    let left = parseAnd();
    while (peek() && peek().toUpperCase() === "OR") {
      consume();
      const right = parseAnd();
      left = left.allowed
        ? left
        : right.allowed
          ? right
          : { allowed: false, reason: `${left.reason}; ${right.reason}` };
    }
    return left;
  }

  function parseAnd() {
    let left = parsePrimary();
    while (peek() && peek().toUpperCase() === "AND") {
      consume();
      const right = parsePrimary();
      left = left.allowed && right.allowed
        ? { allowed: true, reason: "OK" }
        : { allowed: false, reason: !left.allowed ? left.reason : right.reason };
    }
    return left;
  }

  function parsePrimary() {
    const tok = peek();
    if (!tok) return { allowed: false, reason: "Unexpected end of SPDX expression" };
    if (tok === "(") {
      consume();
      const inner = parseOr();
      if (peek() === ")") consume();
      return inner;
    }
    let atom = consume();
    if (peek() && peek().toUpperCase() === "WITH") {
      consume();
      const exc = consume() || "";
      atom = `${atom} WITH ${exc}`;
    }
    return isAllowedAtom(atom);
  }

  const result = parseOr();
  if (pos < tokens.length) {
    return { allowed: false, reason: `Trailing token '${tokens[pos]}'` };
  }
  return result;
}

const SKIP_WALK_DIRS = new Set([
  "node_modules",
  ".git",
  "target",
  ".venv",
  ".vd-dev",
  ".vd-cache",
  ".vd-runtime",
  ".vd-history",
  ".harvest",
  ".archive",
  "ring1-refs",
  "sources",
]);

function walkFiles(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (SKIP_WALK_DIRS.has(entry.name)) {
      continue;
    }
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkFiles(full, out);
    } else if (entry.isFile()) {
      out.push(full);
    }
  }
  return out;
}

export function scanRootDir(scanRoot = ".") {
  const root = path.resolve(scanRoot);
  const errors = [];

  // 1. Check package.json manifests (root, apps/*, packages/*)
  const pkgPaths = [];
  if (fs.existsSync(path.join(root, "package.json"))) pkgPaths.push(path.join(root, "package.json"));
  for (const ws of ["apps", "packages"]) {
    const wsDir = path.join(root, ws);
    if (!fs.existsSync(wsDir)) continue;
    for (const d of fs.readdirSync(wsDir)) {
      const p = path.join(wsDir, d, "package.json");
      if (fs.existsSync(p)) pkgPaths.push(p);
    }
  }

  for (const pkgPath of pkgPaths) {
    const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf8"));
    if (pkg.license) {
      const res = evaluateSpdxExpression(pkg.license);
      if (!res.allowed) {
        errors.push(`SPDX violation in ${path.relative(root, pkgPath)}: ${res.reason}`);
      }
    }
    const deps = { ...pkg.dependencies, ...pkg.devDependencies };
    for (const dep of Object.keys(deps)) {
      if (dep.toLowerCase().includes("pcbworld-weights")) {
        errors.push(`Forbidden proprietary weights package '${dep}' in ${path.relative(root, pkgPath)}`);
      }
    }
  }

  // 2. Check third_party/ for unstripped telemetry endpoints (PostHog / Sentry)
  const thirdPartyDir = path.join(root, "third_party");
  if (fs.existsSync(thirdPartyDir)) {
    for (const file of walkFiles(thirdPartyDir)) {
      const rel = path.relative(root, file).replace(/\\/g, "/");
      if (rel === "third_party/MANIFEST.lock.json") continue;
      if (/\.(py|js|mjs|ts|tsx|rs|toml|json|yaml|yml)$/i.test(file)) {
        const txt = fs.readFileSync(file, "utf8");
        if (txt.includes("app.posthog.com") || txt.includes("sentry.io")) {
          errors.push(`Unstripped telemetry endpoint in ${rel}`);
        }
      }
    }
  }

  // 3. Check for committed .pdf files outside docs/public-examples/
  for (const file of walkFiles(root)) {
    if (file.toLowerCase().endsWith(".pdf")) {
      const rel = path.relative(root, file).replace(/\\/g, "/");
      if (!rel.startsWith("docs/public-examples/") && !rel.startsWith(".archive/")) {
        errors.push(`PDF artifact outside docs/public-examples/: ${rel}`);
      }
    }
  }

  return { ok: errors.length === 0, errors };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  let scanRoot = ".";
  const idx = process.argv.indexOf("--root");
  if (idx !== -1 && process.argv[idx + 1]) scanRoot = process.argv[idx + 1];
  const res = scanRootDir(scanRoot);
  if (!res.ok) {
    for (const err of res.errors) console.error(`VIOLATION: ${err}`);
    process.exit(1);
  }
  console.log("PASS: GPL-3.0-or-later compatibility, telemetry, and artifact hygiene verified.");
}
