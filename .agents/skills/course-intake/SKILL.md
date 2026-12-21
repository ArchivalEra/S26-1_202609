---
name: course-intake
description: >-
  Invoke when scanning Chaoxing homework gaps (`chaoxing-diff`),
  fetching questions or images via `Chaoxing-Full-Control` (`chaoxing_mcp`/`chaoxing-fc`),
  running `docfix`/`ocr` or photo transcription, writing homework/note solutions
  with `double-sign` and `triple-sign`, archiving transcripts in `/mnt/hdd/study/`,
  or syncing `通用电气` and site gates.
---

# 课程资料整理与作业运维（Failure Delta 版）

凡有 `.githooks/`、`reflect-local/`、`站点/plugins/` 钩子机械拦停的格式与结构约束（标题、编号、反人类词、解答自足、白名单、`Walkthrough` 入口、`FACTS`），以钩子报错提示为准，本 skill 不重复复述。

## 1. 学习通扫缺与抓题陷阱（`Chaoxing-Full-Control` 单入口）

- **扫缺后过滤两类假缺口**：跑 `/mnt/hdd/t3code-projects/Chaoxing-Full-Control/.venv/bin/chaoxing-diff --repo . --missing-only --json` 后，剔除 `劳动教育`、`形势与政策` 等非仓库通识课，并对旧 `MISSING` 核对仓内是否已有重命名页（如 `1概述部分客观题.md`、`2.1变压器认识与生产.md`），只抓真正未入库作业。
- **单入口抓题与字体门禁**：统一通过 `chaoxing_mcp`（`get_assignment_detail` / `download_file`）或同源 CLI（`chaoxing-fc --json work-detail` / `download`）拉取题面与附件（不再手拼签名 URL 或页面 JS 抓取）；**若返回 `font_unmapped_chars > 0` 或认证失败，严禁猜字**，先按 `chaoxing-full-control` skill 排查（`chaoxing-fc doctor` / 补字体表），下载题图归档 `.jxl`。

## 2. 图片分流与防烧钱（`docfix` / `ocr` / 读图）

- **工具分流（不可混用）**：
  - **纯文字 / 公式 / 表格截图**：`docfix`（自动铺白防透明黑底）→ `ocr serve --bg` 常驻批量抽文本/LaTeX（`-m formula` / `-m table`），跑完立刻 `ocr stop` 释放显存。
  - **电路图 / 波形图 / 教材拍摄件**：**禁止用 `ocr` 认拓扑与连线**（实测会丢线与幻觉编表）；也**禁止用 `docfix --mode clean`**（会抹掉细灰线），用 `--mode swinir2x` 或 `doc`，再跑 `python3 .githooks/prepare-photos.py <源目录> --out /tmp/reading` 生成竖屏 JPG 副本。
- **读图子代理铁律**：每次 `≤6` 张 JPG、每张只 Read 1 次、禁裁剪修图；仅 180° 倒立允许 `flip-photo.py` 后重读 1 次；小符号问「与图中已定参照同向还是镜像」；多页教材先追加落盘 `/tmp/<课>-<主题>.md` 再另派不碰图代理写作。

## 3. 派单编排与按需加载提示词

- **按需加载模板**：派「读图转录 / 单题写作 / `double-sign` / `triple-sign`」子代理前，**必须按需读取** [subagent-prompts.md](./references/subagent-prompts.md) 取对应隔离模板（禁止平时预先全部塞入上下文）。
- **顺序不可颠倒**：写作（锁死只改 1 个目标 `.md`）→ **`double-sign` 盲测全绿 → `triple-sign` 理论闭环** → 回写 GitHub Issue 三态（`是否缺件 / 是否双签 / 是否三签`）。电路模拟与出图经 T3 跨线程外包给 `GeneralElectric`（`/mnt/hdd/t3code-projects/GeneralElectric`）。
- **最后由主线程评估 `通用电气`**：本课入库且全门禁变绿后，主线程核查新增知识点是否需补入 `课程总览/通用电气/交叉内容/` 与 `Walkthrough.md`，禁止在单题写作子代理内跨课改写。

## 4. 转写收口与历史工具边界

- **做课堂笔记前先查对应课件（精简笔记模板）**：整理课堂录音转写或现场照生成课堂笔记前，先到 `/mnt/hdd/study/<课>/课件/`（及 `章节资料/`）检索对应章节的 PPT/PDF 课件，核对公式、符号、概念定义与例题参数后再动笔。笔记采用精简模板（约 `70–115` 行）：标题下用 `1–2` 句 `> ...` 引用块说明有效时段及对照核验的课件，正文只留 `## 这节课在干什么`、`## 行政与考核`（如有）、`## 题号条目`、`## 没编号但讲了的知识点`，将课件核对出的公式/勘误直接融入正文，不单设 `## 课件补充`、`## 本篇没讲的`、`## 转写与术语` 等冗余尾节。
- **无钩子前道检查**：未知时段先对 `AGENTS.md` 课表硬停手；不跑例行录音缺口扫描（仅用户明确要求时调 `/mnt/hdd/study/工具/录音检索.py`）；不再收 `.doc` 脱壳（历史工具见 `/mnt/hdd/study/工具/提取-doc转写.py`）。
- **入库收尾链路**：补齐分类/课程/原始资料 `index.md` + `Walkthrough.md` + `.gitignore` 精确白名单 + `站点/页面清单.mjs` 与 `站点/build.mjs` `NAV` → `(cd 站点 && pnpm run build && pnpm test)` → `git commit`（钩子自动过门禁）→ `act --action-offline-mode`。
