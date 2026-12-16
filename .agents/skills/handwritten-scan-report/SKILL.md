---
name: handwritten-scan-report
description: >
  Explicit-use pipeline for converting course .docx lab/project reports OR
  solved course homework (lined/grid/blank A4) into authentic handwritten +
  scanned PDFs using Scheme B single-canonical glyph banks, ruler-and-pen plots,
  zero-angle flatbed compositing, and A4 PDF packing. Do not auto-invoke; use
  report-release for electronic .docx/.tsr and course-intake for homework lookup/notes.
disable-model-invocation: true
---

# 手写扫描成品生产线（实验报告 + 手写作业统一版）

本 skill 固化从「个人手写单一真集采样」到「实验报告模板重绘 / A4 手写作业直出」的全部最新实操规则与防崩门禁。电子 `.docx` 排版、`.tsr` 过程存证与多人脱敏见 [report-release](../report-release/SKILL.md)；作业抓题与双签/三签校验见 [course-intake](../course-intake/SKILL.md)。

## 硬红线与分离运行时

- **严禁事项**：AI/生成式伪手写（`CONSTANT`、`ALD-Font`、`NIV`、`PenGPT`）、OpenCV 盲切框、偏旁拼接、死循环全页盲扫 OCR，以及引用已退役旧目录（`capture_input/`、`glyph_bank_v3`、`glyph_bank_v4_uniform`、`manifest_v*`）。
- **双轨配图铁律（`.docx` 机画 vs 手写 `.pdf` 手绘）**：
  - **电子版 `.docx`**（含自留版权版与同学多版）一律嵌入**向量校准机画图**（`GeneralElectric` SVG 经 `rsvg-convert -b white` 转白底 PNG，含独立原理图/曲线与实验四 `表 4-2`/`4-4`、实验五 `表 5-1`/`5-2` 等**模板表内嵌小波形**）。
  - **手写扫描版 `.pdf`（老师原模板边界铁律）**：`base_docx` 仅保留**老师原始模板 `.docx` 中本身已自带/印好**的电路原理图（如实验四/五/六）；凡老师原始模板无图且要求学生「画出测试电路图 / 画接线原理图」的位置（如实验一 `图 1-1/1-2`、实验二 `图 2-1`、实验三 `图 3-1`），`base_docx` 必须留空，手写区所有原理图、曲线/波形、表内嵌迷你波形与作业示意图**必须使用 `scripts/hand_plot_primitives.py` + `GlyphBank` 生成黑水笔手绘图**，严禁把机印 SVG 原理图直接留在手写扫描版上。
- **固定运行时**：
  - `PPOCR_PYTHON=/mnt/hdd/handwriting_lab/ppocr_env/bin/python`（加 `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True FLAGS_use_mkldnn=0`，CPU + `enable_mkldnn=False`）。
  - `OCR_VL_BIN=/home/archivalera/.local/bin/ocr`（`-m spotting` 仅作首轮行文本核对）。
  - `PYMUPDF_PYTHON=/home/archivalera/.local/bin/python3`（`pymupdf` 几何测量、`check_layout.py` 与 A4 PDF 打包）。
  - `/usr/bin/python3`（`PIL`、`numpy`、`scipy`、`matplotlib`；运行渲染、绘图、提取与 `glyph_workbench.py`）。
  - `LIBREOFFICE_BIN=/opt/libreoffice26.8/program/soffice`（将无水印 `base_docx` 转为 `200 DPI` `base_pages`）。

## 1. Scheme B 多人单一真集与补采工作台

1. **按 `registry.json` 单一真集寻址**：手写仓库 `/mnt/hdd/handwriting_lab/` 按人隔离：`profiles/registry.json`（`active_default` 与各 `person_id`）→ `profiles/<person_id>/canonical/{manifest.json, glyphs/, approval_state.json}`。脚本统一通过 `glyph_render.resolve_profile(person_id)` 或 `GlyphBank.from_person(person_id)` 寻址，不得硬编码字库目录，也不得混用他人档案。
2. **大圈切字 + 去边角料 (`scripts/ppocr_extract.py`)**：
   - `run_ppocr_single_char` 内存 patch `CTCLabelDecode.get_word_info` 强制单字 `cn` 框（`text_det_unclip_ratio=1.35`）。
   - `extract_big_circle` 取完整 `rec_boxes` 高 + 宽裕左右边距后做 8-CC 连通域滤波，剔除上下行粘连与邻字谷底碎片，再用 `strip_upper_bleed` / `stretch_shadow` 清掉天头杂点与纸面灰影，确保最终图元 `min_gray <= 60` 且外圈 3px `>= 238`（无裁边黑边）。
3. **STOP GATE — 缺字预检、稀疏重抄与逐字审批台**：
   - 渲染任何报告或作业前，先跑 `PYMUPDF_PYTHON` / `/usr/bin/python3 scripts/check_layout.py missing-chars <内容文件> [--person <pid>]`。
   - 有缺字或粘连废字时：**绝不烧配额反复盲扫**；直接用 `ppocr_extract.py rewrite-grid "<缺字串>" /tmp/rewrite.png` 生成 `>=18 mm` 稀疏白纸方格让用户补写一遍，再用 `ppocr_extract.py contact-sheet` 派只读 `research` 子代理目视复核。
   - 笔画粗细、瑕疵字修补或逐字定稿统一启 `/mnt/hdd/handwriting_lab/tools/glyph_workbench.py --person <pid>`（笔/橡皮擦/句 preview/审核状态），定稿后必须执行：
     `cd /mnt/hdd/handwriting_lab && python3 reflect-local/check_glyph_bank.py && python3 zreflect/registry.py --run commit`。

## 2. 字形排版、防重复变体与模板排版检查

1. **数字多变体与笔画一致性**：`GlyphBank` 对数字 `0`–`9` 等多变体字元强制启用**连续防重选（`_pick_variant_idx`）**，避免同一表格/数字串内多个 `0` 长得完全一致；若扫描原稿笔迹偏淡或偏粗，通过 `stroke_gain`（默认 `1.0`）微调 alpha 伽马或工作台定稿。
2. **公式与狭义汉字增强 (`scripts/glyph_render.py`)**：
   - 原生支持 `\overline{...}`（含双重 `\overline{\overline{...}}`）、`\frac{a}{b}`、`\sqrt{...}`、`\dot{x}`、`_{sub}`、`^{sup}`、`\cdot`/`·`、`<=`/`≤`、`>=`/`≥`、`!=`/`≠`、`->`/`→`。
   - 对 `一`、`串`、`呈` 等窄体汉字在压缩进格宽内自动水平居中，消除行内虚假大空隙；多行块自动监测末行 `<=6` 单位并打印 `[WIDOW WARN]`。
3. **模板 `.docx` 底版与三端防断表**：
   - 从 `profiles/<pid>/reports/base_docx/` 导出无水印底版 PDF（`$LIBREOFFICE_BIN`）及 `200 DPI` `base_pages` + `base_geom.json`；保留嵌套 `<w:tbl>` 后的 `<w:p>`（防 LibreOffice 丢外框）。
   - 用 `check_layout.py check-docx` / `check-pdf` 拦截印刷题干硬断行与孤立短尾行；渲染手写正文与表注优先用 `find_text_y(page_geom, ...)` 与表格 `bbox[3]` 动态锚定，不写死易漂移的绝对 Y 坐标。

## 3. 手绘中性笔配图 (`scripts/hand_plot_primitives.py`)

- **禁用元素**：网格线（`ax.grid(False)`）、`plt.xkcd()`（白色描边会截断黑线）、X/Y 双 `'0'`、均匀标准圆点 `scatter()`、弯曲刻度轴与波浪虚线。
- **手绘规范**：`setup_single_zero_arrow_axes` 绘制直尺轴+单角 `'0'`+长短斜度随机手工刻度；垂直/水平直尺虚线用 `draw_hand_dashed_ruler` / `draw_hand_hline_dashed`；手工点墨迹用 `draw_hand_dots`（`clip_on=False` 保边轴圆点不被裁缺）；自由曲线用 `draw_hand_curve`（`Pchip` + 过点钉死微扰）；贴图前一律经 `paste_plot_trimmed` 裁去纯白边并转透明黑墨叠放。

## 4. 零度平板扫描与并发提速

- 默认使用 `apply_flat_scanner_pass`（**`0.0°` 零倾角平板扫描底噪**：`0.18 px` 轻微墨水晕染 + 正片叠底 + 暖白纸底 `[250.5, 250.0, 247.5]/255` + `sigma=1.15` 传感器颗粒），**禁止对实验表格或方格作业页施加歪斜旋转**。
- 多页合成使用 `batch_composite_scan_pages(..., workers=4)` 并发处理，再用 `$PYMUPDF_PYTHON` 调 `pack_scanned_pdfs` 压缩封装 A4 纯图 PDF。

## 5. 手写作业流水线 (`scripts/homework_render.py`)

面向日常课程手写作业（先经 `course-intake` 录题与 `double-sign` / `triple-sign` 验算闭环后再渲染）：

1. **纸张与内容 JSON**：构造标准作业 JSON（`paper` 支持 `lined` 横线作业纸 / `grid` 方格纸 / `blank` A4 空白纸；`items` 含 `q`、`paras` 与可选手绘配图 `plot`）。
2. **缺字拦截**：运行 `/usr/bin/python3 scripts/homework_render.py render <spec.json> <scan_dir> <out.pdf> --emit-rewrite /tmp/rewrite.png`；若有缺字立即停手并输出稀疏补采网格，零缺字则自动完成**题干不与首行拆页**的跨页测量与并发扫描渲染。
3. **打包与最终目视门禁（STOP GATE）**：
   - 用 `$PYMUPDF_PYTHON scripts/homework_render.py pack <scan_dir> <out.pdf>` 封装 A4 PDF。
   - **主线程禁止直接读图**；必须派只读 `research` 子代理逐张核验所有独立手绘图 PNG 与每一页 `scan_*.jpg`（核查连线/轴点完整性、单 `'0'`、数字不撞脸、下标与分式不重叠、无溢出、无末行 `<=6` 字寡行），全部 `PASS` 后方可交付。
