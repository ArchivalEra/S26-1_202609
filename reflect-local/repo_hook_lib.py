#!/usr/bin/env python3
"""
PINNED: Consumer extension for this Chinese-language course archive; all validation rules and Chinese messages are repo-specific data.
Shared snapshot validation for the semester repository.

每次提交时从暂存内容重新生成 README.md 的 AUTO-CATALOG 自动区块（课程目录），
并在各 md frontmatter 推导 `last_updated`：按「该文件自己的最后一次实质修改」推导
  （实质变更 ⇒ 提交当日；未变 ⇒ 最后一次实质修改该文件的提交日期），自动改写入库。

推送前校验待推送提交里的自动区块与目录清单都已同步。
"""
import datetime
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlsplit

START = '<!-- AUTO-CATALOG:START -->'
END = '<!-- AUTO-CATALOG:END -->'
# 2026-10-30 ** **
# ` /` index.md
# /
# (see module docstring)
# (see module docstring)
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
KINDS = ('\u4f5c\u4e1a', '\u6559\u6750\u89e3\u6790', '\u8bfe\u5802\u7b14\u8bb0', '\u539f\u59cb\u8d44\u6599')
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
INDEX_LABEL = '\u5206\u7c7b\u7d22\u5f15'

# (see module docstring)
# (see module docstring)
# (see module docstring)
#
# ** **
# register
# index.md
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
COURSE_SKIPPED_KINDS = {
    '\u5f62\u52bf\u4e0e\u653f\u7b56': ('\u6559\u6750\u89e3\u6790',),
    '\u52b3\u52a8\u6559\u80b2': ('\u6559\u6750\u89e3\u6790',),
    '\u7535\u6c14\u524d\u6cbf': ('\u6559\u6750\u89e3\u6790',),
    '\u7535\u529b\u5927\u6570\u636e\u4e0e\u4eba\u5de5\u667a\u80fd': ('\u6559\u6750\u89e3\u6790',),
    '\u7535\u8def\u539f\u7406': ('\u6559\u6750\u89e3\u6790',),
    '\u7535\u5b50\u6280\u672f': ('\u6559\u6750\u89e3\u6790',),
    # Walkthrough
    '\u901a\u7528\u7535\u6c14': ('\u4f5c\u4e1a', '\u6559\u6750\u89e3\u6790', '\u8bfe\u5802\u7b14\u8bb0', '\u539f\u59cb\u8d44\u6599'),
}


def kinds_of(course):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 该课程应建/应校验的分类，默认即 KINDS，按 COURSE_SKIPPED_KINDS 去掉豁免项。"""
    skipped = COURSE_SKIPPED_KINDS.get(course, ())
    return tuple(kind for kind in KINDS if kind not in skipped)


def git(*args):
    return subprocess.check_output(['git', *args])


def snapshot(ref=None, worktree=False):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    if worktree:
        paths = git('ls-files', '--cached', '--others', '--exclude-standard', '-z')
        return {p.decode(): Path(p.decode()).read_bytes() for p in paths.split(b'\0')
                if p and Path(p.decode()).is_file()}
    if ref is None and git('ls-files', '--unmerged', '-z'):
        raise ValueError('请先解决合并冲突。')
    entries = git('ls-tree', '-r', '-z', ref) if ref else git('ls-files', '--stage', '-z')
    files = {}
    for entry in entries.split(b'\0'):
        if not entry:
            continue
        metadata, path = entry.split(b'\t', 1)
        fields = metadata.split()
        mode, oid = fields[0], fields[2] if ref else fields[1]
        if mode not in (b'100644', b'100755'):
            raise ValueError(f'资料库仅支持普通文件：{path.decode()}')
        files[path.decode()] = git('cat-file', 'blob', oid.decode())
    return files


def classify(path):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    parts = PurePosixPath(path).parts
    if len(parts) >= 4 and parts[0] == '课程总览' and parts[2] in KINDS and parts[-1] != 'index.md':
        return parts[1], parts[2]
    return None


def courses(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    return sorted({PurePosixPath(p).parts[1] for p in files
                   if p.startswith('课程总览/') and len(PurePosixPath(p).parts) == 3
                   and p.endswith('/index.md')})


def count_kind(files, course, kind):
    return sum(1 for p in files if classify(p) == (course, kind))


def render(readme, files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. README 的 AUTO-CATALOG 区块（2026-10-17 瘦身：不再平铺资料清单）。

    平铺目录与「课程首页 → 分类 index」两层完全重复（三层登记），483 行的 README
    79% 是它。现在只生成**课程一行摘要**——门数与每课资料计数；细节看各课 index。
    digest 保留（内容摘要仍是「仓库变了没」的硬判据）。
    """
    if readme.count(START) != 1 or readme.count(END) != 1 or readme.index(START) > readme.index(END):
        raise ValueError('README.md 必须包含唯一且顺序正确的 AUTO-CATALOG 起止标记。')
    before, rest = readme.split(START)
    _, after = rest.split(END)
    digest = hashlib.sha256()
    names = courses(files)
    for path, data in sorted(files.items()):
        if path != 'README.md':
            digest.update(path.encode() + b'\0' + hashlib.sha256(data).digest())
    total = sum(1 for p in files if classify(p))
    lines = ['## 课程目录', '',
             '| 课程 | 资料数 | 入口 |',
             '| :--- | ---: | :--- |']
    for course in names:
        n = sum(1 for p in files if classify(p) and classify(p)[0] == course)
        lines.append(f'| {course} | {n} | [进入](./{quote("课程总览/" + course + "/index.md")}) |')
    lines.extend(['', f'共 **{len(names)}** 门课程、**{total}** 份资料。',
                  f'<!-- 仓库内容摘要（不含 README）：{digest.hexdigest()} -->'])
    return before + START + '\n\n' + '\n'.join(lines) + '\n\n' + END + after


def whitelist_rules(files):
    return [line.strip() for line in files['.gitignore'].decode().splitlines()
            if line.strip() and not line.lstrip().startswith('#')]


def links(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    text = re.sub(r'```.*?```', '', data.decode(), flags=re.S)
    # 行内代码里的 ]( 不是链接（CommonMark），示例与讨论文本不应被判为失效链接。
    text = re.sub(r'`[^`\n]*`', '', text)
    found = set()
    for target in re.findall(r'\[[^\]\n]*\]\(([^\s)]+)(?:\s+[^)]*)?\)', text):
        target = target.strip('<>')
        parsed = urlsplit(target)
        if parsed.scheme or target.startswith('#') or not parsed.path:
            continue
        found.add(posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(parsed.path))))
    return found


def fragments(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 本文件写下的全部深链接：(目标文件, 锚点)。覆盖 相对.md#锚点 与 同页 #锚点。"""
    text = re.sub(r'```.*?```', '', data.decode(), flags=re.S)
    text = re.sub(r'`[^`\n]*`', '', text)
    found = []
    for target in re.findall(r'\[[^\]\n]*\]\(([^\s)]+)(?:\s+[^)]*)?\)', text):
        target = target.strip('<>')
        parsed = urlsplit(target)
        if not parsed.fragment:
            continue
        if parsed.scheme or not parsed.path:
            found.append((path, unquote(parsed.fragment)))
        else:
            resolved = posixpath.normpath(
                posixpath.join(posixpath.dirname(path), unquote(parsed.path)))
            found.append((resolved, unquote(parsed.fragment)))
    return found


def anchors(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 目标文件里可被深链接命中的锚点集合（近似 站点/build.mjs 的生成规则）：

    ① 折叠面板/令牌的 {#id}（collapse 面板与符号词条都走这个语法）；
    ② 显式 HTML id="…"；
    ③ 符号入门页的 :::glossary-dict table 围栏——每条词条在页面上是 id="<词条id>" 的一行
       （见 站点/symbols/ 与 build.mjs 的 renderDictTable）；
    ④ 标题 slug——行内公式剔除后小写、非字词序列转单个 -、去首尾 -；
       重复 slug 依次追加 -2、-3……与渲染器的逐页去重规则一致。
    代码围栏内的内容不算锚点。近似点：标题里的公式按「整体剔除」处理，
    而渲染器会保留其纯文本——因此含公式的标题请用面板锚点或显式 id 深链接。
    """
    text = re.sub(r'```.*?```', '', data.decode(), flags=re.S)
    ids = set(re.findall(r'\{#([A-Za-z_][A-Za-z0-9_-]*)\}', text))
    ids |= set(re.findall(r'\bid="([^"]+)"', text))
    for block in re.findall(r'^:::glossary-dict[ \t]+table[ \t]*$(.*?)^:{3,}[ \t]*$', text, flags=re.S | re.M):
        ids |= set(re.findall(r'^([A-Za-z_][A-Za-z0-9_-]*)[ \t]*\|', block, flags=re.M))
    used = set()
    for line in text.splitlines():
        if not re.match(r'#{1,6}\s', line):
            continue
        h = re.sub(r'\$[^$]*\$', ' ', line)
        h = re.sub(r'<[^>]+>', '', h)
        h = re.sub(r'^#{1,6}\s+', '', h).strip()
        slug = re.sub(r'[^\w\u4e00-\u9fa5]+', '-', h).strip('-').lower()
        if not slug:
            continue
        if slug in used:
            n = 2
            while f'{slug}-{n}' in used:
                n += 1
            slug = f'{slug}-{n}'
        used.add(slug)
    return ids | used


def check_fragments(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 深链接锚点校验：xxx.md#锚点 与同页 #锚点 的目标必须真实存在。
    目标文件本身缺失由本地链接检查负责；这里只管「文件在、锚点不在」。"""
    for path, data in files.items():
        if not path.endswith('.md') or path.startswith('模板/'):
            continue
        for target, fragment in fragments(path, data):
            if target not in files:
                continue
            if fragment not in anchors(target, files[target]):
                raise ValueError(f'深链接锚点失效：{path} → {target}#{fragment}')


def _validate_whitelist(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    if '.gitignore' not in files:
        raise ValueError('缺少精确白名单 .gitignore。')
    rules = whitelist_rules(files)
    if rules[:2] != ['*', '!*/']:
        raise ValueError('白名单必须先使用 * 和 !*/，再列出精确文件路径。')
    allowed = set()
    for rule in rules[2:]:
        path = rule[2:]
        if (not rule.startswith('!/') or not path or any(c in path for c in '*?[]\\')
                or path.endswith('/') or posixpath.normpath(path) != path
                or path.startswith('/') or '..' in PurePosixPath(path).parts):
            raise ValueError(f'非法精确白名单：{rule}')
        allowed.add(path)
    missing = set(files) - allowed
    if missing:
        raise ValueError('文件未列入精确白名单：' + ', '.join(sorted(missing)))


def _parse_course_status_rows(readme):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    m = re.search(r'<!-- COURSE-STATUS:START -->(.*?)<!-- COURSE-STATUS:END -->',
                  readme, flags=re.S)
    if not m:
        raise ValueError('README.md 缺 COURSE-STATUS 块——课程状态的唯一产地，别删。')
    status_rows = {}
    for line in m.group(1).splitlines():
        row = re.fullmatch(r'\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|', line.strip())
        if not row:
            continue
        name, status = row.group(1), row.group(2)
        if name == '课程' or set(name) <= set('-: '):
            continue
        if status not in ('开课', '结课'):
            raise ValueError(
                f'README 课程状态表：{name} 的状态「{status}」非法——只允许「开课」或「结课」两档。')
        status_rows[name] = status
    if not status_rows:
        raise ValueError('README 的 COURSE-STATUS 块里一条课程都没有——空不是通过。')
    return status_rows


def _validate_course_status(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    if 'README.md' in files:
        status_rows = _parse_course_status_rows(files['README.md'].decode())
        for course in courses(files):
            if course not in status_rows:
                raise ValueError(f'README 课程状态表漏了「{course}」——每门课都要有一行状态。')
    for path, data in files.items():
        if path.startswith('课程总览/') and path.endswith('.md') and re.search(r'(?m)^status:', data.decode()):
            raise ValueError(
                f'{path} 写了 status —— 课程状态由 README 的 COURSE-STATUS 块统一给出，'
                '资料页不写（构建期自动继承）。')


def _validate_course_page(files, path):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    name = PurePosixPath(path).name
    if not name.endswith('.md') or not path.startswith('课程总览/') or name == 'index.md':
        return
    nav_label = _nav_label_of(files, path)
    if nav_label is not None:
        expect = nav_label + '.md'
        if name != expect:
            raise ValueError(
                f'文件名必须与侧栏标签逐字一致：本页侧栏写「{nav_label}」，'
                f'所以文件应叫「{expect}」，实际是「{name}」（{path}）。'
                '三条结构（网址/侧栏/面包屑）以网址为准，改哪边都要两边一起改。')
    category = classify(path)
    if category is None:
        return
    course, kind = category
    index = f'课程总览/{course}/{kind}/index.md'
    candidates = [index]
    if kind == '教材解析':
        prefix = f'课程总览/{course}/教材解析/'
        candidates += sorted(p for p in files if p.startswith(prefix) and p.endswith('/index.md'))
    if not any(c in files and path in links(c, files[c]) for c in candidates):
        raise ValueError(
            f'资料未登记到分类索引 {index}'
            + ('（或其分部索引）' if kind == '教材解析' else '')
            + f'：{path}')


def _validate_local_links(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    for path, data in files.items():
        if not path.endswith('.md') or path.startswith('模板/'):
            continue
        for target in links(path, data):
            if target not in files and not any(p.startswith(target.rstrip('/') + '/') for p in files):
                raise ValueError(f'本地链接失效：{path} → {target}')


def _validate_course_indexes(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    names = {PurePosixPath(p).parts[1] for p in files if p.startswith('课程总览/') and len(PurePosixPath(p).parts) >= 3}
    for course in names:
        course_index = f'课程总览/{course}/index.md'
        if '课程总览/index.md' not in files or course_index not in links('课程总览/index.md', files['课程总览/index.md']):
            raise ValueError(f'课程未登记到课程总索引：{course}')
        if course_index not in files:
            raise ValueError(f'缺少课程入口：{course_index}')
        for kind in kinds_of(course):
            index = f'课程总览/{course}/{kind}/index.md'
            if index not in files or index not in links(course_index, files[course_index]):
                raise ValueError(f'课程入口缺少分类链接：{index}')


COURSE_BANNED_RE = re.compile(
    r'\u5168\u7ad9\u5b9a\u6848|\u5168\u7ad9\u7edf\u4e00|\u672c\u8bfe\u9875\u9762\u5df2\u6309|\d{4}-\d{2}-\d{2}\s*(?:\u7ad9\u957f|\u7528\u6237|\u5168\u7ad9)?\u5b9a\u6848'
    r'|\d{4}-\d{2}-\d{2}\s*\u53e3\u5f84\u7edf\u4e00|\u6309\u65b0\u9aa8\u67b6|\u65b0\u9aa8\u67b6(?:\u8fc1\u79fb|\u91cd\u6392|\u5199)'
    r'|\u6765\u6e90\u6536\u8fdb\u6c14\u6ce1|\u51fa\u5904\u5728\u6c14\u6ce1|\u5b8c\u6210\u8fb9\u754c\s*(?:\u538b\u5230|\u2264)\s*150'
    r'|\u9762\u677f\u6807\u9898\u53ea\u5199\u6807\u7b7e|\u8d44\u6599\u9875\u96f6\u672a\u7adf\u8868\u8ff0|\u5e9f\u9664\u300c\u6761\u4ef6\u5907\u6ce8\u300d|\u4e0d\u518d\u767b\u8bb0\s*SHA-256'
    r'|\u53d7\u7ba1\u9875\u9762\u6267\u884c\u6807\u9898\u767d\u540d\u5355|\u65bd\u5de5\u65e5\u5fd7'
)
INDEX_BANNED_RE = re.compile(
    r'##\s*(?:\u4f5c\u4e1a\u8bb0\u5f55\u7684\u7ec4\u7ec7\u65b9\u5f0f|\u547d\u540d\u4e0e\u5199\u4f5c\u89c4\u5219)|double-sign|triple-sign'
    r'|\u4e24\u9053\u95f8|\u4e09\u9053\u95f8|\u7981\u6b62\u53cd\u4eba\u7c7b|\u76f2\u6d4b\u53cc\u7b7e|\u56fe\u5143\u7ba1\u7ebf\u5df2\u9000\u5f79'
    r'|check-markdown\.py|solution-discipline|SHA-256|\u6821\u9a8c\u548c|\u8e29\u5751|\u56de\u704c|\u8865\u8dd1'
)
FM_KEY_RE = re.compile(r'^(?:id|spec_version):')
DEPRECATED_FM_KEYS = ('stewards', 'category', 'course', 'tags', 'status')
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
ALLOWED_FM_KEYS = frozenset({
    'id', 'name', 'type', 'spec_version', 'title',
    'last_updated', 'date', 'sources',
    '\u7b26\u53f7\u6392\u9664', '\u7b26\u53f7\u6392\u9664\u516c\u5f0f', '\u7b26\u53f7\u5f3a\u5236',
})
TABLE_SEP_RE = re.compile(r'^\s*\|(?:\s*:?-{2,}:?\s*\|)+\s*$')
MD_LINK_RE = re.compile(r'\[[^\]\n]*\]\(([^\s)#]+\.md)(#[^)\s]*)?\)')


def _check_frontmatter_prefix(path, lines):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    if not lines or lines[0] == '---':
        return None
    has_stray = lines[0].rstrip().endswith('---') or any(FM_KEY_RE.match(ln) for ln in lines[:15])
    if has_stray:
        return f'{path}：frontmatter 之前出现游离文本（第 1 行必须为 `---`），请删去第 1 行多余前缀'
    return None


def _check_index_structure(path, body):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    hit = INDEX_BANNED_RE.search(body)
    if hit:
        return f'{path}：索引页不得包含维护/施工套话「{hit.group(0)}」，请精简为面向读者的纯导航与摘要'
    lines = body.splitlines()
    for i, ln in enumerate(lines, 1):
        if ln.startswith('- ') and '（' in ln and '）' not in ln:
            return f'{path}:{i}：发现未闭合括号的残缺列表项「{ln[:40]}」，请补全或清理'
        if (TABLE_SEP_RE.match(ln) and i + 1 < len(lines)
                and not lines[i].strip() and lines[i + 1].lstrip().startswith('|')):
            return f'{path}:{i}：表头分隔行后存在空行，表格被截断，请删除空行'
    return None


def _check_index_dup_links(path, body):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    parts = PurePosixPath(path).parts
    if len(parts) != 4 or parts[2] not in ('作业', '课堂笔记', '交叉内容'):
        return None
    seen = {}
    for target, frag in MD_LINK_RE.findall(body):
        norm = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(target)))
        key = norm + (unquote(frag) if frag else '')
        seen[key] = seen.get(key, 0) + 1
    dups = [k for k, v in seen.items() if v > 1]
    if dups:
        return f'{path}：索引中重复登记了同一页面（{"、".join(dups)}），请去重'
    return None


def _check_fm_banned_keys(path, text):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    if not text.startswith('---\n'):
        return []
    end = text.find('\n---', 4)
    if end < 0:
        return []
    out = []
    allowed = '、'.join(sorted(ALLOWED_FM_KEYS))
    for ln in text[4:end].splitlines():
        m = re.match(r'^([A-Za-z0-9_\u4e00-\u9fff-]+):', ln)
        if m and m.group(1) not in ALLOWED_FM_KEYS:
            out.append(
                f'{path}：frontmatter 禁止使用非白名单字段「{m.group(1)}」'
                f'（仅允许：{allowed}）。请删除该字段（见 Q21）。'
            )
    return out


def _check_course_md(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    problems = []
    text = data.decode('utf-8', errors='replace')
    err = _check_frontmatter_prefix(path, text.splitlines())
    if err:
        problems.append(err)
    problems.extend(_check_fm_banned_keys(path, text))
    body = re.sub(r'```.*?```', '', text, flags=re.S)
    hit = COURSE_BANNED_RE.search(body)
    if hit:
        problems.append(f'{path}：禁止出现已废止的定案/施工套话「{hit.group(0)}」，请删除')
    if path.endswith('/index.md'):
        problems.extend(m for fn in (_check_index_structure, _check_index_dup_links) if (m := fn(path, body)))
    return problems


def check_content_hygiene(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 拦截课程页/符号页/模板/站点文档的施工脏东西、非白名单 frontmatter 字段与重复索引项。"""
    problems = []
    for path, data in sorted(files.items()):
        if not path.endswith('.md'):
            continue
        if path.startswith('课程总览/'):
            problems.extend(_check_course_md(path, data))
        elif path.startswith(('符号总览/', '模板/')) or (path.startswith('站点/') and path.count('/') == 1):
            problems.extend(_check_fm_banned_keys(path, data.decode('utf-8', errors='replace')))
    if problems:
        raise ValueError('内容卫生检查未过：' + '；'.join(problems))


def validate(files, *, include_exam_prep=True):
    _validate_whitelist(files)
    _validate_course_status(files)
    for path in files:
        _validate_course_page(files, path)
    _validate_local_links(files)
    check_fragments(files)
    _validate_course_indexes(files)
    check_build_targets(files)
    check_nav_coverage(files)
    check_nav_titles(files)
    if include_exam_prep:
        check_exam_prep(files)
    check_content_hygiene(files)


# last_updated 2026-10-17
# last_updated
# git
# ** **
# git add
# (see module docstring)
# / status README
LAST_UPDATED_LINE_RE = re.compile(r'(?m)^(last_updated:[ \t]*"?)([^"\n]*)("?[ \t]*)$')
LAST_UPDATED_FULL_LINE_RE = re.compile(r'(?m)^last_updated:[^\n]*\n?')
OKF_IDENTITY_LINE_RE = re.compile(r'(?m)^(spec_version|id):[^\n]*\n')


def _frontmatter_bounds(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. md 带有效 frontmatter ⇒ (全文文本, end索引)；否则 None。"""
    if not path.endswith('.md'):
        return None
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return None
    if not text.startswith('---\n'):
        return None
    end = text.find('\n---', 4)
    if end < 0:
        return None
    return text, end


def _frontmatter_date_match(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. md 带 frontmatter 且含 last_updated 键 ⇒ (全文文本, 行匹配)；否则 None。"""
    bounds = _frontmatter_bounds(path, data)
    if bounds is None:
        return None
    text, end = bounds
    m = LAST_UPDATED_LINE_RE.search(text[:end])
    return (text, m) if m else None


def _frontmatter_missing_date_slot(path, data, allow_restore=False):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 课程总览下带 id/spec_version 的 OKF md（或需恢复旧键的 md）若缺 last_updated ⇒ (全文, 插入点, 前缀, 后缀)。"""
    bounds = _frontmatter_bounds(path, data)
    if bounds is None:
        return None
    text, end = bounds
    head = text[:end + 1]
    if LAST_UPDATED_FULL_LINE_RE.search(head):
        return None
    if not allow_restore and not (path.startswith('课程总览/') and OKF_IDENTITY_LINE_RE.search(head)):
        return None
    sv = re.search(r'(?m)^spec_version:[^\n]*\n', head)
    pos = sv.end() if sv else end + 1
    return (text, pos, 'last_updated: "', '"\n')


def _skip_deprecated_fm_block(lines, idx, key):
    has_inline_val = bool(re.match(r'^[^:]+:\s*[^#\s]', lines[idx]))
    idx += 1
    if has_inline_val:
        return idx
    while idx < len(lines):
        nxt = lines[idx]
        if nxt.startswith((' ', '\t')) or (nxt.startswith('- ') and key in ('stewards', 'tags')):
            idx += 1
        else:
            break
    return idx


def _strip_deprecated_fm_keys(head):
    lines = head.splitlines(keepends=True)
    kept, i = [], 0
    while i < len(lines):
        m = re.match(r'^([A-Za-z0-9_\u4e00-\u9fff-]+):', lines[i])
        if m and m.group(1) in DEPRECATED_FM_KEYS:
            i = _skip_deprecated_fm_block(lines, i, m.group(1))
        else:
            kept.append(lines[i])
            i += 1
    return ''.join(kept)


def normalized_for_compare(path, data):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 比较用的规范化内容：md 的 last_updated 与已废弃 frontmatter 键整行移除（清理历史废弃键不刷新更新日）。"""
    bounds = _frontmatter_bounds(path, data)
    if bounds is None:
        return data
    text, end = bounds
    head = LAST_UPDATED_FULL_LINE_RE.sub('', text[:end + 1])
    head = _strip_deprecated_fm_keys(head)
    return (head + text[end + 1:]).encode('utf-8')


def _git_blob(ref, path):
    result = subprocess.run(['git', 'cat-file', 'blob', f'{ref}:{path}'],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return result.stdout if result.returncode == 0 else None


def _first_substantive_date(path, commits):
    for commit, date in commits:
        new = _git_blob(commit, path)
        old = _git_blob(commit + '^', path)
        if new is not None and (old is None or normalized_for_compare(path, new) != normalized_for_compare(path, old)):
            return date
    return None


def last_commit_dates(paths):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 每个路径最后一次**实质**修改的提交日期（YYYY-MM-DD）。

    git log 新→旧拿候选提交（core.quotePath=off——中文路径不转义成八进制，
    否则永远查不到、全部回退成「今天」）；每个路径从最新候选往回走，
    剥掉 last_updated 行比较前后 blob——只有实质变更的提交才算数，
    钩子自己改写日期产生的提交被跳过，日期因此收敛不漂。
    """
    if not paths:
        return {}
    candidates = {}
    current = None
    out = git('-c', 'core.quotePath=off', 'log', '--date=short',
              '--format=@%H %ad', '--name-only', '--no-renames').decode('utf-8')
    for line in out.splitlines():
        if line.startswith('@'):
            current = tuple(line[1:].split(' ', 1))
        elif line and current is not None:
            candidates.setdefault(line, []).append(current)
    dates = {}
    for path in paths:
        hit = _first_substantive_date(path, candidates.get(path, ()))
        if hit is not None:
            dates[path] = hit
    return dates


def _apply_last_updated_targets(files, entries, targets, today, worktree):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    changed = []
    for path, text, start, end, prefix, suffix in entries:
        target = targets.get(path, today)
        replacement = prefix + target + suffix
        if text[start:end] == replacement:
            continue
        p = Path(path)
        if not worktree and (not p.is_file() or p.read_bytes() != files[path]):
            print(f'[last_updated] {path}：工作区与暂存不一致，跳过日期对齐')
            continue
        new = (text[:start] + replacement + text[end:]).encode('utf-8')
        p.write_bytes(new)
        files[path] = new
        changed.append(path)
    if changed and not worktree:
        git('add', '--', *changed)
    return changed


def _collect_last_updated_state(files, base):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    items = []
    for path, data in sorted(files.items()):
        if path.startswith('模板/'):
            continue
        cur_hit = _frontmatter_date_match(path, data)
        base_data = base.get(path)
        base_hit = _frontmatter_date_match(path, base_data) if base_data is not None else None
        if cur_hit or base_hit:
            items.append((path, data, cur_hit, base_hit))
            continue
        if _frontmatter_missing_date_slot(path, data) is not None:
            items.append((path, data, None, None))
    return items


def _plan_last_updated_item(path, data, cur_hit, base_hit, target, worktree):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    cur_val = cur_hit[1].group(2).strip() if cur_hit else None
    base_val = base_hit[1].group(2).strip() if base_hit else None
    if not worktree and base_hit is not None and cur_hit is None:
        return None, (
            f'{path}：禁止手动删除 last_updated（推导值应为 "{target}"）。'
            '修法：运行 python3 .githooks/hook_lib.py --worktree 后重新暂存提交。'
        )
    if not worktree and cur_hit is not None and cur_val != target and cur_val != base_val:
        return None, (
            f'{path}：禁止手动修改 last_updated（检测到 "{cur_val}"，推导值应为 "{target}"）。'
            '修法：不要手写该行，运行 python3 .githooks/hook_lib.py --worktree 自动对齐后重新暂存提交。'
        )
    if cur_hit:
        text, m = cur_hit
        return (path, text, m.start(), m.end(), m.group(1), m.group(3)), None
    slot = _frontmatter_missing_date_slot(path, data, allow_restore=base_hit is not None)
    if slot:
        text, pos, prefix, suffix = slot
        return (path, text, pos, pos, prefix, suffix), None
    return None, None


def sync_last_updated(files, base, worktree=False):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. last_updated 为 git 推导字段（禁手动修改/删除）：
    - 正文有改动但未动 last_updated，或缺键 OKF 文档：自动对齐/补入；
    - 手动修改或删除 last_updated：提交模式直接拦停并给出修法，--worktree 模式自动修复。"""
    base = base or {}
    today = datetime.date.today().isoformat()
    items = _collect_last_updated_state(files, base)
    unchanged, targets = [], {}
    for path, data, _cur_hit, _base_hit in items:
        if path not in base or normalized_for_compare(path, data) != normalized_for_compare(path, base[path]):
            targets[path] = today
        else:
            unchanged.append(path)
    targets.update(last_commit_dates(unchanged))

    entries, errors = [], []
    for path, data, cur_hit, base_hit in items:
        entry, err = _plan_last_updated_item(path, data, cur_hit, base_hit, targets.get(path, today), worktree)
        if err:
            errors.append(err)
        elif entry:
            entries.append(entry)
    if errors:
        raise ValueError('last_updated 校验失败（禁止手动修改或删除）：\n  - ' + '\n  - '.join(errors))
    changed = _apply_last_updated_targets(files, entries, targets, today, worktree)
    if changed:
        print(f'last_updated 已按各文件自己的提交日期自动对齐：{len(changed)} 个文件。')
    return changed


def changed_paths(files, base):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 相对基线有变化的路径：新增、删除、修改都算（md 只改 last_updated 行不算）。"""
    def differs(p):
        if p in files and p in base:
            return normalized_for_compare(p, files[p]) != normalized_for_compare(p, base[p])
        return files.get(p) != base.get(p)
    return {p for p in set(files) | set(base) if differs(p)}


def ancestor_indexes(path, files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 该页面的全部祖先 index.md，由近及远，不含自身。

    「父页面」= 最近一级上级目录里的 index.md；它的父页面再往上一级……直到
    `课程/index.md`。中间目录若没建 index.md 就跳过——教材解析的章节目录不单独
    建索引，层级并入最近的分部索引（`第一部分-线性代数/index.md`）。
    """
    parts = PurePosixPath(path).parts
    out, seen = [], set()
    for i in range(len(parts) - 1, 0, -1):
        candidate = (PurePosixPath(*parts[:i]) / 'index.md').as_posix()
        if candidate == path or candidate in seen:
            continue
        seen.add(candidate)
        if candidate in files:
            out.append(candidate)
    return out


def check_index_sync(files, base):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 子页面有变动，父页面必须在同一次提交更新——**层层递进**。

    规则：`课程/` 下任何**页面**（`.md`）实质变化（新增、删除、修改都算；只改
    last_updated 不算，那是推导字段）⇒ 它**每一层**祖先 index.md 都必须同时变化：
    `章节目录里的某节 → 分部索引 → 分类索引 → 课程索引 → 课程总索引`。

    **只算 `.md`**：原始资料里的 `.heic`/`.txt`/`figures/` 是内嵌资产不是页面，
    换一张图不该逼着三层索引一起动；它们归属的登记页（`原始资料/index.md` 等）
    本身是 `.md`，登记变了自然会往上传导。

    **为什么要把链条拉满（2026-10-28 实弹）**：此前只校验「资料 → 分类索引」
    一层，上面两层从无校验。于是 `课程/index.md` 里电子技术长期写着「两次作业」
    （实际六次）、工程数学写着「第 1–2 章教材解析」（实际到第 3 章）——
    摘要页不更新就腐烂，而且腐烂时没有任何信号：构建照过、链接照通、
    读者看到的是一句过期的概述。层级由目录结构决定，不写死层数。
    """
    if base is None:
        return
    changed = changed_paths(files, base)
    missing = {}
    for path in sorted(changed):
        if not path.startswith('课程总览/') or not path.endswith('.md'):
            continue
        for ancestor in ancestor_indexes(path, files):
            if ancestor not in changed:
                missing.setdefault(ancestor, []).append(path)
    if not missing:
        return
    detail = '；'.join(f'{idx}（因 {"、".join(items)}）'
                      for idx, items in sorted(missing.items()))
    raise ValueError(
        '课程资料有变动，必须在同一次提交逐层更新父页面，直到课程总索引——'
        '每一层都要动（父页面指上级目录的 index.md，摘要/入口内容随之更新）：' + detail)


# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
BUILD_SCRIPT = '\u7ad9\u70b9/build.mjs'
# **2026-10-15 ** ` / .mjs` MCP
# import build.mjs
# (see module docstring)
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
PAGE_MANIFEST = '\u7ad9\u70b9/\u9875\u9762\u6e05\u5355.mjs'
TARGET_FILES_RE = re.compile(r'^export const TARGET_FILES = \[(.*?)^\];', re.M | re.S)
# build.mjs
TARGET_FILES_RE_LEGACY = re.compile(r'^const TARGET_FILES = \[(.*?)^\];', re.M | re.S)


def build_targets(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 读出待渲染清单；清单模块与构建脚本都不在变更集里时返回 None。"""
    if PAGE_MANIFEST in files:
        match = TARGET_FILES_RE.search(files[PAGE_MANIFEST].decode())
        if match:
            return re.findall(r"'([^']+)'", match.group(1))
        raise ValueError(f'{PAGE_MANIFEST} 中找不到 TARGET_FILES 清单，无法校验站点渲染范围。')
    if BUILD_SCRIPT in files:
        match = TARGET_FILES_RE_LEGACY.search(files[BUILD_SCRIPT].decode())
        if match:
            return re.findall(r"'([^']+)'", match.group(1))
        raise ValueError(
            f'{BUILD_SCRIPT} 与 {PAGE_MANIFEST} 中都没有 TARGET_FILES 清单，无法校验站点渲染范围。')
    return None


def check_build_targets(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 站点要渲染的文件必须都被 build.mjs 的 TARGET_FILES 覆盖。

    清单是硬编码的（与白名单同理，便于人工确认站点范围），代价是新增资料
    容易漏填——漏填不报错、页面静默不上线。这里把"应渲染"与"清单"对齐：
    清单里列出但仓库没有的文件视为过期条目，仓库有却没列出的视为漏填。
    """
    targets = build_targets(files)
    if targets is None:
        return
    listed = set(targets)
    # 应渲染范围：仓库说明 + 课程目录下所有 Markdown（模板、历史入口除外）
    expected = {'README.md'}
    expected |= {p for p in files
                 if p.startswith('课程总览/') and p.endswith('.md')}
    missing = sorted(expected - listed)
    if missing:
        raise ValueError(f'{BUILD_SCRIPT} 的 TARGET_FILES 漏列以下文件，站点不会渲染它们：'
                         + '、'.join(missing))
    stale = sorted(p for p in listed if p not in files)
    if stale:
        raise ValueError(f'{BUILD_SCRIPT} 的 TARGET_FILES 列了仓库中不存在的文件：'
                         + '、'.join(stale))


# md
# ` .mjs` TARGET_FILES md
# `build.mjs` NAV_STRUCTURE
# ** ** `site_index`
# TARGET_FILES NAV_STRUCTURE
#
# ** ** COURSE_SKIPPED_KINDS
# (see module docstring)
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
NAV_COVERAGE_EXEMPT = {
    '\u7ad9\u70b9/\u7b26\u53f7\u5305/\u901a\u7528.md': '\u8de8\u8bfe\u7a0b\u5171\u7528\u7684\u7b26\u53f7\u5b9a\u4e49\u9875\uff0c\u53ea\u4f5c\u4e3a\u6c14\u6ce1\u300c\u8be6\u7ec6 \u2197\u300d\u7684\u843d\u70b9\u88ab\u5f15\u7528\uff0c'
                          '\u4e0d\u5c5e\u4e8e\u4efb\u4f55\u8bfe\u7a0b\u7684\u5bfc\u822a\u5c42\u7ea7\uff0c\u6545\u4e0d\u6302\u4fa7\u680f\u5165\u53e3\u3002',
    'README.md': '\u7ad9\u70b9\u9996\u9875\uff08\u7f51\u5740\u5c31\u662f /\uff09\u30022026-10-29 \u7ad9\u957f\u5b9a\u6848\uff1a\u4fa7\u680f\u4e0d\u518d\u6302\u300c\u9996\u9875\u300d\u9879\u2014\u2014'
                 '\u56de\u9996\u9875\u7531\u4fa7\u680f\u9876\u90e8\u7684\u54c1\u724c\u533a\u5757\u4e0e\u5927\u6807\u9898\u300cS26-1 \u8bfe\u7a0b\u77e5\u8bc6\u5e93\u300d\u5206\u62c5\u3002'
                 '\u6240\u4ee5\u9996\u9875\u662f\u552f\u4e00\u6ca1\u6709\u4fa7\u680f\u5165\u53e3\u7684\u9875\u9762\u3002',
}


def _skip_quoted_or_comment(text, i):
    ch = text[i]
    if ch in '"\'`':
        quote, j, escaped = ch, i + 1, False
        while j < len(text):
            cur = text[j]
            if escaped:
                escaped = False
            elif cur == '\\':
                escaped = True
            elif cur == quote:
                return j + 1
            j += 1
        return j
    if ch == '/' and text.startswith('//', i):
        nl = text.find('\n', i)
        return len(text) if nl < 0 else nl
    if ch == '/' and text.startswith('/*', i):
        end = text.find('*/', i)
        return len(text) if end < 0 else end + 2
    return None


def _balanced_array(text, marker):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 从 `marker` 之后的首个 `[` 起，按括号配对截出整个数组字面量（返回 None 表示找不到）。"""
    start = text.find(marker)
    start = text.find('[', start + len(marker)) if start >= 0 else -1
    if start < 0:
        return None
    depth, i = 0, start
    while i < len(text):
        jumped = _skip_quoted_or_comment(text, i)
        if jumped is not None:
            i = jumped
            continue
        if text[i] == '[':
            depth += 1
        elif text[i] == ']':
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


def _nav_paths(script_text):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 在 node 里求值 NAV_STRUCTURE，收集所有节点的 `[path, label, depth]`。

    用子进程求值而非正则：结构是嵌套 JS，交给 JS 引擎解析才可靠。
    label 缺失时给空串（对齐检查会跳过这种节点）；`depth` 是节点在侧栏里的层级，
    宽度预算按它算（越深越窄，见 NAV_WIDTH_BUDGET）。
    """
    literal = _balanced_array(script_text, 'const NAV_STRUCTURE =')
    if literal is None:
        return None
    program = (
        'const NAV = ' + literal + ';\n'
        'const out = [];\n'
        '(function walk(nodes, depth) {\n'
        '  for (const node of nodes || []) {\n'
        "    if (typeof node.path === 'string') out.push([node.path, "
        "typeof node.label === 'string' ? node.label : '', depth]);\n"
        '    if (Array.isArray(node.children)) walk(node.children, depth + 1);\n'
        '  }\n'
        '})(NAV, 0);\n'
        'process.stdout.write(JSON.stringify(out));'
    )
    try:
        result = subprocess.run(['node', '-e', program],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError as exc:
        raise ValueError('未找到 node，无法求值 NAV_STRUCTURE——钩子校验侧栏覆盖需要 node。') from exc
    if result.returncode != 0:
        raise ValueError(f'求值 {BUILD_SCRIPT} 的 NAV_STRUCTURE 失败：'
                         + result.stderr.decode().strip())
    return json.loads(result.stdout.decode())



_NAV_LABEL_CACHE = {}


def _nav_label_of(files, path):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 查某个 md 路径在侧栏里的标签；不在侧栏里（或取不到 NAV_STRUCTURE）返回 None。

    为什么要缓存：`_nav_paths` 每次要起一个 node 子进程求值 JS 字面量，
    逐个文件调会把 300 多个文件的检查拖成几十秒。整个提交里 NAV_STRUCTURE 只读一次即可。
    """
    if 'nav' not in _NAV_LABEL_CACHE:
        script = files.get(BUILD_SCRIPT)
        if script is None:
            _NAV_LABEL_CACHE['nav'] = None
        else:
            try:
                rows = _nav_paths(script.decode())
            except (ValueError, UnicodeDecodeError):
                rows = None
            _NAV_LABEL_CACHE['nav'] = (
                {r[0]: r[1] for r in rows} if rows else None)
    table = _NAV_LABEL_CACHE['nav']
    if not table:
        return None
    label = table.get(path)
    return label if label else None


def _h1_title(text):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 页面 H1 标题：首个 `# ` 行的文本；没有 H1 时返回 None。"""
    for line in text.splitlines():
        if line.startswith('# '):
            return line[2:].strip()
    return None


# ** **
# HTML
# (see module docstring)
# CSS + `title`
# ** **


def _norm_title(text):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 标题比较用的规范化：折叠连续空白、去首尾。"""
    return re.sub(r'\s+', ' ', text).strip()


# ** ** 2026-10-28
#
# 320px --sidebar-width 20px padding ~19px
# 14.08px 14.09px Chromium `.drawer-nav-link`
# span
# depth 0 18 1 17 2 15 3 14 4 13 5 11
# ** **
#
# 11
# depth 5 depth 3
# (see module docstring)
NAV_WIDTH_BUDGET = {0: 18, 1: 17, 2: 15, 3: 14, 4: 13, 5: 11}
# (see module docstring)
NAV_WIDTH_BUDGET_FLOOR = 11


def _label_width(text):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 侧栏标签的等效全角宽度：全角/汉字 1.0、ASCII 0.55、空格 0.3。

    与上面实测的「一个全角字 ≈ 14.09px」对表——所以这里算出来的数就是
    「占多少个全角字的宽度」，直接和 NAV_WIDTH_BUDGET 比。
    """
    total = 0.0
    for ch in text:
        if ch == ' ':
            total += 0.3
        elif unicodedata.east_asian_width(ch) in ('W', 'F', 'A'):
            total += 1.0
        elif ch.isascii():
            total += 0.55
        else:
            total += 1.0
    return total


def _check_nav_entry(files, path, label, depth, state):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    mismatch, too_wide, seen = state
    if not path.endswith('.md') or not label or path not in files:
        return
    title = _h1_title(files[path].decode())
    if title is None:
        mismatch.append(f'{path}：页面没有 H1 标题，侧栏标签「{label}」无从对齐')
        return
    want = _norm_title(title)
    if _norm_title(label) != want:
        mismatch.append(f'侧栏写「{label}」，页面是「{want}」 ⇒ label 应改为 '
                        f'{json.dumps(want, ensure_ascii=False)}（{path}）')
    budget = NAV_WIDTH_BUDGET.get(depth, NAV_WIDTH_BUDGET_FLOOR)
    width = _label_width(label)
    if width > budget:
        too_wide.append(f'「{label}」宽 {width:.1f} > 第 {depth} 层预算 {budget}（{path}）')
    seen.setdefault(path, []).append(label)


def check_nav_titles(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 侧栏标签与页面 H1 **必须逐字一致**，且都不得超过该层的宽度预算。"""
    if BUILD_SCRIPT not in files:
        return
    nav = _nav_paths(files[BUILD_SCRIPT].decode())
    if nav is None:
        return
    mismatch, too_wide, seen = [], [], {}
    state = (mismatch, too_wide, seen)
    for path, label, depth in nav:
        _check_nav_entry(files, path, label, depth, state)
    if mismatch:
        raise ValueError(
            '侧栏标签必须与页面 H1 标题逐字一致——一个页面只能有一个正式名字'
            '（侧栏标签即短名，长描述写进正文）：' + '；'.join(mismatch))
    if too_wide:
        raise ValueError(
            '侧栏标签超出该层的宽度预算，会被省略号截断——把名字改短'
            '（长描述写进正文 H2；预算来自真实 Chromium 逐层实测，见 NAV_WIDTH_BUDGET）：'
            + '；'.join(too_wide))
    dup = [f'{p}：{"、".join(f"「{l}」" for l in ls)}'
           for p, ls in seen.items() if len(set(ls)) > 1]
    if dup:
        raise ValueError(
            '同一页面在侧栏里挂了多个不同标签——一个页面只能有一个入口名：'
            + '；'.join(dup))



def check_nav_coverage(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 站点渲染的页面必须都有侧栏入口（TARGET_FILES − NAV_STRUCTURE 非空即失败）。

    资料「存在但不可达」是静默故障：页面照渲染、侧栏无入口、`site_index` 也查不到。
    这里让两个清单（渲染范围 / 侧栏形状）在提交时对齐——有意旁路的页面走
    NAV_COVERAGE_EXEMPT 显式豁免，不豁免的漏项一律报出。
    """
    if BUILD_SCRIPT not in files or PAGE_MANIFEST not in files:
        return
    targets = build_targets(files)
    if targets is None:
        return
    nav = _nav_paths(files[BUILD_SCRIPT].decode())
    if nav is None:
        # 找不到 NAV_STRUCTURE 定义（脚本被替换/改名）时跳过本校验：yaml 结构本就可能变，
        # 真正该拦的是「清单里的页面没有侧栏入口」，别在定义缺失时误伤。
        return
    covered = {path for path, _, _ in nav} | set(NAV_COVERAGE_EXEMPT)
    missing = sorted(set(targets) - covered)
    if missing:
        raise ValueError(
            f'{BUILD_SCRIPT} 的 NAV_STRUCTURE 漏了以下页面——它们会渲染成页面却没有侧栏入口'
            '（站点上看不到、site_index 也搜不到）：' + '、'.join(missing)
            + '。请为该页补一个导航节点；若确实有意不进侧栏，'
            '在 hook_lib.py 的 NAV_COVERAGE_EXEMPT 里逐条写明原因豁免。')


# README
# AUTO-CATALOG README
# README
# ** ** README
BUTTON_IDS_RE = re.compile(r'class="m3-icon-btn" id="([a-z-]+)"')
# (see module docstring)
BUTTON_SKIP = {'search-close'}
# id README
# PINNED: Consumer archive validation rule; Chinese text is repo-specific data.
BUTTON_HINTS = {
    'drawer-toggle': ('\u5bfc\u822a', '\u6c49\u5821'),
    'palette-toggle': ('\u8c03\u8272\u76d8', '\u5f3a\u8c03\u8272'),
    'search-toggle': ('\u641c\u7d22',),
    'theme-toggle': ('\u663c\u591c', '\u6df1\u6d45', '\u6df1\u8272'),
    'pack-toggle': ('\u80fd\u529b\u5305', '\u516c\u5f0f\u7f16\u8f91', '\u8ba1\u7b97\u5185\u6838'),
}


def check_readme_documents_ui(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 站点顶栏按钮必须在 README 手写区里有说明。

    只做**单向**检查：站点有的按钮，README 必须提到。
    找不到按钮定义时**不报错**——那样会让「只改 TARGET_FILES」之类的场景被误伤，
    而且站点结构本来就可能变。真正该拦的是「有按钮、README 没写」。
    新增按钮时若未登记到 BUTTON_HINTS，则提示补登记（防止加按钮时忘了同步检查）。
    """
    if BUILD_SCRIPT not in files or 'README.md' not in files:
        return
    ids = set(BUTTON_IDS_RE.findall(files[BUILD_SCRIPT].decode()))
    ids -= BUTTON_SKIP
    if not ids:
        return
    readme = files['README.md'].decode()
    unknown = sorted(i for i in ids if i not in BUTTON_HINTS)
    if unknown:
        raise ValueError('以下站点按钮未登记到 README 按钮说明的校验表 '
                         '（BUTTON_HINTS），请补上：' + '、'.join(unknown))
    missing = sorted(
        i for i in ids
        if not any(h in readme for h in BUTTON_HINTS[i])
    )
    if missing:
        raise ValueError(
            '站点顶栏有这些按钮，但 README 的「网页版怎么看」没有介绍：'
            + '、'.join(missing)
            + '。请在 README.md 里补上（按钮表就在「网页版怎么看」那一段）。')


# (see module docstring)
# ** **
# (see module docstring)
# **Walkthrough ** Walkthrough
# Walkthrough
# (see module docstring)
# /
# Walkthrough
PREP_STRONG_NUM_RE = re.compile(r'\d+(?:\.\d+)?%|(?:19|20)\d{2}\s*\u5e74?')
# Walkthrough `- ** ** ` `- ** ** `
WT_POINT_RE = re.compile(r'^-\s+\*\*(.+?)\*\*', re.M)


def _norm_prep_text(text):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    return re.sub(r'[\s`（）()：:，,。.、·—\-]', '', text)


def _check_single_exam_prep(files, path, problems):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    course = PurePosixPath(path).parts[1]
    text = files[path].decode()
    wt = f'课程总览/{course}/Walkthrough.md'
    if wt not in files:
        problems.append(
            f'{path}：本课没有 Walkthrough.md——备考以它为底，请先建 {wt}')
        return
    norm_text = _norm_prep_text(text)
    missing = []
    for m in WT_POINT_RE.finditer(files[wt].decode()):
        key = re.split(r'[（(]', m.group(1).strip().rstrip('：:'))[0].strip()
        if len(key) >= 2 and _norm_prep_text(key) not in norm_text:
            missing.append(key)
    if missing:
        head = '、'.join(missing[:6])
        tail = '…' if len(missing) > 6 else ''
        problems.append(
            f'{path}：Walkthrough 有 {len(missing)} 条考点在备考页里没找到'
            f'（{head}{tail}）——修法：检查并补入 {path}（若已用别称覆盖，请对齐关键词后再提交）')
    prefix = f'课程总览/{course}/'
    source_text = ''.join(data.decode() for p, data in files.items()
                          if p.startswith(prefix) and p.endswith('.md') and p != path).replace(' ', '')
    for num in sorted(set(PREP_STRONG_NUM_RE.findall(text))):
        if num.replace(' ', '') not in source_text:
            problems.append(
                f'{path}：数字「{num}」在本课笔记/作业里找不到出处'
                '（修法：核对来源并改正数字，或在笔记/作业里补录出处，备考不得自己编数）')


def check_exam_prep(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 备考页检查（缺考点与无出处数字均阻断）。文件不存在则跳过（备考是可插拔栏目）。"""
    problems = []
    for path in sorted(p for p in files if p.endswith('/备考.md') and p.startswith('课程总览/')):
        _check_single_exam_prep(files, path, problems)
    if problems:
        raise ValueError('备考页检查未过 —— ' + '；'.join(problems))


def check_worktree_sync(files):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 未加 --worktree 时，工作区的自动目录文件必须与暂存内容一致。"""
    path = 'README.md'
    if path not in files:
        raise ValueError(f'缺少 {path}。')
    if not Path(path).is_file() or Path(path).read_bytes() != files[path]:
        raise ValueError(f'{path} 有未暂存修改；请先暂存或保存这些修改。')


def head_snapshot(base_ref=None):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data. 基线快照（默认 HEAD）。仓库尚无提交时返回 None，索引同步检查跳过。"""
    ref = base_ref or 'HEAD'
    try:
        git('rev-parse', '--verify', '--quiet', ref + '^{commit}')
    except subprocess.CalledProcessError:
        return None
    return snapshot(git('rev-parse', ref + '^{commit}').decode().strip())


def sync(worktree=False):
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    files = snapshot(worktree=worktree)
    # last_updated 是推导字段：先对齐日期再做结构与索引校验（不再自动改写 README.md）。
    sync_last_updated(files, head_snapshot(), worktree)
    validate(files)
    check_index_sync(files, head_snapshot())
    print('白名单、命名与索引检查通过。')
    print('课程资料与分类索引同步检查通过。')


def main():
    """PINNED: Consumer archive validation rule; Chinese text is repo-specific data."""
    os.chdir(git('rev-parse', '--show-toplevel').decode().strip())
    if sys.argv[1:] == ['pre-push']:
        for line in sys.stdin:
            local_ref, oid, remote_ref, remote_oid = line.split()
            if set(oid) == {'0'}:
                continue
            files = snapshot(git('rev-parse', oid + '^{commit}').decode().strip())
            validate(files)
            check_index_sync(files, head_snapshot(oid + '^'))
        print('待推送提交的目录与资料检查通过。')
    elif sys.argv[1:] in ([], ['--worktree']):
        sync(worktree=bool(sys.argv[1:]))
    else:
        raise ValueError('用法：hook_lib.py [--worktree|pre-push]')


def _run_cli():
    """PINNED: Consumer archive CLI wrapper emitting Chinese error summary."""
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        print(f'检查失败：{error}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    _run_cli()
