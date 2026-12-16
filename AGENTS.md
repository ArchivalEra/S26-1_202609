# AGENTS.md：常驻规则与路由

本仓为中文「学期课程学习仓库」：`课程总览/` 按课程分类保存学习资料，`站点/` 为自建静态阅读站。

## 真相源与路由

- **原则与机器判据**：住 [PRINCIPLES.md](./PRINCIPLES.md)（由 `zreflect/doc.py` 与 `reflect-local/principles.json` 渲染，每次提交真跑复验）。
- **活状态与计数**：住 [STATE.md](./STATE.md) 与 `FACTS.json`（只采集一次，引用写 `[[键名]]`）。
- **门禁、配置与自检**：`knobs.json`；总入口 `python3 zreflect/registry.py --run commit`（已关闭 `check_readme_sync.py` 与 `README.md` 自动改写）；新会话状态现算 `python3 zreflect/next.py`。
- **悬案与历史**：未决事项与外包建单住 `questions/*.md`（带 `**Status:**` 与可执行 `**Settling:**`），已定案不变式进 `invariants.json`；已定案踩坑背景住 [HISTORY.md](./HISTORY.md)（非扫描面）。
- **技能与外部工具**：入库/抓题/读图/作业运维用 `course-intake`，盲测验算用 `double-sign`，理论闭环复核用 `triple-sign`，实验报告三端防崩排版、过程 `.tsr` 存证与多人脱敏合集用 `report-release`，将实验报告或课程作业按实拍真迹转为手写扫描版 PDF 时显式调用仓内 `handwritten-scan-report`（单一真集位于 `/mnt/hdd/handwriting_lab/profiles/<person_id>/canonical/`）；CLI 工具见 `/mnt/hdd/agent-tools/README.md`（`chaoxing-diff`/`hw-diff`、`docfix`、`ocr`），学习通抓取协议见 `/mnt/hdd/study/工具/查学习通作业.md`。

## 钩子边界与无法钩子化的常驻红线

1. **钩子兜底与 `Einfacht-approver` 审批面**：排版、标题白名单、白名单、`Walkthrough` 覆盖、解答自足、反人类词、锚点与隐私脱敏均由 `.githooks/`、`reflect-local/`、`站点/plugins/` 机械拦停；**不做冗余主观约束，触发拦截直接按报错提示修复**。修改 `reflect-local/`、`knobs.json`、`PRINCIPLES.md` 或 `questions/*.md` 时，必须先过 `trust.py --sync` 的 `Einfacht-approver` 审批面；**每个钩子修改都必须带清晰的报错与修法提示**。
2. **固定课表先行（不知时段不读正文）**：周一 `08:00` 电路原理 / `09:50` 电气前沿 / `18:00` 电子技术；周二 `13:30` 电力大数据；周三 `09:50` 电路原理 / `18:00` 电子技术；周四上午 电机学 / `13:30` 工程数学。星期或时段对不上时，**不打开转写正文、不做解析**，直接列文件名给用户确认。
3. **主线程绝不看图 + 工具防误用**：主线程禁止用读图工具打开任何原图/题图/电路图；纯文字与公式用 `docfix` + `ocr` 抽字，**`ocr` 严禁用来识别电路图/波形图拓扑连线**，含电路/波形/教材拍摄件必须经 `prepare-photos.py` 转 JPG 副本派只读子代理。
4. **不猜补、外包 `GeneralElectric` 与单一边界**：缺条件/原图/板书/电路图一律不猜补，全部收敛到 GitHub Issue（三项：`是否缺件 / 是否双签 / 是否三签`）与 `questions/*.md`；电路模拟与出图通过 T3 跨线程外包给 `GeneralElectric`（`/mnt/hdd/t3code-projects/GeneralElectric`），页内只在 `## 完成边界` 留唯一 `[issue #N](...)` 指针。
5. **来源区分与单题 5 分钟监督**：教材原文、整理补充、学生草稿严格区分；正式作业题号与截止时间只认学习通。写作与 `double-sign` 子代理**一次只允许算一道题**，主线程**每 5 分钟**巡检一次，发现几题混做或越界读写立即 kill。涉及电路分析与参数验算的题目，统一使用 `ngspice -b` 网表仿真验算（见 `double-sign` 技能表）。
6. **原件归档边界与禁止入库目录**：`/mnt/hdd/study/` 根层散落文件当天按 `yyyymmdd_hhmmhhmm-原文.<ext>` 归进 `<课>/原始资料/`（不记文件哈希）；读图副本统一 JPG、归档原件无损 JXL、站点呈现 WebP；`.kimi-code/` 永不入库推送。
7. **本地 `act` 跑 CI，用户自己点推送**：提交前跑完 `zreflect` 门禁与本地 `act` 验证构建/测试，不擅自 `git push`。`act` 必须带 **`--action-offline-mode`**（容器无外网时防 `actions/checkout` 等 clone 超时失败），并建议带 **`--reuse`** 复用已装工具的容器（`deploy.yml` 在 `ACT` 下会自动复用匹配的 `站点/node_modules` 并走国内镜像）：
   `act push -W .github/workflows/deploy.yml -P ubuntu-latest=catthehacker/ubuntu:act-latest --container-architecture linux/amd64 --action-offline-mode --reuse`
