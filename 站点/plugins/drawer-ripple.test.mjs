// 侧栏水波（shirone-reader.js initDrawerRipple，2026-12-18）防静默失灵。
//
// ## 为什么这条必须存在
//
// 水波是「纯装饰 + 跨文件约定」：失灵时页面照开、链接照通、构建 0 错误，
// 只有人眼盯着侧栏才会发现「怎么不动了 / 怎么叠了好几圈 / 怎么换页了还在转」。
// 它依赖四处约定，任何一处被改都会静默坏掉：
//   ① 侧栏模板（build.mjs 首屏 + nav-structure.mjs 懒加载）里的三个宿主类名与 #m3-drawer；
//   ② spa-router 换页时写 body[data-site-path]——水波靠它判断「已到新页面」（不新增接口）；
//   ③ CSS 的裁切层 / 垫底层 / M3E primary 取色；
//   ④ JS 行为本身（v2 照 material-web md-ripple）：从按压点起并漂向栏中心、
//     全程只有一圈、按住停留 / 松手淡出 / 换页即收、减弱动效时不播。
// 前三条做结构断言，第四条在 vm 假 DOM 上真跑 shirone-reader.js。

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { SPA_ROUTER_JS } from './spa-router.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SITE_DIR = path.resolve(HERE, '..');
const THEME_JS = fileURLToPath(import.meta.resolve('shirone-reader/js'));
const THEME_CSS = fileURLToPath(import.meta.resolve('shirone-reader/css'));
const BUILD_MJS = path.join(SITE_DIR, 'build.mjs');
const NAV_MJS = path.join(HERE, 'nav-structure.mjs');

const HOST_SELECTORS = ['.drawer-nav-link', '.nav-group-header.nav-header-clickable', '.nav-collapse-btn'];

// ── 极简假 DOM：只实现 initDrawerRipple 与主题脚本启动路径真正用到的部分 ──
function matches(el, sel) {
  return sel.split(',').some((part) => {
    const classes = part.trim().split('.').filter(Boolean);
    const own = String(el.className || '').split(/\s+/);
    return classes.length > 0 && classes.every((c) => own.includes(c));
  });
}

function makeEl(className = '', rect = { width: 0, height: 0 }, animations = []) {
  const el = {
    className,
    children: [],
    parent: null,
    style: { setProperty() {}, removeProperty() {}, getPropertyValue: () => '' },
    attrs: {},
    listeners: {},
    classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    hasAttribute(k) { return k in this.attrs; },
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    appendChild(c) { c.parent = this; this.children.push(c); return c; },
    remove() {
      if (!this.parent) return;
      this.parent.children = this.parent.children.filter((x) => x !== this);
      this.parent = null;
    },
    contains(node) { for (let n = node; n; n = n.parent) if (n === this) return true; return false; },
    closest(sel) { for (let n = this; n; n = n.parent) if (matches(n, sel)) return n; return null; },
    querySelectorAll(sel) {
      const out = [];
      const walk = (n) => { for (const c of n.children) { if (matches(c, sel)) out.push(c); walk(c); } };
      walk(this);
      return out;
    },
    getBoundingClientRect() { return rect; },
    getContext: () => null,
    animate(frames, opts) {
      const anim = {
        el: this, frames, opts, onfinish: null, oncancel: null,
        finish() { this.onfinish?.(); },
        cancel() { this.oncancel?.(); },
      };
      animations.push(anim);
      return anim;
    },
  };
  return el;
}

function bootTheme({ reduceMotion = false } = {}) {
  const animations = [];
  const noop = () => {};
  const drawer = makeEl('m3-drawer', undefined, animations);
  // 侧栏结构照抄 build.mjs 模板：有索引页的组（链接 + 折叠钮）、无索引页的组（可点整行）、叶子链接。
  // rect 带 left/top：按压点换算成宿主内坐标要用。
  const R = (left, top, width, height) => ({ left, top, width, height });
  const groupIdx = drawer.appendChild(makeEl('drawer-nav-group'));
  const headerIdx = groupIdx.appendChild(makeEl('nav-group-header', R(0, 0, 300, 36), animations));
  const groupLink = headerIdx.appendChild(makeEl('drawer-nav-link', R(0, 0, 266, 36), animations));
  const groupLinkText = groupLink.appendChild(makeEl(''));
  const collapseBtn = headerIdx.appendChild(makeEl('nav-collapse-btn', R(266, 0, 34, 36), animations));
  const groupPlain = drawer.appendChild(makeEl('drawer-nav-group'));
  const headerPlain = groupPlain.appendChild(makeEl('nav-group-header nav-header-clickable', R(0, 40, 300, 36), animations));
  const headerPlainText = headerPlain.appendChild(makeEl('drawer-section-title-text'));
  const headerPlainBtn = headerPlain.appendChild(makeEl('nav-collapse-btn', R(266, 40, 34, 36), animations));
  const leaf = drawer.appendChild(makeEl('drawer-nav-item'))
    .appendChild(makeEl('drawer-nav-link', R(10, 100, 280, 34), animations));
  const nonHost = drawer.appendChild(makeEl('drawer-section-title'));

  const observers = [];
  const winListeners = {};
  const timers = [];
  const clock = { now: 0 };
  const fakeStyle = { getPropertyValue: () => '', backgroundColor: 'rgb(250, 250, 254)', setProperty: noop, removeProperty: noop };
  const body = makeEl('', undefined, animations);
  const root = makeEl('', undefined, animations);
  const media = { reduce: reduceMotion };
  const sandbox = {
    addEventListener(type, fn) { (winListeners[type] ||= []).push(fn); },
    getComputedStyle: () => fakeStyle,
    innerWidth: 1280,
    pageYOffset: 0,
    scrollY: 0,
    performance: { now: () => clock.now },
    setTimeout(fn, ms = 0) { timers.push({ fn, at: clock.now + ms }); return timers.length; },
    clearTimeout: noop,
    location: { pathname: '/', search: '', hash: '' },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    matchMedia: (q) => ({
      get matches() { return /reduced-motion/.test(q) ? media.reduce : false; },
      addEventListener: noop,
    }),
    document: {
      documentElement: root,
      body,
      activeElement: null,
      fonts: null,
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: (id) => (id === 'm3-drawer' ? drawer : null),
      addEventListener: noop,
      createElement: () => makeEl('', undefined, animations),
    },
    window: null,
    requestAnimationFrame: (cb) => cb(),
    MutationObserver: function (cb) {
      const o = { cb, target: null, opts: null, observe(t, opts) { this.target = t; this.opts = opts; } };
      observers.push(o);
      return o;
    },
    Element: Object.assign(function Element() {}, { prototype: { animate() {} } }),
  };
  sandbox.window = sandbox;
  vm.runInNewContext(readFileSync(THEME_JS, 'utf8'), sandbox);

  const fire = (list, ev) => { for (const fn of list || []) fn({ stopPropagation: noop, ...ev }); };
  // 指针按下：坐标为视口坐标（clientX/Y），默认左键、主指针
  const down = (target, clientX, clientY, extra = {}) =>
    fire(drawer.listeners.pointerdown, { target, clientX, clientY, button: 0, isPrimary: true, ...extra });
  const up = () => fire(winListeners.pointerup, {});
  // 时钟前进并执行到期的 setTimeout
  const tick = (ms) => {
    clock.now += ms;
    for (const t of timers.splice(0).sort((a, b) => a.at - b.at)) {
      if (t.at <= clock.now) t.fn(); else timers.push(t);
    }
  };
  // 一次完整的鼠标点击：按下 → 松开 → click(detail=1)
  const tap = (target, x, y) => { down(target, x, y); up(); fire(drawer.listeners.click, { target, detail: 1 }); };
  // 键盘激活：只有 click，detail=0、无坐标
  const keyActivate = (target) => fire(drawer.listeners.click, { target, detail: 0 });
  const ripples = () => drawer.querySelectorAll('.drawer-ripple');
  // 换页信号：spa-router 对 body[data-site-path] 的那次写入
  const arrive = () => {
    const hits = observers.filter((o) => o.target === body && o.opts?.attributeFilter?.includes('data-site-path'));
    assert.ok(hits.length > 0, '没有观察 body[data-site-path] 的 MutationObserver——换页后水波不会停');
    hits.forEach((o) => o.cb([{ type: 'attributes', attributeName: 'data-site-path' }]));
  };
  const waveAnims = () => animations.filter((a) => a.el.parent && matches(a.el.parent, 'drawer-ripple')
    && a.frames.some((f) => /scale/.test(f.transform || '')));
  const layerFades = () => animations.filter((a) => matches(a.el, 'drawer-ripple')
    && a.frames.at(-1).opacity === 0);
  return {
    sandbox, media, animations, down, up, tap, tick, keyActivate, ripples, arrive, waveAnims, layerFades,
    els: { groupLink, groupLinkText, collapseBtn, headerPlain, headerPlainText, headerPlainBtn, leaf, nonHost },
  };
}

const parseT = (tf) => {
  const m = tf.match(/translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\(([\d.]+)\)/);
  assert.ok(m, `transform 形如 translate(Xpx, Ypx) scale(S)：${tf}`);
  return m.slice(1).map(Number);
};

// ── ④ 行为：在 vm 里真跑主题脚本 ──

test('Material 式按压水波：从按压点起、边放大边漂向栏中心，终态盖满整栏', () => {
  const t = bootTheme();
  // 叶子链接 rect = (10,100) 280×34；在靠左偏下处按下（宿主内 (40, 25)）
  t.down(t.els.leaf, 50, 125);
  const layers = t.ripples();
  assert.equal(layers.length, 1, '按下后侧栏里应恰好出现一个水波层');
  assert.equal(layers[0].parent, t.els.leaf, '水波应长在被按的那一栏里');
  assert.equal(layers[0].getAttribute('aria-hidden'), 'true', '水波是纯装饰，须 aria-hidden');
  const wave = layers[0].children[0];
  assert.ok(wave, '水波层内应有水波本体');
  const size = Math.floor(280 * 0.2);
  assert.equal(wave.style.width, `${size}px`, '初始水波 = 长边 × 20%（md-ripple 同款）');
  const [anim] = t.waveAnims();
  assert.ok(anim, '水波本体应启动 Web Animations 动画');
  const [x0, y0, s0] = parseT(anim.frames[0].transform);
  const [x1, y1, s1] = parseT(anim.frames.at(-1).transform);
  // 起点：圆心 = 按压点（不是正中）
  assert.deepEqual([x0 + size / 2, y0 + size / 2, s0], [40, 25, 1], '水波必须从按压点起，不是从正中');
  // 终点：圆心 = 栏中心，且放大到盖住四角
  assert.deepEqual([x1 + size / 2, y1 + size / 2], [140, 17], '水波应漂移到栏中心');
  assert.ok((s1 * size) / 2 >= Math.hypot(140, 17), '终态半径须盖住栏的四角');
  assert.ok(!anim.opts.iterations || anim.opts.iterations === 1, '只播一遍，不得循环');
  assert.ok(anim.opts.duration > 0 && anim.opts.duration <= 1000, '时长应在 1 秒内');
});

test('键盘激活（无坐标）才从正中起；鼠标点击不会因 click 再起第二圈', () => {
  const t = bootTheme();
  t.keyActivate(t.els.leaf);
  const [x0, y0] = parseT(t.waveAnims()[0].frames[0].transform);
  const size = Math.floor(280 * 0.2);
  assert.deepEqual([x0 + size / 2, y0 + size / 2], [140, 17], '键盘激活从栏正中起');
  const t2 = bootTheme();
  t2.tap(t2.els.leaf, 50, 125);
  assert.equal(t2.waveAnims().length, 1, '一次鼠标点击（pointerdown + click）只能起一圈');
});

test('按在栏内子节点上也能命中宿主；宿主优先级 链接 → 可点组标题整行 → 折叠钮', () => {
  const t = bootTheme();
  t.down(t.els.groupLinkText, 20, 10);
  assert.equal(t.ripples()[0]?.parent, t.els.groupLink, '按到链接内文字 → 水波在链接上');
  t.down(t.els.headerPlainText, 20, 50);
  assert.equal(t.ripples()[0]?.parent, t.els.headerPlain, '按无索引页组标题的文字 → 水波铺满整行');
  t.down(t.els.headerPlainBtn, 280, 50);
  assert.equal(t.ripples()[0]?.parent, t.els.headerPlain, '无索引页组里按折叠钮 → 仍是整行');
  t.down(t.els.collapseBtn, 280, 10);
  assert.equal(t.ripples()[0]?.parent, t.els.collapseBtn, '有索引页组里按折叠钮 → 水波只在折叠钮上');
});

test('自始至终只有一圈：连按时先清掉上一圈', () => {
  const t = bootTheme();
  t.tap(t.els.leaf, 50, 110);
  t.tap(t.els.groupLink, 30, 10);
  t.tap(t.els.headerPlain, 100, 50);
  assert.equal(t.ripples().length, 1, '侧栏里同时只能有一圈水波');
  assert.equal(t.ripples()[0].parent, t.els.headerPlain, '留下的应是最后一次按下的那圈');
});

test('按住不放水波停留；松手后至少按满一小段再淡出并移除', () => {
  const t = bootTheme();
  t.down(t.els.leaf, 50, 110);
  t.tick(2000);
  assert.equal(t.ripples().length, 1, '按住期间水波不应自己消失');
  assert.equal(t.layerFades().length, 0, '按住期间不应开始淡出');
  t.up();
  t.tick(0);
  assert.equal(t.layerFades().length, 1, '已按满最短时长，松手应立即开始淡出');
  t.layerFades()[0].finish();
  assert.equal(t.ripples().length, 0, '淡出结束后水波层必须移除，不得残留');

  const q = bootTheme();
  q.tap(q.els.leaf, 50, 110); // 快速点按：几乎同时松手
  q.tick(0);
  assert.equal(q.layerFades().length, 0, '快速点按时不能一按就收，须先让水波长一会儿');
  q.tick(1000);
  assert.equal(q.layerFades().length, 1, '最短按压时长过后应开始淡出');
  assert.ok(q.layerFades()[0].opts.duration <= 600, '淡出不宜拖太久');
  q.layerFades()[0].finish();
  assert.equal(q.ripples().length, 0, '淡出结束后水波层必须移除');
});

test('到达新页面（body[data-site-path] 被写）即收掉，且收尾只淡出一次', () => {
  const t = bootTheme();
  t.down(t.els.leaf, 50, 110);
  t.arrive();
  assert.equal(t.layerFades().length, 1, '换页应触发且仅触发一次收尾淡出');
  assert.ok(t.layerFades()[0].opts.duration <= 200, '收尾应很快（≤200ms），不能像又播了一圈');
  t.up();
  t.tick(1000); // 换页后才松手，不得再叠一次淡出
  assert.equal(t.layerFades().length, 1, '换页收尾后松手不应再起淡出');
  t.layerFades()[0].finish();
  assert.equal(t.ripples().length, 0, '淡出结束后水波层必须移除');
  const n = t.animations.length;
  t.arrive(); // 再来一次换页信号也不该出错或重复淡出
  assert.equal(t.animations.length, n, '没有水波时换页不应再起动画');
});

test('按在非宿主处、右键、减弱动效时都不出水波', () => {
  const t = bootTheme();
  t.down(t.els.nonHost, 10, 10);
  assert.equal(t.ripples().length, 0, '分节标题等非宿主不应出水波');
  t.down(t.els.leaf, 50, 110, { button: 2 });
  assert.equal(t.ripples().length, 0, '右键不应出水波');
  t.media.reduce = true;
  t.down(t.els.leaf, 50, 110);
  t.keyActivate(t.els.leaf);
  assert.equal(t.ripples().length, 0, 'prefers-reduced-motion: reduce 时不应出水波');
});

test('水波不新增全局接口（只靠已有的 data-site-path 写入判断换页）', () => {
  const src = readFileSync(THEME_JS, 'utf8');
  const m = src.match(/function initDrawerRipple\(\)[\s\S]*?\n {2}initDrawerRipple\(\);/);
  assert.ok(m, '找不到 initDrawerRipple 定义与调用');
  assert.ok(!/window\.\w+\s*=|window\[[^\]]+\]\s*=/.test(m[0]), 'initDrawerRipple 不应往 window 上挂新接口');
  assert.ok(!/dispatchEvent|new CustomEvent/.test(m[0]), 'initDrawerRipple 不应新造事件');
});

// ── ② 换页信号约定 ──

test('spa-router 换页必须同步 body[data-site-path]（水波的「已到新页」信号）', () => {
  assert.match(SPA_ROUTER_JS, /document\.body\.setAttribute\("data-site-path"/,
    'spa-router 不再写 body[data-site-path]——水波会在换页后继续播（drawer-sync 的 active 判定也会坏）');
});

// ── ① 模板约定 ──

test('侧栏模板仍渲染水波的三个宿主类名与 #m3-drawer', () => {
  for (const [name, file] of [['build.mjs', BUILD_MJS], ['nav-structure.mjs', NAV_MJS]]) {
    const src = readFileSync(file, 'utf8');
    assert.match(src, /class="drawer-nav-link"/, `${name} 不再渲染 .drawer-nav-link`);
    assert.match(src, /nav-group-header[^"]*nav-header-clickable|nav-header-clickable/, `${name} 不再渲染 .nav-header-clickable`);
    assert.match(src, /class="nav-collapse-btn"/, `${name} 不再渲染 .nav-collapse-btn`);
  }
  assert.match(readFileSync(BUILD_MJS, 'utf8'), /id="m3-drawer"/, 'build.mjs 不再渲染 #m3-drawer');
  const theme = readFileSync(THEME_JS, 'utf8');
  for (const sel of HOST_SELECTORS) {
    assert.ok(theme.includes(`closest("${sel}")`), `主题脚本不再按宿主 ${sel} 逐级 closest——与本测试约定不一致`);
  }
});

// ── ③ 样式约定 ──

test('水波样式：宿主自成层叠上下文，水波层裁切、垫底、不挡点击，取 M3E primary 色', () => {
  const css = readFileSync(THEME_CSS, 'utf8');
  const rule = (sel) => {
    const esc = sel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s*');
    const m = css.match(new RegExp(`(?:^|\\n)${esc}\\s*\\{([^}]*)\\}`));
    return m ? m[1] : '';
  };
  const host = rule('.drawer-nav-link,\n.nav-group-header,\n.nav-collapse-btn');
  assert.match(host, /position:\s*relative/, '宿主须 position: relative，否则水波层定位到别处');
  assert.match(host, /isolation:\s*isolate/, '宿主须 isolation: isolate，否则 z-index:-1 的水波会沉到底色下面看不见');
  const layer = rule('.drawer-ripple');
  assert.ok(layer, '缺 .drawer-ripple 规则');
  for (const [re, why] of [
    [/position:\s*absolute/, '水波层须绝对定位铺满宿主'],
    [/inset:\s*0/, '水波层须铺满宿主'],
    [/overflow:\s*hidden/, '水波层须裁切，否则圆会溢出到相邻栏'],
    [/border-radius:\s*inherit/, '水波层须继承宿主圆角'],
    [/pointer-events:\s*none/, '水波层不得拦截点击'],
    [/z-index:\s*-1/, '水波须垫在文字下面'],
  ]) assert.match(layer, re, why);
  const wave = rule('.drawer-ripple > span');
  assert.match(wave, /radial-gradient\([^;]*var\(--md-sys-color-primary\)[^;]*transparent/,
    '水波须是 M3E primary 色的软边径向渐变（md-ripple 同款，不是硬边实心圆）');
  assert.match(wave, /border-radius:\s*50%/, '水波本体须为圆，靠宿主圆角裁切出形状');
});
