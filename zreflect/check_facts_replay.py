#!/usr/bin/env python3
"""Replay gate: run ledger fact and principle steps/commands verbatim with deduplication."""
from __future__ import annotations

import os
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import doc  # noqa: E402
import facts as ledger_mod  # noqa: E402
import gate  # noqa: E402
import i18n  # noqa: E402
import knobs  # noqa: E402
from gate import (  # noqa: E402
    default_timeout,
    fatal,
    finish,
    main_selftest_or,
    meta,
    off,
    quote,
    repo,
    timeout_with_status,
)
from i18n import Catalog, M, bind, load_pack  # noqa: E402

_MAX_DEPTH = 3


def _is_fail_hit(kind, ln):
    return kind in ("fatal", "fail", "down") or (
        kind == "machine_summary" and int(ln.split()[4]) > 0
    )


def _first_hit(hits, predicate):
    for _i, kind, ln in hits:
        if predicate(kind, ln):
            return ln
    return None


def _judge_ok(k, entry, cmd, stdout, out, stats, rule_keys=()):
    if entry.get("kind") == "principle" and k in rule_keys:
        got = stdout.strip()
        if not got:
            out.append(M("replay.principle_said_nothing", key=k, command=cmd))
            return
        hits = i18n.scan(got)
        bad_line = _first_hit(hits, _is_fail_hit)
        if bad_line is not None:
            out.append(M("replay.command_failed", key=k, return_code=0,
                         command=cmd, detail=quote(bad_line[:200], 200)))
            return
        off_line = _first_hit(hits, lambda kind, _ln: kind in ("off", "skip"))
        if off_line is not None:
            out.append(M("replay.principle_is_off", key=k, command=cmd, detail=quote(off_line[:120], 120)))
            return
        stats["ok"] += 1
        return
    expected = str(ledger_mod.value_of(entry))
    if not expected.strip():
        out.append(M("replay.empty_value", key=k))
        return
    if stdout.strip() != expected:
        out.append(M("replay.mismatch", key=k, command=cmd,
                     actual=quote(stdout.strip()), expected=quote(expected)))
        return
    stats["ok"] += 1


def _replay_steps(k, entry, steps, runner, seconds, out, stats, rule_keys=()):
    shape_errs = doc.steps_shape_problems(steps)
    display = doc.format_steps_display(steps) if not shape_errs else str(steps)[:60]
    if shape_errs:
        out.append(M("replay.command_failed", key=k, return_code=2,
                     command=display, detail=quote("; ".join(shape_errs)[:120])))
        return
    stats["attempts"] += 1
    if runner is not None:
        rc, stdout = runner(display)
    else:
        rc, stdout = gate.run_steps(steps, cached=True)
    if rc is None:
        out.append(M("replay.timeout", key=k, seconds=seconds, command=display))
        return
    if rc != 0:
        out.append(M("replay.command_failed", key=k, return_code=rc,
                     command=display, detail=quote(stdout.strip()[-200:], 200)))
        return
    stats["ran"] += 1
    _judge_ok(k, entry, display, stdout, out, stats, rule_keys=rule_keys)


def _replay_one(k, raw_entry, run, seconds, out, stats, rule_keys=(), *, raw_runner=None):
    entry = raw_entry if isinstance(raw_entry, dict) else {"value": raw_entry}
    if entry.get("replay") is False:
        out.append(M("replay.skip_is_gone", key=k))
        return
    if "steps" in entry:
        _replay_steps(k, entry, entry.get("steps"), raw_runner, seconds, out, stats, rule_keys=rule_keys)
        return
    cmd = str(entry.get("cmd") or "").strip()
    if not cmd:
        out.append(M("replay.no_cmd", key=k))
        return
    stats["attempts"] += 1
    rc, stdout = run(cmd)
    if rc is None:
        out.append(M("replay.timeout", key=k, seconds=seconds, command=cmd))
        return
    if rc != 0:
        out.append(M("replay.command_failed", key=k, return_code=rc,
                     command=cmd, detail=quote(stdout.strip()[-200:], 200)))
        return
    stats["ran"] += 1
    _judge_ok(k, entry, cmd, stdout, out, stats, rule_keys=rule_keys)


def _probe_steps(key, entry, raw_runner, seconds, out, stats):
    steps = entry.get("calibrate_steps")
    shape_errs = doc.steps_shape_problems(steps)
    display = doc.format_steps_display(steps) if not shape_errs else str(steps)[:60]
    if shape_errs:
        out.append(M("replay.calibrate_command_failed", key=key, return_code=2, command=display))
        return
    if entry.get("calibrate_expect") is None:
        out.append(M("replay.calibrate_missing_expect", key=key))
        return
    stats["calibrate_attempts"] += 1
    rc, stdout = raw_runner(display) if raw_runner is not None else gate.run_steps(steps, cached=True)
    want = str(entry.get("calibrate_expect"))
    if rc is None:
        out.append(M("replay.calibrate_timeout", key=key, seconds=seconds, command=display))
    elif rc != 0:
        out.append(M("replay.calibrate_command_failed", key=key, return_code=rc, command=display))
    elif stdout.strip() != want:
        out.append(M("replay.calibrate_mismatch", key=key,
                     actual=quote(stdout.strip()), expected=quote(want)))
    else:
        stats["calibrated"] += 1


def _probe_one(key, raw_entry, run, seconds, out, stats, *, raw_runner=None):
    entry = raw_entry if isinstance(raw_entry, dict) else {"value": raw_entry}
    if "calibrate_steps" in entry:
        _probe_steps(key, entry, raw_runner, seconds, out, stats)
        return
    if "calibrate" not in entry:
        return
    probe = str(entry.get("calibrate") or "").strip()
    if not probe or doc.prose_in_exec_problems("facts/%s" % key, "calibrate", probe):
        out.append(M("replay.calibrate_command_failed", key=key, return_code=2, command=probe))
        return
    if entry.get("calibrate_expect") is None:
        out.append(M("replay.calibrate_missing_expect", key=key))
        return
    stats["calibrate_attempts"] += 1
    rc, stdout = run(probe)
    want = str(entry.get("calibrate_expect"))
    if rc is None:
        out.append(M("replay.calibrate_timeout", key=key, seconds=seconds, command=probe))
    elif rc != 0:
        out.append(M("replay.calibrate_command_failed", key=key, return_code=rc, command=probe))
    elif stdout.strip() != want:
        out.append(M("replay.calibrate_mismatch", key=key,
                     actual=quote(stdout.strip()), expected=quote(want)))
    else:
        stats["calibrated"] += 1


def _run_entry_replay(k, raw_entry, run, seconds, rule_keys, runner_is_mock):
    entry = raw_entry if isinstance(raw_entry, dict) else {"value": raw_entry}
    probs: list[i18n.Message] = []
    st = {"ok": 0, "attempts": 0, "ran": 0}
    if "parallel" in entry and not isinstance(entry.get("parallel"), bool):
        probs.append(M("replay.command_failed", key=k, return_code=2,
                       command="parallel", detail=quote(repr(entry.get("parallel"))[:60])))
        return probs, st
    _replay_one(k, entry, run, seconds, probs, st, rule_keys=rule_keys,
                raw_runner=(run if runner_is_mock else None))
    return probs, st


def _run_entry_probe(key, raw_entry, run, seconds, runner_is_mock):
    probs: list[i18n.Message] = []
    st = {"calibrate_attempts": 0, "calibrated": 0}
    _probe_one(key, raw_entry, run, seconds, probs, st, raw_runner=(run if runner_is_mock else None))
    return probs, st


def _entry_par_of(item):
    entry = item[1]
    if isinstance(entry, dict) and isinstance(entry.get("parallel"), bool):
        return entry["parallel"]
    return None


def _run_probes(f, run, seconds, out, stats, *, runner_is_mock=False, default_parallel=None):
    items = [(k, f[k]) for k in sorted(f)]
    results = gate.run_owners(
        items,
        lambda it: _run_entry_probe(it[0], it[1], run, seconds, runner_is_mock),
        parallel_of=_entry_par_of,
        default_parallel=default_parallel,
    )
    for probs, st in results:
        out.extend(probs)
        stats["calibrate_attempts"] += st["calibrate_attempts"]
        stats["calibrated"] += st["calibrated"]


def _dedup_runner(fn):
    seen: dict[str, tuple[int | None, str]] = {}

    def _run(cmd):
        if cmd not in seen:
            seen[cmd] = fn(cmd)
        return seen[cmd]

    return _run


def _replay_body(f, rule_keys, run, *, runner_is_mock=False, default_parallel=None):
    stats: dict[str, Any] = {
        "ok": 0, "attempts": 0, "ran": 0, "calibrate_attempts": 0, "calibrated": 0,
        "problems": [],
    }
    out: list[i18n.Message] = []
    seconds = default_timeout()
    base_par = (False if runner_is_mock else knobs.parallel_default()) if default_parallel is None else default_parallel
    items = [(k, f[k]) for k in sorted(f)]
    results = gate.run_owners(
        items,
        lambda it: _run_entry_replay(it[0], it[1], run, seconds, rule_keys, runner_is_mock),
        parallel_of=_entry_par_of,
        default_parallel=base_par,
    )
    for probs, st in results:
        out.extend(probs)
        stats["ok"] += st["ok"]
        stats["attempts"] += st["attempts"]
        stats["ran"] += st["ran"]
    if stats["attempts"] and stats["ran"] == 0:
        out.append(M("replay.none_ran", attempts=stats["attempts"]))
    _run_probes(f, run, seconds, out, stats, runner_is_mock=runner_is_mock, default_parallel=base_par)
    stats["problems"] = out
    return stats


def replay_all(ledger, runner=None, *, include_principles=False):
    """Replay ledger entries and optionally active rules via unified owner pool."""
    f, rule_keys = ledger_mod.facts_with_principles(ledger, include_principles=include_principles)
    if runner is None:
        depth = gate.trusted_replay_depth()
        if depth < 0 or depth >= _MAX_DEPTH:
            return {"problems": [M("replay.too_deep", depth=depth, limit=_MAX_DEPTH)],
                    "ok": 0, "attempts": 0, "ran": 0, "calibrate_attempts": 0, "calibrated": 0}
    if not f:
        return {"problems": [M("replay.empty_ledger")],
                "ok": 0, "attempts": 0, "ran": 0, "calibrate_attempts": 0, "calibrated": 0}
    if runner is None:
        return gate.with_run_cache(lambda: _replay_body(f, rule_keys, gate.run_cmd_cached))
    return _replay_body(f, rule_keys, _dedup_runner(runner), runner_is_mock=True)


def run(argv):
    _ = argv
    if knobs.flag("REFLECT_REPLAY") is False:
        return off(M("replay.off"))
    _seconds, bad_timeout = timeout_with_status()
    if bad_timeout is not None:
        return fatal(M("replay.bad_timeout", value=bad_timeout))
    name = knobs.get("REFLECT_FACTS")
    p = repo(name)
    if not os.path.exists(p):
        return fatal(M("replay.ledger_missing", name=name))
    import trust  # noqa: PLC0415
    pre_probs = doc.local_rules_problems(repo()) + trust.check_principles_repo(repo()) + trust.check_knobs_anchor(repo())
    if pre_probs:
        return finish(M("replay.title"), pre_probs, M("replay.ok", count=0, calibrated=""))
    r = replay_all(ledger_mod.load_or_fatal(p), include_principles=True)
    ctail = str(M("replay.ok_calibrated", count=r["calibrated"]) if r["calibrated"] else "")
    return finish(M("replay.title"), r["problems"], M("replay.ok", count=r["ok"], calibrated=ctail))


def _selftest_principles_loaded_once():
    from unittest.mock import patch  # noqa: PLC0415

    import trust  # noqa: PLC0415
    name = "principle.only_measured"
    rules = {name: {"value": "rule", "cmd": "rule", "kind": "principle"}}
    with (patch.object(doc, "accepts_principles", return_value=True),
          patch.object(doc, "facts_of_rules", return_value=rules) as load,
          patch.object(doc, "local_rules_problems", return_value=[]),
          patch.object(trust, "check_principles_repo", return_value=[]),
          patch.object(trust, "check_knobs_anchor", return_value=[]),
          patch.object(os.path, "exists", return_value=True),
          patch.object(ledger_mod, "load_or_fatal", return_value={"facts": {}}),
          patch.object(sys.modules[__name__].gate, "run_cmd_cached", return_value=(0, "measured"))):
        return run([]) == 0 and load.call_count == 1


def _selftest_ledger_extracted_once():
    from unittest.mock import patch  # noqa: PLC0415

    import facts  # noqa: PLC0415
    ledger = {"facts": {"n": {"value": 12, "cmd": "c"}}}
    calls: list[str] = []
    real_facts = facts.facts_of

    def count_facts(*a, **k):
        calls.append("facts")
        return real_facts(*a, **k)

    with (patch.object(facts, "facts_of", count_facts),
          patch.object(doc, "accepts_principles", return_value=False)):
        stats = replay_all(ledger, runner=lambda _c: (0, "12"), include_principles=True)
    if stats["problems"] or calls != ["facts"]:
        return False
    calls.clear()
    with patch.object(facts, "facts_of", count_facts):
        stats = replay_all(ledger, runner=lambda _c: (0, "12"))
    return not stats["problems"] and calls == ["facts"]


def _cases():
    led = {"facts": {"n": {"value": 12, "cmd": "c"}}}
    two = {"facts": {"a": {"value": 1, "cmd": "x"}, "b": {"value": 2, "cmd": "y"}}}
    cal = {"facts": {"obj": {"value": "ok", "cmd": "c1", "calibrate": "python3 -c 'print(2)'", "calibrate_expect": "k"}}}
    seen = []
    dup_led = {"facts": {"a": {"value": 1, "cmd": "same"}, "b": {"value": 1, "cmd": "same"}}}

    def trace_run(c):
        seen.append(c)
        return (0, "1")

    pack_lang = i18n.a_pack_lang()
    real_pack = load_pack(pack_lang) if pack_lang else {}

    def hint_has(runner, *anchors):
        if not pack_lang:
            return True
        with bind(Catalog.load(pack_lang, {pack_lang: real_pack})):
            return any(all(a in str(p) for a in anchors)
                       for p in replay_all(led, runner=runner)["problems"])

    none_ran = "replay.none_ran"
    return [
        ("replay.principle_snapshot_loaded_once", _selftest_principles_loaded_once),
        ("★ replay.ledger_extracted_once", _selftest_ledger_extracted_once),
        ("replay.ok_trailing_newline",
         lambda: replay_all(led, runner=lambda c: (0, "12\n"))["problems"] == []),
        ("replay.deduplicates_identical_cmds",
         lambda: replay_all(dup_led, runner=trace_run)["problems"] == [] and len(seen) == 1),
        ("★ replay.mismatch_repair_hint",
         lambda: [p.code for p in replay_all(led, runner=lambda c: (0, "13"))["problems"]]
         == ["replay.mismatch"] and hint_has(lambda c: (0, "13"), "accept-changes", "facts.py")),
        ("★ replay.command_failed",
         lambda: [p.code for p in replay_all(led, runner=lambda c: (1, ""))["problems"]]
         == ["replay.command_failed", none_ran]),
        ("★ replay.timeout_cold_start_hint",
         lambda: [p.code for p in replay_all(led, runner=lambda c: (None, ""))["problems"]]
         == ["replay.timeout", none_ran]
         and hint_has(lambda c: (None, ""), "REFLECT_REPLAY_TIMEOUT")),
        ("★ replay.no_cmd",
         lambda: [p.code for p in replay_all({"facts": {"n": {"value": 1}}}, lambda c: (0, "1"))["problems"]]
         == ["replay.no_cmd"]),
        ("★ replay.empty_ledger",
         lambda: [p.code for p in replay_all({"facts": {}}, lambda c: (0, ""))["problems"]]
         == ["replay.empty_ledger"]),
        ("★ replay.none_ran",
         lambda: [p.code for p in replay_all(two, runner=lambda c: (1, ""))["problems"]][-1]
         == none_ran),
        ("★ replay.skip_is_gone",
         lambda: [p.code for p in replay_all({"facts": {"a": {"value": 1, "cmd": "x", "replay": False}}},
                                             lambda c: (0, "1"))["problems"]] == ["replay.skip_is_gone"]),
        ("replay.calibrate_ok",
         lambda: replay_all(cal, runner=lambda c: (0, "ok") if c == "c1" else (0, "k"))["calibrated"] == 1),
        ("★ replay.calibrate_mismatch",
         lambda: [p.code for p in replay_all(cal, runner=lambda c: (0, "ok") if c == "c1" else (0, "bad"))["problems"]]
         == ["replay.calibrate_mismatch"]),
        ("★ replay.bad_timeout_fatals", lambda: _bad_timeout_fatals_ok()),
        ("★ replay.principle_skip_rejected", lambda: (
            [p.code for p in replay_all(
                {"facts": {"principle.only_measured": {"value": "ok", "cmd": "c", "kind": "principle"}}},
                runner=lambda _c: (0, "SKIP: nope\n"))["problems"]] == ["replay.principle_is_off"])),
        ("★ replay.principle_failure_rows_rejected", lambda: _principle_failure_rows_rejected_ok()),
        ("★ replay.steps_and_calibrate_steps_contract", lambda: (
            replay_all(
                {"facts": {"lit": {"value": "a|b", "steps": [{"argv": ["{python}", "-c", "import sys; print(sys.argv[1])", "a|b"]}],
                                   "calibrate_steps": [{"argv": ["{python}", "-c", "print('k')"]}], "calibrate_expect": "k"}}},
                runner=lambda c: (0, "k") if "print('k')" in c else (0, "a|b"))["calibrated"] == 1
            and [p.code for p in replay_all(
                {"facts": {"lit": {"value": "ok", "steps": [{"argv": ["{python}", "-c", "print('ok')"]}],
                                   "calibrate_steps": [{"argv": ["{python}", "-c", "print('bad')"]}], "calibrate_expect": "k"}}},
                runner=lambda c: (0, "ok") if "ok" in c else (0, "bad"))["problems"]] == ["replay.calibrate_mismatch"])),
    ]


def _principle_failure_rows_rejected_ok():
    led = {"facts": {"principle.only_measured": {"value": "ok", "cmd": "c", "kind": "principle"}}}
    for bad in ("FATAL: boom\n", "fail | broken\n", "DOWN: svc\n", "=== 2 PASS / 1 FAIL ===\n"):
        res = replay_all(led, runner=lambda _c, out=bad: (0, out))
        if res["ok"] != 0 or [p.code for p in res["problems"]] != ["replay.command_failed"]:
            return False
    ok_res = replay_all(led, runner=lambda _c: (0, "=== 2 PASS / 0 FAIL ===\n"))
    return ok_res["ok"] == 1 and ok_res["problems"] == []


def _bad_timeout_fatals_ok():
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415
    saved = os.environ.get("REFLECT_REPLAY_TIMEOUT")
    os.environ["REFLECT_REPLAY_TIMEOUT"] = "abc"
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return run([]) == 2
    finally:
        if saved is None:
            os.environ.pop("REFLECT_REPLAY_TIMEOUT", None)
        else:
            os.environ["REFLECT_REPLAY_TIMEOUT"] = saved


GATE = meta("Replay gate", "ledger fact and principle steps re-run verbatim (bare-value contract: stdout must equal the value)",
            knobs=("REFLECT_FACTS", "REFLECT_QUESTIONS", "REFLECT_REPLAY", "REFLECT_REPLAY_TIMEOUT"),
            scopes=("FACTS.json", "PRINCIPLES.md", "reflect-local/principles.json"),
            name_dependent=True,
            off_reason="closes only when REFLECT_REPLAY=off is explicitly set",
            parallel=False)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], M("gate.title.facts_replay"), _cases, run))
