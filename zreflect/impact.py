#!/usr/bin/env python3
"""Deep mechanical affected-gate selector (declarative gate scopes + knobs, fail-closed on suite/git)."""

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
    "ANCHORS.json",
    "knobs.json",
    "SEAL.json",
    "zreflect/SEAL.json",
    "ruff.toml",
    ".github/workflows/gates.yml",
    ".github/workflows/attest-suite.yml",
})
_GLOBAL_FALLBACK_PREFIXES = (
    "zreflect/",
)
_LOCAL_SCOPED_GATES: dict[str, tuple[str, ...]] = {
    "reflect-local/principles.json": ("check_facts_replay.py", "check_facts.py"),
    ".github/workflows/readme-sync.yml": ("check_readme_sync.py",),
}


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


def _history_knob_path(knob_values, hmode):
    raw_h = knob_values.get("REFLECT_HISTORY") if knob_values is not None else knobs.raw("REFLECT_HISTORY")
    if (raw_h or "").strip():
        return _norm(raw_h).rstrip("/")
    default_h = "HISTORY" if hmode == "folder" else knobs.REGISTRY["REFLECT_HISTORY"][1]
    return _norm(default_h).rstrip("/")


def _knob_paths(knob_values=None):
    raw_mode = _knob_val("REFLECT_HISTORY_MODE", knob_values).strip().lower()
    hmode = "folder" if raw_mode in knobs.HISTORY_FOLDER_MODES else "file"
    hpath = _history_knob_path(knob_values, hmode)
    mapping: dict[str, tuple[str, Any]] = {}
    for k, (kind, _dflt, _sem) in knobs.REGISTRY.items():
        if k in ("REFLECT_HISTORY", "REFLECT_HISTORY_MODE"):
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
    mapping["REFLECT_HISTORY"] = ("prefix" if hmode == "folder" else "exact",
                                  (hpath + "/" if hmode == "folder" and hpath else hpath))
    mapping["REFLECT_HISTORY_MODE"] = mapping["REFLECT_HISTORY"]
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


def _extra_gate_match(rel, gate_file):
    base = os.path.basename(gate_file)
    if rel.startswith("reflect-local/settlers/") and rel.endswith(".py"):
        return base == "check_questions.py"
    if rel == "sgconfig.yml" or (rel.startswith("contracts/") and rel.endswith((".yml", ".yaml"))):
        return base == "check_contracts.py"
    return base in _LOCAL_SCOPED_GATES.get(rel, ())


def _is_global_fallback(rel):
    if rel in _GLOBAL_FALLBACK_FILES or any(rel.startswith(p) for p in _GLOBAL_FALLBACK_PREFIXES):
        return True
    if rel in _LOCAL_SCOPED_GATES:
        return False
    if rel.startswith("reflect-local/settlers/") and rel.endswith(".py"):
        return False
    return rel.startswith(("reflect-local/", ".github/"))


def _classify_question_path(rel, qprefix, docs_set, readmes_set):
    if qprefix and rel.startswith(qprefix) and rel.endswith(".md"):
        return "question"
    if rel.startswith("reflect-local/settlers/") and rel.endswith(".py"):
        return "settler"
    if rel in readmes_set or (rel in docs_set and rel != "PRINCIPLES.md"):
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
    for rel in normed:
        if _is_global_fallback(rel):
            return {"full_fallback": True, "reason": "global:%s" % rel,
                    "selected": gates_list, "total": total, "changed_count": len(normed)}
    kp = _knob_paths(knob_values)
    selected_files = {
        g["file"] for g in gates_list
        if any(_matches_knob(rel, set(g.get("knobs") or ()), kp)
               or _matches_scope(rel, g.get("scopes") or ())
               or _extra_gate_match(rel, g["file"])
               for rel in normed)
    }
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
        {"file": "zreflect/check_questions.py", "knobs": ("REFLECT_QUESTIONS",), "scopes": ()},
        {"file": "zreflect/check_facts.py", "knobs": ("REFLECT_FACTS", "REFLECT_DOCS"), "scopes": ()},
        {"file": "zreflect/check_lint.py", "knobs": ("REFLECT_LINT_CONFIG",), "scopes": ("*.py",)},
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
                 and names(affected_plan(["src/app.py"], fake_gates)) == {"check_lint.py", "check_secrets.py"}),
        ("impact.clean_empty_list",
         lambda: not affected_plan([], fake_gates)["full_fallback"]
                 and affected_plan([], fake_gates)["selected"] == []),
        ("★ impact.dot_prefix_and_z_rename_nonascii",
         lambda: affected_plan([".github/workflows/gates.yml"], fake_gates)["full_fallback"]
                 and _parse_porcelain(f"R  dst.md\0questions/01-{chr(0x4F60) + chr(0x597D)}.md\0")
                 == ["dst.md", f"questions/01-{chr(0x4F60) + chr(0x597D)}.md"]),
        ("★ impact.scoped_local_and_affected_questions",
         lambda: (not affected_plan(["reflect-local/settlers/q81.py"], fake_gates)["full_fallback"]
                  and names(affected_plan(["reflect-local/settlers/q81.py"], fake_gates))
                  == {"check_questions.py", "check_lint.py", "check_secrets.py"}
                  and affected_questions(["questions/81-a.md"], {"questions/81-a.md": "", "questions/01-b.md": ""}, knob_values={})
                  == {"questions/81-a.md"}
                  and affected_questions(["reflect-local/settlers/q81.py"],
                                         {"questions/81-a.md": "reflect-local/settlers/q81.py", "questions/01-b.md": ""},
                                         knob_values={})
                  == {"questions/81-a.md"}
                  and affected_questions(["README.md"], {"questions/01-b.md": ""}, knob_values={}) == set()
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
