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
import '@material/web/slider/slider.js';

import { iconSvg } from './icons.js';
import { api } from './api.js';
import { t, getLang, setLang, applyStaticText } from './i18n/index.js';
import { initTheme, cycleThemeMode, setSeed, getSeed, SEEDS } from './theme.js';
import { highlightPython } from './highlight.js';
import { initBrand, refreshBrandText } from './brand.js';

const $ = (id) => document.getElementById(id);

const state = {
  file: null,
  jobId: null,
  jobGeneration: 0,
  es: null,
  running: false,
  result: null,
  tools: null,
  uploading: false,
  restoring: false,
  cleaning: false,
  canceling: false,
  uploadToken: 0,
  resultToken: 0,
  recentToken: 0,
  toolsRenderToken: 0,
  jobs: [],
  stageKey: 'stage.waiting',
  stageError: null,
  version: '',
};

function busy() { return state.running || state.uploading || state.restoring || state.cleaning; }

function syncControls() {
  const locked = busy();
  $('btnRun').disabled = locked || !state.jobId;
  $('btnRerun').disabled = locked || !state.jobId;
  $('btnBrowse').disabled = state.running || state.restoring || state.cleaning;
  $('btnClearFile').disabled = state.running || state.restoring || state.cleaning;
  $('dropzone').setAttribute('aria-disabled', String($('btnBrowse').disabled));
  $('btnCancel').hidden = !state.running;
  $('btnCancel').disabled = state.canceling;
  $('selUnpacker').disabled = locked || !state.tools;
  $('selDecompiler').disabled = locked || !state.tools;
  $('btnCleanAll').disabled = locked || !state.jobs.some((j) => j.state !== 'running');
  $('recentList').querySelectorAll('md-text-button').forEach((btn) => { btn.disabled = locked; });
  $('fileStatus').textContent = !state.file ? '' : t(state.uploading ? 'file.uploading'
    : state.running ? (state.canceling ? 'state.canceling' : 'state.running')
    : state.jobId ? 'file.ready' : 'file.failed');
}

function renderStage() {
  $('stageLabel').textContent = t(state.stageKey);
  if (state.stageError !== null) $('stageDetail').textContent = friendlyError(state.stageError);
}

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
  if (!file || state.running || state.restoring || state.cleaning) return;
  if (state.es) { state.es.close(); state.es = null; }
  state.file = file;
  state.jobId = null;
  state.jobGeneration = 0;
  state.uploading = true;
  $('fileName').textContent = file.name;
  $('fileSize').textContent = fmtSize(file.size);
  $('filebar').hidden = false;
  hideResult();
  setProgressIdle();
  syncControls();
  upload(file, ++state.uploadToken);
}

async function upload(file, token) {
  try {
    const r = await api.createJob(file);
    if (token !== state.uploadToken) return;
    state.jobId = r.job_id;
  } catch (e) {
    if (token === state.uploadToken) toast(t('file.failed') + ' · ' + String(e));
  } finally {
    if (token === state.uploadToken) {
      state.uploading = false;
      syncControls();
    }
    loadRecent();
  }
}

function clearFile() {
  if (state.running || state.restoring) return;
  ++state.uploadToken;
  state.uploading = false;
  state.file = null;
  state.jobId = null;
  if (state.es) { state.es.close(); state.es = null; }
  $('filebar').hidden = true;
  hideResult();
  setProgressIdle();
  syncControls();
}

/* ───────── 进度 ───────── */
function setProgressIdle() {
  state.stageKey = 'stage.waiting';
  state.stageError = null;
  $('progressWrap').hidden = true;
  $('progress').removeAttribute('indeterminate');
  $('progress').value = 0;
  renderStage();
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
  if (busy()) return;
  if (!state.jobId) { toast(t('err.upload_first')); return; }
  setProgressIdle();
  hideResult();
  state.running = true;
  state.canceling = false;
  syncControls();
  $('progressWrap').hidden = false;
  $('progress').setAttribute('indeterminate', '');
  state.stageKey = 'stage.identify';
  renderStage();
  $('stageDetail').textContent = '';
  $('stagePercent').textContent = '';
  try {
    await api.startJob(state.jobId, opts);
    toast(t(opts.mode === 'manual' ? 'toast.rerun' : 'toast.started'));
    connectSSE();
    loadRecent();
  } catch (e) {
    finishRun(false, String(e));
  }
}

function connectSSE() {
  if (state.es) state.es.close();
  const es = new EventSource(api.eventsUrl(state.jobId));
  state.es = es;
  es.onmessage = (ev) => {
    if (state.es !== es) return;
    let data;
    try { data = JSON.parse(ev.data); } catch { return; }
    handleEvent(data);
  };
  es.onerror = () => {
    if (state.es === es && state.running) {
      $('logline').hidden = false;
      $('logline').textContent = t('stage.connecting');
    }
  };
}

function handleEvent(ev) {
  if (ev.type === 'stage') {
    const key = STAGE_KEYS[ev.stage];
    if (key) { state.stageKey = key; renderStage(); }
    if (ev.stage === 'unpack') $('progress').removeAttribute('indeterminate');
  } else if (ev.type === 'progress') {
    if (STAGE_KEYS[ev.stage]) { state.stageKey = STAGE_KEYS[ev.stage]; renderStage(); }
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
  // Keep controls locked while fetching the final preview.
  $('progress').removeAttribute('indeterminate');
  state.canceling = false;
  if (ok) {
    await renderResult();
    $('progress').value = 1;
    $('stagePercent').textContent = '100%';
    state.stageKey = 'state.done';
    $('stageDetail').textContent = '';
  } else {
    state.stageKey = stateName === 'canceled' ? 'state.canceled' : 'state.error';
    state.stageError = error || '';
    if (stateName !== 'canceled') toast(friendlyError(error));
  }
  state.running = false;
  renderStage();
  syncControls();
  loadRecent();
}

function friendlyError(error) {
  if (!error) return '';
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
  const id = state.jobId;
  const token = ++state.resultToken;
  let snap;
  try { snap = await api.job(id); } catch { return; }
  if (id !== state.jobId || token !== state.resultToken) return;
  const r = snap.result || {};
  state.jobGeneration = snap.generation ?? 0;
  state.result = r;
  const ident = r.identification || {};
  const notRestorable = r.not_restorable;

  const chips = [];
  const chip = (label, value, cls = '') => {
    chips.push(`<span class="chip ${cls}"><b>${escapeHtml(label)}</b> ${escapeHtml(value)}</span>`);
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

  $('previewWrap').hidden = !!notRestorable;
  $('downloadsWrap').hidden = !!notRestorable;
  let p = null;
  if (!notRestorable && r.main) {
    try {
      p = await api.preview(id);
    } catch { /* no preview */ }
  }
  if (id !== state.jobId || token !== state.resultToken) return;
  if (p) {
    $('previewName').textContent = p.name || '';
    $('previewTool').textContent = p.tool || '';
    $('previewVer').textContent = p.pyver || '';
    $('previewTrunc').hidden = !p.truncated;
    if (p.truncated) $('previewTrunc').textContent = t('preview.truncated');
    $('previewCode').innerHTML = highlightPython(p.source || t('preview.none'));
  } else {
    $('previewName').textContent = '';
    $('previewTool').textContent = '';
    $('previewVer').textContent = '';
    $('previewTrunc').hidden = true;
    $('previewCode').innerHTML = highlightPython(t('preview.none'));
  }
  $('btnCopy').disabled = !p?.source;
  $('previewTool').hidden = !p?.tool;
  $('previewVer').hidden = !p?.pyver;
  $('dlSource').disabled = !r.downloads?.source;
  $('dlUnpacked').disabled = !r.downloads?.unpacked;
  // 后端提示（cx_Freeze 请拖目录 zip / py2exe 主脚本原样保留 等）
  const notes = notRestorable ? ['nuitka_not_restorable'] : r.notes || [];
  const bar = $('notesBar');
  bar.innerHTML = '';
  bar.hidden = notes.length === 0;
  for (const n of notes) {
    const item = document.createElement('div');
    item.className = 'note-item';
    item.innerHTML = `<span class="i small">${iconSvg('info')}</span>` +
      `<span>${escapeHtml(t('note.' + n, undefined, n))}</span>`;
    bar.appendChild(item);
  }
  $('resultCard').hidden = false;
}

function hideResult() {
  ++state.resultToken;
  state.result = null;
  $('resultCard').hidden = true;
  $('dlSource').disabled = true;
  $('dlUnpacked').disabled = true;
}

/* ───────── 手动模式 / 工具箱 ───────── */
async function loadTools() {
  let data;
  try { data = await api.tools(); } catch { return; }
  state.tools = data;
  renderTools();
}

async function renderTools() {
  const data = state.tools;
  if (!data) return;
  const token = ++state.toolsRenderToken;

  // 工具箱 chips
  const chips = [];
  for (const d of data.decompilers || []) {
    chips.push(`<span class="chip ${d.available ? '' : 'bad'}">${t(d.label_key)} · ${d.available ? t('tools.ok') : t('tools.missing')}</span>`);
  }
  $('toolsChips').innerHTML = chips.join('');

  // 手动模式选项
  const us = $('selUnpacker');
  const ds = $('selDecompiler');
  const unpackerValue = us.value || '';
  const decompilerValue = ds.value || '';
  const addOption = (select, value, label) => {
    const opt = document.createElement('md-select-option');
    opt.setAttribute('value', value);
    opt.displayText = label;
    const headline = document.createElement('span');
    headline.slot = 'headline';
    headline.textContent = label;
    opt.appendChild(headline);
    opt.selected = value === (select === us ? unpackerValue : decompilerValue);
    select.appendChild(opt);
  };
  us.replaceChildren();
  addOption(us, '', t('manual.auto'));
  for (const u of data.unpackers || []) {
    if (!u.restorable || !u.available) continue;
    addOption(us, u.id, t(u.label_key));
  }
  ds.replaceChildren();
  addOption(ds, '', t('manual.pick'));
  for (const d of data.decompilers || []) {
    if (!d.available) continue;
    addOption(ds, d.id, t(d.label_key));
  }
  us.setAttribute('aria-label', t('manual.unpacker'));
  ds.setAttribute('aria-label', t('manual.decompiler'));
  syncControls();
  // M3 reads the initial selection before dynamically inserted options exist.
  // Select again after the menu's slot/update cycle to populate its field text.
  await Promise.all([us.updateComplete, ds.updateComplete]);
  if (token !== state.toolsRenderToken) return;
  us.value = unpackerValue;
  ds.value = decompilerValue;
}

function rerunManual() {
  if (busy()) return;
  if (!state.jobId) { toast(t('err.upload_first')); return; }
  const u = $('selUnpacker').value;
  const d = $('selDecompiler').value;
  if (!d) { toast(t('err.pick_tools')); return; }
  const opts = { mode: 'manual', decompiler: d };
  if (u) opts.unpacker = u;
  startJob(opts);
}

/* ───────── 最近任务（刷新/重开恢复） ───────── */
const STATE_KEYS = { uploaded: 'state.uploaded', running: 'state.running',
                     done: 'state.done', error: 'state.error', canceled: 'state.canceled' };

async function loadRecent() {
  const token = ++state.recentToken;
  let data;
  try { data = await api.jobs(); } catch { return; }
  if (token !== state.recentToken) return;
  const jobs = data.jobs || [];
  state.jobs = jobs;
  $('recentCard').hidden = jobs.length === 0;
  const list = $('recentList');
  list.innerHTML = '';
  for (const j of jobs.slice(0, 8)) {
    const row = document.createElement('div');
    row.className = 'recent-item';
    const time = new Date(j.created * 1000).toLocaleString(getLang() === 'zh' ? 'zh-CN' : 'en');
    const stateCls = j.state === 'done' ? 'ok' : (j.state === 'error' ? 'bad' : '');
    row.innerHTML =
      `<span class="recent-name">${escapeHtml(j.name)}</span>` +
      `<span class="badge ${stateCls}">${t(STATE_KEYS[j.state] || 'state.uploaded')}</span>` +
      `<span class="recent-time dim">${time}</span><span class="grow"></span>`;
    row.querySelector('.recent-name').title = j.name;
    if (j.origin === 'mcp') {
      const origin = document.createElement('span');
      origin.className = 'badge';
      origin.textContent = t('recent.mcp');
      row.insertBefore(origin, row.querySelector('.recent-time'));
    }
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
  syncControls();
  const selected = jobs.find((job) => job.id === state.jobId);
  if (!busy() && selected && Number.isInteger(selected.generation) && selected.generation !== state.jobGeneration) {
    await restoreJob(selected.id);
  } else if (!busy() && state.jobId && !selected) {
    clearFile();
  }
}

async function restoreJob(id) {
  if (busy()) return;
  state.restoring = true;
  syncControls();
  let snap;
  try { snap = await api.job(id); } catch (e) {
    state.restoring = false;
    syncControls();
    toast(String(e));
    return;
  }
  ++state.uploadToken;
  if (state.es) { state.es.close(); state.es = null; }
  state.jobId = id;
  state.jobGeneration = snap.generation ?? 0;
  state.file = { name: snap.name, size: 0 };
  $('fileName').textContent = snap.name;
  $('fileSize').textContent = '';
  $('filebar').hidden = false;
  hideResult();
  setProgressIdle();
  if (snap.state === 'running') {
    state.running = true;
    $('progressWrap').hidden = false;
    $('progress').setAttribute('indeterminate', '');
    state.stageKey = 'state.running';
    connectSSE();
  } else if (snap.state === 'done') {
    state.result = snap.result || {};
    await renderResult();
    $('progressWrap').hidden = false;
    $('progress').value = 1;
    $('stagePercent').textContent = '100%';
    state.stageKey = 'state.done';
  } else {
    $('progressWrap').hidden = false;
    state.stageKey = STATE_KEYS[snap.state] || 'state.error';
    state.stageError = snap.error || '';
    if (!snap.error) $('stageDetail').textContent = '';
  }
  state.restoring = false;
  renderStage();
  syncControls();
}

async function cleanupJob(id) {
  if (busy()) return;
  state.cleaning = true;
  syncControls();
  try {
    await api.cleanupJob(id);
  } catch (e) {
    toast(String(e));
    return;
  } finally {
    state.cleaning = false;
    syncControls();
  }
  toast(t('recent.cleaned'));
  if (state.jobId === id) clearFile();
  loadRecent();
}

async function cleanupAll() {
  if (busy()) return;
  state.cleaning = true;
  syncControls();
  toast(t('recent.cleaning'));
  let count = 0;
  try {
    const data = await api.jobs();
    for (const job of data.jobs || []) {
      if (job.state === 'running') continue;
      await api.cleanupJob(job.id);
      count++;
      if (state.jobId === job.id) clearFile();
    }
    toast(t('recent.cleaned_count', { count }));
  } catch (e) { toast(String(e)); }
  finally {
    state.cleaning = false;
    await loadRecent();
    syncControls();
  }
}

function escapeHtml(s) {
  return String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

/* ───────── 主题 / 语言 / 种子色 ───────── */
function renderSeedMenu() {
  const menu = $('seedSwatches');
  menu.innerHTML = '';
  for (const s of SEEDS) {
    const sw = document.createElement('md-icon-button');
    sw.className = 'seed-swatch' + (getSeed().toLowerCase() === s.color.toLowerCase() ? ' active' : '');
    const dot = document.createElement('span');
    dot.className = 'seed-dot';
    dot.style.background = s.color;
    sw.appendChild(dot);
    sw.setAttribute('aria-label', t('theme.color', { color: s.color }));
    sw.setAttribute('aria-pressed', String(getSeed().toLowerCase() === s.color.toLowerCase()));
    sw.addEventListener('click', () => {
      setSeed(s.color); renderSeedMenu(); $('seedMenu').hidden = true;
      $('btnSeed').setAttribute('aria-expanded', 'false');
      $('btnSeed').focus();
    });
    menu.appendChild(sw);
  }
}

function refreshThemeButton() {
  const mode = localStorage.getItem('pykc-theme') || 'auto';
  const icon = mode === 'light' ? 'light_mode' : mode === 'dark' ? 'dark_mode' : 'brightness_auto';
  $('btnTheme').querySelector('.i').innerHTML = iconSvg(icon);
  $('btnTheme').setAttribute('data-tip', `theme.${mode}`);
  applyStaticText();
}

function refreshLangButton() {
  $('langLabel').textContent = getLang() === 'zh' ? 'EN' : '中';
}

function refreshFooter() {
  $('foot').textContent = t('app.foot') + (state.version ? ' · v' + state.version : '');
}

/* ───────── 绑定 ───────── */
function wire() {
  const dz = $('dropzone');
  const input = $('fileInput');

  const browse = () => { if (!$('btnBrowse').disabled) input.click(); };
  $('btnBrowse').addEventListener('click', (e) => { e.stopPropagation(); browse(); });
  dz.addEventListener('click', browse);
  dz.addEventListener('keydown', (e) => {
    if (e.target === dz && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); browse(); }
  });
  input.addEventListener('change', () => { if (input.files[0]) setFile(input.files[0]); input.value = ''; });

  ['dragenter', 'dragover'].forEach((n) => dz.addEventListener(n, (e) => {
    e.preventDefault(); if (!$('btnBrowse').disabled) dz.classList.add('dragover');
  }));
  ['dragleave', 'drop'].forEach((n) => dz.addEventListener(n, (e) => {
    e.preventDefault(); dz.classList.remove('dragover');
  }));
  dz.addEventListener('drop', (e) => {
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) setFile(f);
  });

  $('btnClearFile').addEventListener('click', clearFile);
  $('btnRun').addEventListener('click', () => startJob({ mode: 'auto' }));
  $('btnCancel').addEventListener('click', async () => {
    if (!state.running || state.canceling) return;
    state.canceling = true;
    syncControls();
    try { await api.cancelJob(state.jobId); } catch (e) {
      state.canceling = false;
      syncControls();
      toast(String(e));
    }
  });
  $('btnRerun').addEventListener('click', rerunManual);
  $('btnCleanAll').addEventListener('click', cleanupAll);

  $('dlSource').addEventListener('click', () => {
    if (state.jobId) window.location.href = api.downloadUrl(state.jobId, 'source');
  });
  $('dlUnpacked').addEventListener('click', () => {
    if (state.jobId) window.location.href = api.downloadUrl(state.jobId, 'unpacked');
  });

  $('btnCopy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('previewCode').textContent); toast(t('preview.copied')); }
    catch { toast(t('preview.copy_failed')); }
  });
  $('btnCopyMcp').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('mcpUrl').textContent); toast(t('mcp.copied')); }
    catch { toast(t('preview.copy_failed')); }
  });

  $('btnTheme').addEventListener('click', () => { cycleThemeMode(); refreshThemeButton(); });
  $('btnSeed').addEventListener('click', () => {
    renderSeedMenu();
    $('seedMenu').hidden = !$('seedMenu').hidden;
    $('btnSeed').setAttribute('aria-expanded', String(!$('seedMenu').hidden));
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { $('seedMenu').hidden = true; $('btnSeed').setAttribute('aria-expanded', 'false'); }
  });
  document.addEventListener('click', (e) => {
    if (!$('seedMenu').hidden && !e.target.closest('.seed-menu') && !e.target.closest('#btnSeed')) {
      $('seedMenu').hidden = true;
      $('btnSeed').setAttribute('aria-expanded', 'false');
    }
  });

  $('btnLang').addEventListener('click', () => {
    setLang(getLang() === 'zh' ? 'en' : 'zh');
    applyStaticText();
    refreshLangButton();
    refreshThemeButton();
    renderStage();
    syncControls();
    renderTools();
    renderSeedMenu();
    refreshFooter();
    refreshBrandText();
    loadRecent();
    if (state.result && !$('resultCard').hidden) renderResult();
  });
}

/* ───────── 启动 ───────── */
async function boot() {
  hydrateIcons();
  initTheme();
  initBrand().catch(() => { /* static SVG remains available */ });
  refreshThemeButton();
  refreshLangButton();
  applyStaticText();
  wire();
  setProgressIdle();
  syncControls();
  refreshFooter();

  api.version().then((v) => {
    $('ver').textContent = 'v' + v.version;
    state.version = v.version;
    refreshFooter();
    if (v.mcp?.path === '/mcp') {
      $('mcpUrl').textContent = location.origin + v.mcp.path;
      $('mcpStatus').hidden = false;
    }
  }).catch(() => { /* 后端没起也不白屏 */ });
  loadTools();
  loadRecent();
  setInterval(() => {
    if (document.visibilityState === 'visible' && !busy() && !$('selUnpacker').open && !$('selDecompiler').open && !document.activeElement?.closest('#recentList')) {
      loadRecent();
    }
  }, 5000);
}

boot();
