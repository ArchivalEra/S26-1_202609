#!/usr/bin/env python3
"""Match Chaoxing homework entries from system `chaoxing-fc works` against `课程总览/*/作业/*.md`."""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class RepoHomework:
    course: str
    rel_path: str
    filename: str
    stem: str
    name: str
    h1: str
    date: str
    sources: tuple[str, ...]
    issues: tuple[int, ...]
    in_walkthrough: bool
    raw_text: str


@dataclass(frozen=True)
class ChaoxingItem:
    name: str
    status: str
    course_raw: str
    course: str
    remaining: str
    taskref_id: str
    course_id: str
    clazz_id: str
    work_id: str
    deadline_iso: str
    raw_text: str


@dataclass(frozen=True)
class MatchResult:
    item: ChaoxingItem
    state: str  # MISSING | PENDING_ISSUE | COVERED
    matched: RepoHomework | None
    score: int
    reason: str


def _git_repo_root() -> Path | None:
    try:
        top = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        cand = Path(top) if top else None
        return cand if (cand and (cand / "课程总览").is_dir()) else None
    except Exception:
        return None


def detect_repo(explicit: str | None = None) -> Path:
    """Resolve the target course repository root containing `课程总览/`."""
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if not (p / "课程总览").is_dir():
            raise FileNotFoundError(f"指定的仓库缺少 课程总览/ 目录：{p}")
        return p

    cwd = Path.cwd().resolve()
    for base in (cwd, *cwd.parents):
        if (base / "课程总览").is_dir():
            return base
    git_top = _git_repo_root()
    if git_top is not None:
        return git_top
    raise FileNotFoundError("未找到含 课程总览/ 的课程仓库，请用 --repo 指定路径。")


def _extract_fm_sources(fm: str) -> tuple[str, ...]:
    sources: list[str] = []
    in_sources = False
    for line in fm.splitlines():
        if re.match(r"^sources:\s*(?:\[.*\]|\s*$)", line):
            in_sources = line.rstrip().endswith(":")
            continue
        if in_sources:
            m = re.match(r"^\s*-\s+(.+)$", line)
            if m:
                sources.append(m.group(1).strip().strip("\"'"))
            elif line.strip() and not line.startswith(" "):
                in_sources = False
    return tuple(sources)


def _parse_frontmatter(text: str) -> tuple[str, str, tuple[str, ...]]:
    if not text.startswith("---"):
        return "", "", ()
    parts = text.split("---", 2)
    if len(parts) < 3:
        return "", "", ()
    fm = parts[1]
    name_m = re.search(r"^name:\s*(.+)$", fm, re.M)
    date_m = re.search(r"^date:\s*(.+)$", fm, re.M)
    name = name_m.group(1).strip().strip("\"'") if name_m else ""
    date = date_m.group(1).strip().strip("\"'") if date_m else ""
    return name, date, _extract_fm_sources(fm)


def scan_repo_homeworks(repo: Path) -> list[RepoHomework]:
    """Read all `课程总览/*/作业/*.md` files (excluding `index.md`)."""
    courses_root = repo / "课程总览"
    records: list[RepoHomework] = []

    for course_dir in sorted(courses_root.iterdir()):
        if not course_dir.is_dir():
            continue
        hw_dir = course_dir / "作业"
        if not hw_dir.is_dir():
            continue
        course = course_dir.name
        wt_path = course_dir / "Walkthrough.md"
        wt_text = wt_path.read_text(encoding="utf-8") if wt_path.is_file() else ""

        for md in sorted(hw_dir.glob("*.md")):
            if md.name == "index.md":
                continue
            text = md.read_text(encoding="utf-8")
            name, date, sources = _parse_frontmatter(text)
            h1_m = re.search(r"^#\s+(.+)$", text, re.M)
            h1 = h1_m.group(1).strip() if h1_m else md.stem
            boundary_m = re.search(r"^##\s+完成边界\b([\s\S]*)$", text, re.M)
            boundary_text = boundary_m.group(1) if boundary_m else ""
            issues = tuple(
                sorted({int(n) for n in re.findall(r"issue\s*#(\d+)", boundary_text, re.I)})
            )
            in_wt = (f"作业/{md.name}" in wt_text) or (md.name in wt_text)
            records.append(
                RepoHomework(
                    course=course,
                    rel_path=md.relative_to(repo).as_posix(),
                    filename=md.name,
                    stem=md.stem,
                    name=name or md.stem,
                    h1=h1,
                    date=date,
                    sources=sources,
                    issues=issues,
                    in_walkthrough=in_wt,
                    raw_text=text,
                )
            )
    return records


def normalize_course(course_raw: str) -> str:
    """Map Chaoxing course display names to canonical `课程总览/<course>` directory names."""
    s = course_raw.strip()
    if not s:
        return "未分类"
    if "工程数学" in s or "线性代数" in s or "概率" in s:
        return "工程数学"
    if "电子技术" in s or "模电" in s or "数电" in s:
        return "电子技术"
    if "电机学" in s or "电机" in s:
        return "电机学"
    if "电路原理" in s or "电路" in s:
        return "电路原理"
    if "电力大数据" in s or "人工智能" in s:
        return "电力大数据与人工智能"
    if "电气前沿" in s:
        return "电气前沿"
    return s


def _extract_status_from_text(text: str) -> str:
    for cand in ("未提交", "待批阅", "已完成", "已过期", "已退回"):
        if cand in text:
            return cand
    return ""


def parse_chaoxing_item(raw: dict) -> ChaoxingItem:
    """Parse one entry from `chaoxing-fc works` JSON (or legacy raw dict)."""
    lbl = html.unescape(str(raw.get("lbl") or ""))
    text = html.unescape(str(raw.get("raw_text") or raw.get("text") or ""))
    name = html.unescape(str(raw.get("title") or raw.get("name") or "")).strip()
    data_url = str(raw.get("data_url") or raw.get("data") or "").strip()

    if not name and text:
        name = text.split()[0]

    st_m = re.search(r"作业状态(.+?)所属课程", lbl)
    status = (
        str(raw.get("raw_status") or "").strip()
        or (st_m.group(1).strip() if st_m else "")
        or str(raw.get("status") or "").strip()
        or _extract_status_from_text(text)
    )

    crs_m = re.search(r"所属课程(.+?)(?:剩余|$)", lbl)
    course_raw = (
        str(raw.get("course_name") or raw.get("course_raw") or raw.get("course") or "").strip()
        or (crs_m.group(1).strip() if crs_m else "")
    )

    rem_m = re.search(r"剩余(?:时间)?(?:剩余)?(.+)$", lbl)
    remaining = str(raw.get("remaining") or (rem_m.group(1).strip() if rem_m else "")).strip()

    q = parse_qs(urlsplit(data_url).query)
    taskref_id = str(raw.get("taskref_id") or raw.get("taskrefId") or (q.get("taskrefId") or [""])[0])
    course_id = str(raw.get("course_id") or raw.get("courseId") or (q.get("courseId") or [""])[0])
    clazz_id = str(raw.get("clazz_id") or raw.get("clazzId") or (q.get("clazzId") or [""])[0])
    work_id = str(raw.get("work_id") or raw.get("workId") or "")
    deadline_iso = str(raw.get("deadline_iso") or "")

    return ChaoxingItem(
        name=name,
        status=status,
        course_raw=course_raw,
        course=normalize_course(course_raw),
        remaining=remaining,
        taskref_id=taskref_id,
        course_id=course_id,
        clazz_id=clazz_id,
        work_id=work_id,
        deadline_iso=deadline_iso,
        raw_text=text,
    )


def _norm_key(s: str) -> str:
    s = s.lower()
    s = re.sub(r"^(?:学习通任务|学习通作业|学习通)\s*", "", s)
    return re.sub(r"[\s\-_—–·.,:：()（）\[\]【】《》§]+", "", s)


def _core_key(s: str) -> str:
    s = re.sub(r"[（(][^（）()]*[)）]", "", s)
    s = re.sub(r"(?:-?副本)+$", "", s.strip())
    return _norm_key(s)


def _extract_dates(s: str) -> set[tuple[int | None, int, int]]:
    dates: set[tuple[int | None, int, int]] = set()
    for m in re.finditer(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", s):
        dates.add((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    for m in re.finditer(r"(?<!\d)(\d{1,2})[-月](\d{1,2})日?(?!\d)", s):
        dates.add((None, int(m.group(1)), int(m.group(2))))
    return dates


def _extract_section_tokens(s: str) -> set[str]:
    tokens: set[str] = set()
    for m in re.finditer(r"(?<!\d)(\d+(?:\.\d+)+(?:-\d+)?)(?!\d)", s):
        tokens.add(m.group(1))
    for m in re.finditer(
        r"(作业\s*\d+|第\s*[一二三四五六七八九十\d]+\s*[章讲次]|实验\s*[一二三四五六七八九十\d]+|期中)",
        s,
    ):
        tokens.add(re.sub(r"\s+", "", m.group(1)))
    return tokens


def _type_incompatible(item: ChaoxingItem, hw: RepoHomework) -> bool:
    if item.course != "未分类" and hw.course != item.course:
        return True
    hw_meta_text = " ".join([hw.stem, hw.name, hw.h1, *hw.sources])
    if "主观题" in item.name and "主观题" not in hw_meta_text:
        return True
    if "客观题" in item.name and "主观题" in hw_meta_text and "客观题" not in hw_meta_text:
        return True
    return "课前预习" in item.name and "课前预习" not in hw_meta_text


def _match_by_norm(n_item: str, norm_cands: list[str]) -> tuple[int, str]:
    if not n_item:
        return 0, ""
    if n_item in norm_cands[:3]:
        return 100, "标题精确匹配"
    if len(n_item) < 3:
        return 0, ""
    for idx, nc in enumerate(norm_cands):
        if len(nc) < 3:
            continue
        if n_item == nc:
            return 95, "sources 精确匹配"
        if n_item in nc or nc in n_item:
            return 85, ("标题包含匹配" if idx < 3 else "sources 包含匹配")
    return 0, ""


def _match_by_name(item_name: str, candidates: list[str]) -> tuple[int, str]:
    norm_cands = [_norm_key(c) for c in candidates if c]
    score, reason = _match_by_norm(_norm_key(item_name), norm_cands)
    if score:
        return score, reason
    c_item = _core_key(item_name)
    if len(c_item) < 5:
        return 0, ""
    for idx, raw_cand in enumerate(candidates):
        if _core_key(raw_cand) == c_item:
            return 90, ("标题去括号匹配" if idx < 3 else "sources 去括号匹配")
    return 0, ""


def _match_by_date(item: ChaoxingItem, hw: RepoHomework) -> tuple[int, str]:
    item_dates = _extract_dates(item.name + " " + item.raw_text)
    hw_dates = _extract_dates(" ".join([hw.stem, hw.name]))
    for iy, im, iday in item_dates:
        for hy, hm, hday in hw_dates:
            if im == hm and iday == hday and (iy is None or hy is None or iy == hy):
                return 80, f"日期匹配 {im:02d}-{iday:02d}"
    return 0, ""


def _score_pair(item: ChaoxingItem, hw: RepoHomework) -> tuple[int, str]:
    if _type_incompatible(item, hw):
        return 0, ""
    if len(item.taskref_id) >= 6 and re.search(
        rf"(?<!\d){re.escape(item.taskref_id)}(?!\d)", hw.raw_text
    ):
        return 120, f"taskrefId={item.taskref_id}"
    candidates = [hw.stem, hw.name, hw.h1, *hw.sources]
    name_score, name_reason = _match_by_name(item.name, candidates)
    if name_score:
        return name_score, name_reason
    date_score, date_reason = _match_by_date(item, hw)
    if date_score:
        return date_score, date_reason
    overlap = _extract_section_tokens(item.name) & _extract_section_tokens(
        " ".join([hw.stem, hw.name, *hw.sources])
    )
    if overlap:
        return 75, f"编号匹配 {','.join(sorted(overlap))}"
    return 0, ""


def diff_homeworks(
    items: list[ChaoxingItem],
    repo_hws: list[RepoHomework],
) -> tuple[list[MatchResult], list[RepoHomework]]:
    """Compare Chaoxing items against local repo homeworks."""
    results: list[MatchResult] = []
    matched_paths: set[str] = set()

    for item in items:
        best_hw: RepoHomework | None = None
        best_score = 0
        best_reason = ""
        for hw in repo_hws:
            sc, reason = _score_pair(item, hw)
            if sc > best_score:
                best_score, best_hw, best_reason = sc, hw, reason

        if best_hw is None or best_score < 70:
            results.append(
                MatchResult(
                    item=item,
                    state="MISSING",
                    matched=None,
                    score=0,
                    reason="仓内无对应作业页",
                )
            )
            continue

        matched_paths.add(best_hw.rel_path)
        state = "PENDING_ISSUE" if best_hw.issues else "COVERED"
        results.append(
            MatchResult(
                item=item,
                state=state,
                matched=best_hw,
                score=best_score,
                reason=best_reason,
            )
        )

    repo_only = [hw for hw in repo_hws if hw.rel_path not in matched_paths]
    return results, repo_only


def _fetch_from_chaoxing_fc() -> tuple[list[dict], list[str]]:
    proc = subprocess.run(
        ["chaoxing-fc", "works"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        raise SystemExit(proc.returncode)
    payload = json.loads(proc.stdout)
    if isinstance(payload, list):
        return payload, []
    return list(payload.get("items") or []), list(payload.get("warnings") or [])


def _load_from_json(path: Path) -> tuple[list[dict], list[str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return payload, []
    return list(payload.get("items") or []), list(payload.get("warnings") or [])


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chaoxing-diff",
        description="调用系统 chaoxing-fc works 并与本地 课程总览/*/作业/ 自动比对。",
    )
    parser.add_argument("--repo", default=None, help="课程仓库根目录（默认自动定位）")
    parser.add_argument("--from-json", default=None, help="直接读取本地 chaoxing-fc works JSON")
    parser.add_argument("--dump-list", default=None, help="把本次拉到的原始清单 JSON 另存到此路径")
    parser.add_argument("-c", "--course", default=None, help="只看指定课程（如 电子技术 / 电机学）")
    parser.add_argument("--unsubmitted", action="store_true", help="只筛选状态为「未提交」的条目")
    parser.add_argument("--missing-only", action="store_true", help="只显示 MISSING 与 PENDING_ISSUE")
    parser.add_argument("--show-repo-only", action="store_true", help="也列出仅仓内存在的作业页")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    return parser


def _to_json_payload(
    results: list[MatchResult],
    repo_only: list[RepoHomework],
    repo: Path,
    warnings: list[str],
) -> dict:
    counts = {
        "total_chaoxing": len(results),
        "missing": sum(1 for r in results if r.state == "MISSING"),
        "pending_issue": sum(1 for r in results if r.state == "PENDING_ISSUE"),
        "covered": sum(1 for r in results if r.state == "COVERED"),
        "repo_only": len(repo_only),
    }
    return {
        "repo": str(repo),
        "counts": counts,
        "warnings": warnings,
        "items": [
            {
                "state": r.state,
                "course": r.item.course,
                "course_raw": r.item.course_raw,
                "name": r.item.name,
                "status": r.item.status,
                "remaining": r.item.remaining,
                "deadline_iso": r.item.deadline_iso,
                "work_id": r.item.work_id,
                "taskrefId": r.item.taskref_id,
                "match_score": r.score,
                "match_reason": r.reason,
                "repo_path": r.matched.rel_path if r.matched else None,
                "issues": list(r.matched.issues) if r.matched else [],
                "in_walkthrough": r.matched.in_walkthrough if r.matched else False,
            }
            for r in results
        ],
        "repo_only": [
            {
                "course": h.course,
                "repo_path": h.rel_path,
                "name": h.name,
                "date": h.date,
                "issues": list(h.issues),
                "in_walkthrough": h.in_walkthrough,
            }
            for h in repo_only
        ],
    }


def _print_human(
    results: list[MatchResult],
    repo_only: list[RepoHomework],
    warnings: list[str],
    args: argparse.Namespace,
) -> None:
    missing = [r for r in results if r.state == "MISSING"]
    pending = [r for r in results if r.state == "PENDING_ISSUE"]
    covered = [r for r in results if r.state == "COVERED"]
    print(
        f"学习通清单 {len(results)} 条：未建页 {len(missing)} | 有未结 issue {len(pending)} | 已收口 {len(covered)} | 仅仓内历史 {len(repo_only)}"
    )
    for w in warnings:
        print(f"提示：{w}", file=sys.stderr)
    if missing:
        print("\n=== [MISSING] 学习通有、仓内未建页 ===")
        for r in missing:
            rem = f" | {r.item.remaining}" if r.item.remaining else ""
            tid = f" (taskrefId={r.item.taskref_id})" if r.item.taskref_id else ""
            print(f"  - [{r.item.course}] {r.item.name} [{r.item.status or '?'}]{rem}{tid}")
    if pending:
        print("\n=== [PENDING_ISSUE] 已建页但仍挂 ## 完成边界 issue ===")
        for r in pending:
            assert r.matched is not None
            iss = ", ".join(f"#{n}" for n in r.matched.issues)
            wt = "" if r.matched.in_walkthrough else " [未进Walkthrough]"
            print(f"  - [{r.item.course}] {r.item.name} -> {r.matched.rel_path} (issue {iss}{wt}; {r.reason})")
    if not args.missing_only and covered:
        print("\n=== [COVERED] 已收口 ===")
        for r in covered:
            assert r.matched is not None
            wt = "" if r.matched.in_walkthrough else " [未进Walkthrough]"
            print(f"  - [{r.item.course}] {r.item.name} -> {r.matched.rel_path}{wt} ({r.reason})")
    if args.show_repo_only and repo_only:
        print("\n=== [REPO_ONLY] 仅仓内存在（本次 works 未列出） ===")
        for h in repo_only:
            iss = f" (issue {','.join(f'#{n}' for n in h.issues)})" if h.issues else ""
            print(f"  - [{h.course}] {h.rel_path}{iss}")


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    repo = detect_repo(args.repo)
    repo_hws = scan_repo_homeworks(repo)

    raw_list, warnings = (
        _load_from_json(Path(args.from_json))
        if args.from_json
        else _fetch_from_chaoxing_fc()
    )

    if args.dump_list:
        dump_p = Path(args.dump_list)
        dump_p.parent.mkdir(parents=True, exist_ok=True)
        dump_p.write_text(
            json.dumps({"items": raw_list, "warnings": warnings}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    items = [parse_chaoxing_item(row) for row in raw_list]
    if args.course:
        items = [it for it in items if args.course in it.course or args.course in it.course_raw]
        repo_hws = [hw for hw in repo_hws if args.course in hw.course]
    if args.unsubmitted:
        items = [it for it in items if "未提交" in it.status]

    results, repo_only = diff_homeworks(items, repo_hws)
    if args.missing_only and args.json:
        results = [r for r in results if r.state != "COVERED"]
    try:
        if args.json:
            print(
                json.dumps(
                    _to_json_payload(results, repo_only, repo, warnings),
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            _print_human(results, repo_only, warnings, args)
    except BrokenPipeError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
