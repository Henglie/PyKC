// M3 动态取色：官方 material-color-utilities 本地计算，零外发。
// 种子色默认 Python 蓝 #3776AB；tertiary 族恒定注入 Python 黄 #FFD43B。
import * as mcu from '../third_party/material-color-utilities/index.js';

export const PY_BLUE = '#3776AB';
export const PY_YELLOW = '#FFD43B';

export const SEEDS = [
  { id: 'py-blue', color: PY_BLUE },
  { id: 'py-sky', color: '#4B8BBE' },
  { id: 'py-dark-blue', color: '#306998' },
  { id: 'py-gold', color: PY_YELLOW },
];

// @material/web 用到的全部 sys 颜色 token（camelCase → --md-sys-color-kebab）
const TOKENS = [
  'primary', 'onPrimary', 'primaryContainer', 'onPrimaryContainer',
  'secondary', 'onSecondary', 'secondaryContainer', 'onSecondaryContainer',
  'tertiary', 'onTertiary', 'tertiaryContainer', 'onTertiaryContainer',
  'error', 'onError', 'errorContainer', 'onErrorContainer',
  'background', 'onBackground',
  'surface', 'onSurface', 'surfaceVariant', 'onSurfaceVariant',
  'surfaceDim', 'surfaceBright',
  'surfaceContainerLowest', 'surfaceContainerLow', 'surfaceContainer',
  'surfaceContainerHigh', 'surfaceContainerHighest',
  'outline', 'outlineVariant', 'shadow', 'scrim',
  'inverseSurface', 'inverseOnSurface', 'inversePrimary', 'surfaceTint',
];

let themeMode = localStorage.getItem('pykc-theme') || 'auto'; // auto|light|dark
let seedColor = localStorage.getItem('pykc-seed') || PY_BLUE;
if (!['auto', 'light', 'dark'].includes(themeMode)) themeMode = 'auto';
if (!/^#[0-9a-f]{6}$/i.test(seedColor)) seedColor = PY_BLUE;
let media = null;

function buildScheme(hex, dark) {
  // 0.4.x 动态方案 API：SchemeTonalSpot（M3 默认变体），token 直接 scheme.primary 取 argb
  return new mcu.SchemeTonalSpot(mcu.Hct.fromInt(mcu.argbFromHex(hex)), dark, 0.0);
}

function kebab(name) {
  return name.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase());
}

function applyScheme(scheme, yellowScheme) {
  const root = document.documentElement;
  for (const tok of TOKENS) {
    if (scheme[tok] === undefined || scheme[tok] === null) continue;
    root.style.setProperty(`--md-sys-color-${kebab(tok)}`, mcu.hexFromArgb(scheme[tok]));
  }
  // Python 黄接管 tertiary 族（品牌双色）
  if (yellowScheme) {
    for (const tok of ['tertiary', 'onTertiary', 'tertiaryContainer', 'onTertiaryContainer']) {
      if (yellowScheme[tok] !== undefined) {
        root.style.setProperty(`--md-sys-color-${kebab(tok)}`, mcu.hexFromArgb(yellowScheme[tok]));
      }
    }
  }
}

function render() {
  const effective = themeMode === 'auto'
    ? (media && media.matches ? 'dark' : 'light')
    : themeMode;
  document.documentElement.dataset.theme = effective;
  document.documentElement.style.colorScheme = effective;
  const scheme = buildScheme(seedColor, effective === 'dark');
  const yellow = buildScheme(PY_YELLOW, effective === 'dark');
  applyScheme(scheme, yellow);
}

export function initTheme() {
  media = window.matchMedia('(prefers-color-scheme: dark)');
  media.addEventListener('change', () => { if (themeMode === 'auto') render(); });
  render();
}

export function getThemeMode() { return themeMode; }

export function cycleThemeMode() {
  const order = ['auto', 'light', 'dark'];
  themeMode = order[(order.indexOf(themeMode) + 1) % order.length];
  localStorage.setItem('pykc-theme', themeMode);
  render();
  return themeMode;
}

export function setSeed(color) {
  seedColor = color;
  localStorage.setItem('pykc-seed', color);
  render();
}

export function getSeed() { return seedColor; }
