---
name: course-intake
description: >-
  Invoke when scanning Chaoxing homework gaps (`chaoxing-diff` / `chaoxing-fc`), syncing fetched
  assignments/materials into this repo, archiving new photos/textbook scans
  under `/mnt/hdd/study/` (`微信图片_*.jpg`, `归档-jxl.py`), running `docfix`/`ocr`
  or photo transcription, writing homework/note solutions with `double-sign` and
  `triple-sign`, or syncing `通用电气` and site gates.
---

# 课程资料整理与作业运维（Failure Delta 版）

机械格式与结构约束（标题、编号、反人类词、解答自足、白名单、`Walkthrough`、`FACTS`）以 git 钩子报错为准；学习通鉴权、工具路由与字体表排障见全局 skill `chaoxing-full-control`，不在此重复。

## 1. 学习通扫缺与建单陷阱

- **扫缺后过滤两类假缺口**：跑 `chaoxing-diff --repo . --missing-only --json`（底层调系统 `chaoxing-fc works`）后，剔除 `劳动教育`、`形势与政策` 等非仓库通识课，并对旧 `MISSING` 核对仓内重命名页（如 `1概述部分客观题.md`、`2.1变压器认识与生产.md`），只抓真正未入库作业。
- **补查 `works` 盲区与 `pending_issue`**：全局 `chaoxing-fc works` 会漏掉**考试**与 **`未开始`（`status="unknown"`）作业**——需全量核对时补跑 `chaoxing-fc deadlines` 或单课 `chaoxing-fc works <course>`；对其报出的 `PENDING_ISSUE` 须核清关联 Issue 开闭状态，勿只看计数略过。
- **下载目录坑点**：系统版 `chaoxing-fc` 默认 `download_dir` 落在 `~/.local/lib/python3.14/downloads`，调用 `chaoxing-fc download` 务必显式传 `-o <目标目录>`。
- **字体门禁与缺题面自动建单**：`font_unmapped_chars > 0` 或退出码 `3`（认证失败）严禁猜字；平台只给题号清单且本地无教材原页时，**不猜补建页，直接 `gh issue create` 自动建单并写清三态**（`是否缺件 / 是否双签 / 是否三签`）、`taskrefId`、截止时间及已核对题号清单。

## 2. 图片归档与预处理坑点

- **无损归档硬顺序（禁手跑 `cjxl`）**：图片原件一律跑 `python3 /mnt/hdd/study/工具/归档-jxl.py <课名> <文件...>`（脚本先打印原件 SHA-256，再用 `vips copy [distance=0,effort=7]` 无损落盘 `<课>/原始资料/`，**不自动删原件**）。调用方确认 `compare -metric AE` = `0` 后再清原件与 `downloads/` 重复副本。**禁止未经要求写入 `/mnt/hdd/study/_其他资料/`**（含全量作业清单快照）。
- **OCR-first 坑点（分流红线见 `AGENTS.md` 第 3 条）**：先跑 `docfix --mode doc`（自动铺白防透明黑底；**禁 `--mode clean` 抹细灰线**）→ 直接跑 `ocr`（`-m ocr` / `-m formula` / `-m table`；**单指令自动启停与周期续期回收显存，无需手跑 `serve --bg`/`stop`**；横倒或乱码时补跑 `ocr --rotate 90|180|270`）。
- **仅当 OCR 判定含图件或公式残缺/乱码时**：对该单张跑 `docfix --mode swinir2x` 或 `doc` + `python3 .githooks/prepare-photos.py <文件> --out /tmp/reading`，派只读读图子代理（每次 `≤6` 张、每张只 Read 1 次、禁裁剪修图；仅 180° 倒立允许 `flip-photo.py` 后重读 1 次；小符号问「与图中已定参照同向还是镜像」；多页教材先追加落 `/tmp/<课>-<主题>.md` 再另派不碰图代理写作）。

## 3. 派单编排与按需加载提示词

- **按需加载模板**：派「读图转录 / 单题写作 / `double-sign` / `triple-sign`」子代理前，读取 [subagent-prompts.md](./references/subagent-prompts.md) 对应隔离模板；写课堂笔记前，读取 [note-template.md](./references/note-template.md)。
- **顺序不可颠倒**：写作（锁死只改 1 个目标 `.md`）→ **`double-sign` 盲测全绿 → `triple-sign` 理论闭环** → 回写 GitHub Issue 三态。电路模拟与出图路由见 `AGENTS.md` 第 4 条。
- **最后由主线程评估 `通用电气`**：本课入库且全门禁变绿后，主线程核查新增知识点是否需补入 `课程总览/通用电气/交叉内容/` 与 `Walkthrough.md`，禁止在单题写作子代理内跨课改写。

## 4. 转写收口与入库收尾

- **写笔记前先查课件**：整理课堂录音转写或现场照前，先检索 `/mnt/hdd/study/<课>/课件/`（及 `章节资料/`）对应 PPT/PDF，核对公式、符号与例题参数。
- **无钩子前道检查**：未知时段先对 `AGENTS.md` 课表硬停手；不跑例行录音缺口扫描（仅用户要求时调 `/mnt/hdd/study/工具/录音检索.py`）；不再收 `.doc` 脱壳（历史工具见 `/mnt/hdd/study/工具/提取-doc转写.py`）。
- **入库收尾链路**：补齐分类/课程/原始资料 `index.md` + `Walkthrough.md` + `.gitignore` 精确白名单 + `站点/页面清单.mjs` 与 `站点/build.mjs` `NAV` → `(cd 站点 && pnpm run build && pnpm test)` → `git commit`（钩子自动过门禁）→ `act --action-offline-mode`。
