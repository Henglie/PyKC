// 轻量 Python 语法着色：单遍正则分词，无外部依赖。
// 超长文本（>300KB）直接转义返回，不为着色卡 UI。

const KEYWORDS = new Set([
  'False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await', 'break',
  'class', 'continue', 'def', 'del', 'elif', 'else', 'except', 'finally',
  'for', 'from', 'global', 'if', 'import', 'in', 'is', 'lambda', 'nonlocal',
  'not', 'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield',
  'match', 'case',
]);
const BUILTINS = new Set([
  'abs', 'all', 'any', 'bin', 'bool', 'bytes', 'callable', 'chr', 'dict',
  'dir', 'divmod', 'enumerate', 'eval', 'filter', 'float', 'format', 'getattr',
  'hasattr', 'hash', 'hex', 'id', 'input', 'int', 'isinstance', 'issubclass',
  'iter', 'len', 'list', 'map', 'max', 'min', 'next', 'object', 'oct', 'open',
  'ord', 'pow', 'print', 'range', 'repr', 'reversed', 'round', 'set',
  'setattr', 'slice', 'sorted', 'str', 'sum', 'super', 'tuple', 'type',
  'vars', 'zip',
]);

const esc = (s) => s
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;');

// 分词次序重要：注释 > 三引号串 > 串/字节串 > 数字 > 标识符
const TOKEN = new RegExp([
  '(#[^\\n]*)',
  '([rbuRBU]*"""[\\s\\S]*?"""|[rbuRBU]*\'\'\'[\\s\\S]*?\'\'\')',
  '([rbfRBF]*"(?:\\\\.|[^"\\\\\\n])*"|[rbfRBF]*\'(?:\\\\.|[^\'\\\\\\n])*\')',
  '(\\b\\d[\\d_]*(?:\\.\\d[\\d_]*)?(?:[eE][+-]?\\d+)?\\b)',
  '([A-Za-z_][A-Za-z0-9_]*)',
].join('|'), 'g');

export function highlightPython(src) {
  if (!src) return '';
  if (src.length > 300000) return esc(src);
  let out = '';
  let last = 0;
  for (const m of src.matchAll(TOKEN)) {
    const idx = m.index;
    out += esc(src.slice(last, idx));
    const [full, comment, tstr, string, number, ident] = m;
    if (comment) out += `<span class="tok-c">${esc(full)}</span>`;
    else if (tstr || string) out += `<span class="tok-s">${esc(full)}</span>`;
    else if (number) out += `<span class="tok-n">${esc(full)}</span>`;
    else if (ident) {
      if (KEYWORDS.has(ident)) out += `<span class="tok-k">${esc(full)}</span>`;
      else if (BUILTINS.has(ident)) out += `<span class="tok-b">${esc(full)}</span>`;
      else out += esc(full);
    }
    last = idx + full.length;
  }
  out += esc(src.slice(last));
  return out;
}
