// Firefox-specific regression: real clicks, menu dwell/scroll/keyboard, brand & MCP UI.
// npm install playwright; npx playwright install firefox; node 工具/firefox_check.cjs
const assert = require('node:assert/strict');
const path = require('node:path');
const net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');
const { firefox } = require('playwright');

const root = path.resolve(__dirname, '..');
const python = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
let count = 0;
function check(value, name) { assert.ok(value, name); count++; }
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function port() {
  const socket = net.createServer();
  await new Promise((resolve) => socket.listen(0, '127.0.0.1', resolve));
  const value = socket.address().port;
  await new Promise((resolve) => socket.close(resolve));
  return value;
}

async function run() {
  const base = 'http://127.0.0.1:' + await port();
  const server = spawn(python, [path.join(root, 'backend/server.py'), '--no-browser', '--port', base.split(':').at(-1)],
    { cwd: root, stdio: 'ignore', windowsHide: true });
  let browser;
  try {
    let ready;
    for (let i = 0; i < 100; i++) {
      try { ready = (await fetch(base + '/api/version')).ok; } catch { /* wait */ }
      if (ready) break;
      await sleep(100);
    }
    check(ready, 'private server ready');
    browser = await firefox.launch();
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (e) => { if (e.type() === 'error') errors.push(e.text()); });
    await page.goto(base);
    await page.waitForFunction(() => document.querySelector('#selDecompiler').displayText && document.querySelector('.logo linearGradient'));
    check(await page.locator('#mcpUrl').textContent() === base + '/mcp', 'MCP address uses current port');

    for (const [width, height] of [[1280, 900], [1280, 500], [360, 640], [320, 640]]) {
      await page.setViewportSize({ width, height });
      for (const id of ['selUnpacker', 'selDecompiler']) {
        await page.locator('#' + id).click();
        await page.waitForTimeout(1200); // old Firefox bug closed in ~150ms
        check(await page.locator('#' + id).evaluate((e) => e.open), `${width} ${id}: menu remains open`);
        const item = await page.locator('#' + id + ' md-select-option').first().boundingBox();
        await page.mouse.move(item.x + 10, item.y + 10);
        await page.mouse.wheel(0, 80);
        await page.waitForTimeout(200);
        check(await page.locator('#' + id).evaluate((e) => e.open), `${id}: menu scroll does not collapse`);
        await page.keyboard.press('Escape');
        await page.waitForTimeout(250);
        check(!await page.locator('#' + id).evaluate((e) => e.open), `${id}: Escape closes`);
      }
      check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'no horizontal overflow');
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.click('#selUnpacker');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
    check(await page.locator('#selUnpacker').evaluate((e) => !!e.value && !e.open), 'keyboard selection works');

    await page.click('#selDecompiler');
    await page.waitForTimeout(5500); // covers a recent-job polling tick
    check(await page.locator('#selDecompiler').evaluate((e) => e.open), 'background refresh cannot collapse active menu');
    await page.locator('#selDecompiler md-select-option[value="disasm"]').click();
    check(await page.locator('#selDecompiler').evaluate((e) => e.value === 'disasm' && !e.open), 'mouse selection works');
    await page.click('#btnLang');
    await page.waitForFunction(() => document.querySelector('#selDecompiler').value === 'disasm');
    check(await page.locator('#selDecompiler').evaluate((e) => !!e.displayText), 'language switch preserves chosen tool');

    await page.click('#btnSeed');
    check(await page.locator('.logo use').count() === 1, 'single solid double-ended wrench');
    for (const [id, value] of [['brandBlue', '#205ab2'], ['brandYellow', '#ffd166'], ['brandBlend', 64], ['brandAngle', 75]]) {
      await page.locator('#' + id).evaluate((e, value) => { e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); }, value);
    }
    const favicon = await page.locator('link[rel=icon]').getAttribute('href');
    check(favicon.toLowerCase().includes('205ab2') && favicon.toLowerCase().includes('ffd166'), 'favicon matches custom colors');
    await page.reload();
    await page.waitForFunction(() => document.querySelector('.logo linearGradient'));
    check(await page.locator('#brandBlend').evaluate((e) => e.value) === 64, 'gradient persists');
    check(await page.locator('#brandAngle').evaluate((e) => e.value) === 75, 'gradient direction persists');
    check((await page.locator('.logo stop').first().getAttribute('stop-color')).toLowerCase() === '#205ab2', 'color persists');
    await page.click('#btnSeed');
    await page.click('#btnBrandReset');
    check(await page.locator('.logo stop').first().getAttribute('stop-color') === '#3776AB', 'reset restores Python blue');
    for (const width of [360, 320]) {
      await page.setViewportSize({ width, height: 640 });
      check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'brand panel narrow layout');
    }
    await page.keyboard.press('Escape');

    // MCP-created tasks appear in the browser automatically, with an origin badge.
    const response = await fetch(base + '/mcp', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
      jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'pykc_start', arguments: { path: path.join(root, 'requirements.txt') } },
    }) });
    const result = (await response.json()).result;
    check(!result.isError, 'MCP starts a shared job');
    await page.waitForSelector('#recentList .recent-item', { timeout: 10000 });
    check((await page.locator('#recentList .recent-item').first().textContent()).includes('MCP'), 'origin badge visible');
    await page.click('#btnCleanAll');
    await page.waitForFunction(() => document.querySelector('#recentCard').hidden);
    check(errors.length === 0, 'Firefox errors: ' + errors.join('; '));
    console.log(`FIREFOX ALL PASS (${count} checks; menu dwell/scroll/keyboard + logo + shared MCP UI)`);
  } finally {
    if (browser) await browser.close();
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(server.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true });
    else server.kill('SIGTERM');
  }
}

run().catch((e) => { console.error(e.stack); process.exitCode = 1; });
