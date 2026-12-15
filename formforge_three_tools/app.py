from pathlib import Path
import io, json, random, re, uuid, zipfile
import pandas as pd
import fitz
from faker import Faker
from flask import Flask, jsonify, render_template, request, send_file
from PIL import Image, ImageDraw, ImageFont, ImageOps

BASE=Path(__file__).resolve().parent
STORE=BASE/'storage'; FORMS=STORE/'forms'; DATA=STORE/'data'; PHOTOS=STORE/'photos'; OUT=STORE/'output'; CFG=STORE/'config'
for p in (FORMS,DATA,PHOTOS,OUT,CFG): p.mkdir(parents=True,exist_ok=True)
app=Flask(__name__); app.config['MAX_CONTENT_LENGTH']=150*1024*1024
fake=Faker('en_IN'); DATAFILE=DATA/'active.bin'; DATATYPE=DATA/'active.type'; DATANAME=DATA/'active.name'
IMG={'.png','.jpg','.jpeg','.webp'}
def sid(s): return re.sub(r'[^A-Za-z0-9_-]+','_',str(s)).strip('_')[:70] or 'template'
def font_path(family='sans', style='regular'):
    """Return the font file used for a family/style on Linux or Windows, or None."""
    family = str(family or 'sans').lower()
    style = str(style or 'regular').lower()
    bold = 'bold' in style
    italic = 'italic' in style

    if family in ('serif', 'times'):
        linux_name = 'DejaVuSerif'
        windows_names = {
            (False, False): 'times.ttf',
            (True, False): 'timesbd.ttf',
            (False, True): 'timesi.ttf',
            (True, True): 'timesbi.ttf',
        }
    elif family in ('mono', 'monospace'):
        linux_name = 'DejaVuSansMono'
        windows_names = {
            (False, False): 'consola.ttf',
            (True, False): 'consolab.ttf',
            (False, True): 'consolai.ttf',
            (True, True): 'consolaz.ttf',
        }
    else:
        linux_name = 'DejaVuSans'
        windows_names = {
            (False, False): 'arial.ttf',
            (True, False): 'arialbd.ttf',
            (False, True): 'ariali.ttf',
            (True, True): 'arialbi.ttf',
        }

    suffix = '-BoldOblique' if bold and italic else (
        '-Bold' if bold else ('-Oblique' if italic else '')
    )
    candidates = [
        f'/usr/share/fonts/truetype/dejavu/{linux_name}{suffix}.ttf',
        f'/usr/share/fonts/truetype/dejavu/{linux_name}.ttf',
        str(Path('C:/Windows/Fonts') / windows_names[(bold, italic)]),
        str(Path('C:/Windows/Fonts') / 'arial.ttf'),
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None

def font(size, family='sans', style='regular'):
    """Load the font used for rendering; size is in original-image pixels."""
    path = font_path(family, style)
    if path:
        try:
            return ImageFont.truetype(path, max(6, int(size)))
        except OSError:
            pass
    return ImageFont.load_default()

def configs():
    out=[]
    for p in sorted(CFG.glob('*.json')):
        try:
            c=json.loads(p.read_text());
            if (FORMS/c['image']).exists():out.append(c)
        except Exception:pass
    return out
def get_df():
    if not DATAFILE.exists():raise ValueError('Upload CSV/Excel or generate synthetic data first.')
    kind=DATATYPE.read_text()
    return (pd.read_csv(DATAFILE,dtype=str).fillna('') if kind=='csv' else pd.read_excel(DATAFILE,dtype=str).fillna(''))
def synthetic(n,seed=None):
    if seed is not None:Faker.seed(seed);random.seed(seed)
    rows=[]
    for i in range(1,n+1):
        dob=fake.date_of_birth(minimum_age=18,maximum_age=75)
        rows.append({'ID':f'TEST-{i:05d}','NAME':fake.name(),'DOB':dob.strftime('%d-%m-%Y'),'GENDER':random.choice(['Male','Female']),'ADDRESS':fake.address().replace('\n',', '),'PHONE':fake.numerify('9#########'),'EMAIL':fake.email(),'CITY':fake.city(),'STATE':fake.state(),'PINCODE':fake.postcode(),'PHOTO':''})
    return pd.DataFrame(rows)
def save_df(df,kind,name):
    if kind=='excel':
        b=io.BytesIO();df.to_excel(b,index=False);DATAFILE.write_bytes(b.getvalue())
    else:DATAFILE.write_text(df.to_csv(index=False),encoding='utf-8');kind='csv'
    DATATYPE.write_text(kind);DATANAME.write_text(name)
def placeholder(seed,size=(420,520)):
    r=random.Random(seed);w,h=size;im=Image.new('RGB',size,(230,234,239));d=ImageDraw.Draw(im)
    skin=r.choice([(190,133,98),(216,163,125),(145,93,69),(232,187,151)]);hair=r.choice([(35,28,25),(65,42,30),(25,25,28)]);shirt=r.choice([(48,85,125),(83,115,91),(130,75,75)])
    d.ellipse((55,315,365,610),fill=shirt);d.rectangle((175,270,245,370),fill=skin);d.ellipse((105,65,315,330),fill=skin);d.pieslice((95,35,325,285),180,360,fill=hair)
    for x in (160,250):d.ellipse((x-8,181,x+8,197),fill=(30,30,30))
    d.arc((170,245,250,290),10,170,fill=(120,55,55),width=5);return im
def render(cfg, row, outfile, index):
    with Image.open(FORMS/cfg['image']) as src:
        im = ImageOps.exif_transpose(src).convert('RGB')
    draw = ImageDraw.Draw(im)
    width, height = im.size
    photos = sorted(p for p in PHOTOS.iterdir() if p.suffix.lower() in IMG)

    for field in cfg.get('fields', []):
        field_type = field.get('type', 'text')
        columns = field.get('columns') or ([field.get('column')] if field.get('column') else [])
        values = [str(row.get(column, '') or '').strip() for column in columns if column]
        separator = field.get('separator', ' ')
        value = separator.join(item for item in values if item).strip()
        if not columns and field_type != 'photo':
            continue

        x = round(float(field['x']) * width)
        y = round(float(field['y']) * height)
        box_width = max(1, round(float(field['w']) * width))
        box_height = max(1, round(float(field['h']) * height))

        if field_type == 'photo':
            photo_path = PHOTOS / Path(value).name if value else None
            if photo_path is None or not photo_path.exists():
                photo_path = photos[(index - 1) % len(photos)] if photos else None
            if photo_path and photo_path.exists():
                with Image.open(photo_path) as source:
                    photo = ImageOps.exif_transpose(source).convert('RGB')
            else:
                photo = placeholder(index)
            im.paste(ImageOps.fit(photo, (box_width, box_height)), (x, y))
            continue
        if not value:
            continue

        size = max(6, min(200, int(field.get('font_size', 20))))
        family = field.get('font_family', 'sans')
        style = field.get('font_style', 'regular')
        text_font = font(size, family, style)
        fit_mode = field.get('fit_mode', 'exact')
        multiline = bool(field.get('multiline')) or field_type == 'address' or fit_mode == 'wrap'

        def text_width(text):
            return draw.textbbox((0, 0), text, font=text_font)[2]

        # Wrap text into the selected field area when multiline is enabled.
        lines = []
        if multiline:
            for paragraph in value.splitlines() or [value]:
                current = ''
                for word in paragraph.split():
                    candidate = (current + ' ' + word).strip()
                    if not current or text_width(candidate) <= box_width:
                        current = candidate
                    else:
                        lines.append(current)
                        current = word
                if current:
                    lines.append(current)
        else:
            lines = [value]
            if fit_mode == 'shrink':
                while size > 6 and text_width(value) > box_width:
                    size -= 1
                    text_font = font(size, family, style)

        line_height = max(size + 3, int(size * 1.25))
        max_lines = max(1, box_height // line_height)
        if len(lines) > max_lines and fit_mode == 'shrink':
            while size > 6 and len(lines) > max(1, box_height // max(size + 3, int(size * 1.25))):
                size -= 1
                text_font = font(size, family, style)
                line_height = max(size + 3, int(size * 1.25))
                if multiline:
                    lines = []
                    for paragraph in value.splitlines() or [value]:
                        current = ''
                        for word in paragraph.split():
                            candidate = (current + ' ' + word).strip()
                            if not current or draw.textbbox((0, 0), candidate, font=text_font)[2] <= box_width:
                                current = candidate
                            else:
                                lines.append(current); current = word
                        if current: lines.append(current)
            max_lines = max(1, box_height // line_height)

        lines = lines[:max_lines]
        total_height = len(lines) * line_height
        vertical = field.get('vertical_align', 'top')
        if vertical == 'middle':
            start_y = y + max(0, (box_height - total_height) // 2)
        elif vertical == 'bottom':
            start_y = y + max(0, box_height - total_height)
        else:
            start_y = y
        align = field.get('text_align', 'left')
        fill = field.get('text_color', '#141414')
        try:
            for line_number, line in enumerate(lines):
                line_w = draw.textbbox((0, 0), line, font=text_font)[2]
                if align == 'center':
                    text_x = x + max(0, (box_width - line_w) // 2)
                elif align == 'right':
                    text_x = x + max(0, box_width - line_w)
                else:
                    text_x = x
                draw.text((text_x, start_y + line_number * line_height), line, fill=fill, font=text_font)
        except Exception:
            # A malformed color setting should not abort an entire batch.
            draw.text((x, start_y), value, fill=(20, 20, 20), font=text_font)

    outfile.parent.mkdir(parents=True, exist_ok=True)
    im.save(outfile, quality=96, subsampling=0)

@app.get('/')
def home():return render_template('index.html')
@app.post('/api/form-upload')
def form_upload():
    f=request.files.get('file')
    if not f:return jsonify(error='Choose an image or PDF.'),400
    ext=Path(f.filename).suffix.lower();base=sid(Path(f.filename).stem)+'_'+uuid.uuid4().hex[:5];pages=[]
    if ext=='.pdf':
        pdf=FORMS/(base+'.pdf');f.save(pdf)
        try:
            doc=fitz.open(pdf)
            for i,page in enumerate(doc):
                pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False);name=f'{base}_p{i+1}.png';pix.save(FORMS/name);pages.append((i+1,name,pix.width,pix.height))
            doc.close()
        except Exception as e:return jsonify(error=f'PDF error: {e}'),400
    elif ext in IMG:
        name=base+ext;f.save(FORMS/name)
        with Image.open(FORMS/name) as im:pages=[(1,name,im.width,im.height)]
    else:return jsonify(error='Use PNG, JPG, WEBP or PDF.'),400
    made=[]
    for page,name,w,h in pages:
        tid=f'{base}_page{page}';cfg={'id':tid,'name':request.form.get('name') or Path(f.filename).stem+f' - Page {page}','image':name,'width':w,'height':h,'page':page,'fields':[]}
        (CFG/(tid+'.json')).write_text(json.dumps(cfg,indent=2));made.append(cfg)
    return jsonify(templates=made)
@app.get('/api/image/<path:name>')
def image_file(name):
    p=FORMS/Path(name).name
    return send_file(p) if p.exists() else (jsonify(error='Not found'),404)
@app.get('/api/font/<family>/<style>')
def font_file(family, style):
    """Serve the exact font file the renderer uses, so the browser live preview matches output."""
    path = font_path(family, style)
    if not path:
        return jsonify(error='Font not available.'), 404
    return send_file(path, mimetype='font/ttf', max_age=86400)
@app.get('/api/templates')
def template_list():return jsonify(configs())
@app.post('/api/template-save')
def template_save():
    d=request.get_json();tid=sid(d.get('id',''));p=CFG/(tid+'.json')
    if not p.exists():return jsonify(error='Template not found.'),404
    c=json.loads(p.read_text());c['name']=d.get('name',c['name']);fields=d.get('fields',[])
    for f in fields:
        try:x,y,w,h=[float(f[k]) for k in ('x','y','w','h')]
        except Exception:return jsonify(error='Invalid field coordinates.'),400
        if x<0 or y<0 or w<=0 or h<=0 or x+w>1.001 or y+h>1.001:return jsonify(error='A field is outside the form.'),400
    c['fields']=fields;p.write_text(json.dumps(c,indent=2));return jsonify(ok=True)
@app.post('/api/data-upload')
def data_upload():
    f=request.files.get('file')
    if not f:return jsonify(error='Choose CSV or Excel.'),400
    ext=Path(f.filename).suffix.lower();raw=f.read()
    try:
        if ext=='.csv':df=pd.read_csv(io.BytesIO(raw),dtype=str).fillna('');kind='csv'
        elif ext in ('.xlsx','.xls'):df=pd.read_excel(io.BytesIO(raw),dtype=str).fillna('');kind='excel'
        else:return jsonify(error='Use CSV, XLSX or XLS.'),400
    except Exception as e:return jsonify(error=f'Could not read file: {e}'),400
    if df.empty:return jsonify(error='No data rows found.'),400
    DATAFILE.write_bytes(raw);DATATYPE.write_text(kind);DATANAME.write_text(f.filename)
    return jsonify(filename=f.filename,rows=len(df),columns=list(map(str,df.columns)),preview=df.head(5).astype(str).to_dict('records'))
@app.post('/api/data-synthetic')
def data_synthetic():
    d=request.get_json();
    try:n=int(d.get('count',1000));seed=int(d['seed']) if d.get('seed') not in (None,'') else None
    except Exception:return jsonify(error='Invalid count or seed.'),400
    if not 1<=n<=10000:return jsonify(error='Choose 1 to 10,000 records.'),400
    df=synthetic(n,seed);kind=d.get('format','csv');save_df(df,kind,f'synthetic_{n}.xlsx' if kind=='excel' else f'synthetic_{n}.csv')
    return jsonify(filename=DATANAME.read_text(),rows=len(df),columns=list(df.columns),preview=df.head(5).astype(str).to_dict('records'))
@app.post('/api/photo-upload')
def photo_upload():
    saved=[]
    for f in request.files.getlist('files'):
        if Path(f.filename).suffix.lower() in IMG:
            name=Path(f.filename).name;f.save(PHOTOS/name);saved.append(name)
    return jsonify(saved=saved)
@app.post('/api/preview')
def preview():
    d = request.get_json() or {}
    tid = sid(d.get('template_id', ''))
    config_path = CFG / (tid + '.json')
    if not config_path.exists():
        return jsonify(error='Select a valid saved template.'), 400
    try:
        cfg = json.loads(config_path.read_text())
        df = get_df()
        idx = int(d.get('row', 0))
        if idx < 0 or idx >= len(df):
            return jsonify(error=f'Sample row must be between 1 and {len(df)}.'), 400
        out = OUT / 'preview.jpg'
        render(cfg, df.iloc[idx].to_dict(), out, idx + 1)
        return jsonify(url='/api/preview-image', rows=len(df), row=idx + 1, width=cfg['width'], height=cfg['height'])
    except Exception as e:
        return jsonify(error=f'Preview failed: {e}'), 400
@app.get('/api/preview-image')
def preview_image():return send_file(OUT/'preview.jpg')
@app.post('/api/generate')
def generate():
    try:df=get_df()
    except Exception as e:return jsonify(error=str(e)),400
    ids=request.get_json().get('template_ids',[])
    cs=[c for c in configs() if c['id'] in ids]
    if not cs:return jsonify(error='Save/select at least one template.'),400
    for c in cs:
        for field in c['fields']:
            mapped = field.get('columns') or ([field.get('column')] if field.get('column') else [])
            if field.get('type') == 'photo' and not mapped:
                continue
            if not mapped or any(column not in df.columns for column in mapped):
                return jsonify(error=f"Map field '{field.get('label', 'Unnamed field')}' to one or more valid columns."), 400
    run=uuid.uuid4().hex[:8];dest=OUT/run;manifest=[]
    try:
        for i,(_,row) in enumerate(df.iterrows(),1):
            c=cs[(i-1)%len(cs)];p=dest/c['id']/f'form_{i:05d}.jpg';render(c,row.to_dict(),p,i);manifest.append({'record':i,'template':c['name'],'file':str(p.relative_to(BASE))})
    except Exception as e:return jsonify(error=f'Generation failed: {e}'),500
    pd.DataFrame(manifest).to_csv(dest/'manifest.csv',index=False)
    zp=OUT/f'forms_{run}.zip'
    with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED) as z:
        for p in dest.rglob('*'):
            if p.is_file():z.write(p,p.relative_to(dest))
    return jsonify(count=len(df),zip=f'/api/download/{zp.name}',manifest=f'/api/download/{run}/manifest.csv')
@app.get('/api/download/<path:name>')
def download(name):
    p=OUT/Path(name).name
    if p.exists():return send_file(p,as_attachment=True,download_name=p.name)
    run=sid(name.split('/')[0]);m=OUT/run/'manifest.csv'
    if m.exists():return send_file(m,as_attachment=True,download_name='manifest.csv')
    return jsonify(error='File not found.'),404
if __name__=='__main__':
    print('FormForge All-in-One: http://127.0.0.1:5000');app.run(host='127.0.0.1',port=5000,debug=False)
