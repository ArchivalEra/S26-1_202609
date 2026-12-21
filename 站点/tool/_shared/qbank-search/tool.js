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

             
                      
                  
                   
               
                    

const VALID_TYPES = new Set              (["single", "multi", "boolean"]);

const TYPE_LABELS                               = {
  single: "单选",
  multi: "多选",
  boolean: "判断",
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
]);

function fail(lineno        , msg        )        {
  throw new Error(`第 ${lineno} 行无效: ${msg}`);
}

/**
 * Convert a 0-based choice index to its display key (`A`..`Z`, then `AA`..).
 */
function choiceKey(index        )         {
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
function formatAnswerText(
  choices          ,
  answer          ,
  type              ,
)         {
  if (type === "boolean") return choices[answer[0]] ?? "";
  return answer.map((idx) => choices[idx]).filter(Boolean).join(" / ");
}

/**
 * Return the set of correct choice indices directly from the canonical 0-based array.
 */
function getCorrectOptionIndices(item                                     )              {
  return new Set(item.answer);
}

function validateAnswerArray(
  value         ,
  choiceCount        ,
  qtype              ,
  lineno        ,
  label        ,
)           {
  if (!Array.isArray(value) || value.length === 0) {
    fail(lineno, `${label} 必须是非空整数数组`);
  }
  const seen = new Set        ();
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

function validateOptionalFields(
  obj                         ,
  choiceCount        ,
  qtype              ,
  lineno        ,
  out                     ,
)       {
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
    if (!Array.isArray(obj.altAnswers)) fail(lineno, "altAnswers 必须是二维索引数组");
    out.altAnswers = obj.altAnswers.map((alt) =>
      validateAnswerArray(alt, choiceCount, qtype, lineno, "altAnswers"),
    );
  }
}

/**
 * Validate a single parsed JSON value against the canonical JSONL record contract.
 */
function validateJsonlRecord(raw         , lineno        )                      {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    fail(lineno, "每行必须是一个 JSON 对象");
  }
  const obj = raw                           ;
  for (const key of Object.keys(obj)) {
    if (!ALLOWED_KEYS.has(key)) fail(lineno, `未知字段 "${key}"`);
  }

  if (typeof obj.id !== "string" || !ID_RE.test(obj.id)) {
    fail(lineno, `id 无效: ${String(obj.id)}`);
  }
  if (typeof obj.type !== "string" || !VALID_TYPES.has(obj.type                )) {
    fail(lineno, `type 无效: ${String(obj.type)}（仅允许 single | multi | boolean）`);
  }
  const qtype = obj.type                ;
  if (typeof obj.question !== "string" || !obj.question.trim()) {
    fail(lineno, "question 必须是非空字符串");
  }
  if (!Array.isArray(obj.choices) || obj.choices.length < 2) {
    fail(lineno, "choices 必须是至少含 2 项的字符串数组");
  }
  const choices = obj.choices.map((c) => {
    if (typeof c !== "string" || !c.trim()) fail(lineno, "choices 每项必须是非空字符串");
    return c.trim();
  });
  if (
    qtype === "boolean" &&
    (choices.length !== 2 || choices[0] !== BOOLEAN_CHOICES[0] || choices[1] !== BOOLEAN_CHOICES[1])
  ) {
    fail(lineno, 'boolean 题型的 choices 必须为 ["正确", "错误"]');
  }
  const answer = validateAnswerArray(obj.answer, choices.length, qtype, lineno, "answer");
  if (typeof obj.category !== "string") {
    fail(lineno, "category 必须是字符串");
  }

  const record                      = {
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
function prepareItem(
  record                     ,
  meta                                    ,
)                   {
  const answerText = formatAnswerText(record.choices, record.answer, record.type);
  const _question = normalizeText(record.question);
  const _answer = normalizeText(answerText);
  const _category = normalizeText(record.category);
  const _choices = record.choices.map((c) => normalizeText(c));
  const item                   = {
    ...record,
    answerText,
    _question,
    _answer,
    _category,
    _choices,
    _all: [_question, _answer, _category, ..._choices].join(FIELD_JOIN),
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
  item                  ,
  mode            ,
  allowCategory         ,
)               {
  if (mode === "question") {
    return { question: item._question, answer: "", choices: [], category: "", hay: item._question };
  }
  if (mode === "answer") {
    return { question: "", answer: item._answer, choices: [], category: "", hay: item._answer };
  }
  const category = allowCategory ? item._category : "";
  const hay = allowCategory
    ? item._all
    : [item._question, item._answer, ...item._choices].join("\x00");
  return {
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

function primaryHasExact(fields              , qNorm        )          {
  if (!qNorm) return false;
  return Boolean(
    (fields.question && fields.question.includes(qNorm)) ||
      (fields.answer && fields.answer.includes(qNorm)) ||
      anyIncludes(fields.choices, qNorm),
  );
}

function categoryHasExact(fields              , qNorm        )          {
  return Boolean(qNorm && fields.category && fields.category.includes(qNorm));
}

function computeRank(
  fields              ,
  qNorm        ,
  segments          ,
)         {
  if (fields.question && fields.question.includes(qNorm)) return 0;
  if ((fields.answer && fields.answer.includes(qNorm)) || anyIncludes(fields.choices, qNorm)) {
    return 1;
  }
  if (fields.question && segments.some((s) => fields.question.includes(s))) return 2;
  if (
    (fields.answer && segments.some((s) => fields.answer.includes(s))) ||
    anyIncludesSome(fields.choices, segments)
  ) {
    return 3;
  }
  return 4;
}

function computeHitFields(
  fields              ,
  segments          ,
)                  {
  const hit                  = [];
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
  const matched                    = [];

  for (const item of prepared) {
    if (!passesTypeFilter(typeSet, item.type)) continue;
    const evaluation = evaluateCandidate(item, parsed, effectiveSegments, mode, allowCategory);
    if (evaluation) matched.push(evaluation);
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
const MAX_IMPORT_BYTES = 10 * 1024 * 1024;

const bankDataEl = document.getElementById("bank-data");
const BUILTIN_ITEMS                     = IS_CUSTOM_MODE
  ? []
  : parseBankJsonl(bankDataEl?.textContent ?? "").items;

const state           = {
  bankName: DEFAULT_BANK_NAME,
  bankNote: DEFAULT_BANK_NOTE,
  isBuiltin: true,
  items: BUILTIN_ITEMS,
  activeType: "ALL",
  mode: "all",
  query: "",
  shownLimit: PAGE_SIZE,
  currentMatches: [],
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
  resultsHeading: requireEl                    ("results-heading"),
  statusBar: requireEl                 ("status-bar"),
  liveRegion: requireEl                 ("live-region"),
  results: requireEl                ("results"),
  loadMoreBtn: requireEl                   ("load-more-btn"),
  importBtn: document.getElementById("import-btn")                            ,
  exportAnkiBtn: document.getElementById("export-anki-btn")                            ,
  resetBtn: document.getElementById("reset-btn")                            ,
  fileInput: document.getElementById("file-input")                           ,
  dropOverlay: document.getElementById("drop-overlay")                         ,
  specDetails: document.getElementById("jsonl-spec")                             ,
  exampleCode: document.getElementById("jsonl-example")                      ,
  copyExampleBtn: document.getElementById("copy-example-btn")                            ,
  downloadExampleBtn: document.getElementById("download-example-btn")                            ,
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
  parent      ,
  text        ,
  parsedQuery                    ,
)       {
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

function countTypes(items                    )                            {
  const map = new Map                      ();
  for (const it of items) {
    map.set(it.type, (map.get(it.type) || 0) + 1);
  }
  return map;
}

function renderHeader()       {
  els.title.textContent = state.bankName;
  document.title = state.isBuiltin ? INITIAL_TITLE : `${state.bankName} | ${DEFAULT_BANK_NAME}`;
  const parts           = [];
  if (IS_CUSTOM_MODE && state.items.length === 0) {
    parts.push("未载入题库 · 请选择或拖入 .jsonl 文件");
  } else {
    const counts = countTypes(state.items);
    parts.push(`共 ${state.items.length} 题`);
    for (const [k, v] of counts) parts.push(`${TYPE_LABELS[k]} ${v}`);
  }
  if (state.bankNote) parts.push(state.bankNote);
  els.subtitle.textContent = parts.join(" · ");
  if (els.resetBtn) els.resetBtn.hidden = IS_CUSTOM_MODE ? state.items.length === 0 : true;
  if (els.exportAnkiBtn) els.exportAnkiBtn.hidden = state.items.length === 0;
  if (els.specDetails) els.specDetails.open = state.items.length === 0;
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
      item.type === "boolean"
        ? ""
        : "\n" + item.choices.map((o, i) => `${choiceKey(i)}. ${o}`).join("\n");
    void copyText(`${item.question}${optText}\n答案：${item.answerText}`, "整题");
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
  qid.textContent = item.id;
  meta.appendChild(qid);

  meta.appendChild(makeBadge(TYPE_LABELS[item.type], "badge-accent"));
  if (item.category) {
    meta.appendChild(makeBadge(item.category, match.hitFields.includes("类别") ? "badge-secondary" : ""));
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

function buildChoicesList(item                  , parsedQuery             )                   {
  const correctIndices = getCorrectOptionIndices(item);
  const maxLen = item.choices.reduce((m, o) => Math.max(m, o.length), 0);
  const ul = document.createElement("ul");
  ul.className = maxLen <= 18 ? "options cols-2" : "options";
  ul.setAttribute("role", "list");

  item.choices.forEach((opt, idx) => {
    const hit = correctIndices.has(idx);
    const li = document.createElement("li");
    li.className = hit ? "option correct" : "option";

    const mark = document.createElement("span");
    mark.className = "opt-mark";
    mark.setAttribute("aria-hidden", "true");
    mark.textContent = `${hit ? "✓" : "○"} ${choiceKey(idx)}.`;
    li.appendChild(mark);

    if (hit) {
      const srHit = document.createElement("span");
      srHit.className = "visually-hidden";
      srHit.textContent = "正确答案：";
      li.appendChild(srHit);
    }

    const textSpan = document.createElement("span");
    appendHighlighted(textSpan, opt, state.mode === "all" ? parsedQuery : null);
    li.appendChild(textSpan);
    ul.appendChild(li);
  });
  return ul;
}

function buildCard(
  match                 ,
  parsedQuery             ,
  index        ,
)              {
  const { item } = match;
  const card = document.createElement("article");
  card.className = index >= DEFER_AFTER_INDEX ? "card card-deferred" : "card";
  card.appendChild(buildCardMeta(match, parsedQuery));

  const stem = document.createElement("p");
  stem.className = "stem";
  appendHighlighted(stem, item.question, state.mode === "answer" ? null : parsedQuery);
  card.appendChild(stem);

  if (item.type !== "boolean") {
    card.appendChild(buildChoicesList(item, parsedQuery));
  }

  const ansLine = document.createElement("div");
  ansLine.className = "answer-line";
  const ansLabel = document.createElement("span");
  ansLabel.className = "answer-label";
  const ansKeys = item.type === "boolean" ? "" : item.answer.map(choiceKey).join("");
  ansLabel.textContent = ansKeys ? `答案 (${ansKeys})` : "答案";
  ansLine.appendChild(ansLabel);
  const ansText = document.createElement("span");
  appendHighlighted(ansText, item.answerText, state.mode === "question" ? null : parsedQuery);
  ansLine.appendChild(ansText);
  card.appendChild(ansLine);

  if (item.altAnswers && item.altAnswers.length > 0) {
    const altLine = document.createElement("div");
    altLine.className = "alt-answer-line";
    const altLabel = document.createElement("span");
    altLabel.className = "answer-label";
    altLabel.textContent = "⚠ 另见答案";
    altLine.appendChild(altLabel);
    const altText = document.createElement("span");
    altText.textContent = item.altAnswers
      .map((indices) => indices.map((i) => item.choices[i]).filter(Boolean).join(" / "))
      .join(" | ");
    altLine.appendChild(altText);
    card.appendChild(altLine);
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

function loadImportedFile(file                         )       {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".jsonl")) {
    showToast("仅支持导入 .jsonl 题库文件", true);
    return;
  }
  if (file.size > MAX_IMPORT_BYTES) {
    showToast("文件超过 10 MB 上限，无法在本地载入", true);
    return;
  }
  const reader = new FileReader();
  reader.onerror = () => showToast("读取文件失败，请重试", true);
  reader.onload = () => {
    try {
      const { items } = parseBankJsonl(String(reader.result ?? ""));
      if (items.length === 0) {
        showToast("未解析出任何题目", true);
        return;
      }
      state.bankName = file.name.replace(/\.jsonl$/i, "");
      state.bankNote = "本地导入 (.jsonl)";
      state.isBuiltin = false;
      state.items = items;
      resetFilters();
      renderHeader();
      renderTypeChips();
      runSearch();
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
if (els.resetBtn) {
  els.resetBtn.addEventListener("click", () => {
    state.bankName = DEFAULT_BANK_NAME;
    state.bankNote = DEFAULT_BANK_NOTE;
    state.isBuiltin = true;
    state.items = BUILTIN_ITEMS;
    resetFilters();
    renderHeader();
    renderTypeChips();
    runSearch();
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
        .map((alt) =>
          item.type === "boolean"
            ? escapeAnkiHtml(formatAnswerText(item.choices, alt, item.type))
            : escapeAnkiHtml(alt.map((idx) => choiceKey(idx)).join("、")),
        )
        .join(" / ");
      back += `<br><small>备选答案：${altText}</small>`;
    }
    const tags = [];
    for (const rawTag of [deckTag, formatAnkiTag(item.category), formatAnkiTag(typeLabel)]) {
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
    const blob = new Blob([tsv], { type: "text/tab-separated-values;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`已导出 ${state.items.length} 题：${filename}`);
  });
}

if (els.downloadExampleBtn && els.exampleCode) {
  const exampleCode = els.exampleCode;
  els.downloadExampleBtn.addEventListener("click", () => {
    const content = `${(exampleCode.textContent ?? "").trim()}\n`;
    const blob = new Blob([content], { type: "application/x-ndjson;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "example-bank.jsonl";
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("已下载 example-bank.jsonl");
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

renderHeader();
renderTypeChips();
runSearch();
})();
