#!/usr/bin/env python3
"""Deep mechanical affected-gate selector (declarative gate scopes + knobs, fail-closed on suite/git)."""

import ast
import fnmatch
import os
import subprocess
import sys
from typing import Any

import gate
import knobs
from gate import module_meta, selftest
from i18n import M

_GLOBAL_FALLBACK_FILES = frozenset({
    "knobs.json",
    "steps.json",
    "ruff.toml",
    ".github/workflows/gates.yml",
    ".github/workflows/attest-suite.yml",
    "reflect-local/hook.py",
})
_QUESTION_IGNORED_FILES = frozenset({
    "ANCHORS.json",
    "SEAL.json",
    "zreflect/SEAL.json",
    ".github/workflows/readme-sync.yml",
})


def _norm(path):
    p = str(path or "").replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def _split_list(val):
    return [_norm(x.strip()) for x in str(val or "").split(",") if x.strip()]


def _knob_val(name, knob_values):
    if knob_values is not None:
        return str(knob_values.get(name) or knobs.REGISTRY.get(name, ("", "", ""))[1] or "")
    return str(knobs.get(name) or "") if name in knobs.REGISTRY else ""


def _history_knob_path(knob_values):
    if knob_values is not None:
        raw_h = knob_values.get("REFLECT_HISTORY")
        val = (knobs.REGISTRY["REFLECT_HISTORY"][1] if raw_h is None else str(raw_h)).strip()
    else:
        val = knobs.history_name()
    return _norm(val).rstrip("/")


def _knob_paths(knob_values=None):
    hpath = _history_knob_path(knob_values)
    mapping: dict[str, tuple[str, Any]] = {}
    for k, (kind, _dflt, _sem) in knobs.REGISTRY.items():
        if k == "REFLECT_HISTORY":
            continue
        if kind == "list":
            raw_v = (knob_values.get(k) if knob_values is not None else knobs.raw(k)) if k == "REFLECT_READMES" else None
            val = _knob_val(k, knob_values) if raw_v is None else raw_v
            mapping[k] = ("set", set(_split_list(val)))
        elif kind == "dir":
            p = _norm(_knob_val(k, knob_values)).rstrip("/")
            mapping[k] = ("prefix", (p + "/") if p else "")
        elif kind == "file":
            mapping[k] = ("exact", _norm(_knob_val(k, knob_values)))
    if hpath and os.path.isdir(os.path.join(knobs.repo_root(), hpath)):
        mapping["REFLECT_HISTORY"] = ("prefix", hpath + "/")
    else:
        mapping["REFLECT_HISTORY"] = ("exact", hpath)
    return mapping


def _matches_knob(rel, gate_knobs, kp):
    for k in gate_knobs:
        entry = kp.get(k)
        if not entry:
            continue
        mode, val = entry
        if mode == "set" and rel in val:
            return True
        if mode == "exact" and val and rel == val:
            return True
        if mode == "prefix" and val and rel.startswith(val):
            return True
    return False


def _matches_scope(rel, scopes):
    return any(pat == "*" or fnmatch.fnmatch(rel, pat) for pat in scopes)


_DEP_CACHE: dict[tuple[str, tuple[tuple[str, int], ...]], dict[str, set[str]]] = {}


def _direct_suite_imports(path, suite_mods):
    try:
        src = open(path, encoding="utf-8", errors="replace").read()
        tree = ast.parse(src, filename=path)
    except (OSError, SyntaxError):
        return set()
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in suite_mods:
                    out.add(top)
        elif isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split(".")
            top = parts[1] if parts[0] == "zreflect" and len(parts) > 1 else parts[0]
            if top in suite_mods:
                out.add(top)
    return out


def _dir_py_sig(zdir):
    entries = sorted(f for f in os.listdir(zdir) if f.endswith(".py"))
    sig = []
    for f in entries:
        try:
            sig.append((f, os.stat(os.path.join(zdir, f)).st_mtime_ns))
        except OSError:
            continue
    return entries, tuple(sig)


def _mod_closure(mod, direct):
    seen, stack = {mod}, [mod]
    while stack:
        cur = stack.pop()
        for dep in direct.get(cur, ()):
            if dep not in seen:
                seen.add(dep)
                stack.append(dep)
    return seen


def _suite_dep_closures(zdir):
    if not zdir or not os.path.isdir(zdir):
        return {}
    entries, sig = _dir_py_sig(zdir)
    key = (os.path.abspath(zdir), sig)
    cached = _DEP_CACHE.get(key)
    if cached is not None:
        return cached
    mods = {os.path.splitext(f)[0] for f in entries}
    direct = {m: _direct_suite_imports(os.path.join(zdir, f"{m}.py"), mods) for m in mods}
    closures = {m: _mod_closure(m, direct) for m in mods}
    if len(_DEP_CACHE) > 8:
        _DEP_CACHE.clear()
    _DEP_CACHE[key] = closures
    return closures


def _suite_py_targets(rel, gates_list):
    """Return `(full_fallback?, selected_files)` for a changed `zreflect/<mod>.py`."""
    mod = os.path.splitext(os.path.basename(rel))[0]
    closures = _suite_dep_closures(os.path.join(gate.tool_repo(), "zreflect"))
    if mod not in closures:
        return True, {g["file"] for g in gates_list}
    z_gates = [g["file"] for g in gates_list if _norm(g["file"]).startswith("zreflect/")]
    if not z_gates:
        return True, {g["file"] for g in gates_list}
    hits: set[str] = set()
    for gf in z_gates:
        gm = os.path.splitext(os.path.basename(gf))[0]
        if gm not in closures:
            return True, {g["file"] for g in gates_list}
        if mod in closures[gm]:
            hits.add(gf)
    if len(hits) == len(z_gates):
        return True, {g["file"] for g in gates_list}
    return False, hits


def _is_global_fallback(rel):
    return rel in _GLOBAL_FALLBACK_FILES


def _extra_gate_match(rel, gate_file):
    if rel == _norm(gate_file):
        return True
    if rel.startswith("reflect-local/") and rel.endswith(".py") and not rel.startswith("reflect-local/settlers/"):
        return os.path.basename(gate_file) == "check_facts_replay.py"
    return False


def _classify_question_path(rel, qprefix, docs_set, readmes_set):
    if qprefix and rel.startswith(qprefix) and rel.endswith(".md"):
        return "question"
    if rel.startswith("reflect-local/settlers/") and rel.endswith(".py"):
        return "settler"
    if (rel in readmes_set or rel in _QUESTION_IGNORED_FILES
            or (rel in docs_set and rel != "PRINCIPLES.md")
            or (rel.startswith(".github/") and not rel.startswith(".github/workflows/"))):
        return "ignore"
    return "full"


def affected_questions(changed_paths, question_texts, knob_values=None):
    """Return subset of question paths impacted by `changed_paths`, or `None` for fail-closed full run."""
    if changed_paths is None:
        return None
    normed = [_norm(p) for p in changed_paths if _norm(p)]
    if not normed:
        return set()
    qdir = _norm(_knob_val("REFLECT_QUESTIONS", knob_values)).rstrip("/")
    qprefix = (qdir + "/") if qdir else ""
    docs_set = set(_split_list(_knob_val("REFLECT_DOCS", knob_values)))
    readmes_set = set(_split_list(_knob_val("REFLECT_READMES", knob_values)))
    settlers: list[str] = []
    picked: set[str] = set()
    for rel in normed:
        kind = _classify_question_path(rel, qprefix, docs_set, readmes_set)
        if kind == "question":
            picked.add(rel)
        elif kind == "settler":
            settlers.append(rel)
        elif kind == "full":
            return None
    if settlers:
        picked.update(
            _norm(qp) for qp, qt in (question_texts or {}).items()
            if any(s in (qt or "") for s in settlers)
        )
    return picked


def _match_changed_file(rel, gates_list, kp):
    hits = {
        g["file"] for g in gates_list
        if (_matches_knob(rel, set(g.get("knobs") or ()), kp)
            or _matches_scope(rel, g.get("scopes") or ())
            or _extra_gate_match(rel, g["file"]))
    }
    if rel.startswith("zreflect/") and rel.endswith(".py") and rel.count("/") == 1:
        full, dep_hits = _suite_py_targets(rel, gates_list)
        if full:
            return True, {g["file"] for g in gates_list}
        hits |= dep_hits
    return False, hits


def affected_plan(changed_paths, phase_gates, knob_values=None):
    """Pure mechanical selector: return `{full_fallback, reason, selected, total, changed_count}`."""
    gates_list = list(phase_gates or [])
    total = len(gates_list)
    if changed_paths is None:
        return {"full_fallback": True, "reason": "git_unavailable",
                "selected": gates_list, "total": total, "changed_count": 0}
    normed = [_norm(p) for p in changed_paths if _norm(p)]
    if not normed:
        return {"full_fallback": False, "reason": "no_changes",
                "selected": [], "total": total, "changed_count": 0}
    kp = _knob_paths(knob_values)
    selected_files: set[str] = set()
    for rel in normed:
        if _is_global_fallback(rel):
            return {"full_fallback": True, "reason": "global:%s" % rel,
                    "selected": gates_list, "total": total, "changed_count": len(normed)}
        full, hits = _match_changed_file(rel, gates_list, kp)
        if full:
            return {"full_fallback": True, "reason": "global:%s" % rel,
                    "selected": gates_list, "total": total, "changed_count": len(normed)}
        selected_files |= hits
    selected = [g for g in gates_list if g["file"] in selected_files]
    return {"full_fallback": False, "reason": "impacted",
            "selected": selected, "total": total, "changed_count": len(normed)}


def _parse_porcelain_z(stdout):
    tokens, paths, idx = stdout.split("\0"), [], 0
    while idx < len(tokens):
        tok = tokens[idx]
        idx += 1
        if len(tok) < 4:
            continue
        status, dest = tok[:2], tok[3:]
        if dest:
            paths.append(_norm(dest))
        if ("R" in status or "C" in status) and idx < len(tokens):
            if tokens[idx]:
                paths.append(_norm(tokens[idx]))
            idx += 1
    return paths


def _parse_porcelain(stdout):
    if "\0" in stdout:
        return _parse_porcelain_z(stdout)
    paths: list[str] = []
    for ln in stdout.splitlines():
        if len(ln) < 4:
            continue
        entry = ln[3:].strip()
        parts = entry.split(" -> ", 1) if " -> " in entry else (entry,)
        paths.extend(_norm(p.strip()) for p in parts if p.strip())
    return paths


def git_changed_files(repo_root=None):
    """Collect changed paths from working tree (`git status --porcelain`), or `HEAD~1..HEAD` if clean.

    Returns `None` when `git` is unavailable or errors, triggering fail-closed full fallback.
    """
    root = repo_root if repo_root is not None else gate.GATE_REPO
    try:
        r = subprocess.run(["git", "-C", root, "status", "--porcelain", "-uall", "-z"],
                           capture_output=True, text=True, timeout=15,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            return None
        paths = _parse_porcelain(r.stdout)
        if paths:
            return paths
        for ref in ("@{upstream}", "origin/main", "origin/master"):
            up = subprocess.run(["git", "-C", root, "diff", "--name-only", "--no-renames", "-z", f"{ref}..HEAD"],
                                capture_output=True, text=True, timeout=15,
                                encoding="utf-8", errors="replace")
            if up.returncode == 0:
                return [_norm(ln) for ln in up.stdout.split("\0") if ln]
        return None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _cases():
    fake_gates = [
        {"file": "zreflect/check_questions.py", "knobs": ("REFLECT_QUESTIONS",), "scopes": ("ANCHORS.json", "reflect-local/settlers/*.py")},
        {"file": "zreflect/check_facts.py", "knobs": ("REFLECT_FACTS", "REFLECT_DOCS"), "scopes": ()},
        {"file": "zreflect/check_demo.py", "knobs": (), "scopes": ("*.py",)},
        {"file": "zreflect/check_secrets.py", "knobs": ("REFLECT_SECRETS",), "scopes": ("*",)},
    ]
    real_gates = [
        {"file": "zreflect/check_questions.py", "knobs": ("REFLECT_QUESTIONS",), "scopes": ("ANCHORS.json", "reflect-local/settlers/*.py")},
        {"file": "zreflect/check_readme_sync.py", "knobs": ("REFLECT_READMES",), "scopes": (".github/workflows/readme-sync.yml",)},
        {"file": "zreflect/check_i18n.py", "knobs": ("REFLECT_I18N",), "scopes": ("zreflect/*.py", "zreflect/lang/*.json")},
        {"file": "zreflect/check_snapshots.py", "knobs": (), "scopes": ("*.py",)},
        {"file": "zreflect/check_secrets.py", "knobs": ("REFLECT_SECRETS",), "scopes": ("*",)},
    ]
    def names(plan):
        return {os.path.basename(g["file"]) for g in plan["selected"]}
    return [
        ("impact.question_only_scopes",
         lambda: not affected_plan(["questions/28-foo.md"], fake_gates, knob_values={})["full_fallback"]
                 and names(affected_plan(["questions/28-foo.md"], fake_gates, knob_values={}))
                 == {"check_questions.py", "check_secrets.py"}
                 and names(affected_plan(["tasks/28-foo.md"], fake_gates,
                                         knob_values={"REFLECT_QUESTIONS": "tasks"}))
                 == {"check_questions.py", "check_secrets.py"}),
        ("impact.suite_edit_full_fallback",
         lambda: affected_plan(["zreflect/gate.py"], fake_gates)["full_fallback"]
                 and affected_plan(["zreflect/gate.py"], fake_gates)["reason"] == "global:zreflect/gate.py"),
        ("impact.git_unavailable_full_fallback",
         lambda: affected_plan(None, fake_gates)["full_fallback"]
                 and len(affected_plan(None, fake_gates)["selected"]) == len(fake_gates)),
        ("impact.global_knobs_full_fallback",
         lambda: affected_plan(["knobs.json"], fake_gates)["full_fallback"]
                 and len(affected_plan(["knobs.json"], fake_gates)["selected"]) == len(fake_gates)),
        ("★ impact.normal_project_file_no_full_fallback",
         lambda: not affected_plan(["src/app.ts"], fake_gates)["full_fallback"]
                 and names(affected_plan(["src/app.ts"], fake_gates)) == {"check_secrets.py"}
                 and not affected_plan(["src/app.py"], fake_gates)["full_fallback"]
                 and names(affected_plan(["src/app.py"], fake_gates)) == {"check_demo.py", "check_secrets.py"}),
        ("impact.clean_empty_list",
         lambda: not affected_plan([], fake_gates)["full_fallback"]
                 and affected_plan([], fake_gates)["selected"] == []),
        ("★ impact.dot_prefix_and_z_rename_nonascii",
         lambda: affected_plan([".github/workflows/gates.yml"], fake_gates)["full_fallback"]
                 and not affected_plan([".github/banner.svg"], real_gates)["full_fallback"]
                 and names(affected_plan([".github/banner.svg"], real_gates)) == {"check_secrets.py"}
                 and _parse_porcelain(f"R  dst.md\0questions/01-{chr(0x4F60) + chr(0x597D)}.md\0")
                 == ["dst.md", f"questions/01-{chr(0x4F60) + chr(0x597D)}.md"]),
        ("★ impact.scoped_local_and_affected_questions",
         lambda: (not affected_plan(["reflect-local/settlers/q81.py"], fake_gates)["full_fallback"]
                  and names(affected_plan(["reflect-local/settlers/q81.py"], fake_gates))
                  == {"check_questions.py", "check_demo.py", "check_secrets.py"}
                  and not affected_plan(["ANCHORS.json"], real_gates)["full_fallback"]
                  and names(affected_plan(["ANCHORS.json"], real_gates)) == {"check_questions.py", "check_secrets.py"}
                  and not affected_plan(["zreflect/check_readme_sync.py"], real_gates)["full_fallback"]
                  and names(affected_plan(["zreflect/check_readme_sync.py"], real_gates))
                  == {"check_readme_sync.py", "check_i18n.py", "check_snapshots.py", "check_secrets.py"}
                  and not affected_plan(["zreflect/lang/en.json"], real_gates)["full_fallback"]
                  and names(affected_plan(["zreflect/lang/en.json"], real_gates)) == {"check_i18n.py", "check_secrets.py"}
                  and affected_questions(["questions/81-a.md", "ANCHORS.json"],
                                         {"questions/81-a.md": "", "questions/01-b.md": ""}, knob_values={})
                  == {"questions/81-a.md"}
                  and affected_questions(["reflect-local/settlers/q81.py"],
                                         {"questions/81-a.md": "reflect-local/settlers/q81.py", "questions/01-b.md": ""},
                                         knob_values={})
                  == {"questions/81-a.md"}
                  and affected_questions(["README.md", ".github/banner.svg"], {"questions/01-b.md": ""}, knob_values={}) == set()
                  and affected_questions(["FACTS.json"], {"questions/01-b.md": ""}, knob_values={}) is None)),
    ]


def main(argv):
    rc = gate.activate_or_fatal()
    if rc:
        return rc
    if "--selftest" in argv:
        return selftest(M("gate.title.registry"), _cases())
    print(M("impact.module_only"), file=sys.stderr)
    return 2


MODULE = module_meta("Affected gate selector",
                     "deep mechanical selector (declarative gate scopes + knobs, fail-closed on suite/git)",
                     selftest=True)

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
