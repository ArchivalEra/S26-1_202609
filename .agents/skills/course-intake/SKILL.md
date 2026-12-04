---
name: course-intake
description: >-
  Invoke when scanning Chaoxing homework gaps (`chaoxing-diff`/`hw-diff`),
  crawling questions or images, running `docfix`/`ocr` or photo transcription,
  writing homework/note solutions with `double-sign` and `triple-sign`,
  archiving transcripts in `/mnt/hdd/study/`, or syncing `通用电气` and site
  gates.
---

# 课程资料整理与作业运维（Failure Delta 版）

凡有 `.githooks/`、`reflect-local/`、`站点/plugins/` 钩子机械拦停的格式与结构约束（标题、编号、反人类词、解答自足、白名单、`Walkthrough` 入口、`FACTS`），以钩子报错提示为准，本 skill 不重复复述。

## 1. 学习通扫缺与抓题陷阱

- **先过滤通识课**：跑 `hw-diff --missing-only`（扩展未连加 `--launch-browser`）后剔除 `劳动教育`、`形势与政策` 等非仓库课程，只抓本仓专业课。
- **过期未提交作业禁拼裸 URL**：`mtaskmsgspecial` 不渲染入口、裸拼 `doHomeWorkNew` 会因缺 `cpi`/`enc` 报「无效的用户！」；必须按 `/mnt/hdd/study/工具/查学习通作业.md` 2026-11-27 节走 `space/index` → `mooc2/work/list` 拿签名地址。
- **`ananas` 题图跨域**：禁止在页面 JS 里 `fetch` `p.ananas.chaoxing.com`，必须宿主机 `curl -sL -H "Referer: https://mooc1-api.chaoxing.com/"` 下载后归档 `.jxl`。

## 2. 图片分流与防烧钱（`docfix` / `ocr` / 读图）

- **工具分流（不可混用）**：
  - **纯文字 / 公式 / 表格截图**：`docfix`（自动铺白防透明黑底）→ `ocr serve --bg` 常驻批量抽文本/LaTeX（`-m formula` / `-m table`），跑完立刻 `ocr stop` 释放显存。
  - **电路图 / 波形图 / 教材拍摄件**：**禁止用 `ocr` 认拓扑与连线**（实测会丢线与幻觉编表）；也**禁止用 `docfix --mode clean`**（会抹掉细灰线），用 `--mode swinir2x` 或 `doc`，再跑 `python3 .githooks/prepare-photos.py <源目录> --out /tmp/reading` 生成竖屏 JPG 副本。
- **读图子代理铁律**：每次 `≤6` 张 JPG、每张只 Read 1 次、禁裁剪修图；仅 180° 倒立允许 `flip-photo.py` 后重读 1 次；小符号问「与图中已定参照同向还是镜像」；多页教材先追加落盘 `/tmp/<课>-<主题>.md` 再另派不碰图代理写作。

## 3. 派单编排与按需加载提示词

- **按需加载模板**：派「读图转录 / 单题写作 / `double-sign` / `triple-sign`」子代理前，**必须按需读取** [subagent-prompts.md](./references/subagent-prompts.md) 取对应隔离模板（禁止平时预先全部塞入上下文）。
- **顺序不可颠倒**：写作（锁死只改 1 个目标 `.md`）→ **`double-sign` 盲测全绿 → `triple-sign` 理论闭环** → 回写 GitHub Issue 三态（`是否缺件 / 是否双签 / 是否三签`）。缺图经 T3 跨线程外包给 `ltspice-mcp`（`/mnt/hdd/t3code-projects/ltspice-mcp`，待宿主 `ngspice` 就绪后施工）。
- **最后由主线程评估 `通用电气`**：本课入库且全门禁变绿后，主线程核查新增知识点是否需补入 `课程总览/通用电气/交叉内容/` 与 `Walkthrough.md`，禁止在单题写作子代理内跨课改写。

## 4. 转写收口与历史工具边界

- **无钩子前道检查**：未知时段先对 `AGENTS.md` 课表硬停手；不跑例行录音缺口扫描（仅用户明确要求时调 `/mnt/hdd/study/工具/录音检索.py`）；不再收 `.doc` 脱壳（历史工具见 `/mnt/hdd/study/工具/提取-doc转写.py`）。
- **入库收尾链路**：补齐分类/课程/原始资料 `index.md` + `Walkthrough.md` + `.gitignore` 精确白名单 + `站点/页面清单.mjs` 与 `站点/build.mjs` `NAV` → `(cd 站点 && npm run build && npm test)` → `python3 zreflect/registry.py --run commit` → `act --action-offline-mode`（触及 `reflect-local/`、`knobs.json`、`PRINCIPLES.md` 或 `questions/*.md` 先走 `trust.py --sync`）。
