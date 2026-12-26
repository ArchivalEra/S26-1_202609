# 学期课程学习仓库 · 活状态

> 本文件是**活状态文档**：只写「现在是什么」。**数字一律引用台账键**（写法 `[[键名]]`），
> 不手抄——手抄的数字从写下的那一刻起就开始腐烂。文件末尾的机器块由
> `zreflect/facts.py --render-doc` 渲染，不要手改。

<!-- AUTO:FACTS -->
> This block is rendered by `zreflect/facts.py --render-doc` from `FACTS.json`; **do not edit by hand** (pre-commit recomputes and `git add`s it).
> 'Measured numbers' in the prose are produced only here: to cite one, write `[[key]]`; never copy the number by hand.

| key | value | measured at | replay cmd |
|---|---|---|---|
| `core_seal` | `117cac104b1d8de4...` | 2026-12-26T21:51:08+0800 | `python3 zreflect/trust.py --verify-seal` |
| `courses` | **9** | 2026-12-26T21:50:38+0800 | `python3 -c "import os,sys;d='课程总览';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for e in os.listdir(d) if os.path.isdir(os.path.join(d,e))))"` |
| `figures` | **174** | 2026-12-26T21:50:38+0800 | `python3 -c "import os,sys;d='课程总览/电路原理/作业/figures';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for e in os.listdir(d) if not e.startswith('.')))"` |
| `glossary_entries` | **284** | 2026-12-26T21:50:38+0800 | `python3 -c "import glob;n=0 for p in glob.glob('符号总览/*.md'):  f=False  for ln in open(p,encoding='utf-8'):   if ln.startswith(':::glossary-dict'): f=True; continue   if ln.startswith(':::'): f=False; continue   if f and ln.startswith('sym-'): n+=1 print(n)"` |
| `history_state_claims` | **0** | 2026-12-26T21:51:08+0800 | `python3 -c 'import re;pat=re.compile(r'"'"'\*\*(当前\|目前\|如今)\*\*\|^当前\|^目前'"'"');print(sum(1 for ln in open('"'"'HISTORY.md'"'"',encoding='"'"'utf-8'"'"') if pat.search(ln)))'` |
| `homework` | **74** | 2026-12-26T21:50:38+0800 | `python3 -c "import os,sys;d='课程总览';k='作业';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for r,_,fs in os.walk(d) if os.path.basename(r)==k for f in fs if f.endswith('.md') and f!='index.md'))"` |
| `hooktests` | **26** | 2026-12-26T21:50:49+0800 | `python3 -c 'import os,re,subprocess,sys;p='"'"'.githooks/test-update-readme.py'"'"';sys.exit(1) if not os.path.isfile(p) else None;r=subprocess.run([sys.executable,p],capture_output=True,text=True,encoding='"'"'utf-8'"'"',errors='"'"'replace'"'"');m=re.search(r'"'"'Ran (\d+) tests'"'"',r.stdout+r.stderr);sys.exit(1) if (r.returncode!=0 or not m) else print(m.group(1))'` |
| `lab_tests` | **0** | 2026-12-26T21:50:38+0800 | `python3 -c 'print(0)'` |
| `md_files` | **327** | 2026-12-26T21:50:38+0800 | `python3 -c "import os,subprocess,sys;sys.exit(1) if not os.path.isdir('.git') else None;r=subprocess.run(['git','ls-files','*.md'],capture_output=True,text=True,encoding='utf-8',check=True);print(sum(1 for ln in r.stdout.splitlines() if ln.strip()))"` |
| `notes` | **107** | 2026-12-26T21:50:38+0800 | `python3 -c "import os,sys;d='课程总览';k='课堂笔记';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for r,_,fs in os.walk(d) if os.path.basename(r)==k for f in fs if f.endswith('.md') and f!='index.md'))"` |
| `plugin_tests` | **912** | 2026-12-26T21:51:08+0800 | `python3 -c 'import os,re,subprocess,sys;d='"'"'站点'"'"';sys.exit(1) if not os.path.isdir(os.path.join(d,'"'"'plugins'"'"')) else None;r=subprocess.run(['"'"'node'"'"','"'"'--test'"'"','"'"'plugins/'"'"'],cwd=d,capture_output=True,text=True,encoding='"'"'utf-8'"'"',errors='"'"'replace'"'"');vals={};[vals.__setitem__(ps[1],int(ps[2])) for ln in (r.stdout+r.stderr).splitlines() for ps in [ln.split()] if len(ps)==3 and ps[2].isdigit() and ps[1] in ('"'"'tests'"'"','"'"'fail'"'"','"'"'cancelled'"'"')];sys.exit('"'"'plugin_tests: missing summary'"'"') if '"'"'tests'"'"' not in vals else None;f=vals.get('"'"'fail'"'"',0)+vals.get('"'"'cancelled'"'"',0);print(vals['"'"'tests'"'"']);sys.exit(f'"'"'plugin_tests: fail={vals.get("fail",0)} cancelled={vals.get("cancelled",0)}'"'"') if f else None'` |
| `problems` | **278** | 2026-12-26T21:50:38+0800 | `python3 -c 'import re,glob;print(sum(len(re.findall(r'"'"'[0-9]+'"'"',s)) for f in glob.glob('"'"'课程总览/电路原理/作业/习题册第*.md'"'"') for ln in open(f,encoding='"'"'utf-8'"'"') if ln.startswith('"'"'### '"'"') for s in re.findall(r'"'"'(?:选\|填\|计\|判\|画图)\s*([0-9][0-9、,\s]*)'"'"', re.sub(r'"'"'（[^）]*）'"'"','"'"''"'"',ln[4:]))))'` |
| `sitepages` | **296** | 2026-12-26T21:50:38+0800 | `python3 -c 'import os,re,sys;p='"'"'站点/页面清单.mjs'"'"';sys.exit(1) if not os.path.isfile(p) else None;txt=open(p,encoding='"'"'utf-8'"'"').read();m=re.search(r'"'"'^export const TARGET_FILES = \[(.*?)^\];'"'"',txt,re.S\|re.M);print(sum(1 for ln in (m.group(1) if m else '"'"''"'"').splitlines() if ln.startswith("  '"'"'")))'` |
| `symbol_packs` | **6** | 2026-12-26T21:50:38+0800 | `python3 -c 'import re;pat=re.compile(r"^  '"'"'[^'"'"']+'"'"': '"'"'[^'"'"']+.md'"'"',$");print(sum(1 for ln in open('"'"'站点/符号环境.mjs'"'"',encoding='"'"'utf-8'"'"') if pat.match(ln.rstrip('"'"'\n'"'"'))))'` |
| `symbols_bubbled` | **41927** | 2026-12-26T21:51:08+0800 | `python3 -c "import json;print(json.load(open('站点/dist/symbol-coverage.json'))['symbols_bubbled'])"` |
| `symbols_uncovered` | **0** | 2026-12-26T21:51:08+0800 | `python3 -c "import json;print(json.load(open('站点/dist/symbol-coverage.json'))['symbols_uncovered'])"` |
| `textbook` | **27** | 2026-12-26T21:50:38+0800 | `python3 -c "import os,sys;d='课程总览';k='教材解析';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for r,_,fs in os.walk(d) if k in os.path.relpath(r,d).split(os.sep) for f in fs if f.endswith('.md') and f!='index.md'))"` |

17 facts.
<!-- /AUTO:FACTS -->

<!-- AUTO:GATES -->
> This block is rendered by `zreflect/facts.py --render-doc` from the discovered roster; **do not hand-edit**.
> The execution plane (hooks / CI) reads `registry --run <phase>` -- the phase is a declared field (`runs_at`), not a file name.

| Gate | Phase | What it guards | Knobs consumed | Why it may be off |
|---|---|---|---|---|
| `check_doc_paths.py`（活文档路径闸门） | commit | 活状态文档里写的仓库内路径必须真实存在（消灭跑不通的判据） | `REFLECT_DOCS`, `REFLECT_READMES` | -- |
| `check_exam_prep.py`（备考页闸门） | commit | Walkthrough 考点覆盖（剥反引号、真缺阻断）与弱保真数字出处校验 | -- | -- |
| `check_headings.py`（页面标题白名单闸门） | commit | 受管课堂笔记/作业只允许白名单标题，「完成边界」居末且禁止条件备注/来源与边界等已废标题 | -- | -- |
| `check_license.py`（license_l2） | commit | Static-Contract l2.1 许可合同（L1-L8 + ORT 策略 + package.json 闭环 + rolling） | -- | -- |
| `check_markdown.py`（Markdown 结构闸门） | commit | 检查暂存 Markdown 的渲染错误与结构问题（标题跳级、表格列数、围栏/数学定界、数学内中文等） | -- | -- |
| `check_math_commands.py`（公式命令闸门） | commit | 校验暂存 Markdown 公式命令与语法（复用 站点/math/parser.mjs，未知命令直接阻断） | -- | -- |
| `check_page_identity.py`（页面五合一闸门） | commit | 校验 <title>、面包屑、侧栏、H1 与网址末段同源对齐（禁止回退成 index | 或被 frontmatter.name 盖过） | -- | -- |
| `check_repo_rules.py`（仓规与索引闸门） | commit | 白名单、课程状态、链接/锚点、索引同步、构建清单、侧栏覆盖/标题与内容卫生 | -- | -- |
| `check_study.py`（工作区闸门） | commit | study/ 不许进 git；根层不许散落转写与照片（归位才能被检索与索引看见） | -- | -- |
| `check_tools_untracked.py`（tools_untracked） | commit | local tools directory must remain untracked by git and absent from .gitignore whitelists | -- | -- |
| `check_transcript_privacy.py`（课堂转写隐私闸门） | commit | 转写原件不许新增入库（棘轮：既有欠债记基线，只许缩小） | -- | -- |
| `check_walkthrough.py`（Walkthrough 覆盖闸门） | commit | 已建 Walkthrough.md 的课程，受管课堂笔记与作业必须在 Walkthrough.md 中有对应入口 | -- | -- |
| `check_facts.py`（Facts gate） | commit | block agreement / bare numbers / bad citations | `REFLECT_DOC`, `REFLECT_DOCS`, `REFLECT_FACTS`, `REFLECT_NAKED_MIN`, `REFLECT_QUESTIONS` | -- |
| `check_facts_replay.py`（Replay gate） | commit | ledger fact and principle steps re-run verbatim (bare-value contract: stdout must equal the value) | `REFLECT_FACTS`, `REFLECT_QUESTIONS`, `REFLECT_REPLAY`, `REFLECT_REPLAY_TIMEOUT` | closes only when REFLECT_REPLAY=off is explicitly set |
| `check_i18n.py`（language coverage gate） | commit | zero-language core output via M(code) and optional language pack sync/coverage | `REFLECT_I18N_ROOT`, `REFLECT_I18N`, `REFLECT_LANGS` | -- |
| `check_questions.py`（Question ledger gate） | commit | an unresolved question must carry a runnable settler | `REFLECT_QUESTIONS` | -- |
| `check_readme_sync.py`（Trilingual README gate） | commit | language versions are three copies of one assertion: structural cross-links + same-batch on every push | `REFLECT_READMES` | a repo that sets REFLECT_READMES to an empty list states it has no README group; unset is different and uses the registry default |
| `check_secrets.py`（Secrets gate） | commit | plain-text credential detection with explicit paths and justified exact exemptions | `REFLECT_SECRETS` | a repo that declares no credential-scanning spec keeps this gate off; a spec named explicitly but absent is a configuration error, never a disable |
| `check_snapshots.py`（module-level snapshot gate） | commit | a mutable global imported across modules is a value copy (stale snapshot): switch to importing the module and reading the attribute | `REFLECT_SNAPSHOT_ROOT` | -- |
| `check_stale.py`（Stale-assertion gate） | commit | sha provenance / retired names / age check | `REFLECT_DOCS`, `REFLECT_FACTS`, `REFLECT_HISTORY_SECS`, `REFLECT_RETIRED`, `REFLECT_STALE_DAYS` | -- |
| `check_history.py`（History document） | start-of-work | the one carrier where prose is allowed: must exist and stay off every scan surface | `REFLECT_HISTORY`, `REFLECT_DOCS`, `REFLECT_READMES`, `REFLECT_QUESTIONS`, `REFLECT_FACTS` | a repo that keeps no history document states so by pointing REFLECT_HISTORY at nothing; the exemption then has no subject |
| `doctor.py`（start-of-work doctor） | start-of-work | process / port liveness (probes things that can die => runs_at=start-of-work, not in pre-commit) | `REFLECT_DOCTOR`, `REFLECT_DOCTOR_TIMEOUT` | this repo has no doctor.json spec: no process/port liveness is checked => state it is off |

22 gates; 5 may be disabled.
<!-- /AUTO:GATES -->
