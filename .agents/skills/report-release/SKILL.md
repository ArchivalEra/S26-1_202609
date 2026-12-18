---
name: report-release
description: >-
  Invoke when typesetting, auditing, watermarking, timestamping (RFC 3161), or
  packaging final course lab/project `.docx` reports for teacher grading,
  class-group sharing, or teammate co-submission—covering Word/WPS/LibreOffice
  pagination hardening, neutral data wording, process-level `.tsr` provenance,
  and teammate-sanitized exports.
---

# 实验报告定稿排版、过程存证与多版本发布（Failure Delta 版）

本 skill 固化课程实验报告从「仿真/实测成稿」到「自留版权 + 发群对比 + 多人脱敏上交」的硬约束；仓库内常规作业解析、拍照录题与门禁仍归 `course-intake`、`double-sign` 与 `triple-sign`。

## 1. 正文口径与配图洁净度

- **禁带工程元叙事与越界块**：正文、表格、SVG/PNG 配图内严禁出现 `ngspice`、`实仿`、`PPT 勘误`、`挂箱实拍`、未采用设备口径（如 `40 W`）及指导书外的「预习思考题」；只保留模板实际要求的必需图元并顺排图号。
- **双轨配图与防过度删减铁律（`.docx` 机画 vs 手写 PDF 手绘）**：
  - **电子版 `.docx`**（自留版权版 + 同学多版）统一嵌入**向量校准机画 PNG**（须通过 T3 `t3_thread_launch` 在 `/mnt/hdd/t3code-projects/GeneralElectric` 项目中新建顶层线程外包出图，严禁用本仓 `delegate_task`/子代理代画；SVG 经 `rsvg-convert -b white` 转白底 PNG，含原理图、曲线图与模板要求的**表格单元格内嵌波形**，如实验四 `表 4-2`/`4-4`、实验五 `表 5-1`/`5-2`）；**严禁将手绘 `*_hand.png` 放进电子 `.docx`**。
  - 执行精简或对抗审校时，**严禁删去原模板自带或要求的表格列、两层表头或单元格内嵌波形/插图**。
  - 若后续还要转手写扫描版 `.pdf`，`base_docx` 中手写区仅留必要空行与印刷原理图，手绘波形/曲线只在 `handwritten-scan-report` 阶段用中性笔绘图引擎合成。
- **中性实验记录口径**：对未实测而依据电路参数填入的数据，**既禁止标注「理论换算 / 换算偏差」自曝，也禁止虚称「实测 / 测录 / 测得」**；表格单元格只留纯数值与单位/标号，过程与结论统一采用中性「记录 / 得到 / 满足」表述。

## 2. Word / WPS / LibreOffice 三端防崩坏排版

- **行内符号与独立公式分离**：正文中带下标物理量一律用 Word 原生斜体 + `<w:vertAlign>`，**禁止将长 `<m:oMath>` 与中文混排在同一行表格内**（WPS/Word 折行易字符叠撞）；多级分式/根号/顶点头点使用独立行 `<m:oMathPara>`，并在 `word/settings.xml` 补全 `<m:mathPr>`（严禁加 `<w:documentProtection>`，保持教师批阅可编辑）。
- **顶层 `<w:cantSplit/>` 原子子行防断表**：Word/WPS 在外层行可拆时会强行打断嵌套表内的 `<w:keepNext/>`。凡含多张子表/插图的 `实验数据记录` 外层 `<w:tr>`，**必须拆成多个各自带 `<w:cantSplit/>` 的顶层 `<w:tr>`**（隐藏相邻水平内框线保持外观一体），每行只放一个「标题 + 子表（+ 表注）」或「图 + 图注」；**禁止**用 `before="1500"` 等写死大间距凑分页。
- **浮动表、封面与空白尾页**：清除模板遗留 `<w:tblpPr>` / `<w:tblOverlap>`（防表注被挤进窄列）；封面用居中无边框 `7×2` 固定列宽表保证左侧严对齐与等长下划线；`成绩` 行内部加 `<w:keepNext/>`；将 `</w:tbl>` 后末尾 `<w:p>` 压为 `1 pt`（`sz=2`、`line=20 exact`）消除空白尾页。
- **视觉验收**：用官网最新 LibreOffice（如 `/opt/libreoffice26.8/program/soffice`）导 PDF 转 PNG，派只读子代理核验无断表、无图注分离、无公式叠字与无空白页。

## 3. 多版本隔离与防覆盖铁律

凡需同时「发群对比 / 留存版权 / 分人上交」，必须按目录隔离，**严禁原地覆盖先前的成品或 `.tsr`**：

1. **历史发群版（如 `版本归档/v1_发群版/`）**：保留初次发群原件的精确字节流（仅去下载重名 `(1)` 后缀，不改一比特）及对应 `.sha256` + 双家 `.tsr` + `verify_v1.sh`。
2. **自留定稿版权版（`实验报告/` + `制作过程归档/` + `时间戳凭据/`）**：
   - **不可见可编辑存证**：写入 `docProps/core.xml`、`docProps/custom.xml`、`customXml/item2.xml`、`word/settings.xml`（`<w:docVars>`）、PNG `iTXt`/XMP、JPEG `COM`、图表 PNG B 通道像素 LSB 盲水印及确定性 `w:rsidR`/`w14:paraId` 指纹链（重存仍存活、页面零可见水印）。
   - **持久化与分产物过程记录**：先将 `/tmp/` 内重绘/排版/打标脚本、仿真 `.dat` 与渲染 PNG 迁入 `制作过程归档/`；按单个产物建 `01_...`～`04_.../` 子目录，逐一生成 **`制作过程记录.md`**、`process.sha256`（串联原始拍照/模板/参考图/网表/SVG/脚本/成品）及 DigiCert + FreeTSA 双家 `.tsr`，再汇入 `总清单/PROCESS_SHA256SUMS.txt` 与四层 `verify.sh`。
   - **TSA 并发提速与总清单防覆盖**：多产物多图层 `.tsr` 签章统一走线程池并发（如 `ThreadPoolExecutor(max_workers=6)`）并加瞬时拒签退避重试（防 FreeTSA 偶发 `Error during serial number generation.`）；分批打包脚本（如只跑单实验的 `package_lab1.py`）**严禁覆写覆盖全集 `总清单/SHA256SUMS.txt` 与 `verify.sh`**，须合并保留已有实验条目。
   - **禁止循环哈希**：外层索引 `README.md` 若展示 `PROCESS_SHA256SUMS` 的 `.tsr` 序列号，不得把该 `README.md` 列入 `PROCESS_SHA256SUMS.txt`（分实验 `制作过程记录.md` 应写入该实验 `process.sha256` 的 `.tsr` 信息后，再由外层 `PROCESS_SHA256SUMS.txt` 统一哈希封存）。
3. **多人合作脱敏上交版（如 `四人上交版/`）**：
   - 按各人真实学号重命名文件，替换封面学号/姓名与第 2 页同组人排序；
   - **必须彻底清零原作者跨人存证**：恢复模板干净的 `docProps/app.xml`（清除 `<Company>`）与 `docProps/custom.xml`，`core.xml` 改填本人姓名并去除 `dc:rights`/摘要，删除 `customXml/item2.xml` 及其清单/关系项，删除 `<w:docVars>` 并按各人学号重排 `w:rsidR`/`w14:paraId`，替换回未加 `iTXt`/XMP/LSB/`COM` 的纯净图元，逐份字节/像素断言通过后，单独签发分人及总集 `.sha256` + `.tsr` 与 `verify_4.sh`。
   - **分组独立仿真与防串组硬断言**：若团队后半程分 A/B 组（如 A 组用自留数据、B 组两人互写），B 组必须使用独立 `ngspice` 网表与独立电子版 SVG/PNG 图元并配独立文案，逐份执行跨组姓名/学号零出现断言（`word/document.xml` 与 LibreOffice 导出 PDF 文本双检），并核验页数与模板定稿版严格一致。

## 4. 学习工作区收尾

每次整理 `/mnt/hdd/study/` 后，必须确认根层无散落文件，同步更新 `/mnt/hdd/study/README.md`，并执行 `python3 reflect-local/check_study.py` 通过工作区闸门。
