// Short real-Firefox regression for GUI/MCP rerun and cleanup synchronization.
const assert = require('node:assert/strict');
const path = require('node:path');
const net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');
const { firefox } = require('playwright');
const root = path.resolve(__dirname, '..');
const python = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function run() {
  const listener = net.createServer();
  await new Promise(resolve => listener.listen(0, '127.0.0.1', resolve));
  const port = listener.address().port;
  await new Promise(resolve => listener.close(resolve));
  const base = `http://127.0.0.1:${port}`;
  const server = spawn(python, [path.join(root, 'backend/server.py'), '--no-browser', '--port', String(port)],
    { cwd: root, stdio: 'ignore', windowsHide: true });
  let browser, id;
  const post = async (url, body) => {
    const response = await fetch(base + url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(response.status, 200);
    return response.json();
  };
  const finished = async () => {
    for (let i = 0; i < 200; i++) {
      const snap = await (await fetch(`${base}/api/job/${id}`)).json();
      if (snap.state !== 'running') return snap;
      await sleep(50);
    }
    throw new Error('short fixture timeout');
  };
  try {
    for (let i = 0; i < 100; i++) {
      try { if ((await fetch(base + '/api/version')).ok) break; } catch {}
      await sleep(100);
    }
    const generated = spawnSync(python, ['-c', "import base64,importlib.util,marshal;print(base64.b64encode(importlib.util.MAGIC_NUMBER+b'\\0'*12+marshal.dumps(compile('value=7\\n','shared.py','exec'))).decode())"], { encoding: 'utf8', windowsHide: true });
    assert.equal(generated.status, 0);
    const form = new FormData();
    form.append('file', new Blob([Buffer.from(generated.stdout.trim(), 'base64')]), 'shared.pyc');
    const uploaded = await fetch(base + '/api/job', { method: 'POST', body: form });
    assert.equal(uploaded.status, 200);
    id = (await uploaded.json()).job_id;
    await post(`/api/job/${id}/start`, { mode: 'manual', decompiler: 'disasm' });
    assert.equal((await finished()).result.main.tool, 'disasm');
    browser = await firefox.launch();
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base);
    await page.locator('.recent-item').filter({ hasText: 'shared.pyc' }).locator('md-text-button').first().click();
    await page.waitForFunction(() => document.querySelector('#previewTool').textContent === 'disasm');
    await page.evaluate(() => document.activeElement.blur());
    await post(`/api/job/${id}/start`, { mode: 'manual', decompiler: 'uncompyle6' });
    const rerun = await finished();
    assert.equal(rerun.generation, 2);
    assert.equal(rerun.result.main.tool, null);
    await page.waitForFunction(() => document.querySelector('#previewTool').hidden && document.querySelector('#previewCode').textContent.includes('shared.pyc'), null, { timeout: 15000 });
    await post(`/api/job/${id}/cleanup`, {});
    id = null;
    await page.waitForFunction(() => document.querySelector('#filebar').hidden && document.querySelector('#resultCard').hidden, null, { timeout: 15000 });
    assert.deepEqual(errors, []);
    console.log('SYNC ALL PASS (Firefox; cross-client rerun + refreshed preview + cleanup + zero errors)');
  } finally {
    if (browser) await browser.close();
    if (id) {
      try { await post(`/api/job/${id}/cleanup`, {}); } catch {}
    }
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(server.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true });
    else server.kill();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
