// spa-router.test.mjs —— SPA 路由器与 SW 的测试（node:test 零依赖）。
// 运行：node --test plugins/spa-router.test.mjs（在 站点/ 下）
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { isRoutableHref, SPA_ROUTER_JS } from './spa-router.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ORIGIN = 'http://127.0.0.1:8899';

test('isRoutableHref：站内 html 链接可路由', () => {
  assert.equal(isRoutableHref('/课程总览/电子技术/index.html', ORIGIN), true);
  assert.equal(isRoutableHref('./other.html', ORIGIN), true);
  assert.equal(isRoutableHref('https://example.com/x.html', 'http://other'), false, '跨域不可路由');
});

test('isRoutableHref：锚点/协议/资源文件直通（不接管）', () => {
  assert.equal(isRoutableHref('#sec', ORIGIN), false, '纯锚点');
  assert.equal(isRoutableHref('mailto:a@b.c', ORIGIN), false);
  assert.equal(isRoutableHref('javascript:void(0)', ORIGIN), false);
  for (const ext of ['png', 'jpg', 'jpeg', 'webp', 'gif', 'svg', 'jxl', 'pdf', 'doc', 'txt', 'mp3', 'mp4']) {
    assert.equal(isRoutableHref(`/a/b.${ext}`, ORIGIN), false, `${ext} 应直通`);
  }
  assert.equal(isRoutableHref('/repo/S26-1_202609/tool/qsearch_labor/', ORIGIN), false, '独立工具页非 SPA');
  assert.equal(isRoutableHref('/tool/qsearch_labor/', ORIGIN), false, '独立工具页非 SPA');
  assert.equal(isRoutableHref('/repo/S26-1_202609/工具包/', ORIGIN), true, '工具包索引页仍为 SPA');
  assert.equal(isRoutableHref('/repo/S26-1_202609/工具包/index.html', ORIGIN), true, '工具包 index.html 仍为 SPA');
  assert.equal(isRoutableHref('/repo/S26-1_202609/工具包/自定义题库/', ORIGIN), false, '工具包下自定义题库非 SPA');
  assert.equal(isRoutableHref('/repo/S26-1_202609/工具包/题库编辑器/', ORIGIN), false, '工具包下题库编辑器非 SPA');
});

test('构建产物中的工具页共用 shirone-reader 外壳并符合五合一与内置外置题库契约', () => {
  const specs = [
    { dir: '工具包/自定义题库', title: '自定义题库', h1: '<h1 id="bank-title">自定义题库</h1>', kind: 'search' },
    { dir: '工具包/题库编辑器', title: '题库编辑器', h1: '<h1>题库编辑器</h1>', kind: 'editor' },
  ];
  for (const spec of specs) {
    const toolHtmlPath = path.join(path.dirname(new URL(import.meta.url).pathname), '../dist', spec.dir, 'index.html');
    if (!fs.existsSync(toolHtmlPath)) return;
    const html = fs.readFileSync(toolHtmlPath, 'utf8');
    assert.match(html, /class="m3-drawer"/, '缺少左侧抽屉');
    assert.match(html, /assets\/favicon\/brand\.webp/, '缺少侧栏动态 brand.webp');
    assert.match(html, /assets\/theme\/shirone-reader\.css\?v=[0-9a-f]{10}/, '未复用主站主题样式');
    assert.match(html, /assets\/app\.js\?v=[0-9a-f]{10}/, '未复用主站核心脚本');
    assert.match(html, /data-slash-owner="tool"/, '未声明 / 快捷键归工具所有');
    assert.match(html, /localStorage\.getItem\("theme-hue"\)/, '未复用主站首帧防闪脚本');
    assert.match(html, /<nav class="top-bar-breadcrumbs" aria-label="当前路径">/, '缺少顶栏面包屑');
    assert.match(html, /<a href="\.\.\/\.\.\/工具包\/" data-path="工具包\/">工具包<\/a>/, '面包屑缺少可点工具包父链');
    assert.match(html, new RegExp(`aria-current="page">${spec.title}</span>`), '面包屑缺少当前工具页');
    assert.match(html, new RegExp(`<title>${spec.title} \\| S26-1_202609</title>`), '五合一：<title> 不一致');
    assert.ok(html.includes(spec.h1), '五合一：H1 不一致');
    assert.match(html, /id="qbank-practice-mount"/, '缺少顶栏 qbank-practice 挂载点');
    assert.match(html, /assets\/qbank-practice\/qbank-practice\.iife\.js\?v=[0-9a-f]{10}/, '缺少 qbank-practice 脚本');
    assert.match(html, /assets\/qbank-practice\/qbank-practice\.css\?v=[0-9a-f]{10}/, '缺少 qbank-practice 样式');
    assert.match(html, /id="qbank-stage-mount"/, '缺少顶栏 qbank-stage 挂载点');
    assert.match(html, /assets\/qbank-stage\/qbank-stage\.iife\.js\?v=[0-9a-f]{10}/, '缺少 qbank-stage 脚本');
    assert.match(html, /assets\/qbank-stage\/qbank-stage\.css\?v=[0-9a-f]{10}/, '缺少 qbank-stage 样式');
    assert.match(html, new RegExp(`data-site-path="${spec.dir}/"`), '五合一：网址末段不一致');
    assert.match(html, /id="stale-page-indicator"/, '缺少顶栏旧页更新指示器');
    assert.match(html, /name="machine-hash" content="[0-9a-f]{16}"/, 'machine-hash 未回填');
    assert.match(html, /主站代码 <a[^>]+>AGPL-3\.0<\/a>\s*\/\s*工具 <a[^>]+>MPL-2\.0<\/a>/, '页脚许可不符合全站统一双轨标示');
    assert.match(html, /本站仅作个人学习整理，原题与教材版权归原权属方所有；工具均为纯本地离线运行，导入文件不会离开浏览器。/, '页脚缺少统一声明');
    assert.match(html, new RegExp(`\\.\\.\\/\\.\\.\\/${spec.dir}\\/tool\\.css\\?v=[0-9a-f]{10}`), '工具 CSS 未加版本戳');
    assert.match(html, new RegExp(`\\.\\.\\/\\.\\.\\/${spec.dir}\\/tool\\.js\\?v=[0-9a-f]{10}`), '工具 JS 未加版本戳');
    assert.doesNotMatch(html, /__SITE_MACHINE_HASH__/, '残留 machine-hash 占位符');
    if (spec.kind === 'search') {
      assert.match(html, /id="import-btn"/, '自定义题库缺少导入按钮');
      assert.match(html, /id="builtin-bank-select"/, '自定义题库缺少内置题库选择器');
      assert.match(html, /<script id="builtin-banks" type="application\/json">/, '自定义题库缺少外置题库清单');
      assert.match(html, /id="drop-overlay"/, '自定义题库缺少拖放层');
      assert.match(html, /id="jsonl-spec"/, '自定义题库缺少 JSONL 规范');
      assert.match(html, /id="jsonl-example"/, '自定义题库缺少 JSONL 示例');
    } else if (spec.kind === 'editor') {
      assert.match(html, /id="editor-form"/, '题库编辑器缺少表单');
      assert.match(html, /id="output-menu"/, '题库编辑器缺少输出菜单');
      assert.match(html, new RegExp(`\\.\\.\\/\\.\\.\\/${spec.dir}\\/qbank-preview\\.css\\?v=[0-9a-f]{10}`), '题库编辑器预览 CSS 未加版本戳');
    }
  }
});

function assertToolManifestKeysConsumed(toolName, dir, buildSrc) {
  const manifestPath = path.join(dir, 'tool.json');
  if (!fs.existsSync(manifestPath)) return;
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  for (const k of Object.keys(manifest)) {
    assert.match(buildSrc, new RegExp(`manifest\\.${k}\\b`),
      `${toolName}/tool.json 存在未被 build.mjs 消费的字段：${k}`);
  }
  const parent = manifest.parent && typeof manifest.parent === 'object' ? manifest.parent : {};
  for (const pk of Object.keys(parent)) {
    assert.match(buildSrc, new RegExp(`manifest\\.parent\\??\\.${pk}\\b`),
      `${toolName}/tool.json parent 存在未被 build.mjs 消费的字段：${pk}`);
  }
}

function assertToolBankKeysInSchema(toolName, dir, allowedKeys) {
  const bankPath = path.join(dir, 'bank.jsonl');
  if (!fs.existsSync(bankPath)) return;
  const allowedSet = new Set(allowedKeys);
  const lines = fs.readFileSync(bankPath, 'utf8').split(/\r?\n/).filter((l) => l.trim());
  for (const [idx, line] of lines.entries()) {
    const obj = JSON.parse(line);
    for (const k of Object.keys(obj)) {
      assert.ok(allowedSet.has(k), `${toolName}/bank.jsonl 第 ${idx + 1} 行含未声明字段 "${k}"`);
    }
  }
}

function resolveToolJsPath(dir) {
  const manifestPath = path.join(dir, 'tool.json');
  if (!fs.existsSync(manifestPath)) return null;
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const scriptRef = (manifest.scripts || []).find((f) => f.endsWith('tool.js'));
  if (!scriptRef) return null;
  if (scriptRef.startsWith('npm:')) {
    return path.resolve(HERE, '..', 'node_modules', scriptRef.slice(4));
  }
  return path.resolve(dir, scriptRef);
}

function assertToolJsSchemaConsumed(toolName, dir) {
  const toolJsPath = resolveToolJsPath(dir);
  if (!toolJsPath || !fs.existsSync(toolJsPath)) return;
  const toolJs = fs.readFileSync(toolJsPath, 'utf8');
  const m = /const ALLOWED_KEYS = new Set\(\[([\s\S]*?)\]\);/.exec(toolJs);
  assert.ok(m, `${toolName}/tool.js 缺少 ALLOWED_KEYS`);
  const allowedKeys = [...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1]);
  for (const k of allowedKeys) {
    assert.match(toolJs, new RegExp(`\\b(?:item|record|out)\\.${k}\\b`),
      `${toolName}/tool.js 的 ALLOWED_KEYS 字段 "${k}" 没有被 item/record/out.${k} 消费`);
  }
  assertToolBankKeysInSchema(toolName, dir, allowedKeys);
}

test('死字段闸门：tool.json / tool.js ALLOWED_KEYS / bank.jsonl 每个字段都必须有真实消费者', () => {
  const siteDir = path.join(HERE, '..');
  const toolRoot = path.join(siteDir, 'tool');
  const buildSrc = fs.readFileSync(path.join(siteDir, 'build.mjs'), 'utf8');
  for (const ent of fs.readdirSync(toolRoot, { withFileTypes: true })) {
    if (!ent.isDirectory() || ent.name.startsWith('_')) continue;
    const dir = path.join(toolRoot, ent.name);
    assertToolManifestKeysConsumed(ent.name, dir, buildSrc);
    assertToolJsSchemaConsumed(ent.name, dir);
  }
});

test('isRoutableHref：空与缺省不可路由', () => {
  assert.equal(isRoutableHref('', ORIGIN), false);
  assert.equal(isRoutableHref(null, ORIGIN), false);
});

test('SPA_ROUTER_JS 源码形状：三个 reset 钩子调用与兜底都在', () => {
  const src = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  assert.ok(src.includes('__glossaryReset'), '调 glossary reset');
  assert.ok(src.includes('__readerRescan'), '调 reader rescan');
  assert.ok(src.includes('__disclosureOpen'), '调 disclosure open');
  assert.ok(src.includes('replaceWith'), '正文替换用 replaceWith');
  assert.ok(src.includes('pushState') && src.includes('popstate'), '前进后退');
  assert.ok(src.includes('location.href = url'), '失败兜底整页跳转');
});

test('SPA 路由必须支持 soft 模式（便利函数调用不许整页重载）', () => {
  // 整页重载会销毁 document，导致正在执行中的页面会话状态中断。
  // 站内导航工具调用传 soft=true，让路由任何失败都上报而不是整页跳转。
  const src = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  assert.match(src, /function navigate\(rawUrl, hash, push, opts4\)/, 'navigate 要收第 4 参');
  assert.ok(src.includes('if (soft) throw err'), '路由失败时 soft 必须 reject');
  assert.ok(/if \(soft\) throw new Error\("not_a_site_page"\)/.test(src),
    '结构不符时 soft 也必须上报');
  // 反向断言：soft 分支绝不能落回 location.href。
  const guard = src.indexOf('if (soft) throw err');
  const bar = src.indexOf('location.href = url', guard);
  assert.ok(guard > 0, '缺少 soft 守卫');
  assert.ok(bar > guard, 'soft 守卫必须在整页跳之前');
});

test('SPA 换页必须同步顶栏面包屑与 meta chip 条（2026-10-28 修的 bug）', () => {
  // 站长原话：「页面大标题上方那栏，永远是刚进站那页的信息」。
  // 根因：面包屑烘死在每页 HTML 里、又在 .article-content 之外，
  // 而 SPA 只换 article-content / m3-toc / title——文案从上线起就没更新过。
  //
  // 2026-10-30：正文那条 .m3-breadcrumb 已删（只留顶栏），所以这里断言
  // **只同步顶栏**，并额外钉住正文那条不许回来。
  const src = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  assert.ok(src.includes('".top-bar-breadcrumbs"'), '未同步顶栏面包屑');
  assert.ok(!src.includes('".m3-breadcrumb"'), '正文面包屑已删，不该再出现在换页清单里');
  assert.ok(src.includes('".meta-chip-bar"'), '未同步 meta chip 条');
  // 统一走 syncOptionalBlock 做三态同步：有→有替换、有→无删除、无→有插回
  assert.match(src, /function syncOptionalBlock\(doc, sel, placeFn\)/, '缺少三态同步 helper');
  assert.match(src, /else if \(curEl && !nextEl\) curEl\.remove\(\)/, '新页无可选块时未删除旧页的');
  assert.match(src, /syncOptionalBlock\(doc, "\.meta-chip-bar", function \(el\) \{ nextMain\.before\(el\); \}\)/, '无→有跳转时未补插 meta chip 条');
  assert.ok(src.includes('".m3-paging-container"'), '未同步分页卡 .m3-paging-container');
  assert.match(src, /syncOptionalBlock\(doc, "\.m3-paging-container", function \(el\) \{ nextMain\.after\(el\); \}\)/, '无→有跳转时未补插分页卡');
});

test('SPA 换页清单：注释里列的块数与代码实际替换的一致', () => {
  // 防止「注释说换三块、代码悄悄少换一块」这类不一致再回来
  const src = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  for (const sel of ['.article-content', '.m3-toc', '.top-bar-breadcrumbs',
                     '.meta-chip-bar', '.m3-paging-container', '.site-footer']) {
    assert.ok(src.includes(sel), `替换清单漏了 ${sel}`);
  }
});

test('SPA 对称整页跳：从工具页跳出不拦截点击，shell 同步替换 .site-footer', () => {
  const makeRouterEnv = ({ pathname, slashOwner }) => {
    const docListeners = {};
    const curFooter = { replacedWith: null, replaceWith(el) { this.replacedWith = el; }, remove() {} };
    const nextFooter = { tag: 'next-footer' };
    const curAttrs = { 'data-nav-path': 'nav.json', 'data-pages-path': 'pages.json' };
    const document = {
      documentElement: { getAttribute: (k) => curAttrs[k] || null, setAttribute(k, v) { curAttrs[k] = v; } },
      body: { getAttribute: (k) => (k === 'data-slash-owner' ? slashOwner : null), setAttribute() {} },
      addEventListener: (ev, fn) => { (docListeners[ev] ||= []).push(fn); },
      querySelector: (sel) => (sel === '.site-footer' ? curFooter : null),
      getElementById: () => null,
    };
    const window = {
      location: { origin: ORIGIN, pathname, search: '', hash: '', href: `${ORIGIN}${pathname}` },
      scrollY: 0, pageYOffset: 0,
      history: { state: null, replaceState() {}, pushState() {} },
      addEventListener() {},
      scrollTo() {},
      requestAnimationFrame: (fn) => fn(),
    };
    const nextDoc = {
      documentElement: { getAttribute: () => null },
      body: { getAttribute: () => null },
      querySelector: (sel) => (sel === '.site-footer' ? nextFooter : null),
      getElementById: () => null,
    };
    class DOMParser { parseFromString() { return nextDoc; } }
    const ctx = vm.createContext({
      window, document, location: window.location, history: window.history,
      URL, DOMParser, Object, Array, String, Number, Boolean, Promise, setTimeout, fetch: async () => { throw new Error('unexpected fetch'); },
    });
    vm.runInContext(SPA_ROUTER_JS, ctx);
    return { window, docListeners, curFooter, nextFooter };
  };

  // 1) 从工具页点击普通页链接：不得 preventDefault（交给浏览器整页跳）
  for (const cfg of [
    { pathname: '/repo/S26-1_202609/工具包/自定义题库/', slashOwner: 'tool' },
    { pathname: '/tool/qsearch_labor/', slashOwner: null },
  ]) {
    const env = makeRouterEnv(cfg);
    let prevented = false;
    const fakeLink = {
      target: '',
      href: `${ORIGIN}/repo/S26-1_202609/`,
      hasAttribute: () => false,
      getAttribute: (k) => (k === 'href' ? '../../' : k === 'data-path' ? 'README.md' : null),
    };
    env.docListeners.click[0]({
      defaultPrevented: false, button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false,
      target: { closest: () => fakeLink },
      preventDefault() { prevented = true; },
    });
    assert.equal(prevented, false, `${cfg.pathname} 跳出工具页时不得被 SPA 拦截`);
  }

  // 2) shell 模块热替换时同步 .site-footer
  const env = makeRouterEnv({ pathname: '/repo/S26-1_202609/', slashOwner: null });
  const ok = env.window.__spaApplyHtml('<html></html>', { modules: ['shell'] });
  assert.equal(ok, true);
  assert.equal(env.curFooter.replacedWith, env.nextFooter, 'shell 模块须替换 .site-footer');
});

test('三个插件真的暴露了 reset 钩子（构建产物检查）', () => {
  const g = fs.readFileSync(path.join(HERE, '../dist/assets/plugins/symbols-bubble.js'), 'utf8');
  assert.ok(g.includes('__glossaryReset'), 'symbols-bubble 暴露 __glossaryReset');
  const d = fs.readFileSync(path.join(HERE, '../dist/assets/plugins/disclosure-anchor.js'), 'utf8');
  assert.ok(d.includes('__disclosureOpen'), 'disclosure-anchor 暴露 __disclosureOpen');
  const t = fs.readFileSync(path.join(HERE, '../dist/assets/theme/shirone-reader.js'), 'utf8');
  assert.ok(t.includes('__readerRescan'), 'shirone-reader 暴露 __readerRescan');
});

// ⭐ SW 已根除（2026-10-23 用户定案：长任务要「永远新鲜的页面」——SW 的
// stale-while-revalidate 会先出旧缓存、下次才生效，模型连跳十几页会拿到上一版 HTML；
// 资产缓存由浏览器 HTTP 缓存 + CDN + 站点自带 ?v=<内容哈希> 接管）。旧的两个
// 形状测试随 sw.js 一起退役，换成根除后的守卫：
//   ① 产物里没有 sw.js、页面里没有注册行（防「复活」）
//   ② 一次性清理脚本在场（老用户旧 SW 的退役通道，跑一两周后连它一起删）

test('SW 根除：产物无 sw.js、页面无注册行（防复活）', () => {
  assert.ok(!fs.existsSync(path.join(HERE, '../dist/sw.js')), 'dist/sw.js 不得存在');
  const page = fs.readFileSync(path.join(HERE, '../dist/index.html'), 'utf8');
  assert.ok(!page.includes('serviceWorker.register'), '页面不得注册 SW');
  assert.ok(!/"sw\.js"/.test(page), '页面不得引用 sw.js');
});

test('SW 根除：一次性清理脚本在场且被页面引用（老用户退役通道）', () => {
  const kill = fs.readFileSync(path.join(HERE, '../dist/assets/plugins/sw-kill.js'), 'utf8');
  assert.ok(kill.includes('unregister'), '清理脚本必须反注册');
  assert.ok(kill.includes('caches.delete') || kill.includes('caches.keys'), '清理脚本必须清缓存');
  assert.ok(kill.includes('sw_killed'), '必须有去重标记（清完变 no-op）');
  const page = fs.readFileSync(path.join(HERE, '../dist/index.html'), 'utf8');
  const hasRef = page.includes('sw-kill.js') || (page.includes('assets/app.js') && fs.readFileSync(path.join(HERE, '../dist/assets/app.js'), 'utf8').includes('sw_killed'));
  assert.ok(hasRef, '页面必须引用清理脚本（直连或打入 app.js）');
});


test('① 旧缓存页防御：读不到侧栏形状时 active 不被清空（return undefined = 不动）', () => {
  const src = fs.readFileSync(path.join(HERE, 'drawer-sync.mjs'), 'utf8');
  // 阶段一（2026-10-21）：数据源从「侧栏 DOM 的 data-path」换成 `#nav-structure-json`，
  // 但「无证据时不动」这条守卫语义**原样保留**——只是证据的形式变了。
  assert.ok(src.includes('无侧栏形状') || src.includes('无证据时不动'),
    '设计原则注释在（无 JSON 时不动）');
  assert.match(src, /if \(!json \|\| !json\.nodes\) return undefined/,
    '读不到 nav JSON 时返回 undefined（保留烘焙态，不清空强调栏）');
});

// ② SW 版本握手测试随 sw-template.js 一起退役（SW 已根除，见上方根除守卫测试）。

test('③ 兜底分级：网络失败先 cache:reload 重试再整页跳', () => {
  const src = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  assert.ok(src.includes('cache: "reload"'), 'reload 重试存在');
});

test('④ 锚点跳转单次返回与原点滚动恢复（不重复入栈、不回到页首）', () => {
  const spa = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  const disc = fs.readFileSync(path.join(HERE, 'disclosure-anchor.mjs'), 'utf8');
  // disclosure-anchor 的 __disclosureOpen 不得再改写 location.hash（否则多压一次历史）
  const openFn = disc.slice(disc.indexOf('window.__disclosureOpen'));
  assert.ok(!openFn.includes('location.hash ='), '__disclosureOpen 不得改写 location.hash');
  // spa-router 在 pushState 前保存当前 scrollY，并在 popstate 时恢复
  assert.ok(spa.includes('saveScrollToHistory'), '跳转前应保存当前滚动位置到 history.state');
  assert.ok(spa.includes('restoreScrollY'), 'popstate 应恢复离开前的滚动位置');
  assert.ok(spa.includes('nextKey === currentPathKey'), '同页 hash 后退不应重载正文');
});

test('⑤ SPA 换页 TOC 三态同步：有→有替换、有→无移除、无→有插回', () => {
  const spa = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  assert.match(spa, /if \(nextEl && curEl\) curEl\.replaceWith\(nextEl\)/, '有→有必须 replaceWith');
  assert.match(spa, /else if \(curEl && !nextEl\) curEl\.remove\(\)/, '有→无必须删除旧 TOC');
  assert.match(spa, /syncOptionalBlock\(doc, "\.m3-toc",/, 'TOC 必须走三态同步 helper');
  assert.match(spa, /cw\.after\(el\)|lb\.appendChild\(el\)/, '无→有必须插入新 TOC');
  assert.ok(spa.includes('__focusAnchorTarget'), '跨页带 hash 跳转应交由 __focusAnchorTarget 对齐并跟随高亮');
});

test('⑥ 已删除目录宽度拖拽（toc-resizer），保留侧边栏宽度拖拽', () => {
  const reader = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/js')), 'utf8');
  const css = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/css')), 'utf8');
  const buildSrc = fs.readFileSync(path.join(HERE, '../build.mjs'), 'utf8');
  const distHome = fs.readFileSync(path.join(HERE, '../dist/index.html'), 'utf8');
  assert.ok(!reader.includes('toc-resizer') && !reader.includes('shirone-toc-width'), 'JS 不应再有目录宽度拖拽');
  assert.ok(!css.includes('.toc-resizer'), 'CSS 不应再有 .toc-resizer');
  assert.ok(!buildSrc.includes('id="toc-resizer"') && !distHome.includes('id="toc-resizer"'), 'HTML 不应再生成 #toc-resizer');
  assert.ok(reader.includes('sidebar-resizer') && buildSrc.includes('id="sidebar-resizer"'), '侧边栏宽度拖拽应保留');
});

function createClassList(init = []) {
  const set = new Set(init);
  return {
    add: (...xs) => xs.forEach((x) => set.add(x)),
    remove: (...xs) => xs.forEach((x) => set.delete(x)),
    contains: (x) => set.has(x),
    toggle: (x, force) => (force === undefined ? (set.has(x) ? (set.delete(x), false) : (set.add(x), true)) : (force ? (set.add(x), true) : (set.delete(x), false))),
  };
}

function makeFakeReaderEnv() {
  const listeners = { win: {}, doc: {} };
  const addTo = (map) => (ev, fn) => { (map[ev] ||= []).push(fn); };
  let scrollY = 0;
  let tocItems = [];
  let headings = [];
  const docEl = {
    lang: 'zh-CN', scrollHeight: 3000, clientHeight: 900, style: { setProperty() {} },
    _attrs: { 'data-theme': 'light' },
    getAttribute(k) { return this._attrs[k] || null; },
    setAttribute(k, v) { this._attrs[k] = String(v); },
  };
  const makeNode = (tag, id, docY, parent = null) => ({
    tagName: tag.toUpperCase(), id, docY, isConnected: true, parentElement: parent,
    open: true, classList: createClassList(), dataset: {}, style: {},
    getAttribute: () => null, closest: () => null,
    getBoundingClientRect: () => ({ top: docY - scrollY, bottom: docY - scrollY + 32, height: 32, width: 200 }),
    compareDocumentPosition(other) { return docY < other.docY ? 4 : 2; },
  });
  const makeTocLink = (id) => {
    const item = { classList: createClassList(['toc-item']), closest: () => null, getBoundingClientRect: () => ({ top: 0, bottom: 20, height: 20 }) };
    const link = { getAttribute: (k) => (k === 'href' ? `#${id}` : null), closest: (sel) => (sel === '.toc-item' ? item : null) };
    item.link = link;
    return { item, link };
  };
  const body = { classList: createClassList(), style: {}, appendChild() {} };
  const document = {
    documentElement: docEl, body, readyState: 'complete',
    addEventListener: addTo(listeners.doc),
    getElementById: (id) => headings.find((h) => h.id === id) || null,
    querySelectorAll: (sel) => (sel === '.toc-item a' ? tocItems.map((t) => t.link) : sel.includes('h2') ? headings : []),
    querySelector: () => null,
  };
  const window = {
    innerWidth: 1440, innerHeight: 900, location: { origin: 'http://x', pathname: '/p.html', search: '', hash: '', href: 'http://x/p.html' },
    history: { state: null, replaceState(s) { this.state = s; }, pushState(s, _t, h) { this.state = s; window.location.hash = h; } },
    addEventListener: addTo(listeners.win), removeEventListener() {},
    scrollTo(optsOrX, yArg) {
      scrollY = typeof optsOrX === 'object' ? optsOrX.top : yArg;
      (listeners.win.scroll || []).forEach((fn) => fn());
    },
    matchMedia: () => ({ matches: false }),
    document,
  };
  Object.defineProperty(window, 'scrollY', { get: () => scrollY });
  const env = {
    window, document, localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    getComputedStyle: () => ({ scrollMarginTop: '72px', getPropertyValue: () => '60' }),
    requestAnimationFrame: (fn) => { fn(); return 1; }, cancelAnimationFrame() {},
    setTimeout: () => 1, clearTimeout() {}, Node: { DOCUMENT_POSITION_FOLLOWING: 4, DOCUMENT_POSITION_CONTAINED_BY: 16 },
    URL, AbortController, performance: { now: () => Date.now() },
    setPage(list) {
      headings = list.map((x) => makeNode('h2', x.id, x.y));
      tocItems = list.map((x) => makeTocLink(x.id));
    },
    activeId() { const hit = tocItems.find((t) => t.item.classList.contains('active')); return hit ? hit.link.getAttribute('href').slice(1) : ''; },
    scrollToY(y) { window.scrollTo({ top: y }); },
    emitScroll() { (listeners.win.scroll || []).forEach((fn) => fn()); },
  };
  return env;
}

test('⑦ 运行时验证：无目录页启动后 SPA 补插目录 + 点击跳转高亮跟随', async () => {
  const readerJs = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/js')), 'utf8');
  const env = makeFakeReaderEnv();
  const ctx = vm.createContext({ ...env, location: { pathname: '/', search: '', hash: '' }, navigator: { clipboard: { writeText: async () => {} } }, Set, Array, Math, Number, String, Boolean, Object, Promise, Date });
  vm.runInContext(readerJs, ctx);

  // 1) 首屏无 TOC → SPA 切到有 TOC 页面并调 __readerRescan
  env.setPage([{ id: 's1', y: 300 }, { id: 's2', y: 1200 }, { id: 's3', y: 2100 }]);
  env.window.__readerRescan();
  env.scrollToY(1150);
  assert.equal(env.activeId(), 's2', '无 TOC 页切入有 TOC 页后 ScrollSpy 应立即生效');

  // 2) 点击跳转居中落位（top=460 > 90）时目录高亮仍必须跟随目标 s3，不回退到 s2
  await env.window.__focusAnchorTarget('#s3', { mode: 'arrival' });
  assert.equal(env.activeId(), 's3', '点击/到达跳转居中后高亮必须停在 s3');
  env.emitScroll();
  assert.equal(env.activeId(), 's3', '稳定后额外 scroll 事件不得把高亮拉回 s2');

  // 3) 向上大幅回滚离开 s3 → 自动切回 s1
  env.scrollToY(250);
  assert.equal(env.activeId(), 's1', '向上回滚离开目标后应切回上方节 s1');
});

test('⑧ 顶栏模块化刷新：复用 Birthright machine-hash，已取缔底部悬浮窗，原地热替换不整页刷新', () => {
  const buildSrc = fs.readFileSync(path.join(HERE, '../build.mjs'), 'utf8');
  assert.ok(buildSrc.includes('id="stale-page-indicator"'), '顶栏缺少 #stale-page-indicator');
  assert.ok(buildSrc.includes('id="stale-refresh-btn"'), '顶栏缺少 #stale-refresh-btn 小漩涡按钮');
  assert.ok(buildSrc.includes('patchMachineHash'), 'build.mjs 未将 Birthright machineHash 回填全站 HTML');

  const cssSrc = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/css')), 'utf8');
  assert.ok(!cssSrc.includes('.stale-page-toast'), '底部悬浮窗 CSS 应已彻底移除');
  assert.ok(cssSrc.includes('.stale-top-indicator'), '缺少顶栏提示条样式');

  const readerJs = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/js')), 'utf8');
  assert.ok(!readerJs.includes('stale-page-toast'), '底部悬浮窗 JS 应已彻底移除');
  assert.ok(readerJs.includes('cache: "reload"'), '后台比对必须用 reload 顺手覆盖 HTTP 缓存');
  assert.ok(readerJs.includes('diffVersionModules'), '缺少模块化版本 diff');
  assert.ok(readerJs.includes('window.__spaApplyHtml'), '小漩涡点击须优先原地热替换不刷新页面');
  assert.ok(readerJs.includes('cached.pageVer !== remote.pageVer') && readerJs.includes('MISSING_META_IS_STALE && !hasBothMachine'),
    'content 过期判定须只看 page-ver（html 自哈希）');
  assert.ok(readerJs.includes('hasBothMachine && cached.machineHash !== remote.machineHash'),
    '非内容过期判定须只看 Birthright machine-hash');
  assert.ok(!readerJs.includes('site-latest-ver'), '不再维护多余的 site-latest-ver 存储');
  assert.ok(readerJs.includes('isToolPage() && changed.includes("content")'), '工具页正文变更须整页重载以免破坏事件绑定');
  assert.ok(readerJs.includes('"visibilitychange"'), '切回标签页时必须懒检查');
  assert.ok(readerJs.includes('e.persisted'), 'bfcache 恢复时必须懒检查');

  const spaSrc = fs.readFileSync(path.join(HERE, 'spa-router.mjs'), 'utf8');
  assert.ok(!spaSrc.includes('stale-page-toast'), 'SPA 路由不应再残留底部悬浮窗引用');
  assert.ok(spaSrc.includes('window.__spaApplyHtml'), 'SPA 路由须暴露 __spaApplyHtml 供模块化热替换');
  assert.ok(spaSrc.includes('swapThemeCss'), 'SPA 路由须支持样式表无闪烁热替换');
  assert.ok(spaSrc.includes('swapDrawerNav'), 'SPA 路由须支持非内容更新时原地替换侧栏并清缓存');
  assert.ok(!spaSrc.includes('site-latest-ver'), 'SPA 路由不再维护多余的 site-latest-ver 存储');
  assert.ok(spaSrc.includes('window.__staleCheck(true, { autoApply: true })'), 'SPA 秒开切页后须按两个量无感应用更新');

  // 产物校验：Birthright 与首页 machine-hash 必须完全同源，且无占位符残留
  const birthright = fs.readFileSync(path.join(HERE, '../dist/machine/Birthright.html'), 'utf8');
  const bMatch = /<meta\s+name="machine-hash"\s+content="([^"]+)"/i.exec(birthright);
  assert.ok(bMatch, 'Birthright.html 缺少 machine-hash');
  const indexHtml = fs.readFileSync(path.join(HERE, '../dist/index.html'), 'utf8');
  assert.ok(!indexHtml.includes('__SITE_MACHINE_HASH__'), 'index.html 残留 machine-hash 占位符');
  assert.ok(indexHtml.includes(`<meta name="machine-hash" content="${bMatch[1]}">`),
    'index.html 的 machine-hash 必须与 Birthright.html 完全一致');
  assert.ok(indexHtml.includes('id="stale-page-indicator"') && indexHtml.includes('id="stale-refresh-btn"'),
    'index.html 顶栏缺少旧页提示或小漩涡按钮');
  assert.ok(!indexHtml.includes('stale-page-toast'), 'index.html 不得残留底部悬浮窗');
});

test('⑨ 运行时验证：两量解耦（page-ver 管内容 / machine-hash 管非内容）', async () => {
  const readerJs = fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/js')), 'utf8');
  const readerZh = JSON.parse(fs.readFileSync(fileURLToPath(import.meta.resolve('shirone-reader/locales/zh-CN.json')), 'utf8'));
  const env = makeFakeReaderEnv();
  env.window.SHIRONE_READER_CONFIG = { lang: 'zh-CN', messages: readerZh };
  let barHidden = true;
  let barText = '';
  const applyCalls = [];
  let remoteHtml = '';
  const staleBar = {
    get hidden() { return barHidden; },
    set hidden(v) { barHidden = v; },
    querySelector: (s) => (s === '.stale-top-indicator__text' ? { set textContent(v) { barText = v; }, get textContent() { return barText; } } : null),
  };
  const origGetById = env.document.getElementById;
  env.document.getElementById = (id) => (id === 'stale-page-indicator' ? staleBar : origGetById(id));
  env.document.querySelector = (s) => {
    if (s === 'meta[name="machine-hash"]') return { getAttribute: () => 'oldhash000000000' };
    if (s === 'meta[name="page-ver"]') return { getAttribute: () => 'page111111' };
    if (s === 'script[src*="assets/app.js?v="]') return { getAttribute: () => './assets/app.js?v=js11111111' };
    return null;
  };
  env.document.body.getAttribute = () => null;
  let reloadCalls = 0;
  const location = { pathname: '/repo/S26-1_202609/', search: '', reload: () => { reloadCalls += 1; } };
  env.window.__spaApplyHtml = (_html, opts) => { applyCalls.push(opts.modules); return true; };
  const fetch = async () => ({ ok: true, text: async () => remoteHtml });
  const ctx = vm.createContext({
    ...env,
    location,
    fetch,
    navigator: { clipboard: { writeText: async () => {} } },
    Set, Array, Math, Number, String, Boolean, Object, Promise, Date,
  });
  vm.runInContext(readerJs, ctx);

  const diff = env.window.__staleDiffModules;
  // 1) 仅 machine-hash 变化 → 只换非内容（shell），不标内容旧
  assert.deepEqual(
    [...diff(
      { pageVer: 'p1', machineHash: 'aaa', jsVer: 'j1' },
      { pageVer: 'p1', machineHash: 'bbb', jsVer: 'j1' },
    )],
    ['shell'],
    '仅 machine-hash 变化须只标记 shell',
  );
  // 2) 仅 page-ver 变化 → 只换内容（content），不标非内容旧
  assert.deepEqual(
    [...diff(
      { pageVer: 'p1', machineHash: 'aaa', jsVer: 'j1' },
      { pageVer: 'p2', machineHash: 'aaa', jsVer: 'j1' },
    )],
    ['content'],
    '仅 page-ver 变化须只标记 content',
  );
  // 3) 仅 shell 变化时即使非 autoApply 也静默替换非内容，不弹提示条
  remoteHtml = '<meta name="page-ver" content="page111111"><meta name="machine-hash" content="newhash000000000">'
    + '<script src="./assets/app.js?v=js11111111"></script>';
  env.window.__staleCheck(true);
  await new Promise((r) => setTimeout(r, 10));
  assert.deepEqual(applyCalls.map((a) => [...a]), [['shell']], '仅 shell 变化须静默只换非内容');
  assert.equal(barHidden, true, '仅 shell 变化不得弹出提示条');

  // 4) SPA autoApply：content + shell 一起变化时静默全换
  remoteHtml = '<meta name="page-ver" content="page222222"><meta name="machine-hash" content="newhash000000000">'
    + '<script src="./assets/app.js?v=js11111111"></script>';
  env.window.__staleCheck(true, { autoApply: true });
  await new Promise((r) => setTimeout(r, 10));
  assert.deepEqual([...applyCalls[1]], ['content', 'shell'], 'autoApply 须同时换内容与非内容');
  assert.equal(barHidden, true, 'autoApply 成功后顶栏提示须保持隐藏');

  // 5) js 变化不得静默应用，须显示提示条
  remoteHtml = '<meta name="page-ver" content="page111111"><meta name="machine-hash" content="newhash000000000">'
    + '<script src="./assets/app.js?v=js99999999"></script>';
  env.window.__staleCheck(true, { autoApply: true });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(applyCalls.length, 2, 'js 变化不得静默应用');
  assert.equal(barHidden, false, 'js 变化须显示提示条');
  assert.match(barText, /脚本/, '提示条须标明脚本更新');

  // 6) 工具页正文变化不得静默替换 DOM（否则破坏 tool.js 事件绑定）
  location.pathname = '/repo/S26-1_202609/工具包/自定义题库/';
  env.document.body.getAttribute = (k) => (k === 'data-slash-owner' ? 'tool' : null);
  remoteHtml = '<meta name="page-ver" content="page999999"><meta name="machine-hash" content="oldhash000000000">'
    + '<script src="./assets/app.js?v=js11111111"></script>';
  env.window.__staleCheck(true, { autoApply: true });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(applyCalls.length, 2, '工具页正文变化不得静默替换');
  assert.equal(reloadCalls, 0, '工具页正文变化不得未经确认自动重载');
  assert.equal(barHidden, false, '工具页正文变化须显示提示条');
  assert.match(barText, /内容/, '提示条须标明内容更新');
});
