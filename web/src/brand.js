// Original PyKC brand asset: one solid double-ended wrench, shared with favicon.
import { t } from './i18n/index.js';

const DEFAULTS = Object.freeze({ blue: '#3776AB', yellow: '#FFD43B', blend: 36, angle: 45 });
const STORAGE = 'pykc-brand';
let settings = { ...DEFAULTS };
let template;

function normalize(value) {
  const result = { ...DEFAULTS };
  for (const key of ['blue', 'yellow']) {
    if (/^#[\da-f]{6}$/i.test(value?.[key])) result[key] = value[key];
  }
  for (const [key, min, max] of [['blend', 0, 100], ['angle', 0, 180]]) {
    if (Number.isFinite(value?.[key])) result[key] = Math.max(min, Math.min(max, value[key]));
  }
  return result;
}

export function getBrand() { return { ...settings }; }

export function refreshBrandText() {
  document.getElementById('brandBlend').setAttribute('aria-label', t('brand.gradient'));
  document.getElementById('brandAngle').setAttribute('aria-label', t('brand.direction'));
}

function render() {
  if (!template) return;
  const stops = template.querySelectorAll('stop');
  stops[0].setAttribute('stop-color', settings.blue);
  stops[1].setAttribute('stop-color', settings.blue);
  stops[2].setAttribute('stop-color', settings.yellow);
  stops[3].setAttribute('stop-color', settings.yellow);
  stops[1].setAttribute('offset', String(.5 - settings.blend / 200));
  stops[2].setAttribute('offset', String(.5 + settings.blend / 200));
  template.querySelector('linearGradient').setAttribute('gradientTransform', `rotate(${settings.angle - 45} 32 32)`);
  const xml = new XMLSerializer().serializeToString(template);
  document.querySelectorAll('[data-brand-logo]').forEach((root, index) => {
    const clone = new DOMParser().parseFromString(xml.replaceAll('wrench', `pykcBrand${index}`), 'image/svg+xml').documentElement;
    root.replaceChildren(...Array.from(clone.childNodes));
  });
  document.querySelector('link[rel="icon"]').href = 'data:image/svg+xml,' + encodeURIComponent(xml);
  document.documentElement.style.setProperty('--brand-blue', settings.blue);
  document.documentElement.style.setProperty('--brand-yellow', settings.yellow);
  for (const [id, value] of [['brandBlue', settings.blue], ['brandYellow', settings.yellow],
    ['brandBlend', settings.blend], ['brandAngle', settings.angle]]) {
    document.getElementById(id).value = value;
  }
  document.getElementById('brandBlendValue').textContent = `${settings.blend}%`;
  document.getElementById('brandAngleValue').textContent = `${settings.angle}°`;
  refreshBrandText();
}

export function setBrand(value) {
  settings = normalize(value);
  localStorage.setItem(STORAGE, JSON.stringify(settings));
  render();
}

export async function initBrand() {
  try { settings = normalize(JSON.parse(localStorage.getItem(STORAGE))); } catch { /* use defaults */ }
  const response = await fetch(new URL('../logo.svg', import.meta.url));
  if (!response.ok) throw new Error('brand asset unavailable');
  template = new DOMParser().parseFromString(await response.text(), 'image/svg+xml').documentElement;
  render();
  for (const [key, id] of [['blue', 'brandBlue'], ['yellow', 'brandYellow'], ['blend', 'brandBlend'], ['angle', 'brandAngle']]) {
    document.getElementById(id).addEventListener('input', (event) => {
      setBrand({ ...settings, [key]: key === 'blue' || key === 'yellow' ? event.target.value : Number(event.target.value) });
    });
  }
  for (const name of ['Blue', 'Yellow']) {
    document.getElementById('btnBrand' + name).addEventListener('click', () => document.getElementById('brand' + name).click());
  }
  document.getElementById('btnBrandReset').addEventListener('click', () => setBrand(DEFAULTS));
}
