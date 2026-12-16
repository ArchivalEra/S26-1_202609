#!/usr/bin/env python3
"""
Handwritten A4 Homework Renderer (Scheme B single-canonical-source -> lined/grid/blank A4 scan PDF).

Input JSON schema:
{
  "paper": "lined",          // "lined" | "grid" | "blank"
  "person": null,            // optional Scheme B person_id (defaults to registry active_default)
  "header": {
    "course": "工程数学",
    "title": "第二次作业：傅里叶变换",
    "name": "姚沈钊",
    "student_id": "2026b22029",
    "date": "2026-12-16"
  },
  "em_pt": 11.2,
  "line_gap": 1.65,
  "items": [
    {
      "q": "1. 求函数 f(t) = e^{-a|t|} (a>0) 的傅里叶变换。",
      "paras": [
        "解：由定义 F(ω) = ∫_{-∞}^{+∞} e^{-a|t|} e^{-jωt} dt",
        "整理得 F(ω) = \\frac{2a}{a^{2} + ω^{2}}。"
      ],
      "plot": "/tmp/optional_hand_plot.png",
      "plot_h_pt": 135
    }
  ]
}
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

A4_W_PT, A4_H_PT = 595.28, 841.89
DPI = 200
SCALE = DPI / 72.0
A4_W_PX, A4_H_PX = int(round(A4_W_PT * SCALE)), int(round(A4_H_PT * SCALE))


def _pt2px(v: float) -> float:
    return v * SCALE


def make_paper_page(paper: str, line_step_pt: float = 22.0, top_y_pt: float = 96.0, bottom_y_pt: float = 785.0):
    """Create a 200 DPI A4 lined, notebook, grid, or blank white paper background."""
    from PIL import Image, ImageDraw, ImageFont
    bg_rgb = (246, 241, 232) if paper == 'notebook' else (255, 255, 255)
    bg = Image.new('RGB', (A4_W_PX, A4_H_PX), bg_rgb)
    if paper == 'blank':
        return bg
    d = ImageDraw.Draw(bg)
    left_px, right_px = int(_pt2px(52.0)), int(_pt2px(A4_W_PT - 48.0))
    if paper == 'notebook':
        # Warm cream notebook paper matching user's real notebook: no vertical margin line, soft taupe rules + Date line
        hdr_y = int(_pt2px(88.0))
        d.line([(left_px, hdr_y), (right_px, hdr_y)], fill=(204, 195, 185), width=2)
        d.line([(int(_pt2px(412.0)), int(_pt2px(74.0))), (right_px, int(_pt2px(74.0)))], fill=(208, 199, 189), width=1)
        try:
            fnt = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', int(_pt2px(9.0)))
            d.text((int(_pt2px(382.0)), int(_pt2px(63.0))), 'Date:', fill=(170, 162, 152), font=fnt)
        except Exception:
            pass
        nb_step = max(26.0, line_step_pt)
        y = 114.0
        while y <= bottom_y_pt:
            yp = int(_pt2px(y))
            d.line([(left_px, yp), (right_px, yp)], fill=(214, 205, 195), width=2)
            y += nb_step
        return bg
    if paper == 'lined':
        top_px = int(_pt2px(top_y_pt - 14.0))
        d.line([(left_px, top_px), (right_px, top_px)], fill=(195, 165, 165), width=2)
        d.line([(int(_pt2px(56.0)), top_px), (int(_pt2px(56.0)), int(_pt2px(bottom_y_pt)))], fill=(212, 188, 188), width=1)
        y = top_y_pt + line_step_pt
        while y <= bottom_y_pt:
            yp = int(_pt2px(y))
            d.line([(left_px, yp), (right_px, yp)], fill=(205, 215, 228), width=1)
            y += line_step_pt
    elif paper == 'grid':
        step = line_step_pt
        x0, x1 = 54.0, A4_W_PT - 50.0
        y0, y1 = top_y_pt - 8.0, bottom_y_pt
        x = x0
        while x <= x1 + 0.5:
            xp = int(_pt2px(x))
            d.line([(xp, int(_pt2px(y0))), (xp, int(_pt2px(y1)))], fill=(222, 228, 236), width=1)
            x += step
        y = y0
        while y <= y1 + 0.5:
            yp = int(_pt2px(y))
            d.line([(int(_pt2px(x0)), yp), (int(_pt2px(x1)), yp)], fill=(222, 228, 236), width=1)
            y += step
    return bg


def _draw_header(gr, bank, ink, hdr: dict, page_no: int) -> float:
    parts = [hdr.get('course', ''), hdr.get('title', '')]
    left_txt = '  '.join(p for p in parts if p)
    date_txt = hdr.get('date', '')
    right_parts = [hdr.get('name', ''), hdr.get('student_id', '')]
    right_txt = '  '.join(p for p in right_parts if p)
    if page_no == 1 and (left_txt or right_txt or date_txt):
        if left_txt:
            gr.draw_block_paras(bank, ink, [left_txt], 58.0, 52.0, 360.0, 11.5, line_gap=1.35)
        if right_txt:
            gr.draw_block_paras(bank, ink, [f"{right_txt}  {date_txt}".strip()], 360.0, 52.0, A4_W_PT - 50.0, 10.5, line_gap=1.35)
        elif date_txt:
            gr.draw_block_paras(bank, ink, [date_txt], 416.0, 56.0, A4_W_PT - 50.0, 10.2, line_gap=1.35)
        return 100.0
    # Continuation page subtle page number
    p_lbl = f'第 {page_no} 页' if (bank.has('第') and bank.has('页')) else f'- {page_no} -'
    gr.draw_block_paras(bank, ink, [p_lbl], A4_W_PT - 110.0, 46.0, A4_W_PT - 48.0, 9.8, line_gap=1.3)
    return 100.0


def render_homework_spec(spec: dict, out_pdf: str, scan_dir: str, seed: int = 2026,
                         emit_rewrite: str | None = None, stroke_gain: float = 1.0):
    from PIL import Image
    import glyph_render as gr
    from ppocr_extract import generate_rewrite_grid

    missing = gr.preflight_missing_chars(spec, person_id=spec.get('person'))
    if missing:
        msg = f'MISSING GLYPHS ({len(missing)}): {"".join(missing)}'
        if emit_rewrite:
            generate_rewrite_grid(missing, emit_rewrite)
            msg += f' -> sparse rewrite grid written to {emit_rewrite}'
        raise RuntimeError(msg)

    bank = gr.GlyphBank.from_person(spec.get('person'), seed=seed, stroke_gain=stroke_gain)
    paper = spec.get('paper', 'lined')
    em_pt = float(spec.get('em_pt', 11.0))
    line_gap = float(spec.get('line_gap', 1.75))
    line_step_pt = em_pt * line_gap
    hdr = spec.get('header', {})
    x_left, x_right, y_bottom = 64.0, A4_W_PT - 58.0, 780.0

    pages_spec = []
    page_no = 1
    base = make_paper_page(paper, line_step_pt=line_step_pt)
    ink = Image.new('RGBA', (A4_W_PX, A4_H_PX), (0, 0, 0, 0))
    y = _draw_header(gr, bank, ink, hdr, page_no)

    def _flush_page():
        nonlocal page_no, base, ink, y
        jpg_path = os.path.join(scan_dir, f'scan_{page_no}.jpg')
        pages_spec.append((base, ink, seed + page_no * 17, jpg_path))
        page_no += 1
        base = make_paper_page(paper, line_step_pt=line_step_pt, top_y_pt=86.0)
        ink = Image.new('RGBA', (A4_W_PX, A4_H_PX), (0, 0, 0, 0))
        y = _draw_header(gr, bank, ink, hdr, page_no)

    for idx, item in enumerate(spec.get('items', []), 1):
        q_text = item.get('q', '').strip()
        paras = item.get('paras', [])
        plot_path = item.get('plot')
        plot_h_pt = float(item.get('plot_h_pt', 135.0)) if plot_path else 0.0

        head_group = ([q_text] if q_text else []) + (paras[:1] if paras else [])
        head_h = (gr.draw_block_paras(bank, None, head_group, x_left, 0.0, x_right, em_pt, line_gap=line_gap, dry_run=True)) if head_group else 0.0
        if y > 110.0 and y + head_h > y_bottom:
            _flush_page()

        if q_text:
            y = gr.draw_block_paras(bank, ink, [q_text], x_left, y, x_right, em_pt, line_gap=line_gap, label=f'Q{idx}')
        for pi, p in enumerate(paras):
            ph = gr.draw_block_paras(bank, None, [p], x_left + 10.0, 0.0, x_right, em_pt, line_gap=line_gap, dry_run=True)
            if y > 110.0 and y + ph > y_bottom:
                _flush_page()
            y = gr.draw_block_paras(bank, ink, [p], x_left + 10.0, y, x_right, em_pt, line_gap=line_gap, label=f'Q{idx}_p{pi}')
        if plot_path and os.path.exists(plot_path):
            if y > 110.0 and y + plot_h_pt + 10.0 > y_bottom:
                _flush_page()
            y = gr.paste_plot_trimmed(ink, plot_path, x_left + 20.0, y + 4.0, x_right - x_left - 40.0, plot_h_pt) + 10.0
        y += em_pt * 0.7

    jpg_path = os.path.join(scan_dir, f'scan_{page_no}.jpg')
    pages_spec.append((base, ink, seed + page_no * 17, jpg_path))

    os.makedirs(scan_dir, exist_ok=True)
    for old in os.listdir(scan_dir):
        if old.startswith('scan_') and old.endswith(('.jpg', '.png')):
            os.remove(os.path.join(scan_dir, old))
    gr.batch_composite_scan_pages(pages_spec, quality=88, workers=4)
    return pages_spec


def pack_dir_to_pdf(src_dir: str, out_pdf: str):
    """Pack sorted scan_*.jpg pages into compressed A4 PDF (runs cleanly under PYMUPDF_PYTHON)."""
    import pymupdf
    a4 = pymupdf.paper_rect('a4')
    os.makedirs(os.path.dirname(os.path.abspath(out_pdf)), exist_ok=True)
    imgs = sorted([f for f in os.listdir(src_dir) if f.endswith(('.jpg', '.png'))],
                  key=lambda x: int(x.split('_')[1].split('.')[0]))
    doc = pymupdf.open()
    for fn in imgs:
        page = doc.new_page(width=a4.width, height=a4.height)
        page.insert_image(a4, filename=os.path.join(src_dir, fn), keep_proportion=True)
    doc.save(out_pdf, garbage=4, deflate=True)
    doc.close()


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p_rnd = sub.add_parser('render', help='Render handwritten homework JSON -> scanned JPG pages')
    p_rnd.add_argument('spec_json')
    p_rnd.add_argument('scan_dir')
    p_rnd.add_argument('out_pdf')
    p_rnd.add_argument('--emit-rewrite', default=None, help='Path to output sparse grid PNG if chars missing')
    p_rnd.add_argument('--stroke-gain', type=float, default=1.0)
    p_rnd.add_argument('--seed', type=int, default=2026)

    p_pack = sub.add_parser('pack', help='Pack rendered scan_*.jpg directory into A4 PDF (run with PYMUPDF_PYTHON)')
    p_pack.add_argument('scan_dir')
    p_pack.add_argument('out_pdf')
    args = ap.parse_args()

    if args.cmd == 'render':
        with open(args.spec_json, 'r', encoding='utf-8') as f:
            spec = json.load(f)
        pages = render_homework_spec(spec, args.out_pdf, args.scan_dir, seed=args.seed,
                                     emit_rewrite=args.emit_rewrite, stroke_gain=args.stroke_gain)
        print(f'Rendered {len(pages)} page(s) to {args.scan_dir}')
    elif args.cmd == 'pack':
        pack_dir_to_pdf(args.scan_dir, args.out_pdf)
        print(f'Packed PDF -> {args.out_pdf}')


if __name__ == '__main__':
    main()
