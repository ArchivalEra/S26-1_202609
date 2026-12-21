// Shirone M3E Reader Interactive Script
(function () {
  const currentTheme = localStorage.getItem("theme") ||
    (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.setAttribute("data-theme", currentTheme === "dark" ? "dark" : "light");

  function syncThemeButtons() {
    const active = document.documentElement.getAttribute("data-theme") || "light";
    document.querySelectorAll("[data-theme-set]").forEach((btn) => {
      const on = btn.getAttribute("data-theme-set") === active;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function setTheme(next) {
    if (next !== "light" && next !== "dark") return;
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("theme", next);
    syncThemeButtons();
    if (typeof updateAllImageContrast === "function") updateAllImageContrast();
  }

  syncThemeButtons();
  document.querySelectorAll("[data-theme-set]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setTheme(btn.getAttribute("data-theme-set"));
    });
  });

  const drawerToggleBtn = document.getElementById("drawer-toggle");
  const drawer = document.getElementById("m3-drawer");
  const backdrop = document.getElementById("drawer-backdrop");

  function toggleDrawer() {
    if (window.innerWidth > 860) {
      document.body.classList.toggle("sidebar-collapsed");
      return;
    }
    if (!drawer) return;
    const isOpen = drawer.classList.contains("open");
    drawer.classList.toggle("open", !isOpen);
    if (backdrop) backdrop.classList.toggle("open", !isOpen);
  }

  if (drawerToggleBtn) drawerToggleBtn.addEventListener("click", toggleDrawer);
  if (backdrop) backdrop.addEventListener("click", toggleDrawer);

  // Desktop Brand Collapse Button
  const drawerCollapseBtn = document.getElementById("drawer-collapse-btn");
  if (drawerCollapseBtn) {
    drawerCollapseBtn.addEventListener("click", () => {
      document.body.classList.toggle("sidebar-collapsed");
    });
  }

  // Keyboard shortcut: "[" to toggle sidebar
  window.addEventListener("keydown", (e) => {
    if (e.key === "[" && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) {
      e.preventDefault();
      toggleDrawer();
    }
  });

  function initSidebarResizer() {
    const resizer = document.getElementById("sidebar-resizer");
    const DEFAULT_SIDEBAR_WIDTH = 320;
    const MIN_SIDEBAR_WIDTH = 240;
    const MAX_SIDEBAR_WIDTH = 580;

    const savedWidth = localStorage.getItem("shirone-sidebar-width");
    if (savedWidth && window.innerWidth > 860) {
      const num = parseInt(savedWidth, 10);
      if (!isNaN(num) && num >= MIN_SIDEBAR_WIDTH && num <= MAX_SIDEBAR_WIDTH) {
        document.documentElement.style.setProperty("--sidebar-width", num + "px");
      }
    }
    if (!resizer) return;
    let isResizing = false;
    let startX = 0;
    let startWidth = 0;

    resizer.addEventListener("mousedown", (e) => {
      if (window.innerWidth <= 860) return;
      isResizing = true;
      startX = e.clientX;
      startWidth = drawer ? drawer.getBoundingClientRect().width : DEFAULT_SIDEBAR_WIDTH;
      resizer.classList.add("resizing");
      document.body.classList.add("sidebar-resizing");
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";
      e.preventDefault();
    });

    window.addEventListener("mousemove", (e) => {
      if (!isResizing) return;
      const newWidth = Math.max(MIN_SIDEBAR_WIDTH, Math.min(MAX_SIDEBAR_WIDTH, Math.round(startWidth + e.clientX - startX)));
      document.documentElement.style.setProperty("--sidebar-width", newWidth + "px");
    });

    window.addEventListener("mouseup", () => {
      if (!isResizing) return;
      isResizing = false;
      resizer.classList.remove("resizing");
      document.body.classList.remove("sidebar-resizing");
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      if (drawer) localStorage.setItem("shirone-sidebar-width", Math.round(drawer.getBoundingClientRect().width));
    });

    resizer.addEventListener("dblclick", () => {
      document.documentElement.style.setProperty("--sidebar-width", DEFAULT_SIDEBAR_WIDTH + "px");
      localStorage.setItem("shirone-sidebar-width", DEFAULT_SIDEBAR_WIDTH);
    });
  }
  initSidebarResizer();

  function initNavGroups() {
    const toggleAllBtn = document.getElementById("toggle-all-groups-btn");
    const toggleAllText = document.getElementById("toggle-all-text");
    const getNavGroups = () => document.querySelectorAll(".drawer-nav-group");

    function updateToggleAllButtonState() {
      if (!toggleAllBtn || !toggleAllText) return;
      const hasExpanded = Array.from(getNavGroups()).some(g => g.classList.contains("expanded"));
      toggleAllText.textContent = hasExpanded ? "全部收起" : "全部展开";
    }

    function toggleGroup(group) {
      if (!group) return;
      group.setAttribute("data-nav-manual", "1");
      if (group.classList.contains("expanded")) {
        group.classList.remove("expanded");
        group.classList.add("collapsed");
        updateToggleAllButtonState();
        return;
      }
      group.classList.remove("collapsed");
      group.classList.add("expanded");
      updateToggleAllButtonState();
      if (group.hasAttribute("data-nav-lazy") && window.__navStructure?.ensureHydrated) {
        window.__navStructure.ensureHydrated(group);
      }
    }

    if (drawer) {
      drawer.addEventListener("click", (e) => {
        const btn = e.target?.closest(".nav-collapse-btn") || null;
        if (btn) { e.stopPropagation(); toggleGroup(btn.closest(".drawer-nav-group")); return; }
        const header = e.target?.closest(".nav-group-header.nav-header-clickable") || null;
        if (header) { e.stopPropagation(); toggleGroup(header.closest(".drawer-nav-group")); }
      });
    }

    if (toggleAllBtn) {
      toggleAllBtn.addEventListener("click", () => {
        const groups = Array.from(getNavGroups());
        if (groups.some(g => g.classList.contains("expanded"))) {
          groups.forEach(g => { g.classList.remove("expanded"); g.classList.add("collapsed"); });
          updateToggleAllButtonState();
          return;
        }
        const applyExpandAll = () => {
          getNavGroups().forEach(g => { g.classList.remove("collapsed"); g.classList.add("expanded"); });
          updateToggleAllButtonState();
        };
        if (document.querySelector("li[data-nav-lazy='1']") && window.__navStructure?.hydrateAll) {
          window.__navStructure.hydrateAll().then(applyExpandAll);
        } else applyExpandAll();
      });
    }
  }
  initNavGroups();

  // 侧栏水波（2026-12-18 v2：照 material-web `md-ripple` 的按压水波复刻）。
  //   · 起点＝按下的那个点（键盘回车/空格没有坐标，才从正中起）；
  //   · 初始是栏长边 20% 的小软圆，450ms 内一边放大一边**向栏中心漂移**，
  //     放到盖满整栏（对角线 + 10px + 软边）；
  //   · 软边：radial-gradient 外圈渐隐，再被栏的圆角裁切——看上去不是硬边正圆；
  //   · 松手后至少按满 225ms，再 375ms 淡出并移除；若先到了新页面
  //     （SPA 换页会重写 body[data-site-path]，见 spa-router ③c）则 150ms 快速收掉。
  // 自始至终只有一圈：新的按压先清掉上一圈。取色 M3E primary（见 CSS .drawer-ripple）。
  // 不新增任何全局接口/事件：换页信号复用 spa-router 已有的那次属性写入。
  // 承载栏的优先级：链接本身 → 无索引页的可点组标题（整行）→ 单独的折叠按钮。
  function initDrawerRipple() {
    if (!drawer || typeof Element.prototype.animate !== "function") return;
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const GROW_MS = 450;
    const MIN_PRESS_MS = 225;
    const FADE_MS = 375;
    const ARRIVE_FADE_MS = 150;
    const STANDARD = "cubic-bezier(0.2, 0, 0, 1)";
    let current = null; // { layer, startedAt, released, fading }

    function fadeOut(r, ms) {
      if (!r || r.fading) return;
      r.fading = true;
      const out = r.layer.animate([{ opacity: 1 }, { opacity: 0 }], { duration: ms, easing: "linear", fill: "forwards" });
      const done = () => { r.layer.remove(); if (current === r) current = null; };
      out.onfinish = done;
      out.oncancel = done;
    }

    function release(r) {
      if (!r || r.released) return;
      r.released = true;
      const wait = Math.max(0, MIN_PRESS_MS - (performance.now() - r.startedAt));
      setTimeout(() => fadeOut(r, FADE_MS), wait);
    }

    // 逐级 closest 才是「优先级」：逗号并列选择器只会返回**最近**的匹配，
    // 无索引页组里点折叠钮会只亮钮、不亮整行（drawer-ripple.test.mjs 守着）。
    function hostOf(t) {
      if (!t?.closest) return null;
      return t.closest(".drawer-nav-link")
        || t.closest(".nav-group-header.nav-header-clickable")
        || t.closest(".nav-collapse-btn");
    }

    // 几何与 md-ripple 同款：size=长边×0.2，scale=(对角线+10+软边)/size，
    // 软边=max(长边×0.35, 75px)；起点为按压点、终点为栏中心（均取圆心）。
    function geometry(rect, x, y) {
      const maxDim = Math.max(rect.width, rect.height);
      const size = Math.max(1, Math.floor(maxDim * 0.2));
      const softEdge = Math.max(maxDim * 0.35, 75);
      const scale = (Math.hypot(rect.width, rect.height) + 10 + softEdge) / size;
      const from = `translate(${x - size / 2}px, ${y - size / 2}px) scale(1)`;
      const to = `translate(${(rect.width - size) / 2}px, ${(rect.height - size) / 2}px) scale(${scale})`;
      return { size, from, to };
    }

    function press(host, clientX, clientY) {
      if (current) { current.layer.remove(); current = null; }
      const rect = host.getBoundingClientRect();
      const keyboard = typeof clientX !== "number";
      const g = geometry(rect,
        keyboard ? rect.width / 2 : clientX - rect.left,
        keyboard ? rect.height / 2 : clientY - rect.top);
      const layer = document.createElement("span");
      layer.className = "drawer-ripple";
      layer.setAttribute("aria-hidden", "true");
      const wave = document.createElement("span");
      wave.style.width = wave.style.height = g.size + "px";
      layer.appendChild(wave);
      host.appendChild(layer);
      wave.animate([{ transform: g.from }, { transform: g.to }], { duration: GROW_MS, easing: STANDARD, fill: "forwards" });
      layer.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 105, easing: "linear", fill: "forwards" });
      current = { layer, startedAt: performance.now(), released: false, fading: false };
      return current;
    }

    function pressTarget(e) {
      if (reduceMotion?.matches) return null;
      const host = hostOf(e.target);
      return host && drawer.contains(host) ? host : null;
    }

    drawer.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.isPrimary === false) return;
      const host = pressTarget(e);
      if (host) press(host, e.clientX, e.clientY);
    });
    window.addEventListener("pointerup", () => release(current));
    window.addEventListener("pointercancel", () => release(current));
    // 键盘激活（click.detail === 0，无指针坐标）：从正中起，按下即松开
    drawer.addEventListener("click", (e) => {
      if (e.detail !== 0) return;
      const host = pressTarget(e);
      if (host) release(press(host));
    });

    new MutationObserver(() => fadeOut(current, ARRIVE_FADE_MS))
      .observe(document.body, { attributes: true, attributeFilter: ["data-site-path"] });
  }
  initDrawerRipple();

  // Copy Code —— **事件委托**（2026-10-31 修 issue #17）。
  //
  // 旧实现是启动时 `querySelectorAll(".copy-btn").forEach(绑定)`：只在首屏那一次
  // 生效，而 copy-btn 在 `.article-content` **内**——SPA 换页换掉正文 DOM 之后，
  // 新页的按钮没有监听器，点了没反应（首屏直达正常，站内跳转后失效）。
  // 委托到 document 上就没有「换页要重绑」这回事，与 spa-router 的点击委托同一套手法。
  //
  // ⚠️ 用 closest 而不是 e.target.classList：按钮里可能有子节点，
  // 点到的可能是子节点而不是按钮本身。
  document.addEventListener("click", async (e) => {
    const btn = e.target?.closest(".copy-btn") || null;
    if (!btn) return;
    const wrap = btn.closest(".code-fence-wrapper");
    const codeBlock = wrap?.querySelector("code");
    if (!codeBlock) return;
    try {
      await navigator.clipboard.writeText(codeBlock.innerText);
      const originalText = btn.textContent;
      btn.textContent = "已复制";
      btn.style.color = "var(--md-sys-color-primary)";
      setTimeout(() => {
        btn.textContent = originalText;
        btn.style.color = "";
      }, 1800);
    } catch (err) {
      console.error("复制失败", err);
    }
  });

  function initPalette() {
    const DEFAULT_HUE = 248;
    const paletteToggleBtn = document.getElementById("palette-toggle");
    const palettePopover = document.getElementById("palette-popover");
    const hueSlider = document.getElementById("hue-slider");
    const hueBadge = document.getElementById("palette-hue-badge");
    const swatchButtons = document.querySelectorAll(".palette-swatch-item");

    function applyHue(hue, save = true) {
      const val = parseInt(hue, 10);
      document.documentElement.style.setProperty("--hue", val);
      document.documentElement.style.setProperty("--primary-h", val);
      if (hueBadge) hueBadge.textContent = `Hue ${val}°`;
      if (hueSlider) hueSlider.value = val;
      swatchButtons.forEach(btn => {
        btn.classList.toggle("active", parseInt(btn.getAttribute("data-hue"), 10) === val);
      });
      if (save) localStorage.setItem("theme-hue", val);
    }

    const savedHue = localStorage.getItem("theme-hue");
    applyHue(savedHue !== null ? savedHue : DEFAULT_HUE, false);

    const setExpanded = (open) => {
      if (paletteToggleBtn) paletteToggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
    };
    if (paletteToggleBtn && palettePopover) {
      const closeSearchIfOpen = () => {
        const sp = document.getElementById("search-panel");
        const sb = document.getElementById("search-toggle");
        if (sp && !sp.hidden) sp.hidden = true;
        document.body.classList.remove("search-open");
        if (sb) sb.setAttribute("aria-expanded", "false");
      };
      paletteToggleBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const willOpen = !palettePopover.classList.contains("open");
        if (willOpen) closeSearchIfOpen();
        palettePopover.classList.toggle("open", willOpen);
        setExpanded(willOpen);
      });
      palettePopover.addEventListener("click", (e) => e.stopPropagation());
    }
    return { applyHue, hueSlider, DEFAULT_HUE, swatchButtons, setExpanded };
  }
  const fontSlider = document.getElementById("font-size-slider");
  const fontSizeValue = document.getElementById("font-size-value");
  const fontSample = document.getElementById("font-sample");
  const resetBtn = document.getElementById("palette-reset-btn");
  const { applyHue, hueSlider, DEFAULT_HUE, swatchButtons, setExpanded } = initPalette();
  const paletteToggleBtn = document.getElementById("palette-toggle");
  const palettePopover = document.getElementById("palette-popover");
  function initPaletteEvents() {
    if (paletteToggleBtn && palettePopover) {
      document.addEventListener("click", () => {
        palettePopover.classList.remove("open");
        setExpanded(false);
      });
    }
    if (hueSlider) {
      hueSlider.addEventListener("input", (e) => applyHue(e.target.value, true));
    }
    swatchButtons.forEach(btn => {
      btn.addEventListener("click", () => {
        const hue = btn.getAttribute("data-hue");
        if (hue) applyHue(hue, true);
      });
    });
    const randomBtn = document.getElementById("palette-random-btn");
    if (randomBtn) {
      randomBtn.addEventListener("click", () => {
        applyHue(Math.floor(Math.random() * 360), true);
      });
    }
  }
  initPaletteEvents();

  const FONT_KEY = "site-font-size";
  const FONT_DEFAULT = 16;

  function initFontSize() {
    const FONT_MIN = 14;
    const FONT_MAX = 25;
    const syncFontSizeUi = (n) => {
      const pct = ((n - FONT_MIN) / (FONT_MAX - FONT_MIN)) * 100;
      if (fontSizeValue) fontSizeValue.textContent = n + "px";
      if (fontSlider) {
        fontSlider.value = n;
        fontSlider.style.setProperty("--font-pct", pct.toFixed(1) + "%");
      }
      if (fontSample) fontSample.style.fontSize = n + "px";
    };
    return function applyFontSize(px, save = true) {
      const n = Math.max(FONT_MIN, Math.min(FONT_MAX, parseInt(px, 10) || FONT_DEFAULT));
      document.documentElement.style.fontSize = n + "px";
      document.documentElement.style.setProperty("--base-font-size", n + "px");
      syncFontSizeUi(n);
      if (save) { try { localStorage.setItem(FONT_KEY, String(n)); } catch (_e) { /* 隐私模式 */ } }
      if (typeof scheduleInlineMathOverflow === "function") scheduleInlineMathOverflow();
    };
  }
  const applyFontSize = initFontSize();

  // 窄屏超宽行内公式兜底：仅对单块 .base 仍超出所在行宽的 .katex 挂 .katex-inline-scroll，
  // 使其就地横向可滑，避免被 .layout-container 的 overflow-x: clip 裁断，同时不动正常折行的公式。
  let mathOverflowQueued = false;
  function syncInlineMathOverflow() {
    const art = document.querySelector(".article-content");
    if (!art) return;
    const nodes = Array.from(art.querySelectorAll(".katex")).filter(
      (k) => !k.closest(".katex-scroll-container, thead")
    );
    nodes.forEach((k) => {
      k.classList.remove("katex-inline-scroll");
    });
    const artRight = art.getBoundingClientRect().right;
    const toScroll = [];
    for (const k of nodes) {
      const box = k.closest("td, th, blockquote, li, p, h1, h2, h3, h4") || art;
      const cs = getComputedStyle(box);
      const limitRight = Math.min(artRight, box.getBoundingClientRect().right - (parseFloat(cs.paddingRight) || 0));
      const bases = k.querySelectorAll(".base");
      for (const base of bases) {
        if (base.getBoundingClientRect().right > limitRight + 1) {
          toScroll.push(k);
          break;
        }
      }
    }
    for (const k of toScroll) {
      k.classList.add("katex-inline-scroll");
    }
  }
  function scheduleInlineMathOverflow() {
    if (mathOverflowQueued) return;
    mathOverflowQueued = true;
    requestAnimationFrame(() => {
      mathOverflowQueued = false;
      syncInlineMathOverflow();
    });
  }
  scheduleInlineMathOverflow();
  function initMathOverflow() {
    scheduleInlineMathOverflow();
    if (document.fonts && typeof document.fonts.ready?.then === "function") {
      document.fonts.ready.then(scheduleInlineMathOverflow);
    }
    window.addEventListener("resize", scheduleInlineMathOverflow);
    document.addEventListener("toggle", scheduleInlineMathOverflow, true);
  }
  initMathOverflow();

  function initFontAndReset() {
    const savedFont = localStorage.getItem(FONT_KEY);
    applyFontSize(savedFont !== null ? savedFont : FONT_DEFAULT, false);
    if (fontSlider) {
      fontSlider.addEventListener("input", (e) => applyFontSize(e.target.value, true));
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        localStorage.removeItem("theme-hue");
        applyHue(DEFAULT_HUE, false);
        try { localStorage.removeItem(FONT_KEY); } catch (_e) { /* 隐私模式 */ }
        applyFontSize(FONT_DEFAULT, false);
      });
    }
  }
  initFontAndReset();

  // Table of Contents ScrollSpy + Click-Jump Follow
  // SPA 换页钩子（2026-10-17）：tocLinks/headings 换页后要重扫。
  let tocLinks = [];
  let headings = [];
  let tocPinned = null;
  let lastActiveTocId = null;
  let lastFocusKey = "";
  let lastFocusAt = 0;

  function decodeHashId(raw) {
    const cleaned = String(raw || "").replace(/^#/, "").split(":~:")[0];
    if (!cleaned) return "";
    try {
      return decodeURIComponent(cleaned);
    } catch {
      return cleaned;
    }
  }

  function rescanTocRefs() {
    tocLinks = document.querySelectorAll(".toc-item a");
    headings = Array.from(document.querySelectorAll(".article-content h2, .article-content h3"))
      .filter((h) => h.id);
  }
  rescanTocRefs();
  // 透明底黑线配图自动对比度检测与反色呈现
  function parseAlpha(raw) {
    if (raw === undefined) return 1;
    const a = raw.endsWith("%") ? parseFloat(raw) / 100 : parseFloat(raw);
    return Number.isFinite(a) ? a : 1;
  }

  function parseCssColor(str) {
    if (!str || str === "transparent") return null;
    const s = String(str).trim();
    const mRgb = /^rgba?\(\s*([0-9.]+)\s*[,\s]\s*([0-9.]+)\s*[,\s]\s*([0-9.]+)(?:\s*[,/]\s*([0-9.]+%?))?\s*\)$/i.exec(s);
    if (mRgb) {
      return { r: Number(mRgb[1]), g: Number(mRgb[2]), b: Number(mRgb[3]), a: parseAlpha(mRgb[4]) };
    }
    const mSrgb = /^color\(\s*srgb\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)(?:\s*\/\s*([0-9.]+%?))?\s*\)$/i.exec(s);
    if (mSrgb) {
      return { r: Number(mSrgb[1]) * 255, g: Number(mSrgb[2]) * 255, b: Number(mSrgb[3]) * 255, a: parseAlpha(mSrgb[4]) };
    }
    return null;
  }

  function relLuminance(r, g, b) {
    const ch = [r, g, b].map((v) => {
      const c = Math.max(0, Math.min(255, v)) / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  }

  function contrastRatio(l1, l2) {
    const hi = Math.max(l1, l2);
    const lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }

  function resolveBgRgb(el) {
    const layers = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const parsed = parseCssColor(window.getComputedStyle(cur).backgroundColor);
      if (parsed && parsed.a > 0.01) {
        layers.push(parsed);
        if (parsed.a >= 0.99) break;
      }
      cur = cur.parentElement;
    }
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    let acc = isDark ? { r: 18, g: 17, b: 23 } : { r: 255, g: 255, b: 255 };
    for (let i = layers.length - 1; i >= 0; i--) {
      const top = layers[i];
      const a = Math.max(0, Math.min(1, top.a));
      acc = {
        r: top.r * a + acc.r * (1 - a),
        g: top.g * a + acc.g * (1 - a),
        b: top.b * a + acc.b * (1 - a),
      };
    }
    return acc;
  }

  function summarizeSamples(rgba) {
    let transparentCount = 0;
    let inkWeight = 0;
    let fgLumSum = 0;
    let invLumSum = 0;
    for (let i = 0; i < rgba.length; i += 4) {
      const a = rgba[i + 3] / 255;
      if (a < 0.1) { transparentCount++; continue; }
      inkWeight += a;
      fgLumSum += a * relLuminance(rgba[i], rgba[i + 1], rgba[i + 2]);
      invLumSum += a * relLuminance(255 - rgba[i], 255 - rgba[i + 1], 255 - rgba[i + 2]);
    }
    return { transparentCount, inkWeight, fgLumSum, invLumSum };
  }

  function shouldInvertSamples(rgba, bgRgb) {
    if (!rgba || rgba.length < 4 || !bgRgb) return false;
    const { transparentCount, inkWeight, fgLumSum, invLumSum } = summarizeSamples(rgba);
    if (inkWeight === 0 || transparentCount / (rgba.length / 4) < 0.08) return false;
    const bgLum = relLuminance(bgRgb.r, bgRgb.g, bgRgb.b);
    const curContrast = contrastRatio(fgLumSum / inkWeight, bgLum);
    const invContrast = contrastRatio(invLumSum / inkWeight, bgLum);
    return curContrast < 3.0 && invContrast > curContrast * 1.5;
  }

  let sampleCanvas = null;
  function sampleImageData(img) {
    const w = Math.max(16, Math.min(64, img.naturalWidth));
    const h = Math.max(16, Math.min(64, img.naturalHeight));
    if (!sampleCanvas) sampleCanvas = document.createElement("canvas");
    sampleCanvas.width = w;
    sampleCanvas.height = h;
    const ctx = sampleCanvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return null;
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(img, 0, 0, w, h);
    return ctx.getImageData(0, 0, w, h).data;
  }

  function evaluateImageContrast(img) {
    if (!img?.complete || !(img.naturalWidth > 0)) return;
    const bgRgb = resolveBgRgb(img);
    try {
      const data = sampleImageData(img);
      if (data) img.classList.toggle("img-auto-invert", shouldInvertSamples(data, bgRgb));
    } catch (_) {
      const isSvg = /\.svg(?:[?#]|$)/i.test(img.getAttribute("src") || "");
      const isDarkBg = relLuminance(bgRgb.r, bgRgb.g, bgRgb.b) < 0.25;
      img.classList.toggle("img-auto-invert", isSvg && isDarkBg);
    }
  }

  function updateAllImageContrast() {
    document.querySelectorAll(".article-content img").forEach((img) => {
      if (!img.dataset.contrastBound) {
        img.dataset.contrastBound = "1";
        img.addEventListener("load", () => evaluateImageContrast(img));
      }
      if (img.complete && img.naturalWidth > 0) evaluateImageContrast(img);
    });
  }

  window.__contrastInvert = {
    parseCssColor: parseCssColor,
    relLuminance: relLuminance,
    contrastRatio: contrastRatio,
    shouldInvertSamples: shouldInvertSamples,
    updateAllImageContrast: updateAllImageContrast,
  };

  function initThemeObservers() {
    if (typeof MutationObserver === "function") {
      new MutationObserver(() => {
        updateAllImageContrast();
      }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", () => {
          if (!localStorage.getItem("theme")) {
            document.documentElement.setAttribute("data-theme", mq.matches ? "dark" : "light");
            syncThemeButtons();
          }
          updateAllImageContrast();
        });
      }
    }
    updateAllImageContrast();
  }
  initThemeObservers();

  function getScrollY() {
    return window.scrollY || window.pageYOffset || 0;
  }

  function isHiddenInDetails(el) {
    let cur = el?.closest ? el.closest("details") : null;
    while (cur) {
      if (!cur.open) return true;
      cur = cur.parentElement ? cur.parentElement.closest("details") : null;
    }
    return false;
  }

  function getTocIdSet() {
    const ids = new Set();
    tocLinks.forEach((link) => {
      const id = decodeHashId(link.getAttribute("href"));
      if (id) ids.add(id);
    });
    return ids;
  }

  function matchesSectionTarget(h, rawEl) {
    const mask = Node.DOCUMENT_POSITION_FOLLOWING | Node.DOCUMENT_POSITION_CONTAINED_BY;
    return h === rawEl || (h.compareDocumentPosition(rawEl) & mask) !== 0;
  }

  function resolveTocHeadingId(rawEl) {
    if (!rawEl || tocLinks.length === 0) return "";
    const tocIds = getTocIdSet();
    const visible = headings.filter((h) => tocIds.has(h.id) && !isHiddenInDetails(h));
    let bestId = "";
    for (const h of visible) {
      if (matchesSectionTarget(h, rawEl)) bestId = h.id;
    }
    return bestId;
  }

  function ensureTocItemVisible(item) {
    const tocEl = item?.closest(".m3-toc");
    if (!tocEl || tocEl.scrollHeight <= tocEl.clientHeight) return;
    const ir = item.getBoundingClientRect();
    const tr = tocEl.getBoundingClientRect();
    if (ir.top < tr.top + 12 || ir.bottom > tr.bottom - 12) {
      tocEl.scrollTop += (ir.top + ir.height / 2) - (tr.top + tr.height / 2);
    }
  }

  function applyTocActive(headingId) {
    let activeItem = null;
    tocLinks.forEach((link) => {
      const item = link.closest(".toc-item");
      if (!item) return;
      const matched = Boolean(headingId) && decodeHashId(link.getAttribute("href")) === headingId;
      item.classList.toggle("active", matched);
      if (matched) activeItem = item;
    });
    if (headingId !== lastActiveTocId) {
      lastActiveTocId = headingId;
      ensureTocItemVisible(activeItem);
    }
  }

  function isAtPageBottom(scrollY, lastRect) {
    if (scrollY <= 0 || !lastRect) return false;
    const vh = getViewportHeight();
    const docH = document.documentElement.scrollHeight;
    return docH > vh + 2 && scrollY + vh >= docH - 2 && lastRect.top < vh;
  }

  function findVisibleHeadingOffsets(scrollY) {
    let currentId = "";
    let currentTop = -Infinity;
    let lastVisible = null;
    for (const h of headings) {
      if (isHiddenInDetails(h)) continue;
      const rect = h.getBoundingClientRect();
      lastVisible = { id: h.id, rect };
      const top = rect.top + scrollY - 90;
      if (scrollY >= top && top > currentTop) {
        currentTop = top;
        currentId = h.id;
      }
    }
    return { currentId, lastVisible };
  }

  function computeScrollSpyHeadingId(allowBottomFallback) {
    const scrollY = getScrollY();
    const { currentId, lastVisible } = findVisibleHeadingOffsets(scrollY);
    if (allowBottomFallback && lastVisible && isAtPageBottom(scrollY, lastVisible.rect)) {
      return lastVisible.id;
    }
    return currentId;
  }

  function hasSpyPassedPin(pinHeadingId, spyId) {
    if (!spyId) return false;
    if (!pinHeadingId) return true;
    const spyIdx = headings.findIndex((h) => h.id === spyId);
    const pinIdx = headings.findIndex((h) => h.id === pinHeadingId);
    return spyIdx >= 0 && pinIdx >= 0 && spyIdx >= pinIdx;
  }

  function isScrolledAboveTarget(pin, scrollY) {
    const anchorTop = pin.anchorEl.getBoundingClientRect().top;
    return scrollY < pin.settleY - 100 && anchorTop >= getViewportHeight() * 0.78;
  }

  function isPinAlive(pin) {
    return Boolean(pin && pin.anchorEl && pin.anchorEl.isConnected);
  }

  function shouldKeepPinned(pin, spyId) {
    if (!isPinAlive(pin)) return false;
    if (pin.inFlight) return true;
    const scrollY = getScrollY();
    if (Math.abs(scrollY - pin.settleY) > 12) pin.userScrolled = true;
    if (!pin.userScrolled) return true;
    return !hasSpyPassedPin(pin.headingId, spyId) && !isScrolledAboveTarget(pin, scrollY);
  }

  function syncTocHighlight() {
    if (tocLinks.length === 0) return;
    const allowBottom = !tocPinned || tocPinned.userScrolled;
    const spyId = computeScrollSpyHeadingId(allowBottom);
    if (shouldKeepPinned(tocPinned, spyId)) {
      applyTocActive(tocPinned.headingId);
      return;
    }
    tocPinned = null;
    applyTocActive(spyId);
  }

  window.__readerRescan = function () {
    tocPinned = null;
    lastActiveTocId = null;
    rescanTocRefs();
    syncTocHighlight();
    scheduleInlineMathOverflow();
    updateAllImageContrast();
  };

  function initTocScrollSpy() {
    window.addEventListener("hashchange", syncTocHighlight);
    document.addEventListener("toggle", syncTocHighlight, true);
    let scrollQueued = false;
    window.addEventListener("scroll", () => {
      if (scrollQueued) return;
      scrollQueued = true;
      requestAnimationFrame(() => { scrollQueued = false; syncTocHighlight(); });
    }, { passive: true });
    syncTocHighlight();
  }
  initTocScrollSpy();

  const ANCHOR_FLASH_MS = 6200;
  let activeFlashEl = null;
  let anchorFlashTimer = null;
  let activeRunController = null;
  let pendingHashFrame = 0;

  function clearAnchorFlash() {
    if (anchorFlashTimer) {
      clearTimeout(anchorFlashTimer);
      anchorFlashTimer = null;
    }
    if (activeFlashEl) {
      activeFlashEl.classList.remove("anchor-flash");
      activeFlashEl = null;
    }
  }

  function startAnchorFlash(el) {
    if (!el || !el.isConnected) return;
    clearAnchorFlash();
    activeFlashEl = el;
    void el.offsetWidth;
    el.classList.add("anchor-flash");
    anchorFlashTimer = setTimeout(() => {
      if (activeFlashEl === el) {
        el.classList.remove("anchor-flash");
        activeFlashEl = null;
      }
      anchorFlashTimer = null;
    }, ANCHOR_FLASH_MS);
  }

  function findTargetByHash(rawHash) {
    const cleaned = String(rawHash || "").replace(/^#/, "").split(":~:")[0];
    if (!cleaned) return null;
    const decoded = decodeHashId(cleaned);
    return document.getElementById(decoded) || document.getElementById(cleaned);
  }

  function expandHiddenAncestors(rawEl) {
    let changed = false;
    let cur = rawEl.parentElement;
    while (cur) {
      if (cur.tagName === "DETAILS" && !cur.open) {
        cur.open = true;
        changed = true;
      }
      if (cur.getAttribute("hidden") === "until-found") {
        cur.removeAttribute("hidden");
        changed = true;
      }
      cur = cur.parentElement;
    }
    return changed;
  }

  function hasSize(el) {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  function resolveVisualTarget(rawEl) {
    if (hasSize(rawEl)) return rawEl;
    const semantic = rawEl.closest(
      "tr, h1, h2, h3, h4, h5, h6, summary, li, p, dt, dd, blockquote, pre, figure, .m3-disclosure"
    );
    if (semantic && hasSize(semantic)) return semantic;
    let cur = rawEl.parentElement;
    while (cur && cur !== document.body && cur !== document.documentElement) {
      if (hasSize(cur)) return cur;
      cur = cur.parentElement;
    }
    return rawEl;
  }

  function getViewportHeight() {
    const vv = window.visualViewport;
    if (vv && vv.scale <= 1.01 && vv.height > 0) return vv.height;
    return window.innerHeight || document.documentElement.clientHeight;
  }

  function getMinTopOffset(el) {
    const smt = parseFloat(getComputedStyle(el).scrollMarginTop);
    if (Number.isFinite(smt) && smt > 0) return smt;
    const headerHeight = parseFloat(
      getComputedStyle(document.documentElement).getPropertyValue("--header-height")
    );
    return (Number.isFinite(headerHeight) ? headerHeight : 0) + 12;
  }

  function computeAlignment(el) {
    const rect = el.getBoundingClientRect();
    const vh = getViewportHeight();
    const minTop = getMinTopOffset(el);
    const usableHeight = Math.max(0, vh - minTop);
    const desiredTop =
      rect.height >= usableHeight
        ? minTop
        : minTop + (usableHeight - rect.height) / 2;
    const delta = rect.top - desiredTop;
    const targetY = Math.max(0, Math.round(window.scrollY + delta));
    return { rect, vh, minTop, desiredTop, delta, targetY };
  }

  function scrollInstantTo(y) {
    try {
      window.scrollTo({ top: y, left: window.scrollX, behavior: "instant" });
    } catch {
      const root = document.documentElement;
      const prev = root.style.scrollBehavior;
      root.style.scrollBehavior = "auto";
      window.scrollTo(window.scrollX, y);
      root.style.scrollBehavior = prev;
    }
  }

  function waitForScrollSettle(signal, { maxWait = 1100, idleMs = 120, startWaitMs = 120 } = {}) {
    return new Promise((resolve) => {
      if (signal.aborted) return resolve(false);
      let doneFlag = false;
      let sawScroll = false;
      let idleTimer = null;
      let startTimer = null;
      let maxTimer = null;

      const finish = (ok) => {
        if (doneFlag) return;
        doneFlag = true;
        clearTimeout(idleTimer);
        clearTimeout(startTimer);
        clearTimeout(maxTimer);
        window.removeEventListener("scroll", onScroll);
        window.removeEventListener("scrollend", onScrollEnd);
        signal.removeEventListener("abort", onAbort);
        resolve(ok);
      };

      const onAbort = () => finish(false);
      const onScrollEnd = () => finish(true);
      const onScroll = () => {
        sawScroll = true;
        clearTimeout(startTimer);
        clearTimeout(idleTimer);
        idleTimer = setTimeout(() => finish(true), idleMs);
      };

      signal.addEventListener("abort", onAbort, { once: true });
      window.addEventListener("scroll", onScroll, { passive: true });
      if ("onscrollend" in window) {
        window.addEventListener("scrollend", onScrollEnd, { once: true });
      }

      startTimer = setTimeout(() => {
        if (!sawScroll) finish(true);
      }, startWaitMs);
      maxTimer = setTimeout(() => finish(true), maxWait);
    });
  }

  function isElementInView(el) {
    const r = el.getBoundingClientRect();
    const vh = getViewportHeight();
    return r.bottom > 0 && r.top < vh;
  }

  function bindUserAbort(controller, signal, onUserAbort) {
    requestAnimationFrame(() => {
      if (signal.aborted) return;
      const onUserIntent = () => {
        if (typeof onUserAbort === "function") onUserAbort();
        controller.abort();
      };
      const abortKeys = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "]);
      const onKey = (e) => { if (abortKeys.has(e.key)) onUserIntent(); };
      ["wheel", "touchstart", "pointerdown"].forEach((ev) =>
        window.addEventListener(ev, onUserIntent, { passive: true, once: true, signal })
      );
      window.addEventListener("keydown", onKey, { passive: true, signal });
    });
  }

  function markPinArrived(pin) {
    if (tocPinned !== pin) return;
    pin.inFlight = false;
    pin.settleY = getScrollY();
  }

  function finalizeFocusPin(pin, endReason) {
    if (tocPinned !== pin || endReason === "replaced") return;
    if (endReason === "user") {
      if (pin.inFlight) tocPinned = null;
      else pin.userScrolled = true;
      syncTocHighlight();
      return;
    }
    markPinArrived(pin);
    applyTocActive(pin.headingId);
  }

  async function focusAnchorTarget(rawHash, options = {}) {
    const mode = options.mode === "arrival" ? "arrival" : "inpage";
    const rawEl = findTargetByHash(rawHash);
    if (!rawEl) return;

    lastFocusKey = decodeHashId(rawHash);
    lastFocusAt = performance.now();

    activeRunController?.abort();
    const controller = new AbortController();
    const { signal } = controller;
    activeRunController = controller;

    expandHiddenAncestors(rawEl);
    rescanTocRefs();
    const el = resolveVisualTarget(rawEl);
    const pin = {
      headingId: resolveTocHeadingId(rawEl),
      anchorEl: rawEl,
      inFlight: true,
      settleY: getScrollY(),
      userScrolled: false,
    };
    tocPinned = pin;
    applyTocActive(pin.headingId);

    const root = document.documentElement;
    const prevOverflowAnchor = root.style.overflowAnchor;
    root.style.overflowAnchor = "none";

    const observers = [];
    let cleanupTimer = null;
    let endReason = "replaced";
    signal.addEventListener("abort", () => {
      clearTimeout(cleanupTimer);
      observers.forEach((o) => o.disconnect());
      observers.length = 0;
      root.style.overflowAnchor = prevOverflowAnchor;
      if (activeRunController === controller) activeRunController = null;
      finalizeFocusPin(pin, endReason);
    }, { once: true });

    bindUserAbort(controller, signal, () => { endReason = "user"; });

    let flashed = false;
    const ensureFlash = () => {
      if (flashed || signal.aborted) return;
      if (isElementInView(el)) {
        flashed = true;
        startAnchorFlash(el);
      }
    };

    let programmaticUntil = 0;
    let corrections = 0;
    const alignInstant = () => {
      if (signal.aborted || !el.isConnected || corrections >= 18) return false;
      const a = computeAlignment(el);
      if (Math.abs(a.delta) <= 5) {
        ensureFlash();
        return true;
      }
      const beforeY = window.scrollY;
      programmaticUntil = performance.now() + 80;
      corrections += 1;
      scrollInstantTo(a.targetY);
      if (tocPinned === pin && !pin.userScrolled) pin.settleY = getScrollY();
      const afterY = window.scrollY;
      ensureFlash();
      return Math.abs(afterY - beforeY) >= 1 || Math.abs(a.targetY - afterY) <= 5;
    };

    let alignRaf = 0;
    const scheduleAlign = () => {
      if (signal.aborted || alignRaf) return;
      alignRaf = requestAnimationFrame(() => {
        alignRaf = 0;
        alignInstant();
      });
    };

    const attachStabilizers = (windowMs) => {
      if (signal.aborted) return;
      if (typeof ResizeObserver === "function") {
        const ro = new ResizeObserver(() => scheduleAlign());
        ro.observe(document.querySelector(".article-content") || document.body);
        ro.observe(el);
        observers.push(ro);
      }
      window.visualViewport?.addEventListener("resize", scheduleAlign, { signal });
      document.fonts?.ready?.then(() => !signal.aborted && scheduleAlign());
      if (document.readyState !== "complete") {
        window.addEventListener("load", () => {
          scheduleAlign();
          clearTimeout(cleanupTimer);
          cleanupTimer = setTimeout(() => { endReason = "settled"; controller.abort(); }, 900);
        }, { once: true, signal });
      }
      cleanupTimer = setTimeout(() => { endReason = "settled"; controller.abort(); }, windowMs);
    };

    const runArrivalMode = () => {
      alignInstant();
      requestAnimationFrame(() => {
        alignInstant();
        markPinArrived(pin);
      });
      const nativeGuardEnd = performance.now() + 500;
      window.addEventListener("scroll", () => {
        if (signal.aborted || performance.now() < programmaticUntil || performance.now() > nativeGuardEnd) return;
        const a = computeAlignment(el);
        if (Math.abs(a.rect.top - a.minTop) <= 20 && Math.abs(a.delta) > 12) scheduleAlign();
      }, { passive: true, signal });
      attachStabilizers(document.readyState === "complete" ? 1200 : 3500);
      setTimeout(() => { if (!flashed && !signal.aborted) { flashed = true; startAnchorFlash(el); } }, 150);
    };

    const runInpageMode = async () => {
      const first = computeAlignment(el);
      if (Math.abs(first.delta) <= 5) {
        markPinArrived(pin);
        startAnchorFlash(el);
        flashed = true;
        attachStabilizers(450);
        return;
      }
      programmaticUntil = performance.now() + 1200;
      window.scrollTo({ top: first.targetY, left: window.scrollX, behavior: "smooth" });
      const ok = await waitForScrollSettle(signal, { maxWait: 1100, idleMs: 120, startWaitMs: 120 });
      if (!ok || signal.aborted) return;
      alignInstant();
      markPinArrived(pin);
      if (!flashed) { flashed = true; startAnchorFlash(el); }
      attachStabilizers(450);
    };

    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (mode === "arrival" || reduceMotion) { runArrivalMode(); return; }
    await runInpageMode();
  }

  function isSamePageAnchorLink(link) {
    if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")) return null;
    try {
      const url = new URL(link.href, window.location.href);
      const sameDoc = ["origin", "pathname", "search"].every((k) => url[k] === window.location[k]);
      return sameDoc && url.hash ? url.hash : null;
    } catch {
      return null;
    }
  }

  function isPlainLeftClick(e) {
    return !e.defaultPrevented && e.button === 0 && !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey);
  }

  function pushAnchorHistory(displayHash) {
    if (decodeHashId(window.location.hash) === decodeHashId(displayHash)) return;
    try {
      const prev = Object.assign({}, history.state || {}, { spa: true, scrollY: getScrollY() });
      history.replaceState(prev, "", window.location.href);
    } catch { /* ignore history restrictions */ }
    history.pushState({ spa: true, scrollY: 0 }, "", displayHash);
  }

  function handleAnchorLinkClick(e) {
    if (!isPlainLeftClick(e)) return;
    const link = e.target?.closest ? e.target.closest("a[href]") : null;
    const hash = isSamePageAnchorLink(link);
    if (!hash || !findTargetByHash(hash)) return;
    e.preventDefault();
    let displayHash = hash;
    try { displayHash = decodeURIComponent(hash); } catch { /* keep raw hash */ }
    pushAnchorHistory(displayHash);
    focusAnchorTarget(displayHash, { mode: "inpage" });
  }

  function clearFocusPinAndSync() {
    tocPinned = null;
    syncTocHighlight();
    requestAnimationFrame(syncTocHighlight);
  }

  function initAnchorFocus() {
    window.__focusAnchorTarget = focusAnchorTarget;
    document.addEventListener("click", handleAnchorLinkClick);

    const scheduleHashFocus = () => {
      if (!window.location?.hash) {
        clearFocusPinAndSync();
        return;
      }
      const key = decodeHashId(window.location.hash);
      if (key === lastFocusKey && performance.now() - lastFocusAt < 250) return;
      if (pendingHashFrame) cancelAnimationFrame(pendingHashFrame);
      pendingHashFrame = requestAnimationFrame(() => {
        pendingHashFrame = 0;
        focusAnchorTarget(window.location.hash, { mode: "inpage" });
      });
    };
    window.addEventListener("hashchange", scheduleHashFocus);
    window.addEventListener("popstate", scheduleHashFocus);
    window.navigation?.addEventListener("navigatesuccess", scheduleHashFocus);

    window.addEventListener("pageshow", (e) => {
      if (e.persisted && window.location?.hash) {
        focusAnchorTarget(window.location.hash, { mode: "arrival" });
      }
    });

    if (window.location?.hash) {
      const boot = () => focusAnchorTarget(window.location.hash, { mode: "arrival" });
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot, { once: true });
      } else {
        boot();
      }
    }
  }
  initAnchorFocus();

  const STALE_SCROLL_KEY = "stale-reload-scroll-y";
  const STALE_LATEST_VER_KEY = "site-latest-ver";

  function extractQueryVer(url) {
    const s = String(url || "");
    const i = s.indexOf("?v=");
    return i < 0 ? "" : s.slice(i + 3).split("&")[0].split("#")[0];
  }

  function readMetaVal(doc, name) {
    return doc?.querySelector?.(`meta[name="${name}"]`)?.getAttribute("content") || "";
  }

  function readAttr(doc, sel, attr) {
    const el = doc?.querySelector?.(sel);
    return el ? (el.getAttribute(attr) || "") : "";
  }

  function readVersionFromDoc(doc) {
    const root = doc?.documentElement;
    return {
      machineHash: readMetaVal(doc, "machine-hash"),
      pageVer: readMetaVal(doc, "page-ver"),
      navVer: root ? (root.getAttribute("data-nav-path") || "") : "",
      pagesVer: root ? (root.getAttribute("data-pages-path") || "") : "",
      cssVer: extractQueryVer(readAttr(doc, 'link[href*="shirone-reader.css?v="]', "href")),
      jsVer: extractQueryVer(readAttr(doc, 'script[src*="assets/app.js?v="]', "src")),
    };
  }

  function matchAttr(html, re) {
    const m = re.exec(html || "");
    return m ? m[1] : "";
  }

  function readVersionFromHtml(html) {
    return {
      machineHash: matchAttr(html, /<meta\s+name="machine-hash"\s+content="([^"]+)"/i),
      pageVer: matchAttr(html, /<meta\s+name="page-ver"\s+content="([^"]+)"/i),
      navVer: matchAttr(html, /data-nav-path="([^"]+)"/i),
      pagesVer: matchAttr(html, /data-pages-path="([^"]+)"/i),
      cssVer: extractQueryVer(matchAttr(html, /<link[^>]+href="([^"]*shirone-reader\.css\?v=[^"]+)"/i)),
      jsVer: extractQueryVer(matchAttr(html, /<script[^>]+src="([^"]*assets\/app\.js\?v=[^"]+)"/i)),
    };
  }

  function isContentStale(cached, remote) {
    if (cached.pageVer && remote.pageVer) return cached.pageVer !== remote.pageVer;
    if (!cached.machineHash || !remote.machineHash) return true;
    return cached.machineHash !== remote.machineHash;
  }

  function isAssetStale(a, b) {
    return Boolean(a && b && a !== b);
  }

  function diffVersionModules(cached, remote) {
    const changed = [];
    if (isContentStale(cached, remote)) changed.push("content");
    if (isAssetStale(cached.navVer, remote.navVer) || isAssetStale(cached.pagesVer, remote.pagesVer)) changed.push("nav");
    if (isAssetStale(cached.cssVer, remote.cssVer)) changed.push("css");
    if (isAssetStale(cached.jsVer, remote.jsVer)) changed.push("js");
    return changed;
  }

  function saveLatestVer(ver) {
    if (!ver) return;
    const keys = ["navVer", "pagesVer", "cssVer", "jsVer"];
    const payload = {};
    let hasAny = false;
    for (const k of keys) {
      payload[k] = ver[k] || "";
      if (payload[k]) hasAny = true;
    }
    if (!hasAny) return;
    try { sessionStorage.setItem(STALE_LATEST_VER_KEY, JSON.stringify(payload)); } catch (_e) { return; }
  }

  function isToolPage() {
    if (document.body?.getAttribute?.("data-slash-owner") === "tool") return true;
    return /(?:^|\/)tool(?:\/|$)/.test(location.pathname || "");
  }

  const MODULE_LABELS = { content: "正文", nav: "导航", css: "样式", js: "脚本" };

  function buildStaleLabel(changed) {
    const parts = changed.map((m) => MODULE_LABELS[m]).filter(Boolean);
    const detail = parts.length ? `（${parts.join("、")}）` : "";
    return `当前查看的是旧页面${detail}，点击右侧按钮刷新`;
  }

  function saveReloadScroll() {
    try { sessionStorage.setItem(STALE_SCROLL_KEY, String(window.scrollY || 0)); } catch (_e) { return; }
  }

  function restoreReloadScroll() {
    try {
      const saved = sessionStorage.getItem(STALE_SCROLL_KEY);
      if (saved === null) return;
      sessionStorage.removeItem(STALE_SCROLL_KEY);
      const y = Number(saved);
      if (Number.isFinite(y) && y > 0) {
        requestAnimationFrame(() => window.scrollTo(0, y));
      }
    } catch (_e) { return; }
  }

  function needsHardReload(changed) {
    if (changed.includes("js")) return true;
    if (isToolPage() && changed.includes("content")) return true;
    return false;
  }

  function applyModularRefresh(state, btn) {
    const { changed, html, path } = state;
    const stillSame = (location.pathname + location.search) === path;
    if (needsHardReload(changed) || !stillSame || !html || typeof window.__spaApplyHtml !== "function") {
      saveReloadScroll();
      location.reload();
      return;
    }
    btn.classList.add("is-spinning");
    Promise.resolve(window.__spaApplyHtml(html, { keepScroll: true, modules: changed }))
      .then((ok) => {
        if (!ok) {
          saveReloadScroll();
          location.reload();
          return;
        }
        state.changed = [];
        state.html = "";
        updateStaleIndicator(state);
      })
      .finally(() => btn.classList.remove("is-spinning"));
  }

  function updateStaleIndicator(state) {
    const bar = document.getElementById("stale-page-indicator");
    if (!bar) return;
    const textEl = bar.querySelector(".stale-top-indicator__text");
    const show = state.changed.length > 0;
    bar.hidden = !show;
    if (show && textEl) textEl.textContent = buildStaleLabel(state.changed);
  }

  function initStaleCheck() {
    restoreReloadScroll();
    const state = { changed: [], html: "", path: "" };
    const btn = document.getElementById("stale-refresh-btn");
    if (btn) btn.addEventListener("click", () => applyModularRefresh(state, btn));
    if (typeof fetch !== "function") return;

    let lastCheckAt = 0;
    let inFlight = false;
    const checkLocalMissing = () => {
      const cached = readVersionFromDoc(document);
      if (!cached.pageVer && !cached.machineHash) {
        state.changed = ["content"];
        state.html = "";
        state.path = location.pathname + location.search;
        updateStaleIndicator(state);
      }
      return cached;
    };
    const clearState = () => {
      state.changed = [];
      state.html = "";
      state.path = location.pathname + location.search;
      updateStaleIndicator(state);
    };
    const setStaleState = (changed, html, checkPath) => {
      state.changed = changed;
      state.html = changed.length ? html : "";
      state.path = checkPath;
      updateStaleIndicator(state);
    };
    const canAutoApplyChanges = (changed, opts) =>
      Boolean(opts?.autoApply) && changed.length > 0
        && !needsHardReload(changed) && typeof window.__spaApplyHtml === "function";
    const handleRemoteHtml = (html, cached, checkPath, opts) => {
      if (!html || (location.pathname + location.search) !== checkPath) return;
      const remote = readVersionFromHtml(html);
      saveLatestVer(remote);
      const changed = diffVersionModules(cached, remote);
      if (canAutoApplyChanges(changed, opts)) {
        Promise.resolve(window.__spaApplyHtml(html, { keepScroll: true, modules: changed }))
          .then((ok) => (ok ? clearState() : setStaleState(changed, html, checkPath)));
        return;
      }
      setStaleState(changed, html, checkPath);
    };
    const run = (force, opts) => {
      const now = Date.now();
      if (inFlight || (!force && now - lastCheckAt < 15000)) return;
      const cached = checkLocalMissing();
      const checkPath = location.pathname + location.search;
      inFlight = true;
      lastCheckAt = now;
      fetch(checkPath, { cache: "reload", credentials: "same-origin" })
        .then((r) => (r.ok ? r.text() : ""))
        .then((html) => handleRemoteHtml(html, cached, checkPath, opts))
        .catch(() => {})
        .finally(() => { inFlight = false; });
    };
    window.__staleCheck = (force, opts) => run(Boolean(force), opts);
    window.__staleClear = clearState;
    window.__staleDiffModules = diffVersionModules;
    const schedule = () => setTimeout(() => run(true), 1500);
    if (document.readyState === "complete") schedule();
    else window.addEventListener("load", schedule, { once: true });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") run(false);
    });
    window.addEventListener("pageshow", (e) => {
      if (e.persisted) run(true);
    });
  }
  initStaleCheck();
})();
