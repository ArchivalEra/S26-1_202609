#!/usr/bin/env python3
"""User-owned pre-commit hook entry (derived from `zreflect/hook.py.tmpl`).

Replacing `zreflect/` never overwrites this file. Wire it via
`.git/hooks/pre-commit` (preserving any `.einfacht-prev` wrapper):

    python3 <repo>/reflect-local/hook.py "$(git rev-parse --show-toplevel)"
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

_RUN_DIR_ENV = "LOCAL_RUN_DIR"


def _find_repo_root(start: str) -> str:
    cur = start
    while cur and os.path.dirname(cur) != cur:
        if os.path.isdir(os.path.join(cur, "zreflect")):
            return cur
        if os.path.exists(os.path.join(cur, ".git")):
            break
        cur = os.path.dirname(cur)
    return os.path.dirname(start)


def _git(repo: str, *args: str) -> tuple[int, str]:
    cp = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    return cp.returncode, (cp.stdout or "") + (cp.stderr or "")


def _load_knobs(repo: str):
    zdir = os.path.join(repo, "zreflect")
    if zdir not in sys.path:
        sys.path.insert(0, zdir)
    import knobs  # noqa: PLC0415
    return knobs


def _check_unstaged_facts(repo: str, facts_rel: str) -> bool:
    rc, st_out = _git(repo, "status", "--porcelain", "--", facts_rel)
    if rc != 0:
        print(
            f"hook: failed to inspect git status for {facts_rel}\n"
            f"  fix: run `git status -- {facts_rel}` and verify the repository state",
            file=sys.stderr,
        )
        return False
    dirty = any(len(ln) >= 2 and (ln[1] != " " or ln.startswith("??")) for ln in st_out.splitlines())
    if dirty:
        print(
            f"hook: unstaged changes detected in {facts_rel}\n"
            f"  fix: run `git add -- {facts_rel}` (or discard edits with `git checkout -- {facts_rel}`)",
            file=sys.stderr,
        )
        return False
    return True


def _check_partial_staged(repo: str) -> bool:
    rc1, s_out = _git(repo, "diff", "--cached", "--name-only", "-z")
    rc2, u_out = _git(repo, "diff", "--name-only", "-z")
    if rc1 != 0 or rc2 != 0:
        print(
            "hook: git diff failed while checking staged paths\n"
            "  fix: run `git status` and check repository index health",
            file=sys.stderr,
        )
        return False
    partial = sorted({p for p in s_out.split("\0") if p} & {p for p in u_out.split("\0") if p})
    if partial:
        print(
            f"hook: partially staged files: {', '.join(partial)}\n"
            f"  fix: run `git add -- {' '.join(partial)}` to stage all edits, "
            "or `git stash push --keep-index` before committing",
            file=sys.stderr,
        )
        return False
    return True


def _check_staged_hygiene(repo: str) -> bool:
    """Reject unstaged FACTS.json edits and partially staged files."""
    knobs = _load_knobs(repo)
    facts_rel = knobs.get("REFLECT_FACTS", root=repo)
    return _check_unstaged_facts(repo, facts_rel) and _check_partial_staged(repo)


def _check_staged_readmes(repo: str) -> bool:
    """Verify staged commits editing any configured README keep all READMEs in sync."""
    knobs = _load_knobs(repo)
    off = {os.path.basename(x) for x in knobs.get_list("REFLECT_OFF_GATES", repo)}
    if "check_readme_sync.py" in off:
        return True
    readmes = set(knobs.get_list("REFLECT_READMES", repo, empty_means_off=True))
    if len(readmes) < 2:
        return True
    rc, diff_out = _git(repo, "diff", "--cached", "--name-only")
    staged = [ln.strip() for ln in diff_out.splitlines() if ln.strip()]
    if rc != 0 or not (readmes & set(staged)):
        return True
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
        fh.write("\n".join(staged) + "\n")
        tmp_path = fh.name
    try:
        cp = subprocess.run(
            [sys.executable, os.path.join(repo, "zreflect", "check_readme_sync.py"), "--changed", tmp_path],
            cwd=repo, check=False,
        )
        if cp.returncode != 0:
            print(
                "hook: README group out of sync\n"
                "  fix: update all files listed in REFLECT_READMES and stage them together",
                file=sys.stderr,
            )
            return False
        return True
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _render_and_stage_docs(repo: str) -> bool:
    """Refresh machine blocks in STATE.md / PRINCIPLES.md via local JSON renderer and stage them."""
    renderer = os.path.join(repo, "reflect-local", "render_docs.py")
    if not os.path.isfile(renderer):
        return True
    cp = subprocess.run([sys.executable, renderer], cwd=repo, check=False)
    if cp.returncode != 0:
        print(
            "hook: failed to render living docs (STATE.md / PRINCIPLES.md)\n"
            "  fix: run `python3 reflect-local/render_docs.py` directly to inspect the error",
            file=sys.stderr,
        )
        return False
    targets = [p for p in ("STATE.md", "PRINCIPLES.md") if os.path.isfile(os.path.join(repo, p))]
    if not targets:
        return True
    rc, out = _git(repo, "add", "--", *targets)
    if rc != 0:
        print(
            f"hook: failed to stage rendered docs ({', '.join(targets)}): {out.strip()}\n"
            f"  fix: run `git add -- {' '.join(targets)}` and retry",
            file=sys.stderr,
        )
        return False
    return True


def run_commit(repo: str) -> int:
    """Run staged hygiene checks, render living docs, and run `zreflect/harness.py --run-all`."""
    if not os.path.isdir(os.path.join(repo, "zreflect")):
        print(
            f"hook: zreflect/ not found under {repo}\n"
            "  fix: run this hook from a repository containing zreflect/",
            file=sys.stderr,
        )
        return 2
    if not _check_staged_hygiene(repo) or not _check_staged_readmes(repo):
        return 1
    if not _render_and_stage_docs(repo):
        return 1
    with tempfile.TemporaryDirectory(prefix="einfacht-run-", ignore_cleanup_errors=True) as run_dir:
        run_env = dict(os.environ)
        run_env[_RUN_DIR_ENV] = run_dir
        cp = subprocess.run(
            [sys.executable, "-u", os.path.join(repo, "zreflect", "harness.py"), "--run-all"],
            cwd=repo, env=run_env, check=False,
        )
        if cp.returncode != 0:
            print(
                "hook: gate harness failed\n"
                "  fix: inspect the failing gate above (re-run the single gate directly to diagnose) "
                "and re-stage fixes before committing",
                file=sys.stderr,
            )
            return 1
        return 0


def main(argv: list[str]) -> int:
    repo = os.path.abspath(argv[0]) if argv else _find_repo_root(os.path.dirname(os.path.abspath(__file__)))
    return run_commit(repo)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
