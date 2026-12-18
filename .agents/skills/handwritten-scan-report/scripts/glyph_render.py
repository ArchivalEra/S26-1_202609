#!/usr/bin/env python3
"""
Reusable handwriting glyph compositor, rich math/text layout engine,
Scheme B profile resolver, zero-angle flat scanner filter, and fast PDF packer.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import random
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance, ImageFilter

DPI = 200
SCALE = DPI / 72.0
INK_RGBA = (22, 30, 48, 240)
DEFAULT_LAB_ROOT = os.environ.get('HANDWRITING_LAB_ROOT', '/mnt/hdd/handwriting_lab')

FULL_TO_HALF = {
    '（': '(', '）': ')', '，': ',', '：': ':', '；': ';',
    'Σ': '∑', '′': "'", '·': '.', '−': '-',
    '—': '-', '–': '-', '“': '"', '”': '"', '？': '?',
    '！': '!', '＝': '=', '＋': '+', '＜': '<', '＞': '>', '～': '~',
}
ASCENDERS = set('bdfhklt')
DESCENDERS = set('gjpqy')
X_LOWER = set('acemnorsuvwxz')
NO_LINE_START_PUNCT = set('.,、。:;!?)）%′\'"')


def pt2px(v: float) -> float:
    return v * SCALE


def sanitize_hw_text(s: str) -> str:
    return s.replace('∈ {', ' = ').replace('} Ω', ' Ω').replace('} μF', ' μF').strip()


def resolve_profile(person_id: str | None = None, lab_root: str = DEFAULT_LAB_ROOT) -> tuple[str, str, str]:
    """Resolve Scheme B canonical manifest & glyphs directory strictly via profiles/registry.json."""
    reg_path = os.path.join(lab_root, 'profiles', 'registry.json')
    if not os.path.isfile(reg_path):
        raise FileNotFoundError(f'Missing Scheme B registry: {reg_path}')
    with open(reg_path, 'r', encoding='utf-8') as f:
        reg = json.load(f)
    pid = person_id or reg.get('active_default')
    persons = reg.get('persons', {})
    if not pid or pid not in persons:
        raise ValueError(f'Unknown handwriting profile {pid!r}; registered={sorted(persons)}')
    info = persons[pid]
    if info.get('status') != 'active':
        raise RuntimeError(f'Profile {pid!r} has status={info.get("status")!r} (sampling not completed)')
    pdir = os.path.join(lab_root, 'profiles', pid)
    manifest_path = os.path.join(pdir, info.get('canonical_manifest', 'canonical/manifest.json'))
    glyphs_dir = os.path.join(pdir, info.get('canonical_glyphs', 'canonical/glyphs'))
    if not os.path.isfile(manifest_path) or not os.path.isdir(glyphs_dir):
        raise FileNotFoundError(f'Canonical glyph bank missing under {pdir}')
    return pid, manifest_path, glyphs_dir


def _iter_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _iter_strings(item)
    elif isinstance(node, dict):
        for v in node.values():
            yield from _iter_strings(v)


def extract_required_chars(payload) -> set[str]:
    """Extract unique normalized characters needed by a JSON/list/str handwriting payload."""
    needed: set[str] = set()
    for text in _iter_strings(payload):
        t = text.replace('[[OMML:', '').replace(']]', '')
        t = re.sub(r'\\(?:overline|frac|sqrt|dot|ddot|vec|hat|bar|cdot|int|sum)\b', '', t)
        t = t.replace('<=', '<').replace('>=', '>').replace('->', '→').replace('!=', '=')
        t = re.sub(r'[_^{}\\\s]', '', t)
        for c in t:
            c_norm = FULL_TO_HALF.get(c, c)
            if c_norm.strip():
                needed.add(c_norm)
    return needed


def preflight_missing_chars(payload, person_id: str | None = None, lab_root: str = DEFAULT_LAB_ROOT) -> list[str]:
    """Return sorted characters in payload that are missing from the person's canonical manifest."""
    _, manifest_path, _ = resolve_profile(person_id, lab_root=lab_root)
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)
    needed = extract_required_chars(payload)
    # Synthetic composite characters ('≤', '≥', '→', '≠') can be drawn from primitives if absent
    synthetic_ok = {'≤', '≥', '≠'}
    return sorted(c for c in needed if c not in manifest and c not in synthetic_ok)


def _ink_crop(img_path: str, ink_rgb=(22, 30, 48), stroke_gain: float = 1.0) -> Image.Image:
    im = Image.open(img_path).convert('L')
    arr = np.asarray(im, dtype=np.float32)
    bg = max(float(np.percentile(arr, 90)), 185.0)
    diff = np.clip(bg - arr, 0.0, 255.0)
    noise_floor = max(16.0, bg * 0.08)
    gamma = 0.78 / max(0.5, min(2.0, stroke_gain))
    alpha = np.power(np.clip((diff - noise_floor) / max(44.0, bg * 0.28), 0.0, 1.0), gamma) * 255.0
    ys, xs = np.where(alpha > 14)
    if len(xs) == 0 or len(ys) == 0:
        return Image.new('RGBA', (16, 16), (0, 0, 0, 0))
    x0, x1 = max(0, int(xs.min()) - 1), min(arr.shape[1], int(xs.max()) + 2)
    y0, y1 = max(0, int(ys.min()) - 1), min(arr.shape[0], int(ys.max()) + 2)
    a_crop = alpha[y0:y1, x0:x1].astype(np.uint8)
    rgba = np.zeros((a_crop.shape[0], a_crop.shape[1], 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2], rgba[..., 3] = ink_rgb[0], ink_rgb[1], ink_rgb[2], a_crop
    return Image.fromarray(rgba, 'RGBA')


class GlyphBank:
    def __init__(
        self,
        manifest_path: str,
        bank_dir: str,
        seed: int = 2026,
        ink_rgb=(22, 30, 48),
        stroke_gain: float = 1.0,
    ):
        with open(manifest_path, 'r', encoding='utf-8') as f:
            self.manifest = json.load(f)
        self.bank_dir = bank_dir
        self.rng = random.Random(seed)
        self.ink_rgb = ink_rgb
        self.stroke_gain = stroke_gain
        self.cache: dict[str, Image.Image] = {}
        self._last_idx: dict[str, int] = {}

    @classmethod
    def from_person(
        cls,
        person_id: str | None = None,
        lab_root: str = DEFAULT_LAB_ROOT,
        seed: int = 2026,
        ink_rgb=(22, 30, 48),
        stroke_gain: float = 1.0,
    ) -> 'GlyphBank':
        _, manifest_path, glyphs_dir = resolve_profile(person_id, lab_root=lab_root)
        return cls(manifest_path, glyphs_dir, seed=seed, ink_rgb=ink_rgb, stroke_gain=stroke_gain)

    def has(self, ch: str) -> bool:
        return bool(self.manifest.get(FULL_TO_HALF.get(ch, ch)))

    def get_rgba(self, ch: str, idx: int = 0):
        c = FULL_TO_HALF.get(ch, ch)
        files = self.manifest.get(c)
        if not files:
            return None
        fn = files[idx % len(files)]
        if fn not in self.cache:
            self.cache[fn] = _ink_crop(os.path.join(self.bank_dir, fn), ink_rgb=self.ink_rgb, stroke_gain=self.stroke_gain)
        return self.cache[fn]

    def _pick_variant_idx(self, c: str, files: list[str], jitter: bool) -> int:
        if not jitter or len(files) <= 1:
            return 0
        prev = self._last_idx.get(c, -1)
        choices = [i for i in range(len(files)) if i != prev]
        picked = self.rng.choice(choices) if choices else 0
        self._last_idx[c] = picked
        return picked

    def metrics(self, ch: str, em_px: float):
        c = FULL_TO_HALF.get(ch, ch)
        if c in '.。、': return em_px * 0.23, em_px * 0.64, 0.32
        if c == ',': return em_px * 0.32, em_px * 0.60, 0.34
        if c in "'°\"": return em_px * 0.36, em_px * 0.03, 0.34
        if c == ':': return em_px * 0.54, em_px * 0.22, 0.34
        if c == ';': return em_px * 0.60, em_px * 0.22, 0.36
        if c == '-': return em_px * 0.16, em_px * 0.43, 0.50
        if c == '~': return em_px * 0.32, em_px * 0.32, 0.52
        if c == '≈': return em_px * 0.44, em_px * 0.26, 0.60
        if c == '=': return em_px * 0.40, em_px * 0.28, 0.58
        if c in '+*<>×': return em_px * 0.56, em_px * 0.21, 0.56
        if c in '()/|[]': return em_px * 0.88, em_px * 0.04, 0.40
        if c == '%': return em_px * 0.86, em_px * 0.06, 0.80
        if c in '→∈∞': return em_px * 0.58, em_px * 0.20, 0.70
        if c in '∑∫Ω①②③④⑤⑥': return em_px * 0.88, em_px * 0.06, 0.86
        if c in 'μφπαβγθλωΔ': return em_px * 0.74, em_px * 0.18, 0.58
        if c.isdigit(): return em_px * 0.82, em_px * 0.08, 0.55
        if c in ASCENDERS: return em_px * 0.82, em_px * 0.06, 0.50
        if c in DESCENDERS: return em_px * 0.80, em_px * 0.24, 0.50
        if c in X_LOWER: return em_px * 0.60, em_px * 0.24, 0.48
        if 'A' <= c <= 'Z': return em_px * 0.84, em_px * 0.06, 0.60
        if c == '一': return em_px * 0.22, em_px * 0.36, 0.90
        if c == '二': return em_px * 0.56, em_px * 0.20, 0.90
        return em_px * 0.92, em_px * 0.03, 0.92

    def char_layout(self, ch: str, em_px: float, jitter: bool = True, adv_compress: float = 1.0):
        if ch == ' ':
            return None, em_px * 0.32 * adv_compress, 0.0, 0.0
        c = FULL_TO_HALF.get(ch, ch)
        th, dy, adv_k = self.metrics(c, em_px)
        files = self.manifest.get(c, [])
        glyph = self.get_rgba(c, self._pick_variant_idx(c, files, jitter)) if files else None
        if glyph is None:
            return None, em_px * adv_k * adv_compress, dy, 0.0
        scale_jit = self.rng.uniform(0.96, 1.04) if jitter else 1.0
        th_j = max(4.0, th * scale_jit)
        tw = max(3, int(round(th_j * (glyph.width / max(1.0, glyph.height)))))
        is_cjk = '\u4e00' <= c <= '\u9fff'
        max_w = em_px * (1.05 if is_cjk else (0.45 if c == '-' else 0.92))
        if tw > max_w:
            th_j *= max_w / tw
            tw = int(round(max_w))
        if is_cjk and c not in '一二三':
            min_w = em_px * 0.74
            if tw < min_w:
                tw = int(round(min_w))
        th_i = max(3, int(round(th_j)))
        adv = max(tw + em_px * 0.07, em_px * adv_k) * adv_compress
        if jitter:
            adv *= self.rng.uniform(0.97, 1.03)
        return (glyph, tw, th_i, c), adv, dy, (self.rng.uniform(-0.04, 0.04) * em_px if jitter else 0.0)

    def draw_char(self, canvas, ch: str, x: float, y_top: float, em_px: float,
                  jitter: bool = True, adv_compress: float = 1.0, dry_run: bool = False) -> float:
        spec, adv, dy, jy = self.char_layout(ch, em_px, jitter=jitter, adv_compress=adv_compress)
        if spec is not None and '\u4e00' <= ch <= '\u9fff':
            # Center narrow Hanzi glyphs horizontally inside a compact advance box
            glyph, tw, th_i, _ = spec
            adv = min(adv, max(tw + em_px * 0.24, em_px * 0.72 * adv_compress))
            x_draw = x + max(0.0, (adv - tw - em_px * 0.06) * 0.5)
        else:
            x_draw = x
        if dry_run or ch == ' ':
            return adv
        if spec is None:
            ImageDraw.Draw(canvas).text((int(x), int(y_top + dy)), FULL_TO_HALF.get(ch, ch), fill=(180, 30, 30, 255))
            return adv
        glyph, tw, th_i, _ = spec
        down_ratio = max(glyph.width / max(1, tw), glyph.height / max(1, th_i))
        g_src = glyph
        if down_ratio >= 3.0:
            # Prevent 2-3px strokes in high-res canonical glyphs from breaking under >=3x downsampling
            r, g, b, a = glyph.split()
            a = a.filter(ImageFilter.MaxFilter(3))
            g_src = Image.merge('RGBA', (r, g, b, a))
        g_rs = g_src.resize((tw, th_i), Image.Resampling.BICUBIC)
        if jitter:
            g_rs = _apply_hand_variant(g_rs, self.rng, is_cjk=('\u4e00' <= ch <= '\u9fff'))
            g_rs = g_rs.rotate(self.rng.uniform(-2.6, 2.6), expand=True, resample=Image.Resampling.BICUBIC)
        canvas.alpha_composite(g_rs, (max(0, int(round(x_draw))), max(0, int(round(y_top + dy + jy)))))
        return adv


def _apply_hand_variant(img: Image.Image, rng: random.Random, is_cjk: bool = False) -> Image.Image:
    """Generate a natural per-occurrence handwritten variant (aspect, shear, smooth 3x3 warp, ink weight)."""
    w, h = img.size
    if w < 6 or h < 6:
        return img
    # 1. Subtle independent aspect ratio jitter
    sx = rng.uniform(0.93, 1.07)
    sy = rng.uniform(0.94, 1.06)
    nw = max(4, int(round(w * sx)))
    nh = max(4, int(round(h * sy)))
    if (nw, nh) != (w, h):
        img = img.resize((nw, nh), Image.Resampling.BICUBIC)
        w, h = nw, nh

    # 2. Pad slightly so shear + smooth warp never clip edge pixels
    pad = 3
    arr = np.zeros((h + 2 * pad, w + 2 * pad, 4), dtype=np.float32)
    arr[pad:pad + h, pad:pad + w] = np.asarray(img, dtype=np.float32)
    H, W = arr.shape[:2]

    # 3. Smooth 3x3 control-grid displacement + mild horizontal shear
    amp = min(w, h) * (0.055 if is_cjk else 0.04)
    dx_grid = np.array([[rng.uniform(-amp, amp) for _ in range(3)] for _ in range(3)], dtype=np.float32)
    dy_grid = np.array([[rng.uniform(-amp, amp) for _ in range(3)] for _ in range(3)], dtype=np.float32)
    shear = rng.uniform(-0.065, 0.065)

    # Upsample 3x3 displacement smoothly to (H, W) via PIL BICUBIC
    dx_map = np.asarray(Image.fromarray(dx_grid, mode='F').resize((W, H), Image.Resampling.BICUBIC), dtype=np.float32)
    dy_map = np.asarray(Image.fromarray(dy_grid, mode='F').resize((W, H), Image.Resampling.BICUBIC), dtype=np.float32)

    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    yc = (ys - H * 0.5)
    src_x = np.clip(xs + dx_map + shear * yc, 0.0, W - 1.001)
    src_y = np.clip(ys + dy_map, 0.0, H - 1.001)

    x0 = np.floor(src_x).astype(np.int32)
    y0 = np.floor(src_y).astype(np.int32)
    fx = (src_x - x0)[..., None]
    fy = (src_y - y0)[..., None]
    out = (
        arr[y0, x0] * (1.0 - fx) * (1.0 - fy)
        + arr[y0, x0 + 1] * fx * (1.0 - fy)
        + arr[y0 + 1, x0] * (1.0 - fx) * fy
        + arr[y0 + 1, x0 + 1] * fx * fy
    )

    # 4. Subtle ink weight jitter
    ink_gain = rng.uniform(0.92, 1.08)
    out[..., 3] = np.clip(out[..., 3] * ink_gain, 0.0, 255.0)
    return Image.fromarray(np.clip(out, 0.0, 255.0).astype(np.uint8), 'RGBA')


def _read_braced(s: str, start: int):
    depth = 0
    for idx in range(start, len(s)):
        if s[idx] == '{':
            depth += 1
        elif s[idx] == '}':
            depth -= 1
            if depth == 0:
                return s[start + 1:idx], idx + 1
    return s[start + 1:], len(s)


def tokenize_rich_text(text: str):
    text = text.replace('[[OMML:', '').replace(']]', '')
    tokens, i, n = [], 0, len(text)
    while i < n:
        if text.startswith('\\overline{', i):
            inner, j = _read_braced(text, i + 9)
            tokens.append(('over', tokenize_rich_text(inner)))
            i = j; continue
        if text.startswith('\\cdot', i):
            tokens.append(('cdot',)); i += 5; continue
        if text.startswith('\\frac{', i):
            num, j = _read_braced(text, i + 5)
            if j < n and text[j] == '{':
                den, k = _read_braced(text, j)
                tokens.append(('frac', tokenize_rich_text(num), tokenize_rich_text(den)))
                i = k; continue
        if text.startswith('\\sqrt{', i):
            inner, j = _read_braced(text, i + 5)
            tokens.append(('sqrt', tokenize_rich_text(inner))); i = j; continue
        if text.startswith('\\dot{', i):
            inner, j = _read_braced(text, i + 4)
            tokens.append(('dot', inner)); i = j; continue
        if i + 1 < n and text[i] in ('_', '^') and text[i + 1] == '{':
            kind = 'sub' if text[i] == '_' else 'sup'
            sub, j = _read_braced(text, i + 1)
            tokens.append((kind, sub)); i = j; continue
        if text.startswith('<=', i) or text[i] == '≤':
            tokens.append(('leq',)); i += (2 if text.startswith('<=', i) else 1); continue
        if text.startswith('>=', i) or text[i] == '≥':
            tokens.append(('geq',)); i += (2 if text.startswith('>=', i) else 1); continue
        if text.startswith('!=', i) or text[i] == '≠':
            tokens.append(('neq',)); i += (2 if text.startswith('!=', i) else 1); continue
        if text.startswith('->', i):
            tokens.append(('ch', '→')); i += 2; continue
        if text[i] == '·':
            tokens.append(('cdot',)); i += 1; continue
        tokens.append(('ch', text[i])); i += 1
    return tokens


def _has_over(tokens) -> bool:
    return any(tk[0] == 'over' for tk in tokens)


def group_no_wrap_units(tokens):
    """Group ASCII atoms, \\overline/\\cdot/ineq, sub/sup & closing punctuation; keep CJK individually wrappable."""
    units, i, n = [], 0, len(tokens)

    def _is_ascii_atom(ch: str) -> bool:
        return ch.isascii() and (ch.isalnum() or ch in '.+-*/%<>=~')

    while i < n:
        tok = tokens[i]
        if tok[0] == 'ch' and _is_ascii_atom(tok[1]):
            grp = [tok]; i += 1
            while i < n and ((tokens[i][0] == 'ch' and _is_ascii_atom(tokens[i][1])) or tokens[i][0] in ('sub', 'sup')):
                grp.append(tokens[i]); i += 1
            while i < n and tokens[i][0] == 'ch' and FULL_TO_HALF.get(tokens[i][1], tokens[i][1]) in NO_LINE_START_PUNCT:
                grp.append(tokens[i]); i += 1
            units.append(grp)
        elif tok[0] in ('over', 'cdot', 'leq', 'geq', 'neq'):
            grp = [tok]; i += 1
            while i < n and tokens[i][0] in ('sub', 'sup'):
                grp.append(tokens[i]); i += 1
            while i < n and tokens[i][0] == 'ch' and FULL_TO_HALF.get(tokens[i][1], tokens[i][1]) in NO_LINE_START_PUNCT:
                grp.append(tokens[i]); i += 1
            units.append(grp)
        elif tok[0] in ('sub', 'sup') or (tok[0] == 'ch' and FULL_TO_HALF.get(tok[1], tok[1]) in NO_LINE_START_PUNCT):
            (units[-1].append(tok) if units else units.append([tok])); i += 1
        else:
            grp = [tok]; i += 1
            while i < n and tokens[i][0] == 'ch' and FULL_TO_HALF.get(tokens[i][1], tokens[i][1]) in NO_LINE_START_PUNCT:
                grp.append(tokens[i]); i += 1
            units.append(grp)
    return units


def render_or_measure_tokens(bank: GlyphBank, canvas, tokens, x0: float, y0: float, em_px: float,
                             max_x: float = None, line_h: float = None, ink_rgba=INK_RGBA,
                             adv_compress: float = 1.0, jitter: bool = True, dry_run: bool = False,
                             label: str = ""):
    line_h = line_h or (em_px * 1.48)
    x, y = x0, y0
    d = ImageDraw.Draw(canvas) if (not dry_run and canvas is not None) else None
    units = group_no_wrap_units(tokens) if max_x is not None else [[t] for t in tokens]
    line_char_counts = [0]

    for unit in units:
        if max_x is not None and x > x0 + em_px * 0.4:
            uw, _ = render_or_measure_tokens(bank, None, unit, 0.0, 0.0, em_px, max_x=None, line_h=line_h,
                                             ink_rgba=ink_rgba, adv_compress=adv_compress, jitter=False, dry_run=True)
            if x + uw > max_x:
                if len(unit) == 1 and unit[0] == ('ch', ' '):
                    continue
                x = x0; y += line_h
                line_char_counts.append(0)
        line_char_counts[-1] += sum(
            len(t[1]) if t[0] == 'ch' and t[1].strip() else (1 if t[0] in ('over', 'sub', 'sup', 'cdot', 'frac', 'sqrt') else 0)
            for t in unit
        )
        for tok in unit:
            kind = tok[0]
            if kind == 'ch':
                wave = math.sin(x / (em_px * 8.0)) * (em_px * 0.035) if (jitter and not dry_run) else 0.0
                x += bank.draw_char(canvas, tok[1], x, y + wave, em_px, jitter=jitter, adv_compress=adv_compress, dry_run=dry_run)
            elif kind == 'cdot':
                adv_d = em_px * 0.36 * adv_compress
                if not dry_run and d is not None:
                    r = max(1.6, em_px * 0.078)
                    cx_d = x + adv_d * 0.5
                    cy_d = y + em_px * 0.52 + (bank.rng.uniform(-0.8, 0.8) if jitter else 0.0)
                    d.ellipse([cx_d - r, cy_d - r, cx_d + r, cy_d + r], fill=ink_rgba)
                x += adv_d
            elif kind in ('leq', 'geq'):
                sym = '<' if kind == 'leq' else '>'
                adv_q = bank.draw_char(canvas, sym, x, y - em_px * 0.06, em_px * 0.92,
                                       jitter=jitter, adv_compress=adv_compress, dry_run=dry_run)
                if not dry_run and d is not None:
                    by = y + em_px * 0.88
                    d.line([(x + em_px * 0.08, by), (x + adv_q - em_px * 0.08, by)],
                           fill=ink_rgba, width=max(2, int(round(em_px * 0.068))))
                x += adv_q
            elif kind == 'neq':
                adv_q = bank.draw_char(canvas, '=', x, y, em_px, jitter=jitter, adv_compress=adv_compress, dry_run=dry_run)
                if not dry_run and d is not None:
                    d.line([(x + adv_q * 0.22, y + em_px * 0.82), (x + adv_q * 0.78, y + em_px * 0.14)],
                           fill=ink_rgba, width=max(2, int(round(em_px * 0.065))))
                x += adv_q
            elif kind == 'over':
                x_start = x
                nested = _has_over(tok[1])
                x_end, _ = render_or_measure_tokens(bank, canvas, tok[1], x_start, y, em_px, max_x=None, line_h=line_h,
                                                    ink_rgba=ink_rgba, adv_compress=adv_compress, jitter=jitter, dry_run=dry_run)
                if not dry_run and d is not None:
                    bar_y = y - em_px * (0.20 if nested else 0.03)
                    d.line([(x_start + 1, bar_y), (x_end - 2, bar_y + (0.6 if jitter else 0.0))],
                           fill=ink_rgba, width=max(2, int(round(em_px * 0.065))))
                x = x_end
            elif kind in ('sub', 'sup'):
                sub_em = em_px * (0.66 if kind == 'sub' else 0.64)
                dy = em_px * (0.42 if kind == 'sub' else -0.16)
                x, _ = render_or_measure_tokens(bank, canvas, tokenize_rich_text(tok[1]), x + em_px * 0.03, y + dy,
                                                sub_em, max_x=None, line_h=line_h, ink_rgba=ink_rgba,
                                                adv_compress=adv_compress, jitter=jitter, dry_run=dry_run)
                x += em_px * 0.05
            elif kind == 'dot':
                adv = bank.draw_char(canvas, tok[1][0], x, y, em_px, jitter=jitter, adv_compress=adv_compress, dry_run=dry_run)
                if not dry_run and d is not None:
                    r = max(1.6, em_px * 0.065)
                    d.ellipse([x + adv * 0.45 - r, y - em_px * 0.06 - r, x + adv * 0.45 + r, y - em_px * 0.06 + r], fill=ink_rgba)
                x += adv
            elif kind == 'frac':
                f_em = em_px * 0.72
                nw, _ = render_or_measure_tokens(bank, None, tok[1], 0.0, 0.0, f_em, adv_compress=adv_compress, jitter=False, dry_run=True)
                dw, _ = render_or_measure_tokens(bank, None, tok[2], 0.0, 0.0, f_em, adv_compress=adv_compress, jitter=False, dry_run=True)
                bw = max(nw, dw) + em_px * 0.34
                if not dry_run:
                    render_or_measure_tokens(bank, canvas, tok[1], x + (bw - nw) / 2.0, y - em_px * 0.44, f_em, ink_rgba=ink_rgba, adv_compress=adv_compress, jitter=jitter)
                    bar_y = y + em_px * 0.48
                    d.line([(x + 2, bar_y), (x + bw - 2, bar_y)], fill=ink_rgba, width=max(2, int(round(em_px * 0.055))))
                    render_or_measure_tokens(bank, canvas, tok[2], x + (bw - dw) / 2.0, y + em_px * 0.56, f_em, ink_rgba=ink_rgba, adv_compress=adv_compress, jitter=jitter)
                x += bw + em_px * 0.16
            elif kind == 'sqrt':
                s_em = em_px * 0.84
                iw, _ = render_or_measure_tokens(bank, None, tok[1], 0.0, 0.0, s_em, adv_compress=adv_compress, jitter=False, dry_run=True)
                rx0, rx1, rx2 = x + em_px * 0.06, x + em_px * 0.22, x + em_px * 0.44
                bar_end = rx2 + iw + em_px * 0.20
                if not dry_run:
                    d.line([(rx0, y + em_px * 0.54), (rx1, y + em_px * 0.92), (rx2, y - em_px * 0.08), (bar_end, y - em_px * 0.08 + 1)],
                           fill=ink_rgba, width=max(2, int(round(em_px * 0.055))))
                    render_or_measure_tokens(bank, canvas, tok[1], rx2 + em_px * 0.08, y + em_px * 0.06, s_em, ink_rgba=ink_rgba, adv_compress=adv_compress, jitter=jitter)
                x = bar_end + em_px * 0.10
    if max_x is not None and not dry_run and label and len(line_char_counts) > 1 and 0 < line_char_counts[-1] <= 6:
        print(f'  [WIDOW WARN] {label} last line={line_char_counts[-1]} units (counts={line_char_counts})')
    return x, y + line_h


def measure_tokens(bank: GlyphBank, tokens, em_px: float, adv_compress: float = 1.0, max_x: float = None, line_h: float = None) -> float:
    w, _ = render_or_measure_tokens(bank, None, tokens, 0.0, 0.0, em_px, max_x=max_x, line_h=line_h, adv_compress=adv_compress, jitter=False, dry_run=True)
    return w


def measure_tokens_box(bank: GlyphBank, tokens, em_px: float, adv_compress: float = 1.0, max_x: float = None, line_h: float = None) -> tuple[float, float]:
    return render_or_measure_tokens(bank, None, tokens, 0.0, 0.0, em_px, max_x=max_x, line_h=line_h, adv_compress=adv_compress, jitter=False, dry_run=True)


def draw_tokens(bank: GlyphBank, canvas, tokens, x0: float, y0: float, em_px: float,
                max_x: float = None, line_h: float = None, ink_rgba=INK_RGBA, adv_compress: float = 1.0, label: str = ""):
    return render_or_measure_tokens(bank, canvas, tokens, x0, y0, em_px, max_x=max_x, line_h=line_h,
                                    ink_rgba=ink_rgba, adv_compress=adv_compress, jitter=True, dry_run=False, label=label)


def draw_centered_cell(bank: GlyphBank, layer, text: str, x0_pt: float, x1_pt: float, y0_pt: float, y1_pt: float, em_pt: float):
    cell_w_px = pt2px(x1_pt - x0_pt)
    avail_w = max(12.0, cell_w_px - 8.0)
    adv_compress = 0.88 if cell_w_px < 105.0 else 0.95
    em_px = pt2px(em_pt)
    toks = tokenize_rich_text(text)
    tw = measure_tokens(bank, toks, em_px, adv_compress=adv_compress)
    if tw > avail_w and tw > 0:
        em_px *= max(0.54, (avail_w / tw) * 0.94)
        tw = measure_tokens(bank, toks, em_px, adv_compress=adv_compress)
    cx = pt2px((x0_pt + x1_pt) / 2.0)
    cy = pt2px((y0_pt + y1_pt) / 2.0) - em_px * 0.48
    draw_tokens(bank, layer, toks, cx - tw / 2.0, cy, em_px, adv_compress=adv_compress)


def draw_block_paras(bank: GlyphBank, layer, paras: list, x_pt: float, y_pt: float, max_x_pt: float,
                     em_pt: float, line_gap: float = 1.44, adv_compress: float = 1.0, label: str = "",
                     dry_run: bool = False) -> float:
    em_px, x_px, max_x_px, y_px = pt2px(em_pt), pt2px(x_pt), pt2px(max_x_pt), pt2px(y_pt)
    lh_px = em_px * line_gap
    flat = []
    for item in paras:
        flat.extend(item if isinstance(item, list) else [item])
    for pi, p in enumerate(flat):
        p = sanitize_hw_text(p)
        if not p:
            continue
        x_draw = x_px + (0.0 if dry_run else bank.rng.uniform(-1.5, 2.0))
        _, y_px = render_or_measure_tokens(
            bank, layer, tokenize_rich_text(p), x_draw, y_px, em_px,
            max_x=max_x_px, line_h=lh_px, adv_compress=adv_compress,
            jitter=not dry_run, dry_run=dry_run, label=f'{label}#p{pi}' if label else '',
        )
        y_px += em_px * 0.14
    return y_px / SCALE


def find_text_y(page_geom: dict, substr: str, fallback: float) -> tuple[float, float]:
    """Dynamically anchor Y range to printed text bbox inside base_geom.json."""
    for t in page_geom.get('texts', []):
        if substr in t.get('text', ''):
            return float(t['bbox'][1]), float(t['bbox'][3])
    return fallback, fallback + 14.0


def paste_plot_trimmed(layer, plot_path: str, x_left_pt: float, y_top_pt: float, max_w_pt: float, max_h_pt: float,
                       ink_rgb=INK_RGBA[:3]) -> float:
    """Trim pure-white margins around a hand-drawn plot, convert bg to alpha, and composite cleanly."""
    im = Image.open(plot_path).convert('RGB')
    arr = np.asarray(im, dtype=np.float32)
    mask = arr.min(axis=2) < 245
    ys, xs = np.where(mask)
    if len(ys) > 0 and len(xs) > 0:
        pad = 6
        x0, x1 = max(0, int(xs.min()) - pad), min(im.width, int(xs.max()) + pad + 1)
        y0, y1 = max(0, int(ys.min()) - pad), min(im.height, int(ys.max()) + pad + 1)
        im = im.crop((x0, y0, x1, y1))
        arr = np.asarray(im, dtype=np.float32)
    lum = arr.mean(axis=2)
    alpha = np.clip((248.0 - lum) / 138.0, 0.0, 1.0) * 255.0
    rgb_ink = np.empty(arr.shape, dtype=np.uint8)
    rgb_ink[..., 0], rgb_ink[..., 1], rgb_ink[..., 2] = ink_rgb[0], ink_rgb[1], ink_rgb[2]
    rgba = Image.fromarray(np.dstack([rgb_ink, alpha.astype(np.uint8)]), 'RGBA')
    mw, mh = int(pt2px(max_w_pt)), int(pt2px(max_h_pt))
    rgba.thumbnail((mw, mh), Image.Resampling.LANCZOS)
    px = int(pt2px(x_left_pt) + (mw - rgba.width) / 2.0)
    py = int(pt2px(y_top_pt) + max(0.0, (mh - rgba.height) * 0.45))
    layer.alpha_composite(rgba, (px, py))
    return (py + rgba.height) / SCALE


def multiply_ink_onto_base(base_rgb: Image.Image, ink_rgba: Image.Image) -> Image.Image:
    base_arr = np.asarray(base_rgb.convert('RGB'), dtype=np.float32) / 255.0
    ink_arr = np.asarray(ink_rgba, dtype=np.float32) / 255.0
    out = base_arr * (1.0 - ink_arr[..., 3:4] * (1.0 - ink_arr[..., :3]))
    return Image.fromarray(np.clip(out * 255.0, 0, 255).astype(np.uint8), 'RGB')


def apply_flat_scanner_pass(base_rgb: Image.Image, ink_rgba: Image.Image, seed: int, tilt_deg: float = 0.0) -> Image.Image:
    """Flatbed scanner pass: zero-angle (0.0 deg default), soft ink blend, fine scanner grain, warm paper tint."""
    ink_soft = ink_rgba.filter(ImageFilter.GaussianBlur(radius=0.18))
    comp = multiply_ink_onto_base(base_rgb, ink_soft)
    arr = np.asarray(comp, dtype=np.float32)
    rs = np.random.default_rng(seed)
    noise = rs.normal(0.0, 1.15, size=(arr.shape[0], arr.shape[1], 1)).astype(np.float32)
    arr = arr * np.array([[[250.5 / 255.0, 250.0 / 255.0, 247.5 / 255.0]]], dtype=np.float32) + noise
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), 'RGB')
    if abs(tilt_deg) > 1e-3:
        out = out.rotate(tilt_deg, resample=Image.Resampling.BICUBIC, fillcolor=(247, 245, 240))
    return out


def apply_scanner_pass(page_rgb: Image.Image, rng: random.Random, flat: bool = True) -> Image.Image:
    """Backward-compatible wrapper: uses fast 1D outer-product lighting + optional flat 0.0 deg pass."""
    w, h = page_rgb.size
    arr = np.asarray(page_rgb, dtype=np.float32)
    nx = (np.arange(w, dtype=np.float32) / w) - 0.5
    ny = (np.arange(h, dtype=np.float32) / h) - 0.5
    gx = -0.025 * (nx * nx) - 0.012 * nx * rng.uniform(-1, 1)
    gy = 1.0 - 0.025 * (ny * ny) - 0.012 * ny * rng.uniform(-1, 1)
    grad = gy[:, None] + gx[None, :]
    paper_tint = np.array([251.0 / 255.0, 249.5 / 255.0, 244.0 / 255.0], dtype=np.float32)
    noise = np.random.default_rng(rng.randrange(1 << 30)).normal(0.0, 1.3 if flat else 2.2, size=(h, w, 1)).astype(np.float32)
    arr = np.clip(arr * grad[..., None] * paper_tint[None, None, :] + noise, 0, 255)
    im = ImageEnhance.Contrast(Image.fromarray(arr.astype(np.uint8), 'RGB').filter(ImageFilter.GaussianBlur(radius=0.22 if flat else 0.32))).enhance(1.03)
    if flat:
        return im
    return im.rotate(rng.choice([-1, 1]) * rng.uniform(0.30, 0.78), resample=Image.Resampling.BICUBIC, fillcolor=(247, 245, 240))


def batch_composite_scan_pages(pages: list[tuple[Image.Image, Image.Image, int, str]], quality: int = 88, workers: int = 4) -> list[str]:
    """Composite & save multiple (base_rgb, ink_rgba, seed, out_jpg) pages concurrently."""
    def _one(item):
        b, ink, seed, out_jpg = item
        os.makedirs(os.path.dirname(out_jpg), exist_ok=True)
        apply_flat_scanner_pass(b, ink, seed=seed).save(out_jpg, quality=quality)
        return out_jpg

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pages) or 1))) as ex:
        return list(ex.map(_one, pages))


def pack_scanned_pdfs(scan_dirs_and_pdfs: list[tuple[str, str]]):
    """Requires PYMUPDF_PYTHON (`pymupdf`). Packs sorted scan_*.jpg pages into compressed A4 PDFs."""
    import pymupdf
    a4 = pymupdf.paper_rect('a4')
    for src_dir, out_pdf in scan_dirs_and_pdfs:
        os.makedirs(os.path.dirname(out_pdf), exist_ok=True)
        imgs = sorted([f for f in os.listdir(src_dir) if f.endswith(('.jpg', '.png'))], key=lambda x: int(x.split('_')[1].split('.')[0]))
        doc = pymupdf.open()
        for fn in imgs:
            page = doc.new_page(width=a4.width, height=a4.height)
            page.insert_image(a4, filename=os.path.join(src_dir, fn), keep_proportion=True)
        doc.save(out_pdf, garbage=4, deflate=True)
        doc.close()


if __name__ == '__main__':
    pid, mpath, gdir = resolve_profile()
    print(f'glyph_render self-check: active={pid}, manifest={mpath}, glyphs={gdir}')
