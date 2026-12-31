# 学期课程学习仓库 · 活状态

> 本文件是**活状态文档**：只写「现在是什么」。**数字一律引用台账键**（写法 `[[键名]]`），不手抄。
> 下方机器块由 [render_docs.py](reflect-local/render_docs.py) 调用 `zreflect/facts.py show --json` 与 `zreflect/harness.py --gates --json` 渲染，勿手改。

<!-- AUTO:FACTS -->
> 由 `reflect-local/render_docs.py` 调用 `zreflect/facts.py show --json` 生成；**勿手改**。

| key | value | cite | replay cmd |
|---|---|---|---|
| `core_seal` | `cafe584b17c1a537...` | [[core_seal]] | `python3 zreflect/trust.py --verify-seal` |
| `courses` | **9** | [[courses]] | `python3 -c 'import os,sys;d='"'"'课程总览'"'"';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for e in os.listdir(d) if os.path.isdir(os.path.join(d,e))))'` |
| `figures` | **179** | [[figures]] | `python3 -c 'import os,sys;d='"'"'课程总览/电路原理/作业/figures'"'"';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for e in os.listdir(d) if not e.startswith('"'"'.'"'"')))'` |
| `glossary_entries` | **284** | [[glossary_entries]] | `python3 -c 'import glob;n=0 for p in glob.glob('"'"'符号总览/*.md'"'"'):  f=False  for ln in open(p,encoding='"'"'utf-8'"'"'):   if ln.startswith('"'"':::glossary-dict'"'"'): f=True; continue   if ln.startswith('"'"':::'"'"'): f=False; continue   if f and ln.startswith('"'"'sym-'"'"'): n+=1 print(n)'` |
| `history_state_claims` | **0** | [[history_state_claims]] | `python3 -c 'import re;pat=re.compile(r'"'"'\*\*(当前\|目前\|如今)\*\*\|^当前\|^目前'"'"');print(sum(1 for ln in open('"'"'HISTORY.md'"'"',encoding='"'"'utf-8'"'"') if pat.search(ln)))'` |
| `homework` | **77** | [[homework]] | `python3 -c 'import os,sys;d='"'"'课程总览'"'"';k='"'"'作业'"'"';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for r,_,fs in os.walk(d) if os.path.basename(r)==k for f in fs if f.endswith('"'"'.md'"'"') and f!='"'"'index.md'"'"'))'` |
| `hooktests` | **26** | [[hooktests]] | `python3 -c 'import os,re,subprocess,sys;p='"'"'.githooks/test-update-readme.py'"'"';sys.exit(1) if not os.path.isfile(p) else None;r=subprocess.run([sys.executable,p],capture_output=True,text=True,encoding='"'"'utf-8'"'"',errors='"'"'replace'"'"');m=re.search(r'"'"'Ran (\d+) tests'"'"',r.stdout+r.stderr);sys.exit(1) if (r.returncode!=0 or not m) else print(m.group(1))'` |
| `lab_tests` | **0** | [[lab_tests]] | `python3 -c 'print(0)'` |
| `md_files` | **333** | [[md_files]] | `python3 -c 'import os,subprocess,sys;sys.exit(1) if not os.path.isdir('"'"'.git'"'"') else None;r=subprocess.run(['"'"'git'"'"','"'"'ls-files'"'"','"'"'*.md'"'"'],capture_output=True,text=True,encoding='"'"'utf-8'"'"',check=True);print(sum(1 for ln in r.stdout.splitlines() if ln.strip()))'` |
| `notes` | **110** | [[notes]] | `python3 -c 'import os,sys;d='"'"'课程总览'"'"';k='"'"'课堂笔记'"'"';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for r,_,fs in os.walk(d) if os.path.basename(r)==k for f in fs if f.endswith('"'"'.md'"'"') and f!='"'"'index.md'"'"'))'` |
| `plugin_tests` | **938** | [[plugin_tests]] | `python3 -c 'import os,re,subprocess,sys;d='"'"'站点'"'"';sys.exit(1) if not os.path.isdir(os.path.join(d,'"'"'plugins'"'"')) else None;r=subprocess.run(['"'"'node'"'"','"'"'--test'"'"','"'"'plugins/'"'"'],cwd=d,capture_output=True,text=True,encoding='"'"'utf-8'"'"',errors='"'"'replace'"'"');vals={};[vals.__setitem__(ps[1],int(ps[2])) for ln in (r.stdout+r.stderr).splitlines() for ps in [ln.split()] if len(ps)==3 and ps[2].isdigit() and ps[1] in ('"'"'tests'"'"','"'"'fail'"'"','"'"'cancelled'"'"')];sys.exit('"'"'plugin_tests: missing summary'"'"') if '"'"'tests'"'"' not in vals else None;f=vals.get('"'"'fail'"'"',0)+vals.get('"'"'cancelled'"'"',0);print(vals['"'"'tests'"'"']);sys.exit(f'"'"'plugin_tests: fail={vals.get("fail",0)} cancelled={vals.get("cancelled",0)}'"'"') if f else None'` |
| `problems` | **278** | [[problems]] | `python3 -c 'import re,glob;print(sum(len(re.findall(r'"'"'[0-9]+'"'"',s)) for f in glob.glob('"'"'课程总览/电路原理/作业/习题册第*.md'"'"') for ln in open(f,encoding='"'"'utf-8'"'"') if ln.startswith('"'"'### '"'"') for s in re.findall(r'"'"'(?:选\|填\|计\|判\|画图)\s*([0-9][0-9、,\s]*)'"'"', re.sub(r'"'"'（[^）]*）'"'"','"'"''"'"',ln[4:]))))'` |
| `sitepages` | **302** | [[sitepages]] | `python3 -c 'import os,re,sys;p='"'"'站点/页面清单.mjs'"'"';sys.exit(1) if not os.path.isfile(p) else None;txt=open(p,encoding='"'"'utf-8'"'"').read();m=re.search(r'"'"'^export const TARGET_FILES = \[(.*?)^\];'"'"',txt,re.S\|re.M);print(sum(1 for ln in (m.group(1) if m else '"'"''"'"').splitlines() if ln.startswith("  '"'"'")))'` |
| `symbol_packs` | **6** | [[symbol_packs]] | `python3 -c 'import re;pat=re.compile(r"^  '"'"'[^'"'"']+'"'"': '"'"'[^'"'"']+.md'"'"',$");print(sum(1 for ln in open('"'"'站点/符号环境.mjs'"'"',encoding='"'"'utf-8'"'"') if pat.match(ln.rstrip('"'"'\n'"'"'))))'` |
| `symbols_bubbled` | **43446** | [[symbols_bubbled]] | `python3 -c 'import json;print(json.load(open('"'"'站点/dist/symbol-coverage.json'"'"'))['"'"'symbols_bubbled'"'"'])'` |
| `symbols_uncovered` | **0** | [[symbols_uncovered]] | `python3 -c 'import json;print(json.load(open('"'"'站点/dist/symbol-coverage.json'"'"'))['"'"'symbols_uncovered'"'"'])'` |
| `textbook` | **27** | [[textbook]] | `python3 -c 'import os,sys;d='"'"'课程总览'"'"';k='"'"'教材解析'"'"';sys.exit(1) if not os.path.isdir(d) else print(sum(1 for r,_,fs in os.walk(d) if k in os.path.relpath(r,d).split(os.sep) for f in fs if f.endswith('"'"'.md'"'"') and f!='"'"'index.md'"'"'))'` |

17 facts.
<!-- /AUTO:FACTS -->

<!-- AUTO:GATES -->
> 由 `reflect-local/render_docs.py` 调用 `zreflect/harness.py --gates --json` 生成；**勿手改**。

| # | gate | mode | args |
|---|---|---|---|
| 1 | `zreflect/check_facts.py` | 并行 (`continue`) | -- |
| 2 | `zreflect/check_history.py` | 并行 (`continue`) | -- |
| 3 | `zreflect/check_i18n.py` | 并行 (`continue`) | -- |
| 4 | `zreflect/check_snapshots.py` | 并行 (`continue`) | -- |
| 5 | `zreflect/check_stale.py` | 并行 (`continue`) | -- |
| 6 | `reflect-local/check_doc_paths.py` | 并行 (`continue`) | -- |
| 7 | `reflect-local/check_exam_prep.py` | 并行 (`continue`) | -- |
| 8 | `reflect-local/check_headings.py` | 并行 (`continue`) | -- |
| 9 | `reflect-local/check_license.py` | 并行 (`continue`) | -- |
| 10 | `reflect-local/check_markdown.py` | 并行 (`continue`) | -- |
| 11 | `reflect-local/check_math_commands.py` | 并行 (`continue`) | -- |
| 12 | `reflect-local/check_page_identity.py` | 并行 (`continue`) | -- |
| 13 | `reflect-local/check_repo_rules.py` | 并行 (`continue`) | -- |
| 14 | `reflect-local/check_study.py` | 并行 (`continue`) | -- |
| 15 | `reflect-local/check_tools_untracked.py` | 并行 (`continue`) | -- |
| 16 | `reflect-local/check_transcript_privacy.py` | 并行 (`continue`) | -- |
| 17 | `reflect-local/check_walkthrough.py` | 并行 (`continue`) | -- |
| 18 | `zreflect/check_facts_replay.py` | 屏障 | -- |
| 19 | `zreflect/check_questions.py` | 屏障 | -- |

19 gates.
<!-- /AUTO:GATES -->
