// Python 快拆 · 主控制器
// M3 官方组件（@material/web vendored，经 import map 解析）
import '@material/web/button/filled-button.js';
import '@material/web/button/filled-tonal-button.js';
import '@material/web/button/outlined-button.js';
import '@material/web/button/text-button.js';
import '@material/web/iconbutton/icon-button.js';
import '@material/web/progress/linear-progress.js';
import '@material/web/select/outlined-select.js';
import '@material/web/select/select-option.js';

import { iconSvg, icons } from './icons.js';
import { api } from './api.js';
import { t, getLang, setLang, applyStaticText } from './i18n/index.js';
import { initTheme, cycleThemeMode, setSeed, getSeed, SEEDS, PY_BLUE } from './theme.js';
import { highlightPython } from './highlight.js';

const $ = (id) => document.getElementById(id);

const state = {
  file: null,
  jobId: null,
  es: null,
  running: false,
  result: null,
  tools: null,
};

/* ───────── 基础渲染 ───────── */
function hydrateIcons(root = document) {
  root.querySelectorAll('[data-icon]').forEach((el) => {
    el.classList.add('i');
    el.innerHTML = iconSvg(el.getAttribute('data-icon'));
    el.removeAttribute('data-icon');
  });
}

function toast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, 2600);
}

function fmtSize(n) {
  if (n >= 1 << 30) return (n / (1 << 30)).toFixed(2) + ' GB';
  if (n >= 1 << 20) return (n / (1 << 20)).toFixed(1) + ' MB';
  if (n >= 1 << 10) return (n / (1 << 10)).toFixed(1) + ' KB';
  return n + ' B';
}

/* ───────── 文件选择 ───────── */
function setFile(file) {
  if (!file) return;
  state.file = file;
  $('fileName').textContent = file.name;
  $('fileSize').textContent = fmtSize(file.size);
  $('filebar').hidden = false;
  $('btnRun').disabled = false;
  hideResult();
  setProgressIdle();
  upload(file);
}

async function upload(file) {
  try {
    const r = await api.createJob(file);
    state.jobId = r.job_id;
    $('btnRerun').disabled = false;
  } catch (e) {
    toast(String(e));
  }
}

function clearFile() {
  state.file = null;
  state.jobId = null;
  if (state.es) { state.es.close(); state.es = null; }
  $('filebar').hidden = true;
  $('btnRun').disabled = true;
  $('btnRerun').disabled = true;
  hideResult();
  setProgressIdle();
}

/* ───────── 进度 ───────── */
function setProgressIdle() {
  $('progressWrap').hidden = true;
  $('progress').removeAttribute('indeterminate');
  $('progress').value = 0;
  $('stageLabel').textContent = t('stage.waiting');
  $('stageDetail').textContent = '';
  $('stagePercent').textContent = '';
  $('logline').hidden = true;
}

const STAGE_KEYS = {
  identify: 'stage.identify', unpack: 'stage.unpack',
  collect: 'stage.collect', decompile: 'stage.decompile', package: 'stage.package',
};

/* ───────── 拆解 ───────── */
async function startJob(opts) {
  if (!state.jobId) { toast(t('err.upload_first')); return; }
  hideResult();
  state.running = true;
  $('btnRun').disabled = true;
  $('btnCancel').hidden = false;
  $('btnRerun').disabled = true;
  $('progressWrap').hidden = false;
  $('progress').setAttribute('indeterminate', '');
  $('stageLabel').textContent = t('stage.identify');
  $('stageDetail').textContent = '';
  $('stagePercent').textContent = '';
  try {
    await api.startJob(state.jobId, opts);
    connectSSE();
  } catch (e) {
    finishRun(false, String(e));
  }
}

function connectSSE() {
  if (state.es) state.es.close();
  const es = new EventSource(api.eventsUrl(state.jobId));
  state.es = es;
  es.onmessage = (ev) => {
    let data;
    try { data = JSON.parse(ev.data); } catch { return; }
    handleEvent(data);
  };
  es.onerror = () => { /* finish 事件后正常关闭 */ };
}

function handleEvent(ev) {
  if (ev.type === 'stage') {
    const key = STAGE_KEYS[ev.stage];
    if (key) $('stageLabel').textContent = t(key);
    if (ev.stage === 'unpack') $('progress').removeAttribute('indeterminate');
  } else if (ev.type === 'progress') {
    if (ev.percent >= 35 && $('progress').hasAttribute('indeterminate')) {
      $('progress').removeAttribute('indeterminate');
    }
    $('progress').value = Math.min(1, ev.percent / 100);
    $('stagePercent').textContent = Math.round(ev.percent) + '%';
    if (ev.detail) $('stageDetail').textContent = String(ev.detail).slice(0, 120);
  } else if (ev.type === 'log') {
    $('logline').hidden = false;
    $('logline').textContent = ev.message;
  } else if (ev.type === 'finish') {
    if (state.es) { state.es.close(); state.es = null; }
    finishRun(ev.state === 'done', ev.error, ev.state);
  }
}

async function finishRun(ok, error, stateName) {
  state.running = false;
  $('btnCancel').hidden = true;
  $('btnRun').disabled = !state.file;
  $('btnRerun').disabled = !state.jobId;
  if (ok) {
    await renderResult();
    $('progress').value = 1;
    $('stagePercent').textContent = '100%';
  } else {
    $('stageLabel').textContent = t(stateName === 'canceled' ? 'state.canceled' : 'state.error');
    $('stageDetail').textContent = friendlyError(error);
    if (stateName !== 'canceled') toast(friendlyError(error));
  }
  loadRecent();
}

function friendlyError(error) {
  if (!error) return t('state.error');
  if (error.startsWith('nuitka') || error.includes('not_restorable')) return t('err.nuitka_compiled');
  if (error === 'unknown_format') return t('err.unknown_format');
  if (error === 'no_bytecode_found') return t('err.no_bytecode_found');
  if (error === 'no_user_code') return t('err.no_user_code');
  if (error.startsWith('tool_not_installed')) return t('err.tool_not_installed');
  if (error === 'timeout') return t('err.timeout');
  return error;
}

/* ───────── 结果渲染 ───────── */
async function renderResult() {
  let snap;
  try { snap = await api.job(state.jobId); } catch { return; }
  const r = snap.result || {};
  state.result = r;
  const ident = r.identification || {};
  const notRestorable = r.not_restorable;

  const chips = [];
  const chip = (label, value, cls = '') => {
    chips.push(`<span class="chip ${cls}"><b>${label}</b> ${value}</span>`);
  };
  if (notRestorable) {
    chip(t('result.packager'), t('packager.nuitka'), 'bad');
  } else {
    chip(t('result.packager'), t(`packager.${ident.packager || 'unknown'}`));
    if (r.python_version) chip(t('result.version'), r.python_version, 'acc');
    if (r.files_total) chip(t('result.files'), `${r.files_done ?? 0}/${r.files_total}`);
    if (r.files_failed) chip(t('result.failed'), r.files_failed, 'bad');
    if (r.files_skipped_stdlib) chip(t('result.skipped'), r.files_skipped_stdlib);
    if (r.chain) chip(t('result.chain'), r.chain.join(' → '));
  }
  $('resultChips').innerHTML = chips.join('');

  if (!notRestorable) {
    try {
      const p = await api.preview(state.jobId);
      $('previewName').textContent = p.name || '';
      $('previewTool').textContent = p.tool || '';
      $('previewVer').textContent = p.pyver || '';
      $('previewTrunc').hidden = !p.truncated;
      if (p.truncated) $('previewTrunc').textContent = t('preview.truncated');
      $('previewCode').innerHTML = highlightPython(p.source || t('preview.none'));
    } catch {
      $('previewName').textContent = '';
      $('previewTool').textContent = '';
      $('previewVer').textContent = '';
      $('previewTrunc').hidden = true;
      $('previewCode').innerHTML = highlightPython(t('preview.none'));
    }
    $('dlSource').disabled = false;
    $('dlUnpacked').disabled = false;
  }
  // 后端提示（cx_Freeze 请拖目录 zip / py2exe 主脚本原样保留 等）
  const notes = r.notes || [];
  const bar = $('notesBar');
  bar.innerHTML = '';
  bar.hidden = notes.length === 0;
  for (const n of notes) {
    const item = document.createElement('div');
    item.className = 'note-item';
    item.innerHTML = `<span class="i small">${iconSvg('info')}</span>` +
      `<span>${t('note.' + n, undefined, n)}</span>`;
    bar.appendChild(item);
  }
  $('resultCard').hidden = false;
}

function hideResult() {
  $('resultCard').hidden = true;
  $('dlSource').disabled = true;
  $('dlUnpacked').disabled = true;
}

/* ───────── 手动模式 / 工具箱 ───────── */
async function loadTools() {
  let data;
  try { data = await api.tools(); } catch { return; }
  state.tools = data;

  // 工具箱 chips
  const chips = [];
  for (const d of data.decompilers || []) {
    chips.push(`<span class="chip ${d.available ? '' : 'bad'}">${t(d.label_key)} · ${d.available ? t('tools.ok') : t('tools.missing')}</span>`);
  }
  $('toolsChips').innerHTML = chips.join('');

  // 手动模式选项
  const us = $('selUnpacker');
  us.innerHTML = '';
  const decs = (data.decompilers || []).filter((d) => d.id !== 'disasm' || true);
  for (const u of data.unpackers || []) {
    if (!u.restorable || !u.available) continue;
    const opt = document.createElement('md-select-option');
    opt.setAttribute('value', u.id);
    opt.textContent = t(u.label_key);
    us.appendChild(opt);
  }
  const ds = $('selDecompiler');
  ds.innerHTML = '';
  for (const d of decs) {
    if (!d.available) continue;
    const opt = document.createElement('md-select-option');
    opt.setAttribute('value', d.id);
    opt.textContent = t(d.label_key);
    ds.appendChild(opt);
  }
}

function rerunManual() {
  if (!state.jobId) { toast(t('err.upload_first')); return; }
  const u = $('selUnpacker').value;
  const d = $('selDecompiler').value;
  if (!d) { toast(t('err.pick_tools')); return; }
  const opts = { mode: 'manual', decompiler: d };
  if (u) opts.unpacker = u;
  toast(t('toast.rerun'));
  startJob(opts);
}

/* ───────── 最近任务（刷新/重开恢复） ───────── */
const STATE_KEYS = { uploaded: 'state.uploaded', running: 'state.running',
                     done: 'state.done', error: 'state.error', canceled: 'state.canceled' };

async function loadRecent() {
  let data;
  try { data = await api.jobs(); } catch { return; }
  const jobs = data.jobs || [];
  $('recentCard').hidden = jobs.length === 0;
  const list = $('recentList');
  list.innerHTML = '';
  for (const j of jobs.slice(0, 8)) {
    const row = document.createElement('div');
    row.className = 'recent-item';
    const time = new Date(j.created * 1000).toLocaleString();
    const stateCls = j.state === 'done' ? 'ok' : (j.state === 'error' ? 'bad' : '');
    row.innerHTML =
      `<span class="recent-name">${escapeHtml(j.name)}</span>` +
      `<span class="badge ${stateCls}">${t(STATE_KEYS[j.state] || 'state.uploaded')}</span>` +
      `<span class="recent-time dim">${time}</span><span class="grow"></span>`;
    const btnView = document.createElement('md-text-button');
    btnView.textContent = t('recent.view');
    btnView.addEventListener('click', () => restoreJob(j.id));
    row.appendChild(btnView);
    if (j.state !== 'running') {
      const btnClean = document.createElement('md-text-button');
      btnClean.textContent = t('recent.clean');
      btnClean.addEventListener('click', () => cleanupJob(j.id));
      row.appendChild(btnClean);
    }
    list.appendChild(row);
  }
}

async function restoreJob(id) {
  let snap;
  try { snap = await api.job(id); } catch { return; }
  state.jobId = id;
  state.file = { name: snap.name, size: 0 };
  $('fileName').textContent = snap.name;
  $('fileSize').textContent = '';
  $('filebar').hidden = false;
  $('btnRun').disabled = false;
  $('btnRerun').disabled = false;
  hideResult();
  setProgressIdle();
  if (snap.state === 'running') {
    state.running = true;
    $('btnRun').disabled = true;
    $('btnCancel').hidden = false;
    $('progressWrap').hidden = false;
    $('progress').setAttribute('indeterminate', '');
    $('stageLabel').textContent = t('stage.decompile');
    connectSSE();
  } else if (snap.state === 'done') {
    state.result = snap.result || {};
    await renderResult();
    $('progressWrap').hidden = false;
    $('progress').value = 1;
    $('stagePercent').textContent = '100%';
    $('stageLabel').textContent = t('state.done');
  } else {
    $('progressWrap').hidden = false;
    $('stageLabel').textContent = t(STATE_KEYS[snap.state] || 'state.error');
    $('stageDetail').textContent = friendlyError(snap.error);
  }
}

async function cleanupJob(id) {
  try {
    await api.cleanupJob(id);
  } catch (e) {
    toast(String(e));
    return;
  }
  toast(t('recent.cleaned'));
  if (state.jobId === id) clearFile();
  loadRecent();
}

function escapeHtml(s) {
  return String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

/* ───────── 主题 / 语言 / 种子色 ───────── */
function renderSeedMenu() {
  const menu = $('seedMenu');
  menu.innerHTML = '';
  for (const s of SEEDS) {
    const sw = document.createElement('span');
    sw.className = 'seed-swatch' + (getSeed().toLowerCase() === s.color.toLowerCase() ? ' active' : '');
    sw.style.background = s.color;
    sw.addEventListener('click', () => { setSeed(s.color); renderSeedMenu(); menu.hidden = true; });
    menu.appendChild(sw);
  }
}

function refreshThemeButton() {
  const mode = localStorage.getItem('pykc-theme') || 'auto';
  const icon = mode === 'light' ? 'light_mode' : mode === 'dark' ? 'dark_mode' : 'brightness_auto';
  $('btnTheme').querySelector('.i').innerHTML = iconSvg(icon);
  $('btnTheme').setAttribute('data-tip', t(`theme.${mode === 'auto' ? 'auto' : mode}`));
}

function refreshLangButton() {
  $('langLabel').textContent = getLang() === 'zh' ? 'EN' : '中';
}

/* ───────── 绑定 ───────── */
function wire() {
  const dz = $('dropzone');
  const input = $('fileInput');

  $('btnBrowse').addEventListener('click', (e) => { e.stopPropagation(); input.click(); });
  dz.addEventListener('click', () => input.click());
  dz.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') input.click(); });
  input.addEventListener('change', () => { if (input.files[0]) setFile(input.files[0]); input.value = ''; });

  ['dragenter', 'dragover'].forEach((n) => dz.addEventListener(n, (e) => {
    e.preventDefault(); dz.classList.add('dragover');
  }));
  ['dragleave', 'drop'].forEach((n) => dz.addEventListener(n, (e) => {
    e.preventDefault(); dz.classList.remove('dragover');
  }));
  dz.addEventListener('drop', (e) => {
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) setFile(f);
  });

  $('btnClearFile').addEventListener('click', clearFile);
  $('btnRun').addEventListener('click', () => { toast(t('toast.started')); startJob({ mode: 'auto' }); });
  $('btnCancel').addEventListener('click', async () => {
    if (state.jobId) { try { await api.cancelJob(state.jobId); } catch { /* pass */ } }
  });
  $('btnRerun').addEventListener('click', rerunManual);

  $('dlSource').addEventListener('click', () => {
    if (state.jobId) window.location.href = api.downloadUrl(state.jobId, 'source');
  });
  $('dlUnpacked').addEventListener('click', () => {
    if (state.jobId) window.location.href = api.downloadUrl(state.jobId, 'unpacked');
  });

  $('btnCopy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('previewCode').textContent); toast(t('preview.copied')); }
    catch { /* 剪贴板不可用时静默 */ }
  });

  $('btnTheme').addEventListener('click', () => { cycleThemeMode(); refreshThemeButton(); });
  $('btnSeed').addEventListener('click', () => {
    renderSeedMenu();
    $('seedMenu').hidden = !$('seedMenu').hidden;
  });
  document.addEventListener('click', (e) => {
    if (!$('seedMenu').hidden && !e.target.closest('.seed-menu') && !e.target.closest('#btnSeed')) {
      $('seedMenu').hidden = true;
    }
  });

  $('btnLang').addEventListener('click', () => {
    setLang(getLang() === 'zh' ? 'en' : 'zh');
    applyStaticText();
    refreshLangButton();
    refreshThemeButton();
    setProgressIdle();
    loadTools();
    if (state.result) renderResult();
  });
}

/* ───────── 启动 ───────── */
async function boot() {
  hydrateIcons();
  initTheme();
  refreshThemeButton();
  refreshLangButton();
  applyStaticText();
  wire();
  setProgressIdle();

  api.version().then((v) => {
    $('ver').textContent = 'v' + v.version;
    $('foot').textContent = `${t('app.foot')} · v${v.version}`;
  }).catch(() => { /* 后端没起也不白屏 */ });
  loadTools();
}

boot();
