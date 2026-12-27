#!/usr/bin/env python3
"""
PINNED: Consumer extension for this Chinese-language course archive; path literals are data, not user-facing prose.
Walkthrough 覆盖闸门：已建 Walkthrough.md 的课程，其受管课堂笔记与作业必须在 Walkthrough.md 中有对应入口或引用。
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zreflect"))

from gate import main_selftest_or, meta  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# PINNED: protocol marker / repo-specific directory name in Chinese course archive
COURSES_DIR = "\u8bfe\u7a0b\u603b\u89c8"
# PINNED: protocol marker / repo-specific category names in Chinese course archive
COVERED_KINDS = ("\u8bfe\u5802\u7b14\u8bb0", "\u4f5c\u4e1a", "\u4ea4\u53c9\u5185\u5bb9")
WALKTHROUGH = "Walkthrough.md"
# PINNED: protocol marker / repo-specific station heading markers
_ZH_DIGITS = "".join(map(chr, (0x96F6, 0x4E00, 0x4E8C, 0x4E09, 0x56DB, 0x4E94, 0x516D, 0x4E03, 0x516B, 0x4E5D)))
# PINNED: protocol marker / repo-specific station heading markers
_ZH_TEN = chr(0x5341)
# PINNED: protocol marker / repo-specific station heading markers
_ZH_STATION = chr(0x7B2C) + "{}" + chr(0x7AD9)
_FULL_DATE_RE = re.compile(r"^202\d-\d{2}-\d{2}(?:\s|｜|$)")
_ARABIC_STATION_RE = re.compile(chr(0x7B2C) + r"\s*\d+\s*" + chr(0x7AD9))


def _managed_files(repo):
    try:
        out = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
        return [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        return _walk_md(repo)


def _walk_md(repo):
    root = os.path.join(repo, COURSES_DIR)
    if not os.path.isdir(root):
        return []
    found = []
    for base, _, names in os.walk(root):
        for name in sorted(names):
            if name.endswith(".md"):
                found.append(os.path.relpath(os.path.join(base, name), repo).replace(os.sep, "/"))
    return found


def _read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _collect_walkthroughs(repo, rels):
    out = {}
    for rel in rels:
        parts = rel.split("/")
        if len(parts) == 3 and parts[0] == COURSES_DIR and parts[2] == WALKTHROUGH:
            full = os.path.join(repo, rel)
            if os.path.isfile(full):
                out[parts[1]] = _read_text(full)
    return out


def _is_covered_target(repo, rel):
    parts = rel.split("/")
    if len(parts) != 4 or parts[0] != COURSES_DIR or parts[2] not in COVERED_KINDS:
        return None
    course, kind, name = parts[1], parts[2], parts[3]
    if not name.endswith(".md") or name == "index.md":
        return None
    if not os.path.isfile(os.path.join(repo, rel)):
        return None
    return course, kind, name


def _zh_int(num):
    if num < 10:
        return _ZH_DIGITS[num]
    tens, ones = divmod(num, 10)
    prefix = "" if tens == 1 else _ZH_DIGITS[tens]
    return prefix + _ZH_TEN + (_ZH_DIGITS[ones] if ones else "")


def _section_matches(wt_text, pat, name, stem):
    for sec in re.split(r"(?m)^(?=## )", wt_text):
        if not sec.startswith("## "):
            continue
        lines = sec.splitlines()
        if not pat.search(lines[0]):
            continue
        if (name in sec or stem in sec) and any(re.match(r"^\s*-\s+", ln) for ln in lines[1:]):
            return True
    return False


def _entry_section_ok(wt_text, kind, name):
    """课堂笔记（MM-DD-）需在对应 MM-DD 节，交叉内容（NN-）需在对应第X站节，且含要点列表。"""
    stem = name[:-3]
    if kind == COVERED_KINDS[0]:
        m = re.match(r"^(\d{1,2})-(\d{1,2})-", stem)
        if not m:
            return True
        mm, dd = int(m.group(1)), int(m.group(2))
        return _section_matches(wt_text, re.compile(rf"(?<!\d)0?{mm}-0?{dd}(?!\d)"), name, stem)
    if kind == COVERED_KINDS[2]:
        m = re.match(r"^(\d{1,2})-", stem)
        if not m:
            return True
        station = _ZH_STATION.format(_zh_int(int(m.group(1))))
        return _section_matches(wt_text, re.compile(re.escape(station)), name, stem)
    return True


def problems(repo=REPO, files=None):
    """返回 `(course, rel_path)` 列表；空列表表示已建 Walkthrough 课程全覆盖。"""
    rels = sorted(files) if files is not None else _managed_files(repo)
    wt_by_course = _collect_walkthroughs(repo, rels)
    out = []
    for rel in rels:
        hit = _is_covered_target(repo, rel)
        if not hit:
            continue
        course, kind, name = hit
        wt_text = wt_by_course.get(course)
        if wt_text is None:
            continue
        if (name not in wt_text and name[:-3] not in wt_text) or not _entry_section_ok(wt_text, kind, name):
            out.append((course, rel))
    return out


def heading_problems(repo=REPO, files=None):
    """返回 `(course, heading, hint)` 列表；校验小标题时间戳格式一致性。"""
    rels = sorted(files) if files is not None else _managed_files(repo)
    wt_by_course = _collect_walkthroughs(repo, rels)
    out = []
    for course, wt_text in sorted(wt_by_course.items()):
        headings = [ln[3:].strip() for ln in wt_text.splitlines() if ln.startswith("## ") and ln[3:].strip()]
        has_full_date = any(_FULL_DATE_RE.match(h) for h in headings)
        for h in headings:
            if has_full_date:
                if (h[0].isdigit() and not _FULL_DATE_RE.match(h)) or _ARABIC_STATION_RE.match(h):
                    out.append((
                        course, h,
                        "该 Walkthrough 采用完整时间戳格式，小标题须统一为 `## 202x-xx-xx ｜ ...`（禁短日期 `MM-DD` 或混用「第 N 站」）",
                    ))
            elif h[0].isdigit():
                out.append((
                    course, h,
                    "该 Walkthrough 未使用 `202x-xx-xx` 时间戳开头，禁止任何数字开头的小标题（请改为中文序号或主题名）",
                ))
    return out


def run(_argv):
    """PINNED: 本闸门的中文报告面向仓库维护者单人排查使用，不属于面向终端的通用英文核心消息。"""
    root = os.path.join(REPO, COURSES_DIR)
    if not os.path.isdir(root):
        print(f"Walkthrough 闸门：目录 {COURSES_DIR}/ 不存在（非跳过，请核对仓库根目录）")
        return 1
    rels = _managed_files(REPO)
    wt_courses = sorted(_collect_walkthroughs(REPO, rels))
    if not wt_courses:
        print("Walkthrough 闸门：未发现任何课程 Walkthrough.md（配置或收集异常）")
        return 1
    probs = problems(REPO, files=rels)
    hprobs = heading_problems(REPO, files=rels)
    if not probs and not hprobs:
        print(f"Walkthrough 闸门：OK（{len(wt_courses)} 门已建课程的受管笔记与作业全数覆盖，小标题格式一致）")
        return 0
    if probs:
        print(f"Walkthrough 闸门：{len(probs)} 篇未在所属课程 Walkthrough.md 规范登记")
        for course, rel in probs:
            print(
                f"  · [{course}] {rel} -> 需在 {COURSES_DIR}/{course}/{WALKTHROUGH} "
                "新建含对应 MM-DD 或第X站的 ## 小节（带「- 」要点）并挂入该文件链接（禁止只把裸链接拼在旧节末尾）"
            )
    if hprobs:
        print(f"Walkthrough 闸门：{len(hprobs)} 条小标题不符合时间戳格式规范")
        for course, heading, hint in hprobs:
            print(f"  · [{course}] ## {heading} -> {hint}")
    return 1


def _with_tree(files_map, fn):
    import shutil  # noqa: PLC0415
    import tempfile  # noqa: PLC0415

    d = tempfile.mkdtemp()
    try:
        for rel, content in files_map.items():
            full = os.path.join(d, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(content)
        return fn(d, sorted(files_map.keys()))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _heading_mode_cases(wt_rel):
    """Heading format enforcement self-test cases (split from _cases for C901)."""
    def heading_date_mode_enforced():
        wt_ok = "# WT\n\n## 2026-12-17 ｜ A\n\n- p\n\n## 符号卡\n"
        wt_short = "# WT\n\n## 2026-12-17 ｜ A\n\n## 12-18：B\n"
        wt_mixed = "# WT\n\n## 2026-12-17 ｜ A\n\n## 第 20 站：B（12-18）\n"
        return (
            _with_tree({wt_rel: wt_ok}, lambda d, fs: heading_problems(d, files=fs) == [])
            and _with_tree({wt_rel: wt_short}, lambda d, fs: len(heading_problems(d, files=fs)) == 1)
            and _with_tree({wt_rel: wt_mixed}, lambda d, fs: len(heading_problems(d, files=fs)) == 1)
        )

    def heading_nondate_mode_enforced():
        s1 = _ZH_STATION.format(_zh_int(1))
        wt_ok = f"# WT\n\n## {s1} · A\n"
        wt_bad = f"# WT\n\n## {s1} · A\n\n## 12-17：B\n"
        return (
            _with_tree({wt_rel: wt_ok}, lambda d, fs: heading_problems(d, files=fs) == [])
            and _with_tree({wt_rel: wt_bad}, lambda d, fs: len(heading_problems(d, files=fs)) == 1)
        )

    return [
        ("heading_date_mode_enforced", heading_date_mode_enforced),
        ("heading_nondate_mode_enforced", heading_nondate_mode_enforced),
    ]


def _cases():
    """纯函数自证：构造临时课程树验证覆盖、漏篇与无 Walkthrough 豁免。"""
    wt_rel = f"{COURSES_DIR}/A/{WALKTHROUGH}"
    note_dir = f"{COURSES_DIR}/A/{COVERED_KINDS[0]}"
    hw_dir = f"{COURSES_DIR}/A/{COVERED_KINDS[1]}"

    def covered_passes():
        tree = {
            wt_rel: (
                "# WT\n\n## 2026-09-20 ｜ intro\n\n- **p1**：v1\n\n"
                f"→ [note1]({COVERED_KINDS[0]}/09-20-note1.md)\n"
                f"- hw1 ([hw1]({COVERED_KINDS[1]}/hw1.md))\n"
            ),
            f"{note_dir}/09-20-note1.md": "# note1\n",
            f"{note_dir}/index.md": "# idx\n",
            f"{hw_dir}/hw1.md": "# hw1\n",
        }
        return _with_tree(tree, lambda d, fs: problems(d, files=fs) == [])

    def missing_note_caught():
        n_rel = f"{note_dir}/10-01-new.md"
        return _with_tree({wt_rel: "# WT\n", n_rel: "# new\n"}, lambda d, fs: problems(d, files=fs) == [("A", n_rel)])

    def bare_link_in_old_section_caught():
        n_rel = f"{note_dir}/12-03-new.md"
        wt = f"# WT\n\n## 2026-11-19 ｜ old\n\n- **p1**：v1\n\n→ [new]({COVERED_KINDS[0]}/12-03-new.md)\n"
        return _with_tree({wt_rel: wt, n_rel: "# new\n"}, lambda d, fs: problems(d, files=fs) == [("A", n_rel)])

    def heading_without_bullets_caught():
        n_rel = f"{note_dir}/12-03-new.md"
        wt = f"# WT\n\n## 2026-12-03 ｜ empty\n\n→ [new]({COVERED_KINDS[0]}/12-03-new.md)\n"
        return _with_tree({wt_rel: wt, n_rel: "# new\n"}, lambda d, fs: problems(d, files=fs) == [("A", n_rel)])

    def missing_homework_caught():
        hw_rel = f"{hw_dir}/hw2.md"
        return _with_tree({wt_rel: "# WT\n", hw_rel: "# hw2\n"}, lambda d, fs: problems(d, files=fs) == [("A", hw_rel)])

    def course_without_walkthrough_exempt():
        tree = {f"{COURSES_DIR}/B/{COVERED_KINDS[0]}/10-26-intro.md": "# intro\n"}
        return _with_tree(tree, lambda d, fs: problems(d, files=fs) == [])

    def cross_station_checked():
        c_dir = f"{COURSES_DIR}/A/{COVERED_KINDS[2]}"
        c_rel = f"{c_dir}/20-motor.md"
        s19 = _ZH_STATION.format(_zh_int(19))
        s20 = _ZH_STATION.format(_zh_int(20))
        bad_wt = f"# WT\n\n## {s19}\n\n- **p1**: v1\n-> [20]({COVERED_KINDS[2]}/20-motor.md)\n"
        good_wt = f"# WT\n\n## {s20} motor\n\n- **p1**: v1\n-> [20]({COVERED_KINDS[2]}/20-motor.md)\n"
        return (
            _with_tree({wt_rel: bad_wt, c_rel: "# 20\n"}, lambda d, fs: problems(d, files=fs) == [("A", c_rel)])
            and _with_tree({wt_rel: good_wt, c_rel: "# 20\n"}, lambda d, fs: problems(d, files=fs) == [])
        )

    return [
        ("covered_notes_and_homework_pass", covered_passes),
        ("missing_note_caught", missing_note_caught),
        ("bare_link_in_old_section_caught", bare_link_in_old_section_caught),
        ("heading_without_bullets_caught", heading_without_bullets_caught),
        ("missing_homework_caught", missing_homework_caught),
        ("course_without_walkthrough_exempt", course_without_walkthrough_exempt),
        ("cross_station_checked", cross_station_checked),
        *_heading_mode_cases(wt_rel),
    ]


GATE = meta("Walkthrough 覆盖闸门",
            "已建 Walkthrough.md 的课程，受管课堂笔记与作业必须在 Walkthrough.md 中有对应入口",
            scopes=("课程总览/*.md",),
            runs_at="commit")

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "gate title: walkthrough", _cases, run))
