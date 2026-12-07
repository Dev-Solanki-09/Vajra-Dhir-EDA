#!/usr/bin/env node
/**
 * Release Sync Verifier: enforces single-source VERSION consistency across
 * VERSION, package.json (root + packages + apps), pyproject.toml (root + packages),
 * Cargo.toml (root + tauri-shell), capabilities.json, tauri.conf.json,
 * registry/ecosystem.lock.json, README.md, and docs/*.md headers.
 */
import fs from 'node:fs';
import path from 'node:path';

const DEFAULT_ROOT = path.resolve(
  path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')),
  '..',
);

function parseRootArg(argv) {
  const idx = argv.indexOf('--root');
  if (idx !== -1 && argv[idx + 1]) {
    return path.resolve(argv[idx + 1]);
  }
  return DEFAULT_ROOT;
}

export function verifyReleaseSync(rootDir = DEFAULT_ROOT) {
  const versionPath = path.join(rootDir, 'VERSION');
  if (!fs.existsSync(versionPath)) {
    throw new Error(`Missing single-source VERSION file at ${versionPath}`);
  }
  const version = fs.readFileSync(versionPath, 'utf8').trim();
  if (!/^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?$/.test(version)) {
    throw new Error(`Invalid VERSION value: "${version}"`);
  }

  const readJson = (rel) => JSON.parse(fs.readFileSync(path.join(rootDir, rel), 'utf8'));
  const readText = (rel) => fs.readFileSync(path.join(rootDir, rel), 'utf8');

  const errs = [];

  const rootPkg = readJson('package.json');
  if (rootPkg.version !== version) errs.push(`package.json version (${rootPkg.version}) != VERSION (${version})`);

  for (const parent of ['packages', 'apps']) {
    const base = path.join(rootDir, parent);
    if (!fs.existsSync(base)) continue;
    for (const ent of fs.readdirSync(base, { withFileTypes: true })) {
      if (!ent.isDirectory()) continue;
      const pkgFile = path.join(base, ent.name, 'package.json');
      if (fs.existsSync(pkgFile)) {
        const pkg = JSON.parse(fs.readFileSync(pkgFile, 'utf8'));
        if (pkg.version !== version) {
          errs.push(`${parent}/${ent.name}/package.json version (${pkg.version}) != ${version}`);
        }
      }
      const pyFile = path.join(base, ent.name, 'pyproject.toml');
      if (fs.existsSync(pyFile)) {
        const pyTxt = fs.readFileSync(pyFile, 'utf8');
        const m = pyTxt.match(/^version\s*=\s*"([^"]+)"/m);
        const expectedPyVer = ent.name === 'narad-core' ? '0.0.1' : version;
        if (!m || m[1] !== expectedPyVer) {
          errs.push(`${parent}/${ent.name}/pyproject.toml version (${m ? m[1] : 'missing'}) != ${expectedPyVer}`);
        }
      }
    }
  }

  const rootPy = readText('pyproject.toml');
  const rootPyMatch = rootPy.match(/^version\s*=\s*"([^"]+)"/m);
  if (!rootPyMatch || rootPyMatch[1] !== version) {
    errs.push(`pyproject.toml version (${rootPyMatch ? rootPyMatch[1] : 'missing'}) != ${version}`);
  }

  const cap = readJson('capabilities.json');
  if (cap.app_version !== version) errs.push(`capabilities.json app_version (${cap.app_version}) != ${version}`);

  const tauriConf = readJson('apps/tauri-shell/src-tauri/tauri.conf.json');
  if (tauriConf.version !== version) errs.push(`tauri.conf.json version (${tauriConf.version}) != ${version}`);

  const ecoLock = readJson('registry/ecosystem.lock.json');
  if (ecoLock.app_version_floor !== version) errs.push(`ecosystem.lock.json app_version_floor (${ecoLock.app_version_floor}) != ${version}`);

  const cargoToml = readText('Cargo.toml');
  if (!cargoToml.includes(`version = "${version}"`)) errs.push(`Cargo.toml workspace version missing ${version}`);

  const tauriCargo = readText('apps/tauri-shell/src-tauri/Cargo.toml');
  const tauriCargoMatch = tauriCargo.match(/^version\s*=\s*"([^"]+)"/m);
  if (!tauriCargoMatch || tauriCargoMatch[1] !== version) {
    errs.push(`apps/tauri-shell/src-tauri/Cargo.toml version (${tauriCargoMatch ? tauriCargoMatch[1] : 'missing'}) != ${version}`);
  }

  const readme = readText('README.md');
  if (!readme.includes(`v${version}`)) {
    errs.push(`README.md missing v${version}`);
  }
  const staleBadges = readme.match(/v0\.0\.[0-9]+/g) || [];
  for (const found of staleBadges) {
    if (found !== `v${version}`) {
      errs.push(`README.md contains stale version reference ${found} (expected v${version})`);
    }
  }

  const versionedDocs = [
    'docs/ARCHITECTURE.md',
    'docs/CLAIMS_REGISTER.md',
    'docs/THREAT_MODEL.md',
    'docs/VERIFICATION.md',
    'docs/RELEASE_NOTES.md',
  ];
  for (const relDoc of versionedDocs) {
    const docPath = path.join(rootDir, relDoc);
    if (!fs.existsSync(docPath)) continue;
    const firstLines = fs.readFileSync(docPath, 'utf8').split(/\r?\n/).slice(0, 5).join('\n');
    if (!firstLines.includes(version)) {
      errs.push(`${relDoc} header missing version ${version}`);
    }
  }

  if (fs.existsSync(path.join(rootDir, 'Vajra-Dhir-EDA.vbs'))) {
    errs.push('Retired Vajra-Dhir-EDA.vbs must not exist');
  }
  if (!Array.isArray(ecoLock.packages) || ecoLock.packages.length < 13) {
    errs.push('ecosystem.lock.json incomplete');
  }

  return { ok: errs.length === 0, version, companionCount: ecoLock.packages?.length || 0, errs };
}

const isCli = import.meta.url === `file://${process.argv[1]}` ||
  path.resolve(process.argv[1] || '') === path.resolve(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'));

if (isCli) {
  const rootDir = parseRootArg(process.argv.slice(2));
  const res = verifyReleaseSync(rootDir);
  if (!res.ok) {
    console.error('RELEASE_SYNC_FAIL:', res.errs.join('; '));
    process.exit(1);
  }
  console.log(`PASS: Release sync verified for v${res.version} (${res.companionCount} companion entries).`);
}
