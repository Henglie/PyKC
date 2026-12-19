// GUI regression: npm install playwright, then node 工具/ui_check.cjs
// Uses a private local server/session. --screenshots refreshes 介绍图片/.
const assert = require('node:assert/strict');
const path = require('node:path');
const net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '..');
const python = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const sample = path.join(root, '临时', '样本', 'dist38', 'sample_app38.exe');
let checks = 0;
const check = (value, message) => { assert.ok(value, message); checks++; };
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function freePort() {
  const server = net.createServer();
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  await new Promise((resolve) => server.close(resolve));
  return port;
}

async function booted(page) {
  await page.waitForFunction(() => document.querySelector('#ver').textContent &&
    document.querySelector('#selDecompiler md-select-option[value="decompyle3"]') &&
    document.querySelector('#selDecompiler').displayText);
}

async function noOverflow(page, label) {
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), label + ': page overflow');
}

async function capture(page, filename) {
  await page.evaluate(() => {
    document.activeElement?.blur();
    window.scrollTo(0, 0);
  });
  await page.mouse.move(2, 2);
  await page.waitForFunction(() => document.querySelector('#toast').hidden);
  await sleep(350);
  await page.screenshot({ path: path.join(root, '介绍图片', filename), fullPage: true });
}

async function run() {
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  const server = spawn(python, [path.join(root, 'backend', 'server.py'), '--no-browser', '--port', String(port)],
    { cwd: root, stdio: 'ignore', windowsHide: true });
  let browser;
  try {
    let alive = false;
    for (let i = 0; i < 100; i++) {
      try { alive = (await fetch(base + '/api/version')).ok; } catch { /* wait */ }
      if (alive) break;
      await sleep(100);
    }
    check(alive, 'private server boots');
    browser = await chromium.launch(process.env.PYKC_BROWSER_CHANNEL ? { channel: process.env.PYKC_BROWSER_CHANNEL } : {});
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, permissions: ['clipboard-read', 'clipboard-write'] });
    await context.addInitScript(() => localStorage.setItem('pykc-lang', 'zh'));
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    await page.goto(base);
    await booted(page);
    check(await page.locator('#selUnpacker').evaluate((e) => !!e.displayText), 'automatic unpacker label visible');
    check(await page.locator('#selDecompiler').evaluate((e) => !!e.displayText), 'decompiler prompt visible');
    await page.waitForFunction(() => document.querySelector('.logo linearGradient'));
    check(await page.locator('.logo use').count() === 1, 'single solid wrench');
    check(await page.locator('#mcpUrl').textContent() === base + '/mcp', 'local MCP endpoint is visible');
    check(await page.locator('#btnRun').evaluate((e) => e.disabled), 'idle run disabled');
    for (const id of ['filebar', 'progressWrap', 'resultCard', 'btnCancel', 'seedMenu', 'recentCard']) {
      check(await page.locator('#' + id).isHidden(), id + ' is actually hidden');
    }

    // Uploads finish out of order; only the latest file can become the active job.
    let first = true;
    await page.route('**/api/job', async (route) => {
      const response = await route.fetch();
      await sleep(first ? (first = false, 1000) : 100);
      await route.fulfill({ response });
    });
    await page.setInputFiles('#fileInput', { name: 'first.pyc', mimeType: 'application/octet-stream', buffer: Buffer.from('first') });
    check(await page.locator('#btnRun').evaluate((e) => e.disabled), 'run locked while uploading');
    await page.setInputFiles('#fileInput', { name: 'second.pyc', mimeType: 'application/octet-stream', buffer: Buffer.from('second') });
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
    await sleep(1100);
    check(await page.locator('#fileName').textContent() === 'second.pyc', 'late upload does not overwrite file');
    const started = page.waitForRequest((r) => r.url().endsWith('/start'));
    await page.click('#btnRun');
    const req = await started;
    const jobId = req.url().split('/').at(-2);
    check((await (await fetch(base + '/api/job/' + jobId)).json()).name === 'second.pyc', 'late upload does not overwrite job id');
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
    check(await page.locator('#stageDetail').textContent() === '认不出这个打包格式（也不是裸 pyc）', 'unknown format localized');
    await page.unroute('**/api/job');
    await page.click('#btnClearFile');
    await page.waitForFunction(() => document.querySelector('#toast').hidden);

    // Real drag-and-drop, followed by real PyInstaller extraction and decompilation.
    const fs = require('node:fs');
    const bytes = fs.readFileSync(sample).toString('base64');
    await page.evaluate(({ bytes }) => {
      const data = new DataTransfer();
      data.items.add(new File([Uint8Array.from(atob(bytes), (c) => c.charCodeAt(0))], 'sample_app38.exe'));
      const zone = document.querySelector('#dropzone');
      zone.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: data }));
      zone.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: data }));
    }, { bytes });
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
    await page.route('**/start', async (route) => {
      const response = await route.fetch();
      await sleep(500);
      await route.fulfill({ response });
    });
    await page.click('#btnRun');
    check(await page.locator('#btnBrowse').evaluate((e) => e.disabled), 'browse locked during a run');
    check(await page.locator('#btnClearFile').evaluate((e) => e.disabled), 'clear locked during a run');
    if (process.argv.includes('--screenshots')) {
      await page.evaluate(() => { window.scrollTo(0, 0); document.activeElement?.blur(); });
      await page.mouse.move(2, 2);
      await page.screenshot({ path: path.join(root, '介绍图片', '拆解进度.png'), fullPage: true });
    }
    await page.click('#btnLang');
    check(await page.locator('#progressWrap').isVisible(), 'language switch retains progress');
    check(await page.locator('#btnCancel').isVisible(), 'language switch retains cancel');
    await page.waitForSelector('#resultCard:not([hidden])', { timeout: 600000 });
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
    await page.unroute('**/start');
    check((await page.locator('#previewCode').textContent()).includes('kuaichai_marker_feature'), 'main source anchor');
    check(!(await page.locator('#previewCode').textContent()).includes('::='), 'parser diagnostics excluded from source');
    const automaticTool = await page.locator('#previewTool').textContent();
    check(['pylingual', 'decompyle3'].includes(automaticTool), '3.8 automatic tool restores source');
    check(await page.locator('#previewCode .tok-k').count() > 0, 'source highlighting');
    check(await page.locator('#btnCancel').isHidden(), 'cancel hidden after finish');
    check(await page.locator('#stageLabel').textContent() === 'Done', 'terminal stage localized');
    await page.click('#btnCopy');
    check((await page.evaluate(() => navigator.clipboard.readText())).includes('kuaichai_marker_feature'), 'clipboard contains source');
    const completed = (await (await fetch(base + '/api/jobs')).json()).jobs.find((j) => j.name === 'sample_app38.exe');
    for (const which of ['source', 'unpacked']) {
      const response = await fetch(`${base}/api/job/${completed.id}/download/${which}`);
      const zip = Buffer.from(await response.arrayBuffer());
      check(response.ok && zip.subarray(0, 4).equals(Buffer.from([0x50, 0x4b, 0x03, 0x04])), which + ' serves zip');
    }
    if (process.argv.includes('--screenshots')) {
      await page.click('#btnLang');
      for (const theme of ['light', 'dark']) {
        await page.emulateMedia({ colorScheme: theme });
        await capture(page, `拆解结果-${theme === 'light' ? '浅色' : '暗色'}.png`);
      }
      await page.click('#btnLang');
    }

    // Actual M3 select menu; rerun with a different tool to detect stale SSE/result replay.
    await page.click('#selDecompiler');
    await page.locator('#selDecompiler md-select-option[value="disasm"]').click();
    await page.click('#btnLang');
    await page.waitForFunction(() => document.querySelector('#selDecompiler').value === 'disasm');
    check(await page.locator('#selUnpacker').evaluate((e) => e.value) === '', 'automatic unpacker option');
    await page.click('#btnRerun');
    await page.waitForSelector('#resultCard:not([hidden])', { timeout: 180000 });
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
    check(await page.locator('#previewTool').textContent() === 'disasm', 'rerun preview uses the new tool');
    check((await page.locator('#resultChips').textContent()).includes('disasm'), 'rerun result uses the new chain');
    check((await page.locator('#notesBar').textContent()).includes('反汇编'), 'disassembly is not advertised as restored Python');

    // Matrix: light/dark x Chinese/English x desktop/narrow; idle and results.
    for (const theme of ['light', 'dark']) {
      await page.emulateMedia({ colorScheme: theme });
      for (const lang of ['zh', 'en']) {
        if (await page.locator('html').getAttribute('lang') !== (lang === 'zh' ? 'zh-CN' : 'en')) await page.click('#btnLang');
        for (const width of [1280, 360, 320]) {
          await page.setViewportSize({ width, height: 900 });
          await noOverflow(page, `${theme}/${lang}/${width}/result`);
          check(await page.locator('#previewCode').isVisible(), 'result preview remains visible');
          check(await page.locator('#btnCopy').evaluate((e) => e.ariaLabel) === (lang === 'zh' ? '复制源码' : 'Copy source'), 'tooltip retranslated');
          check(await page.locator('html').getAttribute('data-theme') === theme, 'theme follows system');
        }
      }
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.reload();
    await booted(page);
    await page.waitForSelector('.recent-item');
    check(await page.locator('#resultCard').isHidden(), 'refresh does not show empty results');
    await page.locator('.recent-item').first().locator('md-text-button').first().click();
    await page.waitForSelector('#resultCard:not([hidden])');
    check(await page.locator('#previewTool').textContent() === 'disasm', 'recent task restores preview');

    // Cancel a fresh run and reload while running to exercise SSE reconnection.
    await page.click('#btnRun');
    await page.reload();
    await booted(page);
    await page.waitForSelector('.recent-item');
    await page.locator('.recent-item').first().locator('md-text-button').first().click();
    if (await page.locator('#btnCancel').isVisible()) {
      await page.click('#btnCancel');
      await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
      check(['Canceled', '已取消'].includes(await page.locator('#stageLabel').textContent()), 'cancel becomes terminal');
    }

    // Nuitka is a successful detection with an explicit non-restorable result.
    await page.setInputFiles('#fileInput', { name: 'compiled.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('Nuitka __nuitka_version__') });
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);
    await page.click('#btnRun');
    await page.waitForSelector('#resultCard:not([hidden])');
    check(await page.locator('#notesBar').isVisible(), 'Nuitka explanation visible');
    check(await page.locator('#downloadsWrap').isHidden(), 'Nuitka has no downloads');
    check(await page.locator('#previewWrap').isHidden(), 'Nuitka has no stale preview');
    await page.waitForFunction(() => !document.querySelector('#btnRun').disabled);

    // Only this private server's test jobs are cleaned; user sessions are unaffected.
    await page.click('#btnCleanAll');
    await page.waitForFunction(() => document.querySelector('#recentCard').hidden);
    check((await (await fetch(base + '/api/jobs')).json()).jobs.length === 0, 'clean all removes completed jobs');
    check(await page.locator('#filebar').isHidden(), 'clean all resets active file');

    for (const theme of ['light', 'dark']) {
      await page.emulateMedia({ colorScheme: theme });
      for (const lang of ['zh', 'en']) {
        if (await page.locator('html').getAttribute('lang') !== (lang === 'zh' ? 'zh-CN' : 'en')) await page.click('#btnLang');
        for (const width of [1280, 360, 320]) {
          await page.setViewportSize({ width, height: 900 });
          await noOverflow(page, `${theme}/${lang}/${width}/idle`);
          check(await page.locator('#resultCard').isHidden(), 'idle result hidden');
          if (process.argv.includes('--screenshots') && width === 1280 && lang === 'zh') {
            await capture(page, `主界面-${theme === 'light' ? '浅色' : '暗色'}.png`);
          }
        }
      }
    }
    await page.click('#btnSeed');
    check(await page.locator('#seedMenu').isVisible(), 'palette opens');
    await page.locator('.seed-swatch').last().click();
    check(await page.evaluate(() => localStorage.getItem('pykc-seed')) === '#FFD43B', 'seed change persists');
    check(await page.locator('#seedMenu').isHidden(), 'palette closes after selection');
    await page.click('#btnTheme');
    check(await page.locator('html').getAttribute('data-theme') === 'light', 'manual light mode');
    await page.click('#btnTheme');
    check(await page.locator('html').getAttribute('data-theme') === 'dark', 'manual dark mode');
    check(errors.length === 0, 'browser errors: ' + errors.join('; '));
    console.log(`UI ALL PASS (${checks} checks; 24 layout/state combinations)`);
  } finally {
    if (browser) await browser.close();
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(server.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
    else server.kill('SIGTERM');
  }
}

run().catch((error) => { console.error(error.stack); process.exitCode = 1; });
