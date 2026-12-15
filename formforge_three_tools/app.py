from pathlib import Path
import base64
import io
import json
import re
import uuid

import fitz
import pandas as pd
from flask import Flask, jsonify, render_template, request, send_file
from PIL import Image

import detect as detector
from identifiers import synthetic
from jobs import get_job, start_job
from render import IMG_EXT, draw_annotations, field_value, fit_font_size, realism_options, render

BASE = Path(__file__).resolve().parent
STORE = BASE / 'storage'
FORMS, DATA, PHOTOS, OUT, CFG = (STORE / d for d in ('forms', 'data', 'photos', 'output', 'config'))
for p in (FORMS, DATA, PHOTOS, OUT, CFG):
    p.mkdir(parents=True, exist_ok=True)
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 150 * 1024 * 1024
DATAFILE, DATATYPE, DATANAME = DATA / 'active.bin', DATA / 'active.type', DATA / 'active.name'
PDF_SCALE = 2  # PDF pages are rendered at 2× (144 dpi)


def sid(s):
    return re.sub(r'[^A-Za-z0-9_-]+', '_', str(s)).strip('_')[:70] or 'template'


def configs():
    out = []
    for p in sorted(CFG.glob('*.json')):
        try:
            c = json.loads(p.read_text(encoding='utf-8'))
            if (FORMS / c['image']).exists():
                out.append(c)
        except Exception:
            pass
    return out


def load_cfg(template_id):
    p = CFG / (sid(template_id) + '.json')
    if not p.exists():
        raise LookupError('Select a valid saved template.')
    return json.loads(p.read_text(encoding='utf-8'))


_df_cache = {'key': None, 'df': None}


def get_df():
    """Active dataset, cached until the file changes (live preview calls this on every edit)."""
    if not DATAFILE.exists():
        raise ValueError('Upload CSV/Excel or generate synthetic data first.')
    key = (DATAFILE.stat().st_mtime_ns, DATAFILE.stat().st_size)
    if _df_cache['key'] != key:
        kind = DATATYPE.read_text(encoding='utf-8')
        df = read_csv_any(DATAFILE.read_bytes()) if kind == 'csv' else pd.read_excel(DATAFILE, dtype=str)
        _df_cache.update(key=key, df=df.fillna(''))
    return _df_cache['df']


def read_csv_any(raw):
    """CSV saved by Excel on Windows is usually cp1252, not UTF-8; try the common encodings."""
    for enc in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            return pd.read_csv(io.BytesIO(raw), dtype=str, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError('Could not detect the CSV text encoding. Save it as "CSV UTF-8".')


def data_info(df, name):
    return {'filename': name, 'rows': len(df), 'columns': list(map(str, df.columns)),
            'preview': df.head(5).astype(str).to_dict('records')}


def save_df(df, kind, name):
    if kind == 'excel':
        b = io.BytesIO()
        df.to_excel(b, index=False)
        DATAFILE.write_bytes(b.getvalue())
    else:
        DATAFILE.write_text(df.to_csv(index=False), encoding='utf-8')
        kind = 'csv'
    DATATYPE.write_text(kind, encoding='utf-8')
    DATANAME.write_text(name, encoding='utf-8')


def validate_fields(fields):
    for f in fields:
        try:
            x, y, w, h = [float(f[k]) for k in ('x', 'y', 'w', 'h')]
        except Exception:
            return 'Invalid field coordinates.'
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1.001 or y + h > 1.001:
            return 'A field is outside the form.'
        if f.get('comb') not in (None, ''):
            try:
                if not 0 <= int(f['comb']) <= 200:
                    raise ValueError
            except (TypeError, ValueError):
                return f"Character boxes for '{f.get('label', 'field')}' must be 0–200."
    return None


def image_response(im, quality=88):
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=quality)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------- pages
@app.get('/')
def home():
    return render_template('index.html')


# ---------------------------------------------------------------- templates
@app.post('/api/form-upload')
def form_upload():
    f = request.files.get('file')
    if not f:
        return jsonify(error='Choose an image or PDF.'), 400
    ext = Path(f.filename).suffix.lower()
    base = sid(Path(f.filename).stem) + '_' + uuid.uuid4().hex[:5]
    pages, dpi = [], 150
    if ext == '.pdf':
        pdf = FORMS / (base + '.pdf')
        f.save(pdf)
        dpi = 72 * PDF_SCALE
        try:
            doc = fitz.open(pdf)
            for i, page in enumerate(doc):
                pix = page.get_pixmap(matrix=fitz.Matrix(PDF_SCALE, PDF_SCALE), alpha=False)
                name = f'{base}_p{i + 1}.png'
                pix.save(FORMS / name)
                pages.append((i + 1, name, pix.width, pix.height))
            doc.close()
        except Exception as e:
            return jsonify(error=f'PDF error: {e}'), 400
    elif ext in IMG_EXT:
        name = base + ext
        f.save(FORMS / name)
        with Image.open(FORMS / name) as im:
            pages = [(1, name, im.width, im.height)]
            dpi = int(round((im.info.get('dpi') or (150, 150))[0])) or 150
    else:
        return jsonify(error='Use PNG, JPG, WEBP or PDF.'), 400
    made = []
    for page, name, w, h in pages:
        tid = f'{base}_page{page}'
        title = request.form.get('name') or Path(f.filename).stem
        cfg = {'id': tid, 'name': title + (f' - Page {page}' if len(pages) > 1 or ext == '.pdf' else ''),
               'image': name, 'width': w, 'height': h, 'page': page, 'source': base,
               'pdf': base + '.pdf' if ext == '.pdf' else None, 'dpi': dpi, 'fields': []}
        (CFG / (tid + '.json')).write_text(json.dumps(cfg, indent=2), encoding='utf-8')
        made.append(cfg)
    return jsonify(templates=made)


@app.get('/api/image/<path:name>')
def image_file(name):
    p = FORMS / Path(name).name
    return send_file(p) if p.exists() else (jsonify(error='Not found'), 404)


@app.get('/api/templates')
def template_list():
    return jsonify(configs())


@app.post('/api/template-save')
def template_save():
    d = request.get_json() or {}
    p = CFG / (sid(d.get('id', '')) + '.json')
    if not p.exists():
        return jsonify(error='Template not found.'), 404
    c = json.loads(p.read_text(encoding='utf-8'))
    fields = d.get('fields', [])
    err = validate_fields(fields)
    if err:
        return jsonify(error=err), 400
    c['name'] = d.get('name') or c['name']
    c['fields'] = fields
    p.write_text(json.dumps(c, indent=2), encoding='utf-8')
    return jsonify(ok=True)


@app.post('/api/template-delete')
def template_delete():
    p = CFG / (sid((request.get_json() or {}).get('id', '')) + '.json')
    if not p.exists():
        return jsonify(error='Template not found.'), 404
    p.unlink()
    return jsonify(ok=True)


@app.post('/api/detect')
def detect_fields():
    d = request.get_json() or {}
    try:
        cfg = load_cfg(d.get('template_id', ''))
    except LookupError as e:
        return jsonify(error=str(e)), 400
    pdf = FORMS / cfg['pdf'] if cfg.get('pdf') else None
    try:
        fields, info = detector.detect(FORMS / cfg['image'], pdf, cfg.get('page', 1), use_ocr=d.get('ocr', True))
    except Exception as e:
        return jsonify(error=f'Detection failed: {e}'), 500
    return jsonify(fields=fields, **info)


# ---------------------------------------------------------------- data and images
@app.get('/api/data')
def data_current():
    try:
        return jsonify(data_info(get_df(), DATANAME.read_text(encoding='utf-8') if DATANAME.exists() else 'data'))
    except Exception:
        return jsonify(rows=0, columns=[], preview=[], filename=None)


@app.post('/api/data-upload')
def data_upload():
    f = request.files.get('file')
    if not f:
        return jsonify(error='Choose CSV or Excel.'), 400
    ext = Path(f.filename).suffix.lower()
    raw = f.read()
    try:
        if ext == '.csv':
            df, kind = read_csv_any(raw).fillna(''), 'csv'
        elif ext in ('.xlsx', '.xls'):
            df, kind = pd.read_excel(io.BytesIO(raw), dtype=str).fillna(''), 'excel'
        else:
            return jsonify(error='Use CSV, XLSX or XLS.'), 400
    except Exception as e:
        return jsonify(error=f'Could not read file: {e}'), 400
    if df.empty:
        return jsonify(error='No data rows found.'), 400
    DATAFILE.write_bytes(raw)
    DATATYPE.write_text(kind, encoding='utf-8')
    DATANAME.write_text(f.filename, encoding='utf-8')
    return jsonify(data_info(df, f.filename))


@app.post('/api/data-synthetic')
def data_synthetic():
    d = request.get_json() or {}
    try:
        n = int(d.get('count', 1000))
        seed = int(d['seed']) if d.get('seed') not in (None, '') else None
    except Exception:
        return jsonify(error='Invalid count or seed.'), 400
    if not 1 <= n <= 10000:
        return jsonify(error='Choose 1 to 10,000 records.'), 400
    df = synthetic(n, seed)
    kind = d.get('format', 'csv')
    save_df(df, kind, f'synthetic_{n}.xlsx' if kind == 'excel' else f'synthetic_{n}.csv')
    return jsonify(data_info(df, DATANAME.read_text(encoding='utf-8')))


@app.post('/api/photo-upload')
def photo_upload():
    saved = []
    for f in request.files.getlist('files'):
        if Path(f.filename).suffix.lower() in IMG_EXT:
            name = Path(f.filename).name
            f.save(PHOTOS / name)
            saved.append(name)
    return jsonify(saved=saved, total=sum(1 for p in PHOTOS.iterdir() if p.suffix.lower() in IMG_EXT))


# ---------------------------------------------------------------- rendering
def _row(idx):
    """(row dict or None for label mode, total rows)."""
    try:
        df = get_df()
    except ValueError:
        return None, 0
    if idx is None or idx == '':
        return None, len(df)
    idx = int(idx)
    if not 0 <= idx < len(df):
        raise IndexError(f'Sample row must be between 1 and {len(df)}.')
    return df.iloc[idx].to_dict(), len(df)


@app.post('/api/live-render')
def live_render():
    """Render unsaved field settings for the live preview, with per-field fit metrics."""
    d = request.get_json() or {}
    try:
        cfg = load_cfg(d.get('template_id', ''))
        if isinstance(d.get('fields'), list):
            cfg['fields'] = d['fields']
        row, rows = _row(d.get('row'))
        im, truth, metrics = render(cfg, row or {}, int(d.get('row') or 0) + 1, PHOTOS, FORMS, label_mode=row is None, sample_unmapped=True)
    except (LookupError, IndexError, ValueError) as e:
        return jsonify(error=str(e)), 400
    values = [(field_value(f, row)[0] if row is not None else None) for f in cfg['fields']]
    return jsonify(image=image_response(im), width=im.width, height=im.height, rows=rows,
                   label_mode=row is None, metrics=metrics, values=values)


@app.post('/api/fit-size')
def fit_size():
    d = request.get_json() or {}
    try:
        cfg = load_cfg(d.get('template_id', ''))
        field = d['field']
        row, _ = _row(d.get('row'))
    except (LookupError, IndexError, KeyError, ValueError) as e:
        return jsonify(error=str(e)), 400
    text = field_value(field, row)[0] if row is not None else (field.get('label') or 'Sample')
    return jsonify(size=fit_font_size(cfg, field, text or 'Sample', FORMS))


@app.post('/api/preview')
def preview():
    d = request.get_json() or {}
    try:
        cfg = load_cfg(d.get('template_id', ''))
        df = get_df()
        idx = int(d.get('row', 0))
        if not 0 <= idx < len(df):
            return jsonify(error=f'Sample row must be between 1 and {len(df)}.'), 400
        realism = realism_options(d.get('realism')) if d.get('apply_realism') else {}
        im, truth, metrics = render(cfg, df.iloc[idx].to_dict(), idx + 1, PHOTOS, FORMS, realism, seed=d.get('seed', 0))
        if d.get('annotations'):
            im = draw_annotations(im, truth)
        im.save(OUT / 'preview.jpg', quality=92)
        problems = [f"{cfg['fields'][m['index']].get('label', 'field')}: {', '.join(m['notes'])}" for m in metrics if not m.get('ok', True)]
        return jsonify(url='/api/preview-image', rows=len(df), row=idx + 1, width=cfg['width'], height=cfg['height'],
                       truth=truth, problems=problems)
    except (LookupError, ValueError) as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f'Preview failed: {e}'), 400


@app.get('/api/preview-image')
def preview_image():
    return send_file(OUT / 'preview.jpg')


# ---------------------------------------------------------------- generation jobs
@app.post('/api/generate')
def generate():
    d = request.get_json() or {}
    try:
        df = get_df()
    except Exception as e:
        return jsonify(error=str(e)), 400
    ids = d.get('template_ids', [])
    cs = [c for c in configs() if c['id'] in ids]
    if not cs:
        return jsonify(error='Save/select at least one template.'), 400
    warnings = []
    for c in cs:
        for f in c['fields']:
            cols = f.get('columns') or ([f['column']] if f.get('column') else [])
            missing = [col for col in cols if col not in df.columns]
            if missing:
                return jsonify(error=f"Field '{f.get('label', 'field')}' uses column(s) not in the data: {', '.join(missing)}."), 400
            if not cols and f.get('type') != 'photo':
                warnings.append(f"{c['name']} / {f.get('label', 'field')} is not mapped and will be left blank.")
    opts = {'mode': d.get('mode', 'cycle'), 'format': d.get('format', 'jpg'), 'ground_truth': d.get('ground_truth', True),
            'realism': realism_options(d.get('realism')), 'seed': d.get('seed') or 0}
    job = start_job(df, cs, opts, OUT, FORMS, PHOTOS)
    job.warnings = warnings
    return jsonify(job.to_dict())


@app.get('/api/jobs/<job_id>')
def job_status(job_id):
    job = get_job(job_id)
    return jsonify(job.to_dict()) if job else (jsonify(error='Job not found (the server may have restarted).'), 404)


@app.post('/api/jobs/<job_id>/cancel')
def job_cancel(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify(error='Job not found.'), 404
    job.cancel()
    return jsonify(job.to_dict())


@app.post('/api/jobs/<job_id>/resume')
def job_resume(job_id):
    job = get_job(job_id)
    if not job:
        return jsonify(error='Job not found.'), 404
    if job.status not in ('cancelled', 'error'):
        return jsonify(error=f'Job is {job.status}.'), 400
    job.start()
    return jsonify(job.to_dict())


@app.get('/api/download/<path:name>')
def download(name):
    p = OUT / Path(name).name
    if p.is_file() and p.suffix == '.zip':
        return send_file(p, as_attachment=True, download_name=p.name)
    parts = name.split('/')
    if len(parts) == 2 and parts[1] in ('manifest.csv', 'annotations.jsonl'):
        f = OUT / sid(parts[0]) / parts[1]
        if f.exists():
            return send_file(f, as_attachment=True, download_name=f'{sid(parts[0])}_{parts[1]}')
    return jsonify(error='File not found.'), 404


if __name__ == '__main__':
    import os
    # Not 5000: on macOS 12+ AirPlay Receiver already listens on port 5000.
    port = int(os.environ.get('PORT', 5050))
    print(f'FormForge Studio: http://127.0.0.1:{port}')
    app.run(host='127.0.0.1', port=port, debug=False, threaded=True)
