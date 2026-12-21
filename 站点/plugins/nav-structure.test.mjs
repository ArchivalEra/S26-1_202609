// nav-structure.test.mjs —— 侧栏形状模块的测试（阶段一 T5 + T5b）
//
// 两层：
//   ① 纯函数边界（isActive / isExpanded / indexHrefOf / buildNavModel）
//   ② **产物级**（T5b）：读 dist/ 真实文件，钉住「构建期埋点 → 运行时消费」这条装配缝。
//
// 为什么需要第 ② 层（2026-10-21 审计结论）：302 个站点测试里只有 spa-router.test.mjs
// 读过真实产物，其余全在函数内部打转。而这一轮出的三个 bug（tools 从未送达 /
// EXECUTE_TOOL 重复声明 / pageToolsPrompt 从未被调用）**全部发生在装配缝隙上**——
// 单测全绿、功能全坏。所以这里必须站到产物边界上。

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync, readdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import {
  htmlPathOf, filePathOf, isActive, isExpanded, collectActive, indexHrefOf, buildNavModel,
} from './nav-structure.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DIST = path.join(HERE, '..', 'dist');

// ── 小夹具：一棵含四种特殊情况的树 ────────────────────────
//   · 普通叶子
//   · 有 index.md 的组（应出图标）
//   · path 与子项重复的组（不应出图标 —— 电机学第01章形态）
//   · 无 path 的组（不应出图标 —— 工程数学第01章形态）
const TREE = [
  { label: '首页', path: 'README.md' },
  {
    label: '课程', path: '课程总览/index.md',
    children: [
      {
        label: '作业', path: '课程总览/作业/index.md',
        children: [
          { label: '作业1', path: '课程总览/作业/2026-09-17-作业1.md' },
          { label: '作业2', path: '课程总览/作业/2026-10-08-作业2.md' },
        ],
      },
      {
        // 重复 path：组 path == 子项 path
        label: '第01章 概述', path: '课程总览/第01章/1.1-分类.md',
        children: [
          { label: '1.1 分类', path: '课程总览/第01章/1.1-分类.md' },
          { label: '1.2 磁路', path: '课程总览/第01章/1.2-磁路.md' },
        ],
      },
      {
        // 无 path 的组
        label: '第02章 矩阵',
        children: [{ label: '2.1 概念', path: '课程总览/第02章/2.1-概念.md' }],
      },
    ],
  },
];

const findByLabel = (nodes, label) => {
  for (const n of nodes) {
    if (n.label === label) return n;
    if (n.children) { const hit = findByLabel(n.children, label); if (hit) return hit; }
  }
  return null;
};

// ══════════ ① 纯函数 ══════════

test('htmlPathOf：网址规则——首页为空串、目录索引为目录形式、普通页换后缀', () => {
  // 2026-10-29 站长定案「大一统」：这是全站唯一的网址规则。
  assert.equal(htmlPathOf('README.md'), '', '首页就是站点根 /');
  assert.equal(htmlPathOf('课程总览/作业/index.md'), '课程总览/作业/', '目录索引页 → 目录形式');
  assert.equal(htmlPathOf('课程总览/作业/作业3.md'), '课程总览/作业/作业3.html', '普通页 → 换后缀');
  assert.equal(htmlPathOf(''), null);
  assert.equal(htmlPathOf(null), null);
});

test('filePathOf：物理产物路径（写盘用），索引页仍是 index.html', () => {
  // 网址与文件从此不同：网址 `课程总览/作业/`，文件 `课程总览/作业/index.html`。
  assert.equal(filePathOf('README.md'), 'index.html');
  assert.equal(filePathOf('课程总览/作业/index.md'), '课程总览/作业/index.html');
  assert.equal(filePathOf('课程总览/作业/作业3.md'), '课程总览/作业/作业3.html');
});

test('buildNavModel：归一化字段齐全，id 稳定', () => {
  const { nodes, json } = buildNavModel(TREE, '课程总览/作业/index.md');
  const leaf = findByLabel(nodes, '作业1');
  assert.equal(leaf.path, '课程总览/作业/2026-09-17-作业1.md');
  assert.equal(leaf.href, '课程总览/作业/2026-09-17-作业1.html');
  assert.equal(leaf.depth, 2);
  assert.equal(leaf.children, null);
  assert.equal(json.v, 1);
  assert.equal(json.current, '课程总览/作业/', 'html/网址空间的 current 用目录形式');
});

test('无 path 的组也要有 id（用父键+label 合成，且不与真实 html 路径相撞）', () => {
  const { nodes } = buildNavModel(TREE, 'README.md');
  const noPath = findByLabel(nodes, '第02章 矩阵');
  assert.ok(noPath.id, '无 path 组必须有 id');
  assert.match(noPath.id, /#/, '合成 id 应带 # 前缀（不可能与真实路径相同）');
  assert.equal(noPath.path, null);
  assert.equal(noPath.href, null);
});

test('isActive：只认自带键的节点；无 path 组永不 active', () => {
  const { nodes } = buildNavModel(TREE, '课程总览/作业/index.md');
  const group = findByLabel(nodes, '作业');
  const noPath = findByLabel(nodes, '第02章 矩阵');

  assert.equal(isActive(group, '课程总览/作业/', true), true, 'html 空间是网址形态');
  assert.equal(isActive(group, '课程总览/作业/index.md', false), true, 'md 空间用 path 比');
  assert.equal(isActive(group, '课程总览/作业/', false), false, 'md 空间不认网址形态');
  assert.equal(isActive(noPath, noPath.id, true), false, '无 path 组不该 active');
});

test('isExpanded：自身 active 或任一后代 active', () => {
  const { nodes } = buildNavModel(TREE, '课程总览/作业/2026-10-08-作业2.md');
  const root = findByLabel(nodes, '课程');
  const group = findByLabel(nodes, '作业');
  const other = findByLabel(nodes, '第01章 概述');

  assert.equal(isExpanded(root, '课程总览/作业/2026-10-08-作业2.html', true), true, '祖先展开');
  assert.equal(isExpanded(group, '课程总览/作业/2026-10-08-作业2.html', true), true, '父展开');
  assert.equal(isExpanded(other, '课程总览/作业/2026-10-08-作业2.html', true), false, '无关分支不展开');
});

test('indexHrefOf：有子节点、有 path 且不与子项重复时才出组链接', () => {
  const { nodes } = buildNavModel([
    ...TREE,
    {
      label: '备考', path: '课程总览/备考.md',
      children: [{ label: '练习卷', path: '课程总览/备考/练习卷.md' }],
    },
  ], 'README.md');

  assert.equal(indexHrefOf(findByLabel(nodes, '作业')), '课程总览/作业/', '正常组出目录形式网址');
  assert.equal(indexHrefOf(findByLabel(nodes, '备考')), '课程总览/备考.html', '非 index.md 但不与子项重复的组也出组链接');
  assert.equal(indexHrefOf(findByLabel(nodes, '第01章 概述')), null, '重复 path 组不出（防父子双亮）');
  assert.equal(indexHrefOf(findByLabel(nodes, '第02章 矩阵')), null, '无 path 组不出');
  assert.equal(indexHrefOf(findByLabel(nodes, '作业1')), null, '叶子不出');
});

test('collectActive：activeIds/expandedIds 与 isActive/isExpanded 同源', () => {
  const { nodes, json } = buildNavModel(TREE, '课程总览/作业/index.md');
  const group = findByLabel(nodes, '作业');
  assert.deepEqual(json.activeIds, [group.id]);
  assert.ok(json.expandedIds.includes(findByLabel(nodes, '课程').id), '祖先在 expanded');
  assert.ok(json.expandedIds.includes(group.id), '自身在 expanded');
});

// ══════════ ② 产物级（T5b）══════════
// 前置：dist 必须已构建。缺产物时给出明确失败信息，而不是静默跳过。

const needDist = (rel) => {
  const p = path.join(DIST, rel);
  assert.ok(existsSync(p), `产物缺失：${rel}——先跑 cd 站点 && node build.mjs`);
  return readFileSync(p, 'utf8');
};

const sharedNavJson = () => JSON.parse(needDist('assets/nav-structure.json'));

test('T5b-① 共享外置 nav-structure.json / site-pages.json 与页面哈希指针完整', () => {
  const json = sharedNavJson();
  assert.equal(json.v, 1, 'shared nav-structure.json: schema 版本');
  assert.ok(Array.isArray(json.nodes) && json.nodes.length > 0, 'shared nav-structure.json: nodes 非空');
  const sitePages = JSON.parse(needDist('assets/site-pages.json'));
  assert.ok(Array.isArray(sitePages) && sitePages.length > 0, 'shared site-pages.json 非空');

  const pages = [
    'index.html',                                        // 顶层
    '课程总览/工程数学/作业/index.html',                        // 中层索引
    '课程总览/工程数学/作业/作业2.html',              // 深层叶子
  ];
  for (const rel of pages) {
    const html = needDist(rel);
    assert.ok(!html.includes('id="nav-structure-json"'), `${rel}: 不应再内联 #nav-structure-json`);
    assert.ok(!html.includes('id="site-pages-json"'), `${rel}: 不应再内联 #site-pages-json`);
    assert.match(html, /data-nav-path="assets\/nav-structure\.json\?v=[0-9a-f]+"/, `${rel}: 缺带哈希的 data-nav-path`);
    assert.match(html, /data-pages-path="assets\/site-pages\.json\?v=[0-9a-f]+"/, `${rel}: 缺带哈希的 data-pages-path`);
  }
});

test('T5b-② 共享 nav JSON 与抽样页 data-site-path 能对齐判定', () => {
  const rel = '课程总览/工程数学/作业/作业2.html';
  const html = needDist(rel);
  const json = sharedNavJson();
  const m = html.match(/<body[^>]*data-site-path="([^"]+)"/);
  assert.ok(m, '页面缺 data-site-path');
  const state = collectActive(json.nodes, m[1], true);
  assert.ok(state.activeIds.includes(m[1]), 'collectActive 必须命中本页 data-site-path');
});

test('T5b-③ 组标题链接在应有处出现、在重复 path 组处不出现（纯标题 + 整行点击）', () => {
  // 票 B（2026-10-22 回归 530427c 始冀形态）：有索引页的组，标题本身是
  // drawer-nav-link（带 data-path）；无索引页的组（重复 path / 无 path）是
  // 纯标题 + nav-header-clickable。nav-index-link 小图标已全站删除。

  // 应有：作业索引页里，「工程数学」组（indexHref 非空）标题是带 data-path 的链接
  const withIcon = needDist('课程总览/工程数学/作业/index.html');
  assert.ok(!withIcon.includes('nav-index-link'), 'nav-index-link 应已全站清零');
  // 2026-10-29 起网址形态是目录形式：`课程总览/工程数学/`（不是 index.html）。
  const gongcheng = withIcon.match(
    /<li class="drawer-nav-group [^"]*" data-node-id="课程总览\/工程数学\/">\s*<div class="nav-group-header ">\s*<a href="[^"]*课程总览\/工程数学\/" data-path="课程总览\/工程数学\/" class="drawer-nav-link"><span>工程数学<\/span><\/a>/);
  assert.ok(gongcheng, '工程数学组标题应是 drawer-nav-link 链接（header 无 nav-header-clickable）');

  // 不应有：电机学第01章（path == 子项 path）——纯标题 span + nav-header-clickable
  const motor = sharedNavJson();
  const walk = (ns, out = []) => {
    for (const n of ns) {
      if (n.children && (n.label || '').includes('第01章')) out.push(n);
      if (n.children) walk(n.children, out);
    }
    return out;
  };
  const dupGroups = walk(motor.nodes).filter((n) => n.label.includes('概述'));
  assert.ok(dupGroups.length > 0, '应能找到电机学第01章组');
  for (const g of dupGroups) {
    assert.equal(g.indexHref, null, `${g.label}: 重复 path 组不得有 indexHref`);
  }
  // 产物侧：该页侧栏里「第01章 概述」组（处于激活分支）是纯标题（无 <a>）且 header 可整行点击折叠
  const motorHtml = needDist('课程总览/电机学/教材解析/第01章-概述/1.1-电机的分类.html');
  const ch1 = motorHtml.match(
    /<li class="drawer-nav-group [^"]*" data-node-id="[^"]*">\s*<div class="nav-group-header nav-header-clickable">\s*<span class="drawer-section-title-text">第01章-概述<\/span>/);
  assert.ok(ch1, '电机学第01章组应是纯标题 + nav-header-clickable（标题不是链接）');
  // 断言对象是组 header 匹配片段本身（ch1[0] 到 </span> 为止无 <a>）——
  // 不是全文档：1.1 是叶子节点，它自己的链接当然带这个 data-path（票 B 之前就有）。
  assert.ok(!/<a[\s>]/.test(ch1[0]), '重复 path 组标题区不得渲染 <a>（纯标题）');

  // 工程数学「备考」组：备考.md 合并为组自身链接（不作为同名子项重复出现）
  const prepHtml = needDist('课程总览/工程数学/备考.html');
  assert.match(
    prepHtml,
    /<li class="drawer-nav-group active expanded" data-node-id="课程总览\/工程数学\/备考\.html">\s*<div class="nav-group-header ">\s*<a href="[^"]*课程总览\/工程数学\/备考\.html" data-path="课程总览\/工程数学\/备考\.html" class="drawer-nav-link"><span>备考<\/span><\/a>/,
    '工程数学「备考」组标题应直接链接到备考.html 且处于 active expanded 状态',
  );
  const mathCourse = findByLabel(motor.nodes, '工程数学');
  const prepGroup = findByLabel(mathCourse.children, '备考');
  assert.equal(prepGroup.indexHref, '课程总览/工程数学/备考.html');
  assert.deepEqual(prepGroup.children.map((c) => c.label), ['练习卷', '复习题'],
    '「备考」下应只有练习卷与复习题，不再出现同名「备考」子项');
});

test('T5b-③b 首页仅直出「课程总览」展开层，折叠课程标为 data-nav-lazy="1"', () => {
  const { nodes, json } = buildNavModel([
    {
      label: '课程总览',
      path: '课程总览/index.md',
      children: [
        { label: '工程数学', path: '课程总览/工程数学/index.md', children: [{ label: 'Walkthrough', path: '课程总览/工程数学/Walkthrough.md' }] },
      ],
    },
  ], 'README.md');
  assert.deepEqual(json.expandedIds, ['课程总览/'], '首页仅顶层「课程总览」展开，子课程保持收起');
  assert.equal(isExpanded(nodes[0].children[0], '', true), false, '子课程节点首页不展开');

  const homeHtml = needDist('index.html');
  assert.match(homeHtml, /<li class="drawer-nav-group\s+expanded" data-node-id="课程总览\/">/,
    '首页 HTML 中「课程总览」组初始必须是 expanded');
  assert.match(homeHtml, /<li class="drawer-nav-group\s+collapsed" data-node-id="课程总览\/电路原理\/" data-nav-lazy="1">/,
    '首页折叠课程分支应标为 data-nav-lazy="1" 按需水合');
  assert.ok(!homeHtml.includes('习题册第一章.html'),
    '首页侧栏不应预先直出折叠课程深层叶子节点');
  const homeJson = sharedNavJson();
  const runtimeState = collectActive(homeJson.nodes, '', true);
  assert.deepEqual(runtimeState.expandedIds, ['课程总览/'],
    '运行时 collectActive(nodes, "", true) 必须保持「课程总览/」展开');
});

test('T5b-④ drawer-sync 产物靠 nav JSON 判定，不再有 data-path 全等收集循环', () => {
  const js = needDist('assets/plugins/drawer-sync.js');

  // ① 不再有旧的全等收集循环（这是被替换掉的那段）
  assert.ok(!js.includes('a.drawer-nav-link[href]'),
    '不应再有旧的 a.drawer-nav-link[href] 全等收集');

  // ② 改为依赖 nav-structure 提供的运行时接口（字面量 id 在 nav-structure.js 里，
  //    drawer-sync 通过 __navStructure.readNavJson 间接读——所以查接口，不查字面量）
  assert.ok(js.includes('__navStructure'), '应依赖 window.__navStructure');
  assert.ok(js.includes('readNavJson'), '应调用 readNavJson 读侧栏形状');
  assert.ok(js.includes('collectActive'), '应用共享判定 collectActive（不自己实现一套）');

  // ③ 装配缝：提供者必须真的存在，且页面里先于 drawer-sync 加载
  const provider = needDist('assets/plugins/nav-structure.js');
  assert.ok(provider.includes('window.__navStructure ='),
    'nav-structure.js 必须定义 __navStructure');
  assert.ok(provider.includes('nav-structure-json'),
    '提供者里必须有 JSON 脚本 id');

  const html = needDist('index.html');
  const bundle = html.includes('assets/app.js') ? needDist('assets/app.js') : html;
  const iProvider = bundle.includes('nav-structure.js') ? bundle.indexOf('nav-structure.js') : bundle.indexOf('nav-structure-json');
  const iConsumer = bundle.includes('drawer-sync.js') ? bundle.indexOf('drawer-sync.js') : bundle.indexOf('drawerSync');
  assert.ok(iProvider > 0, '页面/包应加载 nav-structure');
  assert.ok(iConsumer > 0, '页面/包应加载 drawer-sync');
  assert.ok(iProvider < iConsumer,
    '加载顺序：nav-structure 必须在 drawer-sync 之前（否则运行时 undefined）');
});

// ── 侧栏 active 的「应用层」契约（2026-10-26）────────────────────
//
// 背景（站长手机截图实测）：父组「课堂笔记」高亮时，它下面**所有子项跟着蓝底**。
// 根因不是判定函数（isActive 是精确相等、collectActive 有 8 条测试护着），
// 而是把判定结果落到 DOM/样式的**三处写法不一致**：
//   ① CSS 用**后代**选择器 `.drawer-nav-group.active .drawer-nav-link` ——
//      子项本身也是 .drawer-nav-link 且在组内后代树里 ⇒ 整组上背景；
//   ② build.mjs 的组节点分支漏了 active 类 ⇒ 首屏进目录页时先无高亮、再闪出来。
// 下面三条把这两个应用层前提钉住。判定函数本身不在此重复测（上面已有）。
test('CSS：组节点 active 只命中标题那一层，不许用后代选择器波及子项', () => {
  const raw = readFileSync(path.join(HERE, '../assets/theme/shirone-reader.css'), 'utf8');
  // 剥掉注释再判——注释里会引用旧写法作说明（第一次写这条测试时就被自己的注释误伤了）
  const css = raw.replace(/\/\*[\s\S]*?\*\//g, '');
  assert.ok(css.includes('.drawer-nav-group.active > .nav-group-header > .drawer-nav-link'),
    '组节点 active 的高亮规则必须用直系子选择器（> .nav-group-header >）限定到标题层');
  assert.ok(!/\.drawer-nav-group\.active\s+\.drawer-nav-link/.test(css),
    '不许再有后代选择器（会波及该组全部子项——2026-10-26 手机截图的蓝底 bug 就是这个）');
});

test('构建期：组节点也输出 active 类（与运行时 collectActive 对齐，消首帧闪烁）', () => {
  const src = readFileSync(path.join(HERE, '../build.mjs'), 'utf8');
  // 组节点模板串里必须出现 nodeActive
  const groupTpl = src.slice(src.indexOf("out += `<li class=\"drawer-nav-group"), src.indexOf("out += `<li class=\"drawer-nav-group") + 300);
  assert.ok(groupTpl.includes('nodeActive'), '组节点 <li> 的 class 里必须拼上 active（nodeActive）');
  assert.ok(groupTpl.includes('nodeExpanded'), 'expanded 照旧保留');
});

test('DOM 层级：组标题链接确实在 .nav-group-header 下（上面那两条的前提）', () => {
  const html = needDist('课程总览/形势与政策/课堂笔记/index.html');
  // 组节点结构：li.drawer-nav-group > div.nav-group-header > a.drawer-nav-link
  assert.ok(/<li class="drawer-nav-group[^"]*"[^>]*>\s*<div class="nav-group-header[^"]*">\s*<a[^>]*class="drawer-nav-link"/.test(html),
    '组标题链接必须是 .drawer-nav-group > .nav-group-header > a.drawer-nav-link 这一层——'
    + '若结构变了，直系选择器就会失配（静默失去高亮，不报错）');
});

// ── 大一统最后一步：全站链接不许再出现 index.html（2026-10-29）──────
//
// 判据：**构建产物**里的每个 href / data-path 都不能带 `index.html`。
// 索引页的网址一律是目录形式（`课程总览/`），首页是 `/`。
//
// 为什么这条必须做成闸门而不是「改一次就完了」：正文链接的 `.md → 网址` 换算是
// build.mjs Step 4 里的一处正则，只要有人在那儿写回 `.html`，**全站 60 多页会同时
// 退化**，而构建、其余测试、所有闸门都是绿的——只有肉眼看页面或对产物做字符串扫描
// 才看得见。这正是 2026-10-29 之前的状态。
test('产物里零 index.html 链接（索引页一律目录形式）', () => {
  const bad = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const p = path.join(dir, name);
      const st = statSync(p);
      if (st.isDirectory()) { walk(p); continue; }
      if (!name.endsWith('.html')) continue;
      const s = readFileSync(p, 'utf8');
      // 只查链接属性；`<script type="application/json">` 里的数据不是链接，
      // 但 index.html 出现在那儿同样是脏值，所以一并扫——反正目标是零。
      for (const m of s.matchAll(/(?:href|data-path)="([^"]*index\.html[^"]*)"/g)) {
        bad.push(`${path.relative(DIST, p)} → ${m[1]}`);
      }
    }
  };
  walk(DIST);
  assert.deepEqual(bad, [], `这些链接仍指向 index.html（应改成目录形式）：\n${bad.slice(0, 20).join('\n')}`);
});

test('页面五合一：<title>、面包屑、侧栏、H1 与网址末段必须同步（禁止 index | 标题）', () => {
  const SITE_NAME = 'S26-1 课程知识库';
  const navDoc = JSON.parse(readFileSync(path.join(DIST, 'assets/nav-structure.json'), 'utf8'));
  const labelByHref = new Map();
  const walkNav = (nodes) => {
    for (const n of nodes || []) {
      if (n.href != null) labelByHref.set(n.href, n.label);
      walkNav(n.children);
    }
  };
  walkNav(navDoc.nodes);

  const stripTags = (s) => s
    .replace(/<[^>]+>/g, '')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, ' ')
    .trim();

  const lastCrumbOf = (html) => {
    const cbm = /class="top-bar-breadcrumbs"[^>]*>([\s\S]*?)<\/(?:nav|div)>/i.exec(html);
    if (!cbm) return '';
    return [...cbm[1].matchAll(/<(?:span|a)[^>]*>([\s\S]*?)<\/(?:span|a)>/gi)]
      .map((m) => stripTags(m[1]))
      .filter((x) => x && x !== '/' && x !== '>' && x !== '›')
      .at(-1) || '';
  };

  const pageTitleOf = (html) => {
    const titleFull = stripTags((/<title>([\s\S]*?)<\/title>/i.exec(html) || ['', ''])[1]);
    const suffix = ` | ${SITE_NAME}`;
    return {
      titleFull,
      pageTitle: titleFull.endsWith(suffix) ? titleFull.slice(0, -suffix.length) : titleFull,
    };
  };

  const checkNavParity = (rel, href, h1, html, errs) => {
    const navLabel = labelByHref.get(href);
    if (navLabel === undefined) return;
    if (navLabel !== h1) errs.push(`${rel}：侧栏「${navLabel}」≠ H1「${h1}」`);
    const lastCrumb = lastCrumbOf(html);
    if (lastCrumb !== h1) errs.push(`${rel}：面包屑末项「${lastCrumb}」≠ H1「${h1}」`);
  };

  const checkNonHome = (rel, pageTitle, h1, html, errs) => {
    const href = rel.replace(/\/index\.html$/, '/');
    const seg = href.replace(/\/+$/, '').split('/').pop().replace(/\.html$/, '');
    if (pageTitle === 'index' || pageTitle !== h1) errs.push(`${rel}：<title>「${pageTitle}」≠ H1「${h1}」`);
    if (seg !== h1) errs.push(`${rel}：网址末段「${seg}」≠ H1「${h1}」`);
    checkNavParity(rel, href, h1, html, errs);
  };

  const checkOnePage = (rel, html, errs) => {
    if (rel === 'README.html') return;
    const { titleFull, pageTitle } = pageTitleOf(html);
    const h1 = stripTags((/<h1[^>]*>([\s\S]*?)<\/h1>/i.exec(html) || ['', ''])[1]);
    if (!h1) { errs.push(`${rel}：缺少 H1`); return; }
    if (rel !== 'index.html') { checkNonHome(rel, pageTitle, h1, html, errs); return; }
    if (titleFull !== SITE_NAME || h1 !== SITE_NAME) errs.push(`index.html：<title>=${titleFull} H1=${h1}`);
  };

  const collectHtml = (dir, out = []) => {
    for (const name of readdirSync(dir)) {
      const p = path.join(dir, name);
      if (statSync(p).isDirectory()) {
        const relDir = path.relative(DIST, p).replace(/\\/g, '/');
        if (relDir !== 'machine' && relDir !== 'tool') collectHtml(p, out);
      } else if (name.endsWith('.html')) out.push(p);
    }
    return out;
  };

  const errs = [];
  for (const p of collectHtml(DIST)) {
    checkOnePage(path.relative(DIST, p).replace(/\\/g, '/'), readFileSync(p, 'utf8'), errs);
  }
  assert.deepEqual(errs, [], `页面五合一不一致：\n${errs.slice(0, 20).join('\n')}`);
});
