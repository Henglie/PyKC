// i18n：zh/en 双语，localStorage 记忆，html lang 同步
import zh from './zh.js';
import en from './en.js';

const TABLES = { zh, en };
let lang = localStorage.getItem('pykc-lang')
  || (navigator.language && navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en');
if (!TABLES[lang]) lang = 'zh';

export function t(key, params, fallback) {
  let s = (TABLES[lang] && TABLES[lang][key]) ?? zh[key];
  if (s === undefined) {
    s = fallback !== undefined ? fallback : key;
  }
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      s = s.replaceAll(`{${k}}`, String(v));
    }
  }
  return s;
}

export function getLang() { return lang; }

export function setLang(next) {
  if (!TABLES[next]) return;
  lang = next;
  localStorage.setItem('pykc-lang', lang);
  document.documentElement.lang = next === 'zh' ? 'zh-CN' : 'en';
}

export function applyStaticText() {
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.documentElement.dir = 'ltr';
  document.title = t('app.title') + ' · PyKC';
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.getAttribute('data-i18n'));
  });
  document.querySelectorAll('[data-tip]').forEach((el) => {
    const text = t(el.getAttribute('data-tip'));
    el.setAttribute('data-tip-text', text);
    el.setAttribute('aria-label', text);
  });
  document.querySelectorAll('[data-aria]').forEach((el) => {
    el.setAttribute('aria-label', t(el.getAttribute('data-aria')));
  });
}

export function initLang(onChange) {
  setLang(lang);
  applyStaticText();
  return () => onChange(lang);
}
