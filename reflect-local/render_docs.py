#!/usr/bin/env python3
"""Consumer-owned living-doc renderer powered solely by Einfacht JSON exports.

Consumes:
  - `python3 zreflect/facts.py show --json`  -> `{"facts": {...}, "rules": {...}}`
  - `python3 zreflect/harness.py --gates --json` -> `[{"argv": [...], "continue"?: bool}, ...]`

Replaces only the `<!-- AUTO:... --> ... <!-- /AUTO:... -->` blocks inside
`STATE.md` and `PRINCIPLES.md`, leaving surrounding prose untouched.

Usage:
  python3 reflect-local/render_docs.py                    # render in place
  python3 reflect-local/render_docs.py --check            # fail if stale (no write)
  python3 reflect-local/render_docs.py --gates-file PATH  # bootstrap/test override
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DOC = "STATE.md"
PRINCIPLES_DOC = "PRINCIPLES.md"


def _run_json(cmd: list[str], label: str, repo: str = REPO):
    cp = subprocess.run(
        cmd, cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if cp.returncode != 0:
        detail = (cp.stderr or cp.stdout or "").strip()
        raise RuntimeError(f"render_docs: `{label}` failed (rc={cp.returncode}): {detail}")
    try:
        return json.loads(cp.stdout)
    except ValueError as exc:
        raise RuntimeError(f"render_docs: `{label}` returned invalid JSON: {exc}") from exc


def _load_facts_and_rules(repo: str = REPO) -> tuple[dict, dict]:
    data = _run_json([sys.executable, "zreflect/facts.py", "show", "--json"], "facts.py show --json", repo)
    if not isinstance(data, dict) or not isinstance(data.get("facts"), dict) or not isinstance(data.get("rules"), dict):
        raise TypeError("render_docs: unexpected schema from `facts.py show --json`")
    return data["facts"], data["rules"]


def _load_gates(repo: str = REPO, gates_file: str | None = None) -> list[dict]:
    if gates_file:
        with open(gates_file, encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = _run_json([sys.executable, "zreflect/harness.py", "--gates", "--json"], "harness.py --gates --json", repo)
    if not isinstance(data, list):
        raise TypeError("render_docs: unexpected schema from `harness.py --gates --json`")
    return data


def _code_span(text: str) -> str:
    flat = text.replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    runs = re.findall(r"`+", flat)
    fence = "`" * (max((len(r) for r in runs), default=0) + 1)
    if flat.startswith("`") or flat.endswith("`"):
        return f"{fence} {flat} {fence}"
    return f"{fence}{flat}{fence}"


def _escape_cell(text: str) -> str:
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def _format_cmd(entry: dict) -> str:
    steps = entry.get("steps") or []
    parts = []
    for st in steps:
        argv = ["python3" if tok == "{python}" else str(tok) for tok in (st.get("argv") or [])]
        cmd = " ".join(shlex.quote(tok) for tok in argv)
        rc = st.get("rc")
        if isinstance(rc, int) and rc != 0:
            cmd = f"{cmd} (rc={rc})"
        parts.append(cmd)
    return " && ".join(parts)


def _format_value(val: object) -> str:
    if isinstance(val, str) and re.fullmatch(r"[0-9a-f]{40,64}", val):
        return f"`{val[:16]}...`"
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"**{val}**"
    return _escape_cell(str(val))


def render_facts_block(facts: dict) -> str:
    lines = [
        "> 由 `reflect-local/render_docs.py` 调用 `zreflect/facts.py show --json` 生成；**勿手改**。",
        "",
        "| key | value | cite | replay cmd |",
        "|---|---|---|---|",
    ]
    for k in sorted(facts):
        entry = facts[k]
        lines.append(
            f"| `{k}` | {_format_value(entry.get('value'))} | [[{k}]] | {_code_span(_format_cmd(entry))} |"
        )
    lines.append("")
    lines.append(f"{len(facts)} facts.")
    return "\n".join(lines)


def _gate_row(idx: int, step: dict) -> str:
    argv = [str(tok) for tok in (step.get("argv") or [])]
    script = next((t for t in argv[1:] if t.endswith(".py")), argv[0] if argv else "")
    extra = [t for t in argv[1:] if t != script]
    mode = "并行 (`continue`)" if step.get("continue") is True else "屏障"
    extra_cell = _code_span(" ".join(extra)) if extra else "--"
    return f"| {idx} | `{_escape_cell(script)}` | {mode} | {extra_cell} |"


def render_gates_block(gates: list[dict]) -> str:
    lines = [
        "> 由 `reflect-local/render_docs.py` 调用 `zreflect/harness.py --gates --json` 生成；**勿手改**。",
        "",
        "| # | gate | mode | args |",
        "|---|---|---|---|",
    ]
    for idx, st in enumerate(gates, 1):
        lines.append(_gate_row(idx, st))
    lines.append("")
    lines.append(f"{len(gates)} gates.")
    return "\n".join(lines)


def render_rules_block(rules: dict) -> str:
    lines = [
        "> 由 `reflect-local/render_docs.py` 调用 `zreflect/facts.py show --json` 生成；**勿手改**。",
        "",
        "| id | principle | replay cmd |",
        "|---|---|---|",
    ]
    for key in sorted(rules):
        rid = key.removeprefix("principle.")
        entry = rules[key]
        lines.append(f"| `{rid}` | {_escape_cell(str(entry.get('value') or ''))} | {_code_span(_format_cmd(entry))} |")
    lines.append("")
    lines.append(f"{len(rules)} principles.")
    return "\n".join(lines)


def _replace_block(text: str, marker: str, body: str, doc_name: str) -> str:
    start_tag = f"<!-- AUTO:{marker} -->"
    end_tag = f"<!-- /AUTO:{marker} -->"
    pat = re.compile(re.escape(start_tag) + r".*?" + re.escape(end_tag), re.S)
    if not pat.search(text):
        raise RuntimeError(f"render_docs: missing marker `{start_tag} ... {end_tag}` in {doc_name}")
    replacement = f"{start_tag}\n{body}\n{end_tag}"
    return pat.sub(lambda _m: replacement, text, count=1)


def _apply_doc(rel: str, replacements: list[tuple[str, str]], *, check: bool, repo: str = REPO) -> bool:
    path = os.path.join(repo, rel)
    with open(path, encoding="utf-8") as fh:
        old = fh.read()
    new = old
    for marker, body in replacements:
        new = _replace_block(new, marker, body, rel)
    if new == old:
        return True
    if check:
        print(
            f"render_docs: `{rel}` is out of date\n"
            "  fix: run `python3 reflect-local/render_docs.py` and stage the updated file",
            file=sys.stderr,
        )
        return False
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    return True


def _parse_args(argv: list[str]) -> tuple[bool, str | None]:
    check = "--check" in argv
    gates_file = None
    for i, arg in enumerate(argv):
        if arg == "--gates-file":
            if i + 1 >= len(argv):
                raise RuntimeError("render_docs: --gates-file requires a path")
            gates_file = argv[i + 1]
        elif arg.startswith("--gates-file="):
            gates_file = arg.split("=", 1)[1]
    return check, gates_file


def main(argv: list[str]) -> int:
    try:
        check, gates_file = _parse_args(argv)
        facts, rules = _load_facts_and_rules(REPO)
        gates = _load_gates(REPO, gates_file=gates_file)
        ok_state = _apply_doc(
            STATE_DOC,
            [("FACTS", render_facts_block(facts)), ("GATES", render_gates_block(gates))],
            check=check,
        )
        ok_prin = _apply_doc(
            PRINCIPLES_DOC,
            [("RULES", render_rules_block(rules))],
            check=check,
        )
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not (ok_state and ok_prin):
        return 1
    print(f"render_docs: OK ({len(facts)} facts, {len(gates)} gates, {len(rules)} principles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
