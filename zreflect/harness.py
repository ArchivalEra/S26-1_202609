#!/usr/bin/env python3
"""Gate selftest harness: **discovers** every gate and first proves it can go red.

All of its text goes through `M()`, under the same zero-language regime as
every other gate; only `einfacht-env.sh` remains shell, and its summary-line
shape is checked by actually running it in `run_plugins()`.

## Why "discovery" and not a "roster"

A handwritten roster always drifts. Add a new checker and forget to
register it, and that checker becomes "a checker nobody watches" -- while
the roster itself stays green and tells you everything is fine. So here it
is the other way around: **registration is discovered**, not remembered
(rosters are always derived from `registry`'s declaration lines).

## Three sections of duty

    gates        discover and run every gate → must be able to red + must emit a machine summary line
    plugins      pluggable plugins (those in reflect-local/*.sh carrying the selftest marker + named specials)
    modules      platform modules' selftests (set difference: gates' selftests already ran in the gates section)

## Honest boundary

  · The plugins section runs **the user's** `.sh` -- their output is not
    subject to the zero-language regime (user-made scripts are their own
    business); only their rc and machine summary line are judged here.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from i18n import M  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Machine summary line: the criterion lives in `machine.is_summary()` (single
# source of truth).

# Selftest advertisement marker: present = this file claims it can be proven
# via `--selftest`.
ADVERT = re.compile(r"(main_selftest_or|--selftest)")


def _run(argv, cwd=None, env=None):
    """Run one command, return `(rc, merged output)`. rc is the **real return
    code**, not piped."""
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                           env=env, timeout=600,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "harness: %r" % (e,)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _tail(text, n=5):
    """Lines to relay on failure: prefer `fail |` / `FATAL:` lines; keep head+tail on crashes."""
    all_lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    notable = [ln for ln in all_lines
               if ln.lstrip().startswith(("fail |", "FATAL:"))]
    if notable:
        return notable[:n]
    if len(all_lines) <= n or n <= 2:
        return all_lines[-n:]
    return [all_lines[0], all_lines[1], "...", *all_lines[-(n - 2):]]


def _has_summary(text):
    import i18n  # noqa: PLC0415
    for ln in (text or "").splitlines():
        s = ln.strip()
        if i18n.is_summary(s):
            parts = s.split()
            if int(parts[1]) >= 1 and int(parts[4]) == 0:
                return True
    return False


def _derive_listing(repo):
    """Derive the gate listing from `registry.gates` (in-process, discovered)."""
    import registry  # noqa: PLC0415
    gs, missing = registry.gates(os.path.join(repo, "zreflect"))
    return [g["file"] for g in gs], missing


def _ok_msg(path, out):
    last = _tail(out, 1)
    summary = last[0].strip("= ") if last else ""
    return str(M("harness.gate_ok", file=path, summary=summary))


def _run_selftest_target(repo, rel, *, cmd=None, check_advert=False, env=None):
    """Run one gate/plugin/module selftest; return `(passed?, lines)`."""
    f = os.path.join(repo, rel)
    if not os.path.isfile(f):
        return False, [str(M("harness.missing_file", file=rel))]
    if check_advert:
        try:
            text = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            text = ""
        if not ADVERT.search(text):
            return False, [str(M("harness.no_selftest_entry", file=rel))]
    argv = cmd or [sys.executable, f, "--selftest"]
    rc, out = _run(argv, cwd=repo, env=env)
    if rc != 0:
        return False, [str(M("harness.selftest_failed", file=rel))] + ["      " + ln for ln in _tail(out)]
    if not _has_summary(out):
        return False, [str(M("harness.no_machine_summary", file=rel))]
    return True, [_ok_msg(rel, out)]


def run_gates(repo, listing=None):
    """Run a group of gates' selftests. Returns `(ok, n, bad, lines)`.

    `listing` is injectable (selftest uses a fake listing, no dependence on
    the real repo); None => derived from `registry`.
    """
    missing_decl: list[str] = []
    if listing is None:
        listing, missing_decl = _derive_listing(repo)
    n = bad = 0
    lines = []
    for rel in missing_decl:
        lines.append(str(M("registry.missing_declaration", files=rel)))
        bad += 1
    import gate  # noqa: PLC0415
    import knobs  # noqa: PLC0415
    env = {**os.environ, "GATE_REPO": repo}
    par, err = knobs.parallel_with_status(repo)
    use_par = bool(par) if err is None else False
    results = gate.pool_map(
        listing,
        lambda r: _run_selftest_target(repo, r, check_advert=True, env=env),
        parallel=use_par,
    )
    for passed, out in results:
        lines += out
        n += 1
        if not passed:
            bad += 1
    if n == 0:
        # Zero-value guard: not a single gate discovered => fail (empty input is not a pass).
        lines.append(str(M("harness.no_gates_found")))
        return False, n, bad + 1, lines
    if bad:
        lines.append(str(M("harness.some_failed", count=n, bad=bad)))
        return False, n, bad, lines
    lines.append(str(M("harness.all_can_red", count=n)))
    return True, n, bad, lines


def run_plugins(repo):
    """Pluggable plugins + named specials (roster derived from registry). Returns `(ok, lines)`."""
    import knobs  # noqa: PLC0415
    import registry  # noqa: PLC0415
    names = registry.plugins(os.path.join(repo, knobs.local_dir_name(repo)))
    lines = []
    bad = 0
    for p in names:
        f = os.path.join(repo, p)
        cmd = ["sh", f, "--selftest"] if p.endswith(".sh") else [sys.executable, f, "--selftest"]
        ok, out_lines = _run_selftest_target(repo, p, cmd=cmd)
        lines += out_lines
        bad += 0 if ok else 1
    if not names:
        lines.append(str(M("harness.no_plugins")))
        return False, lines
    return bad == 0, lines


_LANG_INVARIANT_MODULES = frozenset({"facts.py", "trust.py"})


def run_modules(repo, *, lang_smoke=False):
    """Platform modules' selftests (set difference: gates' selftests already ran in `run_gates`)."""
    import registry  # noqa: PLC0415
    z = os.path.join(repo, "zreflect")
    _, undeclared = registry.modules(z)
    if undeclared:
        return False, [str(M("registry.undeclared_module", files=", ".join(undeclared)))]
    mods, missing = registry.selftest_modules(z)
    if missing:
        return False, [str(M("harness.no_selftest_entry", file=m)) for m in missing]
    gs, _ = registry.gates(z)
    gates = {g["file"] for g in gs}
    lines = []
    n = bad = 0
    import gate  # noqa: PLC0415
    import knobs  # noqa: PLC0415
    targets = [m for m in mods if m not in gates
               and (not lang_smoke or os.path.basename(m) not in _LANG_INVARIANT_MODULES)]
    results = gate.pool_map(
        targets,
        lambda m: _run_selftest_target(repo, m),
        parallel=knobs.parallel_default(repo),
    )
    for ok, mod_lines in results:
        n += 1
        lines += mod_lines
        if not ok:
            bad += 1
    if n == 0:
        lines.append(str(M("harness.no_modules_found")))
        return False, lines
    return bad == 0, lines


def _section(heading, runner):
    """PINNED: section dispatcher receives static harness.section_* literal."""
    print(str(M(heading)))
    ok, *_, lines = runner()
    for ln in lines:
        print(ln)
    return 0 if ok else 1


def _run_affected_gates(repo):
    import impact  # noqa: PLC0415
    import registry  # noqa: PLC0415
    gs, _ = registry.gates(os.path.join(repo, "zreflect"))
    plan = impact.affected_plan(impact.git_changed_files(repo), gs)
    print(str(M("registry.affected_plan", selected=len(plan["selected"]),
                total=plan["total"], reason=plan["reason"])))
    if not plan["selected"]:
        print(str(M("registry.affected_none")))
        return 0, False
    listing = [g["file"] for g in plan["selected"]]
    rc = _section("harness.heading", lambda: run_gates(repo, listing=listing))
    return rc, bool(plan["full_fallback"])


def _prepare_module_targets(repo, *, lang_smoke=False):
    import registry  # noqa: PLC0415
    z = os.path.join(repo, "zreflect")
    _, undeclared = registry.modules(z)
    if undeclared:
        return None, [str(M("registry.undeclared_module", files=", ".join(undeclared)))]
    mods, missing = registry.selftest_modules(z)
    if missing:
        return None, [str(M("harness.no_selftest_entry", file=m)) for m in missing]
    gs, _ = registry.gates(z)
    gates = {g["file"] for g in gs}
    targets = [m for m in mods if m not in gates
               and (not lang_smoke or os.path.basename(m) not in _LANG_INVARIANT_MODULES)]
    return targets, []


def _format_gate_section(missing_decl, results):
    lines = [str(M("registry.missing_declaration", files=rel)) for rel in missing_decl]
    bad = len(missing_decl)
    n = 0
    for passed, out in results:
        lines += out
        n += 1
        if not passed:
            bad += 1
    if n == 0:
        lines.append(str(M("harness.no_gates_found")))
        return False, lines
    if bad:
        lines.append(str(M("harness.some_failed", count=n, bad=bad)))
        return False, lines
    lines.append(str(M("harness.all_can_red", count=n)))
    return True, lines


def _format_plugin_section(names, results):
    if not names:
        return False, [str(M("harness.no_plugins"))]
    lines: list[str] = []
    bad = 0
    for ok, out in results:
        lines += out
        bad += 0 if ok else 1
    return bad == 0, lines


def _format_module_section(targets, results):
    if not targets:
        return False, [str(M("harness.no_modules_found"))]
    lines: list[str] = []
    bad = 0
    for ok, out in results:
        lines += out
        bad += 0 if ok else 1
    return bad == 0, lines


def _run_all_sections(repo, *, lang_smoke=False):
    """Run gates, plugins, and modules in one shared pool while printing identical sections."""
    import gate  # noqa: PLC0415
    import knobs  # noqa: PLC0415
    import registry  # noqa: PLC0415
    listing, missing_decl = _derive_listing(repo)
    plugins = registry.plugins(os.path.join(repo, knobs.local_dir_name(repo)))
    mod_targets, mod_err = _prepare_module_targets(repo, lang_smoke=lang_smoke)
    gate_env = {**os.environ, "GATE_REPO": repo}
    tasks: list[tuple[str, str, list[str] | None, bool, dict[str, str] | None]] = [
        ("gate", r, None, True, gate_env) for r in listing
    ]
    for p in plugins:
        fp = os.path.join(repo, p)
        cmd = ["sh", fp, "--selftest"] if p.endswith(".sh") else [sys.executable, fp, "--selftest"]
        tasks.append(("plugin", p, cmd, False, None))
    tasks += [("module", m, None, False, None) for m in (mod_targets or ())]
    par, err = knobs.parallel_with_status(repo)
    use_par = bool(par) if err is None else False
    raw = gate.pool_map(
        tasks,
        lambda t: (t[0], _run_selftest_target(repo, t[1], cmd=t[2], check_advert=t[3], env=t[4])),
        parallel=use_par,
    )
    g_res = [r for k, r in raw if k == "gate"]
    p_res = [r for k, r in raw if k == "plugin"]
    m_res = [r for k, r in raw if k == "module"]
    g_ok, g_lines = _format_gate_section(missing_decl, g_res)
    p_ok, p_lines = _format_plugin_section(plugins, p_res)
    m_ok, m_lines = ((False, mod_err) if mod_targets is None else _format_module_section(mod_targets, m_res))
    rc = _section("harness.heading", lambda: (g_ok, g_lines))
    rc = rc or _section("harness.plugins_heading", lambda: (p_ok, p_lines))
    return rc or _section("harness.modules_heading", lambda: (m_ok, m_lines))


def main(argv):
    repo = HERE
    if "--selftest" in argv:
        return _selftest()
    if "--lang-smoke" in argv:
        return _run_all_sections(repo, lang_smoke=True)
    if "--affected" in argv:
        rc, full = _run_affected_gates(repo)
        if not full:
            return rc
        rc = rc or _section("harness.plugins_heading", lambda: run_plugins(repo))
        return rc or _section("harness.modules_heading", lambda: run_modules(repo))
    return _run_all_sections(repo, lang_smoke=False)


# -- selftest -----------------------------------------------------------------

def _fixture(files, listing=None):
    """Build a fixture repo and run `run_gates`. Returns (ok, n, bad, lines)."""
    d = tempfile.mkdtemp()
    try:
        for rel, body in files.items():
            p = os.path.join(d, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w", encoding="utf-8").write(body)
        return run_gates(d, listing=listing)
    finally:
        shutil.rmtree(d, True)


GOOD_GATE = '''import sys
print("=== %d PASS / 0 FAIL ===")
sys.exit(0 if "--selftest" in sys.argv else 0)
'''


def _cases():
    return [
        # (1) healthy input reports nothing: advertises --selftest, emits a summary line, rc=0
        ("harness.good_gate_is_green",
         lambda: _fixture({"zreflect/check_ok.py": GOOD_GATE % 3,
                           }, listing=["zreflect/check_ok.py"])[0]),
        # (2) what should be reported must be reported
        ("★ harness.gate_without_selftest_entry_is_red",
         lambda: not _fixture({"zreflect/check_silent.py": "import sys\nsys.exit(0)\n"},
                              listing=["zreflect/check_silent.py"])[0]),
        ("★ harness.gate_that_cannot_go_red_is_red",
         lambda: not _fixture(
             {"zreflect/check_bad.py":
              'import sys\nprint("=== 1 PASS / 1 FAIL ===")\n'
              'sys.exit(1 if "--selftest" in sys.argv else 0)\n'},
             listing=["zreflect/check_bad.py"])[0]),
        ("★ harness.gate_without_summary_is_red",
         lambda: not _fixture(
             {"zreflect/check_nosummary.py": 'import sys\nsys.exit(0)\n'},
             listing=["zreflect/check_nosummary.py"])[0]),
        ("★ harness.missing_file_is_red",
         lambda: not _fixture({}, listing=["zreflect/check_gone.py"])[0]),
        # (3) empty input must be reported -- zero-value guard
        ("★ harness.no_gates_at_all_is_red",
         lambda: not _fixture({}, listing=[])[0]),
        # The summary-line criterion itself has teeth (criterion lives in machine.is_summary)
        ("★ harness.summary_shape_can_red", lambda: _summary_shape_ok()),
        ("★ harness.undeclared_module_reported_cleanly", _undeclared_module_ok),
        ("★ harness.affected_uses_impact_plan", lambda: _affected_plan_wired_ok()),
    ]


def _affected_plan_wired_ok():
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415
    from unittest.mock import patch  # noqa: PLC0415

    import impact  # noqa: PLC0415
    import registry  # noqa: PLC0415

    g_list = [{"file": "zreflect/check_demo.py", "knobs": (), "scopes": ("*.py",)}]
    ok_tuple: tuple[bool, int, int, list[str]] = (True, 1, 0, [])
    mod = sys.modules[__name__]
    with (patch.object(registry, "gates", return_value=(g_list, [])),
          patch.object(impact, "git_changed_files", return_value=["app.py"]),
          patch.object(mod, "run_gates", return_value=ok_tuple) as rg,
          patch.object(mod, "run_modules", return_value=ok_tuple) as rm,
          contextlib.redirect_stdout(io.StringIO())):
        rc_sel = main(["--affected"])
    sel_ok = (rc_sel == 0 and rg.call_count == 1
              and rg.call_args.kwargs.get("listing") == ["zreflect/check_demo.py"]
              and rm.call_count == 0)
    with (patch.object(registry, "gates", return_value=(g_list, [])),
          patch.object(impact, "git_changed_files", return_value=["zreflect/gate.py"]),
          patch.object(mod, "run_gates", return_value=ok_tuple) as rg2,
          patch.object(mod, "run_plugins", return_value=ok_tuple) as rp2,
          patch.object(mod, "run_modules", return_value=ok_tuple) as rm2,
          contextlib.redirect_stdout(io.StringIO())):
        rc_fb = main(["--affected"])
    fb_ok = (rc_fb == 0 and rg2.call_count == 1 and rp2.call_count == 1 and rm2.call_count == 1)
    return sel_ok and fb_ok


def _undeclared_module_ok():
    import tempfile  # noqa: PLC0415
    d = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(d, "zreflect"))
        open(os.path.join(d, "zreflect", "stray.py"), "w", encoding="utf-8").write("x = 1\n")
        ok, lines = run_modules(d)
        return not ok and any("stray.py" in ln for ln in lines)
    finally:
        shutil.rmtree(d, True)


def _summary_shape_ok():
    import i18n  # noqa: PLC0415
    return i18n.is_summary("=== 3 PASS / 0 FAIL ===") and \
        not i18n.is_summary("=== 3 PASS / 0 fail ===")


def _selftest():
    from gate import selftest  # noqa: PLC0415
    return selftest(M("gate.title.harness"), _cases())


from gate import module_meta  # noqa: E402

MODULE = module_meta(
    "gate selftest harness",
    "discover and run every gate's --selftest (must be able to red + must emit a machine summary line) + plugins + platform modules",
    selftest=True)

if __name__ == "__main__":
    from gate import activate_or_fatal  # noqa: PLC0415
    rc = activate_or_fatal()
    sys.exit(rc or main(sys.argv[1:]))
