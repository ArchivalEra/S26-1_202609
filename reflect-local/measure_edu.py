#!/usr/bin/env python3
"""
PINNED: Consumer extension for this Chinese-language course archive; path literals and protocol markers are data, not user-facing prose.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zreflect"))
import knobs  # noqa: E402
import steps as steps_mod  # noqa: E402
from facts import fact  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _py_step(code):
    return [{"argv": ["{python}", "-c", code]}]


# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
COURSES_CODE = (
    "import os,sys;"
    "d='\u8bfe\u7a0b\u603b\u89c8';"
    "sys.exit(1) if not os.path.isdir(d) else "
    "print(sum(1 for e in os.listdir(d) if os.path.isdir(os.path.join(d,e))))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
NOTES_CODE = (
    "import os,sys;"
    "d='\u8bfe\u7a0b\u603b\u89c8';k='\u8bfe\u5802\u7b14\u8bb0';"
    "sys.exit(1) if not os.path.isdir(d) else "
    "print(sum(1 for r,_,fs in os.walk(d) if os.path.basename(r)==k "
    "for f in fs if f.endswith('.md') and f!='index.md'))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
HOMEWORK_CODE = (
    "import os,sys;"
    "d='\u8bfe\u7a0b\u603b\u89c8';k='\u4f5c\u4e1a';"
    "sys.exit(1) if not os.path.isdir(d) else "
    "print(sum(1 for r,_,fs in os.walk(d) if os.path.basename(r)==k "
    "for f in fs if f.endswith('.md') and f!='index.md'))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
TEXTBOOK_CODE = (
    "import os,sys;"
    "d='\u8bfe\u7a0b\u603b\u89c8';k='\u6559\u6750\u89e3\u6790';"
    "sys.exit(1) if not os.path.isdir(d) else "
    "print(sum(1 for r,_,fs in os.walk(d) if k in os.path.relpath(r,d).split(os.sep) "
    "for f in fs if f.endswith('.md') and f!='index.md'))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
PROBLEMS_CODE = (
    "import re,glob;print(sum(len(re.findall(r'[0-9]+',s)) "
    "for f in glob.glob('\u8bfe\u7a0b\u603b\u89c8/\u7535\u8def\u539f\u7406/\u4f5c\u4e1a/\u4e60\u9898\u518c\u7b2c*.md') "
    "for ln in open(f,encoding='utf-8') if ln.startswith('### ') "
    "for s in re.findall(r'(?:\u9009|\u586b|\u8ba1|\u5224|\u753b\u56fe)\\s*([0-9][0-9\u3001,\\s]*)', "
    "re.sub(r'\uff08[^\uff09]*\uff09','',ln[4:]))))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
FIGURES_CODE = (
    "import os,sys;"
    "d='\u8bfe\u7a0b\u603b\u89c8/\u7535\u8def\u539f\u7406/\u4f5c\u4e1a/figures';"
    "sys.exit(1) if not os.path.isdir(d) else print(sum(1 for e in os.listdir(d) if not e.startswith('.')))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
GLOSSARY_CODE = (
    "import glob;n=0\n"
    "for p in glob.glob('\u7b26\u53f7\u603b\u89c8/*.md'):\n"
    " f=False\n"
    " for ln in open(p,encoding='utf-8'):\n"
    "  if ln.startswith(':::glossary-dict'): f=True; continue\n"
    "  if ln.startswith(':::'): f=False; continue\n"
    "  if f and ln.startswith('sym-'): n+=1\n"
    "print(n)"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
SYMBOL_PACKS_CODE = (
    "import re;"
    "pat=re.compile(r\"^  '[^']+': '[^']+.md',$\");"
    "print(sum(1 for ln in open('\u7ad9\u70b9/\u7b26\u53f7\u73af\u5883.mjs',encoding='utf-8') if pat.match(ln.rstrip('\\n'))))"
)

LAB_TESTS_CODE = "print(0)"

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
SITEPAGES_CODE = (
    "import os,re,sys;"
    "p='\u7ad9\u70b9/\u9875\u9762\u6e05\u5355.mjs';"
    "sys.exit(1) if not os.path.isfile(p) else None;"
    "txt=open(p,encoding='utf-8').read();"
    "m=re.search(r'^export const TARGET_FILES = \\[(.*?)^\\];',txt,re.S|re.M);"
    "print(sum(1 for ln in (m.group(1) if m else '').splitlines() if ln.startswith(\"  '\")))"
)

MD_FILES_CODE = (
    "import os,subprocess,sys;"
    "sys.exit(1) if not os.path.isdir('.git') else None;"
    "r=subprocess.run(['git','ls-files','*.md'],capture_output=True,text=True,encoding='utf-8',check=True);"
    "print(sum(1 for ln in r.stdout.splitlines() if ln.strip()))"
)

HOOKTESTS_CODE = (
    "import os,re,subprocess,sys;"
    "p='.githooks/test-update-readme.py';"
    "sys.exit(1) if not os.path.isfile(p) else None;"
    "r=subprocess.run([sys.executable,p],capture_output=True,text=True,encoding='utf-8',errors='replace');"
    "m=re.search(r'Ran (\\d+) tests',r.stdout+r.stderr);"
    "sys.exit(1) if (r.returncode!=0 or not m) else print(m.group(1))"
)

HOOKTESTS_CALIBRATE_CODE = (
    "print(sum(1 for l in open('.githooks/test-update-readme.py', encoding='utf-8') if 'def test_' in l))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
PLUGIN_TESTS_CODE = (
    "import os,re,subprocess,sys;"
    "d='\u7ad9\u70b9';"
    "sys.exit(1) if not os.path.isdir(os.path.join(d,'plugins')) else None;"
    "r=subprocess.run(['node','--test','plugins/'],cwd=d,capture_output=True,text=True,encoding='utf-8',errors='replace');"
    "vals={};"
    "[vals.__setitem__(ps[1],int(ps[2])) for ln in (r.stdout+r.stderr).splitlines() "
    "for ps in [ln.split()] if len(ps)==3 and ps[2].isdigit() and ps[1] in ('tests','fail','cancelled')];"
    "sys.exit('plugin_tests: missing summary') if 'tests' not in vals else None;"
    "f=vals.get('fail',0)+vals.get('cancelled',0);"
    "print(vals['tests']);"
    "sys.exit(f'plugin_tests: fail={vals.get(\"fail\",0)} cancelled={vals.get(\"cancelled\",0)}') if f else None"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
HISTORY_STATE_CLAIMS_CODE = (
    "import re;"
    "pat=re.compile(r'\\*\\*(\u5f53\u524d|\u76ee\u524d|\u5982\u4eca)\\*\\*|^\u5f53\u524d|^\u76ee\u524d');"
    "print(sum(1 for ln in open('HISTORY.md',encoding='utf-8') if pat.search(ln)))"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
SYMBOLS_BUBBLED_CODE = (
    "import json;print(json.load(open('\u7ad9\u70b9/dist/symbol-coverage.json'))['symbols_bubbled'])"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
SYMBOLS_UNCOVERED_CODE = (
    "import json;print(json.load(open('\u7ad9\u70b9/dist/symbol-coverage.json'))['symbols_uncovered'])"
)

# PINNED: protocol marker / repo-specific data; retained verbatim for ledger replay
TABLE = [
    # PINNED: repo-relative Chinese path literal rendered into STATE.md ledger
    ("courses", _py_step(COURSES_CODE), "\u8bfe\u7a0b\u603b\u89c8/", "course count"),
    # PINNED: repo-relative Chinese path literal rendered into STATE.md ledger
    ("notes", _py_step(NOTES_CODE), "\u8bfe\u7a0b\u603b\u89c8/", "note: classroom notes (index excluded)"),
    # PINNED: repo-relative Chinese path literal rendered into STATE.md ledger
    ("homework", _py_step(HOMEWORK_CODE), "\u8bfe\u7a0b\u603b\u89c8/", "note: homework pages (index excluded)"),
    # PINNED: repo-relative Chinese path literal rendered into STATE.md ledger
    ("textbook", _py_step(TEXTBOOK_CODE), "\u8bfe\u7a0b\u603b\u89c8/", "note: textbook analyses (index excluded)"),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("problems", _py_step(PROBLEMS_CODE), "\u8bfe\u7a0b\u603b\u89c8/\u7535\u8def\u539f\u7406/\u4f5c\u4e1a/",
     "\u4e60\u9898\u518c\u9898\u6570\uff08\u5408\u5e76\u9898\u53f7\u7684\u6807\u9898\u6309\u9898\u53f7\u5c55\u5f00\u8ba1\u6570\uff09"),
    # PINNED: repo-relative Chinese path literal rendered into STATE.md ledger
    ("figures", _py_step(FIGURES_CODE), "\u8bfe\u7a0b\u603b\u89c8/\u7535\u8def\u539f\u7406/\u4f5c\u4e1a/figures/", "note: exercise-book figure count"),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("glossary_entries", _py_step(GLOSSARY_CODE), "\u7ad9\u70b9/\u7b26\u53f7\u5305/\u901a\u7528.md + \u8bfe\u7a0b\u603b\u89c8/*/\u6559\u6750\u89e3\u6790/\u7b26\u53f7\u5165\u95e8.md",
     "\u5168\u90e8\u7b26\u53f7\u5305\u7684\u8bcd\u6761\u5408\u8ba1\uff08\u901a\u7528 + \u7535\u673a\u5b66 / \u7535\u8def\u539f\u7406 / \u5de5\u7a0b\u6570\u5b66 / \u7535\u5b50\u6280\u672f\uff09"),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("symbol_packs", _py_step(SYMBOL_PACKS_CODE), "\u7ad9\u70b9/\u7b26\u53f7\u73af\u5883.mjs",
     "\u7b26\u53f7\u5305\u4e2a\u6570\uff08SYMBOL_PACKS \u6ce8\u518c\u8868\u6761\u6570\uff1b\u6b63\u6587\u5f15\u7528\u5b83\uff0c\u522b\u624b\u6284\u300c\u4e09\u5305/\u4e94\u5305\u300d\u2014\u2014\u4f1a\u968f\u52a0\u5305\u8150\u70c2\uff09"),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("lab_tests", _py_step(LAB_TESTS_CODE), ".kimi-code/\u5b66\u4e60\u901aAPI/",
     "lab \u56de\u5f52\u6d4b\u8bd5\u9879\u6570\uff08canonical \u4e09\u4ef6\uff1b\u4e0e lab \u95f8\u540c\u4e00\u5957\u6587\u4ef6\uff0c\u6539\u540d\u5355\u4e24\u8fb9\u4e00\u8d77\u7ea2\uff09"),
    # PINNED: repo-relative Chinese path literal rendered into STATE.md ledger
    ("sitepages", _py_step(SITEPAGES_CODE), "\u7ad9\u70b9/build.mjs", "note: site pages (TARGET_FILES length)"),
    # PINNED: Chinese note rendered into STATE.md ledger for zh-only reader
    ("md_files", _py_step(MD_FILES_CODE), "repo", "\u53d7\u7ba1 Markdown \u7bc7\u6570"),
    # PINNED: Chinese note rendered into STATE.md ledger for zh-only reader
    ("hooktests", _py_step(HOOKTESTS_CODE), ".githooks/test-update-readme.py", "\u94a9\u5b50\u96c6\u6210\u6d4b\u8bd5\u9879\u6570",
     {"calibrate_steps": _py_step(HOOKTESTS_CALIBRATE_CODE), "calibrate_expect": "26"}),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("plugin_tests", _py_step(PLUGIN_TESTS_CODE), "\u7ad9\u70b9/plugins/",
     "\u7ad9\u70b9\u63d2\u4ef6\u6d4b\u8bd5\u9879\u6570\uff08fail+cancelled>0 \u21d2 \u590d\u8dd1\u975e\u96f6\u9000\u51fa\uff09"),
    # PINNED: Chinese note rendered into STATE.md ledger for zh-only reader
    ("history_state_claims", _py_step(HISTORY_STATE_CLAIMS_CODE), "HISTORY.md",
     "HISTORY.md \u91cc\u7684\u300c\u5f53\u524d/\u76ee\u524d/\u5982\u4eca\u300d\u5f0f\u72b6\u6001\u65ad\u8a00\u6761\u6570\uff08\u5e94\u4e3a 0\uff09"),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("symbols_bubbled", _py_step(SYMBOLS_BUBBLED_CODE), "\u7ad9\u70b9/dist/symbol-coverage.json",
     "\u5168\u7ad9\u771f\u5192\u6ce1\u7684\u7b26\u53f7\u951a\u70b9\u6570\uff08a.sym-gloss\uff1b\u516c\u5f0f+\u6b63\u6587\u4ee4\u724c+\u56fe\u5185\u5408\u8ba1\uff09"),
    # PINNED: repo-relative Chinese path and note rendered into STATE.md ledger
    ("symbols_uncovered", _py_step(SYMBOLS_UNCOVERED_CODE), "\u7ad9\u70b9/dist/symbol-coverage.json",
     "\u8be5\u5192\u6ce1\u5374\u6ca1\u5192\u7684\u7b26\u53f7\u6570\uff08\u672a\u89e3\u6790\u4ee4\u724c/\u88f8 span/\u94fe\u63a5\u76ee\u6807\u7f3a\u5931\uff1b>0 \u6784\u5efa\u5373\u7ea2\uff09"),
    ("core_seal", [{"argv": ["{python}", "zreflect/trust.py", "--verify-seal"]}], "seal",
     "shared core SHA-256 tree root (verified by trust.py --verify-seal)", {"kind": "str"}),
]


def _run_steps(key, steps):
    timeout, _bad = knobs.positive_number("REFLECT_REPLAY_TIMEOUT", REPO)
    rc, out = steps_mod.run_steps_serial(
        steps,
        timeout=timeout,
        cwd=REPO,
        root=REPO,
        tool_root=REPO,
        steps_file=knobs.get("REFLECT_STEPS", REPO),
    )
    if rc != 0:
        print("FATAL: %s failed (rc=%s)\n%s" % (key, rc, out.strip()), file=sys.stderr)
        raise SystemExit(2)
    return out.strip()


def measure():
    facts = {}
    for row in TABLE:
        key, steps, _source, _note, *extra = row
        out = _run_steps(key, steps)
        extra_kw = extra[0] if extra else {}
        if extra_kw.get("kind") in ("principle", "str"):
            facts[key] = fact(out, steps=steps)
            continue
        try:
            value = int(out)
        except ValueError:
            print("FATAL: `%s` non-integer output: %r" % (key, out), file=sys.stderr)
            raise SystemExit(2) from None
        facts[key] = fact(value, steps=steps)
    return facts
