#!/usr/bin/env python3
"""
PINNED: Consumer extension enforcing 5-way page identity parity (<title> / breadcrumb / sidebar / H1 / URL segment) under Einfacht.
页面五合一闸门：确保 build.mjs 以 H1 为 <title> 第一来源（禁止回退成 index | 或被 frontmatter.name 盖过），
且 NAV_STRUCTURE 中每一页的 H1、侧栏标签与网址末段三者一致。
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "zreflect"))
sys.path.insert(0, HERE)

import repo_hook_lib  # noqa: E402
from gate import main_selftest_or, meta  # noqa: E402


def _u(*cps):
    return "".join(chr(c) for c in cps)


_BUILD_PATH = _u(0x7AD9, 0x70B9) + "/build.mjs"
_FM_BODY_RE = re.compile(r"^---\r?\n.*?\r?\n---\r?\n", re.S)
_BUILD_TITLE_RE = re.compile(
    r"const\s+h1Match\s*=\s*/\^#\\s\+\(\.\+\)\$/m\.exec\(fmBody\);\s*if\s*\(h1Match\)\s*\{\s*title\s*=\s*h1Match\[1\]\.trim\(\);",
    re.S,
)


def _url_segment(md_path):
    if md_path.endswith("/index.md"):
        return md_path[: -len("/index.md")].rsplit("/", 1)[-1]
    name = md_path.rsplit("/", 1)[-1]
    return name[:-3] if name.endswith(".md") else name


def _check_identity(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    if _BUILD_PATH not in files:
        return []
    build_src = files[_BUILD_PATH].decode("utf-8")
    probs = []
    if not _BUILD_TITLE_RE.search(build_src):
        probs.append(
            f"{_BUILD_PATH}：标题生成未优先取正文首个 H1（易退化为 index | 站名）"
            "——修法：先从 parseFrontmatter 的 body 匹配首个 H1 作为 title，仅无 H1 时回退 frontmatter.name/title"
        )
    nav = repo_hook_lib._nav_paths(build_src) or []
    for md_path, label, _depth in nav:
        if not md_path.endswith(".md") or md_path not in files:
            continue
        raw = files[md_path].decode("utf-8")
        body = _FM_BODY_RE.sub("", raw, count=1)
        h1 = repo_hook_lib._h1_title(body)
        if h1 is None:
            probs.append(f"{md_path}：缺少 H1 标题（修法：补 `# {label}`）")
            continue
        seg = _url_segment(md_path)
        nh1 = repo_hook_lib._norm_title(h1)
        nlabel = repo_hook_lib._norm_title(label)
        if nh1 != nlabel or nh1 != seg:
            probs.append(
                f"{md_path}：五合一失配（H1=「{nh1}」 / 侧栏=「{nlabel}」 / 网址末段=「{seg}」）"
                "——修法：对齐文件名（或目录名）、H1 与 build.mjs 的 NAV_STRUCTURE label"
            )
    return probs


def run(_argv):
    """PINNED: enforce 5-way page identity parity on staged snapshot."""
    files = repo_hook_lib.snapshot()
    probs = _check_identity(files)
    if not probs:
        print("页面五合一闸门：OK（build.mjs H1 优先 + 全部侧栏页 H1/侧栏/网址末段一致）")
        return 0
    print(f"页面五合一闸门：{len(probs)} 处不一致", file=sys.stderr)
    for p in probs[:20]:
        print(f"  · {p}", file=sys.stderr)
    return 1


def _cases():
    tools = _u(0x5DE5, 0x5177, 0x5305)
    good_build = (
        "const h1Match = /^#\\s+(.+)$/m.exec(fmBody);\n"
        "if (h1Match) {\n  title = h1Match[1].trim();\n}\n"
        f"const NAV_STRUCTURE = [\n  {{ label: '{tools}', path: '{tools}/index.md' }},\n];\n"
    ).encode()

    def aligned_passes():
        md = f"---\ntitle: {tools}\n---\n\n# {tools}\n".encode()
        return _check_identity({_BUILD_PATH: good_build, f"{tools}/index.md": md}) == []

    def bad_build_fallback_blocks():
        bad = f"const NAV_STRUCTURE = [\n  {{ label: '{tools}', path: '{tools}/index.md' }},\n];\n".encode()
        md = f"# {tools}\n".encode()
        return len(_check_identity({_BUILD_PATH: bad, f"{tools}/index.md": md})) >= 1

    def url_h1_mismatch_blocks():
        md = b"# wrong\n"
        return len(_check_identity({_BUILD_PATH: good_build, f"{tools}/index.md": md})) == 1

    return [
        ("aligned_passes", aligned_passes),
        ("bad_build_fallback_blocks", bad_build_fallback_blocks),
        ("url_h1_mismatch_blocks", url_h1_mismatch_blocks),
    ]


GATE = meta(
    "页面五合一闸门",
    "校验 <title>、面包屑、侧栏、H1 与网址末段同源对齐（禁止回退成 index | 或被 frontmatter.name 盖过）",
    scopes=("*.md", "站点/build.mjs", "站点/plugins/nav-structure.mjs"),
    runs_at="commit",
)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "gate title: page_identity", _cases, run))
