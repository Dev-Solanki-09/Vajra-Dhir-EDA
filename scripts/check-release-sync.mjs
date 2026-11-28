#!/usr/bin/env node
/**
 * Release Sync Verifier: checks version & lockfile consistency across package.json,
 * Cargo.toml, capabilities.json, apps/tauri-shell, and registry/ecosystem.lock.json.
 */
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..');

function readJson(rel) {
  return JSON.parse(fs.readFileSync(path.join(ROOT, rel), 'utf8'));
}

const rootPkg = readJson('package.json');
const version = rootPkg.version;
const cap = readJson('capabilities.json');
const tauriPkg = readJson('apps/tauri-shell/package.json');
const tauriConf = readJson('apps/tauri-shell/src-tauri/tauri.conf.json');
const ecoLock = readJson('registry/ecosystem.lock.json');
const cargoToml = fs.readFileSync(path.join(ROOT, 'Cargo.toml'), 'utf8');

const errs = [];
if (cap.app_version !== version) errs.push(`capabilities.json app_version (${cap.app_version}) != ${version}`);
if (tauriPkg.version !== version) errs.push(`apps/tauri-shell/package.json version (${tauriPkg.version}) != ${version}`);
if (tauriConf.version !== version) errs.push(`tauri.conf.json version (${tauriConf.version}) != ${version}`);
if (!cargoToml.includes(`version = "${version}"`)) errs.push(`Cargo.toml workspace version missing ${version}`);
if (ecoLock.app_version_floor !== version) errs.push(`ecosystem.lock.json app_version_floor != ${version}`);
if (fs.existsSync(path.join(ROOT, 'Vajra-Dhir-EDA.vbs'))) errs.push('Retired Vajra-Dhir-EDA.vbs must not exist');
if (!Array.isArray(ecoLock.packages) || ecoLock.packages.length < 13) errs.push('ecosystem.lock.json incomplete');

if (errs.length) {
  console.error('RELEASE_SYNC_FAIL:', errs.join('; '));
  process.exit(1);
}
console.log(`PASS: Release sync verified for v${version} (${ecoLock.packages.length} companion entries).`);
