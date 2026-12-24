#!/usr/bin/env python3
"""Principles registry (`RULES`) and `AUTO:RULES` renderer for `PRINCIPLES.md`."""
from __future__ import annotations

import ast
import json
import os
import re
import shlex
import shutil
import sys
import time
from typing import Any, NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate  # noqa: E402
import i18n  # noqa: E402
import knobs  # noqa: E402
import trust_core  # noqa: E402
from gate import main_selftest_or, module_meta  # noqa: E402

VALID_STATUS = ("ready-for-agent", "ready-for-human", "resolved")
CLOSED_STATUS = ("resolved",)
DATED_RECORD = re.compile(r"[A-Za-z0-9._-]*-\d{8}|`[0-9a-f]{7,64}`")
CITE_RE = re.compile(r"\[\[([A-Za-z_]\w*)\]\]")
_FIELD_HDR_RE = re.compile(r"^\*{0,2}([A-Za-z][A-Za-z0-9_-]*)\*{0,2}\s*:\s*\*{0,2}\s*(.*?)\s*$")
_FIELD_STOP_RE = re.compile(r"^\s*(?:\*\*)?(?!https?:)[A-Za-z][A-Za-z0-9_-]*(?:\*\*)?\s*:")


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


def _stops_cont(ln):
    return not ln.strip() or ln.lstrip().startswith("#") or bool(_FIELD_STOP_RE.match(ln))


def _flush_field(values, active, vals):
    if active is not None and active not in values:
        values[active] = " ".join(v for v in vals if v) or None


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


def _parse_legacy_question(text):
    values: dict[str, str | None] = {}
    counts: dict[str, int] = {}
    body: list[str] = []
    active: str | None = None
    vals: list[str] = []
    skip_body = False
    for ln in (text or "").splitlines():
        if (active is not None or skip_body) and _stops_cont(ln):
            _flush_field(values, active, vals)
            active, vals, skip_body = None, [], False
        m = _FIELD_HDR_RE.match(ln)
        if m:
            lname = m.group(1).lower()
            counts[lname] = counts.get(lname, 0) + 1
            active = lname if lname not in values else None
            vals = [m.group(2).strip()] if active else []
            skip_body = lname == "settling"
            if lname not in ("status", "settling"):
                body.append(ln)
            continue
        if active is not None:
            vals.append(ln.strip())
        if not skip_body:
            body.append(ln)
    _flush_field(values, active, vals)
    return "legacy", values, counts, "\n".join(body).strip(), None


def parse_question_record(text):
    """Format-dispatching question parser returning `(fmt, meta_or_fields, counts, body, err)`."""
    if is_json_question(text):
        return _parse_json_question(text)
    return _parse_legacy_question(text)


def parse_question(text):
    """Single-pass question parser: return `(fields_dict, counts_dict, stripped_body)`."""
    fmt, meta, counts, body, err = parse_question_record(text)
    if fmt == "legacy":
        return meta, counts, body
    if err:
        return {}, {}, ""
    norm: dict[str, str | None] = {}
    for k, v in meta.items():
        lk = k.lower()
        if lk == "settling":
            norm[lk] = trust_core.canonical_settling(v) if isinstance(v, dict) else (None if v is None else str(v))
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

EXEC_PREFIXES = (
    "python3", "python", "sh", "bash", "node", "deno", "ruby", "perl",
    "echo", "printf", "cat", "grep", "test", "true", "false", "env", "make", "git",
    "npm", "pnpm", "yarn", "cargo", "go", "gcc", "cc", "cmake", "docker",
)
OUTCOME_SEP = re.compile(r"\s+(?:——|—|----|--)\s+")
_PROSE_CHARS = re.compile(r"[\u4e00-\u9fff（）【】；：，。]")


def settling_cmd(sv):
    """Extract executable command prefix before outcome separator and strip outer backticks."""
    cmd = OUTCOME_SEP.split(str(sv or ""), 1)[0].strip()
    if cmd.startswith("`") and cmd.endswith("`") and len(cmd) >= 2:
        cmd = cmd[1:-1].strip()
    return cmd


def _bad_exec_shell_or_prose(s, first, parts):
    if "\n" in s or "\r" in s or "$(" in s or "`" in s or "||" in s:
        return True
    if first.startswith("/") and not (os.path.exists(first) or shutil.which(first)):
        return True
    if first in ("echo", "make", "grep") and len(parts) > 1:
        rest = parts[1].strip()
        if re.fullmatch(r"[A-Za-z]+(?:\s+[A-Za-z]+)+", rest):
            return True
    stripped = re.sub(r"'[^']*'", "", re.sub(r'"[^"]*"', "", s))
    if _PROSE_CHARS.search(stripped) or ";" in stripped:
        return True
    return bool(re.search(r"(?<![&>])&(?![&>])", stripped))


def starts_with_interpreter(value, field_name="cmd"):
    """Verify `value` starts with a command token and has no trailing prose or shell escapes."""
    s = settling_cmd(value) if field_name == "Settling" else str(value or "").strip()
    if s.startswith("`") and s.endswith("`") and len(s) >= 2:
        s = s[1:-1].strip()
    if not s:
        return False
    parts = s.split(None, 1)
    first = parts[0].strip("`\"'")
    if not (first in EXEC_PREFIXES or first.startswith("/")):
        return False
    if first == "test" and (len(parts) < 2 or not parts[1].lstrip().startswith(("-", "!", "("))):
        return False
    if _bad_exec_shell_or_prose(s, first, parts):
        return False
    try:
        return bool(shlex.split(s))
    except ValueError:
        return False


def prose_in_exec_problems(where, field_name, value):
    """Report when a non-empty execution field contains prose instead of a runnable command."""
    if not str(value or "").strip() or starts_with_interpreter(value, field_name):
        return []
    return [i18n.M("criteria.exec_position_is_prose",
                   where=where, field=field_name, value=str(value)[:60])]


def _entry_pairs(raw):
    if isinstance(raw, list):
        return [(str(i), e) for i, e in enumerate(raw)]
    if isinstance(raw, dict):
        return list(raw.items())
    return []


def exec_fields_problems(spec, entry_key, fields, name):
    """Validate declared command fields under `spec[entry_key]`."""
    if not isinstance(spec, dict):
        return []
    field_names = (fields,) if isinstance(fields, str) else fields
    out = []
    for key, entry in _entry_pairs(spec.get(entry_key) or {}):
        if not isinstance(entry, dict):
            continue
        for field_name in field_names:
            out += prose_in_exec_problems(
                "%s/%s" % (name, entry.get("name") or key), field_name, entry.get(field_name))
    return out


STEP_EXEC_PREFIXES = frozenset(EXEC_PREFIXES) | {"{python}"}


def step_argv_allowed(argv):
    """Return True if `argv[0]` is a declared executable prefix or an existing absolute binary path."""
    if not isinstance(argv, list) or not argv or not isinstance(argv[0], str) or not argv[0]:
        return False
    first = argv[0]
    if first in STEP_EXEC_PREFIXES:
        return True
    return first.startswith("/") and (os.path.exists(first) or shutil.which(first) is not None)


def steps_shape_problems(steps):
    """Validate structured `steps` against `gate.step_shape_problems` and the `argv[0]` allowlist."""
    errs = gate.step_shape_problems(steps)
    if errs:
        return errs
    for idx, step in enumerate(steps, 1):
        if not step_argv_allowed(step.get("argv")):
            errs.append(f"step {idx}: exec_not_allowed")
    return errs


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
    """One architectural principle: sentence (`text`) + structured `steps` (or legacy `cmd`)."""
    id: str
    text: str
    steps: tuple[dict[str, Any], ...] = ()
    cmd: str = ""


def _read_json_checked(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return (data if isinstance(data, dict) else {}), None
    except (OSError, ValueError) as exc:
        return None, str(exc)


def _one_question_exec_problems(fname, body):
    fmt, meta, _counts, _b, err = parse_question_record(body)
    if fmt == "legacy":
        sv = question_field(body, "Settling")
        return prose_in_exec_problems(fname, "Settling", sv) if sv and not trust_core.is_none_like(sv) else []
    if err:
        return [i18n.M("doc.corrupt_json", path=fname, error=err)]
    sv = meta.get("settling")
    if isinstance(sv, dict) and sv.get("kind") == "command":
        s_errs = steps_shape_problems(sv.get("steps"))
        if s_errs:
            return [i18n.M("criteria.exec_position_is_prose",
                           where=fname, field="settling", value="; ".join(s_errs)[:60])]
    return []


def _question_exec_problems(qdir):
    out: list[i18n.Message] = []
    if not qdir or not os.path.isdir(qdir):
        return out
    for f in sorted(os.listdir(qdir), key=question_sort_key):
        if not f.endswith(".md"):
            continue
        with open(os.path.join(qdir, f), encoding="utf-8", errors="replace") as fh:
            out += _one_question_exec_problems(f, fh.read())
    return out


def _spec_exec_problems(base, knob_key, name, entry_key, fields):
    p = knobs.repo_path(knob_key, base)
    if not (p and os.path.isfile(p)):
        return []
    data, err = _read_json_checked(p)
    if err:
        return [i18n.M("doc.corrupt_json", path=name, error=err)]
    return exec_fields_problems(data, entry_key, fields, name)


def all_exec_position_problems(root=None):
    """Collect prose-in-command errors across `world.json`, `pins.json`, `questions/*.md`."""
    base = root or gate.GATE_REPO
    out = _spec_exec_problems(base, "REFLECT_WORLD", "world.json", "stamps", ("cmd",))
    out += _spec_exec_problems(base, "REFLECT_PINS", "pins.json", "pins", ("version_read", "stamp_read"))
    return out + _question_exec_problems(knobs.questions_path(base))


_LAYER_RANK = {
    "knobs": 0, "i18n": 1, "gate": 2,
    "trust_core": 3, "impact": 3, "doc": 4,
    "trust": 5, "next": 5, "registry": 6, "facts": 7,
    "harness": 8, "examples": 8,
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


def _import_boundary_problems(kind, zdir):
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
    """Evaluate one module-boundary principle (`pure_*`, `dag_*`, `layer_*`, `hook_*`, `gate_and_*`)."""
    base = root or gate.GATE_REPO
    zdir = os.path.join(base, "zreflect")
    if kind in ("pure_knobs_config", "pure_gate_platform", "dag_no_upward_imports", "layer_dag_acyclic"):
        return _import_boundary_problems(kind, zdir) if os.path.isdir(zdir) else []
    ldir = os.path.join(base, knobs.get("REFLECT_LOCAL_DIR", base) or "reflect-local")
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
    return ({"argv": ["{python}", "-c", code]},)


def _enforced(script):
    return ({"argv": ["{python}", "zreflect/registry.py", "--enforce", script]},)


RULES = (
    Rule("only_measured",
         "numbers/behavior trust measurement only; every fact must carry a re-run command",
         ({"argv": ["{python}", "-c", (
                    "import json,sys;sys.path.insert(0,'zreflect');import knobs;"
                    "d=json.load(open(knobs.repo_path('REFLECT_FACTS'),encoding='utf-8'))['facts'];"
                    "bad=[k for k,v in d.items() if not (isinstance(v,dict) and ((isinstance(v.get('steps'),list) and bool(v['steps'])) or str(v.get('cmd','')).strip()))];"
                    "print('facts_without_cmd=%d' % len(bad));"
                    "sys.exit(1 if bad else 0)")]},)),
    Rule("number_once",
         "each number is produced once and re-reconciled every commit: documents cite it as `[[key]]`, never hand-copy it",
         _enforced("check_facts.py")),
    Rule("hard_needs_criterion",
         "a rule is hard only if it has a machine criterion; without one it does not enter the table at all",
         ({"argv": ["{python}", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import doc;"
                    "p=doc._cmd_shape_problems();"
                    "print('shape_problems=%d' % len(p));"
                    "sys.exit(1 if p else 0)")]},)),
    Rule("falsifiable",
         "claims must be falsifiable: every declared gate carries a runnable --selftest",
         ({"argv": ["{python}", "zreflect/registry.py", "--all-runnable"]},)),
    Rule("declared_not_globbed",
         "predicates are declarations, not filenames: the execution surface reads registry --run <phase>",
         ({"argv": ["{python}", "zreflect/registry.py", "--gates"]},)),
    Rule("zero_language",
         "zero language in the core: user-visible messages go through M(code); machine contracts are untranslatable by construction",
         _enforced("check_i18n.py")),
    Rule("machine_rows",
         "machine rows are defined in one place (`i18n.ROWS`) for both producers and consumers",
         ({"argv": ["{python}", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import i18n;"
                    "print('rows=%d' % len(i18n.ROWS));sys.exit(0 if i18n.ROWS else 1)")]},)),
    Rule("three_readmes",
         "the README group is checked structurally and kept in the same push batch",
         _enforced("check_readme_sync.py")),
    Rule("snapshot_hygiene",
         "a mutable global imported across modules is a value copy: read via the module attribute instead",
         _enforced("check_snapshots.py")),
    Rule("no_middle_layers",
         "suite callers invoke target functions directly without pass-through or single-use wrapper middle layers",
         _enforced("check_layers.py")),
    Rule("no_retired_names",
         "retired names must not appear as current state; sha provenance and age are checkable",
         _enforced("check_stale.py")),
    Rule("open_questions_settle",
         "every unresolved open question must carry a runnable settler",
         _enforced("check_questions.py")),
    Rule("selfcert_harness",
         "every declared module must have a --selftest entry",
         ({"argv": ["{python}", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import registry;"
                    "u=registry.selftest_modules()[1];"
                    "print('missing_selftest=%d' % len(u));sys.exit(1 if u else 0)")]},)),
    Rule("host_agnostic",
         "the suite's source recognizes no host's directory names or config formats",
         ({"argv": ["{python}", "-c", (
                    "import os,sys;"
                    "w=['.'+chr(122)+chr(99)+chr(111)+chr(100)+chr(101)+'/','ZCODE_'+'PROJECT_DIR',"
                    "'hook'+'SpecificOutput'];"
                    "bad=[(d,f) for d in ('zreflect','reflect-local') "
                    "for r,_,fs in os.walk(d) for f in fs if f.endswith('.py') "
                    "and any(k in open(os.path.join(r,f),encoding='utf-8',errors='replace').read() for k in w)];"
                    "print('host_coupled=%d' % len(bad));sys.exit(1 if bad else 0)")]},)),
    Rule("exec_position_is_a_command",
         "every execution position (stamp cmd / pin cmd / Settling / evidence) must hold a runnable command",
         ({"argv": ["{python}", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import doc;"
                    "bad=doc.all_exec_position_problems();"
                    "[print(p) for p in bad] or print('prose_positions=0');sys.exit(1 if bad else 0)")]},)),
    Rule("comments_earn_their_place",
         "explanation volume must fit AST complexity under `mismatch`, or carry no docstrings under `strict`",
         _enforced("check_explain.py")),
    Rule("style_is_not_a_rule",
         "style preferences do not enter the rule table",
         ({"argv": ["{python}", "-c", (
                    "import sys;sys.path.insert(0,'zreflect');import doc;"
                    "style=('style','naming','comment','layout','format');"
                    "bad=[r.id for r in doc.all_rules() if r.id in style];"
                    "print('style_ids=%d' % len(bad));sys.exit(1 if bad else 0)")]},)),
    Rule("core_sealed",
         "shared suite core modules, gates, hooks, and language packs match `zreflect/SEAL.json`",
         ({"argv": ["{python}", "zreflect/trust.py", "--verify-seal"]},)),
    Rule("pure_knobs_config",
         "`knobs.py` only declares and resolves knobs, never importing `ast`",
         _boundary_steps("pure_knobs_config")),
    Rule("pure_gate_platform",
         "`gate.py` only handles execution chains and rc contracts, never importing `ast`, `trust`, `doc`, or any `check_*` module",
         _boundary_steps("pure_gate_platform")),
    Rule("dag_no_upward_imports",
         "non-check modules in `zreflect/` never import any `check_*` gate module",
         _boundary_steps("dag_no_upward_imports")),
    Rule("layer_dag_acyclic",
         "production import graph of suite core modules obeys one-way layering `knobs < i18n < gate < trust_core/impact < doc < trust/next < registry < facts`",
         _boundary_steps("layer_dag_acyclic")),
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
    ldir = knobs.get("REFLECT_LOCAL_DIR", base).strip("/\\")
    return os.path.join(ldir, LOCAL_PRINCIPLES_NAME).replace(os.sep, "/")


def _local_item_steps(item):
    if "steps" in item:
        return item.get("steps")
    if "argv" in item:
        return [{"argv": item.get("argv")}]
    return None


def _validate_local_entry(item, seen):
    if not isinstance(item, dict):
        return None, "entry must be an object"
    rid = str(item.get("id") or "").strip()
    text = str(item.get("text") or "").strip()
    if not rid or not text:
        return None, f"rule {rid or '?'!r} needs non-empty id, text, steps/argv"
    if not re.fullmatch(r"[a-z][a-z0-9_]*", rid) or rid in _RESERVED_RULE_IDS or rid in seen:
        return None, f"invalid or duplicate rule id {rid!r}"
    raw_steps = _local_item_steps(item)
    if isinstance(raw_steps, list):
        rule_obj = Rule(rid, text, tuple(raw_steps))
        return (None, f"rule {rid!r} steps invalid") if _cmd_shape_problems([rule_obj]) else (rule_obj, None)
    if "steps" in item or "argv" in item:
        return None, f"rule {rid!r} steps invalid"
    legacy_cmd = str(item.get("cmd") or "").strip()
    if not legacy_cmd:
        return None, f"rule {rid!r} needs non-empty id, text, steps/argv"
    rule_obj = Rule(rid, text, (), legacy_cmd)
    return (None, f"rule {rid!r} cmd invalid") if _cmd_shape_problems([rule_obj]) else (rule_obj, None)


def parse_local_rules(data, rel="reflect-local/principles.json"):
    """Validate optional consumer `principles.json`; return `(tuple[Rule, ...], list[Message])`."""
    raw_list = data.get("rules") if isinstance(data, dict) else data
    if not isinstance(raw_list, list):
        return (), [i18n.M("doc.corrupt_json", path=rel, error="expected array or {rules: [...]}")]
    out: list[Rule] = []
    seen: set[str] = set()
    for item in raw_list:
        r, err = _validate_local_entry(item, seen)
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
    return parse_local_rules(data, rel=rel)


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
        shown = format_steps_display(r.steps, escape_pipe=True) if r.steps else r.cmd
        lines.append("| `%s` | %s | `%s` |" % (r.id, r.text, shown))
    lines += ["", "%d principles -- each with a judging command that **really runs**." % len(rows),
              RULES_END]
    return "\n".join(lines)


def accepts_principles(repo_root=None):
    """Return True if `PRINCIPLES.md` exists and `REFLECT_NO_PRINCIPLES` is not true."""
    if knobs.flag("REFLECT_NO_PRINCIPLES") is True:
        return False
    base = repo_root or gate.GATE_REPO
    return os.path.exists(os.path.join(base, PRINCIPLES))


def state_name():
    """Return configured state document filename (`REFLECT_DOC`)."""
    return knobs.get("REFLECT_DOC")


def rule(rid):
    """Fetch a `Rule` by id (raises `KeyError` if absent)."""
    return _BY_ID[rid]


def _rule_fact_entry(r, now, today):
    base: dict[str, Any] = {
        "value": "ok",
        "source": "principle",
        "measured_at": now,
        "first_seen": today,
        "note": r.text,
        "kind": "principle",
    }
    if r.steps:
        base["steps"] = [dict(s) for s in r.steps]
    else:
        base["cmd"] = r.cmd
    return base


def facts_of_rules(root=None):
    """Convert `all_rules()` (`RULES` + local rules) to `{principle.<id>: fact_dict}` for replay."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    today = time.strftime("%Y-%m-%d")
    return {"principle." + r.id: _rule_fact_entry(r, now, today) for r in all_rules(root)}


def _legacy_cmd_shape_problem(r):
    cmd = r.cmd.strip()
    if not cmd:
        return (r.id, "empty_cmd")
    if "\n" in cmd or "\r" in cmd or "$(" in cmd or "`" in cmd or "||" in cmd:
        return (r.id, "chains_or_suppresses")
    if not re.match(r"^(python3|python|sh|bash|env)\s", cmd):
        return (r.id, "not_an_interpreter")
    if re.search(r"(^|[;&|]\s*)(export|set\s+-a)|>\s*\S", cmd.replace(">/dev/null", "")):
        return (r.id, "mutates_env")
    unquoted = re.sub(r"'[^']*'|\"[^\"]*\"", "", cmd)
    if ";" in unquoted or re.search(r"(?<![&>])&(?![&>])", unquoted):
        return (r.id, "chains_or_suppresses")
    if prose_in_exec_problems("doc", r.id, cmd):
        return (r.id, "contains_prose")
    return None


def _single_cmd_shape_problem(r):
    if not r.steps and r.cmd:
        return _legacy_cmd_shape_problem(r)
    errs = steps_shape_problems(r.steps)
    if errs:
        return (r.id, errs[0])
    return None


def _cmd_shape_problems(rows=None):
    out = [(LOCAL_PRINCIPLES_NAME, str(m)) for m in local_rules_problems()] if rows is None else []
    for r in (all_rules() if rows is None else rows):
        hit = _single_cmd_shape_problem(r)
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
        saved = os.environ.pop("REFLECT_NO_PRINCIPLES", None)
        try:
            if not accepts_principles(root):
                return False
            os.environ["REFLECT_NO_PRINCIPLES"] = "1"
            return not accepts_principles(root)
        finally:
            if saved is not None:
                os.environ["REFLECT_NO_PRINCIPLES"] = saved
            else:
                os.environ.pop("REFLECT_NO_PRINCIPLES", None)


def _local_rules_ok():
    import tempfile  # noqa: PLC0415
    ok_rows, ok_err = parse_local_rules([{"id": "local_ok", "text": "t", "argv": ["{python}", "-c", "pass"]}])
    if ok_err or len(ok_rows) != 1 or ok_rows[0].id != "local_ok":
        return False
    _, dup_err = parse_local_rules([{"id": "only_measured", "text": "t", "argv": ["{python}", "-c", "pass"]}])
    _, style_err = parse_local_rules([{"id": "style", "text": "t", "argv": ["{python}", "-c", "pass"]}])
    _, bad_cmd = parse_local_rules([{"id": "local_bad", "text": "t", "argv": ["nonexistent_bin_xyz"]}])
    leg_rows, leg_err = parse_local_rules([{"id": "legacy_ok", "text": "t", "cmd": "python3 reflect-local/a.py"}])
    _, leg_bad = parse_local_rules([{"id": "legacy_bad", "text": "t", "cmd": "echo nope"}])
    if (not (dup_err and style_err and bad_cmd and leg_bad) or leg_err
            or len(leg_rows) != 1 or leg_rows[0].cmd != "python3 reflect-local/a.py"
            or "python3 reflect-local/a.py" not in render_rules(leg_rows)):
        return False
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "reflect-local"))
        with open(os.path.join(d, "reflect-local", LOCAL_PRINCIPLES_NAME), "w", encoding="utf-8") as fh:
            fh.write(json.dumps([{"id": "disk_arr", "text": "t", "steps": [{"argv": ["{python}", "-c", "pass"]}]}]))
        disk_rows, disk_err = _load_local_rules(d)
        return not disk_err and len(disk_rows) == 1 and disk_rows[0].id == "disk_arr"


def _json_header_dual_read_ok():
    good = JSON_HDR_OPEN + '{"status":"ready-for-agent","settling":{"kind":"command","steps":[{"argv":["{python}","-V"]}],"on_zero":"ok","on_nonzero":"bad"}}\n```\n\n# 1: sample\n'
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
    crlf = '```json\r\n{"status":"resolved","settling":{"kind":"command","steps":[{"argv":["{python}","-V"]}],"on_zero":"ok","on_nonzero":"bad"}}\r\n```\r\n# crlf\r\n'
    cfmt, cmeta, _cc, cbody, cerr = parse_question_record(crlf)
    if cfmt != "json" or cerr or cmeta["status"] != "resolved" or cbody != "# crlf":
        return False
    legacy = "# 2: old\n\n**Status:** resolved\n\n**Settling:** python3 x.py -- rc=0 => ok; rc=1 => bad\n"
    lfmt, lfields, _lcounts, lbody, lerr = parse_question_record(legacy)
    return lfmt == "legacy" and lerr is None and lfields["status"] == "resolved" and lbody == "# 2: old"


def _boundary_principles_ok():
    import tempfile  # noqa: PLC0415
    kinds = (
        "pure_knobs_config", "pure_gate_platform", "dag_no_upward_imports",
        "layer_dag_acyclic", "hook_not_a_gate", "gate_and_module_disjoint",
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
            "gate.py": "from . import check_lint\n",
            "trust.py": "import zreflect.facts\n",
            "doc.py": "import harness\n",
            "both.py": "GATE: dict = {}\nMODULE = 1\n",
        }.items():
            open(os.path.join(zd, fn), "w", encoding="utf-8").write(src)
        open(os.path.join(ld, "hook.py"), "w", encoding="utf-8").write("GATE: int = 1\n")
        return all(boundary_problems(k, root=rt) for k in kinds) and len(boundary_problems("layer_dag_acyclic", root=rt)) >= 2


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
         lambda: _cmd_shape_problems([Rule("x", "t", ())]) == [("x", "steps_empty")]),
        ("★ doc.json_header_dual_read_and_dup_keys", _json_header_dual_read_ok),
        ("doc.state_name_uses_knob", lambda: state_name() == knobs.get("REFLECT_DOC")),
        ("★ doc.accepts_principles_opt_out", lambda: _accepts_principles_ok()),
        ("★ doc.exec_position_rejects_prose",
         lambda: [p.code for p in prose_in_exec_problems("w", "cmd", "say hi")]
         == ["criteria.exec_position_is_prose"]),
        ("doc.valid_exec_accepted",
         lambda: exec_fields_problems({"pins": [{"name": "a", "version_read": "python3 -V"}]},
                                      "pins", ("version_read", "stamp_read"), "pins.json") == []),
        ("★ living.sections_and_appendix",
         lambda: section_is_living("## 5 old", ("5",)) is False
         and section_is_living("## 6 new", ("5",)) is True
         and section_is_living("## " + chr(0x9644)) is True),
        ("★ doc.question_parser_single_pass_and_indent_guard",
         lambda: parse_question("Body\n  Status: spoof\n**Status:** ready-for-human\n**Settling:** python3 x\n")[2]
         == "Body\n  Status: spoof"
         and question_field("  Status: spoof\n**Status:** ready-for-human\n", "Status") == "ready-for-human"
         and status_of("**Status:** Resolved now\n") == "resolved"
         and is_resolved("**Status:** resolved\n")),
        ("★ doc.prose_test_if_rejected",
         lambda: not starts_with_interpreter("test if this works")
         and not starts_with_interpreter("python3 a.py || true")
         and not starts_with_interpreter("echo this is prose")
         and not starts_with_interpreter("/fake/path prose")
         and not starts_with_interpreter("false\ntrue")),
        ("★ doc.boundary_principles_falsifiable", _boundary_principles_ok),
    ]


MODULE = module_meta("Principles registry", "RULES table, AUTO:RULES renderer, facts_of_rules",
                     selftest=True)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "doc", _cases, lambda _argv: 0))
