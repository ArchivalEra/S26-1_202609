#!/usr/bin/env python3
"""Knob registry and resolution (`os.environ > knobs.json > REGISTRY`)."""
from __future__ import annotations

import json
import os
import sys


class _RawMsg:
    def __init__(self, code, **params):
        self.code = code
        self.params = params

    def __str__(self):
        if not self.params:
            return self.code
        flat = ", ".join(f"{k}={str(v).replace(chr(13), ' ').replace(chr(10), ' ')!r}"
                         for k, v in sorted(self.params.items()))
        return f"{self.code}({flat})"


def _msg_fn():
    mod = sys.modules.get("i18n") or sys.modules.get("zreflect.i18n")
    return getattr(mod, "M", _RawMsg) if mod is not None else _RawMsg


REGISTRY = {
    "REFLECT_FACTS": ("file", "FACTS.json", "knobs.sem.reflect_facts"),
    "REFLECT_DOC": ("file", "STATE.md", "knobs.sem.reflect_doc"),
    "REFLECT_DOCS": ("list", "STATE.md,AGENTS.md,README.md", "knobs.sem.reflect_docs"),
    "REFLECT_HISTORY_SECS": ("value", "", "knobs.sem.reflect_history_secs"),
    "REFLECT_RETIRED": ("value", "", "knobs.sem.reflect_retired"),
    "REFLECT_NAKED_MIN": ("number", "100", "knobs.sem.reflect_naked_min"),
    "REFLECT_STALE_DAYS": ("number", "", "knobs.sem.reflect_stale_days"),
    "REFLECT_REPLAY": ("flag", "", "knobs.sem.reflect_replay"),
    "REFLECT_REPLAY_TIMEOUT": ("number", "10", "knobs.sem.reflect_replay_timeout"),
    "REFLECT_READMES": ("list", "README.md", "knobs.sem.reflect_readmes"),
    "REFLECT_QUESTIONS": ("dir", "questions", "knobs.sem.reflect_questions"),
    "REFLECT_HISTORY": ("path", "HISTORY.md", "knobs.sem.reflect_history"),
    "REFLECT_PARALLEL": ("bool", "false", "knobs.sem.reflect_parallel"),
    "REFLECT_DOCTOR": ("file", "doctor.json", "knobs.sem.reflect_doctor"),
    "REFLECT_DOCTOR_TIMEOUT": ("number", "2", "knobs.sem.reflect_doctor_timeout"),
    "REFLECT_LOCAL_DIR": ("dir", "reflect-local", "knobs.sem.reflect_local_dir"),
    "REFLECT_MEASURE_MODULE": ("value", "", "knobs.sem.reflect_measure_module"),
    "REFLECT_PHASES": ("value", "", "knobs.sem.reflect_phases"),
    "REFLECT_NO_PRINCIPLES": ("flag", "", "knobs.sem.reflect_no_principles"),
    "REFLECT_LANG": ("value", "", "knobs.sem.reflect_lang"),
    "REFLECT_LANGS": ("list", "", "knobs.sem.reflect_langs"),
    "REFLECT_I18N": ("dir", "", "knobs.sem.reflect_i18n"),
    "REFLECT_I18N_ROOT": ("dir", "", "knobs.sem.reflect_i18n_root"),
    "REFLECT_SNAPSHOT_ROOT": ("dir", "", "knobs.sem.reflect_snapshot_root"),
    "REFLECT_SECRETS": ("file", "secrets.json", "knobs.sem.reflect_secrets"),
    "REFLECT_REQUIRED_GATES": ("list", "", "knobs.sem.reflect_required_gates"),
    "REFLECT_OFF_GATES": ("list", "", "knobs.sem.reflect_off_gates"),
}

KINDS = ("file", "list", "dir", "path", "number", "flag", "bool", "value")
CONFIG_NAME = "knobs.json"
PARALLEL_KNOB = "REFLECT_PARALLEL"
FLAG_TRUTHY = ("1", "true", "yes", "on")
FLAG_FALSY = ("0", "false", "no", "off")


def _tool_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def repo_root(root=None):
    """Return explicit `root`, live `gate.GATE_REPO`, `GATE_REPO` env, or tool repo root."""
    if root:
        return root
    g = sys.modules.get("gate") or sys.modules.get("zreflect.gate")
    if g is not None and getattr(g, "GATE_REPO", None):
        return g.GATE_REPO
    return os.environ.get("GATE_REPO") or _tool_root()


def knobs_table(rows=None):
    """Render the Markdown table of registered knobs."""
    rows = REGISTRY if rows is None else rows
    msg = _msg_fn()
    lines = ["| knob | kind | default | meaning |", "|---|---|---|---|"]
    for name in sorted(rows):
        kind, default, sem = rows[name]
        desc = sem if msg is _RawMsg else str(msg(sem))
        lines.append("| `%s` | %s | %s | %s |" % (name, kind, default or "--", desc))
    return "\n".join(lines)


def required_gates(root=None):
    """Gate names declared forbidden from going `OFF` via `REFLECT_REQUIRED_GATES`."""
    raw_val = raw("REFLECT_REQUIRED_GATES", root)
    if not raw_val or not raw_val.strip():
        return []
    return [s.strip() for s in raw_val.split(",") if s.strip()]


def off_gates(root=None):
    """Pluggable gate names explicitly declared `OFF` via `REFLECT_OFF_GATES`."""
    raw_val = raw("REFLECT_OFF_GATES", root)
    if not raw_val or not raw_val.strip():
        return []
    return [s.strip() for s in raw_val.split(",") if s.strip()]


def load_json_dict(path):
    """Load a JSON object file as `(dict, None)` or `(None, error)`."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, exc
    if not isinstance(data, dict):
        return None, "not a JSON object"
    return data, None


def repo_config(root=None):
    """Read optional `<repo>/knobs.json` stringifiable entries (skips strict-bool `REFLECT_PARALLEL`)."""
    path = os.path.join(repo_root(root), CONFIG_NAME)
    if not os.path.isfile(path):
        return {}
    data, err = load_json_dict(path)
    if err is not None or data is None:
        return {}
    return {k: str(v).strip() for k, v in data.items()
            if isinstance(k, str) and k != PARALLEL_KNOB and isinstance(v, (str, int, float, bool))}


def parallel_with_status(root=None):
    """Return `(bool_or_None, err_or_None)` for `REFLECT_PARALLEL` (defaults to `False` if omitted)."""
    msg = _msg_fn()
    if PARALLEL_KNOB in os.environ:
        return None, msg("knobs.env_forbidden", knob=PARALLEL_KNOB)
    path = os.path.join(repo_root(root), CONFIG_NAME)
    if not os.path.exists(path):
        return False, None
    data, err = load_json_dict(path)
    if err is not None or data is None:
        return None, msg("knobs.config_corrupt", path=CONFIG_NAME, error=err)
    if PARALLEL_KNOB not in data:
        return False, None
    val = data[PARALLEL_KNOB]
    if not isinstance(val, bool):
        return None, msg("knobs.config_invalid_bool", knob=PARALLEL_KNOB)
    return val, None


def parallel_default(root=None):
    """Return strict JSON bool `REFLECT_PARALLEL` from `knobs.json` (raises ValueError if invalid)."""
    val, err = parallel_with_status(root)
    if err is not None or val is None:
        raise ValueError(str(err))
    return val


def raw(name, root=None):
    """Resolve raw knob string (`os.environ > repo_config > None`), distinguishing unset from empty."""
    if name in os.environ:
        return os.environ[name]
    return repo_config(root).get(name)


def get(name, root=None):
    """Read knob `name` (trimmed); empty/unset falls back to `REGISTRY[name][1]`."""
    val = (raw(name, root) or "").strip()
    return val or REGISTRY[name][1]


def flag(name, root=None):
    """Read a flag-kind knob as `True`, `False`, or `None` (unset/unrecognized)."""
    val = (raw(name, root) or "").strip().lower()
    if val in FLAG_TRUTHY:
        return True
    if val in FLAG_FALSY:
        return False
    return None


def docs_names(root=None):
    """Configured living document paths from `REFLECT_DOCS`."""
    return [s.strip() for s in get("REFLECT_DOCS", root).split(",") if s.strip()]


def readme_names(root=None):
    """Configured README group; unset uses registry default, explicit empty returns `[]`."""
    val = raw("REFLECT_READMES", root)
    if val is None or not val.strip():
        if val is not None:
            return []
        val = REGISTRY["REFLECT_READMES"][1]
    return [s.strip() for s in val.split(",") if s.strip()]


def served_langs(root=None):
    """Languages declared in `REFLECT_LANGS` (empty = all installed packs)."""
    return [s.strip() for s in (raw("REFLECT_LANGS", root) or "").split(",") if s.strip()]


def questions_dir(root=None):
    """Open-questions directory name (`REFLECT_QUESTIONS`)."""
    return get("REFLECT_QUESTIONS", root)


def local_dir_name(root=None):
    """Consumer local extension directory name (`REFLECT_LOCAL_DIR` from `knobs.json` only)."""
    cfg_val = repo_config(root).get("REFLECT_LOCAL_DIR")
    name = str(cfg_val).strip().strip("/\\") if isinstance(cfg_val, str) else ""
    return name or REGISTRY["REFLECT_LOCAL_DIR"][1]


def repo_path(name, root=None):
    """Resolve knob `name` relative to `root` (or current audited repo); empty returns `None`."""
    rel = get(name, root)
    if not rel:
        return None
    base = repo_root(root)
    return rel if os.path.isabs(rel) else os.path.join(base, rel)


def questions_path(root=None):
    """Absolute path of the open-questions directory."""
    return repo_path("REFLECT_QUESTIONS", root)


def history_name(root=None):
    """History file/dir path from `REFLECT_HISTORY`; unset uses default, explicit empty returns `""`."""
    val = raw("REFLECT_HISTORY", root)
    return (REGISTRY["REFLECT_HISTORY"][1] if val is None else val).strip()


def history_secs(root=None):
    """Append-only history section numbers from `REFLECT_HISTORY_SECS`."""
    return tuple(s.strip() for s in (raw("REFLECT_HISTORY_SECS", root) or "").split(",")
                 if s.strip())


def _check_path_target(base, k, val, kind, msg):
    target = os.path.join(base, val)
    if kind == "file" and not os.path.isfile(target):
        return [msg("knobs.config_missing_target", knob=k, target=val)]
    if kind == "dir" and not os.path.isdir(target):
        return [msg("knobs.config_missing_target", knob=k, target=val)]
    if kind == "path" and not os.path.exists(target):
        return [msg("knobs.config_missing_target", knob=k, target=val)]
    return []


def _config_kind_problem(base, k, val, msg):
    import math  # noqa: PLC0415
    kind = REGISTRY[k][0]
    if kind == "number":
        try:
            ok = math.isfinite(float(val))
        except ValueError:
            ok = False
        return [] if ok else [msg("knobs.config_invalid_value", knob=k)]
    if kind == "flag" and val.lower() not in FLAG_TRUTHY + FLAG_FALSY:
        return [msg("knobs.config_invalid_value", knob=k)]
    return _check_path_target(base, k, val, kind, msg)


def _config_entry_problems(base, k, v, msg):
    if k not in REGISTRY:
        return [msg("knobs.phantom_token", token=k)]
    if k == PARALLEL_KNOB:
        return [] if isinstance(v, bool) else [msg("knobs.config_invalid_bool", knob=k)]
    if not isinstance(v, str):
        return [msg("knobs.config_invalid_value", knob=k)]
    val = v.strip()
    if not val:
        return [] if k == "REFLECT_READMES" else [msg("knobs.config_invalid_value", knob=k)]
    return _config_kind_problem(base, k, val, msg)


def config_problems(root=None):
    """Validate `<repo>/knobs.json` structure, keys, strict-bool `REFLECT_PARALLEL`, and targets."""
    msg = _msg_fn()
    probs = [msg("knobs.env_forbidden", knob=PARALLEL_KNOB)] if PARALLEL_KNOB in os.environ else []
    base = repo_root(root)
    path = os.path.join(base, CONFIG_NAME)
    if not os.path.exists(path):
        return probs
    data, err = load_json_dict(path)
    if err is not None or data is None:
        return probs + [msg("knobs.config_corrupt", path=CONFIG_NAME, error=err)]
    return probs + [p for k, v in sorted(data.items())
                    for p in _config_entry_problems(base, k, v, msg)]


def _docs_follow_case():
    import tempfile  # noqa: PLC0415
    registered = [s.strip() for s in REGISTRY["REFLECT_DOCS"][1].split(",") if s.strip()]
    prev = os.environ.pop("REFLECT_DOCS", None)
    try:
        with tempfile.TemporaryDirectory() as d:
            if docs_names(d) != registered:
                return False
            with open(os.path.join(d, CONFIG_NAME), "w", encoding="utf-8") as fh:
                fh.write('{"REFLECT_DOCS": "cfg.md"}\n')
            if docs_names(d) != ["cfg.md"]:
                return False
            os.environ["REFLECT_DOCS"] = "env.md"
            return docs_names(d) == ["env.md"]
    finally:
        os.environ.pop("REFLECT_DOCS", None)
        if prev is not None:
            os.environ["REFLECT_DOCS"] = prev


def _config_problems_case():
    import tempfile  # noqa: PLC0415
    with tempfile.TemporaryDirectory() as d:
        if config_problems(d) != []:
            return False
        p = os.path.join(d, CONFIG_NAME)
        open(p, "w", encoding="utf-8").write("{broken")
        if [x.code for x in config_problems(d)] != ["knobs.config_corrupt"]:
            return False
        ghost = "REFLECT_" + "GHOST"
        open(p, "w", encoding="utf-8").write('{"%s": "1", "REFLECT_FACTS": "missing.json"}\n' % ghost)
        return [x.code for x in config_problems(d)] == [
            "knobs.config_missing_target", "knobs.phantom_token"]


def _parallel_env_forbidden_ok(d):
    for env_val in ("true", "false", "True", "1", ""):
        os.environ[PARALLEL_KNOB] = env_val
        if [x.code for x in config_problems(d)] != ["knobs.env_forbidden"]:
            return False
        if parallel_with_status(d)[1].code != "knobs.env_forbidden":
            return False
    return True


def _parallel_values_ok(d, p):
    if parallel_with_status(d) != (False, None):
        return False
    open(p, "w", encoding="utf-8").write("{}\n")
    if config_problems(d) != [] or parallel_with_status(d) != (False, None):
        return False
    for bad in ('"true"', '"false"', "1", "0", "null"):
        open(p, "w", encoding="utf-8").write('{"%s": %s}\n' % (PARALLEL_KNOB, bad))
        if ([x.code for x in config_problems(d)] != ["knobs.config_invalid_bool"]
                or parallel_with_status(d)[1].code != "knobs.config_invalid_bool"):
            return False
    open(p, "w", encoding="utf-8").write('{"%s": true}\n' % PARALLEL_KNOB)
    if config_problems(d) != [] or parallel_default(d) is not True or PARALLEL_KNOB in repo_config(d):
        return False
    open(p, "w", encoding="utf-8").write('{"%s": false}\n' % PARALLEL_KNOB)
    return config_problems(d) == [] and parallel_default(d) is False


def _parallel_strict_case():
    import tempfile  # noqa: PLC0415
    prev = os.environ.pop(PARALLEL_KNOB, None)
    try:
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, CONFIG_NAME)
            return _parallel_values_ok(d, p) and _parallel_env_forbidden_ok(d)
    finally:
        if prev is None:
            os.environ.pop(PARALLEL_KNOB, None)
        else:
            os.environ[PARALLEL_KNOB] = prev


def _flag_case():
    name = "REFLECT_" + "FLAG_PROBE"
    prev = os.environ.get(name)
    try:
        for v, want in (("TRUE", True), ("false", False), ("", None)):
            os.environ[name] = v
            if flag(name) is not want:
                return False
        os.environ.pop(name, None)
        return flag(name) is None
    finally:
        if prev is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = prev


def _semantic_case():
    from i18n import NULL, Catalog, bind  # noqa: PLC0415
    sem = [w for _k, _d, w in REGISTRY.values() if isinstance(w, str) and w.startswith("knobs.sem.")]
    if len(sem) != len(REGISTRY):
        return False
    with bind(NULL):
        null_tbl = knobs_table()
        if not all(w in null_tbl for w in sem):
            return False
    fake = {w: "SENTENCE %s" % w for w in sem}
    with bind(Catalog.load("xx", {"xx": fake})):
        tr_tbl = knobs_table()
        return all("SENTENCE %s" % w in tr_tbl for w in sem)


def _restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _get_helpers_case():
    import tempfile  # noqa: PLC0415
    watched = (
        "REFLECT_FACTS", "REFLECT_QUESTIONS", "REFLECT_MEASURE_MODULE",
        "REFLECT_HISTORY", "REFLECT_LOCAL_DIR",
    )
    saved = {k: os.environ.pop(k, None) for k in watched}
    try:
        with tempfile.TemporaryDirectory() as d:
            cfg_p = os.path.join(d, CONFIG_NAME)
            defaults_ok = (
                get("REFLECT_FACTS", d) == REGISTRY["REFLECT_FACTS"][1]
                and questions_dir(d) == REGISTRY["REFLECT_QUESTIONS"][1]
                and local_dir_name(d) == REGISTRY["REFLECT_LOCAL_DIR"][1]
                and repo_path("REFLECT_FACTS", d) == os.path.join(d, REGISTRY["REFLECT_FACTS"][1])
                and repo_path("REFLECT_MEASURE_MODULE", d) is None
            )
            open(cfg_p, "w", encoding="utf-8").write('{"REFLECT_LOCAL_DIR": "cfg-local"}\n')
            os.environ["REFLECT_LOCAL_DIR"] = "env-local"
            local_no_env_ok = local_dir_name(d) == "cfg-local"
            open(cfg_p, "w", encoding="utf-8").write('[]\n')
            json_dict_ok = load_json_dict(cfg_p)[0] is None and load_json_dict(cfg_p)[1] is not None
    finally:
        _restore_env(saved)
    return (
        defaults_ok and local_no_env_ok and json_dict_ok
        and isinstance(repo_config(), dict)
        and config_problems() == []
        and isinstance(history_secs(), tuple)
        and "\n" not in str(_RawMsg("c", err="a\nb"))
        and len(knobs_table().splitlines()) > 10
    )


def _cases():
    return [
        ("knobs.registry_entry_shape",
         lambda: all(k in KINDS and isinstance(d, str) and w.strip()
                     for k, d, w in REGISTRY.values()) and len(REGISTRY) >= 20),
        ("★ knobs.semantic_code_and_pack", lambda: _semantic_case()),
        ("★ knobs.flag_three_states", lambda: _flag_case()),
        ("★ knobs.docs_names_follow_registry", lambda: _docs_follow_case()),
        ("★ knobs.config_problems_detected", lambda: _config_problems_case()),
        ("★ knobs.parallel_strict_contract", lambda: _parallel_strict_case()),
        ("knobs.get_and_helpers", _get_helpers_case),
    ]


MODULE = {
    "name": "Knob registry",
    "desc": "single roster of REFLECT_* and os.environ > knobs.json > REGISTRY resolution",
    "selftest": True,
}

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from gate import main_selftest_or  # noqa: PLC0415
    from i18n import M  # noqa: PLC0415

    def _run(argv):
        if "--list" in argv:
            print(knobs_table())
            return 0
        if argv and argv[0] in ("--help", "-h"):
            print(M("knobs.usage"), file=sys.stderr)
            return 0
        print(M("knobs.module_only"), file=sys.stderr)
        print(M("knobs.usage"), file=sys.stderr)
        return 2

    sys.exit(main_selftest_or(sys.argv[1:], M("gate.title.knobs"), _cases, _run))
