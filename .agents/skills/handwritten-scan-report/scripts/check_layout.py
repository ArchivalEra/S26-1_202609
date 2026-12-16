#!/usr/bin/env python3
"""
Layout & glyph preflight checks:
  check-pdf <pdf_path>                -> flags short orphan/widow printed lines inside base PDFs (requires pymupdf)
  check-docx <docx_path>              -> flags unpunctuated hard paragraph splits inside .docx XML
  missing-chars <json_or_md_or_txt>   -> checks Scheme B canonical glyph bank coverage before rendering
"""
import argparse
import json
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glyph_render import DEFAULT_LAB_ROOT, preflight_missing_chars  # noqa: E402


def check_pdf_short_lines(pdf_path: str, max_len: int = 8):
    import pymupdf
    doc = pymupdf.open(pdf_path)
    hits = []
    for pi, page in enumerate(doc):
        lines = []
        for b in page.get_text('dict')['blocks']:
            for l in b.get('lines', []):
                txt = ''.join(s['text'] for s in l['spans']).strip()
                if txt:
                    lines.append((l['bbox'], txt))
        for i, (bb, txt) in enumerate(lines):
            if len(txt) <= max_len and i > 0 and len(lines[i - 1][1]) > 22:
                hits.append((pi + 1, [round(v, 1) for v in bb], txt, lines[i - 1][1]))
    return hits


def check_docx_split_paras(docx_path: str):
    W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    with zipfile.ZipFile(docx_path) as z:
        root = ET.fromstring(z.read('word/document.xml'))
    ps = [''.join(t.text or '' for t in p.iter(f'{W}t')).strip() for p in root.iter(f'{W}p')]
    ps = [p for p in ps if p]
    hits = []
    for i in range(1, len(ps)):
        if len(ps[i]) <= 8 and len(ps[i - 1]) > 15 and not ps[i - 1].endswith(('。', '：', '；', '）', ')', ':', ';')):
            hits.append((i, ps[i], ps[i - 1]))
    return hits


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p1 = sub.add_parser('check-pdf'); p1.add_argument('pdf'); p1.add_argument('--max-len', type=int, default=8)
    p2 = sub.add_parser('check-docx'); p2.add_argument('docx')
    p3 = sub.add_parser('missing-chars')
    p3.add_argument('input_file')
    p3.add_argument('--person', default=None)
    p3.add_argument('--lab-root', default=DEFAULT_LAB_ROOT)
    args = ap.parse_args()

    if args.cmd == 'check-pdf':
        for h in check_pdf_short_lines(args.pdf, args.max_len):
            print('PDF_WIDOW:', h)
    elif args.cmd == 'check-docx':
        for h in check_docx_split_paras(args.docx):
            print('DOCX_SPLIT:', h)
    elif args.cmd == 'missing-chars':
        with open(args.input_file, 'r', encoding='utf-8') as f:
            payload = json.load(f) if args.input_file.endswith('.json') else f.read()
        miss = preflight_missing_chars(payload, person_id=args.person, lab_root=args.lab_root)
        if miss:
            print(f'MISSING ({len(miss)}): {"".join(miss)}')
            sys.exit(2)
        print('MISSING (0): OK')


if __name__ == '__main__':
    main()
