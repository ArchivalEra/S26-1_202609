#!/usr/bin/env python3
"""Principles registry (`RULES`) and `AUTO:RULES` renderer for `PRINCIPLES.md`."""
from __future__ import annotations

import ast
import json
import os
import re
import shlex
import sys
from typing import Any, NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate  # noqa: E402
import i18n  # noqa: E402
import knobs  # noqa: E402
import steps as steps_mod  # noqa: E402
from gate import main_selftest_or, module_meta  # noqa: E402

VALID_STATUS = ("ready-for-agent", "ready-for-human", "resolved")
CLOSED_STATUS = ("resolved",)
DATED_RECORD = re.compile(r"[A-Za-z0-9._-]*-\d{8}|`[0-9a-f]{7,64}`")
CITE_RE = re.compile(r"\[\[([A-Za-z_]\w*)\]\]")


def section_is_living(heading, historical_secs=()):
    """Return True if a `## ` section is living state (only `historical_secs` exempt)."""
    m = re.match(r"^##\s+(\d+)", heading)
    if m:
        return m.group(1) not in {str(s) for s in historical_secs}
    return True


def living_lines(text, historical_secs=()):
    """Yield `(lineno, line, is_living)` tags across `text`."""
    out, keep = [], True
    for i, ln in enumerate(text.split("\n"), 1):
        if re.match(r"^##\s+", ln):
            keep = section_is_living(ln, historical_secs)
        elif re.match(r"^#\s+", ln):
            keep = True
        out.append((i, ln, keep))
    return out


JSON_HDR_OPEN = "```json\n"
JSON_HDR_OPEN_CRLF = "```json\r\n"
JSON_HDR_CLOSE = "\n```"


def is_json_question(text):
    """True when a question file starts at byte 0 with a fenced JSON metadata header."""
    return isinstance(text, str) and text.startswith((JSON_HDR_OPEN, JSON_HDR_OPEN_CRLF))


def _reject_dup_keys(pairs):
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key: {k}")
        out[k] = v
    return out


def _parse_json_question(text):
    prefix_len = len(JSON_HDR_OPEN_CRLF) if text.startswith(JSON_HDR_OPEN_CRLF) else len(JSON_HDR_OPEN)
    dec = json.JSONDecoder(object_pairs_hook=_reject_dup_keys)
    try:
        meta, end = dec.raw_decode(text, prefix_len)
    except ValueError as exc:
        return "json", {}, {}, "", f"invalid JSON header: {exc}"
    if not isinstance(meta, dict):
        return "json", {}, {}, "", "JSON header must be an object"
    if len({k.lower() for k in meta}) != len(meta):
        return "json", {}, {}, "", "duplicate case-insensitive key in JSON header"
    tail = text[end:]
    close_len = len(JSON_HDR_CLOSE)
    if tail.startswith(JSON_HDR_CLOSE):
        rest = tail[close_len:]
    elif tail.startswith("\r\n```"):
        rest = tail[5:]
    else:
        return "json", {}, {}, "", "missing closing ``` fence after JSON header"
    if rest and not rest.startswith(("\n", "\r\n")):
        return "json", {}, {}, "", "unexpected characters after closing ``` fence"
    body = rest.strip()
    counts = {k.lower(): 1 for k in meta}
    return "json", meta, counts, body, None


def parse_question_record(text):
    """Parse byte-0 fenced JSON question header returning `('json', meta, counts, body, err)`."""
    if not is_json_question(text):
        return "json", {}, {}, "", "missing byte-0 ```json metadata header"
    return _parse_json_question(text)


def parse_question(text):
    """Single-pass question parser: return `(fields_dict, counts_dict, stripped_body)`."""
    _fmt, meta, counts, body, err = parse_question_record(text)
    if err:
        return {}, {}, ""
    norm: dict[str, str | None] = {}
    for k, v in meta.items():
        lk = k.lower()
        if lk == "settling":
            norm[lk] = json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False) if isinstance(v, dict) else (None if v is None else str(v))
        elif isinstance(v, bool):
            norm[lk] = "true" if v else "false"
        elif v is None:
            norm[lk] = None
        else:
            norm[lk] = str(v)
    return norm, counts, body


def question_field(text, name):
    """Read `**Name:** value` / `**Name**: value` / `Name: value` (column-0 match, first wins)."""
    return parse_question(text)[0].get(name.lower())


def question_field_count(text, name):
    """Count top-level declarations of `name` in question markdown."""
    return parse_question(text)[1].get(name.lower(), 0)


def status_of(text):
    """Normalized `Status` word (lowercased) -- single yardstick for question status."""
    raw = (question_field(text, "Status") or "").strip().lower()
    return raw.split()[0] if raw else ""


def is_resolved(text):
    """Terminal-state check (`CLOSED_STATUS` single origin)."""
    return status_of(text) in CLOSED_STATUS


def question_sort_key(name):
    """Numeric-prefix sort key so `100-foo.md` sorts after `99-bar.md`."""
    base = os.path.basename(name)
    m = re.match(r"^(\d+)(.*)$", base)
    return (0, int(m.group(1)), m.group(2)) if m else (1, 0, base)


def collect_questions(d=None, root=None):
    """Read `{rel_path: content}` for all `*.md` files under the configured questions dir."""
    rel_dir = d or knobs.get("REFLECT_QUESTIONS", root).strip().rstrip("/") or "questions"
    base = os.path.join(root or gate.GATE_REPO, rel_dir)
    files: dict[str, str] = {}
    if os.path.isdir(base):
        for f in sorted(os.listdir(base), key=question_sort_key):
            if f.endswith(".md"):
                with open(os.path.join(base, f), encoding="utf-8", errors="replace") as fh:
                    files["%s/%s" % (rel_dir, f)] = fh.read()
    return files

def steps_shape_problems(steps, *, root=None):
    """Validate structured `steps` against `{argv, rc?}` plus optional `<repo>/steps.json` fields."""
    return steps_mod.step_shape_problems(steps, root=root)


def _display_arg(arg):
    if "'" in arg and not any(ch in arg for ch in ('"', "$", "`", "\\")):
        return '"' + arg + '"'
    return shlex.quote(arg)


def format_steps_display(steps, *, escape_pipe=False):
    """One-way human display string for structured `steps` (never parsed back to execute)."""
    parts = []
    for step in steps:
        argv = step["argv"]
        shown = ["python3" if i == 0 and a == "{python}" else a for i, a in enumerate(argv)]
        txt = " ".join(_display_arg(a) for a in shown).replace("\r", " ").replace("\n", " ")
        parts.append(txt)
    joined = " && ".join(parts)
    return joined.replace("|", "\\|") if escape_pipe else joined


class Rule(NamedTuple):
    """One architectural principle: sentence (`text`) + structured `steps`."""
    id: str
    text: str
    steps: tuple[dict[str, Any], ...] = ()
    parallel: bool | None = None


def _one_question_exec_problems(fname, body, *, root=None):
    _fmt, meta, _counts, _b, err = parse_question_record(body)
    if err:
        return [i18n.M("doc.corrupt_json", path=fname, error=err)]
    sv = meta.get("settling")
    if isinstance(sv, dict) and sv.get("kind") == "command":
        s_errs = steps_shape_problems(sv.get("steps"), root=root)
        if s_errs:
            return [i18n.M("criteria.exec_position_is_prose",
                           where=fname, field="settling", value="; ".join(s_errs)[:60])]
    return []


def _question_exec_problems(qdir, *, root=None):
    out: list[i18n.Message] = []
    if not qdir or not os.path.isdir(qdir):
        return out
    for f in sorted(os.listdir(qdir), key=question_sort_key):
        if not f.endswith(".md"):
            continue
        with open(os.path.join(qdir, f), encoding="utf-8", errors="replace") as fh:
            out += _one_question_exec_problems(f, fh.read(), root=root)
    return out


def all_exec_position_problems(root=None):
    """Collect prose-in-command errors across `questions/*.md`."""
    base = root or gate.GATE_REPO
    return _question_exec_problems(knobs.questions_path(base), root=base)


_LAYER_RANK = {
    "knobs": 0, "i18n": 1, "gate": 2,
    "trust_core": 3, "impact": 3, "steps": 3, "doc": 4,
    "trust": 5, "next": 5, "registry": 6, "facts": 7,
    "harness": 8,
}


def _imp_mod(name):
    parts = name.split(".")
    return parts[1] if parts[0] == "zreflect" and len(parts) > 1 else parts[0]


def _is_test_or_main(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name.startswith(("_case", "_selftest")) or node.name.endswith(("_case", "_cases"))
    if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
        txt = ast.unparse(node.test)
        return "__name__" in txt and ("'__main__'" in txt or '"__main__"' in txt)
    return False


def _ast_imports(path, *, prod_only=False):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out: set[str] = set()
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if prod_only and _is_test_or_main(node):
            continue
        if isinstance(node, ast.Import):
            out.update(_imp_mod(a.name) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module in (None, "zreflect"):
                out.update(_imp_mod(a.name) for a in node.names)
            else:
                out.add(_imp_mod(node.module))
        stack.extend(ast.iter_child_nodes(node))
    return out


def _top_assigns(path):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out: set[str] = set()
    for st in tree.body:
        if isinstance(st, ast.Assign):
            out.update(t.id for t in st.targets if isinstance(t, ast.Name))
        elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
            out.add(st.target.id)
    return out


_IMPORT_BOUNDARY_KINDS = (
    "pure_knobs_config",
    "pure_gate_platform",
    "dag_no_upward_imports",
    "layer_dag_acyclic",
)


def _import_boundary_problems(kind, zdir):
    if kind == "module_boundaries":
        return [p for k in _IMPORT_BOUNDARY_KINDS for p in _import_boundary_problems(k, zdir)]
    if kind == "pure_knobs_config":
        kp = os.path.join(zdir, "knobs.py")
        return ["knobs.py:ast"] if os.path.isfile(kp) and "ast" in _ast_imports(kp) else []
    if kind == "pure_gate_platform":
        gp = os.path.join(zdir, "gate.py")
        gi = _ast_imports(gp) if os.path.isfile(gp) else set()
        return sorted(f"gate.py:{m}" for m in gi if m in ("ast", "trust", "doc") or m.startswith("check_"))
    if kind == "dag_no_upward_imports":
        return [
            f"{fn}:{m}"
            for fn in sorted(os.listdir(zdir))
            if fn.endswith(".py") and not fn.startswith("check_")
            for m in sorted(_ast_imports(os.path.join(zdir, fn)))
            if m.startswith("check_")
        ]
    return [
        f"{m}->{dep}"
        for m, rank in sorted(_LAYER_RANK.items(), key=lambda kv: (kv[1], kv[0]))
        if os.path.isfile(os.path.join(zdir, f"{m}.py"))
        for dep in sorted(_ast_imports(os.path.join(zdir, f"{m}.py"), prod_only=True))
        if dep in _LAYER_RANK and _LAYER_RANK[dep] >= rank
    ]


def boundary_problems(kind, root=None):
    """Evaluate one module-boundary principle (`module_boundaries`, `pure_*`, `dag_*`, `layer_*`, `hook_*`, `gate_and_*`)."""
    base = root or gate.GATE_REPO
    zdir = os.path.join(base, "zreflect")
    if kind == "module_boundaries" or kind in _IMPORT_BOUNDARY_KINDS:
        return _import_boundary_problems(kind, zdir) if os.path.isdir(zdir) else []
    ldir = os.path.join(base, knobs.local_dir_name(base))
    if kind == "hook_not_a_gate":
        cands = [os.path.join(ldir, "hook.py"), os.path.join(zdir, "hook.py.tmpl")]
        return [os.path.relpath(p, base) for p in cands if os.path.isfile(p) and "GATE" in _top_assigns(p)]
    if kind == "gate_and_module_disjoint":
        files = [os.path.join(d, f) for d in (zdir, ldir) if os.path.isdir(d)
                 for f in sorted(os.listdir(d)) if f.endswith(".py")]
        return [os.path.relpath(p, base) for p in files if {"GATE", "MODULE"} <= _top_assigns(p)]
    raise ValueError(f"unknown boundary kind: {kind!r}")


def _boundary_steps(kind):
    code = (
        f"import sys;sys.path.insert(0,'zreflect');import doc;"
        f"bad=doc.boundary_problems('{kind}');"
        f"[print(x) for x in bad] or print('{kind}=ok');"
        f"sys.exit(1 if bad else 0)"
    )
    return ({"argv": ["python3", "-c", code]},)


RULES = (
    Rule("only_measured",
         "numbers/behavior trust measurement only; every fact must carry a re-run command",
         ({"argv": ["python3", "-c", (
                    "import json,os,sys;sys.path.insert(0,'zreflect');import knobs;"
                    "p=knobs.repo_path('REFLECT_FACTS');"
                    "has_c=bool((knobs.raw('REFLECT_MEASURE_MODULE') or '').strip());"
                    "d=json.load(open(p,encoding='utf-8'))['facts'] if os.path.exists(p) else ({} if not has_c else (_ for _ in ()).throw(FileNotFoundError(p)));"
                    "bad=[k for k,v in d.items() if not (isinstance(v,dict) and isinstance(v.get('steps'),list) and bool(v['steps']))];"
                    "print('facts_without_cmd=%d' % len(bad));"
                    "sys.exit(1 if bad else 0)")]},)),
    Rule("hard_needs_criterion",
         "a rule is hard only if it has a machine criterion; without one it does not enter the table at all",
         ({"argv": ["python3", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import doc;"
                    "p=doc._cmd_shape_problems();"
                    "print('shape_problems=%d' % len(p));"
                    "sys.exit(1 if p else 0)")]},)),
    Rule("falsifiable",
         "claims must be falsifiable: every declared gate carries a runnable --selftest",
         ({"argv": ["python3", "zreflect/registry.py", "--all-runnable"]},)),
    Rule("declared_not_globbed",
         "predicates are declarations, not filenames: the execution surface reads registry --run <phase>",
         ({"argv": ["python3", "zreflect/registry.py", "--gates"]},)),
    Rule("selfcert_harness",
         "every declared module must have a --selftest entry",
         ({"argv": ["python3", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import registry;"
                    "u=registry.selftest_modules()[1];"
                    "print('missing_selftest=%d' % len(u));sys.exit(1 if u else 0)")]},)),
    Rule("host_agnostic",
         "the suite's source recognizes no host's directory names or config formats",
         ({"argv": ["python3", "-c", (
                    "import os,sys;"
                    "w=['.'+chr(122)+chr(99)+chr(111)+chr(100)+chr(101)+'/','ZCODE_'+'PROJECT_DIR',"
                    "'hook'+'SpecificOutput'];"
                    "bad=[(d,f) for d in ('zreflect','reflect-local') "
                    "for r,_,fs in os.walk(d) for f in fs if f.endswith('.py') "
                    "and any(k in open(os.path.join(r,f),encoding='utf-8',errors='replace').read() for k in w)];"
                    "print('host_coupled=%d' % len(bad));sys.exit(1 if bad else 0)")]},)),
    Rule("exec_position_is_a_command",
         "every execution position (Settling / evidence) must hold a runnable command",
         ({"argv": ["python3", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import doc;"
                    "bad=doc.all_exec_position_problems();"
                    "[print(p) for p in bad] or print('prose_positions=0');sys.exit(1 if bad else 0)")]},)),
    Rule("module_boundaries",
         "declarative import boundary matrix: pure `knobs.py`/`gate.py` (no `ast`), no non-`check_*` (incl. `doctor.py`) importing `check_*`, and one-way `_LAYER_RANK` DAG",
         _boundary_steps("module_boundaries")),
    Rule("hook_not_a_gate",
         "`reflect-local/hook.py` is a hook adapter, never declaring `GATE = meta(...)`",
         _boundary_steps("hook_not_a_gate")),
    Rule("gate_and_module_disjoint",
         "each core file declares at most one of `GATE` or `MODULE`, never both",
         _boundary_steps("gate_and_module_disjoint")),
)

_BY_ID = {r.id: r for r in RULES}
_STYLE_IDS = frozenset({"style", "naming", "comment", "layout", "format"})
_RESERVED_RULE_IDS = frozenset(_BY_ID) | _STYLE_IDS
LOCAL_PRINCIPLES_NAME = "principles.json"
RULES_BEGIN = "<!-- AUTO:RULES -->"
RULES_END = "<!-- /AUTO:RULES -->"
PRINCIPLES = "PRINCIPLES.md"


def _local_rules_rel(root=None):
    base = root or gate.GATE_REPO
    ldir = knobs.local_dir_name(base)
    return os.path.join(ldir, LOCAL_PRINCIPLES_NAME).replace(os.sep, "/")


def _local_item_steps(item):
    if "steps" in item:
        return item.get("steps")
    if "argv" in item:
        return [{"argv": item.get("argv")}]
    return None


def _validate_local_entry(item, seen, *, root=None):
    if not isinstance(item, dict):
        return None, "entry must be an object"
    rid = str(item.get("id") or "").strip()
    text = str(item.get("text") or "").strip()
    if not rid or not text:
        return None, f"rule {rid or '?'!r} needs non-empty id, text, steps/argv"
    if not re.fullmatch(r"[a-z][a-z0-9_]*", rid) or rid in _RESERVED_RULE_IDS or rid in seen:
        return None, f"invalid or duplicate rule id {rid!r}"
    par = item.get("parallel")
    if "parallel" in item and not isinstance(par, bool):
        return None, f"rule {rid!r} parallel must be boolean"
    raw_steps = _local_item_steps(item)
    if not isinstance(raw_steps, list):
        return None, f"rule {rid!r} steps invalid"
    rule_obj = Rule(rid, text, tuple(raw_steps), par if "parallel" in item else None)
    return (None, f"rule {rid!r} steps invalid") if _cmd_shape_problems([rule_obj], root=root) else (rule_obj, None)


def parse_local_rules(data, rel="reflect-local/principles.json", *, root=None):
    """Validate optional consumer `principles.json`; return `(tuple[Rule, ...], list[Message])`."""
    raw_list = data.get("rules") if isinstance(data, dict) else data
    if not isinstance(raw_list, list):
        return (), [i18n.M("doc.corrupt_json", path=rel, error="expected array or {rules: [...]}")]
    out: list[Rule] = []
    seen: set[str] = set()
    for item in raw_list:
        r, err = _validate_local_entry(item, seen, root=root)
        if err or r is None:
            return (), [i18n.M("doc.corrupt_json", path=rel, error=err or "invalid")]
        seen.add(r.id)
        out.append(r)
    return tuple(out), []


def _load_local_rules(root=None):
    base = root or gate.GATE_REPO
    rel = _local_rules_rel(base)
    p = os.path.join(base, rel)
    if not os.path.exists(p):
        return (), []
    if not os.path.isfile(p):
        return (), [i18n.M("doc.corrupt_json", path=rel, error="not a file")]
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return (), [i18n.M("doc.corrupt_json", path=rel, error=str(exc))]
    return parse_local_rules(data, rel=rel, root=base)


def local_rules_problems(root=None):
    """Return validation problems for optional `<REFLECT_LOCAL_DIR>/principles.json`."""
    return _load_local_rules(root)[1]


def local_rules(root=None):
    """Return validated consumer local rules from `<REFLECT_LOCAL_DIR>/principles.json`."""
    return _load_local_rules(root)[0]


def all_rules(root=None):
    """Return upstream `RULES` plus validated consumer local rules."""
    return RULES + local_rules(root)


def render_rules(rows=None):
    """PINNED: render fixed-language `AUTO:RULES` block from `RULES` (display-only, never re-parsed)."""
    rows = all_rules() if rows is None else rows
    lines = [RULES_BEGIN,
             ("> This block is rendered by `zreflect/facts.py --render-doc` from the "
              "`RULES` table in `zreflect/doc.py` (plus optional `reflect-local/principles.json`); "
              "**do not hand-edit**."),
             ("> Display-only summary; `check_facts_replay` executes structured `Rule.steps` directly at every commit."),
             "", "| id | principle | judging command |", "|---|---|---|"]
    for r in sorted(rows, key=lambda x: x.id):
        shown = format_steps_display(r.steps, escape_pipe=True) if r.steps else ""
        lines.append("| `%s` | %s | `%s` |" % (r.id, r.text, shown))
    lines += ["", "%d principles -- each with a judging command that **really runs**." % len(rows),
              RULES_END]
    return "\n".join(lines)


def accepts_principles(repo_root=None):
    """Return True if `PRINCIPLES.md` exists."""
    base = repo_root or gate.GATE_REPO
    return os.path.exists(os.path.join(base, PRINCIPLES))


def state_name():
    """Return configured state document filename (`REFLECT_DOC`)."""
    return knobs.get("REFLECT_DOC")


def rule(rid):
    """Fetch a `Rule` by id (raises `KeyError` if absent)."""
    return _BY_ID[rid]


def _rule_fact_entry(r):
    base: dict[str, Any] = {"value": r.text, "kind": "principle", "steps": [dict(s) for s in r.steps]}
    if r.parallel is not None:
        base["parallel"] = r.parallel
    return base


def facts_of_rules(root=None):
    """Convert `all_rules()` (`RULES` + local rules) to `{principle.<id>: fact_dict}` for replay."""
    return {"principle." + r.id: _rule_fact_entry(r) for r in all_rules(root)}


def _single_cmd_shape_problem(r, *, root=None):
    errs = steps_shape_problems(r.steps, root=root)
    if errs:
        return (r.id, errs[0])
    return None


def _cmd_shape_problems(rows=None, *, root=None):
    out = [(LOCAL_PRINCIPLES_NAME, str(m)) for m in local_rules_problems(root)] if rows is None else []
    for r in (all_rules(root) if rows is None else rows):
        hit = _single_cmd_shape_problem(r, root=root)
        if hit is not None:
            out.append(hit)
    return out


def _accepts_principles_ok():
    import tempfile  # noqa: PLC0415
    with tempfile.TemporaryDirectory() as root:
        if accepts_principles(root):
            return False
        with open(os.path.join(root, PRINCIPLES), "w", encoding="utf-8") as fh:
            fh.write("# PRINCIPLES\n")
        return accepts_principles(root)


def _local_rules_ok():
    import tempfile  # noqa: PLC0415
    ok_rows, ok_err = parse_local_rules([{"id": "local_ok", "text": "t", "argv": ["{python}", "-c", "pass"]}])
    if ok_err or len(ok_rows) != 1 or ok_rows[0].id != "local_ok":
        return False
    _, dup_err = parse_local_rules([{"id": "only_measured", "text": "t", "argv": ["{python}", "-c", "pass"]}])
    _, style_err = parse_local_rules([{"id": "style", "text": "t", "argv": ["{python}", "-c", "pass"]}])
    _, bad_cmd = parse_local_rules([{"id": "local_bad", "text": "t", "steps": [{"argv": ["python3", "-V"], "env": {"A": "1"}}]}])
    _, leg_err = parse_local_rules([{"id": "legacy_bad", "text": "t", "cmd": "python3 reflect-local/a.py"}])
    if not (dup_err and style_err and bad_cmd and leg_err):
        return False
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "reflect-local"))
        with open(os.path.join(d, "reflect-local", LOCAL_PRINCIPLES_NAME), "w", encoding="utf-8") as fh:
            fh.write(json.dumps([{"id": "disk_arr", "text": "t", "steps": [{"argv": ["{python}", "-c", "pass"]}]}]))
        disk_rows, disk_err = _load_local_rules(d)
        return not disk_err and len(disk_rows) == 1 and disk_rows[0].id == "disk_arr"


def _json_header_dual_read_ok():
    good = JSON_HDR_OPEN + '{"status":"ready-for-agent","settling":{"kind":"command","steps":[{"argv":["{python}","-V"]}]}}\n```\n\n# 1: sample\n'
    fmt, meta, counts, body, err = parse_question_record(good)
    if fmt != "json" or err or counts.get("status") != 1 or body != "# 1: sample" or meta["settling"]["kind"] != "command":
        return False
    dup = JSON_HDR_OPEN + '{"status":"ready-for-agent","status":"resolved"}\n```\n# dup\n'
    if parse_question_record(dup)[4] is None:
        return False
    unclosed = JSON_HDR_OPEN + '{"status":"resolved"}\n# missing fence\n'
    if parse_question_record(unclosed)[4] is None:
        return False
    case_dup = JSON_HDR_OPEN + '{"Status":"ready-for-agent","status":"resolved"}\n```\n# cdup\n'
    if parse_question_record(case_dup)[4] is None:
        return False
    crlf = '```json\r\n{"status":"resolved","settling":{"kind":"command","steps":[{"argv":["{python}","-V"]}]}}\r\n```\r\n# crlf\r\n'
    cfmt, cmeta, _cc, cbody, cerr = parse_question_record(crlf)
    if cfmt != "json" or cerr or cmeta["status"] != "resolved" or cbody != "# crlf":
        return False
    legacy = "# 2: old\n\n**Status:** resolved\n\n**Settling:** python3 x.py -- rc=0 => ok; rc=1 => bad\n"
    return parse_question_record(legacy)[4] is not None


def _boundary_principles_ok():
    import tempfile  # noqa: PLC0415
    kinds = (
        "module_boundaries", "pure_knobs_config", "pure_gate_platform",
        "dag_no_upward_imports", "layer_dag_acyclic",
        "hook_not_a_gate", "gate_and_module_disjoint",
    )
    if any(boundary_problems(k) for k in kinds):
        return False
    with tempfile.TemporaryDirectory() as rt:
        zd = os.path.join(rt, "zreflect")
        ld = os.path.join(rt, "reflect-local")
        os.makedirs(zd)
        os.makedirs(ld)
        for fn, src in {
            "knobs.py": "from zreflect import ast\n",
            "gate.py": "from . import check_facts\n",
            "doctor.py": "import check_facts\n",
            "trust.py": "import zreflect.facts\n",
            "doc.py": "import harness\n",
            "both.py": "GATE: dict = {}\nMODULE = 1\n",
        }.items():
            open(os.path.join(zd, fn), "w", encoding="utf-8").write(src)
        open(os.path.join(ld, "hook.py"), "w", encoding="utf-8").write("GATE: int = 1\n")
        agg = boundary_problems("module_boundaries", root=rt)
        return (all(boundary_problems(k, root=rt) for k in kinds)
                and "doctor.py:check_facts" in agg
                and "knobs.py:ast" in agg
                and len(boundary_problems("layer_dag_acyclic", root=rt)) >= 2)


def _cases():
    return [
        ("doc.rules_well_formed", lambda: _cmd_shape_problems(RULES) == []),
        ("doc.local_rules_validation", _local_rules_ok),
        ("doc.ids_unique_and_valid",
         lambda: len({r.id for r in RULES}) == len(RULES)
         and all(re.fullmatch(r"[a-z][a-z0-9_]*", r.id) and r.text.strip() for r in RULES)),
        ("doc.lookup_works", lambda: rule("only_measured").id == "only_measured"),
        ("doc.render_rules_has_markers",
         lambda: RULES_BEGIN in render_rules() and RULES_END in render_rules()
         and "nope" in render_rules([Rule("nope", "t", ({"argv": ["{python}", "-c", "pass"]},))])),
        ("★ doc.empty_steps_is_rejected",
         lambda: _cmd_shape_problems([Rule("x", "t", ())]) == [("x", "steps_empty")]
         and steps_shape_problems([{"argv": ["uv", "run", "pytest"]}]) == []),
        ("★ doc.json_header_dual_read_and_dup_keys", _json_header_dual_read_ok),
        ("doc.state_name_uses_knob", lambda: state_name() == knobs.get("REFLECT_DOC")),
        ("★ doc.accepts_principles_opt_out", lambda: _accepts_principles_ok()),
        ("★ living.sections_and_appendix",
         lambda: section_is_living("## 5 old", ("5",)) is False
         and section_is_living("## 6 new", ("5",)) is True
         and section_is_living("## " + chr(0x9644)) is True),
        ("★ doc.question_parser_json_only",
         lambda: status_of(JSON_HDR_OPEN + '{"status":"Resolved now"}\n```\n# q\n') == "resolved"
         and is_resolved(JSON_HDR_OPEN + '{"status":"resolved"}\n```\n# q\n')
         and not is_resolved("# legacy\n**Status:** resolved\n")),
        ("★ doc.boundary_principles_falsifiable", _boundary_principles_ok),
    ]


MODULE = module_meta("Principles registry", "RULES table, AUTO:RULES renderer, facts_of_rules",
                     selftest=True)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "doc", _cases, lambda _argv: 0))
