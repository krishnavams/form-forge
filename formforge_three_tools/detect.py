"""Suggest form fields automatically.

Order of preference:
1. PDF form widgets (fillable PDFs): exact rectangles, names, checkbox values and comb sizes.
2. Image analysis with OpenCV: drawn boxes, underlines, rows of character boxes (comb fields),
   small square checkboxes and photo boxes. Fields whose interior already contains ink are skipped.
Labels come from the PDF text layer when the form is a digital PDF, otherwise from RapidOCR
(optional; pip install rapidocr-onnxruntime). Without either, fields are still found but unlabeled.
"""
from pathlib import Path
import re
import statistics

import cv2
import numpy as np

try:
    import fitz  # PyMuPDF
except Exception:  # pragma: no cover
    fitz = None

_ocr_engine = None
_ocr_cache = {}

KEYWORDS = [
    ('signature', ('signature', 'sign ', 'signed', 'sign.', 'thumb')),
    ('photo', ('photo', 'photograph', 'passport size')),
    ('dob', ('date of birth', 'dob', 'd.o.b', 'birth')),
    ('email', ('email', 'e-mail', 'mail id')),
    ('phone', ('mobile', 'phone', 'telephone', 'contact no', 'tel')),
    ('address', ('address', 'residence', 'correspondence')),
    ('gender', ('gender', 'sex')),
    ('name', ('name', 'applicant', 'father', 'mother', 'spouse', 'guardian')),
]


def guess_type(label):
    low = f' {label.lower()} '
    for t, words in KEYWORDS:
        if any(w in low for w in words):
            return t
    return 'other'


def clean_label(text):
    text = re.sub(r'^\s*(\(?[0-9ivxa-h]{1,3}[.)]\s+)', '', str(text).strip(), flags=re.I)
    return re.sub(r'[\s:*\-–_.]+$', '', text).strip()[:60]


# ---------------------------------------------------------------- text sources
def _pdf_page(pdf_path, page_no):
    if not fitz or not pdf_path or not Path(pdf_path).is_file():
        return None, None
    doc = fitz.open(pdf_path)
    if page_no - 1 >= len(doc):
        return doc, None
    return doc, doc[page_no - 1]


def pdf_phrases(page, scale):
    """Text lines from a digital PDF, in image pixels."""
    groups = {}
    for x0, y0, x1, y1, word, block, line, _ in page.get_text('words'):
        g = groups.setdefault((block, line), [x0, y0, x1, y1, []])
        g[0], g[1], g[2], g[3] = min(g[0], x0), min(g[1], y0), max(g[2], x1), max(g[3], y1)
        g[4].append(word)
    out = []
    for x0, y0, x1, y1, words in groups.values():
        out.append({'text': ' '.join(words), 'x0': x0 * scale, 'y0': y0 * scale, 'x1': x1 * scale, 'y1': y1 * scale})
    return _split_phrases(out)


def ocr_phrases(image_path):
    """Text lines via RapidOCR, if installed. Cached per file."""
    global _ocr_engine
    key = (str(image_path), Path(image_path).stat().st_mtime)
    if key in _ocr_cache:
        return _ocr_cache[key]
    try:
        if _ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR
            _ocr_engine = RapidOCR()
        result, _ = _ocr_engine(read_image(image_path, cv2.IMREAD_COLOR))
    except Exception:
        return None
    out = []
    for box, text, score in result or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        if float(score) >= 0.5 and text.strip():
            out.append({'text': text.strip(), 'x0': min(xs), 'y0': min(ys), 'x1': max(xs), 'y1': max(ys)})
    out = _split_phrases(out)
    _ocr_cache[key] = out
    return out


def _split_phrases(phrases):
    """Split 'Name: ______ DOB:' style lines at colons so each label stands alone (approximate x split)."""
    out = []
    for p in phrases:
        parts = [s for s in re.split(r'(?<=:)\s+', p['text']) if s.strip()]
        if len(parts) <= 1:
            out.append(p)
            continue
        total = sum(len(s) for s in parts) or 1
        x = p['x0']
        for s in parts:
            w = (p['x1'] - p['x0']) * len(s) / total
            out.append({'text': s, 'x0': x, 'y0': p['y0'], 'x1': x + w, 'y1': p['y1']})
            x += w
    return out


# ---------------------------------------------------------------- PDF widgets
def pdf_widget_fields(page, scale, W, H):
    fields = []
    for wdg in page.widgets() or []:
        r = wdg.rect
        kind = (wdg.field_type_string or '').lower()
        label = clean_label(wdg.field_label or wdg.field_name or '')
        f = {'x': r.x0 * scale / W, 'y': r.y0 * scale / H, 'w': r.width * scale / W, 'h': r.height * scale / H,
             'label': label or 'Field', 'source': 'pdf-field'}
        if kind in ('checkbox', 'radiobutton'):
            f['type'] = 'checkbox'
            try:
                on = wdg.on_state()
                if on and on not in ('Yes', 'On', True):
                    f['check_value'] = str(on)
            except Exception:
                pass
        elif kind == 'signature':
            f['type'] = 'signature'
        else:
            f['type'] = guess_type(label)
            try:
                if wdg.field_flags & (1 << 24) and wdg.text_maxlen:
                    f['comb'] = int(wdg.text_maxlen)
            except Exception:
                pass
            f['font_size'] = max(8, min(48, int(r.height * scale * 0.6)))
            if f['type'] == 'address' or r.height * scale > 2.5 * 0.6 * 40:
                f['multiline'] = f['type'] == 'address'
        if f['w'] > 0 and f['h'] > 0:
            fields.append(f)
    return fields


# ---------------------------------------------------------------- image analysis
def _ink(binary, x, y, w, h, margin):
    m = int(margin)
    roi = binary[y + m:y + h - m, x + m:x + w - m]
    return float(roi.mean() / 255) if roi.size else 1.0


def _iou(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix, iy = max(0, min(ax + aw, bx + bw) - max(ax, bx)), max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    return inter / float(aw * ah + bw * bh - inter or 1)


def _inside(inner, outer, tol=3):
    x, y, w, h = inner
    X, Y, Wd, Hd = outer
    return x >= X - tol and y >= Y - tol and x + w <= X + Wd + tol and y + h <= Y + Hd + tol


def image_fields(gray, text_h):
    H, W = gray.shape
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    joined = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, W // 400), 1)))
    horiz = cv2.morphologyEx(joined, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, W // 70), 1)))
    vert = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(10, H // 150))))
    grid = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))

    # Closed rectangles from the line grid.
    contours, _ = cv2.findContours(grid, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    min_side = max(10, int(W * 0.007))
    rects = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w < min_side or h < min_side or (w > W * 0.97 and h > H * 0.97):
            continue
        if cv2.contourArea(c) / float(w * h) < 0.8:
            continue
        rects.append((x, y, w, h))
    rects.sort(key=lambda r: r[2] * r[3])
    uniq = []
    for r in rects:  # a border gives outer+inner contours: keep the inner (smaller) one
        if not any(_iou(r, u) > 0.8 or (_inside(u, r, 6) and u[2] * u[3] > 0.5 * r[2] * r[3]) for u in uniq):
            uniq.append(r)
    # Drop containers (frames, tables, the outline around a row of character boxes).
    rects = [r for r in uniq if sum(1 for o in uniq if o is not r and _inside(o, r)) < 2]

    border = max(3, W // 500)
    cells, boxes = [], []
    for r in rects:
        x, y, w, h = r
        small = max(w, h) <= W * 0.045 and 0.55 <= w / h <= 1.8
        density = _ink(binary, x, y, w, h, border + 1)
        if small:
            # Real checkboxes / character cells: not tiny (closed letters like 'O' in bold headings are).
            if min(w, h) >= max(12, W * 0.011):
                cells.append((r, density))
        elif density < 0.04:
            boxes.append(r)

    fields = []
    # Rows of adjacent equal cells → comb field; lone squares → checkbox.
    cells.sort(key=lambda c: (round((c[0][1] + c[0][3] / 2) / max(4, c[0][3] * 0.4)), c[0][0]))
    used = set()
    for i, (r, d) in enumerate(cells):
        if i in used:
            continue
        group = [i]
        x, y, w, h = r
        for j in range(i + 1, len(cells)):
            if j in used:
                continue
            gx, gy, gw, gh = cells[group[-1]][0]
            cx, cy, cw, ch = cells[j][0]
            if abs((cy + ch / 2) - (gy + gh / 2)) < gh * 0.3 and abs(ch - gh) < gh * 0.25 and 0 <= cx - (gx + gw) < gw * 0.6:
                group.append(j)
        used.update(group)
        gr = [cells[k][0] for k in group]
        if len(gr) >= 3:
            X, Y = min(g[0] for g in gr), min(g[1] for g in gr)
            X2, Y2 = max(g[0] + g[2] for g in gr), max(g[1] + g[3] for g in gr)
            if max(cells[k][1] for k in group) < 0.08:
                fields.append({'box': (X, Y, X2 - X, Y2 - Y), 'type': 'other', 'comb': len(gr)})
        else:
            for k in group:
                cw, ch = cells[k][0][2], cells[k][0][3]
                if cells[k][1] < 0.08 and 0.75 <= cw / ch <= 1.33:
                    fields.append({'box': cells[k][0], 'type': 'checkbox'})

    for r in boxes:
        x, y, w, h = r
        if h > H * 0.08 and 0.6 <= w / h <= 1.0:
            fields.append({'box': r, 'type': 'photo'})
        else:
            fields.append({'box': r, 'type': 'other', 'multiline': h > 2.4 * text_h})

    # Underlines ("Name ________") → a field just above the line.
    lines, _ = cv2.findContours(horiz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    taken = [f['box'] for f in fields] + rects
    for c in lines:
        x, y, w, h = cv2.boundingRect(c)
        if h > max(6, H // 250) or w < W * 0.05:
            continue
        on_edge = any(abs(y - ry) < 6 or abs(y - (ry + rh)) < 6 for rx, ry, rw, rh in taken
                      if min(x + w, rx + rw) - max(x, rx) > 0.5 * w)
        if on_edge:
            continue
        fh = int(min(text_h * 1.6, y))
        box = (x, y - fh, w, fh - 2)
        if fh > 8 and _ink(binary, *box, 1) < 0.03 and not any(_iou(box, t) > 0.2 for t in taken):
            fields.append({'box': box, 'type': 'other'})
            taken.append(box)
    return fields


# ---------------------------------------------------------------- labels
def attach_labels(fields, phrases, W, text_h):
    for f in fields:
        x, y, w, h = f['box']
        best, best_d = None, None
        if f['type'] == 'checkbox':
            for p in phrases:  # option text right of the box
                cy = (p['y0'] + p['y1']) / 2
                if y - h * 0.5 <= cy <= y + h * 1.5 and 0 <= p['x0'] - (x + w) < W * 0.25:
                    d = p['x0'] - (x + w)
                    if best_d is None or d < best_d:
                        best, best_d = p, d
            if best:
                label = clean_label(best['text'])
                f['label'], f['check_value'] = label, label
                continue
        if f['type'] == 'photo':  # 'Affix photo' style text printed inside the box
            for p in phrases:
                if x <= p['x0'] and p['x1'] <= x + w and y <= p['y0'] and p['y1'] <= y + h:
                    f['label'] = clean_label(p['text'])
                    break
            continue
        reach = min(h, 3 * text_h)  # a label sits beside the top line of a box, not halfway down a tall one
        for p in phrases:  # label on the left, same row
            cy = (p['y0'] + p['y1']) / 2
            if y - reach * 0.3 <= cy <= y + reach * 1.3 and p['x1'] <= x + W * 0.02 and x - p['x1'] < W * 0.4:
                d = x - p['x1']
                if best_d is None or d < best_d:
                    best, best_d = p, d
        if not best:
            for p in phrases:  # label above
                overlap = min(p['x1'], x + w) - max(p['x0'], x)
                if p['y1'] <= y + 4 and y - p['y1'] < text_h * 2.5 and overlap > 0:
                    d = y - p['y1']
                    if best_d is None or d < best_d:
                        best, best_d = p, d
        if not best:
            for p in phrases:  # label printed inside the box, at its top-left
                if x <= p['x0'] <= x + w * 0.6 and y <= p['y0'] <= y + h * 0.5:
                    best = p
                    break
        if best:
            f['label'] = clean_label(best['text'])
            if f['type'] == 'checkbox':  # "Married ☐": tick when the value is the label
                f['check_value'] = f['label']


def read_image(path, flags):
    """cv2.imread fails on non-ASCII paths on Windows (e.g. C:\\Users\\Vamsī\\...); decode from bytes instead."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, flags) if data.size else None


def detect(image_path, pdf_path=None, page_no=1, use_ocr=True):
    gray = read_image(image_path, cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError('Could not read the form image.')
    H, W = gray.shape
    info = {'labels_from': 'none', 'source': 'image'}
    doc, page = _pdf_page(pdf_path, page_no)
    phrases = None
    try:
        if page is not None:
            scale = W / page.rect.width
            widgets = pdf_widget_fields(page, scale, W, H)
            if widgets:
                info.update(source='pdf-fields', labels_from='pdf-fields')
                return widgets, info
            phrases = pdf_phrases(page, scale) or None
            if phrases:
                info['labels_from'] = 'pdf-text'
    finally:
        if doc is not None:
            doc.close()
    if phrases is None and use_ocr:
        phrases = ocr_phrases(image_path)
        if phrases is not None:
            info['labels_from'] = 'ocr'
        else:
            info['ocr_unavailable'] = True
    phrases = phrases or []
    text_h = statistics.median([p['y1'] - p['y0'] for p in phrases]) if phrases else H * 0.012
    raw = image_fields(gray, text_h)
    attach_labels(raw, phrases, W, text_h)
    out = []
    for n, f in enumerate(sorted(raw, key=lambda f: (round(f['box'][1] / max(8, text_h)), f['box'][0])), 1):
        x, y, w, h = f['box']
        label = f.get('label') or ('Checkbox' if f['type'] == 'checkbox' else f'Field {n}')
        ftype = f['type']
        if ftype == 'other' and f.get('label'):
            ftype = guess_type(label)
            if ftype == 'photo' and not (h > H * 0.06):
                ftype = 'other'
        item = {'x': x / W, 'y': y / H, 'w': w / W, 'h': h / H, 'type': ftype, 'label': label, 'source': 'image'}
        for k in ('comb', 'check_value'):
            if f.get(k):
                item[k] = f[k]
        if ftype not in ('photo', 'checkbox', 'signature'):
            # Single line: ~60% of the box height. Multiline: about the size of the form's printed text.
            size = text_h * 1.1 if f.get('multiline') else h * 0.6
            item['font_size'] = int(max(10, min(72, size)))
            if f.get('multiline') or ftype == 'address':
                item['multiline'] = True
        out.append(item)
    return out, info
