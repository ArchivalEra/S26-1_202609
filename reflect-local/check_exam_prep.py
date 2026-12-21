#!/usr/bin/env python3
"""
PINNED: Consumer extension for this Chinese-language course archive; exam-prep messages and path literals are repo-specific data.
备考页闸门：Walkthrough 考点覆盖（剥反引号、真缺阻断）与弱保真数字出处校验。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "zreflect"))
sys.path.insert(0, HERE)

import repo_hook_lib  # noqa: E402
from gate import main_selftest_or, meta  # noqa: E402


def _u(*cps):
    return "".join(chr(c) for c in cps)


_COURSE_DIR = _u(0x8BFE, 0x7A0B, 0x603B, 0x89C8)
_PREP = _u(0x5907, 0x8003) + ".md"
_WT = "Walkthrough.md"
_NOTE_DIR = _u(0x8BFE, 0x5802, 0x7B14, 0x8BB0)
_HINT_MARK = _u(0x4FEE, 0x6CD5, 0xFF1A)
_MISS_MARK = _u(0x6CA1, 0x627E, 0x5230)
_NOSRC_MARK = _u(0x627E, 0x4E0D, 0x5230, 0x51FA, 0x5904)
_PT_ASYNC = "74LS290 " + _u(0x662F, 0x5F02, 0x6B65, 0x7684)
_PT_ASYNC_BT = "`74LS290` " + _u(0x662F, 0x5F02, 0x6B65, 0x7684)
_PT_ONE = _u(0x8003, 0x70B9, 0x4E00)
_PT_TWO = _u(0x8003, 0x70B9, 0x4E8C)


def run(_argv):
    """PINNED: run exam-prep coverage & weak-fidelity checks on staged snapshot."""
    try:
        files = repo_hook_lib.snapshot()
        repo_hook_lib.check_exam_prep(files)
    except ValueError as err:
        print(f"备考页闸门：{err}", file=sys.stderr)
        return 1
    prep_count = sum(
        1 for p in files if p.startswith(_COURSE_DIR + "/") and p.endswith("/" + _PREP)
    )
    print(f"备考页闸门：OK（{prep_count} 份备考页覆盖与数字出处校验通过）")
    return 0


def _expect_blocked(files, marker):
    try:
        repo_hook_lib.check_exam_prep(files)
    except ValueError as err:
        return marker in str(err) and _HINT_MARK in str(err)
    return False


def _cases():
    base_note = f"{_COURSE_DIR}/A/{_NOTE_DIR}/01.md"
    wt = f"{_COURSE_DIR}/A/{_WT}"
    prep = f"{_COURSE_DIR}/A/{_PREP}"

    def backtick_passes():
        files = {
            base_note: b"64.1%\n",
            wt: f"# WT\n- **{_PT_ASYNC}**: demo\n".encode(),
            prep: f"# P\n{_PT_ASYNC_BT}, 64.1%\n".encode(),
        }
        repo_hook_lib.check_exam_prep(files)
        return True

    def missing_point_blocks():
        files = {
            base_note: b"64.1%\n",
            wt: f"# WT\n- **{_PT_TWO}**: added\n".encode(),
            prep: b"# P\n64.1%\n",
        }
        return _expect_blocked(files, _MISS_MARK)

    def unsourced_num_blocks():
        files = {
            base_note: b"64.1%\n",
            wt: f"# WT\n- **{_PT_ONE}**: old\n".encode(),
            prep: f"# P\n{_PT_ONE}, 88.8%\n".encode(),
        }
        return _expect_blocked(files, _NOSRC_MARK)

    return [
        ("backtick_stripped_passes", backtick_passes),
        ("missing_point_blocks_with_hint", missing_point_blocks),
        ("unsourced_number_blocks_with_hint", unsourced_num_blocks),
    ]


GATE = meta(
    "备考页闸门",
    "Walkthrough 考点覆盖（剥反引号、真缺阻断）与弱保真数字出处校验",
    scopes=("课程总览/*.md",),
    runs_at="commit",
)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "gate title: exam_prep", _cases, run))
