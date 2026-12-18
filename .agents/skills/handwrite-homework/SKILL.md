---
name: handwrite-homework
description: >
  Explicit-use skill for rendering solved course homework into handwritten
  notebook/lined/grid/blank A4 PDFs and .heic images via homework_render.py and
  Scheme B glyph banks. Do not auto-invoke; use handwritten-scan-report for
  .docx lab reports and glyph extraction.
disable-model-invocation: true
---

# 手写作业直出（`handwrite-homework`）

将已完成验算（`double-sign` / `triple-sign`）的课程作业渲染为笔记本/横线/方格/空白 A4 手写扫描 PDF 与 `.heic` 照片。共用 [handwritten-scan-report](../handwritten-scan-report/SKILL.md) 下的 `scripts/`（不复制脚本）；缺字补采与字库工作台仍回 `handwritten-scan-report`。

## 硬陷阱与分离运行时（先看再跑）

- **双 Python 运行时分裂**（勿混用）：
  - `render`（需 `scipy + numpy + PIL`）：`/mnt/hdd/t3code-projects/.venv-ltspice-mcp/bin/python`（`ppocr_env` 缺 `scipy`，系统 `python3` 缺 `numpy`）。
  - `pack`（需 `pymupdf`）：`/usr/bin/python3`（`.venv-ltspice-mcp` 缺 `pymupdf`）。
- **`render` 第二参数禁传 `canonical/`**：`homework_render.py render <spec.json> <scan_dir> <out.pdf>` 会把 `scan_*.jpg` 写进 `<scan_dir>`；必须传临时目录（如 `/tmp/.../scans`），严禁传入 `/mnt/hdd/handwriting_lab/profiles/<pid>/canonical/`。
- **笔记本格式与页眉隐私**：默认 `"paper": "notebook"`、`"em_pt": 10.6`、`"line_gap": 2.45`；`"header"` 只写 `{"title": "<日期>", "date": "<日期>"}`，**不填 `name` 与 `student_id`**。

## 执行流程（4 步，含 2 个 STOP GATE）

1. **构造作业 JSON**：
   - `items` 每项含 `q`（如 `"4.2："`）、`paras`（支持 `_{sub}`、`^{sup}`、`\overline{...}`、`\frac{a}{b}`、`·`、`×`、`-`；乘号直接写 `×` 勿写 `*`）及可选手绘配图 `"plot"` + `"plot_h_pt"`。
2. **STOP GATE 1 — 缺字预检**：
   - 渲染前调用 `glyph_render.preflight_missing_chars(spec, person_id=...)`。
   - 若有缺字：少量可先等价改写措辞（如 `相邻→相接`、`吸收→化简`），或调 `ppocr_extract.py rewrite-grid` 出 `>=18 mm` 方格让用户补写；**零缺字前禁止强行出图**。
3. **渲染、打包与 `.heic` 导出**：
   - 渲染：`RENDER_PY .../scripts/homework_render.py render <spec.json> <tmp_scan_dir> <out.pdf> --seed <int>`
   - 打包：`/usr/bin/python3 .../scripts/homework_render.py pack <tmp_scan_dir> <out.pdf>`
   - 转 `.heic`：`magick <tmp_scan_dir>/scan_1.jpg <YYYY-MM-DD作业_题号>.heic`（多页逐页加 `_p1`、`_p2`）。
4. **STOP GATE 2 — 只读子代理目视质检**：
   - 派只读 `research` 子代理核查每页 `scan_*.jpg`：页眉无姓名/学号、无裁边或文字/波形重叠、无断笔或空白框（tofu）、`-` 短于 `一`、`×` 非 `*`，全部 `PASS` 后再交付。
