"""Form renderer: places values on a form image at the form's own pixel size.

Used for the live preview, the sample preview and batch generation, so all three match.
Returns the image, ground-truth annotations (what was written where) and per-field fit metrics.
"""
from functools import lru_cache
from pathlib import Path
import math
import random

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from identifiers import format_value, is_checked

BASE = Path(__file__).resolve().parent
BUNDLED = BASE / 'fonts'
IMG_EXT = {'.png', '.jpg', '.jpeg', '.webp'}
TEXT_TYPES = {'name', 'dob', 'address', 'gender', 'phone', 'email', 'other', 'text'}

# Handwriting-style fonts are bundled (SIL OFL / Apache 2.0) so output is identical on every OS.
HAND_FONTS = {
    'handwriting': ('Caveat-Regular.ttf', 'Caveat-Bold.ttf'),
    'script': ('DancingScript-Regular.ttf', 'DancingScript-Bold.ttf'),
    'signature': ('HomemadeApple-Regular.ttf', 'HomemadeApple-Regular.ttf'),
}


# ---------------------------------------------------------------- fonts
def font_path(family='sans', style='regular'):
    """Return the font file for a family/style. All fonts are bundled in fonts/, so output is
    identical on Windows, macOS and Linux and never depends on what the OS has installed."""
    family = str(family or 'sans').lower()
    style = str(style or 'regular').lower()
    bold, italic = 'bold' in style, 'italic' in style
    if family in HAND_FONTS:
        p = BUNDLED / HAND_FONTS[family][1 if bold else 0]
        return str(p) if p.is_file() else None
    if family in ('serif', 'times'):
        name, slant = 'DejaVuSerif', 'Italic'
    elif family in ('mono', 'monospace'):
        name, slant = 'DejaVuSansMono', 'Oblique'
    else:
        name, slant = 'DejaVuSans', 'Oblique'
    suffix = ('-Bold' if bold else '') + (slant if italic else '')
    suffix = suffix if not suffix or suffix.startswith('-') else '-' + suffix
    for p in (BUNDLED / f'{name}{suffix}.ttf', BUNDLED / f'{name}.ttf', BUNDLED / 'DejaVuSans.ttf'):
        if p.is_file():
            return str(p)
    return None


@lru_cache(maxsize=512)
def _load(path, size):
    return ImageFont.truetype(path, size)


def font(size, family='sans', style='regular'):
    """Font at `size` original-image pixels (cached)."""
    size = max(4, int(round(size)))
    path = font_path(family, style)
    if path:
        try:
            return _load(path, size)
        except OSError:
            pass
    raise FileNotFoundError(f'Font file missing from {BUNDLED} for {family}/{style}. Restore the fonts/ folder.')


def _color(value, default=(20, 20, 20)):
    try:
        from PIL import ImageColor
        return ImageColor.getrgb(value)
    except Exception:
        return default


# ---------------------------------------------------------------- values
def field_columns(field):
    return field.get('columns') or ([field['column']] if field.get('column') else [])


def field_value(field, row):
    """(final text, raw text, is_sample). row=None means 'label mode' (no data): show the field label."""
    if row is None:
        return (field.get('label') or field.get('type') or 'Sample'), '', True
    cols = field_columns(field)
    vals = [str(row.get(c, '') or '').strip() for c in cols]
    raw = (field.get('separator', ' ') if field.get('separator') is not None else ' ').join(v for v in vals if v).strip()
    if field.get('type') in ('checkbox', 'photo'):
        return raw, raw, False
    return format_value(raw, field), raw, False


# ---------------------------------------------------------------- layout
def _line_height(size):
    return max(size + 3, int(size * 1.25))


def _wrap(draw, text, fnt, width):
    lines = []
    for para in text.splitlines() or [text]:
        cur = ''
        for word in para.split():
            cand = (cur + ' ' + word).strip()
            if not cur or draw.textlength(cand, font=fnt) <= width:
                cur = cand
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
    return lines


def layout_text(draw, text, field, bw, bh, size=None):
    family, style = field.get('font_family', 'sans'), field.get('font_style', 'regular')
    size = max(6, min(200, int(size or field.get('font_size') or 20)))
    fit = field.get('fit_mode', 'exact')
    multiline = bool(field.get('multiline')) or field.get('type') == 'address' or fit == 'wrap'
    fnt = font(size, family, style)
    if multiline:
        lines = _wrap(draw, text, fnt, bw)
    else:
        lines = [text]
        if fit == 'shrink':
            while size > 6 and draw.textlength(text, font=fnt) > bw:
                size -= 1
                fnt = font(size, family, style)
    if fit == 'shrink' and len(lines) > max(1, bh // _line_height(size)):
        while size > 6 and len(lines) > max(1, bh // _line_height(size)):
            size -= 1
            fnt = font(size, family, style)
            if multiline:
                lines = _wrap(draw, text, fnt, bw)
    lh = _line_height(size)
    max_lines = max(1, bh // lh)
    dropped = max(0, len(lines) - max_lines)
    lines = lines[:max_lines]
    widest = max((draw.textlength(l, font=fnt) for l in lines), default=0)
    return {'lines': lines, 'font': fnt, 'size': size, 'line_h': lh, 'dropped': dropped,
            'overflow_w': max(0, int(round(widest - bw))), 'overflow_h': max(0, len(lines) * lh - bh)}


def layout_comb(draw, text, field, bw, bh, size=None):
    """One character per box: `comb` equal cells across the field width."""
    n = max(1, int(field.get('comb') or 1))
    cell = bw / n
    family, style = field.get('font_family', 'sans'), field.get('font_style', 'regular')
    size = max(6, min(200, int(size or field.get('font_size') or 20)))
    chars = list(text)
    fnt = font(size, family, style)

    def too_big(f, s):
        widest = max((draw.textlength(c, font=f) for c in chars if c.strip()), default=0)
        return widest > cell * 0.92 or s > bh

    if field.get('fit_mode') == 'shrink':
        while size > 6 and too_big(fnt, size):
            size -= 1
            fnt = font(size, family, style)
    widest = max((draw.textlength(c, font=fnt) for c in chars if c.strip()), default=0)
    return {'chars': chars[:n], 'font': fnt, 'size': size, 'cell': cell, 'n': n,
            'dropped': max(0, len(chars) - n), 'overflow_w': max(0, int(round(widest - cell))),
            'overflow_h': max(0, size - bh), 'line_h': size}


def _ascent(fnt):
    try:
        return fnt.getmetrics()[0]
    except Exception:
        return 0


def _draw_run(draw, x, y, text, fnt, fill, rng=None, family='sans', style='regular'):
    """Draw text with its top at the font ascender (Pillow 'la' anchor). With rng: handwriting
    jitter (per-character baseline, size and spacing variation). Returns the ink bbox."""
    if not rng:
        draw.text((x, y), text, font=fnt, fill=fill)
        return draw.textbbox((x, y), text, font=fnt)
    size = getattr(fnt, 'size', 20)
    asc = _ascent(fnt)
    drift, slope = 0.0, rng.uniform(-0.015, 0.015)
    cx, box = float(x), None
    for ch in text:
        f = font(size * rng.uniform(0.95, 1.05), family, style)
        dy = asc - _ascent(f) + drift + rng.gauss(0, size * 0.03)
        draw.text((cx, y + dy), ch, font=f, fill=fill)
        b = draw.textbbox((cx, y + dy), ch, font=f)
        box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
        cx += draw.textlength(ch, font=f) * rng.uniform(0.97, 1.05)
        drift += slope * draw.textlength(ch, font=f)
    return box or (x, y, x, y)


def _union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


# ---------------------------------------------------------------- images (photo / signature)
def placeholder(seed, size=(420, 520)):
    r = random.Random(seed)
    w, h = size
    im = Image.new('RGB', size, (230, 234, 239))
    d = ImageDraw.Draw(im)
    skin = r.choice([(190, 133, 98), (216, 163, 125), (145, 93, 69), (232, 187, 151)])
    hair = r.choice([(35, 28, 25), (65, 42, 30), (25, 25, 28)])
    shirt = r.choice([(48, 85, 125), (83, 115, 91), (130, 75, 75)])
    d.ellipse((55, 315, 365, 610), fill=shirt)
    d.rectangle((175, 270, 245, 370), fill=skin)
    d.ellipse((105, 65, 315, 330), fill=skin)
    d.pieslice((95, 35, 325, 285), 180, 360, fill=hair)
    for x in (160, 250):
        d.ellipse((x - 8, 181, x + 8, 197), fill=(30, 30, 30))
    d.arc((170, 245, 250, 290), 10, 170, fill=(120, 55, 55), width=5)
    return im


def open_rgb(path):
    """Open an image upright as RGB; transparent areas (PNG signatures, cut-out photos) become white, not black."""
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src)
        if im.mode in ('RGBA', 'LA', 'P', 'PA'):
            im = im.convert('RGBA')
            bg = Image.new('RGB', im.size, 'white')
            bg.paste(im, mask=im.getchannel('A'))
            return bg
        return im.convert('RGB')


def _library_image(images_dir, value):
    if not value:
        return None
    p = Path(images_dir) / Path(value).name
    return p if p.suffix.lower() in IMG_EXT and p.is_file() else None


def _signature_layer(text, field, bw, bh, fill, rng):
    """Render a signature-style name onto a transparent layer that fits bw×bh."""
    family = field.get('font_family') if field.get('font_family') in HAND_FONTS else 'signature'
    size = max(8, min(200, int(field.get('font_size') or 40)))
    slant = 0.25
    probe = ImageDraw.Draw(Image.new('L', (1, 1)))
    while size > 8:
        f = font(size, family)
        b = probe.textbbox((0, 0), text, font=f)
        if (b[2] - b[0]) + slant * (b[3] - b[1]) <= bw * 0.95 and (b[3] - b[1]) <= bh * 0.9:
            break
        size -= 1
    f = font(size, family)
    b = probe.textbbox((0, 0), text, font=f)
    tw, th = b[2] - b[0] + 4, b[3] - b[1] + 4
    pad = int(th * slant) + 4
    layer = Image.new('L', (tw + pad, th), 0)
    d = ImageDraw.Draw(layer)
    _draw_run(d, 2 - b[0] + pad, 2 - b[1], text, f, 255, rng or random.Random(0), family)
    # Slant to the right with an affine shear.
    layer = layer.transform(layer.size, Image.AFFINE, (1, slant, -slant * th, 0, 1, 0), resample=Image.BICUBIC)
    box = layer.getbbox()
    if box:
        layer = layer.crop(box)
    ink = Image.new('RGB', layer.size, fill)
    return ink, layer, size


# ---------------------------------------------------------------- main render
def render(cfg, row, index, images_dir, forms_dir, realism=None, label_mode=False, seed=0, sample_unmapped=False):
    """Render one record onto one template.

    Returns (image, ground_truth, metrics). Font sizes and boxes are in the template image's own pixels.
    label_mode: no data, show every field's label. sample_unmapped: show labels for fields not yet mapped
    (live preview), instead of leaving them blank as batch output does.
    """
    im = open_rgb(Path(forms_dir) / cfg['image'])
    draw = ImageDraw.Draw(im)
    W, H = im.size
    rng = random.Random(f'{seed}-{index}')
    realism = realism or {}
    pen = None
    if realism.get('pen_ink'):
        pen = rng.choice([(18, 32, 118), (22, 22, 30), (12, 45, 140), (30, 30, 80)])
    library = sorted(p for p in Path(images_dir).iterdir() if p.suffix.lower() in IMG_EXT) if Path(images_dir).is_dir() else []
    gt_fields, metrics = [], []

    for fi, field in enumerate(cfg.get('fields', [])):
        ftype = field.get('type', 'text')
        x, y = round(float(field['x']) * W), round(float(field['y']) * H)
        bw, bh = max(1, round(float(field['w']) * W)), max(1, round(float(field['h']) * H))
        mapped = bool(field_columns(field))
        as_label = label_mode or (sample_unmapped and not mapped and ftype != 'photo')
        text, raw, sample = field_value(field, None if as_label else row)
        if not as_label and not mapped and ftype != 'photo':
            metrics.append({'index': fi, 'type': ftype, 'box': [x, y, bw, bh], 'ok': True, 'skipped': True, 'notes': ['not mapped: left blank']})
            continue
        fill = pen or _color(field.get('text_color', '#141414'))
        jitter = rng if field.get('handwriting') else None
        gt = {'label': field.get('label', ''), 'type': ftype, 'columns': field_columns(field),
              'value': text if not sample else '', 'raw': raw, 'box': [x, y, bw, bh]}
        m = {'index': fi, 'type': ftype, 'box': [x, y, bw, bh], 'ok': True, 'notes': [], 'sample': sample}

        if ftype == 'photo':
            p = _library_image(images_dir, raw)
            if p is None and not label_mode and library:
                p = library[(index - 1) % len(library)]
            if p is not None:
                photo = open_rgb(p)
                gt['source'] = p.name
            else:
                photo = placeholder(index)
                gt['source'] = 'placeholder'
            im.paste(ImageOps.fit(photo, (bw, bh)), (x, y))
            gt['text_bbox'] = [x, y, x + bw, y + bh]
            m['notes'].append(f'photo: {gt["source"]}')

        elif ftype == 'checkbox':
            checked = True if as_label else is_checked(raw, field)
            gt['checked'] = checked
            gt['value'] = 'checked' if checked else 'unchecked'
            if checked:
                mark = field.get('mark', 'tick')
                inset = 0.18
                l, t, r, b = x + bw * inset, y + bh * inset, x + bw * (1 - inset), y + bh * (1 - inset)
                lw = max(2, int(min(bw, bh) / 7))
                j = (lambda v: v + rng.gauss(0, min(bw, bh) * 0.03)) if jitter else (lambda v: v)
                if mark == 'cross':
                    draw.line([(j(l), j(t)), (j(r), j(b))], fill=fill, width=lw)
                    draw.line([(j(l), j(b)), (j(r), j(t))], fill=fill, width=lw)
                elif mark == 'fill':
                    draw.rectangle([l, t, r, b], fill=fill)
                else:
                    draw.line([(j(l), j(t + (b - t) * 0.55)), (j(l + (r - l) * 0.38), j(b)), (j(r), j(t))], fill=fill, width=lw, joint='curve')
                gt['text_bbox'] = [int(l), int(t), int(r), int(b)]
            m['notes'].append('ticked' if checked else 'not ticked')

        elif ftype == 'signature':
            p = _library_image(images_dir, raw)
            if p is not None:
                sig = ImageOps.contain(open_rgb(p), (bw, bh))
                canvas = Image.new('RGB', (bw, bh), 'white')
                canvas.paste(sig, ((bw - sig.width) // 2, (bh - sig.height) // 2))
                im.paste(ImageChops.multiply(im.crop((x, y, x + bw, y + bh)), canvas), (x, y))
                gt['source'] = p.name
                gt['text_bbox'] = [x, y, x + bw, y + bh]
            elif text:
                ink, alpha, used = _signature_layer(text, field, bw, bh, fill, rng)
                align, va = field.get('text_align', 'left'), field.get('vertical_align', 'middle')
                px = x + (max(0, (bw - ink.width) // 2) if align == 'center' else max(0, bw - ink.width) if align == 'right' else 0)
                py = y + (max(0, (bh - ink.height) // 2) if va == 'middle' else max(0, bh - ink.height) if va == 'bottom' else 0)
                im.paste(ink, (px, py), alpha)
                gt['source'] = 'generated'
                gt['text_bbox'] = [px, py, px + ink.width, py + ink.height]
                m['size'] = used
                m['notes'].append(f'generated signature, font {used}px (auto-fitted)')

        elif text:
            family, style = field.get('font_family', 'sans'), field.get('font_style', 'regular')
            align, va = field.get('text_align', 'left'), field.get('vertical_align', 'top')
            ink_box = None
            if int(field.get('comb') or 0) > 0:
                L = layout_comb(draw, text, field, bw, bh)
                # Shared baseline from the capital-letter height; each glyph centred in its own cell.
                cap = draw.textbbox((0, 0), 'H', font=L['font'])
                va = field.get('vertical_align') if field.get('vertical_align') in ('top', 'bottom') else 'middle'
                oy = (y + (bh - (cap[3] - cap[1])) / 2 - cap[1] if va == 'middle'
                      else y + bh * 0.1 - cap[1] if va == 'top' else y + bh * 0.9 - cap[3])
                gt['chars'] = []
                for ci, ch in enumerate(L['chars']):
                    cx0 = x + ci * L['cell']
                    if ch.strip():
                        gb = draw.textbbox((0, 0), ch, font=L['font'])
                        b = _draw_run(draw, cx0 + (L['cell'] - (gb[2] - gb[0])) / 2 - gb[0], oy, ch, L['font'], fill, jitter, family, style)
                        ink_box = _union(ink_box, b)
                    gt['chars'].append({'char': ch, 'box': [round(cx0), y, round(L['cell']), bh]})
                m['notes'].append(f"{L['n']} character boxes · {len(text)} characters")
            else:
                L = layout_text(draw, text, field, bw, bh)
                total = len(L['lines']) * L['line_h']
                sy = y + (max(0, (bh - total) // 2) if va == 'middle' else max(0, bh - total) if va == 'bottom' else 0)
                for n, line in enumerate(L['lines']):
                    lw_ = draw.textlength(line, font=L['font'])
                    tx = x + (max(0, (bw - lw_) // 2) if align == 'center' else max(0, bw - lw_) if align == 'right' else 0)
                    ink_box = _union(ink_box, _draw_run(draw, tx, sy + n * L['line_h'], line, L['font'], fill, jitter, family, style))
            gt['text_bbox'] = [int(v) for v in ink_box] if ink_box else None
            m.update(size=L['size'], line_h=L['line_h'])
            if L['overflow_w']:
                m['notes'].append(f"{L['overflow_w']}px too wide")
            if L['overflow_h']:
                m['notes'].append(f"{L['overflow_h']}px too tall")
            if L['dropped']:
                m['notes'].append(f"{L['dropped']} {'character(s)' if 'chars' in L else 'line(s)'} cut off")
            m['ok'] = not (L['overflow_w'] or L['overflow_h'] or L['dropped'])
            if L['size'] != int(field.get('font_size') or 20):
                m['notes'].append(f"shrunk to {L['size']}px")
        gt_fields.append(gt)
        metrics.append(m)

    truth = {'template': cfg.get('id'), 'template_name': cfg.get('name'), 'width': W, 'height': H, 'fields': gt_fields}
    if any(realism.get(k) for k in ('rotate', 'blur', 'noise', 'jpeg_min', 'tint')):
        im = apply_realism(im, truth, realism, rng)
    return im, truth, metrics


# ---------------------------------------------------------------- scan realism
PRESETS = {
    'none': {},
    'light': {'rotate': 0.6, 'blur': 0.5, 'noise': 4, 'jpeg_min': 85, 'tint': True},
    'medium': {'rotate': 1.5, 'blur': 0.9, 'noise': 8, 'jpeg_min': 70, 'tint': True, 'pen_ink': True},
    'heavy': {'rotate': 3.0, 'blur': 1.4, 'noise': 14, 'jpeg_min': 45, 'tint': True, 'pen_ink': True},
}


def realism_options(d):
    """Normalise realism settings from the UI: a preset plus optional numeric overrides."""
    d = d or {}
    out = dict(PRESETS.get(d.get('preset', 'none'), {}))
    for k, cast in (('rotate', float), ('blur', float), ('noise', float), ('jpeg_min', int)):
        if d.get(k) not in (None, ''):
            try:
                out[k] = cast(d[k])
            except (TypeError, ValueError):
                pass
    for k in ('tint', 'pen_ink'):
        if k in d:
            out[k] = bool(d[k])
    out['rotate'] = max(0.0, min(15.0, out.get('rotate', 0)))
    out['blur'] = max(0.0, min(5.0, out.get('blur', 0)))
    out['noise'] = max(0.0, min(60.0, out.get('noise', 0)))
    out['jpeg_min'] = max(0, min(95, out.get('jpeg_min', 0)))
    return out


def _rotate_point(px, py, cx, cy, a):
    ca, sa = math.cos(a), math.sin(a)
    return (cx + (px - cx) * ca + (py - cy) * sa, cy - (px - cx) * sa + (py - cy) * ca)


def _rotate_box(box, cx, cy, a):
    """box [x0,y0,x1,y1] → (polygon of 4 corners, axis-aligned bbox)."""
    x0, y0, x1, y1 = box
    pts = [_rotate_point(px, py, cx, cy, a) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [[round(p[0], 1), round(p[1], 1)] for p in pts], [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]


def apply_realism(im, truth, opts, rng):
    """Make the image look scanned/photographed; keeps ground-truth coordinates in sync."""
    W, H = im.size
    applied = {}
    paper = (rng.randint(246, 255), rng.randint(243, 253), rng.randint(232, 248)) if opts.get('tint') else (255, 255, 255)
    angle = rng.uniform(-opts.get('rotate', 0), opts.get('rotate', 0)) if opts.get('rotate') else 0.0
    arr = np.asarray(im).copy()  # OpenCV is several times faster than Pillow for these full-page operations
    if angle:
        m = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0)  # +angle = counter-clockwise, like PIL
        arr = cv2.warpAffine(arr, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
        a = math.radians(angle)
        for f in truth['fields']:
            x, y, w, h = f['box']
            f['polygon'], bb = _rotate_box([x, y, x + w, y + h], W / 2, H / 2, a)
            f['box'] = [bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1]]
            if f.get('text_bbox'):
                f['text_polygon'], f['text_bbox'] = _rotate_box(f['text_bbox'], W / 2, H / 2, a)
            for c in f.get('chars', []):
                cx, cy, cw, ch = c['box']
                c['polygon'], bb = _rotate_box([cx, cy, cx + cw, cy + ch], W / 2, H / 2, a)
                c['box'] = [bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1]]
        applied['rotation_deg'] = round(angle, 3)
    if opts.get('tint'):
        arr = cv2.multiply(arr, np.array(paper + (255,), dtype=np.float64) / 255.0)
        applied['paper'] = paper
    if opts.get('blur'):
        r = rng.uniform(opts['blur'] * 0.3, opts['blur'])
        arr = cv2.GaussianBlur(arr, (0, 0), sigmaX=max(0.1, r))
        applied['blur_radius'] = round(r, 2)
    if opts.get('noise'):
        nrng = np.random.default_rng(rng.randint(0, 2**31))
        noise = nrng.normal(0, opts['noise'], arr.shape[:2]).astype(np.int16)
        arr = np.clip(arr.astype(np.int16) + noise[..., None], 0, 255).astype(np.uint8)
        applied['noise_sigma'] = opts['noise']
    if opts.get('jpeg_min'):
        q = rng.randint(int(opts['jpeg_min']), 95)
        ok, enc = cv2.imencode('.jpg', arr[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, q])
        arr = cv2.imdecode(enc, cv2.IMREAD_COLOR)[:, :, ::-1]
        applied['jpeg_quality'] = q
    im = Image.fromarray(np.ascontiguousarray(arr))
    truth['realism'] = applied
    return im


def draw_annotations(im, truth):
    """Overlay ground-truth boxes (for checking alignment in the preview)."""
    im = im.copy()
    d = ImageDraw.Draw(im)
    lw = max(2, im.width // 600)
    for f in truth['fields']:
        poly = f.get('polygon')
        if poly:
            d.polygon([tuple(p) for p in poly], outline=(230, 120, 0), width=lw)
        else:
            x, y, w, h = f['box']
            d.rectangle([x, y, x + w, y + h], outline=(230, 120, 0), width=lw)
        if f.get('text_polygon'):
            d.polygon([tuple(p) for p in f['text_polygon']], outline=(220, 0, 90), width=lw)
        elif f.get('text_bbox'):
            d.rectangle(f['text_bbox'], outline=(220, 0, 90), width=lw)
        for c in f.get('chars', []):
            if c.get('polygon'):
                d.polygon([tuple(p) for p in c['polygon']], outline=(0, 150, 200), width=1)
            else:
                cx, cy, cw, ch = c['box']
                d.rectangle([cx, cy, cx + cw, cy + ch], outline=(0, 150, 200), width=1)
    return im


def fit_font_size(cfg, field, text, forms_dir, lo=6, hi=120):
    """Largest font size at which `text` fits the field box (exact layout, no shrinking)."""
    with Image.open(Path(forms_dir) / cfg['image']) as src:
        W, H = ImageOps.exif_transpose(src).size
    bw, bh = max(1, round(float(field['w']) * W)), max(1, round(float(field['h']) * H))
    draw = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    probe = dict(field, fit_mode='exact' if field.get('fit_mode') == 'shrink' else field.get('fit_mode', 'exact'))
    comb = int(field.get('comb') or 0) > 0

    def fits(s):
        L = layout_comb(draw, text, probe, bw, bh, s) if comb else layout_text(draw, text, probe, bw, bh, s)
        return not (L['overflow_w'] or L['overflow_h'] or L['dropped'])

    if not fits(lo):
        return lo
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo
