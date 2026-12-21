// spa-router.mjs —— 站内不重载导航（SPA）+ 三个插件的 reset 钩子调度。
//
// ## 设计（2026-10-17 大重构方案 §4）
// 首屏完整 HTML（服务端渲染照旧——直接访问与爬虫拿到全页）；站内点击链接时：
//   fetch 目标页 → DOMParser 解析 → 替换六块：
//     ① .article-content（正文）
//     ② .m3-toc（右侧目录）
//     ③ <title>
//     ④ 面包屑：**只有顶栏** .top-bar-breadcrumbs（正文那条 2026-10-30 已删）
//     ⑤ .meta-chip-bar（状态/日期/更新/来源 chip，三态同步）
//     ⑥ .m3-paging-container（上一节/下一节分页卡，三态同步）
//
// ⚠️ 2026-10-28 修（站长指出「大标题上方那栏永远是刚进站那页的信息」）：
// 面包屑此前**不在替换清单里**，所以站点内跳转后它一直显示初页的路径。
// 面包屑烘死在每页 HTML 里（构建期生成），换页必须整块换掉——
// 2026-10-22 那次只给链接加了 data-path 让它「点得动」，文案从未更新过。
//   pushState 改 URL；document 不销毁。
//
// ## 为什么对 WebMCP 友好
// webmcp-tools 全部实时 doc.querySelectorAll（不缓存节点）——document 换正文后
// 工具自动作用于新页面，注册一次永久有效。这是「不重载」的核心收益。
//
// ## 三个 reset 钩子（换页后必须调）
//   __glossaryReset()   站点/symbols/ 的 dict 缓存按页烘焙，换页要清
//   __readerRescan()    shirone-reader 启动时缓存 headings/tocLinks，换页要重扫
//   __disclosureOpen()  disclosure-anchor 只在 DOMContentLoaded/hashchange 跑，换页手动调
//
// ## 锚点与后退
//   带锚点链接：先换正文，再滚到锚点（触发 disclosure 展开由钩子完成）。
//   popstate：与正向导航同路径；滚动位置由浏览器 history 恢复。
//
// ## 可拆卸
// 删掉本文件与 build.mjs 的注入行即回退到普通多页站。

/** 路由器源码（构建期内联进页面；无依赖）。 */
export const SPA_ROUTER_JS = `(function () {
"use strict";
if (typeof window === "undefined" || window.__spaRouter) return;

// 只接管站内链接：同源、.html（或目录尾斜杠→index.html）、非下载、非新窗口
function sameSite(url) {
  try { return new URL(url, location.href).origin === location.origin; } catch (e) { return false; }
}

function isPageLink(a) {
  if (!a || a.target === "_blank" || a.hasAttribute("download")) return false;
  var href = a.getAttribute("href") || "";
  if (!href || href.charAt(0) === "#") return false;
  if (/^(mailto:|javascript:|tel:)/i.test(href)) return false;
  if (!sameSite(href)) return false;
  var u = new URL(href, location.href);
  if (/\\.(png|jpe?g|webp|gif|svg|jxl|pdf|zip|doc|docx|txt|mp3|mp4)$/i.test(u.pathname)) return false;
  if (/(?:^|\\/)tool(?:\\/|$)/.test(u.pathname)) return false;
  return true;
}

function syncOptAssets(doc, baseUrl) {
  var links = doc.querySelectorAll('link[rel="stylesheet"][data-opt-asset]');
  for (var li = 0; li < links.length; li++) {
    var key = links[li].getAttribute("data-opt-asset");
    var href = links[li].getAttribute("href");
    if (!key || !href || document.querySelector('link[data-opt-asset="' + key + '"]')) continue;
    var linkEl = document.createElement("link");
    linkEl.rel = "stylesheet";
    linkEl.setAttribute("data-opt-asset", key);
    linkEl.href = new URL(href, baseUrl).href;
    document.head.appendChild(linkEl);
  }
  var scripts = doc.querySelectorAll("script[data-opt-asset]");
  for (var si = 0; si < scripts.length; si++) {
    var skey = scripts[si].getAttribute("data-opt-asset");
    var ssrc = scripts[si].getAttribute("src");
    if (!skey || !ssrc || document.querySelector('script[data-opt-asset="' + skey + '"]')) continue;
    var scEl = document.createElement("script");
    scEl.defer = true;
    scEl.setAttribute("data-opt-asset", skey);
    scEl.src = new URL(ssrc, baseUrl).href;
    document.body.appendChild(scEl);
  }
}

var inflight = null;
var currentPathKey = location.pathname + location.search;

function saveScrollToHistory() {
  try {
    var y = window.scrollY || window.pageYOffset || 0;
    var nextState = Object.assign({}, history.state || {}, { spa: true, scrollY: y });
    history.replaceState(nextState, "", location.href);
  } catch (e) {}
}

function restoreScroll(y) {
  window.scrollTo(0, y);
  requestAnimationFrame(function () { window.scrollTo(0, y); });
}

function queryVerOf(url) {
  var s = String(url || "");
  var i = s.indexOf("?v=");
  return i < 0 ? "" : s.slice(i + 3).split("&")[0].split("#")[0];
}

function swapThemeCss(doc, baseUrl) {
  var nextLink = doc.querySelector('link[href*="shirone-reader.css?v="]');
  var curLink = document.querySelector('link[href*="shirone-reader.css?v="]');
  if (!nextLink || !curLink) return;
  var nextHref = nextLink.getAttribute("href") || "";
  if (queryVerOf(nextHref) === queryVerOf(curLink.getAttribute("href"))) return;
  var el = document.createElement("link");
  el.rel = "stylesheet";
  el.href = new URL(nextHref, baseUrl).href;
  el.addEventListener("load", function () { curLink.remove(); }, { once: true });
  el.addEventListener("error", function () { el.remove(); }, { once: true });
  curLink.after(el);
}

function syncMetaTag(doc, name) {
  var next = doc.querySelector('meta[name="' + name + '"]');
  var cur = document.querySelector('meta[name="' + name + '"]');
  if (next && cur) cur.setAttribute("content", next.getAttribute("content") || "");
  else if (cur && !next) cur.removeAttribute("content");
}

var LATEST_VER_KEY = "site-latest-ver";

function readDocVer(doc) {
  var root = doc && doc.documentElement;
  var cssEl = doc && doc.querySelector ? doc.querySelector('link[href*="shirone-reader.css?v="]') : null;
  var jsEl = doc && doc.querySelector ? doc.querySelector('script[src*="assets/app.js?v="]') : null;
  return {
    navVer: root ? (root.getAttribute("data-nav-path") || "") : "",
    pagesVer: root ? (root.getAttribute("data-pages-path") || "") : "",
    cssVer: queryVerOf(cssEl ? cssEl.getAttribute("href") : ""),
    jsVer: queryVerOf(jsEl ? jsEl.getAttribute("src") : "")
  };
}

function readLatestVer() {
  try {
    var raw = sessionStorage.getItem(LATEST_VER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (e) { return null; }
}

function recordDocVer(doc) {
  var ver = readDocVer(doc);
  if (!ver.navVer && !ver.pagesVer && !ver.cssVer && !ver.jsVer) return;
  try { sessionStorage.setItem(LATEST_VER_KEY, JSON.stringify(ver)); } catch (e) {}
}

function isBehindLatestVer(doc) {
  var latest = readLatestVer();
  if (!latest) return false;
  var cur = readDocVer(doc);
  var keys = ["navVer", "pagesVer", "cssVer", "jsVer"];
  for (var i = 0; i < keys.length; i++) {
    var k = keys[i];
    if (latest[k] && cur[k] && latest[k] !== cur[k]) return true;
  }
  return false;
}

function syncDocAttrs(doc) {
  var nr = doc.documentElement && doc.documentElement.getAttribute("data-root");
  if (nr) document.documentElement.setAttribute("data-root", nr);
  var np = doc.documentElement && doc.documentElement.getAttribute("data-nav-path");
  if (np) document.documentElement.setAttribute("data-nav-path", np);
  var pp = doc.documentElement && doc.documentElement.getAttribute("data-pages-path");
  if (pp) document.documentElement.setAttribute("data-pages-path", pp);
  var sp = doc.body && doc.body.getAttribute("data-site-path");
  if (sp) document.body.setAttribute("data-site-path", sp);
}

function swapDrawerNav(doc) {
  var nextNav = doc.querySelector(".drawer-nav-scroll-area");
  var curNav = document.querySelector(".drawer-nav-scroll-area");
  if (!nextNav || !curNav) return false;
  var savedTop = curNav.scrollTop || 0;
  curNav.replaceWith(nextNav);
  nextNav.scrollTop = savedTop;
  try { if (window.__navStructure && window.__navStructure.resetCache) window.__navStructure.resetCache(); } catch (e) {}
  return true;
}

function syncOptionalBlock(doc, sel, placeFn) {
  var nextEl = doc.querySelector(sel);
  var curEl = document.querySelector(sel);
  if (nextEl && curEl) curEl.replaceWith(nextEl);
  else if (curEl && !nextEl) curEl.remove();
  else if (nextEl && !curEl) placeFn(nextEl);
}

function applyDocModules(doc, baseUrl, opts) {
  var o = opts || {};
  var modules = Array.isArray(o.modules) ? o.modules : null;
  var wantContent = !modules || modules.indexOf("content") >= 0;
  var wantNav = !modules || modules.indexOf("nav") >= 0;
  var wantCss = !modules || modules.indexOf("css") >= 0;
  if (wantContent) {
    var nextMain = doc.querySelector(".article-content");
    var curMain = document.querySelector(".article-content");
    if (!nextMain || !curMain) return false;
    curMain.replaceWith(nextMain);
    syncOptionalBlock(doc, ".m3-toc", function (el) {
      var cw = document.querySelector(".layout-container > .content-wrapper");
      var lb = document.querySelector(".layout-container");
      if (cw) cw.after(el);
      else if (lb) lb.appendChild(el);
    });
    if (doc.title) document.title = doc.title;
    syncMetaTag(doc, "page-ver");
    syncMetaTag(doc, "machine-hash");
    var nextCrumb = doc.querySelector(".top-bar-breadcrumbs");
    var curCrumb = document.querySelector(".top-bar-breadcrumbs");
    if (nextCrumb && curCrumb) curCrumb.replaceWith(nextCrumb);
    syncOptionalBlock(doc, ".meta-chip-bar", function (el) { nextMain.before(el); });
    syncOptionalBlock(doc, ".m3-paging-container", function (el) { nextMain.after(el); });
    var PER_PAGE_JSON_IDS = ["sym-glossary-json", "figure-index-json"];
    for (var pi = 0; pi < PER_PAGE_JSON_IDS.length; pi += 1) {
      var pid = PER_PAGE_JSON_IDS[pi];
      var nextJson = doc.getElementById(pid);
      var curJson = document.getElementById(pid);
      if (nextJson && curJson) curJson.replaceWith(nextJson);
      else if (nextJson && !curJson) document.body.appendChild(nextJson);
      else if (curJson && !nextJson) curJson.remove();
    }
    syncOptAssets(doc, baseUrl);
  }
  if (wantNav) {
    var curNp = document.documentElement.getAttribute("data-nav-path") || "";
    var nextNp = (doc.documentElement && doc.documentElement.getAttribute("data-nav-path")) || "";
    var curPp = document.documentElement.getAttribute("data-pages-path") || "";
    var nextPp = (doc.documentElement && doc.documentElement.getAttribute("data-pages-path")) || "";
    var navVerChanged = (curNp && nextNp && curNp !== nextNp) || (curPp && nextPp && curPp !== nextPp);
    if (navVerChanged) swapDrawerNav(doc);
  }
  if (wantNav || wantContent) syncDocAttrs(doc);
  if (wantCss) swapThemeCss(doc, baseUrl);
  return true;
}

window.__spaApplyHtml = function (html, opts) {
  var savedY = window.scrollY || window.pageYOffset || 0;
  var doc = new DOMParser().parseFromString(String(html || ""), "text/html");
  if (!applyDocModules(doc, location.href, opts)) return false;
  try {
    if (window.__drawerSync) {
      if (opts && opts.keepScroll && window.__drawerSync.sync) window.__drawerSync.sync();
      else if (window.__drawerSync.onNavigate) window.__drawerSync.onNavigate();
    }
  } catch (e) {}
  try { if (window.__glossaryReset) window.__glossaryReset(); } catch (e) {}
  try { if (window.__figuresReset) window.__figuresReset(); } catch (e) {}
  try { if (window.__readerRescan) window.__readerRescan(); } catch (e) {}
  if (opts && opts.keepScroll) restoreScroll(savedY);
  return true;
};

// 换页：fetch → 解析 → 替换六块 → reset 钩子
function navigate(rawUrl, hash, push, opts4) {
  // 第 4 参「soft」（2026-10-29）：**不许整页重载**。
  //
  // 站内点击走默认（hard）：fetch 失败就 location.href 兜底，那是正常浏览该有的
  // 保底可用性。但助手工具循环调用时**整页重载会销毁 document，把助手自己的面板与
  // 已注册工具一起杀掉**——用户看到「学数学」跳过去，回来连接没了。
  // 所以工具传 soft=true：任何失败都 reject，由调用方回报「跳不过去」，绝不换页。
  var soft = opts4?.soft === true;
  var restoreY = typeof opts4?.restoreScrollY === "number" ? opts4.restoreScrollY : null;
  // URL 规范化：先解包再编码，防二次编码导致找不到中文 id 或 hash 不匹配
  var rawHash = String(hash || "").replace(/^#/, "");
  try { rawHash = decodeURIComponent(rawHash); } catch (e) {}
  var u = new URL(rawUrl, location.href);
  u.hash = rawHash ? encodeURIComponent(rawHash) : "";
  var url = u.pathname + u.search;
  hash = rawHash;
  if (inflight) inflight.abort();
  var ctl = ("AbortController" in window) ? new AbortController() : null;
  inflight = ctl;
  var opts = ctl ? { signal: ctl.signal, credentials: "same-origin" } : { credentials: "same-origin" };
  var doFetch = function (extra) { return fetch(url, Object.assign({}, opts, extra || {})); };
  var usedReload = false;
  return doFetch().catch(function (err) {
    // 网络/缓存竞态先绕过 SW 重试一次（cache:reload 直连网络），移动端整页跳代价最大
    if (err?.name === "AbortError") throw err;
    usedReload = true;
    return doFetch({ cache: "reload" });
  }).then(function (res) {
    if (!res || !res.ok) throw new Error("HTTP " + (res ? res.status : "unknown"));
    return res.text();
  }).then(function (html) {
    if (inflight !== ctl) return null;
    var doc = new DOMParser().parseFromString(html, "text/html");
    if (!usedReload && isBehindLatestVer(doc)) {
      usedReload = true;
      return doFetch({ cache: "reload" }).then(function (res) {
        if (!res || !res.ok) throw new Error("HTTP " + (res ? res.status : "unknown"));
        return res.text();
      }).then(function (freshHtml) {
        if (inflight !== ctl) return null;
        var freshDoc = new DOMParser().parseFromString(freshHtml, "text/html");
        recordDocVer(freshDoc);
        return freshDoc;
      });
    }
    if (usedReload) recordDocVer(doc);
    return doc;
  }).then(function (doc) {
    if (!doc || inflight !== ctl) return; // 已被更新的一次导航取代
    inflight = null;
    var ok = applyDocModules(doc, u.href, { modules: ["content", "nav"] });
    if (!ok) {
      // 结构不符 → 整页跳转兜底（soft 模式改为上报失败，见函数头）
      if (soft) throw new Error("not_a_site_page");
      location.href = url; return;
    }

    // ④ 侧栏 active 态（drawer 里当前页高亮由 theme 脚本管；这里触发它的重扫）
    // （shirone-reader 的 active 类基于 URL data 属性——换页后由 __readerRescan 处理）

    if (push) {
      saveScrollToHistory();
      history.pushState({ spa: true, scrollY: 0 }, "", u.href);
    }
    currentPathKey = url;
    if (restoreY !== null) {
      restoreScroll(restoreY);
    } else if (!hash) {
      window.scrollTo(0, 0);
    }

    // 抽屉导航（active 重算/自动关/滚到高亮）统一由 drawer-sync 负责
    try { if (window.__drawerSync) window.__drawerSync.onNavigate(); } catch (e) {}

    // reset 钩子（全部可选存在；先重扫再落位锚点，确保新页目录高亮跟随到目标节）
    try { if (window.__glossaryReset) window.__glossaryReset(); } catch (e) {}
    try { if (window.__figuresReset) window.__figuresReset(); } catch (e) {}
    try { if (window.__readerRescan) window.__readerRescan(); } catch (e) {}
    // 前台切页已完成（秒开）；若已走 reload 则直接清提示，否则后台 reload 比对并自动无感更新非 JS 模块
    if (usedReload) {
      try { if (window.__staleClear) window.__staleClear(); } catch (e) {}
    } else {
      try { if (window.__staleCheck) window.__staleCheck(true, { autoApply: true }); } catch (e) {}
    }
    if (restoreY === null && hash) {
      if (typeof window.__focusAnchorTarget === "function") {
        if (!document.getElementById(hash)) window.scrollTo(0, 0);
        try { window.__focusAnchorTarget("#" + hash, { mode: "arrival" }); } catch (e) {}
      } else {
        try { if (window.__disclosureOpen) window.__disclosureOpen(hash); } catch (e) {}
        setTimeout(function () {
          var el = document.getElementById(hash);
          if (el) el.scrollIntoView({ block: "start" });
          else window.scrollTo(0, 0);
          try { if (window.__readerRescan) window.__readerRescan(); } catch (e) {}
        }, 300);
      }
    }
  }).catch(function (err) {
    inflight = null;
    if (err?.name === "AbortError") return;
    // 网络/解析失败 → 整页跳转兜底（保底可用性优先于不重载）。
    // soft 模式（助手工具调用）：**不许跳**——整页重载会销毁 document，
    // 连助手面板与已注册工具一起没了，用户回头就发现连接断了。改成 reject 上报。
    if (soft) throw err;
    location.href = url;
  });
}

// 点击委托（document 级——SPA 换正文不丢绑定）
document.addEventListener("click", function (ev) {
  if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
  var a = ev.target.closest ? ev.target.closest("a") : null;
  if (!isPageLink(a)) return;
  // ⭐ 部署根无关导航（2026-10-17 线上 404 的根因修复）：
  // 侧栏 DOM 是首次加载页的，其相对 href 在换页后的 location 下解析会层级错位
  // （首页的 ./课程/x 在 /课程/工程数学/ 下解析 = 双拼 404）。侧栏链接都带
  // data-path（仓库相对路径），用 <html data-root>（构建期每页埋的回根前缀）
  // 拼出与"侧栏来自哪页"和"部署在哪个子路径"都无关的 URL。
  var dp = a.getAttribute("data-path");
  if (dp) {
    var root = document.documentElement.getAttribute("data-root") || "./";
    var u2 = new URL(root + dp, location.href);
    var u = u2;
  } else {
    var u = new URL(a.href, location.href);
  }
  var hash = u.hash ? u.hash.slice(1) : "";
  var target = u.pathname + u.search;
  if (target === location.pathname + location.search) {
    // 同页锚点：记录离开前 scrollY 供一次返回恢复，再推进一次历史并滚到锚点
    if (hash) {
      var rawH = hash;
      try { rawH = decodeURIComponent(rawH); } catch (e) {}
      var el = document.getElementById(rawH);
      if (el) {
        ev.preventDefault();
        saveScrollToHistory();
        try { history.pushState({ spa: true, scrollY: 0 }, "", u.href); } catch (e) {}
        try { if (window.__disclosureOpen) window.__disclosureOpen(rawH); } catch (e) {}
        el.scrollIntoView({ block: "start" });
      }
    }
    ev.preventDefault();
    return; // 同页无锚点 → 禁止重复跳/重载，与面包屑行为一致
  }
  ev.preventDefault();
  navigate(target, hash, true);
});

// 前进/后退：同页仅还原滚动/锚点，跨页携带 history.state.scrollY 精准回到点击跳转处
window.addEventListener("popstate", function (ev) {
  var nextKey = location.pathname + location.search;
  var savedY = ev && ev.state && typeof ev.state.scrollY === "number" ? ev.state.scrollY : null;
  var h = location.hash ? location.hash.slice(1) : "";
  if (nextKey === currentPathKey) {
    if (savedY !== null) {
      restoreScroll(savedY);
    } else if (h) {
      try { if (window.__disclosureOpen) window.__disclosureOpen(h); } catch (e) {}
      try { h = decodeURIComponent(h); } catch (e) {}
      var el = document.getElementById(h);
      if (el) el.scrollIntoView({ block: "start" });
    }
    return;
  }
  navigate(nextKey, h, false, { restoreScrollY: savedY });
});

window.__spaRouter = { navigate: navigate };
})();`;

// ── 构建期/测试用的纯函数 ─────────────────────────────────────

/** 判断一个 <a href> 是否会被路由器接管（与内联源码同一套判据，测试用）。 */
export function isRoutableHref(href, origin) {
  if (!href) return false;
  if (href.charAt(0) === '#') return false;
  if (/^(mailto:|javascript:|tel:)/i.test(href)) return false;
  let u;
  try { u = new URL(href, origin + '/'); } catch { return false; }
  if (u.origin !== origin) return false;
  if (/\.(png|jpe?g|webp|gif|svg|jxl|pdf|zip|doc|docx|txt|mp3|mp4)$/i.test(u.pathname)) return false;
  if (/(?:^|\/)tool(?:\/|$)/.test(u.pathname)) return false;
  return true;
}
