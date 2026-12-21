#!/usr/bin/env python3
"""
PINNED: Consumer extension for this Chinese-language course archive; wraps repo_hook_lib validation under Einfacht anchor governance.
仓规与索引闸门：白名单、课程状态、课程页、本地链接、深链接锚点、索引同步、构建清单、侧栏覆盖/标题与内容卫生。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "zreflect"))
sys.path.insert(0, HERE)

import repo_hook_lib  # noqa: E402
from gate import main_selftest_or, meta  # noqa: E402


def run(_argv):
    """PINNED: run staged repo_hook_lib rules (excluding check_exam_prep, handled by its own gate) and index sync."""
    try:
        files = repo_hook_lib.snapshot()
        repo_hook_lib.validate(files, include_exam_prep=False)
        base = repo_hook_lib.head_snapshot()
        if base is not None:
            repo_hook_lib.check_index_sync(files, base)
    except ValueError as err:
        print(f"\u4ed3\u89c4\u4e0e\u7d22\u5f15\u95f8\u95e8\uff1a{err}", file=sys.stderr)
        return 1
    print(f"\u4ed3\u89c4\u4e0e\u7d22\u5f15\u95f8\u95e8\uff1aOK\uff08{len(files)} \u4e2a\u6682\u5b58\u6587\u4ef6\u901a\u8fc7\u6821\u9a8c\uff09")
    return 0


def _cases():
    def whitelist_rejects_unlisted():
        try:
            repo_hook_lib._validate_whitelist({".gitignore": b"*\n!*/\n", "x.md": b"# x\n"})
        except ValueError as err:
            return "x.md" in str(err)
        return False

    def fragment_rejects_missing():
        files = {"a.md": b"[b](b.md#missing)\n", "b.md": b"# Real\n"}
        try:
            repo_hook_lib.check_fragments(files)
        except ValueError as err:
            return "missing" in str(err)
        return False

    def fragment_accepts_existing():
        files = {"a.md": b"[b](b.md#real)\n", "b.md": b"# Real\n"}
        repo_hook_lib.check_fragments(files)
        return True

    return [
        ("whitelist_rejects_unlisted", whitelist_rejects_unlisted),
        ("fragment_rejects_missing", fragment_rejects_missing),
        ("fragment_accepts_existing", fragment_accepts_existing),
    ]


GATE = meta(
    "\u4ed3\u89c4\u4e0e\u7d22\u5f15\u95f8\u95e8",
    "\u767d\u540d\u5355\u3001\u8bfe\u7a0b\u72b6\u6001\u3001\u94fe\u63a5/\u951a\u70b9\u3001\u7d22\u5f15\u540c\u6b65\u3001\u6784\u5efa\u6e05\u5355\u3001\u4fa7\u680f\u8986\u76d6/\u6807\u9898\u4e0e\u5185\u5bb9\u536b\u751f",
    runs_at="commit",
)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "gate title: repo_rules", _cases, run))
