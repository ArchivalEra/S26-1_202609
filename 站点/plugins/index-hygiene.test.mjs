// index-hygiene.test.mjs —— 课程与索引页卫生门禁（防定案套话、施工脏东西、游离 frontmatter 与重复索引回潮）。

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(HERE, '..', '..');
const COURSES = path.join(ROOT, '课程总览');

const COURSE_BANNED = new RegExp([
  '全站定案', '全站统一', '本课页面已按',
  '\\d{4}-\\d{2}-\\d{2}\\s*(?:站长|用户|全站)?定案',
  '\\d{4}-\\d{2}-\\d{2}\\s*口径统一',
  '按新骨架', '新骨架(?:迁移|重排|写)',
  '来源收进气泡', '出处在气泡', '完成边界\\s*(?:压到|≤)\\s*150',
  '面板标题只写标签', '资料页零未竟表述', '废除「条件备注」',
  '不再登记\\s*SHA-256', '受管页面执行标题白名单', '施工日志',
].join('|'));

const INDEX_BANNED = new RegExp([
  '##\\s*(?:作业记录的组织方式|命名与写作规则)',
  'double-sign', 'triple-sign', '两道闸', '三道闸',
  '禁止反人类', '盲测双签', '图元管线已退役',
  'check-markdown\\.py', 'solution-discipline',
  'SHA-256', '校验和', '踩坑', '回灌', '补跑',
].join('|'));

const FM_KEY = /^(?:id|spec_version):/;
const TABLE_SEP = /^\s*\|(?:\s*:?-{2,}:?\s*\|)+\s*$/;
const EXAM_PREP_LECTURE_COUNT = /(?:^|[^第每本\s])\s*(?:[一二两三四五六七八九十百0-9]+\s*(?:次课|讲课|篇笔记)|(?:共|总共|一共|合计|累计)\s*[一二两三四五六七八九十百0-9]+\s*讲)/;

function walkMd(dir, out = []) {
  for (const name of readdirSync(dir).sort()) {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) walkMd(p, out);
    else if (name.endsWith('.md')) out.push(p);
  }
  return out;
}

function hasStrayFrontmatterPrefix(lines) {
  if (!lines.length || lines[0] === '---') return false;
  if (lines[0].trimEnd().endsWith('---')) return true;
  return lines.slice(0, 15).some((ln) => FM_KEY.test(ln));
}

function duplicateMdLinks(rel, body) {
  const parts = rel.split('/');
  if (parts.length !== 4 || !['作业', '课堂笔记', '交叉内容'].includes(parts[2])) return [];
  const dir = path.posix.dirname(rel);
  const counts = new Map();
  for (const m of body.matchAll(/\[[^\]\n]*\]\(([^\s)#]+\.md)(#[^)\s]*)?\)/g)) {
    const norm = path.posix.normalize(path.posix.join(dir, decodeURIComponent(m[1])));
    const key = norm + (m[2] ? decodeURIComponent(m[2]) : '');
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return [...counts.entries()].filter(([, n]) => n > 1).map(([k]) => k);
}

function hasBlankRowAfterSep(lines, idx) {
  if (!TABLE_SEP.test(lines[idx]) || idx + 2 >= lines.length) return false;
  return !lines[idx + 1].trim() && lines[idx + 2].trimStart().startsWith('|');
}

function scanIndexLine(rel, lines, idx, bad) {
  const ln = lines[idx];
  if (ln.startsWith('- ') && ln.includes('（') && !ln.includes('）')) {
    bad.push(`${rel}:${idx + 1}: 未闭合括号的残缺列表项`);
  }
  if (hasBlankRowAfterSep(lines, idx)) {
    bad.push(`${rel}:${idx + 1}: 表头分隔行后存在空行`);
  }
}

function scanIndexExtras(rel, body, bad) {
  const m = INDEX_BANNED.exec(body);
  if (m) bad.push(`${rel}: 索引页禁止包含施工/流程套话「${m[0]}」`);
  const lines = body.split('\n');
  for (let idx = 0; idx < lines.length; idx += 1) {
    scanIndexLine(rel, lines, idx, bad);
  }
  for (const dup of duplicateMdLinks(rel, body)) {
    bad.push(`${rel}: 重复登记页面 ${dup}`);
  }
}

test('课程与索引页卫生：无定案套话、施工脏东西、游离 frontmatter 或重复索引', () => {
  assert.ok(existsSync(COURSES), '课程总览 目录不存在');
  const bad = [];
  for (const f of walkMd(COURSES)) {
    const rel = path.relative(ROOT, f).split(path.sep).join('/');
    const text = readFileSync(f, 'utf8');
    if (hasStrayFrontmatterPrefix(text.split('\n'))) {
      bad.push(`${rel}: frontmatter 之前存在游离文本`);
    }
    const body = text.replace(/```[\s\S]*?```/g, '');
    const hit = COURSE_BANNED.exec(body);
    if (hit) bad.push(`${rel}: 禁止出现已废止的定案/施工套话「${hit[0]}」`);
    if (rel.endsWith('/index.md')) scanIndexExtras(rel, body, bad);
  }
  assert.deepEqual(bad, [], '发现索引/内容卫生问题：\n' + bad.join('\n'));
});

test('备考页禁止硬编码「共几次课 / 几篇笔记」总计数（按模块 + 日期括号组织）', () => {
  const bad = [];
  for (const f of walkMd(COURSES)) {
    const rel = path.relative(ROOT, f).split(path.sep).join('/');
    if (!rel.endsWith('/备考.md')) continue;
    const body = readFileSync(f, 'utf8').replace(/```[\s\S]*?```/g, '');
    const m = EXAM_PREP_LECTURE_COUNT.exec(body);
    if (m) {
      bad.push(`${rel}: 禁止硬编码课程总数「${m[0].trim()}」（请删掉总计数并改用模块 + 日期括号标注）`);
    }
  }
  assert.deepEqual(bad, [], '备考页发现硬编码课程总数：\n' + bad.join('\n'));
});
