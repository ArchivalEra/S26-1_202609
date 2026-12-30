#!/usr/bin/env python3
"""Minimal per-step `before` / `execute` / `after` hook runner driven by optional `steps.json`.

Contract (zero domain semantics, no recursion, strictly serial, no reverse order):
  - Missing `<repo>/steps.json` => only `{argv, rc?}` is allowed on steps.
  - `<repo>/steps.json` shape: `{"fields": {"<name>": {"before"?: [...], "after"?: [...]}}}`.
    Hook lists contain strictly `{argv, rc?}` primitives (nested custom fields forbidden).
  - Every primitive `{argv, rc?}` outputs `(value, match)` where `match == 0` means matched/pass
    and non-zero / `None` means mismatched/fail.
  - Per step (in `steps.json["fields"]` declaration order; trigger is key-presence only,
    so even `false`/`null` values fire attached hooks):
      1. `before`: serial, stop on first mismatch inside a block. If any field's `before`
         block matches (`0`), skip `execute` and `after` (append empty output).
         Mismatch (incl. crash/exception/timeout) proceeds to `execute` (fail-closed).
      2. `execute`: run `{argv, rc?}`. Its stdout is the ONLY output returned for step
         verification. Mismatch fails loudly and skips `after`.
      3. `after`: serial, stop on first mismatch. Output is NOT mixed into `execute` stdout
         on success; mismatch fails loudly with diagnostic output.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate  # noqa: E402
import i18n  # noqa: E402
import knobs  # noqa: E402
from gate import main_selftest_or, module_meta  # noqa: E402

STEPS_FILE = "steps.json"
STEP_CTX_ENV = "EINFACHT_STEP_CTX"
_RESERVED_FIELDS = frozenset({"argv", "rc"})
_ALLOWED_HOOK_KEYS = frozenset({"before", "after"})


def _read_hook_ctx():
    path = os.environ.get(STEP_CTX_ENV, "").strip()
    if not path:
        raise RuntimeError(f"{STEP_CTX_ENV} is not set (call inside a before/after hook)")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise TypeError(f"{STEP_CTX_ENV} payload is not a JSON object")
    return data


def exec_spec():
    """Shortcut for `before` hooks: return `(argv, expected_rc)` of the target `execute` step."""
    ctx = _read_hook_ctx()
    if "rc" not in ctx:
        raise RuntimeError("exec_spec() is only available inside a before hook")
    return list(ctx["argv"]), int(ctx["rc"])


def exec_result():
    """Shortcut for `after` hooks: return `(argv, stdout)` produced by the target `execute` step."""
    ctx = _read_hook_ctx()
    if "stdout" not in ctx:
        raise RuntimeError("exec_result() is only available inside an after hook")
    return list(ctx["argv"]), str(ctx["stdout"])


@contextlib.contextmanager
def _with_hook_ctx(payload):
    fd, path = tempfile.mkstemp(prefix="einfacht-step-ctx-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        yield {STEP_CTX_ENV: path}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _validate_field_spec(name, spec):
    errs: list[str] = []
    if not isinstance(name, str) or not name.strip():
        return [f"steps.json: invalid_field_name:{name!r}"]
    if name in _RESERVED_FIELDS:
        return [f"steps.json: reserved_field:{name}"]
    if not isinstance(spec, dict) or not spec:
        return [f"steps.json: field {name!r}: must be non-empty object"]
    unknown = sorted(set(spec) - _ALLOWED_HOOK_KEYS, key=str)
    if unknown:
        errs += [f"steps.json: field {name!r}: unknown_hook:{k}" for k in unknown]
    for hk in ("before", "after"):
        if hk not in spec:
            continue
        sub = gate.step_shape_problems(spec[hk])
        if sub:
            errs += [f"steps.json: field {name!r}.{hk}: {e}" for e in sub]
    return errs


def load_config(root=None):
    """Load and validate optional `<repo>/steps.json`; return `(fields_dict_or_None, errors)`."""
    path = os.path.join(knobs.repo_root(root), STEPS_FILE)
    if not os.path.lexists(path):
        return {}, []
    if os.path.islink(path) or not os.path.isfile(path):
        return None, [f"{STEPS_FILE}: not_a_file"]
    data, err = knobs.load_json_dict(path)
    if err is not None or data is None:
        return None, [f"{STEPS_FILE}: invalid_json:{err}"]
    if set(data) != {"fields"} or not isinstance(data.get("fields"), dict):
        return None, [f"{STEPS_FILE}: must contain only object key 'fields'"]
    fields = data["fields"]
    errs: list[str] = []
    for name, spec in fields.items():
        errs += _validate_field_spec(name, spec)
    if errs:
        return None, errs
    return dict(fields), []


def _exec_primitive(step):
    out = {"argv": step["argv"]}
    if "rc" in step:
        out["rc"] = step["rc"]
    return out


def step_shape_problems(steps, *, root=None, config=None):
    """Validate `steps` against `{argv, rc?}` plus fields declared in `<repo>/steps.json`."""
    if config is None:
        fields, cfg_errs = load_config(root)
        if cfg_errs or fields is None:
            return cfg_errs
    else:
        fields = config
    if not isinstance(steps, (list, tuple)) or not steps:
        return ["steps_empty"]
    allowed = _RESERVED_FIELDS | set(fields)
    out: list[str] = []
    for idx, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            out.append(f"step {idx}: not_object")
            continue
        out += [f"step {idx}: unknown_field:{k}" for k in sorted(step, key=str) if k not in allowed]
        sub = gate.step_shape_problems([_exec_primitive({"argv": step.get("argv"), **({"rc": step["rc"]} if "rc" in step else {})})])
        out += [e.replace("step 1:", f"step {idx}:", 1) for e in sub]
    return out


def step_hook_argvs(step, *, root=None, config=None):
    """Collect hook `argv` lists attached to `step` (`(argvs, errors)`)."""
    if config is None:
        fields, cfg_errs = load_config(root)
        if cfg_errs or fields is None:
            return [], cfg_errs
    else:
        fields = config
    out = []
    for name, spec in fields.items():
        if name not in step:
            continue
        for hk in ("before", "after"):
            for item in spec.get(hk, ()):
                out.append(item["argv"])
    return out, []


def _run_hooked_step(step, specs, timeout, *, bump_depth, cwd):
    exec_prim = _exec_primitive(step)
    want_rc = exec_prim.get("rc", 0)
    for spec in specs:
        if "before" not in spec:
            continue
        with _with_hook_ctx({"argv": exec_prim["argv"], "rc": want_rc}) as env_extra:
            b_rc, _b_out = gate.run_steps(
                spec["before"], timeout=timeout, cached=False, bump_depth=bump_depth,
                cwd=cwd, env_extra=env_extra,
            )
        if b_rc == 0:
            return 0, ""
    e_rc, e_out = gate.run_steps(
        [exec_prim], timeout=timeout, cached=False, bump_depth=bump_depth,
        cwd=cwd, env_extra={STEP_CTX_ENV: None},
    )
    if e_rc is None or e_rc != 0:
        return e_rc, e_out
    for spec in specs:
        if "after" not in spec:
            continue
        with _with_hook_ctx({"argv": exec_prim["argv"], "stdout": e_out}) as env_extra:
            a_rc, a_out = gate.run_steps(
                spec["after"], timeout=timeout, cached=False, bump_depth=bump_depth,
                cwd=cwd, env_extra=env_extra,
            )
        if a_rc is None or a_rc != 0:
            parts = [p.rstrip("\n") for p in (e_out, a_out) if p and p.strip()]
            return a_rc, "\n".join(parts)
    return 0, e_out


def run_steps(steps, timeout=None, *, cached=False, bump_depth=True, root=None):
    """Execute structured `steps` sequentially (`before` -> `execute` -> `after`, no reverse order)."""
    fields, cfg_errs = load_config(root)
    if cfg_errs or fields is None:
        return 2, i18n.emit("fatal", "; ".join(cfg_errs))
    shape_errs = step_shape_problems(steps, config=fields)
    if shape_errs:
        return 2, i18n.emit("fatal", "; ".join(shape_errs))
    run_cwd = knobs.repo_root(root) if root is not None else None
    outputs: list[str] = []
    for step in steps:
        specs = [spec for name, spec in fields.items() if name in step]
        if not specs:
            rc, out = gate.run_steps([step], timeout=timeout, cached=cached, bump_depth=bump_depth, cwd=run_cwd)
        else:
            rc, out = _run_hooked_step(step, specs, timeout, bump_depth=bump_depth, cwd=run_cwd)
        if out.strip():
            outputs.append(out.rstrip("\n"))
        if rc is None or rc != 0:
            return rc, "\n".join(outputs)
    return 0, "\n".join(outputs)


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def _case_missing_config_strict():
    with tempfile.TemporaryDirectory() as d:
        fields, errs = load_config(d)
        if fields != {} or errs:
            return False
        if not any("unknown_field:impact" in e for e in step_shape_problems([{"argv": ["python3", "-V"], "impact": True}], root=d)):
            return False
        rc, out = run_steps([{"argv": ["python3", "-c", "print('plain')"]}], root=d)
        return rc == 0 and out.strip() == "plain"


def _case_invalid_config_rejected():
    bad_configs = [
        "{bad",
        [],
        {"extra": {}},
        {"fields": "nope"},
        {"fields": {"": {"before": [{"argv": ["python3", "-V"]}]}}},
        {"fields": {"argv": {"before": [{"argv": ["python3", "-V"]}]}}},
        {"fields": {"rc": {"after": [{"argv": ["python3", "-V"]}]}}},
        {"fields": {"x": {}}},
        {"fields": {"x": {"around": [{"argv": ["python3", "-V"]}]}}},
        {"fields": {"x": {"before": [{"argv": ["python3", "-V"], "nested": True}]}}},
        {"fields": {"x": {"after": [{"argv": ["python3", "-V"], "x": 1}]}}},
        {"fields": {"x": {"before": []}}},
    ]
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, STEPS_FILE)
        for cfg in bad_configs:
            if isinstance(cfg, str):
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(cfg)
            else:
                _write_json(p, cfg)
            fields, errs = load_config(d)
            if fields is not None or not errs:
                return False
            rc, _ = run_steps([{"argv": ["python3", "-c", "print('no')"]}], root=d)
            if rc != 2:
                return False
        return True


def _case_before_match_skips_exec_and_after():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "skipper": {
                    "before": [{"argv": ["python3", "-c", f"open({log!r},'a').write('b\\n'); print('noise')"]}],
                    "after": [{"argv": ["python3", "-c", f"open({log!r},'a').write('a\\n')"]}],
                },
            },
        })
        rc, out = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e1\\n'); print('v1')"], "skipper": True},
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e2\\n'); print('v2')"]},
        ], root=d)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return rc == 0 and out.strip() == "v2" and events == ["b", "e2"]


def _case_before_mismatch_and_crash_run_exec():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "miss": {
                    "before": [
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('b1\\n')"]},
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('b2\\n'); raise RuntimeError('boom')"]},
                    ],
                    "after": [
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('a1\\n'); print('after_noise')"]},
                    ],
                },
            },
        })
        rc, out = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e\\n'); print('real_val')"], "miss": True},
        ], root=d)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return rc == 0 and out.strip() == "real_val" and events == ["b1", "b2", "e", "a1"]


def _case_before_short_circuits_serial_block():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "sc": {
                    "before": [
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('b1\\n'); raise SystemExit(1)"]},
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('b2\\n')"]},
                    ],
                },
            },
        })
        rc, out = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e\\n'); print('ok')"], "sc": True},
        ], root=d)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return rc == 0 and out.strip() == "ok" and events == ["b1", "e"]


def _case_exec_fail_skips_after():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "post": {
                    "after": [{"argv": ["python3", "-c", f"open({log!r},'a').write('a\\n')"]}],
                },
            },
        })
        rc, out = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e\\n'); print('boom'); raise SystemExit(5)"], "post": True},
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e2\\n')"]},
        ], root=d)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return rc == 5 and "boom" in out and events == ["e"]


def _case_declaration_order_no_reverse_and_after_fail():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "first": {
                    "before": [{"argv": ["python3", "-c", f"open({log!r},'a').write('b1\\n'); raise SystemExit(1)"]}],
                    "after": [{"argv": ["python3", "-c", f"open({log!r},'a').write('a1\\n')"]}],
                },
                "second": {
                    "before": [{"argv": ["python3", "-c", f"open({log!r},'a').write('b2\\n'); raise SystemExit(1)"]}],
                    "after": [
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('a2\\n'); print('a2err'); raise SystemExit(9)"]},
                        {"argv": ["python3", "-c", f"open({log!r},'a').write('a3\\n')"]},
                    ],
                },
            },
        })
        # Deliberately pass "second" before "first" on the step to confirm declaration order.
        rc, out = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e\\n'); print('ev')"], "second": 1, "first": 1},
        ], root=d)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return rc == 9 and "a2err" in out and events == ["b1", "b2", "e", "a1", "a2"]


def _case_cached_does_not_bypass_hooks():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "mark": {
                    "before": [{"argv": ["python3", "-c", f"open({log!r},'a').write('b\\n'); raise SystemExit(1)"]}],
                    "after": [{"argv": ["python3", "-c", f"open({log!r},'a').write('a\\n')"]}],
                },
            },
        })
        def _run():
            r1 = run_steps([{"argv": ["python3", "-c", "print('x')"], "mark": True}], cached=True, root=d)
            r2 = run_steps([{"argv": ["python3", "-c", "print('x')"], "mark": True}], cached=True, root=d)
            r3 = gate.run_steps([{"argv": ["python3", "-c", "print('x')"], "mark": True}], cached=True)
            return r1, r2, r3

        (rc1, out1), (rc2, out2), (rc3, _out3) = gate.with_run_cache(_run)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return (rc1 == 0 and out1.strip() == "x"
                and rc2 == 0 and out2.strip() == "x"
                and rc3 == 2
                and events == ["b", "a", "b", "a"])


def _case_timeout_and_root_cwd():
    with tempfile.TemporaryDirectory() as d:
        marker = os.path.join(d, "after.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "t": {"after": [{"argv": ["python3", "-c", f"open({marker!r},'w').write('bad')"]}]},
            },
        })
        t_rc, _t_out = run_steps(
            [{"argv": ["python3", "-c", "import time; time.sleep(5)"], "t": True}],
            timeout=0.3, root=d,
        )
        if t_rc is not None or os.path.exists(marker):
            return False
        with open(os.path.join(d, "rel.txt"), "w", encoding="utf-8") as fh:
            fh.write("in_root")
        rc, out = run_steps(
            [{"argv": ["python3", "-c", "print(open('rel.txt').read())"], "t": False}],
            root=d,
        )
        return rc == 0 and out.strip() == "in_root" and os.path.isfile(marker)


def _case_first_field_skip_stops_second_field():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "a": {
                    "before": [{"argv": ["python3", "-c", f"open({log!r},'a').write('a_b\\n')"]}],
                    "after": [{"argv": ["python3", "-c", f"open({log!r},'a').write('a_a\\n')"]}],
                },
                "b": {
                    "before": [{"argv": ["python3", "-c", f"open({log!r},'a').write('b_b\\n')"]}],
                    "after": [{"argv": ["python3", "-c", f"open({log!r},'a').write('b_a\\n')"]}],
                },
            },
        })
        # 1. Step lists "b" before "a": declaration order runs a.before first, hits 0 (skip),
        #    and MUST stop before checking/running b.before, execute, a.after, or b.after.
        rc1, out1 = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e1\\n'); print('v1')"], "b": True, "a": True},
        ], root=d)
        # 2. Step has only "b": skips "a", runs b.before (0), skips execute and b.after.
        rc2, out2 = run_steps([
            {"argv": ["python3", "-c", f"open({log!r},'a').write('e2\\n'); print('v2')"], "b": True},
        ], root=d)
        with open(log, encoding="utf-8") as fh:
            events = fh.read().splitlines()
        return rc1 == 0 and out1 == "" and rc2 == 0 and out2 == "" and events == ["a_b", "b_b"]


def _make_six_field_cfg(log, before_rcs, after_rcs, *, skip_before=(), skip_after=()):
    fields = {}
    for i in range(1, 7):
        name = f"f{i}"
        spec = {}
        if name not in skip_before:
            rc = before_rcs.get(name, 1)
            spec["before"] = [{"argv": ["python3", "-c", f"open({log!r},'a').write('b{i}\\n'); raise SystemExit({rc})"]}]
        if name not in skip_after:
            rc = after_rcs.get(name, 0)
            spec["after"] = [{"argv": ["python3", "-c", f"open({log!r},'a').write('a{i}\\n'); raise SystemExit({rc})"]}]
        fields[name] = spec
    return {"fields": fields}


def _case_six_fields_all_13_serial_paths():
    all_keys = ("f6", "f4", "f2", "f5", "f3", "f1")
    cases = [
        # (b_rcs, e_code, a_rcs, present, skip_b, skip_a, want_rc, want_out, want_events)
        ({"f1": 0}, "ok", {}, all_keys, (), (), 0, "", ["b1"]),
        ({"f2": 0}, "ok", {}, all_keys, (), (), 0, "", ["b1", "b2"]),
        ({"f3": 0}, "ok", {}, all_keys, (), (), 0, "", ["b1", "b2", "b3"]),
        ({"f6": 0}, "ok", {}, all_keys, (), (), 0, "", ["b1", "b2", "b3", "b4", "b5", "b6"]),
        ({"f4": 0}, "ok", {}, ("f6", "f4", "f2"), (), (), 0, "", ["b2", "b4"]),
        ({}, "fail", {}, all_keys, (), (), 7, "ebad", ["b1", "b2", "b3", "b4", "b5", "b6", "e"]),
        ({}, "timeout", {}, all_keys, (), (), None, "", ["b1", "b2", "b3", "b4", "b5", "b6", "e"]),
        ({}, "ok", {"f1": 3}, all_keys, (), (), 3, "eok", ["b1", "b2", "b3", "b4", "b5", "b6", "e", "a1"]),
        ({}, "ok", {"f3": 4}, all_keys, (), (), 4, "eok", ["b1", "b2", "b3", "b4", "b5", "b6", "e", "a1", "a2", "a3"]),
        ({}, "ok", {"f6": 5}, all_keys, (), (), 5, "eok", ["b1", "b2", "b3", "b4", "b5", "b6", "e", "a1", "a2", "a3", "a4", "a5", "a6"]),
        ({}, "ok", {}, all_keys, (), (), 0, "eok", ["b1", "b2", "b3", "b4", "b5", "b6", "e", "a1", "a2", "a3", "a4", "a5", "a6"]),
        ({"f3": 0}, "ok", {}, all_keys, ("f2", "f4", "f6"), ("f1", "f3", "f5"), 0, "", ["b1", "b3"]),
        ({}, "ok", {"f4": 6}, all_keys, ("f2", "f4", "f6"), ("f1", "f3", "f5"), 6, "eok", ["b1", "b3", "b5", "e", "a2", "a4"]),
    ]
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log.txt")
        cfg_p = os.path.join(d, STEPS_FILE)
        for b_rcs, e_code, a_rcs, present, skip_b, skip_a, want_rc, want_out, want_events in cases:
            if os.path.exists(log):
                os.remove(log)
            _write_json(cfg_p, _make_six_field_cfg(log, b_rcs, a_rcs, skip_before=skip_b, skip_after=skip_a))
            if e_code == "ok":
                ecmd = f"open({log!r},'a').write('e\\n'); print('eok')"
            elif e_code == "fail":
                ecmd = f"open({log!r},'a').write('e\\n'); print('ebad'); raise SystemExit(7)"
            else:
                ecmd = f"import time; open({log!r},'a').write('e\\n'); time.sleep(5)"
            step: dict[str, object] = {"argv": ["python3", "-c", ecmd]}
            for k in present:
                step[k] = True
            rc, out = run_steps([step], timeout=0.4 if e_code == "timeout" else None, root=d)
            with open(log, encoding="utf-8") as fh:
                events = fh.read().splitlines()
            if rc != want_rc or out.strip() != want_out or events != want_events:
                return False
    return True


def _case_hook_ctx_exec_spec_and_result():
    zdir = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as d:
        cap = os.path.join(d, "cap.json")
        before_code = (
            f"import json, os, sys; sys.path.insert(0, {zdir!r}); import steps; "
            "raw = json.load(open(os.environ[steps.STEP_CTX_ENV], encoding='utf-8')); "
            "argv, exp = steps.exec_spec(); "
            "err = False\n"
            "try:\n steps.exec_result()\n"
            "except RuntimeError:\n err = True\n"
            f"json.dump({{'keys': sorted(raw), 'argv': argv, 'exp': exp, "
            f"'ctx_path': os.environ[steps.STEP_CTX_ENV], 'err': err}}, open({cap!r}+'.b', 'w')); "
            "raise SystemExit(1)"
        )
        after_code = (
            f"import json, os, sys; sys.path.insert(0, {zdir!r}); import steps; "
            "raw = json.load(open(os.environ[steps.STEP_CTX_ENV], encoding='utf-8')); "
            "argv, out = steps.exec_result(); "
            "err = False\n"
            "try:\n steps.exec_spec()\n"
            "except RuntimeError:\n err = True\n"
            f"json.dump({{'keys': sorted(raw), 'argv': argv, 'out_len': len(out), "
            f"'ctx_path': os.environ[steps.STEP_CTX_ENV], 'err': err}}, open({cap!r}+'.a', 'w'))"
        )
        exec_code = (
            "import os, sys; "
            f"assert {STEP_CTX_ENV!r} not in os.environ; "
            "sys.stdout.write('Z' * 40000); "
            "raise SystemExit(3)"
        )
        _write_json(os.path.join(d, STEPS_FILE), {
            "fields": {
                "meta": {
                    "before": [{"argv": ["python3", "-c", before_code]}],
                    "after": [{"argv": ["python3", "-c", after_code]}],
                },
            },
        })
        exec_argv = ["python3", "-c", exec_code]
        rc, out = run_steps([{"argv": exec_argv, "rc": 3, "meta": {"tag": "v1"}}], root=d)
        with open(cap + ".b", encoding="utf-8") as fh:
            b_data = json.load(fh)
        with open(cap + ".a", encoding="utf-8") as fh:
            a_data = json.load(fh)
        return (rc == 0 and len(out) == 40000
                and b_data["keys"] == ["argv", "rc"]
                and b_data["argv"] == exec_argv and b_data["exp"] == 3 and b_data["err"] is True
                and a_data["keys"] == ["argv", "stdout"]
                and a_data["argv"] == exec_argv and a_data["out_len"] == 40000 and a_data["err"] is True
                and not os.path.exists(b_data["ctx_path"])
                and not os.path.exists(a_data["ctx_path"]))


def _case_dangling_symlink_rejected():
    if not hasattr(os, "symlink"):
        return True
    with tempfile.TemporaryDirectory() as d:
        os.symlink(os.path.join(d, "missing.json"), os.path.join(d, STEPS_FILE))
        fields, errs = load_config(d)
        return fields is None and any("not_a_file" in e for e in errs)


def _cases():
    return [
        ("steps.missing_config_strict", _case_missing_config_strict),
        ("★ steps.invalid_config_rejected", _case_invalid_config_rejected),
        ("★ steps.before_match_skips_exec_and_after", _case_before_match_skips_exec_and_after),
        ("★ steps.before_mismatch_and_crash_run_exec", _case_before_mismatch_and_crash_run_exec),
        ("★ steps.before_short_circuits_serial_block", _case_before_short_circuits_serial_block),
        ("★ steps.first_field_skip_stops_second_field", _case_first_field_skip_stops_second_field),
        ("★ steps.six_fields_all_13_serial_paths", _case_six_fields_all_13_serial_paths),
        ("★ steps.exec_fail_skips_after", _case_exec_fail_skips_after),
        ("★ steps.declaration_order_no_reverse_and_after_fail", _case_declaration_order_no_reverse_and_after_fail),
        ("★ steps.cached_does_not_bypass_hooks", _case_cached_does_not_bypass_hooks),
        ("★ steps.hook_ctx_exec_spec_and_result", _case_hook_ctx_exec_spec_and_result),
        ("★ steps.timeout_and_root_cwd", _case_timeout_and_root_cwd),
        ("★ steps.dangling_symlink_rejected", _case_dangling_symlink_rejected),
    ]


MODULE = module_meta("steps", "Minimal per-step before/execute/after hook executor driven by steps.json")


if __name__ == "__main__":
    raise SystemExit(main_selftest_or(sys.argv[1:], "steps", _cases, lambda _a: 0))
