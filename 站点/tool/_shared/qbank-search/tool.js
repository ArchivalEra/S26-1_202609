(() => {
"use strict";
/* --- src/normalize.ts --- */
/**
 * Text normalization, source-offset mapping, and connector-preserving query tokenization.
 * Pure, zero-dependency, works identically in Node.js and browsers.
 */

                                                                 

const DASH_RE = /[–—－]/g;
const TILDE_RE = /～/g;
const MICRO_RE = /\u00b5/g;
const FRACTION_SLASH_RE = /[\u2044\u2215]/g;
const KEEP_CHAR_RE = /[\p{L}\p{N}%±×^]/u;
const CONN_CHAR_RE = /[./:\-~]/;
const ASCII_DIGIT_RE = /^\d$/;
const ALNUM_RE = /[\p{L}\p{N}]/u;
const COMBINING_RE = /\p{M}/u;
const HANGUL_JAMO_RE = /[\u1100-\u11FF\u3130-\u318F\uA960-\uA97F\uD7B0-\uD7FF]/u;
const CASE_SENSITIVE_RUN_RE = /[\p{L}\p{M}]/u;

                      
             
                
              
 

/**
 * Apply canonical Unicode folding rules to any string.
 * Maps Unicode fraction slashes (`\u2044`/`\u2215`) to `/` BEFORE separator stripping
 * so `½` becomes `1/2` instead of colliding with `12`.
 */
function foldText(input         )         {
  return String(input ?? "")
    .replaceAll("\x00", " ")
    .normalize("NFKC")
    .replace(FRACTION_SLASH_RE, "/")
    .replace(MICRO_RE, "μ")
    .replace(DASH_RE, "-")
    .replace(TILDE_RE, "~")
    .toLowerCase();
}

function foldPiece(piece        )         {
  return piece
    .replaceAll("\x00", " ")
    .normalize("NFKC")
    .replace(FRACTION_SLASH_RE, "/")
    .replace(MICRO_RE, "μ")
    .replace(DASH_RE, "-")
    .replace(TILDE_RE, "~");
}

function readSourceUnits(raw        )                                                      {
  const cps                                                    = [];
  let offset = 0;
  for (const ch of raw) {
    const end = offset + ch.length;
    cps.push({ ch, start: offset, end });
    offset = end;
  }

  const units                                                      = [];
  let i = 0;
  while (i < cps.length) {
    const cur = cps[i];
    let text = cur.ch;
    let end = cur.end;
    const isJamo = HANGUL_JAMO_RE.test(cur.ch);
    i += 1;
    while (i < cps.length) {
      const next = cps[i];
      if (COMBINING_RE.test(next.ch) || (isJamo && HANGUL_JAMO_RE.test(next.ch))) {
        text += next.ch;
        end = next.end;
        i += 1;
      } else {
        break;
      }
    }
    units.push({ text, start: cur.start, end });
  }
  return units;
}

function mapFoldedUnits(raw        )               {
  const units = readSourceUnits(raw);
  const folded               = [];
  let i = 0;

  while (i < units.length) {
    const isLetterRun = CASE_SENSITIVE_RUN_RE.test(units[i].text);
    if (!isLetterRun) {
      for (const ch of foldText(units[i].text)) {
        folded.push({ ch, start: units[i].start, end: units[i].end });
      }
      i += 1;
      continue;
    }

    // Fold contiguous letter+combining runs together so contextual casing (e.g. Greek final Σ → ς)
    // matches `foldText(raw)` identically.
    let runEnd = i + 1;
    while (runEnd < units.length && CASE_SENSITIVE_RUN_RE.test(units[runEnd].text)) {
      runEnd += 1;
    }
    const perUnit = units.slice(i, runEnd).map((u) => ({
      start: u.start,
      end: u.end,
      text: foldPiece(u.text),
    }));
    const lowerRun = perUnit.map((u) => u.text).join("").toLowerCase();
    const runFirst = units[i].start;
    const runLast = units[runEnd - 1].end;
    let pos = 0;
    const unitChars = perUnit.flatMap((u) =>
      [...u.text].map((ch) => ({ ch, start: u.start, end: u.end })),
    );
    const lowerChars = [...lowerRun];
    if (lowerChars.length === unitChars.length) {
      for (const lc of lowerChars) {
        folded.push({ ch: lc, start: unitChars[pos].start, end: unitChars[pos].end });
        pos += 1;
      }
    } else {
      for (const lc of lowerChars) {
        folded.push({ ch: lc, start: runFirst, end: runLast });
      }
    }
    i = runEnd;
  }

  return folded;
}

function isKeptPlus(chars              , idx        )          {
  const prev = idx > 0 ? chars[idx - 1].ch : "";
  const next = idx + 1 < chars.length ? chars[idx + 1].ch : "";
  // Preserve `N+1`, `1+2`, `C++`, `a+b`, while dropping isolated spaced ` ＋ ` separators.
  if (ALNUM_RE.test(prev) && (ALNUM_RE.test(next) || next === "+")) return true;
  if (prev === "+") {
    const prev2 = idx > 1 ? chars[idx - 2].ch : "";
    return ALNUM_RE.test(prev2) || prev2 === "+" || ALNUM_RE.test(next);
  }
  return false;
}

function isKeptChar(chars              , idx        )          {
  const ch = chars[idx].ch;
  if (KEEP_CHAR_RE.test(ch)) return true;
  if (ch === "+") return isKeptPlus(chars, idx);
  if (CONN_CHAR_RE.test(ch)) {
    const prev = idx > 0 ? chars[idx - 1].ch : "";
    const next = idx + 1 < chars.length ? chars[idx + 1].ch : "";
    return ASCII_DIGIT_RE.test(prev) && ASCII_DIGIT_RE.test(next);
  }
  return false;
}

/**
 * Single source of truth for normalization and character-span mapping.
 * Guarantees: normalizeWithMap(s).norm === splitSegments(s).join("") === normalizeText(s).
 */
function normalizeWithMap(input         )                    {
  const raw = String(input ?? "");
  if (!raw) return { norm: "", charMap: [] };
  const chars = mapFoldedUnits(raw);
  let norm = "";
  const charMap                          = [];
  for (let i = 0; i < chars.length; i += 1) {
    if (!isKeptChar(chars, i)) continue;
    norm += chars[i].ch;
    charMap.push([chars[i].start, chars[i].end]);
  }
  return { norm, charMap };
}

/**
 * Split text into normalized non-empty segments.
 * Preserves numeric connectors (1.5, 1/2, 1:5000, 2-3, 200~500) and `+` terms (N+1, C++).
 */
function splitSegments(input         )           {
  const raw = String(input ?? "");
  if (!raw) return [];
  const chars = mapFoldedUnits(raw);
  const segments           = [];
  let cur = "";
  for (let i = 0; i < chars.length; i += 1) {
    if (isKeptChar(chars, i)) {
      cur += chars[i].ch;
    } else if (cur) {
      segments.push(cur);
      cur = "";
    }
  }
  if (cur) segments.push(cur);
  return segments;
}

/**
 * Normalize text for contiguous substring matching.
 * Guaranteed invariant: normalizeText(s) === splitSegments(s).join("").
 */
function normalizeText(input         )         {
  return splitSegments(input).join("");
}

/**
 * Parse a raw query string once into its normalized contiguous form,
 * raw segment sequence (`parts`), and deduplicated segment list (`segments`).
 * When repeated tokens collapse to a single unique segment (e.g. "劳动 劳动"),
 * `norm` uses that single segment so exact-match ranking stays accurate.
 */
function parseQuery(rawQuery         )              {
  const raw = String(rawQuery ?? "");
  const parts = splitSegments(raw);
  const seen = new Set        ();
  const segments           = [];
  for (const seg of parts) {
    if (!seen.has(seg)) {
      seen.add(seg);
      segments.push(seg);
    }
  }
  const norm = segments.length === 1 ? segments[0] : parts.join("");
  return { raw, norm, parts, segments };
}

/* --- src/parser.ts --- */
/**
 * Strict JSONL question-bank parser and validator.
 * Zero legacy `.txt` or nested `.json` compatibility fallbacks.
 */

             
                      
                  
                   
               
                    

const VALID_TYPES = new Set(["single", "multi", "boolean", "fill", "short", "calc"]);
const SUBJECTIVE_TYPES = new Set(["fill", "short", "calc"]);

const TYPE_LABELS = {
  single: "单选",
  multi: "多选",
  boolean: "判断",
  fill: "填空",
  short: "简答",
  calc: "计算",
};

const ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const BOOLEAN_CHOICES = ["正确", "错误"];
const FIELD_JOIN = "\x00";
const ALLOWED_KEYS = new Set([
  "id",
  "type",
  "question",
  "choices",
  "answer",
  "category",
  "duplicates",
  "examOnly",
  "altAnswers",
  "hints",
  "explanation",
  "review",
  "source",
  "tags",
]);

function isSubjectiveType(qtype) {
  return SUBJECTIVE_TYPES.has(qtype);
}

/**
 * Strip markdown image URLs (preserving alt text) so base64-encoded circuit diagrams
 * never pollute search indexing or slow down matching.
 */
function stripImageUrls(input) {
  return String(input ?? "").replace(/!\[([^\]]*)\]\([^)]*\)/g, " $1 ");
}

function fail(lineno, msg) {
  throw new Error(`第 ${lineno} 行无效: ${msg}`);
}

/**
 * Convert a 0-based choice index to its display key (`A`..`Z`, then `AA`..).
 */
function choiceKey(index) {
  let n = index;
  let out = "";
  do {
    out = String.fromCharCode(65 + (n % 26)) + out;
    n = Math.floor(n / 26) - 1;
  } while (n >= 0);
  return out;
}

/**
 * Resolve answer text joined cleanly for display and full-text indexing.
 */
function formatAnswerText(choices, answer, type) {
  if (isSubjectiveType(type)) return typeof answer === "string" ? answer : "";
  if (type === "boolean") return choices[answer[0]] ?? "";
  return answer.map((idx) => choices[idx]).filter(Boolean).join(" / ");
}

/**
 * Return the set of correct choice indices directly from the canonical 0-based array.
 */
function getCorrectOptionIndices(item) {
  return new Set(Array.isArray(item.answer) ? item.answer : []);
}

function validateAnswerArray(value, choiceCount, qtype, lineno, label) {
  if (!Array.isArray(value) || value.length === 0) {
    fail(lineno, `${label} 必须是非空整数数组`);
  }
  const seen = new Set();
  for (const idx of value) {
    if (typeof idx !== "number" || !Number.isInteger(idx) || idx < 0 || idx >= choiceCount) {
      fail(lineno, `${label} 索引越界或非整数: ${String(idx)}（choices 长度 ${choiceCount}）`);
    }
    if (seen.has(idx)) {
      fail(lineno, `${label} 包含重复索引: ${idx}`);
    }
    seen.add(idx);
  }
  if ((qtype === "single" || qtype === "boolean") && value.length !== 1) {
    fail(lineno, `${qtype} 题型的 ${label} 长度必须为 1（当前 ${value.length}）`);
  }
  return [...value].sort((a, b) => a - b);
}

function validateOptionalFields(obj, choiceCount, qtype, lineno, out) {
  if (obj.duplicates !== undefined) {
    if (typeof obj.duplicates !== "number" || !Number.isInteger(obj.duplicates) || obj.duplicates < 1) {
      fail(lineno, "duplicates 必须是 >= 1 的整数");
    }
    out.duplicates = obj.duplicates;
  }
  if (obj.examOnly !== undefined) {
    if (typeof obj.examOnly !== "boolean") fail(lineno, "examOnly 必须是布尔值");
    out.examOnly = obj.examOnly;
  }
  if (obj.altAnswers !== undefined) {
    if (!Array.isArray(obj.altAnswers)) fail(lineno, "altAnswers 必须是数组");
    if (isSubjectiveType(qtype)) {
      out.altAnswers = obj.altAnswers.map((alt) => {
        if (typeof alt !== "string" || !alt.trim()) fail(lineno, "主观题 altAnswers 每项必须是非空字符串");
        return alt.trim();
      });
    } else {
      out.altAnswers = obj.altAnswers.map((alt) =>
        validateAnswerArray(alt, choiceCount, qtype, lineno, "altAnswers"),
      );
    }
  }
  if (obj.hints !== undefined) {
    if (!Array.isArray(obj.hints) || obj.hints.some((h) => typeof h !== "string" || !h.trim())) {
      fail(lineno, "hints 必须是非空字符串数组");
    }
    const hints = obj.hints.map((h) => h.trim()).filter(Boolean);
    if (hints.length > 0) out.hints = hints;
  }
  if (obj.explanation !== undefined) {
    if (typeof obj.explanation !== "string") fail(lineno, "explanation 必须是字符串");
    if (obj.explanation.trim()) out.explanation = obj.explanation.trim();
  }
  if (obj.review !== undefined) {
    if (typeof obj.review !== "string") fail(lineno, "review 必须是字符串");
    if (obj.review.trim()) out.review = obj.review.trim();
  }
  if (obj.source !== undefined) {
    if (typeof obj.source !== "string") fail(lineno, "source 必须是字符串");
    if (obj.source.trim()) out.source = obj.source.trim();
  }
  if (obj.tags !== undefined) {
    if (!Array.isArray(obj.tags) || obj.tags.some((t) => typeof t !== "string")) {
      fail(lineno, "tags 必须是字符串数组");
    }
    out.tags = obj.tags.map((t) => t.trim()).filter(Boolean);
  }
}

/**
 * Validate a single parsed JSON value against the canonical JSONL record contract.
 */
function validateJsonlRecord(raw, lineno) {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    fail(lineno, "每行必须是一个 JSON 对象");
  }
  const obj = raw;
  for (const key of Object.keys(obj)) {
    if (!ALLOWED_KEYS.has(key)) fail(lineno, `未知字段 "${key}"`);
  }

  if (typeof obj.id !== "string" || !ID_RE.test(obj.id)) {
    fail(lineno, `id 无效: ${String(obj.id)}`);
  }
  if (typeof obj.type !== "string" || !VALID_TYPES.has(obj.type)) {
    fail(lineno, `type 无效: ${String(obj.type)}（仅允许 single | multi | boolean | fill | short | calc）`);
  }
  const qtype = obj.type;
  if (typeof obj.question !== "string" || !obj.question.trim()) {
    fail(lineno, "question 必须是非空字符串");
  }

  let choices = [];
  let answer;
  if (isSubjectiveType(qtype)) {
    if (obj.choices !== undefined) {
      if (!Array.isArray(obj.choices)) fail(lineno, "choices 必须是字符串数组");
      choices = obj.choices.map((c) => {
        if (typeof c !== "string" || !c.trim()) fail(lineno, "choices 每项必须是非空字符串");
        return c.trim();
      });
    }
    if (typeof obj.answer !== "string" || !obj.answer.trim()) {
      fail(lineno, `${qtype} 题型的 answer 必须是非空字符串`);
    }
    answer = obj.answer.trim();
  } else {
    if (!Array.isArray(obj.choices) || obj.choices.length < 2) {
      fail(lineno, "choices 必须是至少含 2 项的字符串数组");
    }
    choices = obj.choices.map((c) => {
      if (typeof c !== "string" || !c.trim()) fail(lineno, "choices 每项必须是非空字符串");
      return c.trim();
    });
    if (
      qtype === "boolean" &&
      (choices.length !== 2 || choices[0] !== BOOLEAN_CHOICES[0] || choices[1] !== BOOLEAN_CHOICES[1])
    ) {
      fail(lineno, 'boolean 题型的 choices 必须为 ["正确", "错误"]');
    }
    answer = validateAnswerArray(obj.answer, choices.length, qtype, lineno, "answer");
  }

  if (typeof obj.category !== "string") {
    fail(lineno, "category 必须是字符串");
  }

  const record = {
    id: obj.id,
    type: qtype,
    question: obj.question.trim(),
    choices,
    answer,
    category: obj.category.trim(),
  };
  validateOptionalFields(obj, choices.length, qtype, lineno, record);
  return record;
}

/**
 * Build an indexed item ready for fast searching.
 */
function prepareItem(record, meta) {
  const answerText = formatAnswerText(record.choices, record.answer, record.type);
  const _id = normalizeText(record.id);
  const _question = normalizeText(stripImageUrls(record.question));
  const _answer = normalizeText(stripImageUrls(answerText));
  const _category = normalizeText(record.category);
  const _choices = record.choices.map((c) => normalizeText(stripImageUrls(c)));
  const _hints = Array.isArray(record.hints) ? normalizeText(stripImageUrls(record.hints.join(" "))) : "";
  const _explanation = record.explanation ? normalizeText(stripImageUrls(record.explanation)) : "";
  const _review = record.review ? normalizeText(stripImageUrls(record.review)) : "";
  const _source = record.source ? normalizeText(record.source) : "";
  const _tags = Array.isArray(record.tags) ? normalizeText(record.tags.join(" ")) : "";
  const item = {
    ...record,
    answerText,
    _id,
    _question,
    _answer,
    _category,
    _choices,
    _all: [_id, _question, _answer, _category, ..._choices, _hints, _explanation, _review, _source, _tags].join(FIELD_JOIN),
  };
  if (meta?.lineno !== undefined) item.lineno = meta.lineno;
  if (meta?.raw !== undefined) item.raw = meta.raw;
  return item;
}

/**
 * Validate and normalize an array of canonical JSONL question records.
 */
function normalizeItems(records                       )                     {
  if (!Array.isArray(records)) {
    throw new TypeError("records must be an array");
  }
  const seenIds = new Set        ();
  return records.map((rec, idx) => {
    const validated = validateJsonlRecord(rec, idx + 1);
    if (seenIds.has(validated.id)) {
      fail(idx + 1, `id 重复: ${validated.id}`);
    }
    seenIds.add(validated.id);
    return prepareItem(validated, { lineno: idx + 1 });
  });
}

/**
 * Parse a strict JSONL question bank (one JSON object per non-empty line).
 * Rejects malformed JSON, invalid schema fields, and duplicate IDs.
 */
function parseBankJsonl(input                           )                  {
  const lines                   =
    typeof input === "string"
      ? input.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").split("\n")
      : input;

  const items                     = [];
  const seenIds = new Set        ();
  let lineno = 0;

  for (const rawInput of lines) {
    lineno += 1;
    const raw = String(rawInput ?? "").replace(/\r?\n$/, "");
    const trimmed = raw.trim();
    if (!trimmed) continue;

    let parsed         ;
    try {
      parsed = JSON.parse(trimmed);
    } catch (err) {
      fail(lineno, `JSON 语法错误 (${err instanceof Error ? err.message : String(err)})`);
    }
    const record = validateJsonlRecord(parsed, lineno);
    if (seenIds.has(record.id)) {
      fail(lineno, `id 重复: ${record.id}`);
    }
    seenIds.add(record.id);
    items.push(prepareItem(record, { lineno, raw: trimmed }));
  }

  return { items };
}

/* --- src/search.ts --- */
/**
 * Unified match evaluation and ranking module (JSONL schema).
 * Every filter, rank, coverage, hit-attribution, and strength decision
 * respects `mode` and runs once per candidate item.
 */

             
            
                
                      
                  
            
              
                   
               
             
                
                  
                    

const VALID_MODES = new Set        (["all", "question", "answer"]);

                        
                   
                 
                    
                   
              
 

function isPrepared(item                                        )                           {
  const candidate = item                             ;
  return (
    typeof candidate._question === "string" &&
    typeof candidate._answer === "string" &&
    typeof candidate._category === "string" &&
    Array.isArray(candidate._choices) &&
    typeof candidate._all === "string"
  );
}

function detectUniformCategory(items                    )          {
  if (items.length <= 1) return false;
  const first = items[0]._category;
  if (!first) return false;
  for (let i = 1; i < items.length; i += 1) {
    if (items[i]._category !== first) return false;
  }
  return true;
}

function getScopedFields(
  item,
  mode,
  allowCategory,
) {
  if (mode === "question") {
    return { id: "", question: item._question, answer: "", choices: [], category: "", hay: item._question };
  }
  if (mode === "answer") {
    return { id: "", question: "", answer: item._answer, choices: [], category: "", hay: item._answer };
  }
  const id = typeof item._id === "string" ? item._id : normalizeText(item.id);
  const category = allowCategory ? item._category : "";
  const hay = allowCategory
    ? item._all
    : [id, item._question, item._answer, ...item._choices].join("\x00");
  return {
    id,
    question: item._question,
    answer: item._answer,
    choices: item._choices,
    category,
    hay,
  };
}

function anyIncludes(list          , needle        )          {
  return list.some((entry) => entry && entry.includes(needle));
}

function anyIncludesSome(list          , needles          )          {
  return list.some((entry) => entry && needles.some((s) => entry.includes(s)));
}

function primaryHasExact(fields, qNorm) {
  if (!qNorm) return false;
  return Boolean(
    (fields.id && fields.id.includes(qNorm)) ||
      (fields.question && fields.question.includes(qNorm)) ||
      (fields.answer && fields.answer.includes(qNorm)) ||
      anyIncludes(fields.choices, qNorm),
  );
}

function categoryHasExact(fields, qNorm) {
  return Boolean(qNorm && fields.category && fields.category.includes(qNorm));
}

function computeRank(fields, qNorm, segments) {
  if (fields.id && fields.id.includes(qNorm)) return 0;
  if (fields.question && fields.question.includes(qNorm)) return 0;
  if ((fields.answer && fields.answer.includes(qNorm)) || anyIncludes(fields.choices, qNorm)) {
    return 1;
  }
  if (fields.id && segments.some((s) => fields.id.includes(s))) return 2;
  if (fields.question && segments.some((s) => fields.question.includes(s))) return 2;
  if (
    (fields.answer && segments.some((s) => fields.answer.includes(s))) ||
    anyIncludesSome(fields.choices, segments)
  ) {
    return 3;
  }
  return 4;
}

function computeHitFields(fields, segments) {
  const hit = [];
  if (fields.id && segments.some((s) => fields.id.includes(s))) hit.push("题号");
  if (fields.question && segments.some((s) => fields.question.includes(s))) hit.push("题干");
  if (fields.answer && segments.some((s) => fields.answer.includes(s))) hit.push("答案");
  if (anyIncludesSome(fields.choices, segments)) hit.push("选项");
  if (fields.category && segments.some((s) => fields.category.includes(s))) hit.push("类别");
  return hit;
}

function dropSubsumed(segments          )           {
  const byLen = [...segments].sort((a, b) => b.length - a.length);
  const kept           = [];
  for (const seg of byLen) {
    if (!seg || kept.some((existing) => existing.includes(seg))) continue;
    kept.push(seg);
  }
  return kept;
}

function mergedCoverageLength(field        , needles          )         {
  const ranges                          = [];
  for (const needle of needles) {
    if (!needle) continue;
    let pos = 0;
    while (pos < field.length) {
      const idx = field.indexOf(needle, pos);
      if (idx === -1) break;
      ranges.push([idx, idx + needle.length]);
      pos = idx + 1;
    }
  }
  if (ranges.length === 0) return 0;
  ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let total = 0;
  let [curStart, curEnd] = ranges[0];
  for (let i = 1; i < ranges.length; i += 1) {
    const [s, e] = ranges[i];
    if (s <= curEnd) {
      curEnd = Math.max(curEnd, e);
    } else {
      total += curEnd - curStart;
      curStart = s;
      curEnd = e;
    }
  }
  return total + (curEnd - curStart);
}

function fieldCover(field        , qNorm        , segments          )         {
  if (!field) return 0;
  const needles = qNorm && field.includes(qNorm) ? [qNorm] : segments;
  return Math.min(1, mergedCoverageLength(field, needles) / field.length);
}

function computeCoverRatio(
  fields              ,
  qNorm        ,
  segments          ,
  isCategoryOnly         ,
)         {
  let ratio = 0;
  for (const f of [fields.question, fields.answer, ...fields.choices]) {
    if (f) ratio = Math.max(ratio, fieldCover(f, qNorm, segments));
  }
  if (isCategoryOnly && fields.category) {
    ratio = Math.max(ratio, fieldCover(fields.category, qNorm, segments));
  }
  return ratio;
}

function allSegmentsInOneField(fields              , segments          )          {
  const candidates = [fields.question, fields.answer, fields.category, ...fields.choices];
  return candidates.some((f) => f && segments.every((s) => f.includes(s)));
}

function classifyMatch(
  fields              ,
  qNorm        ,
  effectiveSegments          ,
  hitEffective          ,
  isCategoryOnly         ,
  hitRatio        ,
)                                             {
  const exactHit = primaryHasExact(fields, qNorm) || (isCategoryOnly && categoryHasExact(fields, qNorm));
  if (exactHit) return { matchKind: "exact", strength: 100 };
  if (hitEffective.length === effectiveSegments.length) {
    const matchKind = allSegmentsInOneField(fields, effectiveSegments)
      ? "field-segments"
      : "cross-field";
    return { matchKind, strength: Math.min(99, Math.round(100 * hitRatio)) };
  }
  return { matchKind: "partial", strength: Math.round(100 * hitRatio) };
}

function evaluateCandidate(
  item                  ,
  parsedQuery             ,
  effectiveSegments          ,
  mode            ,
  allowCategory         ,
)                         {
  const { norm: qNorm, segments } = parsedQuery;
  const fields = getScopedFields(item, mode, allowCategory);
  const hitSegments = segments.filter((s) => fields.hay.includes(s));
  if (hitSegments.length === 0) return null;

  const rank = computeRank(fields, qNorm, hitSegments);
  const hitFields = computeHitFields(fields, hitSegments);
  const isCategoryOnly = hitFields.length === 1 && hitFields[0] === "类别";
  const coverRatio = computeCoverRatio(fields, qNorm, hitSegments, isCategoryOnly);

  const hitEffective = effectiveSegments.filter((s) => fields.hay.includes(s));
  const totalLen = effectiveSegments.reduce((sum, s) => sum + s.length, 0);
  const hitLen = hitEffective.reduce((sum, s) => sum + s.length, 0);
  const hitRatio = totalLen > 0 ? hitLen / totalLen : 0;

  const { matchKind, strength } = classifyMatch(
    fields,
    qNorm,
    effectiveSegments,
    hitEffective,
    isCategoryOnly,
    hitRatio,
  );

  return {
    item,
    rank,
    strength,
    coverRatio,
    hitRatio,
    hitLen,
    matchKind,
    hitFields,
    hitSegments,
  };
}

function tallyHits(matches                   )            {
  let question = 0;
  let answerOrChoice = 0;
  let category = 0;
  for (const m of matches) {
    if (m.hitFields.includes("题干")) {
      question += 1;
    } else if (m.hitFields.length === 1 && m.hitFields[0] === "类别") {
      category += 1;
    } else {
      answerOrChoice += 1;
    }
  }
  return { question, answerOrChoice, category };
}

function compareMatches(a                 , b                 )         {
  const numericDiff =
    (a.rank - b.rank) ||
    (b.strength - a.strength) ||
    (b.coverRatio - a.coverRatio) ||
    (b.hitRatio - a.hitRatio) ||
    (b.hitLen - a.hitLen);
  if (numericDiff !== 0) return numericDiff;
  return a.item.id.localeCompare(b.item.id);
}

function validateSearchArgs(items         , mode        , limit        )       {
  if (!Array.isArray(items)) throw new TypeError("items must be an array");
  if (!VALID_MODES.has(mode)) {
    throw new RangeError(`Invalid mode: ${mode}. Expected all, question, or answer.`);
  }
  if (!Number.isInteger(limit) || limit < 0) {
    throw new RangeError(`Invalid limit: ${limit}. Expected a non-negative integer.`);
  }
}

function emptyResult(query        , mode            )                  {
  const zero = { question: 0, answerOrChoice: 0, category: 0 };
  return { query, mode, total: 0, shown: 0, counts: zero, shownCounts: { ...zero }, results: [] };
}

function shouldAllowCategory(
  mode            ,
  uniformCategory         ,
  searchCategory                     ,
)          {
  if (mode !== "all") return false;
  if (typeof searchCategory === "boolean") return searchCategory;
  return !uniformCategory;
}

function passesTypeFilter(typeSet                          , type              )          {
  return !typeSet || typeSet.size === 0 || typeSet.has(type);
}

/**
 * Search a JSONL question bank and return ranked results with full match diagnostics.
 * Automatically suppresses a uniform bank-wide category label unless `options.searchCategory === true`.
 */
function searchBank(
  items                                               ,
  query        ,
  options                = {},
)                  {
  const { mode = "all", types = null, limit = 0, searchCategory } = options;
  validateSearchArgs(items, mode, limit);

  const parsed = parseQuery(query);
  if (!parsed.norm) return emptyResult(parsed.raw, mode);

  const prepared = items.map((rawItem) => (isPrepared(rawItem) ? rawItem : prepareItem(rawItem)));
  const uniformCategory = mode === "all" && detectUniformCategory(prepared);
  const allowCategory = shouldAllowCategory(mode, uniformCategory, searchCategory);
  const effectiveSegments = dropSubsumed(parsed.segments);
  const typeSet = types ? new Set(types) : null;
  const matched = [];

  // Exact single-token ID lookup (e.g. "labor-0042", "custom-004") avoids returning
  // hundreds of sibling items that only share the prefix before "-".
  const looksLikeSingleId = mode === "all" && /^\S+$/.test(parsed.raw.trim()) && ID_RE.test(parsed.raw.trim());
  const exactIdMatches = looksLikeSingleId
    ? prepared.filter((item) => passesTypeFilter(typeSet, item.type) && item.id.toLowerCase() === parsed.raw.trim().toLowerCase())
    : [];

  if (exactIdMatches.length > 0) {
    for (const item of exactIdMatches) {
      matched.push({
        item,
        rank: 0,
        strength: 100,
        coverRatio: 1,
        hitRatio: 1,
        hitLen: parsed.norm.length,
        matchKind: "exact",
        hitFields: ["题号"],
        hitSegments: parsed.segments,
      });
    }
  } else {
    for (const item of prepared) {
      if (!passesTypeFilter(typeSet, item.type)) continue;
      const evaluation = evaluateCandidate(item, parsed, effectiveSegments, mode, allowCategory);
      if (evaluation) matched.push(evaluation);
    }
  }

  matched.sort(compareMatches);
  const results = limit > 0 ? matched.slice(0, limit) : matched;
  return {
    query: parsed.raw,
    mode,
    total: matched.length,
    shown: results.length,
    counts: tallyHits(matched),
    shownCounts: tallyHits(results),
    ...(uniformCategory && !allowCategory ? { categoryIgnored: true } : {}),
    results,
  };
}

/* --- web/app.ts --- */
/**
 * Zero-dependency browser controller for the JSONL question-bank search tool slot
 * rendered inside the S26 shirone-reader shell.
 * Theme, hue (0-360°), font-size, top bar, breadcrumbs, sidebar, and footer are
 * governed exclusively by shirone-reader.
 * Strictly uses DOM APIs only — zero HTML string sinks, zero inline style writes.
 */

             
                  
              
                   
               
             
                         

                    
                   
                   
                     
                            
                                   
                   
                
                     
                                    
 

const rootEl = document.querySelector             (".shirone-tool-qsearch");
const IS_CUSTOM_MODE = rootEl?.dataset.bankMode === "custom";
const DEFAULT_BANK_NAME = IS_CUSTOM_MODE ? "自定义题库" : "劳动教育题库";
const DEFAULT_BANK_NOTE = IS_CUSTOM_MODE ? "纯本地解析，不上传" : "JSONL 单一真源（离线内置）";
const INITIAL_TITLE = document.title;
const PAGE_SIZE = 50;
const DEFER_AFTER_INDEX = 6;
const LIVE_DEBOUNCE_MS = 220;
const MAX_IMPORT_BYTES = 25 * 1024 * 1024;

const bankDataEl = document.getElementById("bank-data");
const BUILTIN_ITEMS = IS_CUSTOM_MODE
  ? []
  : parseBankJsonl(bankDataEl?.textContent ?? "").items;

const builtinBanksEl = document.getElementById("builtin-banks");
function readBuiltinBanksManifest() {
  if (!builtinBanksEl) return [];
  try {
    const parsed = JSON.parse(builtinBanksEl.textContent ?? "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (b) =>
        b &&
        typeof b === "object" &&
        typeof b.id === "string" &&
        typeof b.label === "string" &&
        typeof b.url === "string",
    );
  } catch {
    return [];
  }
}
const BUILTIN_BANKS = IS_CUSTOM_MODE ? readBuiltinBanksManifest() : [];
const builtinBankCache = new Map();
let activeFetchToken = 0;

const DISPLAY_PREFS_KEY = "qbank-display-prefs";
const DISPLAY_PANEL_META = [
  { key: "hint", label: "提示" },
  { key: "answer", label: "答案" },
  { key: "solution", label: "完整解答" },
  { key: "review", label: "复盘" },
];

function loadDisplayPrefs() {
  const defaults = { hint: false, answer: false, solution: false, review: false };
  try {
    const raw = globalThis.localStorage?.getItem(DISPLAY_PREFS_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return defaults;
    return {
      hint: Boolean(parsed.hint),
      answer: Boolean(parsed.answer),
      solution: Boolean(parsed.solution),
      review: Boolean(parsed.review),
    };
  } catch {
    return defaults;
  }
}

function saveDisplayPrefs(prefs) {
  try {
    globalThis.localStorage?.setItem(DISPLAY_PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage errors
  }
}

const state = {
  bankName: DEFAULT_BANK_NAME,
  bankNote: DEFAULT_BANK_NOTE,
  isBuiltin: true,
  activeBuiltinId: "",
  activeRawText: "",
  activeDownloadName: "",
  items: BUILTIN_ITEMS,
  activeType: "ALL",
  mode: "all",
  query: "",
  shownLimit: PAGE_SIZE,
  currentMatches: [],
  display: loadDisplayPrefs(),
};

function requireEl                       (id        )    {
  const el = document.getElementById(id);
  if (!el) throw new Error(`Missing DOM element: #${id}`);
  return el     ;
}

const els = {
  title: requireEl                    ("bank-title"),
  subtitle: requireEl                      ("bank-subtitle"),
  form: requireEl                 ("search-form"),
  query: requireEl                  ("query"),
  clearBtn: requireEl                   ("clear-btn"),
  mode: requireEl                   ("mode"),
  typeChips: requireEl                ("type-chips"),
  displayChips: document.getElementById("display-chips"),
  resultsHeading: requireEl                    ("results-heading"),
  statusBar: requireEl                 ("status-bar"),
  liveRegion: requireEl                 ("live-region"),
  results: requireEl                ("results"),
  loadMoreBtn: requireEl                   ("load-more-btn"),
  importBtn: document.getElementById("import-btn")                            ,
  builtinBankSelect: document.getElementById("builtin-bank-select"),
  downloadBankBtn: document.getElementById("download-bank-btn"),
  exportAnkiBtn: document.getElementById("export-anki-btn")                            ,
  resetBtn: document.getElementById("reset-btn")                            ,
  fileInput: document.getElementById("file-input")                           ,
  dropOverlay: document.getElementById("drop-overlay")                         ,
  specDetails: document.getElementById("jsonl-spec")                             ,
  exampleCode: document.getElementById("jsonl-example")                      ,
  copyExampleBtn: document.getElementById("copy-example-btn")                            ,
  downloadExampleBtn: document.getElementById("download-example-btn")                            ,
  lightbox: document.getElementById("fig-lightbox"),
  lightboxImg: document.getElementById("fig-lightbox-img"),
  lightboxCaption: document.getElementById("fig-lightbox-caption"),
  toast: requireEl                ("toast"),
};

let toastTimer = 0;
let liveTimer = 0;
let chipSignature = "";
const chipButtons = new Map                           ();
let dragDepth = 0;

function showToast(msg        , isError = false)       {
  els.toast.classList.toggle("error", isError);
  if (els.toast.textContent === msg) {
    els.toast.textContent = "";
    window.setTimeout(() => {
      els.toast.textContent = msg;
    }, 10);
  } else {
    els.toast.textContent = msg;
  }
  els.toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => els.toast.classList.remove("show"), isError ? 2600 : 1600);
}

function announceStatus(msg        )       {
  clearTimeout(liveTimer);
  liveTimer = window.setTimeout(() => {
    els.liveRegion.textContent = msg;
  }, LIVE_DEBOUNCE_MS);
}

function copyFallback(text        )          {
  const prevFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.setAttribute("aria-hidden", "true");
  ta.className = "qsearch-copy-buffer";
  document.body.appendChild(ta);
  try {
    ta.select();
    return document.execCommand("copy");
  } finally {
    document.body.removeChild(ta);
    if (prevFocus && prevFocus.isConnected) prevFocus.focus({ preventScroll: true });
  }
}

async function copyText(text        , label        )                {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      showToast(`已复制${label}`);
      return;
    }
    if (copyFallback(text)) {
      showToast(`已复制${label}`);
      return;
    }
    showToast("复制失败，请手动选中复制", true);
  } catch {
    showToast("复制失败，请手动选中复制", true);
  }
}

function collectMatchRanges(
  normStr        ,
  charMap                         ,
  parsedQuery             ,
)                          {
  const needles = normStr.includes(parsedQuery.norm)
    ? [parsedQuery.norm]
    : [...parsedQuery.segments].sort((a, b) => b.length - a.length);

  const ranges                          = [];
  for (const needle of needles) {
    if (!needle) continue;
    let pos = 0;
    while (pos < normStr.length) {
      const idx = normStr.indexOf(needle, pos);
      if (idx === -1) break;
      const endIdx = idx + needle.length - 1;
      if (charMap[idx] && charMap[endIdx]) {
        ranges.push([charMap[idx][0], charMap[endIdx][1]]);
      }
      pos = idx + needle.length;
    }
  }
  return ranges;
}

function mergeRanges(ranges                         )                          {
  const sorted = [...ranges].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged                          = [[sorted[0][0], sorted[0][1]]];
  for (let i = 1; i < sorted.length; i += 1) {
    const prev = merged[merged.length - 1];
    const curr = sorted[i];
    if (curr[0] <= prev[1]) prev[1] = Math.max(prev[1], curr[1]);
    else merged.push([curr[0], curr[1]]);
  }
  return merged;
}

function appendHighlighted(
  parent,
  text,
  parsedQuery,
) {
  const raw = String(text ?? "");
  if (!raw || !parsedQuery || !parsedQuery.norm) {
    parent.appendChild(document.createTextNode(raw));
    return;
  }

  const { norm, charMap } = normalizeWithMap(raw);
  const ranges = collectMatchRanges(norm, charMap, parsedQuery);
  if (ranges.length === 0) {
    parent.appendChild(document.createTextNode(raw));
    return;
  }

  let cursor = 0;
  for (const [start, end] of mergeRanges(ranges)) {
    if (start > cursor) parent.appendChild(document.createTextNode(raw.slice(cursor, start)));
    const mark = document.createElement("mark");
    mark.textContent = raw.slice(start, end);
    parent.appendChild(mark);
    cursor = end;
  }
  if (cursor < raw.length) parent.appendChild(document.createTextNode(raw.slice(cursor)));
}

/* --- Rich content renderer (pure DOM APIs, zero HTML string sinks) --- */

const DATA_IMG_RE = /^data:image\/(?:webp|png|jpeg|jpg|gif|svg\+xml);(?:base64,[A-Za-z0-9+/=\s]+|charset=utf-8,[^#]+)$/i;

function safeImageUrl(rawUrl) {
  const url = String(rawUrl ?? "").trim();
  if (!url || /[\x00-\x1f\x7f]/.test(url)) return null;
  if (url.startsWith("data:")) {
    return DATA_IMG_RE.test(url) ? url : null;
  }
  if (url.startsWith("//")) return null;
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(url)) {
    return /^https?:\/\//i.test(url) ? url : null;
  }
  return url;
}

function queryHitsRaw(raw, parsedQuery) {
  if (!parsedQuery || !parsedQuery.norm) return false;
  const hay = normalizeText(raw);
  if (!hay) return false;
  if (hay.includes(parsedQuery.norm)) return true;
  return parsedQuery.segments.some((s) => s && hay.includes(s));
}

function renderMathNode(tex, displayMode, parsedQuery) {
  const wrap = document.createElement(displayMode ? "div" : "span");
  wrap.className = displayMode ? "math-display katex-scroll-container qbank-math-display" : "qbank-math-inline";
  if (queryHitsRaw(tex, parsedQuery)) {
    wrap.classList.add("qbank-math-hit");
  }
  const katexApi = globalThis.katex;
  if (katexApi && typeof katexApi.render === "function") {
    try {
      katexApi.render(tex, wrap, {
        displayMode,
        throwOnError: false,
        trust: false,
        strict: "ignore",
      });
      return wrap;
    } catch {
      // fall through to raw TeX code fallback
    }
  }
  const fallback = document.createElement("code");
  fallback.className = "qbank-math-fallback";
  fallback.textContent = displayMode ? `$$${tex}$$` : `$${tex}$`;
  wrap.appendChild(fallback);
  return wrap;
}

function openLightbox(src, caption) {
  if (!els.lightbox || !els.lightboxImg) return;
  els.lightboxImg.src = src;
  els.lightboxImg.alt = caption || "";
  if (els.lightboxCaption) els.lightboxCaption.textContent = caption || "配图预览";
  if (typeof els.lightbox.showModal === "function") {
    els.lightbox.showModal();
  } else {
    els.lightbox.setAttribute("open", "");
  }
}

function makeImageEl(src, alt, isInline) {
  const safe = safeImageUrl(src);
  if (!safe) {
    const blocked = document.createElement("span");
    blocked.className = "qbank-img-blocked";
    blocked.textContent = alt ? `[已拦截不安全图片: ${alt}]` : "[已拦截不安全图片]";
    return blocked;
  }
  const img = document.createElement("img");
  img.src = safe;
  img.alt = alt || "";
  img.loading = "lazy";
  img.decoding = "async";
  if (isInline) img.className = "qbank-inline-img";
  img.addEventListener("click", () => openLightbox(safe, alt));
  return img;
}

function makeFigureEl(src, alt) {
  const safe = safeImageUrl(src);
  if (!safe) {
    return makeImageEl(src, alt, true);
  }
  const fig = document.createElement("figure");
  fig.className = "qbank-figure";
  fig.appendChild(makeImageEl(safe, alt, false));
  if (alt) {
    const cap = document.createElement("figcaption");
    cap.textContent = alt;
    fig.appendChild(cap);
  }
  return fig;
}

function findInlineDollarClose(text, start) {
  for (let i = start; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "\\") {
      i += 1;
      continue;
    }
    if (ch === "$") {
      if (i === start) return -1;
      if (/\s/.test(text[i - 1])) continue;
      if (i + 1 < text.length && /\d/.test(text[i + 1])) continue;
      return i;
    }
  }
  return -1;
}

function findDelimClose(text, closeToken, start) {
  let i = start;
  while (i < text.length) {
    if (text[i] === "\\" && closeToken !== "\\)" && closeToken !== "\\]") {
      i += 2;
      continue;
    }
    if (text.startsWith(closeToken, i)) return i;
    i += 1;
  }
  return -1;
}

function appendInline(parent, text, parsedQuery) {
  const s = String(text ?? "");
  let i = 0;
  let buf = "";

  const flush = () => {
    if (buf) {
      appendHighlighted(parent, buf, parsedQuery);
      buf = "";
    }
  };

  while (i < s.length) {
    // Escaped markdown/math punctuation
    if (s[i] === "\\" && i + 1 < s.length && (s[i + 1] === "$" || s[i + 1] === "`" || s[i + 1] === "*")) {
      buf += s[i + 1];
      i += 2;
      continue;
    }

    // Inline code `...`
    if (s[i] === "`") {
      const end = s.indexOf("`", i + 1);
      if (end !== -1) {
        flush();
        const code = document.createElement("code");
        code.className = "qbank-inline-code";
        appendHighlighted(code, s.slice(i + 1, end), parsedQuery);
        parent.appendChild(code);
        i = end + 1;
        continue;
      }
    }

    // Inline image ![alt](src)
    if (s[i] === "!" && s[i + 1] === "[") {
      const altEnd = s.indexOf("]", i + 2);
      if (altEnd !== -1 && s[altEnd + 1] === "(") {
        const urlEnd = s.indexOf(")", altEnd + 2);
        if (urlEnd !== -1) {
          flush();
          parent.appendChild(makeImageEl(s.slice(altEnd + 2, urlEnd), s.slice(i + 2, altEnd), true));
          i = urlEnd + 1;
          continue;
        }
      }
    }

    // Display math $$...$$ or \[...\]
    if (s.startsWith("$$", i)) {
      const end = findDelimClose(s, "$$", i + 2);
      if (end !== -1) {
        flush();
        parent.appendChild(renderMathNode(s.slice(i + 2, end).trim(), true, parsedQuery));
        i = end + 2;
        continue;
      }
    }
    if (s.startsWith("\\[", i)) {
      const end = findDelimClose(s, "\\]", i + 2);
      if (end !== -1) {
        flush();
        parent.appendChild(renderMathNode(s.slice(i + 2, end).trim(), true, parsedQuery));
        i = end + 2;
        continue;
      }
    }

    // Inline math \(...\)
    if (s.startsWith("\\(", i)) {
      const end = findDelimClose(s, "\\)", i + 2);
      if (end !== -1) {
        flush();
        parent.appendChild(renderMathNode(s.slice(i + 2, end).trim(), false, parsedQuery));
        i = end + 2;
        continue;
      }
    }

    // Inline math $...$ (Pandoc-style guard against currency like "$5 and $10")
    if (s[i] === "$" && s[i + 1] !== "$" && i + 1 < s.length && !/\s/.test(s[i + 1])) {
      const prev = i > 0 ? s[i - 1] : "";
      if (!/\d/.test(prev)) {
        const end = findInlineDollarClose(s, i + 1);
        if (end !== -1) {
          flush();
          parent.appendChild(renderMathNode(s.slice(i + 1, end).trim(), false, parsedQuery));
          i = end + 1;
          continue;
        }
      }
    }

    // Bold **...**
    if (s.startsWith("**", i)) {
      const end = s.indexOf("**", i + 2);
      if (end !== -1 && end > i + 2) {
        flush();
        const strong = document.createElement("strong");
        appendInline(strong, s.slice(i + 2, end), parsedQuery);
        parent.appendChild(strong);
        i = end + 2;
        continue;
      }
    }

    buf += s[i];
    i += 1;
  }

  flush();
}

function splitTableCells(line) {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|") && !trimmed.endsWith("\\|")) trimmed = trimmed.slice(0, -1);

  const cells = [];
  let cur = "";
  let inCode = false;
  let inDollar = false;
  let inParenMath = false;
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i];
    if (ch === "\\" && i + 1 < trimmed.length) {
      if (trimmed[i + 1] === "|" && !inCode && !inDollar && !inParenMath) {
        cur += "|";
        i += 1;
        continue;
      }
      if (trimmed[i + 1] === "(" && !inCode && !inDollar) inParenMath = true;
      else if (trimmed[i + 1] === ")" && inParenMath) inParenMath = false;
      cur += ch + trimmed[i + 1];
      i += 1;
      continue;
    }
    if (ch === "`" && !inDollar && !inParenMath) {
      inCode = !inCode;
      cur += ch;
      continue;
    }
    if (ch === "$" && !inCode && !inParenMath) {
      inDollar = !inDollar;
      cur += ch;
      continue;
    }
    if (ch === "|" && !inCode && !inDollar && !inParenMath) {
      cells.push(cur.trim());
      cur = "";
      continue;
    }
    cur += ch;
  }
  cells.push(cur.trim());
  return cells;
}

function isTableSeparatorRow(line) {
  const cells = splitTableCells(line);
  return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c));
}

function parseTableAlignments(line) {
  return splitTableCells(line).map((c) => {
    if (c.startsWith(":") && c.endsWith(":")) return "align-center";
    if (c.endsWith(":")) return "align-right";
    return "align-left";
  });
}

function buildTableEl(headerLine, sepLine, bodyLines, parsedQuery) {
  const wrap = document.createElement("div");
  wrap.className = "table-scroll-container t-matrix qbank-table-wrap";
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", "题目表格");
  wrap.setAttribute("tabindex", "0");
  const table = document.createElement("table");
  table.className = "qbank-table";

  const aligns = parseTableAlignments(sepLine);
  const thead = document.createElement("thead");
  const hrow = document.createElement("tr");
  splitTableCells(headerLine).forEach((cell, idx) => {
    const th = document.createElement("th");
    th.className = aligns[idx] || "align-left";
    appendInline(th, cell, parsedQuery);
    hrow.appendChild(th);
  });
  thead.appendChild(hrow);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const line of bodyLines) {
    const tr = document.createElement("tr");
    const cells = splitTableCells(line);
    for (let idx = 0; idx < aligns.length; idx += 1) {
      const td = document.createElement("td");
      td.className = aligns[idx] || "align-left";
      appendInline(td, cells[idx] ?? "", parsedQuery);
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
  return wrap;
}

const STANDALONE_IMG_RE = /^!\[([^\]]*)\]\(([^)\s]+)\)$/;

function appendRichBlock(parent, text, parsedQuery) {
  const raw = String(text ?? "").replace(/\r\n?/g, "\n");
  if (!raw) return;

  const container = document.createElement("div");
  container.className = "qbank-rich";

  const lines = raw.split("\n");
  let i = 0;
  let paraLines = [];

  const flushPara = () => {
    if (paraLines.length === 0) return;
    const p = document.createElement("p");
    p.className = "qbank-rich-p";
    paraLines.forEach((ln, idx) => {
      if (idx > 0) p.appendChild(document.createElement("br"));
      appendInline(p, ln, parsedQuery);
    });
    container.appendChild(p);
    paraLines = [];
  };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      flushPara();
      i += 1;
      continue;
    }

    // Fenced code block
    const fenceMatch = /^```([^\s`]*)\s*$/.exec(trimmed);
    if (fenceMatch) {
      flushPara();
      const lang = fenceMatch[1] || "";
      const codeLines = [];
      i += 1;
      while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      const pre = document.createElement("pre");
      pre.className = "qbank-code";
      const code = document.createElement("code");
      if (lang) code.setAttribute("data-lang", lang);
      appendHighlighted(code, codeLines.join("\n"), parsedQuery);
      pre.appendChild(code);
      container.appendChild(pre);
      continue;
    }

    // Standalone display math block $$...$$ or \[...\]
    if (trimmed.startsWith("$$")) {
      const sameLineEnd = trimmed.indexOf("$$", 2);
      if (sameLineEnd !== -1 && sameLineEnd === trimmed.length - 2) {
        flushPara();
        container.appendChild(renderMathNode(trimmed.slice(2, sameLineEnd).trim(), true, parsedQuery));
        i += 1;
        continue;
      }
      if (trimmed === "$$") {
        flushPara();
        const mathLines = [];
        i += 1;
        while (i < lines.length && lines[i].trim() !== "$$") {
          mathLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) i += 1;
        container.appendChild(renderMathNode(mathLines.join("\n").trim(), true, parsedQuery));
        continue;
      }
    }
    if (trimmed.startsWith("\\[")) {
      if (trimmed.endsWith("\\]") && trimmed.length >= 4) {
        flushPara();
        container.appendChild(renderMathNode(trimmed.slice(2, -2).trim(), true, parsedQuery));
        i += 1;
        continue;
      }
      if (trimmed === "\\[") {
        flushPara();
        const mathLines = [];
        i += 1;
        while (i < lines.length && lines[i].trim() !== "\\]") {
          mathLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) i += 1;
        container.appendChild(renderMathNode(mathLines.join("\n").trim(), true, parsedQuery));
        continue;
      }
    }

    // Markdown pipe table
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      lines[i + 1].includes("|") &&
      isTableSeparatorRow(lines[i + 1])
    ) {
      flushPara();
      const headerLine = line;
      const sepLine = lines[i + 1];
      const bodyLines = [];
      i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        bodyLines.push(lines[i]);
        i += 1;
      }
      container.appendChild(buildTableEl(headerLine, sepLine, bodyLines, parsedQuery));
      continue;
    }

    // Standalone image / circuit diagram
    const imgMatch = STANDALONE_IMG_RE.exec(trimmed);
    if (imgMatch) {
      flushPara();
      container.appendChild(makeFigureEl(imgMatch[2], imgMatch[1]));
      i += 1;
      continue;
    }

    paraLines.push(line);
    i += 1;
  }

  flushPara();
  parent.appendChild(container);
}

function countTypes(items                    )                            {
  const map = new Map                      ();
  for (const it of items) {
    map.set(it.type, (map.get(it.type) || 0) + 1);
  }
  return map;
}

const CUSTOM_OPTION_VALUE = "__custom__";

function syncBuiltinSelectDisplay() {
  const sel = els.builtinBankSelect;
  if (!sel) return;
  let customOpt = null;
  for (const child of sel.children || []) {
    if (child.value === CUSTOM_OPTION_VALUE) {
      customOpt = child;
      break;
    }
  }
  const showCustom = IS_CUSTOM_MODE && !state.isBuiltin && state.items.length > 0;
  if (showCustom) {
    if (!customOpt) {
      customOpt = document.createElement("option");
      customOpt.value = CUSTOM_OPTION_VALUE;
      sel.appendChild(customOpt);
    }
    customOpt.textContent = "自定义";
    sel.value = CUSTOM_OPTION_VALUE;
  } else {
    if (customOpt && typeof customOpt.remove === "function") customOpt.remove();
    sel.value = state.activeBuiltinId;
  }
}

function renderHeader() {
  if (IS_CUSTOM_MODE) {
    els.title.textContent = DEFAULT_BANK_NAME;
    document.title = INITIAL_TITLE;
  } else {
    els.title.textContent = state.bankName;
    document.title = state.isBuiltin ? INITIAL_TITLE : `${state.bankName} | ${DEFAULT_BANK_NAME}`;
  }
  const parts = [];
  if (IS_CUSTOM_MODE && state.items.length === 0) {
    parts.push(
      BUILTIN_BANKS.length > 0
        ? "未载入题库 · 可选择内置题库，或导入/拖入本地 .jsonl 文件"
        : "未载入题库 · 请选择或拖入 .jsonl 文件",
    );
  } else {
    const counts = countTypes(state.items);
    parts.push(`共 ${state.items.length} 题`);
    for (const [k, v] of counts) parts.push(`${TYPE_LABELS[k]} ${v}`);
  }
  if (state.bankNote) parts.push(state.bankNote);
  els.subtitle.textContent = parts.join(" · ");
  if (els.resetBtn) els.resetBtn.hidden = IS_CUSTOM_MODE ? state.items.length === 0 : true;
  if (els.downloadBankBtn) els.downloadBankBtn.hidden = !state.activeRawText;
  if (els.exportAnkiBtn) els.exportAnkiBtn.hidden = state.items.length === 0;
  if (els.specDetails) els.specDetails.open = state.items.length === 0;
  syncBuiltinSelectDisplay();
}

function syncChipStates()       {
  for (const [value, btn] of chipButtons) {
    btn.setAttribute("aria-pressed", String(state.activeType === value));
  }
}

function renderTypeChips()       {
  const counts = countTypes(state.items);
  const entries                                        = [["ALL", `全部 (${state.items.length})`]];
  for (const [t, n] of counts) entries.push([t, `${TYPE_LABELS[t]} (${n})`]);
  const sig = entries.map(([k, l]) => `${k}\x00${l}`).join("\x01");

  if (sig === chipSignature && chipButtons.size > 0) {
    syncChipStates();
    return;
  }

  chipSignature = sig;
  chipButtons.clear();
  const frag = document.createDocumentFragment();
  for (const [value, label] of entries) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip";
    btn.textContent = label;
    btn.setAttribute("aria-pressed", String(state.activeType === value));
    btn.addEventListener("click", () => {
      state.activeType = value;
      state.shownLimit = PAGE_SIZE;
      syncChipStates();
      runSearch();
    });
    chipButtons.set(value, btn);
    frag.appendChild(btn);
  }
  els.typeChips.replaceChildren(frag);
}

function makeBadge(text        , extraClass = "")                  {
  const span = document.createElement("span");
  span.className = extraClass ? `badge ${extraClass}` : "badge";
  span.textContent = text;
  return span;
}

function buildStrengthLabel(match                 )         {
  if (match.matchKind === "cross-field") return `跨字段 ${match.strength}%`;
  if (match.matchKind === "field-segments") return `片段 ${match.strength}%`;
  return `匹配 ${match.strength}%`;
}

function buildCopyActions(item                  )                 {
  const actions = document.createElement("div");
  actions.className = "card-actions";

  const copyAnsBtn = document.createElement("button");
  copyAnsBtn.type = "button";
  copyAnsBtn.className = "btn btn-sm";
  copyAnsBtn.textContent = "复制答案";
  copyAnsBtn.setAttribute("aria-label", `复制答案，${item.id}`);
  copyAnsBtn.addEventListener("click", () => {
    void copyText(item.answerText, "答案");
  });
  actions.appendChild(copyAnsBtn);

  const copyAllBtn = document.createElement("button");
  copyAllBtn.type = "button";
  copyAllBtn.className = "btn btn-sm";
  copyAllBtn.textContent = "复制整题";
  copyAllBtn.setAttribute("aria-label", `复制整题，${item.id}`);
  copyAllBtn.addEventListener("click", () => {
    const optText =
      item.type === "boolean" || isSubjectiveType(item.type)
        ? ""
        : "\n" + item.choices.map((o, i) => `${choiceKey(i)}. ${o}`).join("\n");
  const hintsText = Array.isArray(item.hints) && item.hints.length > 0
      ? `\n提示：${item.hints.join(" / ")}`
      : "";
    const expText = item.explanation ? `\n解析：${item.explanation}` : "";
    const revText = item.review ? `\n复盘：${item.review}` : "";
    void copyText(`${item.question}${optText}${hintsText}\n答案：${item.answerText}${expText}${revText}`, "整题");
  });
  actions.appendChild(copyAllBtn);
  return actions;
}

function buildCardMeta(match                 , parsedQuery             )              {
  const { item } = match;
  const meta = document.createElement("div");
  meta.className = "card-meta";

  const qid = document.createElement("span");
  qid.className = "qid";
  appendHighlighted(qid, item.id, state.mode === "all" ? parsedQuery : null);
  meta.appendChild(qid);

  meta.appendChild(makeBadge(TYPE_LABELS[item.type], "badge-accent"));
  if (item.category) {
    meta.appendChild(makeBadge(item.category, match.hitFields.includes("类别") ? "badge-secondary" : ""));
  }
  if (Array.isArray(item.tags)) {
    for (const tag of item.tags) meta.appendChild(makeBadge(`#${tag}`));
  }
  if (item.duplicates && item.duplicates > 1) {
    meta.appendChild(makeBadge(`文档重复 ×${item.duplicates}`));
  }
  if (item.examOnly) meta.appendChild(makeBadge("仅考试·待核", "badge-warn"));

  const onlyQuestion = match.hitFields.length === 1 && match.hitFields[0] === "题干";
  if (match.hitFields.length > 0 && !onlyQuestion) {
    meta.appendChild(makeBadge(`命中: ${match.hitFields.join("/")}`));
  }
  if (parsedQuery.norm && match.matchKind !== "exact") {
    meta.appendChild(makeBadge(buildStrengthLabel(match), "badge-warn"));
  }
  meta.appendChild(buildCopyActions(item));
  return meta;
}

function detectBankPanels(items) {
  const avail = { hint: false, answer: true, solution: false, review: false };
  for (const it of items) {
    if (Array.isArray(it.hints) && it.hints.length > 0) avail.hint = true;
    if (it.explanation) avail.solution = true;
    if (it.review) avail.review = true;
    if (avail.hint && avail.solution && avail.review) break;
  }
  return avail;
}

function applyDisplayToggleToRenderedCards(panelKey, isOpen) {
  if (!els.results || typeof els.results.querySelectorAll !== "function") return;
  const detailsList = els.results.querySelectorAll(`details[data-panel="${panelKey}"]`);
  for (const d of detailsList) {
    d.open = isOpen;
  }
  if (panelKey === "answer") {
    const cards = els.results.querySelectorAll(".card");
    for (const card of cards) {
      card.classList.toggle("answer-revealed", isOpen);
    }
  }
}

function renderDisplayChips() {
  if (!els.displayChips) return;
  if (state.items.length === 0) {
    els.displayChips.replaceChildren();
    return;
  }
  const avail = detectBankPanels(state.items);
  const frag = document.createDocumentFragment();
  for (const meta of DISPLAY_PANEL_META) {
    if (!avail[meta.key]) continue;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip";
    btn.textContent = meta.label;
    btn.setAttribute("data-display-key", meta.key);
    btn.setAttribute("aria-pressed", String(state.display[meta.key]));
    btn.addEventListener("click", () => {
      const next = !state.display[meta.key];
      state.display[meta.key] = next;
      saveDisplayPrefs(state.display);
      btn.setAttribute("aria-pressed", String(next));
      applyDisplayToggleToRenderedCards(meta.key, next);
    });
    frag.appendChild(btn);
  }
  els.displayChips.replaceChildren(frag);
}

function makeDisclosurePanel(panelKey, summaryLabel, defaultOpen, isHit, buildBodyFn) {
  const det = document.createElement("details");
  det.className = `m3-disclosure qbank-panel-${panelKey}`;
  det.setAttribute("data-panel", panelKey);
  if (defaultOpen) det.open = true;
  const summary = document.createElement("summary");
  summary.className = "m3-disclosure__summary";
  const indicator = document.createElement("span");
  indicator.className = "m3-disclosure__indicator";
  indicator.setAttribute("aria-hidden", "true");
  const titleSpan = document.createElement("span");
  titleSpan.className = "m3-disclosure__title";
  titleSpan.textContent = isHit ? `${summaryLabel}（含检索词）` : summaryLabel;
  summary.appendChild(indicator);
  summary.appendChild(titleSpan);
  det.appendChild(summary);
  const body = document.createElement("div");
  body.className = "m3-disclosure__content";
  buildBodyFn(body);
  det.appendChild(body);
  return det;
}

function buildChoicesList(item, parsedQuery) {
  const correctIndices = getCorrectOptionIndices(item);
  const maxLen = item.choices.reduce((m, o) => Math.max(m, o.length), 0);
  const hasRich = item.choices.some((o) => /[$\\`!|]/.test(o));
  const ul = document.createElement("ul");
  ul.className = !hasRich && maxLen <= 18 ? "options cols-2" : "options";
  ul.setAttribute("role", "list");

  item.choices.forEach((opt, idx) => {
    const hit = correctIndices.has(idx);
    const li = document.createElement("li");
    li.className = hit ? "option is-correct" : "option";

    const mark = document.createElement("span");
    mark.className = "opt-mark";
    mark.setAttribute("aria-hidden", "true");
    if (hit) {
      const circle = document.createElement("span");
      circle.className = "opt-mark-circle";
      circle.textContent = `○ ${choiceKey(idx)}.`;
      const check = document.createElement("span");
      check.className = "opt-mark-check";
      check.textContent = `✓ ${choiceKey(idx)}.`;
      mark.appendChild(circle);
      mark.appendChild(check);
    } else {
      mark.textContent = `○ ${choiceKey(idx)}.`;
    }
    li.appendChild(mark);

    if (hit) {
      const srHit = document.createElement("span");
      srHit.className = "visually-hidden sr-correct";
      srHit.textContent = "正确答案：";
      li.appendChild(srHit);
    }

    const textSpan = document.createElement("span");
    textSpan.className = "opt-body";
    appendInline(textSpan, opt, state.mode === "all" ? parsedQuery : null);
    li.appendChild(textSpan);
    ul.appendChild(li);
  });
  return ul;
}

function buildAnswerDisclosure(item, parsedQuery, card) {
  const ansKeys =
    item.type === "boolean" || isSubjectiveType(item.type)
      ? ""
      : item.answer.map(choiceKey).join("");
  const isHit = Boolean(parsedQuery.norm && state.mode !== "question" && queryHitsRaw(item.answerText, parsedQuery));
  const det = makeDisclosurePanel("answer", "答案", state.display.answer, isHit, (body) => {
    const ansRow = document.createElement("div");
    ansRow.className = "qbank-answer-row";
    if (ansKeys) {
      const keyBadge = document.createElement("span");
      keyBadge.className = "badge badge-accent qbank-answer-key";
      keyBadge.textContent = ansKeys;
      ansRow.appendChild(keyBadge);
    }
    const ansBody = document.createElement("div");
    ansBody.className = "answer-body";
    appendRichBlock(ansBody, item.answerText, state.mode === "question" ? null : parsedQuery);
    ansRow.appendChild(ansBody);
    body.appendChild(ansRow);

    if (item.altAnswers && item.altAnswers.length > 0) {
      const altLine = document.createElement("div");
      altLine.className = "alt-answer-line";
      const altLabel = document.createElement("span");
      altLabel.className = "answer-label";
      altLabel.textContent = "⚠ 另见答案";
      altLine.appendChild(altLabel);
      const altText = document.createElement("span");
      const altJoined = isSubjectiveType(item.type)
        ? item.altAnswers.join(" | ")
        : item.altAnswers
            .map((indices) => indices.map((i) => item.choices[i]).filter(Boolean).join(" / "))
            .join(" | ");
      appendInline(altText, altJoined, state.mode === "question" ? null : parsedQuery);
      altLine.appendChild(altText);
      body.appendChild(altLine);
    }
  });
  det.addEventListener("toggle", () => {
    card.classList.toggle("answer-revealed", Boolean(det.open));
  });
  return det;
}

function buildCard(match, parsedQuery, index) {
  const { item } = match;
  const card = document.createElement("article");
  const baseClass = index >= DEFER_AFTER_INDEX ? "card card-deferred" : "card";
  card.className = state.display.answer ? `${baseClass} answer-revealed` : baseClass;
  card.appendChild(buildCardMeta(match, parsedQuery));

  const stem = document.createElement("div");
  stem.className = "stem stem-rich";
  appendRichBlock(stem, item.question, state.mode === "answer" ? null : parsedQuery);
  card.appendChild(stem);

  if (item.type !== "boolean" && !isSubjectiveType(item.type)) {
    card.appendChild(buildChoicesList(item, parsedQuery));
  }

  if (Array.isArray(item.hints) && item.hints.length > 0) {
    item.hints.forEach((hintText, idx) => {
      const label = item.hints.length === 1 ? "提示" : `提示 ${idx + 1}`;
      const isHit = Boolean(parsedQuery.norm && state.mode === "all" && queryHitsRaw(hintText, parsedQuery));
      card.appendChild(
        makeDisclosurePanel("hint", label, state.display.hint, isHit, (body) => {
          appendRichBlock(body, hintText, state.mode === "all" ? parsedQuery : null);
        }),
      );
    });
  }

  card.appendChild(buildAnswerDisclosure(item, parsedQuery, card));

  if (item.explanation) {
    const isHit = Boolean(parsedQuery.norm && state.mode === "all" && queryHitsRaw(item.explanation, parsedQuery));
    card.appendChild(
      makeDisclosurePanel("solution", "完整解答", state.display.solution, isHit, (body) => {
        appendRichBlock(body, item.explanation, state.mode === "all" ? parsedQuery : null);
      }),
    );
  }

  if (item.review) {
    const isHit = Boolean(parsedQuery.norm && state.mode === "all" && queryHitsRaw(item.review, parsedQuery));
    card.appendChild(
      makeDisclosurePanel("review", "复盘", state.display.review, isHit, (body) => {
        appendRichBlock(body, item.review, state.mode === "all" ? parsedQuery : null);
      }),
    );
  }

  if (item.source) {
    const src = document.createElement("div");
    src.className = "qbank-source";
    src.textContent = `来源：${item.source}`;
    card.appendChild(src);
  }

  return card;
}

function computeMatches(
  rawQuery        ,
  parsedQuery             ,
)                                                                             {
  if (rawQuery && !parsedQuery.norm) {
    return {
      matches: [],
      summaryText: "未包含有效搜索字符",
      emptyMessage: `「${rawQuery}」只包含标点或空白字符，请输入关键词、数字或缩写。`,
    };
  }
  if (!parsedQuery.norm) {
    const filtered =
      state.activeType === "ALL"
        ? state.items
        : state.items.filter((it) => it.type === state.activeType);
    const matches                    = filtered.map((item) => ({
      item,
      rank: 0,
      strength: 100,
      coverRatio: 0,
      hitRatio: 0,
      hitLen: 0,
      matchKind: "exact",
      hitFields: [],
      hitSegments: [],
    }));
    const shownNote = matches.length > state.shownLimit ? `，当前显示前 ${state.shownLimit} 题` : "";
    return { matches, summaryText: `浏览模式：共 ${matches.length} 题${shownNote}` };
  }

  const types = state.activeType === "ALL" ? null : [state.activeType];
  const rs = searchBank(state.items, rawQuery, { mode: state.mode, types, limit: 0 });
  const parts           = [];
  if (rs.counts.question > 0) parts.push(`题干 ${rs.counts.question}`);
  if (rs.counts.answerOrChoice > 0) parts.push(`答案/选项 ${rs.counts.answerOrChoice}`);
  if (rs.counts.category > 0) parts.push(`仅类别 ${rs.counts.category}`);
  const shownNote = rs.total > state.shownLimit ? `，显示前 ${state.shownLimit} 题` : "";
  const breakdown = parts.length > 0 ? `（${parts.join(" · ")}）` : "";
  return { matches: rs.results, summaryText: `命中 ${rs.total} 题${shownNote}${breakdown}` };
}

function runSearch()       {
  const rawQuery = state.query.trim();
  const parsedQuery = parseQuery(rawQuery);
  const { matches, summaryText, emptyMessage } = computeMatches(rawQuery, parsedQuery);

  state.currentMatches = matches;
  els.statusBar.textContent = summaryText;
  announceStatus(summaryText);

  if (matches.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent =
      emptyMessage ??
      (parsedQuery.norm
        ? `未找到与「${rawQuery}」匹配的题目，试试缩短关键词或用空格拆词。`
        : "当前题库暂无题目。");
    els.results.replaceChildren(empty);
    els.loadMoreBtn.hidden = true;
    return;
  }

  const visible = matches.slice(0, state.shownLimit);
  const frag = document.createDocumentFragment();
  visible.forEach((m, idx) => frag.appendChild(buildCard(m, parsedQuery, idx)));
  els.results.replaceChildren(frag);

  const remaining = matches.length - visible.length;
  if (remaining > 0) {
    els.loadMoreBtn.textContent = `显示更多（剩余 ${remaining} 题）`;
    els.loadMoreBtn.hidden = false;
  } else {
    els.loadMoreBtn.hidden = true;
  }
}

function resetFilters()       {
  state.query = "";
  els.query.value = "";
  els.clearBtn.hidden = true;
  state.mode = "all";
  els.mode.value = "all";
  state.activeType = "ALL";
  state.shownLimit = PAGE_SIZE;
}

function syncBankQueryParam(bankId) {
  try {
    if (typeof window.history?.replaceState !== "function" || !window.location?.href) return;
    const url = new URL(window.location.href);
    if (bankId) url.searchParams.set("bank", bankId);
    else url.searchParams.delete("bank");
    window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
  } catch {
    // ignore in restricted environments
  }
}

function resetDisplayPrefs() {
  state.display = { hint: false, answer: false, solution: false, review: false };
  saveDisplayPrefs(state.display);
}

function applyLoadedBank(opts) {
  state.bankName = opts.bankName;
  state.bankNote = opts.bankNote;
  state.isBuiltin = opts.isBuiltin;
  state.activeBuiltinId = opts.activeBuiltinId ?? "";
  state.activeRawText = opts.rawText ?? "";
  state.activeDownloadName = opts.downloadName ?? "";
  state.items = opts.items;
  resetFilters();
  resetDisplayPrefs();
  renderHeader();
  renderTypeChips();
  renderDisplayChips();
  runSearch();
}

async function selectBuiltinBank(bankId) {
  const token = ++activeFetchToken;
  if (!bankId) {
    applyLoadedBank({
      bankName: DEFAULT_BANK_NAME,
      bankNote: DEFAULT_BANK_NOTE,
      isBuiltin: true,
      activeBuiltinId: "",
      rawText: "",
      downloadName: "",
      items: [],
    });
    syncBankQueryParam("");
    return;
  }
  const spec = BUILTIN_BANKS.find((b) => b.id === bankId);
  if (!spec) {
    showToast(`未找到内置题库：${bankId}`, true);
    if (els.builtinBankSelect) els.builtinBankSelect.value = state.activeBuiltinId;
    return;
  }

  const cached = builtinBankCache.get(spec.id);
  if (cached) {
    applyLoadedBank({
      bankName: spec.label,
      bankNote: spec.note || "内置离线题库（按需加载）",
      isBuiltin: true,
      activeBuiltinId: spec.id,
      rawText: cached.rawText,
      downloadName: spec.downloadName || `${spec.id}.jsonl`,
      items: cached.items,
    });
    syncBankQueryParam(spec.id);
    showToast(`已切换至「${spec.label}」（${cached.items.length} 题）`);
    return;
  }

  const prevId = state.activeBuiltinId;
  if (els.builtinBankSelect) els.builtinBankSelect.disabled = true;
  els.subtitle.textContent = `正在加载「${spec.label}」…`;
  try {
    if (typeof globalThis.fetch !== "function") {
      throw new Error("当前环境不支持 fetch");
    }
    const resp = await globalThis.fetch(spec.url);
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const rawText = await resp.text();
    if (token !== activeFetchToken) return;
    const { items } = parseBankJsonl(rawText);
    if (items.length === 0) {
      throw new Error("未解析出任何题目");
    }
    builtinBankCache.set(spec.id, { rawText, items });
    applyLoadedBank({
      bankName: spec.label,
      bankNote: spec.note || "内置离线题库（按需加载）",
      isBuiltin: true,
      activeBuiltinId: spec.id,
      rawText,
      downloadName: spec.downloadName || `${spec.id}.jsonl`,
      items,
    });
    syncBankQueryParam(spec.id);
    showToast(`已载入「${spec.label}」（${items.length} 题）`);
  } catch (err) {
    if (token !== activeFetchToken) return;
    state.activeBuiltinId = prevId;
    renderHeader();
    showToast(`加载「${spec.label}」失败: ${err instanceof Error ? err.message : String(err)}`, true);
  } finally {
    if (token === activeFetchToken && els.builtinBankSelect) {
      els.builtinBankSelect.disabled = false;
    }
  }
}

function populateBuiltinBankSelect() {
  if (!IS_CUSTOM_MODE || !els.builtinBankSelect || BUILTIN_BANKS.length === 0) return;
  const wrap = els.builtinBankSelect.closest?.(".builtin-select-wrap") ?? els.builtinBankSelect.parentElement;
  if (wrap) wrap.hidden = false;
  const frag = document.createDocumentFragment();
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "选择内置题库…";
  frag.appendChild(placeholder);
  for (const b of BUILTIN_BANKS) {
    const opt = document.createElement("option");
    opt.value = b.id;
    opt.textContent = typeof b.count === "number" ? `${b.label}（${b.count} 题）` : b.label;
    frag.appendChild(opt);
  }
  els.builtinBankSelect.replaceChildren(frag);
  els.builtinBankSelect.addEventListener("change", () => {
    if (els.builtinBankSelect.value === CUSTOM_OPTION_VALUE) return;
    void selectBuiltinBank(els.builtinBankSelect.value);
  });
}

function downloadFile(content, filename, mime, toastLabel) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  showToast(toastLabel);
}

function loadBankText(rawText, meta) {
  const { items } = parseBankJsonl(rawText);
  if (items.length === 0) {
    throw new Error("未解析出任何题目");
  }
  applyLoadedBank({
    bankName: meta.bankName,
    bankNote: meta.bankNote,
    isBuiltin: meta.isBuiltin,
    activeBuiltinId: meta.activeBuiltinId ?? "",
    rawText,
    downloadName: meta.downloadName,
    items,
  });
  syncBankQueryParam(meta.activeBuiltinId ?? "");
  return items;
}

function loadImportedFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".jsonl")) {
    showToast("仅支持导入 .jsonl 题库文件", true);
    return;
  }
  if (file.size > MAX_IMPORT_BYTES) {
    showToast("文件超过 25 MB 上限，无法在本地载入", true);
    return;
  }
  const reader = new FileReader();
  reader.onerror = () => showToast("读取文件失败，请重试", true);
  reader.onload = () => {
    try {
      activeFetchToken += 1;
      const items = loadBankText(String(reader.result ?? ""), {
        bankName: file.name.replace(/\.jsonl$/i, ""),
        bankNote: `本地导入：${file.name}`,
        isBuiltin: false,
        activeBuiltinId: "",
        downloadName: file.name,
      });
      showToast(`已载入 ${items.length} 题`);
    } catch (err) {
      showToast(`导入失败: ${err instanceof Error ? err.message : String(err)}`, true);
    }
  };
  reader.readAsText(file, "utf-8");
}

function hasDraggedFiles(e           )          {
  const types = e.dataTransfer?.types;
  return Boolean(types && Array.from(types).includes("Files"));
}

function isEditableTarget(el                    )          {
  if (!(el instanceof HTMLElement)) return false;
  return (
    el.isContentEditable ||
    el.tagName === "INPUT" ||
    el.tagName === "TEXTAREA" ||
    el.tagName === "SELECT"
  );
}

// Search & bank events (theme & palette are owned by shirone-reader shell)
els.form.addEventListener("submit", (e             ) => {
  e.preventDefault();
  runSearch();
});
els.query.addEventListener("keydown", (e               ) => {
  if (e.key === "Enter") {
    e.preventDefault();
    if (e.isComposing || e.keyCode === 229) return;
    runSearch();
  }
});
els.query.addEventListener("input", () => {
  state.query = els.query.value;
  state.shownLimit = PAGE_SIZE;
  els.clearBtn.hidden = !state.query;
  runSearch();
});
els.clearBtn.addEventListener("click", () => {
  els.query.value = "";
  state.query = "";
  state.shownLimit = PAGE_SIZE;
  els.clearBtn.hidden = true;
  els.query.focus();
  runSearch();
});
els.mode.addEventListener("change", () => {
  const value = els.mode.value;
  state.mode = value === "question" || value === "answer" ? value : "all";
  state.shownLimit = PAGE_SIZE;
  runSearch();
});
els.loadMoreBtn.addEventListener("click", () => {
  const prevShown = Math.min(state.shownLimit, state.currentMatches.length);
  state.shownLimit += PAGE_SIZE;
  runSearch();
  if (els.loadMoreBtn.hidden) {
    const targetCard = els.results.children[prevShown];
    if (targetCard instanceof HTMLElement) {
      targetCard.setAttribute("tabindex", "-1");
      targetCard.focus();
    } else {
      els.resultsHeading.focus();
    }
  }
});
if (els.importBtn && els.fileInput) {
  const fileInput = els.fileInput;
  els.importBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    loadImportedFile(fileInput.files?.[0]);
    fileInput.value = "";
  });
}
if (els.downloadBankBtn) {
  els.downloadBankBtn.addEventListener("click", () => {
    if (!state.activeRawText) return;
    const filename = state.activeDownloadName || `${state.activeBuiltinId || "qbank"}.jsonl`;
    downloadFile(state.activeRawText, filename, "application/x-ndjson;charset=utf-8", `已下载 ${filename}`);
  });
}
if (els.resetBtn) {
  els.resetBtn.addEventListener("click", () => {
    activeFetchToken += 1;
    applyLoadedBank({
      bankName: DEFAULT_BANK_NAME,
      bankNote: DEFAULT_BANK_NOTE,
      isBuiltin: true,
      activeBuiltinId: "",
      rawText: "",
      downloadName: "",
      items: BUILTIN_ITEMS,
    });
    syncBankQueryParam("");
    els.query.focus();
    showToast(IS_CUSTOM_MODE ? "已清空题库" : "已重置");
  });
}
if (els.copyExampleBtn && els.exampleCode) {
  const exampleCode = els.exampleCode;
  els.copyExampleBtn.addEventListener("click", () => {
    void copyText(`${(exampleCode.textContent ?? "").trim()}\n`, "示例 JSONL");
  });
}
function escapeAnkiHtml(text        )         {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll("\t", " ")
    .replace(/\r\n|\r|\n/g, "<br>");
}

function formatAnkiTag(raw        )         {
  return String(raw ?? "").trim().replace(/\s+/g, "_");
}

function formatAnkiChoiceAnswer(choices          , indices          )         {
  return indices.map((idx) => `${choiceKey(idx)}. ${choices[idx] ?? ""}`).map(escapeAnkiHtml).join("<br>");
}

function buildAnkiTsv(items                    , bankName        )         {
  const lines = [
    "#separator:tab",
    "#html:true",
    "#guid column:1",
    "#tags column:4",
  ];
  const deckTag = formatAnkiTag(bankName);
  for (const item of items) {
    const typeLabel = TYPE_LABELS[item.type] ?? item.type;
    const stem = `[${escapeAnkiHtml(typeLabel)}] ${escapeAnkiHtml(item.question)}`;
    let front = stem;
    let back = "";
    if (item.type === "boolean") {
      back = `<b>${escapeAnkiHtml(formatAnswerText(item.choices, item.answer, item.type))}</b>`;
    } else if (isSubjectiveType(item.type)) {
      back = escapeAnkiHtml(formatAnswerText(item.choices, item.answer, item.type));
    } else {
      const optionsHtml = item.choices
        .map((choice, idx) => `${choiceKey(idx)}. ${escapeAnkiHtml(choice)}`)
        .join("<br>");
      front = `${stem}<br>${optionsHtml}`;
      const keys = item.answer.map((idx) => choiceKey(idx)).join("、");
      back = `<b>${escapeAnkiHtml(keys)}</b><br>${formatAnkiChoiceAnswer(item.choices, item.answer)}`;
    }
    if (item.altAnswers && item.altAnswers.length > 0) {
      const altText = item.altAnswers
        .map((alt) => {
          if (isSubjectiveType(item.type)) return escapeAnkiHtml(String(alt));
          return item.type === "boolean"
            ? escapeAnkiHtml(formatAnswerText(item.choices, alt, item.type))
            : escapeAnkiHtml(alt.map((idx) => choiceKey(idx)).join("、"));
        })
        .join(" / ");
      back += `<br><small>备选答案：${altText}</small>`;
    }
    if (item.explanation) {
      back += `<br><hr><small>${escapeAnkiHtml(item.explanation)}</small>`;
    }
    if (item.review) {
      back += `<br><small>复盘：${escapeAnkiHtml(item.review)}</small>`;
    }
    if (item.source) {
      back += `<br><small>来源：${escapeAnkiHtml(item.source)}</small>`;
    }
    const tags = [];
    for (const rawTag of [
      deckTag,
      formatAnkiTag(item.category),
      formatAnkiTag(typeLabel),
      ...(Array.isArray(item.tags) ? item.tags.map(formatAnkiTag) : []),
    ]) {
      if (rawTag && !tags.includes(rawTag)) tags.push(rawTag);
    }
    const guid = String(item.id).replace(/[\t\r\n]+/g, "");
    lines.push([guid, front, back, tags.join(" ")].join("\t"));
  }
  return `${lines.join("\n")}\n`;
}

if (els.exportAnkiBtn) {
  els.exportAnkiBtn.addEventListener("click", () => {
    if (state.items.length === 0) return;
    const tsv = buildAnkiTsv(state.items, state.bankName);
    const safeBase = state.bankName.replace(/[\\/:*?"<>|\s]+/g, "-").replace(/^-+|-+$/g, "") || "qbank";
    const filename = `${safeBase}-anki.txt`;
    downloadFile(tsv, filename, "text/tab-separated-values;charset=utf-8", `已导出 ${state.items.length} 题：${filename}`);
  });
}

if (els.downloadExampleBtn && els.exampleCode) {
  const exampleCode = els.exampleCode;
  els.downloadExampleBtn.addEventListener("click", () => {
    downloadFile(`${(exampleCode.textContent ?? "").trim()}\n`, "example-bank.jsonl", "application/x-ndjson;charset=utf-8", "已下载 example-bank.jsonl");
  });
}

function isShellOverlayOpen()          {
  const searchPanel = document.getElementById("search-panel");
  if (searchPanel && !searchPanel.hidden) return true;
  const palettePopover = document.getElementById("palette-popover");
  return Boolean(palettePopover && palettePopover.classList.contains("open"));
}

function handleGlobalKeydown(e               )       {
  if (e.isComposing || e.keyCode === 229) return;
  const plainSlash = e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey;
  if (plainSlash && !isEditableTarget(document.activeElement) && !isShellOverlayOpen()) {
    e.preventDefault();
    els.query.focus();
    els.query.select();
    return;
  }
  if (e.key === "Escape" && !isShellOverlayOpen() && document.activeElement !== els.mode && state.query) {
    els.query.value = "";
    state.query = "";
    state.shownLimit = PAGE_SIZE;
    els.clearBtn.hidden = true;
    runSearch();
  }
}

document.addEventListener("keydown", handleGlobalKeydown);

// Drag & drop import events (custom mode only)
if (IS_CUSTOM_MODE && els.dropOverlay) {
  const dropOverlay = els.dropOverlay;
  window.addEventListener("dragenter", (e           ) => {
    if (!hasDraggedFiles(e)) return;
    e.preventDefault();
    dragDepth += 1;
    dropOverlay.classList.add("show");
  });
  window.addEventListener("dragover", (e           ) => {
    if (!hasDraggedFiles(e)) return;
    e.preventDefault();
  });
  window.addEventListener("dragleave", (e           ) => {
    if (dragDepth === 0) return;
    if (e.relatedTarget === null) {
      dragDepth = 0;
    } else {
      dragDepth = Math.max(0, dragDepth - 1);
    }
    if (dragDepth === 0) dropOverlay.classList.remove("show");
  });
  window.addEventListener("blur", () => {
    dragDepth = 0;
    dropOverlay.classList.remove("show");
  });
  window.addEventListener("drop", (e           ) => {
    if (!hasDraggedFiles(e)) return;
    e.preventDefault();
    dragDepth = 0;
    dropOverlay.classList.remove("show");
    loadImportedFile(e.dataTransfer?.files?.[0]);
  });
}

// Fallback for browsers without native <dialog closedby="any"> light-dismiss (e.g. Safari).
if (els.lightbox && typeof globalThis.HTMLDialogElement === "function" && !("closedBy" in globalThis.HTMLDialogElement.prototype)) {
  const dialog = els.lightbox;
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    const inside =
      rect.top <= event.clientY &&
      event.clientY <= rect.top + rect.height &&
      rect.left <= event.clientX &&
      event.clientX <= rect.left + rect.width;
    if (!inside && typeof dialog.close === "function") dialog.close();
  });
}

populateBuiltinBankSelect();
renderHeader();
renderTypeChips();
renderDisplayChips();
runSearch();
if (IS_CUSTOM_MODE && BUILTIN_BANKS.length > 0 && window.location?.search) {
  try {
    const initialBank = new URLSearchParams(window.location.search).get("bank");
    if (initialBank && BUILTIN_BANKS.some((b) => b.id === initialBank)) {
      void selectBuiltinBank(initialBank);
    }
  } catch {
    // ignore invalid search string
  }
}
})();
