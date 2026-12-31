// qbank-renderer.test.mjs —— 自定义题库离线富文本渲染器与 JSONL v2 契约测试（node:test + 真实 KaTeX）。
// 运行：node --test plugins/qbank-renderer.test.mjs（在 站点/ 下）
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import katex from 'katex';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const TOOL_JS_PATH = path.join(HERE, '../node_modules/qbank-search/dist/tool.js');
const CUSTOM_FRAG_PATH = path.join(HERE, '../tool/自定义题库/fragment.html');
const CUSTOM_LABOR_BANK_PATH = path.join(HERE, '../tool/自定义题库/banks/labor.jsonl');

function decodeHtmlEntities(s) {
  return s
    .replaceAll('&amp;', '&')
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>')
    .replaceAll('&quot;', '"')
    .replaceAll('&#39;', "'");
}

function createFakeDom() {
  class FakeNode {
    constructor(nodeType, tagName = '') {
      this.nodeType = nodeType;
      this.tagName = tagName.toUpperCase();
      this.children = [];
      this.attrs = new Map();
      this.listeners = new Map();
      this.className = '';
      this._text = '';
      this.hidden = false;
      this.open = false;
      this.value = '';
      this.dataset = {};
      this.classList = {
        _set: () => new Set(this.className.split(/\s+/).filter(Boolean)),
        add: (...cls) => {
          const s = this.classList._set();
          for (const c of cls) if (c) s.add(c);
          this.className = [...s].join(' ');
        },
        remove: (...cls) => {
          const s = this.classList._set();
          for (const c of cls) s.delete(c);
          this.className = [...s].join(' ');
        },
        toggle: (c, force) => {
          const s = this.classList._set();
          const want = force === undefined ? !s.has(c) : Boolean(force);
          if (want) s.add(c);
          else s.delete(c);
          this.className = [...s].join(' ');
          return want;
        },
        contains: (c) => this.classList._set().has(c),
      };
    }
    set textContent(v) {
      this._text = String(v ?? '');
      this.children = [];
    }
    get textContent() {
      if (this.children.length === 0) return this._text;
      return this.children.map((c) => c.textContent).join('');
    }
    remove() {
      if (this.parentElement && Array.isArray(this.parentElement.children)) {
        const idx = this.parentElement.children.indexOf(this);
        if (idx !== -1) this.parentElement.children.splice(idx, 1);
      }
    }
    appendChild(child) {
      if (child && child.nodeType === 11) {
        for (const c of child.children) {
          c.parentElement = this;
          this.children.push(c);
        }
        child.children = [];
        return child;
      }
      if (child) child.parentElement = this;
      this.children.push(child);
      return child;
    }
    replaceChildren(...nodes) {
      this.children = [];
      this._text = '';
      for (const n of nodes) this.appendChild(n);
    }
    setAttribute(k, v) {
      this.attrs.set(k, String(v));
      if (k === 'class') this.className = String(v);
    }
    getAttribute(k) {
      return this.attrs.has(k) ? this.attrs.get(k) : null;
    }
    removeAttribute(k) {
      this.attrs.delete(k);
    }
    addEventListener(ev, fn) {
      if (!this.listeners.has(ev)) this.listeners.set(ev, []);
      this.listeners.get(ev).push(fn);
    }
    click() {
      for (const fn of this.listeners.get('click') || []) fn({ target: this });
    }
    focus() {}
    select() {}
    showModal() {
      this.open = true;
    }
    close() {
      this.open = false;
    }
    querySelectorAll(pred) {
      const matchFn = typeof pred === 'function'
        ? pred
        : (n) => {
          if (pred === '.card') return n.classList.contains('card');
          const m = /^details\[data-panel="([^"]+)"\]$/.exec(pred);
          if (m) return n.tagName === 'DETAILS' && n.getAttribute('data-panel') === m[1];
          return false;
        };
      const out = [];
      const visit = (node) => {
        if (node.nodeType === 1 && matchFn(node)) out.push(node);
        for (const c of node.children) visit(c);
      };
      visit(this);
      return out;
    }
    toggleOpen(val) {
      this.open = Boolean(val);
      for (const fn of this.listeners.get('toggle') || []) fn({ target: this });
    }
    findByClass(cls) {
      return this.querySelectorAll((n) => n.classList.contains(cls));
    }
    findByTag(tag) {
      const t = tag.toUpperCase();
      return this.querySelectorAll((n) => n.tagName === t);
    }
  }

  const byId = new Map();
  const makeEl = (tag, id = '') => {
    const el = new FakeNode(1, tag);
    if (id) {
      el.id = id;
      byId.set(id, el);
    }
    return el;
  };

  const rootEl = makeEl('div');
  rootEl.dataset.bankMode = 'custom';
  rootEl.dataset.srcParam = 'off';
  rootEl.dataset.urlForm = 'off';
  rootEl.dataset.catalog = 'off';
  rootEl.dataset.siteSearchHint = 'on';
  for (const [id, tag] of [
    ['bank-title', 'h1'],
    ['bank-subtitle', 'p'],
    ['search-form', 'form'],
    ['query', 'input'],
    ['clear-btn', 'button'],
    ['mode', 'select'],
    ['type-chips', 'div'],
    ['display-chips', 'div'],
    ['results-heading', 'h2'],
    ['status-bar', 'span'],
    ['live-region', 'span'],
    ['results', 'div'],
    ['load-more-btn', 'button'],
    ['import-btn', 'button'],
    ['builtin-bank-select', 'select'],
    ['download-bank-btn', 'button'],
    ['export-anki-btn', 'button'],
    ['reset-btn', 'button'],
    ['file-input', 'input'],
    ['drop-overlay', 'div'],
    ['jsonl-spec', 'details'],
    ['jsonl-example', 'code'],
    ['copy-example-btn', 'button'],
    ['download-example-btn', 'button'],
    ['fig-lightbox', 'dialog'],
    ['fig-lightbox-img', 'img'],
    ['fig-lightbox-caption', 'span'],
    ['fig-lightbox-close', 'button'],
    ['toast', 'div'],
  ]) {
    makeEl(tag, id);
  }
  const selectWrap = makeEl('label');
  selectWrap.className = 'builtin-select-wrap';
  selectWrap.hidden = true;
  selectWrap.appendChild(byId.get('builtin-bank-select'));
  byId.get('builtin-bank-select').parentElement = selectWrap;
  byId.get('builtin-bank-select').closest = (sel) => (sel === '.builtin-select-wrap' ? selectWrap : null);
  byId.get('mode').value = 'all';

  const document = {
    title: '自定义题库 | S26-1_202609',
    body: makeEl('body'),
    activeElement: null,
    createElement: (tag) => new FakeNode(1, tag),
    createTextNode: (text) => {
      const t = new FakeNode(3);
      t._text = String(text ?? '');
      return t;
    },
    createDocumentFragment: () => new FakeNode(11),
    getElementById: (id) => byId.get(id) ?? null,
    querySelector: (sel) => (sel === '.shirone-tool-qsearch' ? rootEl : null),
    addEventListener: () => {},
  };

  return { document, byId, FakeNode };
}

function loadToolRuntime(opts = {}) {
  const { document, byId } = createFakeDom();
  if (opts.builtinBanks) {
    const manifestEl = document.createElement('script');
    manifestEl.id = 'builtin-banks';
    manifestEl.textContent = JSON.stringify(opts.builtinBanks);
    const origGet = document.getElementById;
    document.getElementById = (id) => (id === 'builtin-banks' ? manifestEl : origGet(id));
  }
  const realKatexStub = {
    render(tex, el, renderOpts) {
      const html = katex.renderToString(tex, renderOpts);
      el._katexHtml = html;
      el._katexTex = tex;
      el._katexOpts = renderOpts;
      el.textContent = `[KATEX:${tex}]`;
    },
  };
  let fileReaderPayload = '';
  class MockFileReader {
    readAsText() {
      this.result = fileReaderPayload;
      if (this.onload) this.onload();
    }
  }
  const downloads = [];
  const origAppend = document.body.appendChild.bind(document.body);
  document.body.appendChild = (el) => {
    if (el && el.tagName === 'A' && el.download) {
      downloads.push({ filename: el.download, blob: lastBlob });
    }
    return origAppend(el);
  };
  let lastBlob = null;
  class CapturingBlob extends Blob {
    constructor(parts, blobOpts) {
      super(parts, blobOpts);
      lastBlob = parts.join('');
    }
  }
  const origCreateElement = document.createElement;
  document.createElement = (tag) => {
    const el = origCreateElement(tag);
    el.remove = () => {};
    return el;
  };
  const storage = new Map();
  const localStorageStub = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => { storage.set(k, String(v)); },
  };
  const src = fs.readFileSync(TOOL_JS_PATH, 'utf8');
  const zhMessages = JSON.parse(
    fs.readFileSync(path.join(HERE, '../node_modules/qbank-search/locales/zh-CN.json'), 'utf8'),
  );
  const ctx = vm.createContext({
    document,
    QBANK_SEARCH_LOCALE: { lang: 'zh-CN', messages: zhMessages },
    window: {
      setTimeout: () => 0,
      addEventListener: () => {},
      location: { href: opts.href || 'http://127.0.0.1:8899/工具包/自定义题库/', search: opts.search || '' },
      history: { replaceState: () => {} },
    },
    globalThis: null,
    localStorage: opts.localStorage || localStorageStub,
    katex: realKatexStub,
    fetch: opts.fetch,
    HTMLElement: function HTMLElement() {},
    FileReader: MockFileReader,
    Blob: CapturingBlob,
    URL: class MockURL extends URL {
      static createObjectURL() { return 'blob:mock'; }
      static revokeObjectURL() {}
    },
    URLSearchParams,
    navigator: {},
    setTimeout,
    clearTimeout,
    console,
    Math,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Set,
    Map,
    JSON,
    RegExp,
    Error,
    TypeError,
    RangeError,
  });
  ctx.globalThis = ctx;
  vm.runInContext(src, ctx);

  const importJsonl = (name, text) => {
    fileReaderPayload = text;
    const fi = byId.get('file-input');
    fi.files = [{ name, size: Buffer.byteLength(text, 'utf8') }];
    for (const fn of fi.listeners.get('change') || []) fn();
  };

  const setQuery = (q, mode = 'all') => {
    byId.get('mode').value = mode;
    for (const fn of byId.get('mode').listeners.get('change') || []) fn();
    byId.get('query').value = q;
    for (const fn of byId.get('query').listeners.get('input') || []) fn();
  };

  const selectBuiltin = async (id) => {
    const sel = byId.get('builtin-bank-select');
    sel.value = id;
    for (const fn of sel.listeners.get('change') || []) fn();
    await new Promise((r) => setImmediate(r));
    await new Promise((r) => setImmediate(r));
  };

  return { byId, importJsonl, setQuery, selectBuiltin, storage, downloads };
}

test('tool.js 不含 innerHTML / outerHTML / insertAdjacentHTML 字符串注入', () => {
  const src = fs.readFileSync(TOOL_JS_PATH, 'utf8');
  const hits = [...src.matchAll(/\.innerHTML\s*=[^\n;]*|\.outerHTML\s*=[^\n;]*|insertAdjacentHTML\s*\([^\n)]*\)/g)]
    .map((m) => m[0].trim());
  // 1.0.0 起 applySearchI18n 对 [data-i18n-html] 键写入受控语言包文案，仅允许这一处
  assert.deepEqual(hits, ['.innerHTML = t(key)']);
  assert.doesNotMatch(src, /\.style\.\w+\s*=/);
});

test('自定义题库 fragment.html 内嵌示例 JSONL 可直接解析，且真实 KaTeX 可无错渲染矩阵与电路 SVG', () => {
  const frag = fs.readFileSync(CUSTOM_FRAG_PATH, 'utf8');
  const m = /<code id="jsonl-example">([\s\S]*?)<\/code>/.exec(frag);
  assert.ok(m, '缺少 #jsonl-example');
  const sampleJsonl = decodeHtmlEntities(m[1]).trim();
  assert.ok(sampleJsonl.split('\n').length >= 3);

  const { byId, importJsonl } = loadToolRuntime();
  importJsonl('demo.jsonl', sampleJsonl);

  const results = byId.get('results');
  const cards = results.findByClass('card');
  assert.equal(cards.length, 6, '示例 6 种题型应全部渲染为卡片');

  // Card 1: matrix pmatrix rendered by real KaTeX (no katex-error)
  const mathDisplays = cards[0].findByClass('qbank-math-display');
  assert.equal(mathDisplays.length, 1, '第 1 题应渲染块级矩阵公式');
  assert.match(mathDisplays[0]._katexHtml, /mtable/, 'KaTeX 应渲染出矩阵表格结构');
  assert.doesNotMatch(mathDisplays[0]._katexHtml, /katex-error/, '矩阵渲染不应报错');
  assert.equal(mathDisplays[0]._katexOpts.trust, false, 'KaTeX 必须关闭 trust 防 XSS');
  assert.equal(cards[0].findByClass('qbank-panel-hint').length, 1, '第 1 题应包含折叠提示');
  assert.equal(cards[0].findByClass('qbank-panel-answer').length, 1, '第 1 题应包含折叠答案');
  assert.equal(cards[0].findByClass('qbank-panel-solution').length, 1, '第 1 题应包含折叠解析');
  assert.equal(cards[0].findByClass('qbank-panel-review').length, 1, '第 1 题应包含折叠复盘');
  assert.equal(cards[0].findByClass('qbank-source').length, 1, '第 1 题应显示来源');

  // Card 6: subjective calc + SVG circuit diagram + lightbox click
  const figs = cards[5].findByClass('qbank-figure');
  assert.equal(figs.length, 1, 'calc 示例题应渲染电路图 figure');
  const imgs = figs[0].findByTag('img');
  assert.equal(imgs.length, 1);
  assert.match(imgs[0].src, /^data:image\/svg\+xml;charset=utf-8,/);
  imgs[0].click();
  assert.equal(byId.get('fig-lightbox').open, true, '点击电路图应打开放大预览');
  // Builtin classes reused from shirone-reader + accessible table wrapper
  assert.ok(mathDisplays[0].classList.contains('katex-scroll-container'), '应复用 .katex-scroll-container');
  assert.equal(cards[0].findByClass('m3-disclosure').length, 4, '提示/答案/解析/复盘应均复用 .m3-disclosure');
  assert.match(frag, /<dialog[^>]*closedby="any"/, '灯箱应使用原生 closedby="any" light-dismiss');
  assert.match(frag, /<form method="dialog"/, '灯箱关闭应复用原生 form method="dialog"');
});

test('劳动教育题库 170 题真实导入后零报错且计数正确', () => {
  const bank = fs.readFileSync(CUSTOM_LABOR_BANK_PATH, 'utf8');
  const { byId, importJsonl } = loadToolRuntime();
  importJsonl('labor.jsonl', bank);
  assert.match(byId.get('bank-subtitle').textContent, /共 170 题/);
  assert.match(byId.get('status-bar').textContent, /浏览模式：共 170 题/);
});

test('安全拦截、base64 防检索污染、表格行列式管道、代码块与货币保护、公式命中高亮', () => {
  const badSvgB64 = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"></svg>').toString('base64');
  const lines = [
    JSON.stringify({
      id: 'sec-1',
      type: 'short',
      question: [
        '![安全WebP](data:image/webp;base64,UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQ//73v/+BiOh/AAA=)',
        '![恶意JS](javascript:alert(1))',
        '![恶意HTML](data:text/html,<script>alert(1)</script>)',
        '![相对电路图](../../课程总览/电路原理/作业/figures/fig-1.1.webp)',
        `![内联SVG](data:image/svg+xml;base64,${badSvgB64})`,
      ].join('\n'),
      answer: '见解析',
      category: '安全测试',
    }),
    JSON.stringify({
      id: 'tbl-1',
      type: 'fill',
      question: '售价 $5 和 $10 对比：\n| 表达式 | 含义 |\n| :--- | ---: |\n| $|A|$ | 行列式 |\n| `a|b` | 代码 |\n\n```verilog\nassign y = $time & a;\n```',
      answer: '$\\begin{vmatrix}1&2\\\\3&4\\end{vmatrix}=-2$',
      altAnswers: ['-2'],
      category: '渲染测试',
      tags: ['行列式', '表格'],
      explanation: '按主副对角线相减：$$1\\cdot 4 - 2\\cdot 3 = -2$$',
      source: 'test/tbl-1',
    }),
  ].join('\n');

  const { byId, importJsonl, setQuery } = loadToolRuntime();
  importJsonl('edge.jsonl', lines);

  const cards = byId.get('results').findByClass('card');
  assert.equal(cards.length, 2);

  // Security: only 3 safe images kept, 2 dangerous URLs blocked
  assert.equal(cards[0].findByTag('img').length, 3);
  assert.equal(cards[0].findByClass('qbank-img-blocked').length, 2);

  // Table with determinant $|A|$ must stay 2 columns per row and reuse site scroll container
  const tableWraps = cards[1].findByClass('table-scroll-container');
  assert.equal(tableWraps.length, 1, '表格应复用 .table-scroll-container');
  assert.ok(tableWraps[0].classList.contains('t-matrix'));
  assert.equal(tableWraps[0].getAttribute('role'), 'region');
  assert.equal(tableWraps[0].getAttribute('tabindex'), '0');
  const tables = cards[1].findByClass('qbank-table');
  assert.equal(tables.length, 1);
  const rows = tables[0].findByTag('tr');
  assert.equal(rows.length, 3);
  assert.equal(rows[1].findByTag('td').length, 2, '含 $|A|$ 的单元格不得被误劈成 3 列');
  assert.equal(rows[2].findByTag('td').length, 2, '含 `a|b` 的单元格不得被误劈成 3 列');

  // Fenced code block must NOT parse $time as math
  const codes = cards[1].findByClass('qbank-code');
  assert.equal(codes.length, 1);
  assert.equal(codes[0].findByClass('qbank-math-inline').length, 0);

  // Currency "$5 和 $10" must NOT be parsed as math
  const paras = cards[1].findByClass('qbank-rich-p');
  assert.equal(paras[0].findByClass('qbank-math-inline').length, 0, '货币 $5 和 $10 不得被误判为公式');

  // Base64 payload must NOT pollute search
  setQuery('UklGRh4AAABXRUJQ');
  assert.equal(byId.get('results').findByClass('card').length, 0, 'base64 载荷不得命中检索');

  // Searching inside raw TeX highlights math container instead of corrupting TeX
  setQuery('vmatrix');
  const hitCards = byId.get('results').findByClass('card');
  assert.equal(hitCards.length, 1);
  assert.ok(hitCards[0].findByClass('qbank-math-hit').length >= 1, '公式命中应给容器加 qbank-math-hit');
});

test('内置题库选择器按需 fetch 外置 .jsonl.txt 与内存缓存', async () => {
  const laborRaw = fs.readFileSync(CUSTOM_LABOR_BANK_PATH, 'utf8');

  let fetchCalls = 0;
  const manifest = [
    {
      id: 'labor',
      label: '劳动教育题库',
      url: '../../machine/banks/labor.jsonl.txt?v=0123456789',
      downloadName: 'labor.jsonl',
      count: 170,
      bytes: Buffer.byteLength(laborRaw, 'utf8'),
      note: '内置离线题库（按需加载）',
    },
  ];
  const { byId, selectBuiltin } = loadToolRuntime({
    builtinBanks: manifest,
    fetch: async (url) => {
      fetchCalls += 1;
      assert.equal(url, manifest[0].url);
      return { ok: true, status: 200, text: async () => laborRaw };
    },
  });

  const sel = byId.get('builtin-bank-select');
  assert.equal(sel.parentElement.hidden, false, '有内置题库时应显示下拉选择器');
  assert.equal(sel.children.length, 2, '下拉应包含占位项与劳动教育题库');
  assert.match(sel.children[1].textContent, /劳动教育题库（170 题）/);

  // First load fetches once; page H1 stays "自定义题库" and dropdown reflects active bank
  await selectBuiltin('labor');
  assert.equal(fetchCalls, 1);
  assert.equal(byId.get('bank-title').textContent, '自定义题库', '切换内置题库不得篡改页面 H1');
  assert.equal(sel.value, 'labor', '下拉框应显示当前内置题库');
  assert.match(byId.get('bank-subtitle').textContent, /共 170 题/);
  assert.equal(byId.get('download-bank-btn').hidden, false, '加载后应显示下载按钮');

  // Clear and switch back: uses memory cache (no duplicate fetch) and resets display toggles to OFF
  const ansToggle = byId.get('display-chips').findByTag('button')[0];
  ansToggle.click();
  assert.equal(ansToggle.getAttribute('aria-pressed'), 'true');
  await selectBuiltin('');
  assert.equal(byId.get('download-bank-btn').hidden, true);
  await selectBuiltin('labor');
  assert.equal(fetchCalls, 1, '再次切换同一内置题库应命中内存缓存');
  const ansToggleAfter = byId.get('display-chips').findByTag('button')[0];
  assert.equal(ansToggleAfter.getAttribute('aria-pressed'), 'false', '切换题库后必须清空全部显示开关');
  assert.equal(byId.get('results').findByClass('card')[0].classList.contains('answer-revealed'), false);

  // Custom local import shows "自定义" option in the dropdown while H1 stays "自定义题库"
  const { byId: b2, importJsonl: imp2 } = loadToolRuntime({
    builtinBanks: manifest,
    fetch: async () => ({ ok: true, status: 200, text: async () => laborRaw }),
  });
  imp2('my-notes.jsonl', laborRaw);
  assert.equal(b2.get('bank-title').textContent, '自定义题库');
  assert.equal(b2.get('builtin-bank-select').value, '__custom__');
  const customOpt = b2.get('builtin-bank-select').children.find((o) => o.value === '__custom__');
  assert.ok(customOpt, '导入本地文件时下拉应出现「自定义」选项');
  assert.equal(customOpt.textContent, '自定义');
  assert.match(b2.get('bank-subtitle').textContent, /本地导入：my-notes\.jsonl/);
});

test('工程数学备考题库 213 题真实导入 tool.js 零报错且覆盖矩阵/公式/主客观题型', () => {
  const emathPath = path.join(HERE, '../tool/自定义题库/banks/engineering-math.jsonl');
  const raw = fs.readFileSync(emathPath, 'utf8');
  const { byId, importJsonl, storage } = loadToolRuntime();
  importJsonl('engineering-math.jsonl', raw);
  const subtitle = byId.get('bank-subtitle').textContent;
  assert.match(subtitle, /共 213 题/);
  assert.match(subtitle, /单选 35/);
  assert.match(subtitle, /填空 38/);
  assert.match(subtitle, /计算 121/);
  assert.match(subtitle, /简答 19/);
  const cards = byId.get('results').findByClass('card');
  assert.equal(cards.length, 50, '默认分页应渲染前 50 题');
  for (const card of cards) {
    assert.equal(card.classList.contains('answer-revealed'), false, '默认必须隐藏答案');
    for (const d of card.findByTag('details')) {
      assert.equal(d.open, false, '默认提示/答案/解析/复盘必须全部收起');
    }
    for (const m of card.findByClass('qbank-math-display')) {
      assert.doesNotMatch(m._katexHtml || '', /katex-error/, '块级矩阵/公式不得渲染报错');
    }
  }

  // 4 display control chips appear for engineering-math (hint / answer / solution / review) + answer-sheet action
  const displayBtns = byId.get('display-chips').findByTag('button');
  assert.deepEqual(
    displayBtns.map((b) => b.getAttribute('data-display-key')).filter(Boolean),
    ['hint', 'answer', 'solution', 'review'],
  );
  assert.ok(displayBtns.some((b) => b.getAttribute('data-action') === 'answer-sheet'), 'qbank-search 0.3.2 应提供汇总答案按钮');
  // Global toggle reveals answers across cards and persists to localStorage
  const ansBtn = displayBtns.find((b) => b.getAttribute('data-display-key') === 'answer');
  ansBtn.click();
  assert.equal(ansBtn.getAttribute('aria-pressed'), 'true');
  assert.equal(cards[0].classList.contains('answer-revealed'), true);
  assert.equal(JSON.parse(storage.get('qbank-display-prefs')).answer, true);

  // Toggle back off, then reveal a single card independently via <details toggle>
  ansBtn.click();
  assert.equal(cards[0].classList.contains('answer-revealed'), false);
  assert.equal(cards[1].classList.contains('answer-revealed'), false);
  const firstAnsPanel = cards[0].findByClass('qbank-panel-answer')[0];
  firstAnsPanel.toggleOpen(true);
  assert.equal(cards[0].classList.contains('answer-revealed'), true);
  assert.equal(cards[1].classList.contains('answer-revealed'), false);
});

test('劳动教育题库仅显示「答案」开关（无提示/解析/复盘时不冗余展示）', () => {
  const bank = fs.readFileSync(CUSTOM_LABOR_BANK_PATH, 'utf8');
  const { byId, importJsonl } = loadToolRuntime();
  importJsonl('labor.jsonl', bank);
  const displayBtns = byId.get('display-chips').findByTag('button');
  assert.deepEqual(displayBtns.map((b) => b.getAttribute('data-display-key')).filter(Boolean), ['answer']);
  assert.ok(displayBtns.some((b) => b.getAttribute('data-action') === 'answer-sheet'), '应保留汇总答案按钮');
  assert.equal(displayBtns[0].textContent, '答案');
  const card0 = byId.get('results').findByClass('card')[0];
  assert.equal(card0.findByClass('m3-disclosure__indicator').length, 1, '应复用 .m3-disclosure__indicator 三角指示器');
  assert.equal(card0.findByClass('m3-disclosure__title')[0].textContent, '答案', '不得带「查看」前缀');
  assert.equal(card0.findByClass('answer-line').length, 0, '答案折叠栏内不得再套重复的 .answer-line 盒与「答案」标签');
});

function validateKatexInText(bankName, id, field, text, errors) {
  const s = String(text ?? '');
  if (/\{#sym-|:::collapse|\]\(\.\.?\/[^)]+\)/.test(s)) {
    errors.push(`${bankName}/${id}.${field}: 含残留站点标记或相对链接`);
  }
  const cleaned = s.replace(/```[\s\S]*?```/g, '').replace(/`[^`]*`/g, '');
  const checkOne = (tex, displayMode) => {
    try {
      katex.renderToString(tex.trim(), { displayMode, throwOnError: true, trust: false, strict: 'ignore' });
    } catch (err) {
      errors.push(`${bankName}/${id}.${field}: KaTeX 报错 (${err.message}) -> ${tex.trim().slice(0, 80)}`);
    }
  };
  let rest = cleaned.replace(/\$\$([\s\S]*?)\$\$/g, (_, tex) => { checkOne(tex, true); return ' '; });
  rest = rest.replace(/\\\[([\s\S]*?)\\\]/g, (_, tex) => { checkOne(tex, true); return ' '; });
  rest.replace(/(?<!\\)\$([^$]+?)(?<!\\)\$/g, (_, tex) => { checkOne(tex, false); return ' '; });
}

function checkSubjectiveAnswer(bankName, rec, errors) {
  const ans = String(rec.answer).trim();
  if (ans === String(rec.explanation).trim()) {
    errors.push(`${bankName}/${rec.id}: answer 与 explanation 完全相同`);
  }
  if (/^(?:\*\*)?(?:依据|第\s*[一1]\s*步|解法一|方法一)/.test(ans)) {
    errors.push(`${bankName}/${rec.id}: answer 以推导开头，应拆入 explanation`);
  }
  if (ans.length > 260) {
    errors.push(`${bankName}/${rec.id}: answer 过长 (${ans.length} 字)，疑似混入推导过程`);
  }
}

function checkBankRecordSeparation(bankName, rec, errors) {
  const hasExp = Boolean(rec.explanation && String(rec.explanation).trim());
  if (!hasExp) {
    errors.push(`${bankName}/${rec.id}: 缺少独立的 explanation`);
    return;
  }
  if (rec.type === 'fill' || rec.type === 'short' || rec.type === 'calc') {
    checkSubjectiveAnswer(bankName, rec, errors);
  }
}

function validateOneBankFile(file, banksDir, errors) {
  const raw = fs.readFileSync(path.join(banksDir, file), 'utf8');
  const recs = raw.replace(/^\uFEFF/, '').split(/\r?\n/).filter((l) => l.trim()).map((l, idx) => {
    try { return JSON.parse(l); } catch (err) {
      errors.push(`${file} 第 ${idx + 1} 行 JSON 无效: ${err.message}`);
      return null;
    }
  }).filter(Boolean);

  const hasStudyExplanations = recs.some((r) => Boolean(r.explanation));
  const seenIds = new Set();
  for (const rec of recs) {
    if (seenIds.has(rec.id)) errors.push(`${file}: id 重复 ${rec.id}`);
    seenIds.add(rec.id);
    validateRecordKatex(file, rec, errors);
    if (hasStudyExplanations) checkBankRecordSeparation(file, rec, errors);
  }
}

function validateRecordKatex(file, rec, errors) {
  validateKatexInText(file, rec.id, 'question', rec.question, errors);
  for (const [i, c] of (rec.choices || []).entries()) validateKatexInText(file, rec.id, `choice:${i}`, c, errors);
  if (typeof rec.answer === 'string') validateKatexInText(file, rec.id, 'answer', rec.answer, errors);
  for (const [i, h] of (rec.hints || []).entries()) validateKatexInText(file, rec.id, `hint:${i}`, h, errors);
  if (rec.explanation) validateKatexInText(file, rec.id, 'explanation', rec.explanation, errors);
  if (rec.review) validateKatexInText(file, rec.id, 'review', rec.review, errors);
}

test('支持按题号（id / 编号）检索并高亮，且只搜题干模式不混入题号', () => {
  const bank = fs.readFileSync(CUSTOM_LABOR_BANK_PATH, 'utf8');
  const { byId, importJsonl, setQuery } = loadToolRuntime();
  importJsonl('labor.jsonl', bank);

  setQuery('labor-0042', 'all');
  const hitAll = byId.get('results').findByClass('card');
  assert.equal(hitAll.length, 1, '全字段模式应精确命中 labor-0042');
  const qidEl = hitAll[0].findByClass('qid')[0];
  assert.equal(qidEl.textContent, 'labor-0042');
  assert.ok(qidEl.findByTag('mark').length >= 1, '命中题号应高亮显示');

  setQuery('0042', 'all');
  assert.equal(byId.get('results').findByClass('card').length, 1, '仅输入数字编号 0042 也应命中');

  setQuery('labor-0042', 'question');
  assert.equal(byId.get('results').findByClass('card').length, 0, '只搜题干模式不应命中题号');
});

test('Anki TSV 导出覆盖全部 6 题型、转义、备选答案、解析/复盘/来源与工程数学 213 题 4 列契约', () => {
  // 1) All 6 types from #jsonl-example
  const frag = fs.readFileSync(CUSTOM_FRAG_PATH, 'utf8');
  const m = /<code id="jsonl-example">([\s\S]*?)<\/code>/.exec(frag);
  assert.ok(m, '缺少 #jsonl-example');
  const sampleJsonl = decodeHtmlEntities(m[1]).trim();
  const { byId, importJsonl, downloads } = loadToolRuntime();
  importJsonl('all-6-types.jsonl', sampleJsonl);
  byId.get('export-anki-btn').click();

  assert.equal(downloads.length, 1, '点击导出应触发一次下载');
  assert.equal(downloads[0].filename, 'all-6-types-anki.txt');
  const lines = downloads[0].blob.trimEnd().split('\n');
  assert.deepEqual(lines.slice(0, 4), [
    '#separator:tab',
    '#html:true',
    '#guid column:1',
    '#tags column:4',
  ]);
  const rows = lines.slice(4);
  assert.equal(rows.length, 6, '示例 6 题应全部导出为 6 行');
  for (const row of rows) {
    assert.equal(row.split('\t').length, 4, `Anki 行必须严格为 4 列：${row.slice(0, 60)}`);
  }

  const byGuid = new Map(rows.map((r) => {
    const [guid, front, back, tags] = r.split('\t');
    return [guid, { front, back, tags }];
  }));
  // single: options on front, key + text + explanation + review + source on back
  assert.match(byGuid.get('demo-0001').front, /^\[单选\] .*<br>A\. /);
  assert.match(byGuid.get('demo-0001').back, /^<b>A<\/b><br>A\. /);
  assert.match(byGuid.get('demo-0001').back, /复盘：/);
  assert.match(byGuid.get('demo-0001').back, /来源：demo\/matrix/);
  assert.match(byGuid.get('demo-0001').tags, /矩阵/);
  // multi: multiple keys joined by 、
  assert.match(byGuid.get('demo-0002').back, /^<b>A、C<\/b><br>/);
  // boolean: no options on front, answer text bolded on back
  assert.doesNotMatch(byGuid.get('demo-0003').front, /<br>A\. /);
  assert.match(byGuid.get('demo-0003').back, /^<b>错误<\/b>/);
  // fill: subjective answer + altAnswers
  assert.match(byGuid.get('demo-0004').front, /^\[填空\] /);
  assert.match(byGuid.get('demo-0004').back, /备选答案：-2/);
  // short: escaped math/text
  assert.match(byGuid.get('demo-0005').front, /^\[简答\] /);
  // calc: newlines escaped to <br>, no raw tab/newline inside fields
  assert.match(byGuid.get('demo-0006').front, /^\[计算\] .*<br>!\[示例回路/);
  assert.match(byGuid.get('demo-0006').back, /\$2\\,\\text\{A\}\$/);

  // 2) HTML escaping + tab/newline sanitization on hostile content
  const hostile = JSON.stringify({
    id: 'esc-1',
    type: 'single',
    question: '比较 a<b & c>d\t含制表符\n第二行',
    choices: ['<b>粗</b>', 'x&y'],
    answer: [0],
    altAnswers: [[1]],
    category: '安全 测试',
    tags: ['HTML 转义', 'HTML 转义'],
  });
  const rt2 = loadToolRuntime();
  rt2.importJsonl('a/b:c?.jsonl', hostile);
  rt2.byId.get('export-anki-btn').click();
  const hLines = rt2.downloads[0].blob.trimEnd().split('\n');
  assert.equal(hLines.length, 5);
  const [hGuid, hFront, hBack, hTags] = hLines[4].split('\t');
  assert.equal(hGuid, 'esc-1');
  assert.match(hFront, /a&lt;b &amp; c&gt;d 含制表符<br>第二行/);
  assert.match(hFront, /&lt;b&gt;粗&lt;\/b&gt;/);
  assert.match(hBack, /备选答案：B/);
  assert.equal(hTags.match(/HTML_转义/g)?.length, 1, '重复 tag 应去重且空格转下划线');
  assert.equal(rt2.downloads[0].filename, 'a-b-c--anki.txt'.replace('--', '-'));

  // 3) Full engineering-math exam bank (213 items) exports cleanly into exactly 4 columns per row
  const emathRaw = fs.readFileSync(path.join(HERE, '../tool/自定义题库/banks/engineering-math.jsonl'), 'utf8');
  const rt3 = loadToolRuntime();
  rt3.importJsonl('engineering-math.jsonl', emathRaw);
  rt3.byId.get('export-anki-btn').click();
  const eLines = rt3.downloads[0].blob.trimEnd().split('\n');
  assert.equal(eLines.length, 4 + 213, '工程数学 213 题应全部导出');
  for (const [i, row] of eLines.slice(4).entries()) {
    assert.equal(row.split('\t').length, 4, `工程数学 Anki 第 ${i + 1} 行列数不为 4`);
  }
});

test('内置题库质量闸门：全部 11 套 banks/*.jsonl 通过 KaTeX、无残留标记、严格分离与备考子集校验', () => {
  const banksDir = path.join(HERE, '../tool/自定义题库/banks');
  const files = fs.readdirSync(banksDir).filter((f) => f.endsWith('.jsonl')).sort();
  assert.equal(files.length, 11, 'banks/ 下应包含五科双版本(10) + labor(1) 共 11 套题库');

  const errors = [];
  for (const file of files) validateOneBankFile(file, banksDir, errors);
  assert.deepEqual(errors, [], `题库质量闸门未通过：\n${errors.slice(0, 20).join('\n')}`);

  const readIds = (name) => new Set(
    fs.readFileSync(path.join(banksDir, name), 'utf8')
      .replace(/^\uFEFF/, '')
      .split(/\r?\n/)
      .filter((l) => l.trim())
      .map((l) => JSON.parse(l).id),
  );
  const pairs = [
    ['engineering-math.jsonl', 'engineering-math-full.jsonl'],
    ['circuit-theory.jsonl', 'circuit-theory-full.jsonl'],
    ['electronics.jsonl', 'electronics-full.jsonl'],
    ['electric-machinery.jsonl', 'electric-machinery-full.jsonl'],
    ['power-bigdata-ai.jsonl', 'power-bigdata-ai-full.jsonl'],
  ];
  for (const [examFile, fullFile] of pairs) {
    const examIds = readIds(examFile);
    const fullIds = readIds(fullFile);
    assert.ok(examIds.size <= fullIds.size, `${examFile} 不应多于 ${fullFile}`);
    for (const id of examIds) {
      assert.ok(fullIds.has(id), `${examFile} 中 ${id} 不在 ${fullFile} 中`);
    }
  }
});
