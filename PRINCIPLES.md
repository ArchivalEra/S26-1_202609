# PRINCIPLES · 本仓设计纪律

> **这不是状态文档。** 这里只写「为什么这样设计」——它不随提交变化。
> 想知道**此刻**是什么样：看 [STATE.md](STATE.md) 与 [FACTS.json](FACTS.json)。

<!-- AUTO:RULES -->
> 由 `reflect-local/render_docs.py` 调用 `zreflect/facts.py show --json` 生成；**勿手改**。

| id | principle | replay cmd |
|---|---|---|
| `course_status_single_source` | 课程开课/结课状态唯一产地为 README.md 的 COURSE-STATUS 块；课程页禁写 frontmatter status，课程总索引与各课首页禁手写已结课/已开课/未结课或独立结课/开课标记（仅改 README.md） | `python3 -c 'import os,re,sys;d='"'"'课程总览'"'"';ps=(re.compile('"'"'已结课'"'"'),re.compile('"'"'已开课'"'"'),re.compile('"'"'未结课'"'"'),re.compile(r'"'"'[（(，,；;]\s*结课\s*(?=[）)。；;，,\n])'"'"'),re.compile(r'"'"'[（(，,；;]\s*开课\s*(?=[）)。；;，,\n])'"'"'));fm=re.compile(r'"'"'(?m)^status:'"'"');bad=[p for r,_,fs in os.walk(d) for f in fs if f.endswith('"'"'.md'"'"') for p in [os.path.join(r,f)] for t in [open(p,encoding='"'"'utf-8'"'"').read()+'"'"'\n'"'"'] if fm.search(t) or (p.count(os.sep) in (1,2) and f=='"'"'index.md'"'"' and any(x.search(re.sub(r'"'"'\x60\x60\x60.*?\x60\x60\x60'"'"','"'"''"'"',t,flags=re.S)) for x in ps))];print('"'"'course_status_violations='"'"'+str(len(bad)),bad);sys.exit(1 if bad else 0)'` |
| `declared_not_globbed` | predicates are declarations, not filenames: the execution surface reads REFLECT_GATES in knobs.json via harness --gates | `python3 zreflect/harness.py --gates` |
| `exec_position_is_a_command` | every execution position (Settling / evidence) must hold a runnable command | `python3 zreflect/doc.py --rule exec_position_is_a_command` |
| `falsifiable` | claims must be falsifiable: every declared gate dispatches --selftest (executed by harness.py) | `python3 zreflect/doc.py --rule falsifiable` |
| `gate_and_module_disjoint` | no file is both a scheduled gate in `REFLECT_GATES` and a core platform module (nor declares both `GATE` and `MODULE`) | `python3 zreflect/doc.py --rule gate_and_module_disjoint` |
| `hard_needs_criterion` | a rule is hard only if it has a machine criterion; without one it does not enter the table at all | `python3 zreflect/doc.py --rule hard_needs_criterion` |
| `hook_not_a_gate` | `hook.py` is a hook adapter, never scheduled in `REFLECT_GATES` or declaring `GATE` | `python3 zreflect/doc.py --rule hook_not_a_gate` |
| `host_agnostic` | the suite's source recognizes no host's directory names or config formats | `python3 zreflect/doc.py --rule host_agnostic` |
| `last_updated_derived_only` | last_updated 为 git 推导字段，禁手改/删键：新文件不写或与今日一致，改正文时不改该行，缺键 OKF 课程页由钩子按实质提交日自动补入；手改或删键直接拦停提交（--worktree 可修复） | `python3 -c 'import subprocess,sys;r=subprocess.run([sys.executable,'"'"'.githooks/test-update-readme.py'"'"','"'"'ReadmeHookTest.test_last_updated_is_derived_not_handwritten'"'"'],capture_output=True,text=True);print('"'"'last_updated_derived_only=ok'"'"' if r.returncode==0 else (r.stdout+r.stderr));sys.exit(r.returncode)'` |
| `markdown_wellformed` | Markdown 结构与数学规范：标题不跳级、围栏与数学定界符闭合、数学模式中文用 \\text{} 包裹、折叠面板标题裸词、全站「依赖」裸标题及序号连续 | `python3 .githooks/check-markdown.py` |
| `module_boundaries` | declarative import boundary matrix: pure `knobs.py` (no `ast`), no non-gate importing a gate, and one-way `_LAYER_RANK` DAG | `python3 zreflect/doc.py --rule module_boundaries` |
| `no_direct_reflect_env` | production code outside `knobs.py`/`trust.py`/`trust_core.py` must not read `os.environ`/`os.getenv` directly | `python3 zreflect/doc.py --rule no_direct_reflect_env` |
| `only_measured` | numbers/behavior trust measurement only; every fact must carry valid structured replay steps | `python3 zreflect/doc.py --rule only_measured` |
| `selfcert_harness` | every platform module must have a --selftest entry | `python3 zreflect/harness.py --selftest-modules` |
| `whitelist_and_site_sync` | 精确白名单禁通配符、课程 status 仅「开课/结课」两档、资料与各级索引同进同出、侧栏标签等于 H1 且在宽度预算内、站点与构建清单一致 | `python3 -c 'import sys;sys.path.insert(0,'"'"'.githooks'"'"');import hook_lib;f=hook_lib.snapshot(worktree=True);hook_lib.validate(f);print('"'"'validated_files=%d'"'"' % len(f))'` |

15 principles.
<!-- /AUTO:RULES -->
