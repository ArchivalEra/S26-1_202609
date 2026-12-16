#!/usr/bin/env python3
"""
PP-OCRv6 single-character extraction with Big-Circle ROI, 8-CC edge-scrap removal,
Scheme B contact sheets, and sparse (>=18 mm) rewrite-grid generator for missing homework glyphs.

Run PP-OCR inference with:
  PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True FLAGS_use_mkldnn=0 \\
    /mnt/hdd/handwriting_lab/ppocr_env/bin/python ppocr_extract.py ocr <img_path> <out_json> [--unclip 1.35]

Run contact sheets / missing-glyph rewrite grids with /usr/bin/python3:
  /usr/bin/python3 ppocr_extract.py contact-sheet --person 2026b22029_yaoshenzhao /tmp/sheet.jpg
  /usr/bin/python3 ppocr_extract.py rewrite-grid "∫∂λθ" /tmp/rewrite.png
"""
import argparse
import json
import os
import subprocess
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glyph_render import DEFAULT_LAB_ROOT, resolve_profile  # noqa: E402


def run_vl_spotting(img_path: str, out_md: str, ocr_bin: str = None):
    ocr_bin = ocr_bin or os.environ.get('OCR_VL_BIN', '/home/archivalera/.local/bin/ocr')
    res = subprocess.run([ocr_bin, '-m', 'spotting', img_path], capture_output=True, text=True, check=True)
    with open(out_md, 'w', encoding='utf-8') as f:
        f.write(res.stdout)
    return out_md


def run_ppocr_single_char(img_path: str, out_json: str, unclip_ratio: float = 1.35):
    """Run PP-OCRv6 CPU inference with CTCLabelDecode monkey-patched to emit 1 box per character."""
    import paddlex.inference.models.text_recognition.processors as trp
    from paddleocr import PaddleOCR

    def _single_char_word_info(self, text, selection):
        valid_col = np.where(selection == True)[0]
        word_list = [[ch] for ch in text]
        word_col_list = [[int(valid_col[i])] for i in range(len(text))]
        state_list = ['cn' for _ in text]
        return word_list, word_col_list, state_list

    trp.CTCLabelDecode.get_word_info = _single_char_word_info
    ocr = PaddleOCR(
        device='cpu',
        enable_mkldnn=False,
        text_det_unclip_ratio=unclip_ratio,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    res = list(ocr.predict(img_path, return_word_box=True))
    payload = res[0].json['res'] if res else {}
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


def find_neighbor_y_bounds(data: dict, li: int, target_box):
    """Find nearest above/below line word-box y-edges at target column x."""
    tx0, ty0, tx1, ty1 = target_box
    tcx, tcy = 0.5 * (tx0 + tx1), 0.5 * (ty0 + ty1)
    above_y, below_y = None, None
    for oli, wb in enumerate(data.get('text_word_boxes', [])):
        if oli == li:
            continue
        best_wb, best_dist = None, 1e9
        for b in wb:
            d = abs(0.5 * (b[0] + b[2]) - tcx)
            if d < 120 and d < best_dist:
                best_dist, best_wb = d, b
        if best_wb is None:
            continue
        bcy = 0.5 * (best_wb[1] + best_wb[3])
        if bcy < tcy - 20:
            above_y = best_wb[3] if above_y is None else max(above_y, best_wb[3])
        elif bcy > tcy + 20:
            below_y = best_wb[1] if below_y is None else min(below_y, best_wb[1])
    return above_y, below_y


def extract_big_circle(
    gray_arr: np.ndarray,
    target_box,
    rec_box,
    prev_box=None,
    next_box=None,
    above_y=None,
    below_y=None,
    bg_thr: float = 28.0,
    max_gray: float = 205.0,
    is_sparse_sheet: bool = True,
):
    """Cut generous ROI around PP-OCRv6 box and strip edge bleed via 8-CC + valley cuts."""
    H_im, W_im = gray_arr.shape
    x0, y0, x1, y1 = [int(v) for v in target_box]
    _, ry0, _, ry1 = [int(v) for v in rec_box]
    cw = max(20, x1 - x0)
    lh = max(30, ry1 - ry0)

    pad_x = max(55 if is_sparse_sheet else 45, int(0.85 * cw))
    pad_y = max(28, int(0.35 * lh))

    X0, X1 = max(0, x0 - pad_x), min(W_im, x1 + pad_x)
    if is_sparse_sheet:
        Y0, Y1 = max(0, min(y0, ry0) - pad_y), min(H_im, max(y1, ry1) + pad_y)
    else:
        Y0 = max(0, y0 - max(38, int(0.75 * (y1 - y0))))
        Y1 = min(H_im, y1 + max(38, int(0.75 * (y1 - y0))))

    roi = gray_arr[Y0:Y1, X0:X1].astype(np.float32)
    H, W = roi.shape
    bg = float(np.percentile(roi, 90))
    mask = ((bg - roi) > bg_thr) & (roi < max_gray)

    lbl, n_cc = ndimage.label(mask, structure=np.ones((3, 3), dtype=int))
    if n_cc == 0:
        return None

    objs = ndimage.find_objects(lbl)
    ccs = []
    for cid in range(1, n_cc + 1):
        sl = objs[cid - 1]
        if sl is None:
            continue
        ys, xs = np.where(lbl[sl] == cid)
        ccs.append({
            'id': cid,
            'area': len(ys),
            'ymin': sl[0].start + int(ys.min()),
            'ymax': sl[0].start + int(ys.max()),
            'xmin': sl[1].start + int(xs.min()),
            'xmax': sl[1].start + int(xs.max()),
            'yc': sl[0].start + float(ys.mean()),
            'xc': sl[1].start + float(xs.mean()),
        })

    if is_sparse_sheet:
        core_y0 = max(0, min(y0, ry0) - Y0)
        core_y1 = min(H, max(y1, ry1) - Y0)
    else:
        core_y0 = max(0, y0 - 8 - Y0)
        core_y1 = min(H, y1 + 8 - Y0)
        hproj = mask.sum(axis=1).astype(np.float32)
        if above_y is not None:
            ab_r, ty0_r = above_y - Y0, y0 - Y0
            mid_y = 0.5 * (ab_r + ty0_r)
            ylo, yhi = int(max(2, min(ab_r - 2, mid_y - 12))), int(min(H - 4, max(ty0_r + 2, mid_y + 12)))
            if ylo < yhi:
                seg = hproj[ylo:yhi + 1] + 0.02 * np.abs(np.arange(ylo, yhi + 1) - mid_y)
                core_y0 = max(core_y0, ylo + int(np.argmin(seg)))
        if below_y is not None:
            bl_r, ty1_r = below_y - Y0, y1 - Y0
            mid_y = 0.5 * (ty1_r + bl_r)
            ylo, yhi = int(max(2, min(ty1_r - 2, mid_y - 12))), int(min(H - 3, max(bl_r + 2, mid_y + 12)))
            if ylo < yhi:
                seg = hproj[ylo:yhi + 1] + 0.02 * np.abs(np.arange(ylo, yhi + 1) - mid_y)
                core_y1 = min(core_y1, ylo + int(np.argmin(seg)))

    vert_kept = set()
    for c in ccs:
        if c['area'] < 6:
            continue
        ch_cc = c['ymax'] - c['ymin'] + 1
        ov_y = max(0, min(c['ymax'], core_y1 + 6) - max(c['ymin'], core_y0 - 6) + 1)
        ov_frac = ov_y / max(1.0, float(ch_cc))
        if (c['ymin'] <= 2 and ov_frac < 0.45) or (c['ymax'] >= H - 3 and ov_frac < 0.45):
            continue
        if is_sparse_sheet:
            if c['ymax'] < core_y0 - 8 or c['ymin'] > core_y1 + 8:
                continue
        else:
            if c['yc'] < core_y0 - 2 or c['yc'] > core_y1 + 2:
                continue
        if c['area'] < 18 and (c['yc'] < core_y0 or c['yc'] > core_y1) and (c['xmin'] < 8 or c['xmax'] > W - 9):
            continue
        vert_kept.add(c['id'])

    tx0_r, tx1_r = x0 - X0, x1 - X0
    tcx_r = 0.5 * (tx0_r + tx1_r)
    proj = np.isin(lbl, list(vert_kept)).sum(axis=0).astype(np.float32)

    if prev_box is not None:
        pcx_r = 0.5 * (prev_box[0] + prev_box[2]) - X0
        gap_mid_l = 0.5 * (prev_box[2] + x0) - X0
        lo, hi = int(max(4, min(pcx_r + 8, gap_mid_l - 18))), int(min(W - 5, max(tcx_r - 8, gap_mid_l + 18)))
        if lo < hi:
            cut_l = lo + int(np.argmin(proj[lo:hi + 1] + 0.015 * np.abs(np.arange(lo, hi + 1) - gap_mid_l)))
        else:
            cut_l = max(3, int(tx0_r - 0.15 * cw))
    else:
        cut_l = max(3, int(tx0_r - 0.30 * cw))

    if next_box is not None:
        ncx_r = 0.5 * (next_box[0] + next_box[2]) - X0
        gap_mid_r = 0.5 * (x1 + next_box[0]) - X0
        lo, hi = int(max(4, min(tcx_r + 8, gap_mid_r - 18))), int(min(W - 5, max(ncx_r - 8, gap_mid_r + 18)))
        if lo < hi:
            cut_r = lo + int(np.argmin(proj[lo:hi + 1] + 0.015 * np.abs(np.arange(lo, hi + 1) - gap_mid_r)))
        else:
            cut_r = min(W - 4, int(tx1_r + 0.15 * cw))
    else:
        cut_r = min(W - 4, int(tx1_r + 0.30 * cw))

    final_ids = []
    for c in ccs:
        if c['id'] not in vert_kept:
            continue
        if (c['xmin'] <= 1 and c['xc'] < cut_l + 12) or (c['xmax'] >= W - 2 and c['xc'] > cut_r - 12):
            continue
        if c['xc'] < cut_l or c['xc'] > cut_r:
            continue
        if c['area'] < 14 and (c['xmax'] < tx0_r - 12 or c['xmin'] > tx1_r + 12):
            continue
        final_ids.append(c['id'])

    if not final_ids:
        return None

    keep_mask = np.isin(lbl, final_ids)
    ys, xs = np.where(keep_mask)
    gy0, gy1 = max(0, int(ys.min()) - 2), min(H, int(ys.max()) + 3)
    gx0, gx1 = max(0, int(xs.min()) - 2), min(W, int(xs.max()) + 3)
    soft_zone = ndimage.binary_dilation(keep_mask, structure=np.ones((5, 5), dtype=bool))
    clean_roi = np.clip(np.where(soft_zone, roi, 255.0), 0, 255).astype(np.uint8)
    return Image.fromarray(clean_roi[gy0:gy1, gx0:gx1], mode='L')


def strip_upper_bleed(img_path: str, y_keep_min: int, out_path: str) -> Image.Image:
    """Remove disconnected upper-line bleed specks from tall ASCII crops."""
    arr = np.asarray(Image.open(img_path).convert('L'), dtype=np.float32)
    bg = float(np.percentile(arr, 90))
    mask = (bg - arr) > max(20.0, bg * 0.11)
    lbl, n = ndimage.label(mask, structure=np.ones((3, 3)))
    objs = ndimage.find_objects(lbl)
    keep = np.zeros_like(mask)
    for cid in range(1, n + 1):
        sl = objs[cid - 1]
        if sl is None:
            continue
        ys, _ = np.where(lbl[sl] == cid)
        if sl[0].start + float(ys.mean()) >= y_keep_min:
            keep |= (lbl == cid)
    soft = ndimage.binary_dilation(keep, structure=np.ones((5, 5)))
    clean = np.where(soft, arr, 255.0).clip(0, 255).astype(np.uint8)
    ys, xs = np.where(keep)
    gy0, gy1 = max(0, int(ys.min()) - 4), min(arr.shape[0], int(ys.max()) + 5)
    gx0, gx1 = max(0, int(xs.min()) - 4), min(arr.shape[1], int(xs.max()) + 5)
    out = Image.fromarray(clean[gy0:gy1, gx0:gx1], 'L')
    out.save(out_path)
    return out


def stretch_shadow(img_path: str, thr_hi: float, thr_lo: float, out_path: str) -> Image.Image:
    """Lift interior gray paper pockets cleanly to 255."""
    arr = np.asarray(Image.open(img_path).convert('L'), dtype=np.float32)
    clean = np.clip((arr - thr_lo) / max(1.0, thr_hi - thr_lo) * 255.0, 0, 255).astype(np.uint8)
    out = Image.fromarray(clean, 'L')
    out.save(out_path)
    return out


def render_contact_sheet(items: list[tuple[str, str]], bank_dir: str, out_jpg: str, cols: int = 12):
    """Render labeled contact sheet [(char, filename), ...] for read-only subagent visual audit."""
    cell_w, cell_h = 104, 120
    rows_n = max(1, (len(items) + cols - 1) // cols)
    sheet = Image.new('RGB', (cols * cell_w, rows_n * cell_h), (250, 250, 250))
    sd = ImageDraw.Draw(sheet)
    for idx, (ch, fn) in enumerate(items):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        sd.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h - 1], outline=(225, 225, 225))
        p = os.path.join(bank_dir, fn)
        if os.path.exists(p):
            im = Image.open(p).convert('RGB')
            sc = min(80 / max(1, im.width), 80 / max(1, im.height))
            ir = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
            sheet.paste(ir, (x0 + (cell_w - ir.width) // 2, y0 + 8))
        sd.text((x0 + 6, y0 + 96), f'{idx}:U+{ord(ch):04X}', fill=(40, 40, 120))
    sheet.save(out_jpg, quality=92)
    return out_jpg


def generate_rewrite_grid(chars: list[str], out_png: str, cols: int = 8) -> str:
    """Generate a clean sparse (>=18 mm equivalent at 200 DPI) A4 white rewrite sheet for missing glyphs."""
    W, H = 1654, 2339  # A4 200 DPI
    margin_x, margin_y = 110, 120
    cell_w = (W - 2 * margin_x) // cols  # ~179 px (~22.7 mm)
    cell_h = 200  # ~25.4 mm with generous row gap
    img = Image.new('RGB', (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    font = None
    for fp in ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 24)
                break
            except Exception:
                pass
    d.text((margin_x, 48), f'手写补采稀疏方格（共 {len(chars)} 字，请写于格子中央勿压边线）', fill=(70, 70, 70), font=font)
    for idx, ch in enumerate(chars):
        r, c = divmod(idx, cols)
        x0 = margin_x + c * cell_w
        y0 = margin_y + r * (cell_h + 24)
        if y0 + cell_h > H - 80:
            break
        d.rectangle([x0 + 6, y0 + 34, x0 + cell_w - 6, y0 + cell_h], outline=(195, 195, 205), width=2)
        d.text((x0 + 10, y0 + 4), f'{ch} (U+{ord(ch):04X})', fill=(110, 110, 130), font=font)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    img.save(out_png)
    return out_png


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p_ocr = sub.add_parser('ocr')
    p_ocr.add_argument('img')
    p_ocr.add_argument('out_json')
    p_ocr.add_argument('--unclip', type=float, default=1.35)

    p_cs = sub.add_parser('contact-sheet')
    p_cs.add_argument('out_jpg')
    p_cs.add_argument('--person', default=None, help='Scheme B person_id (defaults to registry active_default)')
    p_cs.add_argument('--lab-root', default=DEFAULT_LAB_ROOT)
    p_cs.add_argument('--cols', type=int, default=12)

    p_rw = sub.add_parser('rewrite-grid')
    p_rw.add_argument('chars', help='String of missing characters to emit on sparse A4 grid')
    p_rw.add_argument('out_png')
    p_rw.add_argument('--cols', type=int, default=8)
    args = ap.parse_args()

    if args.cmd == 'ocr':
        run_ppocr_single_char(args.img, args.out_json, args.unclip)
    elif args.cmd == 'contact-sheet':
        pid, mpath, gdir = resolve_profile(args.person, lab_root=args.lab_root)
        m = json.load(open(mpath, 'r', encoding='utf-8'))
        items = [(ch, fns[0]) for ch, fns in m.items() if fns]
        render_contact_sheet(items, gdir, args.out_jpg, cols=args.cols)
        print(f'Rendered contact sheet ({pid}, {len(items)} glyphs) -> {args.out_jpg}')
    elif args.cmd == 'rewrite-grid':
        uniq = list(dict.fromkeys(c for c in args.chars if c.strip()))
        out = generate_rewrite_grid(uniq, args.out_png, cols=args.cols)
        print(f'Generated sparse rewrite grid ({len(uniq)} chars) -> {out}')


if __name__ == '__main__':
    main()
