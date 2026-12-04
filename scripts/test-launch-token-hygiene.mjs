#!/usr/bin/env node
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawn } from 'node:child_process';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..');

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
    s.on('error', reject);
  });
}

async function run() {
  // 1. Capture stdout+stderr of launch.mjs --headless-check and verify zero token/code leaks
  const out = execFileSync('node', ['scripts/launch.mjs', '--headless-check'], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30000,
  });
  assert.ok(!out.includes('token='), 'launch.mjs output must never contain token=');
  assert.ok(!out.includes('?code='), 'launch.mjs output must never contain ?code=');
  const parsed = JSON.parse(out);
  assert.equal(parsed.ok, true);
  assert.equal(parsed.exchange_status, 200);
  assert.equal(parsed.replay_status, 401);
  assert.equal(parsed.query_token_status, 401);
  assert.equal(parsed.html_status, 200);

  // 2. Verify GET /?code=<code> single-use 302 -> Set-Cookie -> replay 401 & GET /?token= -> 401
  const port = await freePort();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'vd-tok-hyg-'));
  const token = crypto.randomBytes(32).toString('hex');
  const code = crypto.randomBytes(24).toString('hex');
  const daemon = spawn(parsed.python_bin, ['packages/vd-daemon/src/daemon.py', '--port', String(port)], {
    cwd: ROOT,
    env: {
      ...process.env,
      VD_PORT: String(port),
      VD_DB_DIR: path.join(tmp, 'db'),
      VD_DATA_DIR: path.join(tmp, 'data'),
      VD_CACHE_DIR: path.join(tmp, 'cache'),
      VD_SESSION_TOKEN: token,
      VD_EXCHANGE_CODE: code,
    },
    stdio: 'ignore',
  });

  try {
    const base = `http://127.0.0.1:${port}`;
    let ready = false;
    for (let i = 0; i < 60; i++) {
      try {
        const r = await fetch(`${base}/api/health`);
        if (r.ok) {
          ready = true;
          break;
        }
      } catch {
        await new Promise((r) => setTimeout(r, 80));
      }
    }
    assert.ok(ready, 'Daemon failed to become healthy');

    const tokResp = await fetch(`${base}/?token=${token}`, { redirect: 'manual' });
    assert.equal(tokResp.status, 401, 'Query ?token= must be rejected with 401');

    const firstCodeResp = await fetch(`${base}/?code=${code}`, { redirect: 'manual' });
    assert.equal(firstCodeResp.status, 302, 'First GET /?code= must redirect 302');
    assert.equal(firstCodeResp.headers.get('location'), '/', 'Redirect must strip ?code=');
    const cookie = (firstCodeResp.headers.get('set-cookie') || '').split(';')[0].trim();
    assert.ok(cookie.startsWith('vd_session='), 'Must issue HttpOnly vd_session cookie');

    const replayCodeResp = await fetch(`${base}/?code=${code}`, { redirect: 'manual' });
    assert.equal(replayCodeResp.status, 401, 'Replayed one-time ?code= must fail with 401');

    const authedHome = await fetch(`${base}/`, { headers: { Cookie: cookie } });
    assert.equal(authedHome.status, 200, 'Exchanged session cookie must authenticate GET /');

    console.log('PASS: launch.mjs token hygiene & single-use exchange code verified.');
  } finally {
    try {
      await fetch(`http://127.0.0.1:${port}/api/v1/system/shutdown`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: '{}',
      });
    } catch {
      /* ignore */
    }
    if (daemon.exitCode === null) {
      daemon.kill();
      await new Promise((r) => daemon.once('exit', r));
    }
    for (let i = 0; i < 10; i++) {
      try {
        fs.rmSync(tmp, { recursive: true, force: true });
        break;
      } catch {
        await new Promise((r) => setTimeout(r, 80));
      }
    }
  }
}

run().catch((err) => {
  console.error('FAIL:', err);
  process.exit(1);
});
