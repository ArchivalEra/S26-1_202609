# AGENTS.md：常驻规则与路由

本仓为中文「学期课程学习仓库」：`课程总览/` 按课程分类保存学习资料，`站点/` 为自建静态阅读站。

## 真相源与路由

- **文档与状态**：原则与判据住 [PRINCIPLES.md](./PRINCIPLES.md)、[reflect-local/principles.json](./reflect-local/principles.json) 与 `zreflect/doc.py`；活状态与计数住 [STATE.md](./STATE.md) 与 [FACTS.json](./FACTS.json)（引用写 `[[键名]]`，查看跑 `python3 zreflect/facts.py show [--json]`）；闸门列表跑 `python3 zreflect/harness.py --gates [--json]`；人类可读表由 `python3 reflect-local/render_docs.py` 消费上述 JSON 接口渲染；悬案与已定案不变式住 `questions/*.md`；踩坑历史住 [HISTORY.md](./HISTORY.md)；新会话现算状态跑 `python3 zreflect/next.py`。
- **查最后一次整理的录音时间**：用户问「最后一次整理的录音时间」时，只执行这一条指令：
  `python3 /mnt/hdd/study/工具/录音检索.py --latest`
- **外部仓与工具**：学习通扫缺/抓题/下载走 `/mnt/hdd/t3code-projects/Chaoxing-Full-Control`（`chaoxing_mcp` / `chaoxing-fc` / `chaoxing-diff`，守则见其 `skills/chaoxing-full-control/SKILL.md`）；电路模拟与出图外包 `/mnt/hdd/t3code-projects/GeneralElectric`；手写字迹真集在 `/mnt/hdd/handwriting_lab/profiles/<person_id>/canonical/`；图片归档用 `/mnt/hdd/study/工具/归档-jxl.py`；`docfix`/`ocr` 见 `/mnt/hdd/agent-tools/README.md`。

## 无法钩子化的常驻红线

1. **钩子兜底与审批面**：排版、白名单、`Walkthrough`、自足、隐私与门禁均由 `git commit` 钩子自动拦停，触发后直接按报错提示修复；若修改 `reflect-local/`、`knobs.json`、`PRINCIPLES.md`、`questions/*.md`，按 `einfacht` skill 走审批与封缄（`file.edit` 覆盖含 `zreflect/SEAL.json` 在内的全部锚定文件，仅 `key.rotate` 为 owner 专属；无升级子系统，更新 `zreflect/` 走 `trust.py --verify-attest` + 直接覆盖），且钩子改动须带报错与修法提示。
2. **固定课表先行**：周一 `08:00` 电路原理 / `09:50` 电气前沿 / `18:00` 电子技术；周二 `13:30` 电力大数据；周三 `09:50` 电路原理 / `18:00` 电子技术；周四上午 电机学 / `13:30` 工程数学。星期或时段对不上时，**不打开转写正文、不做解析**，直接列文件名给用户确认。
3. **主线程绝不看图与 OCR-first 分流**：主线程禁止用读图工具打开任何原图/题图/电路图；**所有新照片与截图默认先走 `docfix --mode doc` → `ocr`**（单指令自动启停与周期续期回收显存，横倒/乱码时用 `ocr --rotate` 补跑）；**仅当 OCR 文本引用图件（电路/波形/几何/坐标图）或公式明显残缺/乱码时，才对该单张走 `prepare-photos.py` + 只读读图子代理**；`ocr` 严禁识别电路/波形拓扑连线。
4. **不猜补、跨项目外包 `GeneralElectric` 与单一边界**：缺条件/原图/板书/电路图一律不猜补，收敛到 GitHub Issue（`是否缺件 / 是否双签 / 是否三签`）与 `questions/*.md`；电路模拟与出图外包给 `GeneralElectric`（`/mnt/hdd/t3code-projects/GeneralElectric`）时，**必须用 T3 `t3_project_list` + `t3_thread_launch` 在 `GeneralElectric` 项目下创建顶层线程发要求**（严禁用 `delegate_task` 或本仓子代理代画）；页内只在 `## 完成边界` 留唯一 `[issue #N](...)` 指针。
5. **来源区分与归档格式**：教材原文、整理补充、学生草稿严格区分；正式作业题号与截止时间只认学习通。课堂转写按 `yyyymmdd_hhmmhhmm-原文.<ext>` 归进 `/mnt/hdd/study/<课>/原始资料/`；**图片原件必走 `python3 /mnt/hdd/study/工具/归档-jxl.py <课名> <文件...>`（禁手跑 `cjxl`，确认逐像素可逆后再清原件与重复副本），读图用 JPG，站点用 WebP；禁止未经要求写入 `/mnt/hdd/study/_其他资料/`**。
6. **本地 `act` 与推送边界**：不擅自 `git push`；本地 `act` 必须带 `--action-offline-mode`（建议加 `--reuse`）：
   `act push -W .github/workflows/deploy.yml -P ubuntu-latest=catthehacker/ubuntu:act-latest --container-architecture linux/amd64 --action-offline-mode --reuse`
