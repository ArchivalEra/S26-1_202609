#!/usr/bin/env python3
"""Gate platform: rc contract, zero-trust guards, spec helpers, verbatim command runner, phase executor."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hashlib  # noqa: E402

import i18n  # noqa: E402
import knobs  # noqa: E402

GATE_REPO = os.environ.get("GATE_REPO") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_QUOTED = re.compile(r'"([^"]*)"|(\S+)')
_QUOTED_SPAN = re.compile(r"('[^']*'|\"(?:\\.|[^\"\\])*\")")
_PY_CMD = re.compile(r"(?:^|(?<=[\s;&]))python3?(?=\s)")
_TOOL_REL = re.compile(r"(?<!\w)(zreflect/[A-Za-z_]\w*\.py)")
_NEEDS_QUOTING = re.compile(r"""[\s\\$`"'|&;<>()*?{}\[\]#~]""")


def repo(*parts):
    """Join path segments onto `GATE_REPO`."""
    return os.path.join(GATE_REPO, *parts)


def repo_path(path, root=None):
    """Anchor relative `path` onto `root` (defaults to `GATE_REPO`); pass absolute paths through."""
    base = GATE_REPO if root is None else root
    return path if os.path.isabs(path) else os.path.join(base, path)


def zdir():
    """Return the tool's `zreflect/` directory."""
    return os.path.dirname(os.path.abspath(__file__))


def tool_repo():
    """Return the parent directory of `zreflect/` (where bundled suite assets live)."""
    return os.path.dirname(zdir())


def sha256_file(path):
    """Compute hex SHA-256 of `path` using 1 MiB streaming chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def require_nonempty(name, seq, what=None):
    """Raise `SystemExit(2)` with `FATAL:` message if `seq` is empty; return `list(seq)`."""
    label = i18n.M("gate.input_label") if what is None else what
    items = list(seq)
    if not items:
        fatal_exit(i18n.M("gate.require_nonempty", name=name, what=str(label)))
    return items


def guard_nonempty(name, seq, what=None):
    """RC-returning form of `require_nonempty`: empty prints FATAL to stderr and returns 2."""
    items = list(seq)
    if items:
        return None
    label = what if what is not None else i18n.M("gate.default_input_label")
    return fatal(i18n.M("gate.require_nonempty", name=name, what=str(label)))


def off(notice):
    """Emit `OFF:` marker on stdout and return rc=0."""
    print(i18n.emit("off", notice))
    return 0


def fatal(msg):
    """Emit `FATAL:` marker on stderr and return rc=2."""
    print(i18n.emit("fatal", msg), file=sys.stderr)
    return 2


def fatal_exit(msg):
    """Abort with `FATAL:` SystemExit(2)."""
    print(i18n.emit("fatal", msg), file=sys.stderr)
    raise SystemExit(2)


def py_sources(base):
    """Collect `[(relpath, source)]` for all `.py` files under `base` with forward slashes."""
    out: list[tuple[str, str]] = []
    if not os.path.isdir(base):
        return out
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__", ".git"))
        for n in sorted(filenames):
            if not n.endswith(".py"):
                continue
            p = os.path.join(dirpath, n)
            rel = os.path.relpath(p, base).replace(os.sep, "/")
            try:
                out.append((rel, open(p, encoding="utf-8", errors="replace").read()))
            except OSError:
                continue
    return out


def resolve_spec(argv, default):
    """Resolve spec path (`--spec` > `default`) and return `(path, was_explicit)`."""
    for i, a in enumerate(argv):
        if a == "--spec":
            return (argv[i + 1] if i + 1 < len(argv) else ""), True
        if a.startswith("--spec="):
            return a[len("--spec="):], True
    return default, False


def load_spec(path):
    """Load JSON spec object at `path`; return `(data, error_msg_or_None)`."""
    data, err = knobs.load_json_dict(path)
    if err is not None:
        return None, i18n.M("gate.spec_unreadable", path=path, error=err)
    return data, None


def _resolve_gate_spec_name(argv, knob_name):
    """Resolve `(spec_name, explicit)` with `--spec` > `knobs.raw` > `REGISTRY` default."""
    spec_arg, arg_explicit = resolve_spec(argv, knobs.REGISTRY[knob_name][1])
    if arg_explicit:
        return spec_arg, True
    raw_val = knobs.raw(knob_name)
    if raw_val is not None:
        s = raw_val.strip()
        return (s, True) if s else ("", False)
    return knobs.REGISTRY[knob_name][1], False


def load_gate_spec(argv, knob_name, *, off_msg, missing_msg, broken_msg=None):
    """Shared spec-gate bootstrap: resolve `--spec` > knob > registry default.

    Returns `(spec, spec_name, None)` when ready, or `(None, spec_name, rc)` if handled.
    """
    spec_name, explicit = _resolve_gate_spec_name(argv, knob_name)
    if not spec_name:
        if explicit:
            return None, "", fatal(missing_msg(""))
        return None, "", off(off_msg(""))
    path = repo_path(spec_name)
    if os.path.isdir(path):
        return None, spec_name, fatal(missing_msg(spec_name))
    if not os.path.isfile(path):
        rc = fatal(missing_msg(spec_name)) if explicit else off(off_msg(spec_name))
        return None, spec_name, rc
    spec, err = load_spec(path)
    if err:
        msg = broken_msg(spec_name, err) if broken_msg else err
        return None, spec_name, fatal(msg)
    return spec, spec_name, None


def run_spec_gate(argv, knob_name, *, off_msg, missing_msg,
                  title, judge, ok_msg, check_shape=None):
    """Run a standard spec gate end-to-end (load -> shape -> judge -> emit skips -> finish)."""
    spec, spec_name, rc = load_gate_spec(
        argv, knob_name, off_msg=off_msg, missing_msg=missing_msg,
    )
    if rc is not None:
        return rc
    if check_shape is not None:
        shape_rc = check_shape(spec, spec_name)
        if shape_rc is not None:
            return shape_rc
    problems, skips = judge(spec)
    all_problems = list(problems) + list(skips)
    return finish(title, all_problems, ok_msg(spec))


def finish(name, problems, ok):
    """Report problems to stderr (`rc=1`) or `ok` to stdout (`rc=0`)."""
    if problems:
        print(i18n.M("gate.problems_header", name=name, count=len(problems)), file=sys.stderr)
        for p in problems:
            print("  · " + p, file=sys.stderr)
            forged = getattr(p, "forged", ())
            if forged:
                print("  " + i18n.M("gate.forged_row_neutralised", count=len(forged)),
                      file=sys.stderr)
        return 1
    print(ok)
    return 0


def timeout_with_status():
    """Return `(seconds, raw_bad_value_or_None)` from `REFLECT_REPLAY_TIMEOUT`."""
    val = knobs.raw("REFLECT_REPLAY_TIMEOUT")
    if val is None or not val.strip():
        return 10.0, None
    try:
        return float(val), None
    except ValueError:
        return 10.0, val


def default_timeout():
    """Return float replay timeout in seconds (defaults to 10.0)."""
    return timeout_with_status()[0]


def quote(s, n=60):
    """Truncate and repr-quote command output for diagnostics."""
    return repr(s if len(s) <= n else s[:n] + "...")


def _quote_for_shell(path):
    if not _NEEDS_QUOTING.search(path):
        return path
    if "'" not in path:
        return "'%s'" % path
    return '"%s"' % path.replace('"', '\\"')


def _python_of(cmd):
    interp = _quote_for_shell(sys.executable)
    parts = _QUOTED_SPAN.split(cmd)
    for idx in range(0, len(parts), 2):
        seg = _PY_CMD.sub(lambda _m: interp, parts[idx])
        parts[idx] = _TOOL_REL.sub(lambda m: _quote_for_shell(os.path.join(tool_repo(), m.group(1))), seg)
    return "".join(parts)


def _shell_argv(cmd):
    bash = shutil.which("bash")
    if bash:
        return [bash, "-o", "pipefail", "-c", _python_of(cmd)], "bash"
    if os.name != "nt" and os.path.exists("/bin/sh"):
        return ["/bin/sh", "-c", _python_of(cmd)], "sh"
    return None, "no-shell"


def _windows_argv(cmd):
    return [m.group(1) if m.group(1) is not None else m.group(2)
            for m in _QUOTED.finditer(cmd)]


_PY_TOKENS = frozenset({"python", "python3", "{python}"})
_STEP_TOOL_REL = re.compile(r"zreflect/[A-Za-z_]\w*\.py")


def _single_step_shape_problems(step, index):
    if not isinstance(step, dict):
        return [f"step {index}: not_object"]
    out = []
    argv = step.get("argv")
    if not isinstance(argv, list) or not argv or any(not isinstance(a, str) or not a for a in argv):
        out.append(f"step {index}: argv_bad")
    rc = step.get("rc", 0)
    if isinstance(rc, bool) or not isinstance(rc, int) or not 0 <= rc <= 255:
        out.append(f"step {index}: rc_bad")
    for field in ("contains", "not_contains"):
        val = step.get(field, [])
        items = [val] if isinstance(val, str) else val
        if not isinstance(items, list) or any(not isinstance(x, str) for x in items):
            out.append(f"step {index}: {field}_bad")
    env = step.get("env", {})
    if not isinstance(env, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in env.items()):
        out.append(f"step {index}: env_bad")
    return out


def step_shape_problems(steps):
    """Validate `steps` against the shared `examples.py` step contract (`argv`, `rc`, `contains`, `not_contains`, `env`)."""
    if not isinstance(steps, (list, tuple)) or not steps:
        return ["steps_empty"]
    out: list[str] = []
    for idx, step in enumerate(steps, 1):
        out += _single_step_shape_problems(step, idx)
    return out


def _is_py_token(head):
    return (head in _PY_TOKENS or head == sys.executable
            or os.path.basename(head).lower().startswith("python"))


def _walk_py_argv(argv, py_head, map_tool):
    out = [py_head]
    after_code = False
    for arg in argv[1:]:
        if after_code:
            out.append(arg)
            continue
        if arg in ("-c", "-m"):
            out.append(arg)
            after_code = True
            continue
        norm = arg.replace("\\", "/")
        out.append(map_tool(norm) if _STEP_TOOL_REL.fullmatch(norm) else arg)
    return out


def _resolve_step_argv(argv, *, tool_root=None):
    if argv[0] not in _PY_TOKENS:
        return list(argv)
    base = tool_repo() if tool_root is None else tool_root
    return _walk_py_argv(argv, sys.executable, lambda norm: os.path.join(base, norm))


def _replay_env(env_extra=None, *, bump_depth=True):
    env = dict(os.environ)
    try:
        raw_d = int(os.environ.get("EINFACHT_REPLAY_DEPTH", "0") or 0)
    except ValueError:
        raw_d = 0
    if env_extra:
        env.update(env_extra)
    base_d = max(raw_d, _get_inproc_depth())
    env["EINFACHT_REPLAY_DEPTH"] = str(base_d + (1 if bump_depth else 0))
    return env


def _kill_proc_tree(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       capture_output=True, check=False)
        return
    killpg = getattr(os, "killpg", None)
    sigkill = getattr(signal, "SIGKILL", None)
    if killpg is None or sigkill is None:
        proc.kill()
        return
    try:
        killpg(proc.pid, sigkill)
    except OSError:
        proc.kill()


def _popen_capture(argv, timeout, cwd, env, shell_label):
    kw: dict[str, Any] = {} if os.name == "nt" else {"start_new_session": True}
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, errors="replace", env=env, encoding="utf-8",
                                shell=False, **kw)
    except OSError as e:
        return 127, i18n.emit("fatal", "%s [%s argv=%r]" % (e, shell_label, argv[:2]))
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_proc_tree(proc)
        try:
            proc.communicate(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
        return None, ""
    if proc.returncode != 0 and stderr:
        return proc.returncode, (stdout or "") + stderr
    if stdout is None:
        return proc.returncode, i18n.emit("fatal", "stdout=None rc=%s" % proc.returncode)
    return proc.returncode, stdout


def _step_expect_mismatches(step, out):
    bad: list[tuple[str, str]] = []
    for field, want_present in (("contains", True), ("not_contains", False)):
        val = step.get(field)
        if not val:
            continue
        items = [val] if isinstance(val, str) else val
        for frag in items:
            if (frag in out) != want_present:
                bad.append((field, frag))
    return bad


def _step_expect_mismatch(step, out):
    bad = _step_expect_mismatches(step, out)
    if not bad:
        return None
    field, frag = bad[0]
    return f"{field} mismatch: {frag!r}"


def _is_plain_step(step):
    return (step.get("rc", 0) == 0 and not step.get("env")
            and not step.get("contains") and not step.get("not_contains"))


def _inproc_target(argv, *, allow_inproc=True):
    if (not allow_inproc
            or threading.current_thread() is not threading.main_thread()
            or os.path.abspath(GATE_REPO) != os.path.abspath(tool_repo())):
        return None
    if len(argv) < 2 or not _is_py_token(argv[0]):
        return None
    rel = argv[1].replace("\\", "/")
    if not (_STEP_TOOL_REL.fullmatch(rel) and _is_ro_suite_call(rel, argv[2:])):
        return None
    full = os.path.join(GATE_REPO, rel)
    return (full, argv[2:]) if os.path.isfile(full) else None


def _norm_cache_argv(argv):
    if not argv or not _is_py_token(argv[0]):
        return list(argv)
    return _walk_py_argv(argv, "{python}", lambda norm: norm)


def _argv_cache_spec(argv):
    return "ARGV|" + json.dumps(_norm_cache_argv(argv), separators=(",", ":"))


def _cmd_cache_spec(cmd):
    if not (set(cmd) & _SHELL_META):
        try:
            parts = shlex.split(cmd, posix=(os.name != "nt"))
        except ValueError:
            parts = []
        if parts and _norm_cache_argv(parts)[0] == "{python}":
            return _argv_cache_spec(parts)
    return "CMD|" + cmd


def _bump_cache_stat(name):
    with _MEMO_LOCK:
        if _INPROC_DATA is None:
            return
        stats = _INPROC_DATA.setdefault("cache_stats", {"hits": 0, "misses": 0})
        stats[name] = stats.get(name, 0) + 1


def cache_stats():
    """Return `{hits, misses}` for the active `with_run_cache` scope."""
    with _MEMO_LOCK:
        if _INPROC_DATA is None:
            return {"hits": 0, "misses": 0}
        return dict(_INPROC_DATA.get("cache_stats", {"hits": 0, "misses": 0}))


def _cache_active():
    with _CACHE_MUTEX:
        return _INPROC_CACHE is not None


def _effective_subproc_timeout(timeout, heavy):
    if timeout is not None:
        return timeout
    base = default_timeout()
    return max(base, 30.0) if heavy else base


def _run_cached_slot(key, exec_fn):
    hit, val, ev = _acquire_slot(_CACHE_MUTEX, _INPROC_CACHE, _INFLIGHT, key)
    if hit:
        _bump_cache_stat("hits")
        return val
    if ev is None:
        return exec_fn()
    _bump_cache_stat("misses")
    try:
        res = exec_fn()
        if res[0] is not None:
            with _CACHE_MUTEX:
                if _INPROC_CACHE is not None:
                    _INPROC_CACHE[key] = res
        return res
    finally:
        with _CACHE_MUTEX:
            _INFLIGHT.pop(key, None)
        ev.set()


def _run_argv_cached(argv, timeout, bump_depth, *, allow_inproc=True, cwd=None):
    eff_t = _effective_subproc_timeout(timeout, any(tok in a for a in argv for tok in _HEAVY_TOKENS))
    run_cwd = cwd or GATE_REPO

    def _exec():
        target = _inproc_target(argv, allow_inproc=allow_inproc) if (timeout is None and run_cwd == GATE_REPO) else None
        if target is not None:
            return _run_inproc_script(target[0], target[1], bump_depth=bump_depth)
        return _popen_capture(_resolve_step_argv(argv), eff_t, run_cwd,
                              _replay_env(bump_depth=bump_depth), "exec")

    if not _cache_active():
        return _exec()
    key = _cache_key(_argv_cache_spec(argv), timeout=timeout, repo_dir=run_cwd)
    return _run_cached_slot(key, _exec)


def _run_one_step(step, timeout, resolved_timeout, *, cached=False, bump_depth=True):
    if cached and _is_plain_step(step) and _cache_active():
        return _run_argv_cached(step["argv"], timeout, bump_depth)
    return _popen_capture(_resolve_step_argv(step["argv"]), resolved_timeout, GATE_REPO,
                          _replay_env(step.get("env"), bump_depth=bump_depth), "exec")


def run_steps(steps, timeout=None, *, cached=False, bump_depth=True):
    """Execute structured `steps` sequentially with `shell=False`, stopping on first failure."""
    shape_errs = step_shape_problems(steps)
    if shape_errs:
        return 2, i18n.emit("fatal", "; ".join(shape_errs))
    t = default_timeout() if timeout is None else timeout
    outputs: list[str] = []
    for step in steps:
        rc, out = _run_one_step(step, timeout, t, cached=cached, bump_depth=bump_depth)
        if out.strip():
            outputs.append(out.rstrip("\n"))
        if rc is None:
            return None, "\n".join(outputs)
        want_rc = step.get("rc", 0)
        if rc != want_rc:
            return (rc if rc != 0 else 1), "\n".join(outputs)
        mismatch = _step_expect_mismatch(step, out)
        if mismatch:
            outputs.append(mismatch)
            return 1, "\n".join(outputs)
    return 0, "\n".join(outputs)


def run_cmd(cmd, timeout=None, *, bump_depth=True):
    """Execute `cmd` verbatim in `GATE_REPO`, returning `(returncode_or_None, output)`."""
    t = default_timeout() if timeout is None else timeout
    argv, shell_kind = _shell_argv(cmd)
    if argv is None:
        argv = _windows_argv(_python_of(cmd))
    return _popen_capture(argv, t, GATE_REPO, _replay_env(bump_depth=bump_depth), f"shell={shell_kind}")


def _ps_field(pid, field):
    cmd = ["ps", "-ww", "-o", f"{field}=", "-p", str(pid)] if field == "args" else ["ps", "-o", f"{field}=", "-p", str(pid)]
    try:
        p = subprocess.run(
            cmd,
            capture_output=True, text=True, timeout=2,
            encoding="utf-8", errors="replace",
        )
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _proc_argv(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            raw = fh.read()
        return [a.decode("utf-8", "replace") for a in raw.split(b"\x00") if a]
    except OSError:
        if sys.platform != "darwin":
            return []
    raw_ps = _ps_field(pid, "args")
    if not raw_ps:
        return []
    try:
        return shlex.split(raw_ps)
    except ValueError:
        return raw_ps.split()


def _proc_ppid(pid):
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
        tail = raw[raw.rfind(")") + 2:].split()
        return int(tail[1]) if len(tail) > 1 else 0
    except (OSError, ValueError):
        if sys.platform != "darwin":
            return 0
    raw_ps = _ps_field(pid, "ppid")
    try:
        return int(raw_ps) if raw_ps else 0
    except ValueError:
        return 0


def _is_suite_argv(argv):
    if len(argv) < 2:
        return False
    script = argv[1]
    if not script or script.startswith("-") or not os.path.isfile(script):
        return False
    real_s = os.path.realpath(script)
    roots = (os.path.realpath(zdir()) + os.sep, os.path.realpath(os.path.join(tool_repo(), "reflect-local")) + os.sep)
    return real_s.startswith(roots)


def has_suite_ancestor(only_pid=None):
    """Return True iff an ancestor process (>0 hops above current PID) runs a real suite script."""
    pid = os.getppid()
    for _ in range(32):
        if pid <= 1:
            return False
        if _is_suite_argv(_proc_argv(pid)) and (only_pid is None or pid == only_pid):
            return True
        nxt = _proc_ppid(pid)
        if nxt <= 0 or nxt == pid:
            return False
        pid = nxt
    return False


def _get_inproc_depth():
    return getattr(_DEPTH_TLS, "depth", 0)


def _set_inproc_depth(depth):
    _DEPTH_TLS.depth = depth


def trusted_replay_depth():
    """Return replay depth from in-process execution or a verified live suite ancestor."""
    try:
        depth = int(os.environ.get("EINFACHT_REPLAY_DEPTH", "0") or 0)
    except ValueError:
        depth = 0
    env_depth = depth if (depth > 0 and has_suite_ancestor()) else 0
    return max(_get_inproc_depth(), env_depth)


_INPROC_CACHE: dict[str, tuple[int | None, str]] | None = None
_INPROC_DATA: dict[str, Any] | None = None
_CACHE_REFS = 0
_DEPTH_TLS = threading.local()
_INPROC_LOCK = threading.RLock()
_CACHE_MUTEX = threading.Lock()
_MEMO_LOCK = threading.RLock()
_MEMO_INFLIGHT: dict[str, threading.Event] = {}
_INFLIGHT: dict[str, threading.Event] = {}
_POOL_BUDGET = max(1, os.cpu_count() or 4)
_POOL_SEM = threading.BoundedSemaphore(_POOL_BUDGET)
_RO_REGISTRY_ARGS = (["--run", "commit"], ["--run", "commit", "--all"],
                     ["--gates"], ["--all-runnable"], ["--affected-plan"])
_SHELL_META = frozenset("&|;><$`\n")
_HEAVY_TOKENS = ("--selftest", "harness.py", "examples.py", "-m mypy")
_GATE_DECL_RE = re.compile(r"^GATE\s*=\s*(?:gate\.)?meta\(", re.M)


def with_run_cache(fn):
    """Run `fn()` with a refcounted thread-safe single-invocation in-process cache."""
    global _INPROC_CACHE, _INPROC_DATA, _CACHE_REFS
    with _CACHE_MUTEX:
        if _CACHE_REFS == 0:
            _INPROC_CACHE = {}
            _INPROC_DATA = {}
        _CACHE_REFS += 1
    try:
        return fn()
    finally:
        with _CACHE_MUTEX:
            _CACHE_REFS -= 1
            if _CACHE_REFS == 0:
                _INPROC_CACHE = None
                _INPROC_DATA = None


def _acquire_slot(lock, store, inflight, key):
    while True:
        with lock:
            if store is None:
                return False, None, None
            if key in store:
                return True, store[key], None
            ev = inflight.get(key)
            if ev is None:
                ev = threading.Event()
                inflight[key] = ev
                return False, None, ev
        ev.wait()


def inproc_memo(key, fn):
    """Memoize zero-arg `fn()` in `_INPROC_DATA` without holding `_MEMO_LOCK` during `fn()`."""
    hit, val, ev = _acquire_slot(_MEMO_LOCK, _INPROC_DATA, _MEMO_INFLIGHT, key)
    if hit:
        return val
    if ev is None:
        return fn()
    try:
        val = fn()
        with _MEMO_LOCK:
            if _INPROC_DATA is not None:
                _INPROC_DATA[key] = val
        return val
    finally:
        with _MEMO_LOCK:
            _MEMO_INFLIGHT.pop(key, None)
        ev.set()


def _sealed_files(root, zdir_p=None):
    zd = zdir_p or zdir()
    rt = os.path.realpath(root or tool_repo())
    seal_p = os.path.join(zd, "SEAL.json")

    def _load():
        data, err = knobs.load_json_dict(seal_p)
        if err is not None or data is None:
            return ()
        files = data.get("files")
        if not isinstance(files, dict):
            return ()
        return frozenset(os.path.realpath(os.path.join(rt, rel)) for rel in files)

    return inproc_memo(f"sealed_files|{rt}|{os.path.realpath(seal_p)}", _load)


def is_gate_file(path):
    """True iff `.py` file declares `GATE = meta(...)`."""
    if not os.path.isfile(path) or not path.endswith(".py"):
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return bool(_GATE_DECL_RE.search(fh.read()))
    except OSError:
        return False


def _is_ro_suite_call(rel, extra):
    full = os.path.join(GATE_REPO, rel)
    if os.path.realpath(full) not in _sealed_files(GATE_REPO, zdir()):
        return False
    base = os.path.basename(rel)
    if extra == ["--selftest"]:
        return base not in ("harness.py", "examples.py", "facts.py")
    if not extra:
        return is_gate_file(full)
    if base == "check_questions.py" and extra == ["--affected"]:
        return True
    if base == "facts.py":
        return extra[:1] in (["--check"], ["--count"])
    if base == "trust.py":
        return extra == ["--verify-seal"]
    return base == "registry.py" and extra in _RO_REGISTRY_ARGS


def _exit_code_value(code):
    if isinstance(code, int):
        return code
    return 1 if code else 0


def _exec_inproc_target(script_path, extra_args):
    import runpy  # noqa: PLC0415
    old_argv = sys.argv
    sys.argv = [script_path, *extra_args]
    try:
        runpy.run_path(script_path, run_name="__main__")
        return 0
    except SystemExit as exc:
        return _exit_code_value(exc.code)
    finally:
        sys.argv = old_argv


def _run_inproc_script(script_path, extra_args, bump_depth=True):
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415
    with _INPROC_LOCK:
        prev_depth = _get_inproc_depth()
        if bump_depth:
            _set_inproc_depth(prev_depth + 1)
        try:
            buf = io.StringIO()
            with i18n.bind(i18n.current()), contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = _exec_inproc_target(script_path, extra_args)
            return rc, buf.getvalue()
        finally:
            _set_inproc_depth(prev_depth)


def _cache_key(cmd, *, timeout=None, repo_dir=None):
    depth_sensitive = any(s in cmd for s in ("check_questions", "registry.py"))
    d = trusted_replay_depth() if depth_sensitive else 0
    r_env = tuple(sorted((k, v) for k, v in os.environ.items() if k.startswith("REFLECT_")))
    return "%s|%s|%r|t=%r|%s" % (os.path.abspath(repo_dir or GATE_REPO), d, r_env, timeout, cmd)


def run_cmd_cached(cmd, timeout=None, bump_depth=True):
    """Run `cmd`, sharing results only within the current process's `with_run_cache` scope."""
    if not _cache_active():
        return run_cmd(cmd, timeout=timeout, bump_depth=bump_depth)
    spec = _cmd_cache_spec(cmd)
    key = _cache_key(spec, timeout=timeout)

    def _exec():
        parts = []
        if not (set(cmd) & _SHELL_META):
            try:
                parts = shlex.split(cmd, posix=(os.name != "nt"))
            except ValueError:
                parts = []
        target = _inproc_target(parts) if (timeout is None and parts) else None
        if target is not None:
            return _run_inproc_script(target[0], target[1], bump_depth=bump_depth)
        eff_t = _effective_subproc_timeout(timeout, any(tok in cmd for tok in _HEAVY_TOKENS))
        return run_cmd(cmd, timeout=eff_t, bump_depth=bump_depth)

    return _run_cached_slot(key, _exec)


def resolve_parallel(local_val, default_val=None):
    """Resolve `Local > Global` parallel preference (`bool` or `None`)."""
    if isinstance(local_val, bool):
        return local_val
    if isinstance(default_val, bool):
        return default_val
    return knobs.parallel_default()


def _run_with_budget(fn, item):
    with _POOL_SEM:
        return fn(item)


def pool_map(items, fn, *, parallel=None):
    """Run `fn(item)` sequentially or via the shared global concurrency budget, preserving order."""
    seq = list(items)
    if not seq:
        return []
    use_par = resolve_parallel(None, parallel) if parallel is None or isinstance(parallel, bool) else bool(parallel)
    if not use_par or len(seq) <= 1:
        return [fn(item) for item in seq]
    import concurrent.futures  # noqa: PLC0415
    workers = min(_POOL_BUDGET, len(seq))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_run_with_budget, fn, item) for item in seq]
        return [fut.result() for fut in futs]


def run_owners(items, fn, *, parallel_of=None, default_parallel=None):
    """Execute same-type owners: `serial_group` first one-by-one, then `parallel_group`, preserving order."""
    seq = list(items)
    if not seq:
        return []
    base = default_parallel if isinstance(default_parallel, bool) else knobs.parallel_default()
    serial_idx, par_idx = [], []
    for idx, item in enumerate(seq):
        local = parallel_of(item) if parallel_of is not None else None
        if resolve_parallel(local, base):
            par_idx.append(idx)
        else:
            serial_idx.append(idx)
    out: list[Any] = [None] * len(seq)
    for idx in serial_idx:
        out[idx] = fn(seq[idx])
    if par_idx:
        par_res = pool_map([seq[i] for i in par_idx], fn, parallel=True)
        for idx, res in zip(par_idx, par_res, strict=True):
            out[idx] = res
    return out


def meta(name, desc, knobs=(), name_dependent=False, runs_at="commit", off_reason=None, scopes=(), parallel=None):
    """Gate declaration dict parsed by `registry.gates()`."""
    if parallel is not None and not isinstance(parallel, bool):
        raise ValueError(f"parallel must be bool or None, got {parallel!r}")
    return {
        "name": name, "desc": desc, "knobs": tuple(knobs),
        "name_dependent": bool(name_dependent),
        "runs_at": str(runs_at),
        "off_reason": (None if off_reason is None else str(off_reason)),
        "scopes": tuple(scopes),
        "parallel": parallel,
    }


def module_meta(name, desc, selftest=True):
    """Module declaration dict parsed by `registry.modules()`."""
    return {"name": name, "desc": desc, "selftest": bool(selftest)}


def exit_code_of(fn):
    """Run `fn()` and return `SystemExit.code` if raised, else `None`."""
    try:
        fn()
    except SystemExit as exc:
        return exc.code
    return None


def raises(fn):
    """Return True if `fn()` raises `SystemExit`."""
    try:
        fn()
    except SystemExit:
        return True
    return False


def _run_selftest_case(label, fn):
    try:
        passed, failure = bool(fn()), None
    except SystemExit as e:
        passed, failure = False, i18n.M("gate.case_unexpected_systemexit", label=label, error=e)
    except Exception as e:                           # noqa: BLE001
        passed, failure = False, i18n.M("gate.case_raised", label=label, error=e)
    if failure is not None:
        print(i18n.emit("fail", failure))
        return 1
    print(i18n.emit("pass" if passed else "fail", label))
    return 0 if passed else 1


def selftest(name, cases):
    """Execute `(label, callable)` cases and print summary."""
    if not cases:
        fatal_exit(i18n.M("gate.selftest_empty_cases", name=name))
    bad = sum(_run_selftest_case(label, fn) for label, fn in cases)
    print(i18n.emit_summary(len(cases) - bad, bad))
    return 1 if bad else 0


def _force_utf8_streams():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                continue


def activate_or_fatal():
    """Configure UTF-8 stdio and activate language pack (rc=0 ok, rc=2 FATAL)."""
    _force_utf8_streams()
    try:
        i18n.activate()
    except Exception as e:                               # noqa: BLE001
        print(i18n.emit("fatal", i18n.M("gate.pack_assembly_failed", error=e)), file=sys.stderr)
        return 2
    cfg_probs = knobs.config_problems()
    if cfg_probs:
        for p in cfg_probs:
            print(i18n.emit("fatal", p), file=sys.stderr)
        return 2
    return 0


def main_selftest_or(args, name, cases, run):
    """Standard gate entrypoint: activate language pack, dispatch `--selftest` or `run(args)`."""
    rc = activate_or_fatal()
    if rc:
        return rc
    if "--selftest" in args:
        return selftest(name, cases() if callable(cases) else cases)
    return run([a for a in args if a != "--selftest"])


def default_runner(f, repo_root=None):
    """Execute gate file `f` in `repo_root or GATE_REPO`; cache sealed & local gates in-run."""
    root = repo_root or GATE_REPO
    full = f if os.path.isabs(f) else os.path.join(root, f)
    rel = os.path.relpath(full, root).replace("\\", "/")
    if _cache_active() and rel.endswith(".py") and os.path.isfile(full):
        in_sealed = (
            os.path.abspath(root) == os.path.abspath(tool_repo())
            and os.path.realpath(full).startswith(os.path.realpath(zdir()) + os.sep)
            and os.path.realpath(full) in _sealed_files(root, zdir())
        )
        local_dir = knobs.local_dir_name(root) + "/"
        if in_sealed or rel.startswith(local_dir):
            bump = os.path.basename(full) == "check_questions.py" and trusted_replay_depth() == 0
            return _run_argv_cached([sys.executable, rel], None, bump, allow_inproc=in_sealed, cwd=root)
    p = subprocess.run([sys.executable, f], capture_output=True, text=True,
                       cwd=root, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _record_ok_gate(res, f, out):
    text = out or ""
    if any(k == "skip" for _i, k, _ln in i18n.scan(text)):
        res["skipped"] += 1
        res["skip_list"].append(f)
        res["fail_out"][f] = text
        return
    first_ln = next((ln for ln in text.splitlines() if ln.strip()), "")
    scanned = i18n.scan(first_ln)
    if scanned and scanned[0][1] == "off":
        res["off"] += 1
        res["off_list"].append(f)
    else:
        res["ran"] += 1


def _record_gate_result(res, f, rc, out):
    if rc is None:
        res["error"] += 1
        res["error_list"].append(f)
        res["fail_out"][f] = out or i18n.emit("fatal", f"timeout: {f}")
        return
    if rc == 0:
        _record_ok_gate(res, f, out)
        return
    if rc == 2:
        bucket, lst = "fatal", "fatal_list"
    elif rc < 0 or rc > 2:
        bucket, lst = "error", "error_list"
    else:
        bucket, lst = "failed", "fail_list"
    res[bucket] += 1
    res[lst].append(f)
    res["fail_out"][f] = out or ""


def run_phase(phase, gates, runner=None, repo_root=None, *, default_parallel=None):
    """Run phase gates via unified owner pool (`Local > Global`, `serial_group` then `parallel_group`)."""
    run = runner or (lambda f: default_runner(f, repo_root))
    res: dict[str, Any] = {
        "ran": 0, "off": 0, "skipped": 0, "failed": 0, "fatal": 0, "error": 0,
        "off_list": [], "skip_list": [], "fail_list": [], "fatal_list": [],
        "error_list": [], "fail_out": {},
    }
    selected = []
    for item in gates:
        if isinstance(item, dict) and item.get("runs_at") not in (None, phase):
            continue
        selected.append(item)
    base = default_parallel if isinstance(default_parallel, bool) else knobs.parallel_default(repo_root)

    def _file_of(item):
        return item["file"] if isinstance(item, dict) else item

    def _par_of(item):
        return item.get("parallel") if isinstance(item, dict) else None

    outputs = run_owners(selected, lambda it: run(_file_of(it)), parallel_of=_par_of, default_parallel=base)
    for item, (rc, out) in zip(selected, outputs, strict=True):
        _record_gate_result(res, _file_of(item), rc, out)
    return res


def _case_detached_replay_depth():
    import tempfile  # noqa: PLC0415
    import time as _time  # noqa: PLC0415
    if _is_suite_argv(["zreflect/fake", "-c", "pass"]) or _is_suite_argv(["python3", "-c", "# zreflect/"]):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        out_f = os.path.join(tmp, "depth.txt")
        tmp_f = os.path.join(tmp, "depth.tmp")
        child = (
            "import os, sys, time; lpid = int(sys.argv[1])\n"
            "for _ in range(100):\n"
            "    if os.name == 'nt' or os.getppid() != lpid:\n        break\n"
            "    time.sleep(0.01)\n"
            f"sys.path.insert(0, {zdir()!r}); import gate\n"
            f"with open({tmp_f!r}, 'w', encoding='ascii') as fh:\n"
            "    fh.write(str(gate.trusted_replay_depth()))\n"
            f"os.replace({tmp_f!r}, {out_f!r})\n"
        )
        launcher = (
            f"import os, subprocess, sys\n"
            f"subprocess.Popen([sys.executable, '-c', {child!r}, str(os.getpid())], "
            f"stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        )
        subprocess.run([sys.executable, "-c", launcher], env={**os.environ, "EINFACHT_REPLAY_DEPTH": "2"}, check=True)
        for _ in range(100):
            if os.path.isfile(out_f):
                return open(out_f, encoding="ascii").read().strip() == "0"
            _time.sleep(0.03)
        return False


def _case_inproc_selftest_and_hmac():
    import tempfile  # noqa: PLC0415
    rc_ok, out_ok = _run_inproc_script(os.path.join(zdir(), "check_secrets.py"), ["--selftest"], bump_depth=False)
    if rc_ok != 0 or "PASS |" not in out_ok:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        bad_py = os.path.join(tmp, "bad_selftest.py")
        with open(bad_py, "w", encoding="utf-8") as fh:
            fh.write("import sys\nprint('FAIL | red')\nsys.exit(1)\n")
        rc_bad, out_bad = _run_inproc_script(bad_py, ["--selftest"], bump_depth=False)
        if rc_bad != 1 or "FAIL | red" not in out_bad:
            return False

    def _inner():
        a = run_cmd_cached("echo inproc_once")
        b = run_cmd_cached("echo inproc_once")
        n = 0

        def _bump():
            nonlocal n
            n += 1
            return n

        return a == (0, "inproc_once\n") and a == b and inproc_memo("k", _bump) == 1 and inproc_memo("k", _bump) == 1

    return with_run_cache(_inner)


def _case_python_of_quoted():
    orig_tool_repo = globals()["tool_repo"]
    globals()["tool_repo"] = lambda: "/tmp/dir with space"
    try:
        out = _python_of("python3 -c \"print('zreflect/gate.py')\" && python3 zreflect/facts.py")
        expected = "'%s'" % os.path.join("/tmp/dir with space", "zreflect/facts.py")
        return (
            "\"print('zreflect/gate.py')\"" in out
            and expected in out
            and _python_of('python3 -c \'open("zreflect/gate.py")\'').endswith('\'open("zreflect/gate.py")\'')
        )
    finally:
        globals()["tool_repo"] = orig_tool_repo


def _case_darwin_proc_fallback():
    orig_plat, orig_run = sys.platform, subprocess.run
    seen: list[list[str]] = []

    def _fake_run(cmd, **_kw):
        seen.append(cmd)
        out = "  python3 zreflect/registry.py --run commit\n" if "args=" in cmd else "  42 \n"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    sys.platform = "darwin"
    subprocess.run = _fake_run  # type: ignore[assignment]
    try:
        return (
            _proc_argv(-1) == ["python3", "zreflect/registry.py", "--run", "commit"]
            and _proc_ppid(-1) == 42
            and ["-ww" in c for c in seen] == [True, False]
            and ("-o" in seen[0] and "args=" in seen[0] and "ppid=" in seen[1])
        )
    finally:
        sys.platform = orig_plat
        subprocess.run = orig_run


def _case_run_steps_contract():
    r_py = _resolve_step_argv(["{python}", "zreflect/facts.py", "--check"])
    r_nonpy = _resolve_step_argv(["echo", "zreflect/facts.py"])
    r_data = _resolve_step_argv(["{python}", "-c", "print(1)", "zreflect/facts.py"])
    if (r_py[0] != sys.executable or not os.path.isabs(r_py[1])
            or r_nonpy != ["echo", "zreflect/facts.py"]
            or r_data[3] != "zreflect/facts.py"):
        return False
    old_d = os.environ.get("EINFACHT_REPLAY_DEPTH")
    os.environ["EINFACHT_REPLAY_DEPTH"] = "5"
    try:
        if (_replay_env({"EINFACHT_REPLAY_DEPTH": "0"})["EINFACHT_REPLAY_DEPTH"] != "6"
                or _replay_env({"EINFACHT_REPLAY_DEPTH": "0"}, bump_depth=False)["EINFACHT_REPLAY_DEPTH"] != "5"):
            return False
    finally:
        if old_d is None:
            os.environ.pop("EINFACHT_REPLAY_DEPTH", None)
        else:
            os.environ["EINFACHT_REPLAY_DEPTH"] = old_d
    if _cache_key("CMD|ARGV|x") == _cache_key("ARGV|x"):
        return False
    rc_lit, out_lit = run_steps([{"argv": ["{python}", "-c", "import sys; print(sys.argv[1])", "a|b;c"]}])
    if rc_lit != 0 or out_lit.strip() != "a|b;c":
        return False
    rc_multi, out_multi = run_steps([
        {"argv": ["{python}", "-c", "print('one')"]},
        {"argv": ["{python}", "-c", "import os; print(os.environ['X_STEP'])"], "env": {"X_STEP": "two"}, "contains": "two"},
    ])
    if rc_multi != 0 or out_multi.splitlines() != ["one", "two"]:
        return False
    rc_stop, out_stop = run_steps([
        {"argv": ["{python}", "-c", "print('bad'); raise SystemExit(7)"]},
        {"argv": ["{python}", "-c", "print('should_not_run')"]},
    ])
    return rc_stop == 7 and "should_not_run" not in out_stop and "bad" in out_stop


def _case_unified_cache_no_rerun():
    def _run():
        r1 = run_cmd_cached("python3 zreflect/check_secrets.py --selftest", bump_depth=False)
        r2 = run_steps([{"argv": ["{python}", "zreflect/check_secrets.py", "--selftest"]}],
                       cached=True, bump_depth=False)
        r3 = run_steps([{"argv": [sys.executable, "zreflect/check_secrets.py", "--selftest"]}],
                       cached=True, bump_depth=False)
        st = cache_stats()
        return (r1[0] == 0 and r2[0] == 0 and r3[0] == 0
                and r2[1] == r1[1].rstrip("\n") and r3[1] == r2[1]
                and st["misses"] == 1 and st["hits"] == 2)
    return with_run_cache(_run)


def _case_local_gates_follow_local_over_global():
    lock = threading.Lock()
    active = 0
    serial_overlap = False
    log: list[str] = []
    bar = threading.Barrier(2, timeout=5)
    gates = [
        {"file": "reflect-local/check_s.py", "runs_at": "commit", "parallel": False},
        {"file": "reflect-local/check_a.py", "runs_at": "commit"},
        {"file": "zreflect/check_c.py", "runs_at": "commit"},
    ]

    def _run(f):
        nonlocal active, serial_overlap
        with lock:
            if f.endswith("check_s.py") and active > 0:
                serial_overlap = True
            active += 1
            log.append(f"start:{f}")
        try:
            if not f.endswith("check_s.py"):
                bar.wait()
            return 0, ""
        finally:
            with lock:
                active -= 1
                log.append(f"end:{f}")

    ph = run_phase("commit", gates, runner=_run, default_parallel=True)
    return (
        ph["ran"] == 3
        and not serial_overlap
        and log.index("end:reflect-local/check_s.py") < log.index("start:reflect-local/check_a.py")
        and log.index("end:reflect-local/check_s.py") < log.index("start:zreflect/check_c.py")
    )


def _case_run_owners_and_concurrency():
    # Verify Local > Global 6-row truth table
    rows = [
        (True, None, True), (True, True, True), (True, False, False),
        (False, None, False), (False, False, False), (False, True, True),
    ]
    if any(resolve_parallel(loc, glob) is not want for glob, loc, want in rows):
        return False
    # Verify serial_group finishes before parallel_group begins, and order is preserved
    log: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2, timeout=5)
    active = 0
    overlap_with_serial = False
    items = [
        {"id": "p1", "parallel": True},
        {"id": "s1", "parallel": False},
        {"id": "p2", "parallel": True},
        {"id": "s2", "parallel": False},
    ]

    def _run_it(it):
        nonlocal active, overlap_with_serial
        with lock:
            if not it["parallel"] and active > 0:
                overlap_with_serial = True
            active += 1
            log.append(f"start:{it['id']}")
        try:
            if it["parallel"]:
                barrier.wait()
            return it["id"]
        finally:
            with lock:
                active -= 1
                log.append(f"end:{it['id']}")

    res = run_owners(items, _run_it, parallel_of=lambda x: x["parallel"], default_parallel=False)
    return (
        not overlap_with_serial
        and res == ["p1", "s1", "p2", "s2"]
        and log.index("end:s1") < log.index("start:p1")
        and log.index("end:s2") < log.index("start:p2")
    )


def _memo_nonblocking_ok():
    entered = threading.Event()
    release = threading.Event()

    def _memo_check():
        def _slow():
            entered.set()
            release.wait(timeout=5)
            return "slow"

        t = threading.Thread(target=lambda: inproc_memo("slow_k", _slow))
        t.start()
        if not entered.wait(timeout=5):
            return False
        val = inproc_memo("fast_k", lambda: "fast")
        release.set()
        t.join(timeout=5)
        return val == "fast"

    return with_run_cache(_memo_check)


def _thread_isolation_ok():
    depth_seen: list[int] = []
    lang_seen: list[str] = []
    barrier = threading.Barrier(2, timeout=5)

    def _worker(tag, depth_val):
        cat = i18n.Catalog.load(tag, {tag: {"k": tag}})
        _set_inproc_depth(depth_val)
        with i18n.bind(cat):
            barrier.wait()
            lang_seen.append(str(i18n.current().msg("k")))
            depth_seen.append(_get_inproc_depth())
        _set_inproc_depth(0)

    t1 = threading.Thread(target=_worker, args=("aa", 1))
    t2 = threading.Thread(target=_worker, args=("bb", 2))
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    return sorted(lang_seen) == ["aa", "bb"] and sorted(depth_seen) == [1, 2]


def _case_memo_timeout_and_thread_isolation():
    calls = {"n": 0}

    def _flaky():
        calls["n"] += 1
        return (None, "") if calls["n"] == 1 else (0, "ok\n")

    def _cache_check():
        k1 = _cache_key("CMD|x", timeout=None)
        k2 = _cache_key("CMD|x", timeout=0.1)
        if k1 == k2:
            return False
        r1 = _run_cached_slot(k1, _flaky)
        r2 = _run_cached_slot(k1, _flaky)
        return r1 == (None, "") and r2 == (0, "ok\n") and calls["n"] == 2

    return with_run_cache(_cache_check) and _memo_nonblocking_ok() and _thread_isolation_ok()


def _case_local_gate_cached_not_inproc():
    import tempfile  # noqa: PLC0415
    with tempfile.TemporaryDirectory() as d:
        rl = os.path.join(d, "reflect-local")
        os.makedirs(rl, exist_ok=True)
        marker = os.path.join(d, "runs.txt")
        gp = os.path.join(rl, "check_cnt.py")
        with open(gp, "w", encoding="utf-8") as fh:
            fh.write(
                f"open({marker!r}, 'a', encoding='utf-8').write('1\\n')\n"
                "print('ok')\n"
            )
        old_repo = GATE_REPO
        globals()["GATE_REPO"] = d
        try:
            def _run():
                r1 = default_runner("reflect-local/check_cnt.py", repo_root=d)
                r2 = default_runner("reflect-local/check_cnt.py", repo_root=d)
                return r1[0] == 0 and r2 == r1

            ok = with_run_cache(_run)
            cnt = len(open(marker, encoding="utf-8").read().splitlines()) if os.path.isfile(marker) else 0
            return ok and cnt == 1 and _inproc_target([sys.executable, "reflect-local/check_cnt.py"]) is None
        finally:
            globals()["GATE_REPO"] = old_repo


def _cases():
    return [
        ("★ gate.empty_input_fatals", lambda: raises(lambda: require_nonempty("x", []))),
        ("★ gate.phase_tracks_four_tiers",
         lambda: (lambda ph: ph["fatal_list"] == ["d.py"] and ph["skip_list"] == ["e.py"]
                  and ph["error_list"] == ["t.py"] and "timeout" in ph["fail_out"].get("t.py", "")
                  and ph["ran"] == 1
                  and "FATAL: cfg" in ph["fail_out"].get("d.py", ""))(
             run_phase("commit", ["a.py", "b.py", "c.py", "d.py", "e.py", "t.py"],
                       runner=lambda f: {"a.py": (0, ""), "b.py": (0, "OFF: x"),
                                         "c.py": (1, "bad"), "d.py": (2, "FATAL: cfg"),
                                         "e.py": (0, "SKIP: opt"), "t.py": (None, "")}[f],
                       default_parallel=False))),
        ("★ gate.phase_catches_stderr_skip_after_ok",
         lambda: (lambda ph: ph["skipped"] == 1 and ph["ran"] == 0 and ph["skip_list"] == ["s.py"])(
             run_phase("commit", ["s.py"],
                       runner=lambda _f: (0, "ok line\nSKIP: hidden on stderr\n"),
                       default_parallel=False))),
        ("gate.runner_echo_and_pipefail",
         lambda: run_cmd("echo hello") == (0, "hello\n") and run_cmd("false | cat")[0] != 0),
        ("★ gate.runner_timeout_is_none", lambda: run_cmd("sleep 2", timeout=0.2)[0] is None),
        ("gate.quote_formats", lambda: quote("ok") == "'ok'" and quote("a" * 80).endswith("...'")),
        ("gate.windows_argv_splits",
         lambda: _windows_argv('"C:\\Py\\python.exe" a\\b') == ["C:\\Py\\python.exe", "a\\b"]),
        ("gate.resolve_spec_precedence",
         lambda: resolve_spec(["--spec", "x.json"], "d.json") == ("x.json", True)
         and resolve_spec(["--spec=foo.json"], "d.json") == ("foo.json", True)
         and resolve_spec([], "d.json") == ("d.json", False)),
        ("★ gate.detached_replay_depth_reset", _case_detached_replay_depth),
        ("★ gate.inproc_selftest_and_hmac_cache", _case_inproc_selftest_and_hmac),
        ("★ gate.python_of_preserves_quoted_strings", _case_python_of_quoted),
        ("gate.darwin_proc_ps_fallback", _case_darwin_proc_fallback),
        ("★ gate.run_steps_contract", _case_run_steps_contract),
        ("★ gate.unified_cache_no_rerun", _case_unified_cache_no_rerun),
        ("★ gate.run_owners_local_over_global_and_barrier", _case_run_owners_and_concurrency),
        ("★ gate.local_gates_follow_local_over_global", _case_local_gates_follow_local_over_global),
        ("★ gate.memo_timeout_and_thread_isolation", _case_memo_timeout_and_thread_isolation),
        ("★ gate.local_gate_cached_not_inproc", _case_local_gate_cached_not_inproc),
    ]


MODULE = module_meta("gate platform", "rc contract, spec helpers, command runner, phase executor",
                     selftest=True)

if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        rc = activate_or_fatal()
        sys.exit(rc or selftest(i18n.M("gate.platform_root", root=repo()), _cases()))
    rc = activate_or_fatal()
    if rc:
        sys.exit(rc)
    print(i18n.M("gate.platform_root", root=GATE_REPO))
    print(i18n.M("gate.platform_usage"))
    sys.exit(0)
