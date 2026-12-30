// 顶栏入口的四档强调色 + 符号色（2026-11-01 站长定案）。
//
// ## 需求原文
//
// 「只需要将 headline 那边所有按钮统一成助手那样的展开时候高亮就好，
//  四个颜色要不一样，就是说都跟着 hue 但是色深不一样，参考 M3E」，
// 以及「强调色的符号可读性一直不怎么好，也选个高对比度的色」。
//
// ## 两处实测得出的**必须**（不是风格偏好）
//
// ① **必须用 oklch，不能用 hsl 定死 L。**
//    第一版用 `hsl()` 给四档定 `L=40/36/34/38`，一测黄色的档只有 **2.6:1**。
//    hsl 的 L 是物理亮度，同一个 L 下黄色比蓝色亮得多（人眼更甚），
//    想补救就得按色相查表 —— 但调色盘的 hue 是**滑块连续值**（0–359），
//    CSS 里做不了查表。oklch 的 L 是**感知亮度**，一档参数覆盖全部色相：
//    实测 L=0.48 / C=0.12 时所有色相最差 5.26:1（AA 门槛 4.5）。
//
// ② **调透明底必须用 `color-mix(in oklab, …)` 或 oklch 的 alpha，
//    绝不能用 `color-mix(in srgb, oklch(…) 20%, transparent)`。**
//    Chromium 在 srgb 空间混合 oklch 时**跳过色域映射**，产物是
//    `color(srgb -0.255691 …)` 这种**负值**（实测抓到的真 bug）——
//    负值 sRGB 在渲染上是未定义行为，某些色相下会直接出怪色。
//
// ③ **调色盘与搜索也要有 `aria-expanded`。**
//    统一高亮的判据就是这个属性；原来只有资源包/笔记本/助手有，
//    调色盘只切 `.open` 类、搜索什么都不切 —— 它们的按钮永远不亮。

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CSS = ['shirone-reader/css', 'shirone-reader/math.css', 'shirone-reader/glossary.css']
  .map((spec) => fs.readFileSync(fileURLToPath(import.meta.resolve(spec)), 'utf8'))
  .join('\n');
const THEME_JS = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/js')), 'utf8');
const SEARCH = fs.readFileSync(path.join(HERE, 'site-search.mjs'), 'utf8');

function stripCssComments(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, '');
}

test('① 两档色走 oklch（感知亮度），不用 hsl 定死 L', () => {
  const code = stripCssComments(CSS);
  // 两个现役顶栏入口色相变量都必须存在且由 --hue 派生
  for (const n of [1, 2]) {
    assert.match(code, new RegExp(`--accent-${n}-h:\\s*calc\\(var\\(--hue\\)\\s*\\+`),
      `第 ${n} 档色相没有由 --hue 派生 —— 换调色盘时它不会跟着变`);
    assert.match(code, new RegExp(`--accent-${n}-l:`), `第 ${n} 档没有 oklch 亮度变量`);
  }
  // 使用处必须是 oklch（hsl 会把黄色档压到 2.6:1）
  const use = code.slice(code.indexOf('#palette-toggle {'), code.indexOf(':is(#palette-toggle'));
  assert.ok(use.length > 50, '找不到两档的消费处');
  assert.match(use, /oklch\(/, '两档没有用 oklch —— hsl 下黄色档的对比度会掉到 2.6:1');
  assert.ok(!/hsl\(/.test(use), '两档又用 hsl 了');
});

test('① 两档的色相从 --hue 均匀偏移（240/330）', () => {
  const code = stripCssComments(CSS);
  const m = [...code.matchAll(/--accent-([12])-h:\s*calc\(var\(--hue\)\s*\+\s*(\d+)\)/g)]
    .map((x) => ({ n: Number(x[1]), off: Number(x[2]) }));
  assert.equal(m.length, 2, '两档色相变量不全');
  const offs = m.sort((a, b) => a.n - b.n).map((x) => x.off);
  assert.deepEqual(offs, [240, 330],
    `两档偏移应为 240/330，实际 ${offs.join('/')}`);
});

test('② 透明底用 oklab 混合或 alpha，绝不用 srgb 混合 oklch（会产生负值）', () => {
  const code = stripCssComments(CSS);
  assert.ok(!/color-mix\(in\s+srgb,\s*var\(--pack-accent\)/i.test(code),
    '用 srgb 空间混合 oklch 变体 —— Chromium 会跳过色域映射产出负值');
  assert.match(code, /color-mix\(in\s+oklab,\s*var\(--pack-accent\)/,
    '没有 oklab 混合 —— 请改用 color-mix(in oklab, …)');
});

test('② 色相变量必须 mod(…, 360)（accent-2 最大到 hue+330 = 689）', () => {
  const code = stripCssComments(CSS);
  const use = code.slice(code.indexOf('#palette-toggle {'), code.indexOf(':is(#palette-toggle'));
  const uses = (use.match(/mod\(var\(--accent-/g) || []).length;
  assert.ok(uses >= 2, `两档色相没都用 mod(…, 360) 环绕（实际 ${uses} 处）`);
});

test('③ 现役两个入口按钮的展开态由同一条规则驱动（胶囊与学习助手均已退役）', () => {
  const code = stripCssComments(CSS);
  assert.doesNotMatch(code, /#assistant-toggle/, '学习助手按钮样式应已移除');
  assert.doesNotMatch(code, /\.hand-btn/, '.hand-btn 样式应已移除');
  assert.doesNotMatch(code, /#pack-toggle|#notebook-toggle|\.pack-capsule/, '能力胶囊样式应已移除');
  assert.match(code, /:is\(#palette-toggle,\s*#search-toggle\)\[aria-expanded="true"\]/,
    '两个现役入口没有走同一条展开态规则');
  for (const id of ['#palette-toggle', '#search-toggle']) {
    assert.match(code, new RegExp(`${id}\\s*\\{[^}]*--pack-accent:`), `${id} 没有 --pack-accent`);
  }
});

test('③ 调色盘与搜索都会置 aria-expanded（否则按钮永远不亮）', () => {
  assert.match(THEME_JS, /paletteToggleBtn\.setAttribute\(["']aria-expanded["']/,
    '调色盘没置 aria-expanded —— 展开后按钮不会亮');
  assert.match(SEARCH, /toggleBtn\.setAttribute\(["']aria-expanded["'],\s*["']true["']\)/,
    '搜索打开时没置 aria-expanded');
  assert.match(SEARCH, /toggleBtn\.setAttribute\(["']aria-expanded["'],\s*["']false["']\)/,
    '搜索关闭时没有复位 aria-expanded');
});

test('④ 符号色是独立令牌，且用 oklch 高饱和（不是 tertiary 的低饱和 30%）', () => {
  const code = stripCssComments(CSS);
  // 令牌必须存在
  assert.match(code, /--md-sys-color-symbol:\s*oklch\(/,
    '没有独立的符号色令牌 —— 用回 tertiary 的话饱和度只有 30%（读上去是灰紫色）');
  // 消费处：正文令牌与公式内符号都要用它
  const gloss = code.slice(code.indexOf('a.sym-gloss {'), code.indexOf('a.sym-gloss:hover'));
  assert.match(gloss, /var\(--md-sys-color-symbol\)/, '正文符号令牌没用新色');
  const inMath = code.slice(code.indexOf('.katex [data-term] {'), code.indexOf('.katex [data-term]:hover'));
  assert.match(inMath, /var\(--md-sys-color-symbol\)/, '公式内符号没用新色');
  // 反面：不许再用 tertiary（那是低饱和的那一档）
  assert.ok(!/a\.sym-gloss\s*\{[\s\S]*?color:\s*var\(--md-sys-color-tertiary\)/.test(gloss),
    '又用回 tertiary 了 —— 它的饱和度只有 30%');
});
