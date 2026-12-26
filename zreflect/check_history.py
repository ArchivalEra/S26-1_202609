#!/usr/bin/env python3
"""HISTORY: **the one place prose is allowed to live.**

History is deliberately outside the measured surface. This gate proves the
configured history path exists and stays off every scan surface:

  * not in `REFLECT_DOCS` (living-state docs),
  * not in `REFLECT_READMES` (README group),
  * not inside `REFLECT_QUESTIONS` (question ledger),
  * not the ledger itself (`REFLECT_FACTS`).
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate  # noqa: E402
import knobs  # noqa: E402
from gate import main_selftest_or, meta, off  # noqa: E402
from i18n import M  # noqa: E402


def location(root=None):
    """Absolute path of the history carrier (`REFLECT_HISTORY`)."""
    raw_val = knobs.raw("REFLECT_HISTORY", root)
    rel = raw_val.strip() if raw_val is not None else knobs.REGISTRY["REFLECT_HISTORY"][1]
    if not rel:
        return ""
    return gate.repo_path(rel) if root is None else os.path.join(root, rel)


def surfaces():
    """The scan surfaces the exemption must stay out of: `{knob: [paths]}`."""
    return {
        "REFLECT_DOCS": list(knobs.docs_names()),
        "REFLECT_READMES": list(knobs.readme_names()),
        "REFLECT_QUESTIONS": [knobs.questions_path()],
        "REFLECT_FACTS": [knobs.get("REFLECT_FACTS")],
    }


def _norm(path):
    return os.path.normcase(os.path.realpath(str(path)))


def _entry_overlaps(target, base_root, entry):
    if not str(entry or "").strip():
        return False
    base = _norm(entry if os.path.isabs(entry) else os.path.join(base_root, entry))
    return target == base or target.startswith(base + os.sep) or base.startswith(target + os.sep)


def is_exempt(path, known=None, root=None):
    """Whether `path` lies outside every scan surface (no equality or containment overlap)."""
    base_root = root or gate.GATE_REPO
    target = _norm(path)
    src = known if known is not None else surfaces()
    return not any(_entry_overlaps(target, base_root, entry)
                   for entries in src.values() for entry in entries)


def problems(known=None, path=None):
    """Verify history carrier exists and stays off every scan surface."""
    known = surfaces() if known is None else known
    target = location() if path is None else path
    if not target:
        return []
    out = [] if os.path.exists(target) else [M("history.missing", path=target)]
    if not is_exempt(target, known):
        out.append(M("history.on_scan_surface", path=target))
    return out


def is_disabled():
    """Explicitly blanked (`REFLECT_HISTORY=`) => this repo keeps no history."""
    raw = knobs.raw("REFLECT_HISTORY")
    return raw is not None and not raw.strip()


def run(argv=None):
    """Gate entry: report missing or scanned history."""
    _ = list(sys.argv[1:] if argv is None else argv)
    if is_disabled():
        return off(M("history.off"))
    probs = problems()
    label = os.path.basename(location().rstrip("/\\")) or location()
    return gate.finish(M("history.title"), probs, M("history.ok", path=label))


def _empty_history_ok():
    import tempfile  # noqa: PLC0415
    saved = os.environ.get("REFLECT_HISTORY")
    os.environ["REFLECT_HISTORY"] = ""
    try:
        with tempfile.TemporaryDirectory() as td:
            return (location() == "" and location(td) == ""
                    and is_disabled() and problems() == [])
    finally:
        if saved is None:
            os.environ.pop("REFLECT_HISTORY", None)
        else:
            os.environ["REFLECT_HISTORY"] = saved


def _cases():
    surfaces_a = {"REFLECT_DOCS": ["STATE.md", "PRINCIPLES.md"],
                  "REFLECT_QUESTIONS": ["questions"]}
    repo_dir = "/repo"
    return [
        ("history.exempt_by_default",
         lambda: is_exempt(repo_dir + "/HISTORY.md", surfaces_a, root=repo_dir)),
        ("\u2605 history.declared_as_doc_is_not_exempt",
         lambda: not is_exempt(repo_dir + "/STATE.md", surfaces_a, root=repo_dir)),
        ("\u2605 history.inside_a_scanned_dir_is_not_exempt",
         lambda: not is_exempt(repo_dir + "/questions/HISTORY.md", surfaces_a,
                               root=repo_dir)),
        ("history.prefix_is_not_containment",
         lambda: is_exempt(repo_dir + "/questions-archive/HISTORY.md", surfaces_a,
                           root=repo_dir)),
        ("\u2605 history.folder_overlap_rejected",
         lambda: not is_exempt(repo_dir + "/HISTORY",
                               {"REFLECT_DOCS": [repo_dir + "/HISTORY/01.md"]},
                               root=repo_dir)
         and is_exempt(repo_dir + "/HISTORY",
                       {"REFLECT_DOCS": [repo_dir + "/HISTORY-x/01.md"]},
                       root=repo_dir)),
        ("\u2605 history.missing_is_reported",
         lambda: [p.code for p in problems({}, path="/nonexistent/HISTORY.md")]
         == ["history.missing"]),
        ("history.this_repo_is_exempt",
         lambda: is_disabled() or problems() == []),
        ("★ history.empty_explicit_is_off", _empty_history_ok),
    ]


GATE = meta("History document",
            "the one carrier where prose is allowed: must exist and stay off every scan surface",
            knobs=("REFLECT_HISTORY", "REFLECT_DOCS",
                   "REFLECT_READMES", "REFLECT_QUESTIONS", "REFLECT_FACTS"),
            runs_at="start-of-work",
            off_reason="a repo that keeps no history document states so by "
                       "pointing REFLECT_HISTORY at nothing; the exemption then "
                       "has no subject")


if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "check_history", _cases, run))
