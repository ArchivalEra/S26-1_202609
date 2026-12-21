#!/usr/bin/env python3
"""
PINNED: Consumer extension enforcing math command allowlist and parse validity via 站点/math/parser.mjs under Einfacht.
公式命令闸门：调用 站点/math/parser.mjs 解析暂存 Markdown 中的公式（改动 站点/math/* 时扫全站受管 md），
遇到未知命令/未知环境/语法错误即阻断提交。
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "zreflect"))

from gate import main_selftest_or, meta  # noqa: E402


def _u(*cps):
    return "".join(chr(c) for c in cps)


_SITE_DIR = _u(0x7AD9, 0x70B9)
_COURSES_DIR = _u(0x8BFE, 0x7A0B, 0x603B, 0x89C8)
_SYMBOLS_DIR = _u(0x7B26, 0x53F7, 0x603B, 0x89C8)
_TOOLS_DIR = _u(0x5DE5, 0x5177, 0x5305)
_DEFAULT_TOP = frozenset((_COURSES_DIR, _SYMBOLS_DIR, _TOOLS_DIR))
_PARSER_PATH = os.path.join(REPO, _SITE_DIR, "math", "parser.mjs")

_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$", re.S)
_INLINE_RE = re.compile(r"(?<!\$)\$(?!\$)((?:[^$\\]|\\.)+?)\$(?!\$)")
_HINT = (
    _u(0x4FEE, 0x6CD5, 0xFF1A)
    + _u(0x4FEE, 0x6B63, 0x516C, 0x5F0F, 0x62FC, 0x5199, 0xFF0C, 0x6216, 0x5C06, 0x5408, 0x6CD5, 0x547D, 0x4EE4, 0x8865, 0x5165)
    + f" {_SITE_DIR}/math/commands.mjs"
)
_NODE_CHECK_JS = (
    "const { parse } = await import(process.argv[1]);"
    "let raw = '';"
    "for await (const c of process.stdin) raw += c;"
    "const items = JSON.parse(raw);"
    "const errs = [];"
    "for (const it of items) {"
    "  const { problems } = parse(it.tex);"
    "  for (const p of problems) {"
    "    if (p.severity === 'error') errs.push({ file: it.file, line: it.line, code: p.code, message: p.message, tex: it.tex.slice(0, 60) });"
    "  }"
    "}"
    "console.log(JSON.stringify(errs));"
)


def _mask_code(text):
    out = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for line in text.splitlines():
        m = _FENCE_RE.match(line)
        if in_fence:
            if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len:
                in_fence = False
            out.append("")
            continue
        if m:
            in_fence = True
            fence_char = m.group(1)[0]
            fence_len = len(m.group(1))
            out.append("")
            continue
        out.append(_INLINE_CODE_RE.sub(lambda x: " " * len(x.group(0)), line))
    return "\n".join(out)


def _extract_math(rel, text):
    masked = _mask_code(text)
    items = []
    for m in _DISPLAY_RE.finditer(masked):
        items.append({"file": rel, "line": masked.count("\n", 0, m.start()) + 1, "tex": m.group(1)})
    no_disp = _DISPLAY_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), masked)
    for m in _INLINE_RE.finditer(no_disp):
        items.append({"file": rel, "line": no_disp.count("\n", 0, m.start()) + 1, "tex": m.group(1)})
    return items


def _check_with_node(items, parser_path=_PARSER_PATH):
    if not items:
        return []
    parser_url = "file://" + os.path.abspath(parser_path)
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", _NODE_CHECK_JS, parser_url],
        input=json.dumps(items, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "node parser failed")
    return json.loads(proc.stdout or "[]")


def _staged_files():
    out = subprocess.check_output(
        ["git", "-c", "core.quotepath=false", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        cwd=REPO,
    ).decode("utf-8")
    return [p for p in out.split("\0") if p]


def _target_md_paths():
    staged = _staged_files()
    math_touched = any(p.startswith(f"{_SITE_DIR}/math/") for p in staged)
    if math_touched:
        out = subprocess.check_output(
            ["git", "-c", "core.quotepath=false", "ls-files", "--cached", "-z"],
            cwd=REPO,
        ).decode("utf-8")
        candidates = [p for p in out.split("\0") if p]
    else:
        candidates = staged
    return [
        p for p in candidates
        if p.endswith(".md") and p.split("/", 1)[0] in _DEFAULT_TOP
    ]


def _read_staged_blob(rel):
    return subprocess.check_output(["git", "show", f":{rel}"], cwd=REPO).decode("utf-8")


def run(_argv):
    """PINNED: validate formulas in staged markdown (or all managed course/symbol/tool md when site math changes)."""
    if not os.path.isfile(_PARSER_PATH):
        print(f"公式命令闸门：找不到 {_PARSER_PATH}", file=sys.stderr)
        return 1
    md_paths = _target_md_paths()
    items = []
    for rel in md_paths:
        items.extend(_extract_math(rel, _read_staged_blob(rel)))
    try:
        errs = _check_with_node(items)
    except RuntimeError as exc:
        print(f"公式命令闸门：调用解析器失败 —— {exc}", file=sys.stderr)
        return 1
    if not errs:
        print(f"公式命令闸门：OK（{len(md_paths)} 篇 md / {len(items)} 条公式零错误）")
        return 0
    print(f"公式命令闸门：{len(errs)} 处公式错误（{_HINT}）", file=sys.stderr)
    for err in errs[:20]:
        print(
            f"  · {err['file']}:{err['line']} [{err['code']}] {err['message']} | {err['tex']}",
            file=sys.stderr,
        )
    if len(errs) > 20:
        print(f"  · ... ({len(errs) - 20} more)", file=sys.stderr)
    return 1


def _cases():
    def valid_commands_pass():
        tex = r"A \cap B = \varnothing, A \cup B, A \subset B, \iint_D f\,\mathrm{d}x\,\mathrm{d}y"
        return _check_with_node([{"file": "t.md", "line": 1, "tex": tex}]) == []

    def unknown_command_blocks():
        errs = _check_with_node([{"file": "t.md", "line": 2, "tex": r"\nonexistentcmd{x}"}])
        return len(errs) == 1 and errs[0]["code"] == "parse-unknown-command"

    def code_fence_ignored():
        items = _extract_math("t.md", "# T\n\n```tex\n\\bogus\n```\n\n`$\\bogus$`\n")
        return items == []

    return [
        ("valid_commands_pass", valid_commands_pass),
        ("unknown_command_blocks", unknown_command_blocks),
        ("code_fence_ignored", code_fence_ignored),
    ]


GATE = meta(
    "公式命令闸门",
    "校验暂存 Markdown 公式命令与语法（复用 站点/math/parser.mjs，未知命令直接阻断）",
    scopes=("*.md", "站点/math/*"),
    runs_at="commit",
)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "gate title: math_commands", _cases, run))
