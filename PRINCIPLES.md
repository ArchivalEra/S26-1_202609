# PRINCIPLES · 本仓设计纪律

> **这不是状态文档。** 这里只写「为什么这样设计」——它不随提交变化。
> 想知道**此刻**是什么样：看 [STATE.md](STATE.md)。
>
<!-- AUTO:RULES -->
> This block is rendered by `zreflect/facts.py --render-doc` from the `RULES` table in `zreflect/doc.py` (plus optional `reflect-local/principles.json`); **do not hand-edit**.
> Every row's judging command is executed verbatim at every commit (`check_facts_replay`).

| id | principle | judging command |
|---|---|---|
| `comments_earn_their_place` | explanation volume must fit AST complexity under `mismatch`, or carry no docstrings under `strict` | `python3 zreflect/registry.py --enforce check_explain.py` |
| `core_sealed` | shared suite core modules, gates, hooks, and language packs match `zreflect/SEAL.json` | `python3 zreflect/trust.py --verify-seal` |
| `course_status_single_source` | 课程开课/结课状态唯一产地为 README.md 的 COURSE-STATUS 块；课程页禁写 frontmatter status，课程总索引与各课首页禁手写已结课/已开课/未结课或独立结课/开课标记（仅改 README.md） | `python3 -c "import os,re,sys;d='课程总览';ps=(re.compile('已结课'),re.compile('已开课'),re.compile('未结课'),re.compile(r'[（(，,；;]\s*结课\s*(?=[）)。；;，,\n])'),re.compile(r'[（(，,；;]\s*开课\s*(?=[）)。；;，,\n])'));fm=re.compile(r'(?m)^status:');bad=[p for r,_,fs in os.walk(d) for f in fs if f.endswith('.md') for p in [os.path.join(r,f)] for t in [open(p,encoding='utf-8').read()+'\n'] if fm.search(t) or (p.count(os.sep) in (1,2) and f=='index.md' and any(x.search(re.sub(r'\x60\x60\x60.*?\x60\x60\x60','',t,flags=re.S)) for x in ps))];print('course_status_violations='+str(len(bad)),bad);sys.exit(1 if bad else 0)"` |
| `dag_no_upward_imports` | non-check modules in `zreflect/` never import any `check_*` gate module | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.boundary_problems('dag_no_upward_imports');[print(x) for x in bad] or print('dag_no_upward_imports=ok');sys.exit(1 if bad else 0)"` |
| `declared_not_globbed` | predicates are declarations, not filenames: the execution surface reads registry --run <phase> | `python3 zreflect/registry.py --gates` |
| `exec_position_is_a_command` | every execution position (stamp cmd / pin cmd / Settling / evidence) must hold a runnable command | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.all_exec_position_problems();[print(p) for p in bad] or print('prose_positions=0');sys.exit(1 if bad else 0)"` |
| `falsifiable` | claims must be falsifiable: every declared gate carries a runnable --selftest | `python3 zreflect/registry.py --all-runnable` |
| `gate_and_module_disjoint` | each core file declares at most one of `GATE` or `MODULE`, never both | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.boundary_problems('gate_and_module_disjoint');[print(x) for x in bad] or print('gate_and_module_disjoint=ok');sys.exit(1 if bad else 0)"` |
| `hard_needs_criterion` | a rule is hard only if it has a machine criterion; without one it does not enter the table at all | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;p=doc._cmd_shape_problems();print('shape_problems=%d' % len(p));sys.exit(1 if p else 0)"` |
| `hook_not_a_gate` | `reflect-local/hook.py` is a hook adapter, never declaring `GATE = meta(...)` | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.boundary_problems('hook_not_a_gate');[print(x) for x in bad] or print('hook_not_a_gate=ok');sys.exit(1 if bad else 0)"` |
| `host_agnostic` | the suite's source recognizes no host's directory names or config formats | `python3 -c "import os,sys;w=['.'+chr(122)+chr(99)+chr(111)+chr(100)+chr(101)+'/','ZCODE_'+'PROJECT_DIR','hook'+'SpecificOutput'];bad=[(d,f) for d in ('zreflect','reflect-local') for r,_,fs in os.walk(d) for f in fs if f.endswith('.py') and any(k in open(os.path.join(r,f),encoding='utf-8',errors='replace').read() for k in w)];print('host_coupled=%d' % len(bad));sys.exit(1 if bad else 0)"` |
| `last_updated_derived_only` | last_updated 为 git 推导字段，禁手改/删键：新文件不写或与今日一致，改正文时不改该行，缺键 OKF 课程页由钩子按实质提交日自动补入；手改或删键直接拦停提交（--worktree 可修复） | `python3 -c "import subprocess,sys;r=subprocess.run([sys.executable,'.githooks/test-update-readme.py','ReadmeHookTest.test_last_updated_is_derived_not_handwritten'],capture_output=True,text=True);print('last_updated_derived_only=ok' if r.returncode==0 else (r.stdout+r.stderr));sys.exit(r.returncode)"` |
| `layer_dag_acyclic` | production import graph of suite core modules obeys one-way layering `knobs < i18n < gate < trust_core/impact < doc < trust/next < registry < facts` | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.boundary_problems('layer_dag_acyclic');[print(x) for x in bad] or print('layer_dag_acyclic=ok');sys.exit(1 if bad else 0)"` |
| `machine_rows` | machine rows are defined in one place (`i18n.ROWS`) for both producers and consumers | `python3 -c "import sys;sys.path.insert(0,'zreflect');import i18n;print('rows=%d' % len(i18n.ROWS));sys.exit(0 if i18n.ROWS else 1)"` |
| `markdown_wellformed` | Markdown 结构与数学规范：标题不跳级、围栏与数学定界符闭合、数学模式中文用 \\text{} 包裹、折叠面板标题裸词、全站「依赖」裸标题及序号连续 | `python3 .githooks/check-markdown.py` |
| `no_middle_layers` | suite callers invoke target functions directly without pass-through or single-use wrapper middle layers | `python3 zreflect/registry.py --enforce check_layers.py` |
| `no_retired_names` | retired names must not appear as current state; sha provenance and age are checkable | `python3 zreflect/registry.py --enforce check_stale.py` |
| `number_once` | each number is produced once and re-reconciled every commit: documents cite it as `[[key]]`, never hand-copy it | `python3 zreflect/registry.py --enforce check_facts.py` |
| `only_measured` | numbers/behavior trust measurement only; every fact must carry a re-run command | `python3 -c "import json,sys;sys.path.insert(0,'zreflect');import knobs;d=json.load(open(knobs.repo_path('REFLECT_FACTS'),encoding='utf-8'))['facts'];bad=[k for k,v in d.items() if not (isinstance(v,dict) and str(v.get('cmd','')).strip())];print('facts_without_cmd=%d' % len(bad));sys.exit(1 if bad else 0)"` |
| `open_questions_settle` | every unresolved open question must carry a runnable settler | `python3 zreflect/registry.py --enforce check_questions.py` |
| `pure_gate_platform` | `gate.py` only handles execution chains and rc contracts, never importing `ast`, `trust`, `doc`, or any `check_*` module | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.boundary_problems('pure_gate_platform');[print(x) for x in bad] or print('pure_gate_platform=ok');sys.exit(1 if bad else 0)"` |
| `pure_knobs_config` | `knobs.py` only declares and resolves knobs, never importing `ast` | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;bad=doc.boundary_problems('pure_knobs_config');[print(x) for x in bad] or print('pure_knobs_config=ok');sys.exit(1 if bad else 0)"` |
| `selfcert_harness` | every declared module must have a --selftest entry | `python3 -c "import sys;sys.path.insert(0,'zreflect');import registry;u=registry.selftest_modules()[1];print('missing_selftest=%d' % len(u));sys.exit(1 if u else 0)"` |
| `snapshot_hygiene` | a mutable global imported across modules is a value copy: read via the module attribute instead | `python3 zreflect/registry.py --enforce check_snapshots.py` |
| `style_is_not_a_rule` | style preferences do not enter the rule table | `python3 -c "import sys;sys.path.insert(0,'zreflect');import doc;style=('style','naming','comment','layout','format');bad=[r.id for r in doc.all_rules() if r.id in style];print('style_ids=%d' % len(bad));sys.exit(1 if bad else 0)"` |
| `three_readmes` | the README group is checked structurally and kept in the same push batch | `python3 zreflect/registry.py --enforce check_readme_sync.py` |
| `whitelist_and_site_sync` | 精确白名单禁通配符、课程 status 仅「开课/结课」两档、资料与各级索引同进同出、侧栏标签等于 H1 且在宽度预算内、站点与构建清单一致 | `python3 -c "import sys;sys.path.insert(0,'.githooks');import hook_lib;f=hook_lib.snapshot(worktree=True);hook_lib.validate(f);print('validated_files=%d' % len(f))"` |
| `zero_language` | zero language in the core: user-visible messages go through M(code); machine contracts are untranslatable by construction | `python3 zreflect/registry.py --enforce check_i18n.py` |

28 principles -- each with a judging command that **really runs**.
<!-- /AUTO:RULES -->
