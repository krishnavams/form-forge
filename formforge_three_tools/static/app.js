/* FormForge Studio front end. Three tools share one template/data/image store on the server. */
'use strict';
const $ = id => document.getElementById(id);
let templates = [], columns = [], rows = 0, preview = [];
let selectedIds = new Set(), selectionInitialized = false;

function msg(id, text, err = false) { const e = $(id); e.textContent = text; e.style.color = err ? '#b33' : '#657386'; }
async function api(url, body) {
  const r = await fetch(url, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `Request failed (${r.status})`);
  return d;
}
function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e[k] = v; else if (k in e && typeof v !== 'string') e[k] = v; else e.setAttribute(k, v);
  }
  kids.flat().forEach(k => k != null && e.append(k));
  return e;
}
function select(options, value, onchange) {
  const s = el('select');
  options.forEach(([v, l]) => s.append(el('option', { value: v, text: l })));
  s.value = value ?? options[0][0]; s.onchange = () => onchange(s.value);
  return s;
}
function columnSelect(value, placeholder, onchange) {
  return select([['', placeholder], ...columns.map(c => [c, c])], value || '', onchange);
}
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/* ================================================================ navigation */
const SCREENS = { coordinates: 'coordinatesTool', templates: 'templatesTool', bulk: 'bulkTool' };
function showDashboard() { document.querySelectorAll('.tool-screen').forEach(x => x.classList.add('hidden')); $('dashboard').classList.remove('hidden'); managerUI(); }
function openTool(name) {
  $('dashboard').classList.add('hidden');
  document.querySelectorAll('.tool-screen').forEach(x => x.classList.add('hidden'));
  $(SCREENS[name]).classList.remove('hidden');
  if (name === 'templates') managerUI();
  if (name === 'bulk') go(2);
}
function go(n) {
  [2, 3, 4, 5].forEach(i => $('step' + i).classList.toggle('hidden', i !== n));
  document.querySelectorAll('.steps button').forEach(b => b.classList.toggle('active', +b.dataset.step === n));
  if (n === 3) mappingUI();
  if (n === 4) previewUI();
  if (n === 5) summaryUI();
}
document.querySelectorAll('[data-open]').forEach(b => b.onclick = () => openTool(b.dataset.open));
document.querySelectorAll('[data-home]').forEach(b => b.onclick = showDashboard);
$('homeButton').onclick = showDashboard;
document.querySelectorAll('.steps button').forEach(b => b.onclick = () => go(+b.dataset.step));
document.querySelectorAll('[data-next]').forEach(b => b.onclick = () => go(+b.dataset.next));

async function refresh() { templates = await api('/api/templates'); managerUI(); }
function selectedTemplateIds() { return [...document.querySelectorAll('[data-template-check]:checked')].map(x => x.value); }

/* ================================================================ Tool 1: Coordinate Picker */
let active = null, fields = [], suggestions = [], start = null, box = null, scale = 1;

function pointer(e) {
  const r = $('formImage').getBoundingClientRect();
  return { x: clamp((e.clientX - r.left) / r.width, 0, 1), y: clamp((e.clientY - r.top) / r.height, 0, 1) };
}
// Text drawn at the field's font size, scaled to how large the form is currently displayed.
function sampleText(text, size) {
  const im = $('formImage'), k = im.naturalWidth ? im.clientWidth / im.naturalWidth : 1;
  return el('div', { class: 'sample', text, style: `font-size:${Math.max(1, (size || 20) * k)}px` });
}
function fieldBox(f, cls) {
  const d = el('div', { class: `fieldbox ${cls || ''} ${f.type === 'photo' ? 'photo' : ''} ${f.type === 'signature' ? 'signature' : ''} ${f.type === 'checkbox' ? 'checkbox' : ''}` });
  Object.assign(d.style, { left: f.x * 100 + '%', top: f.y * 100 + '%', width: f.w * 100 + '%', height: f.h * 100 + '%' });
  if (+f.comb > 0) { d.style.backgroundImage = 'linear-gradient(to right, transparent calc(100% - 1px), currentColor 0)'; d.style.backgroundSize = `${100 / f.comb}% 100%`; }
  d.append(el('span', { text: f.label + (+f.comb > 0 ? ` [${f.comb}]` : '') }));
  if (!['photo', 'checkbox'].includes(f.type) && !(+f.comb > 0) && cls !== 'suggestion') d.append(sampleText(f.label, f.font_size));
  return d;
}
function paint() {
  const o = $('overlay'); o.innerHTML = '';
  fields.forEach(f => o.append(fieldBox(f)));
  suggestions.forEach((s, i) => {
    const d = fieldBox(s, 'suggestion'); d.title = `${s.label} (${s.type}) — click to accept`;
    d.onclick = e => { e.stopPropagation(); fields.push(toField(s)); suggestions.splice(i, 1); suggestUI(); paint(); };
    o.append(d);
  });
  if (box) { const d = fieldBox({ ...box, type: $('fieldType').value, label: $('fieldLabel').value.trim() || 'New field', font_size: +$('fontSize').value, comb: +$('combCount').value }); o.append(d); }
  fieldList();
}
const TYPES = [['name', 'Name / text'], ['dob', 'Date of birth'], ['address', 'Address'], ['gender', 'Gender'], ['phone', 'Phone'], ['email', 'Email'], ['other', 'Other text'], ['photo', 'Photo'], ['signature', 'Signature'], ['checkbox', 'Checkbox']];
function fieldList() {
  const list = $('fields'); list.innerHTML = '';
  const im = $('formImage');
  fields.forEach((f, i) => {
    const px = v => Math.round(v);
    const coords = el('small', { text: `X ${px(f.x * im.naturalWidth)} · Y ${px(f.y * im.naturalHeight)} · ${px(f.w * im.naturalWidth)}×${px(f.h * im.naturalHeight)}px` });
    const label = el('input', { value: f.label, title: 'Label' });
    label.oninput = () => { f.label = label.value; }; label.onchange = paint; // repaint on commit so typing keeps focus
    const type = select(TYPES, f.type, v => { f.type = v; paint(); });
    const comb = el('input', { type: 'number', min: 0, max: 200, value: f.comb || 0, title: 'Character boxes (0 = normal text)', onchange: () => { f.comb = +comb.value || 0; paint(); } });
    const del = el('button', { text: '✕', title: 'Delete field', onclick: () => { fields.splice(i, 1); paint(); } });
    list.append(el('div', { class: 'fieldrow' }, el('div', { class: 'fieldrow-main' }, label, type, comb, del), coords));
  });
}
$('overlay').onpointerdown = e => {
  if (!active || e.target.closest('.suggestion')) return;
  start = pointer(e); box = { x: start.x, y: start.y, w: 0, h: 0 }; $('overlay').setPointerCapture(e.pointerId); paint();
};
$('overlay').onpointermove = e => {
  if (!start) return;
  const p = pointer(e);
  box = { x: Math.min(p.x, start.x), y: Math.min(p.y, start.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y) };
  const im = $('formImage'), x = Math.round(box.x * im.naturalWidth), y = Math.round(box.y * im.naturalHeight), w = Math.round(box.w * im.naturalWidth), h = Math.round(box.h * im.naturalHeight);
  $('coords').innerHTML = `Start X <b>${x}</b> · Start Y <b>${y}</b><br>End X <b>${x + w}</b> · End Y <b>${y + h}</b><br>Width <b>${w}px</b> · Height <b>${h}px</b>`;
  paint();
};
$('overlay').onpointerup = () => {
  if (!start) return; start = null;
  if (box.w < .003 || box.h < .003) { box = null; paint(); return; }
  const type = $('fieldType').value;
  fields.push({ ...box, type, label: $('fieldLabel').value.trim() || type, font_size: +$('fontSize').value || 20, comb: +$('combCount').value || 0, column: '' });
  box = null; paint();
};
['fontSize', 'fieldLabel', 'combCount', 'fieldType'].forEach(id => $(id).addEventListener('input', () => active && box && paint()));

function toField(s) {
  const f = { x: s.x, y: s.y, w: s.w, h: s.h, type: s.type, label: s.label, column: '' };
  ['comb', 'check_value', 'font_size', 'multiline'].forEach(k => { if (s[k] !== undefined) f[k] = s[k]; });
  if (s.type === 'signature') f.font_size = 60;
  if (s.type === 'checkbox') f.mark = 'tick';
  return f;
}
function suggestUI() { $('suggestActions').classList.toggle('hidden', !suggestions.length); }
async function load(id) {
  active = templates.find(t => t.id === id); if (!active) return;
  fields = JSON.parse(JSON.stringify(active.fields || [])); suggestions = []; suggestUI();
  const im = new Image();
  im.onload = () => {
    $('empty').classList.add('hidden'); $('stage').classList.remove('hidden');
    $('formImage').src = im.src; $('dimensions').textContent = `${im.naturalWidth} × ${im.naturalHeight} px`;
    scale = Math.min(1, ($('stage').parentElement.clientWidth - 40) / im.naturalWidth);
    $('formImage').style.width = scale * im.naturalWidth + 'px'; paint();
  };
  im.src = '/api/image/' + encodeURIComponent(active.image) + '?v=' + Date.now();
  $('formName').value = active.name; $('saveTemplate').disabled = false; $('detectFields').disabled = false;
  pageTabs();
}
function pageTabs() {
  const box = $('pageTabs'); box.innerHTML = '';
  const src = active.source || active.id.replace(/_page\d+$/, '');
  const pages = templates.filter(t => (t.source || t.id.replace(/_page\d+$/, '')) === src).sort((a, b) => (a.page || 1) - (b.page || 1));
  if (pages.length < 2) return;
  box.append(el('small', { text: 'Pages: ' }));
  pages.forEach(t => box.append(el('button', { class: t.id === active.id ? 'active' : '', text: String(t.page), title: t.name, onclick: () => load(t.id) })));
}
$('uploadForm').onclick = async () => {
  const f = $('formFile').files[0]; if (!f) return msg('formStatus', 'Choose a form image or PDF.', true);
  const fd = new FormData(); fd.append('file', f); fd.append('name', $('formName').value || f.name.replace(/\.[^.]+$/, ''));
  const r = await fetch('/api/form-upload', { method: 'POST', body: fd }), d = await r.json();
  if (!r.ok) return msg('formStatus', d.error, true);
  await refresh(); load(d.templates[0].id);
  msg('formStatus', d.templates.length > 1 ? `Loaded ${d.templates.length} pages. Switch pages with the buttons above.` : 'Form loaded. Detect fields or draw them.');
};
$('detectFields').onclick = async () => {
  if (!active) return;
  msg('detectStatus', 'Detecting fields…'); $('detectFields').disabled = true;
  try {
    const d = await api('/api/detect', { template_id: active.id, ocr: $('useOcr').checked });
    // Skip suggestions that overlap fields you already have.
    const overlaps = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)) > 0.5 * Math.min(a.w * a.h, b.w * b.h);
    suggestions = d.fields.filter(s => !fields.some(f => overlaps(f, s)));
    const src = { 'pdf-fields': 'fillable PDF fields', 'pdf-text': 'PDF text', ocr: 'OCR', none: 'no labels' }[d.labels_from];
    msg('detectStatus', `${d.fields.length} field(s) found · labels from ${src}` + (d.ocr_unavailable ? ' (install rapidocr-onnxruntime for OCR labels)' : '') + (suggestions.length < d.fields.length ? ` · ${d.fields.length - suggestions.length} already present` : ''));
    suggestUI(); paint();
  } catch (e) { msg('detectStatus', e.message, true); }
  $('detectFields').disabled = false;
};
$('acceptAll').onclick = () => { fields.push(...suggestions.map(toField)); suggestions = []; suggestUI(); paint(); msg('detectStatus', 'Suggestions accepted. Review labels and types, then save.'); };
$('clearSuggestions').onclick = () => { suggestions = []; suggestUI(); paint(); };
$('saveTemplate').onclick = async () => {
  try {
    await api('/api/template-save', { id: active.id, name: $('formName').value || active.name, fields });
    msg('formStatus', 'Template saved.'); await refresh(); active = templates.find(t => t.id === active.id);
  } catch (e) { msg('formStatus', e.message, true); }
};
function zoom(f) { if (!active) return; const im = $('formImage'); scale = clamp(scale * f, .2, 4); im.style.width = im.naturalWidth * scale + 'px'; paint(); }
$('zoomIn').onclick = () => zoom(1.2); $('zoomOut').onclick = () => zoom(1 / 1.2); $('zoomFit').onclick = () => active && load(active.id);

/* ================================================================ Tool 2: Template Manager */
function managerUI() {
  const lib = $('managerTemplates'); if (!lib) return; lib.innerHTML = '';
  if (!templates.length) { lib.innerHTML = '<p class="empty-state">No saved templates yet. Create one in the Coordinate Picker.</p>'; return; }
  templates.forEach(t => {
    const edit = el('button', { class: 'secondary', text: 'Edit fields', onclick: () => { openTool('coordinates'); load(t.id); } });
    const del = el('button', { class: 'danger', text: 'Delete', onclick: async () => {
      if (!confirm(`Delete template "${t.name}"? The form image stays on disk.`)) return;
      await api('/api/template-delete', { id: t.id }); await refresh();
    } });
    lib.append(el('article', { class: 'template-card' },
      el('img', { src: '/api/image/' + encodeURIComponent(t.image), alt: '' }),
      el('div', {}, el('h3', { text: t.name }), el('p', { text: `${t.width} × ${t.height}px · ${(t.fields || []).length} fields` }),
        el('p', { text: (t.fields || []).map(x => `${x.label} (${x.type}${+x.comb ? `, ${x.comb} boxes` : ''})`).join(' · ') || 'No fields configured' }),
        el('div', { class: 'row-actions' }, edit, del))));
  });
}

/* ================================================================ Tool 3, step 1: data */
function accept(d, statusId) {
  columns = d.columns; rows = d.rows; preview = d.preview;
  if (statusId) msg(statusId, `Loaded ${d.filename}: ${rows} rows, ${columns.length} columns.`);
  $('currentData').textContent = d.filename ? `Active data: ${d.filename} · ${rows} rows · ${columns.length} columns` : '';
  const t = el('table', {}, el('tr', {}, columns.map(c => el('th', { text: c }))), preview.map(row => el('tr', {}, columns.map(c => el('td', { text: row[c] || '' })))));
  $('dataPreview').innerHTML = ''; if (columns.length) $('dataPreview').append(t);
}
$('uploadData').onclick = async () => {
  const f = $('dataFile').files[0]; if (!f) return msg('dataStatus', 'Choose CSV or Excel.', true);
  const fd = new FormData(); fd.append('file', f);
  const r = await fetch('/api/data-upload', { method: 'POST', body: fd }), d = await r.json();
  if (!r.ok) return msg('dataStatus', d.error, true); accept(d, 'dataStatus');
};
$('makeRandom').onclick = async () => {
  msg('randomStatus', 'Generating…');
  try { accept(await api('/api/data-synthetic', { count: +$('randomCount').value, seed: $('seed').value, format: $('randomFormat').value }), 'randomStatus'); }
  catch (e) { msg('randomStatus', e.message, true); }
};
$('uploadPhotos').onclick = async () => {
  const fd = new FormData(); [...$('photoFiles').files].forEach(f => fd.append('files', f));
  const r = await fetch('/api/photo-upload', { method: 'POST', body: fd }), d = await r.json();
  msg('photoStatus', `Uploaded ${d.saved.length} image(s). Library now has ${d.total}.`);
};

/* ================================================================ Tool 3, step 2: mapping + live preview */
let liveFocus = null, liveZoom = 0, liveSeq = 0, liveTimer = null, lastLive = null;
const FONT_MIN = 6, FONT_MAX = 120;
const FAMILIES = [['sans', 'Sans'], ['serif', 'Serif'], ['mono', 'Monospace'], ['handwriting', 'Handwriting (Caveat)'], ['script', 'Script (Dancing Script)'], ['signature', 'Signature (Homemade Apple)']];
const fieldKey = (t, i) => t.id + '#' + i;
const fieldColumns = f => (f.columns && f.columns.length ? f.columns : (f.column ? [f.column] : []));
function scheduleLive() { clearTimeout(liveTimer); liveTimer = setTimeout(livePreview, 150); }

function liveTemplate() { return templates.find(t => t.id === $('liveTemplate').value); }
async function livePreview() {
  const t = liveTemplate(), canvas = $('liveCanvas'); if (!t) { canvas.width = canvas.height = 0; $('liveInfo').textContent = 'Select a template above.'; return; }
  const seq = ++liveSeq;
  const useLabels = $('liveLabels').checked || !rows;
  const row = useLabels ? null : clamp((+$('liveRow').value || 1) - 1, 0, rows - 1);
  let d;
  try { d = await api('/api/live-render', { template_id: t.id, fields: t.fields, row }); }
  catch (e) { if (seq === liveSeq) $('liveInfo').textContent = e.message; return; }
  if (seq !== liveSeq) return; // a newer edit is already on its way
  const img = new Image();
  img.onload = () => {
    if (seq !== liveSeq) return;
    canvas.width = d.width; canvas.height = d.height;
    const ctx = canvas.getContext('2d'); ctx.drawImage(img, 0, 0);
    const lw = Math.max(1, Math.round(d.width / 700));
    d.metrics.forEach(m => {
      const [x, y, w, h] = m.box, focused = liveFocus === fieldKey(t, m.index);
      ctx.setLineDash(focused || !m.ok ? [] : [lw * 4, lw * 3]); ctx.lineWidth = focused ? lw * 3 : lw;
      ctx.strokeStyle = !m.ok ? '#d22' : focused ? '#2459d3' : m.skipped ? '#999' : '#16834b'; ctx.strokeRect(x, y, w, h);
      const card = document.querySelector(`[data-field-key="${CSS.escape(fieldKey(t, m.index))}"] .fit-status`);
      if (card) {
        const v = d.values[m.index];
        let text = m.type === 'photo' || m.type === 'checkbox' || m.type === 'signature' ? `Box ${w} × ${h}px` : `Box ${w} × ${h}px · font ${m.size ?? '–'}px · line ${m.line_h ?? '–'}px`;
        if (m.notes.length) text += ' · ' + m.notes.join(' · ');
        else if (m.ok && m.size) text += ' · fits';
        if (v != null && v !== '' && !m.sample) text += ` → “${String(v).slice(0, 60)}”`;
        if (m.sample) text += ' · showing label';
        card.textContent = (m.ok ? '' : '⚠ ') + text; card.classList.toggle('bad', !m.ok); card.classList.toggle('muted', !!m.skipped);
      }
    });
    applyLiveZoom(); lastLive = d;
    const bad = d.metrics.filter(m => !m.ok).length;
    $('liveInfo').textContent = `${d.width} × ${d.height}px · font sizes are in image pixels · ${useLabels ? 'showing field labels' : `row ${row + 1} of ${d.rows}`}` + (bad ? ` · ${bad} field(s) don't fit` : ' · all fields fit');
  };
  img.src = d.image;
}
function applyLiveZoom() {
  const c = $('liveCanvas'); if (!c.width) return;
  c.style.width = liveZoom ? Math.round(c.width * liveZoom) + 'px' : '100%';
  $('liveZoomLabel').textContent = liveZoom ? Math.round(liveZoom * 100) + '%' : 'Fit';
}
function liveControls(activeTemplates) {
  const s = $('liveTemplate'), old = s.value; s.innerHTML = '';
  activeTemplates.forEach(t => s.append(el('option', { value: t.id, text: t.name })));
  if ([...s.options].some(o => o.value === old)) s.value = old;
  $('liveRow').max = Math.max(1, rows); $('liveRow').disabled = !rows;
  if (!rows) $('liveLabels').checked = true;
}
function focusField(key, scroll) {
  liveFocus = key;
  document.querySelectorAll('.mapping-target.focused').forEach(x => x.classList.remove('focused'));
  const card = document.querySelector(`[data-field-key="${CSS.escape(key)}"]`);
  if (card) { card.classList.add('focused'); if (scroll) card.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
  scheduleLive();
}

function control(label, node, cls) { return el('label', { class: cls || '' }, el('span', { text: label }), node); }
function mappingCard(t, f, fi) {
  const key = fieldKey(t, fi), changed = scheduleLive, rebuild = () => mappingUI();
  const card = el('div', { class: 'target mapping-target' + (liveFocus === key ? ' focused' : '') });
  card.dataset.fieldKey = key;
  card.onclick = () => { if (liveFocus !== key) { if ($('liveTemplate').value !== t.id) $('liveTemplate').value = t.id; focusField(key); } };
  card.ondragover = e => { e.preventDefault(); card.classList.add('dragover'); };
  card.ondragleave = () => card.classList.remove('dragover');
  card.ondrop = e => {
    e.preventDefault(); const col = e.dataTransfer.getData('text/plain');
    if (f.mapping_mode === 'concat') { f.columns = f.columns || []; if (!f.columns.includes(col)) f.columns.push(col); } else { f.column = col; f.columns = []; }
    liveFocus = key; rebuild();
  };
  const typeName = (TYPES.find(x => x[0] === f.type) || [, f.type])[1];
  card.append(el('div', { class: 'card-title' }, el('b', { text: f.label }), el('span', { class: 'pill', text: typeName + (+f.comb > 0 ? ` · ${f.comb} boxes` : '') })));
  card.append(el('div', { class: 'fit-status' }));

  // ---- data source
  if (f.type === 'checkbox') {
    card.append(columnSelect(f.column, 'Choose column', v => { f.column = v; f.columns = []; changed(); }));
  } else if (f.type === 'photo' || f.type === 'signature') {
    card.append(columnSelect(f.column, f.type === 'photo' ? 'No column: rotate through uploaded photos' : 'Choose column (name or image file name)', v => { f.column = v; f.columns = []; changed(); }));
  } else {
    const mode = select([['single', 'Single column'], ['concat', 'Combine columns']], f.mapping_mode || (fieldColumns(f).length > 1 ? 'concat' : 'single'), v => {
      f.mapping_mode = v; if (v === 'single') { f.column = fieldColumns(f)[0] || ''; f.columns = []; } else { f.columns = f.column ? [f.column] : []; f.column = ''; } rebuild();
    });
    card.append(mode);
    if (mode.value === 'concat') {
      const cols = f.columns || [];
      const wrap = el('div', { class: 'concat' });
      [0, 1, 2].slice(0, Math.max(2, cols.length + 1)).forEach(n => wrap.append(columnSelect(cols[n], n ? `+ column ${n + 1}` : 'First column', v => {
        const next = [...(f.columns || [])]; next[n] = v; f.columns = next.filter(Boolean); f.column = ''; rebuild();
      })));
      wrap.append(el('input', { class: 'mapping-separator', value: f.separator ?? ' ', placeholder: 'Separator', title: 'Text inserted between values', oninput: e => { f.separator = e.target.value; changed(); } }));
      card.append(wrap);
    } else card.append(columnSelect(f.column, 'Choose column', v => { f.column = v; changed(); }));
  }

  if (f.type === 'photo') { card.append(el('p', { class: 'hint', text: 'Photo is cropped to fill the box. Use a column with file names from the image library, or leave unmapped to rotate through uploaded photos (an illustrated placeholder if none).' })); return card; }

  const grid = el('div', { class: 'field-style-controls' });
  const color = el('input', { type: 'color', value: f.text_color || '#141414', oninput: e => { f.text_color = e.target.value; changed(); } });
  const hand = el('input', { type: 'checkbox', checked: !!f.handwriting, onchange: e => { f.handwriting = e.target.checked; changed(); } });

  if (f.type === 'checkbox') {
    grid.append(
      control('Tick when value is', el('input', { value: f.check_value || '', placeholder: 'e.g. Female (blank = yes/true/1)', title: 'Comma-separate several accepted values', oninput: e => { f.check_value = e.target.value; changed(); } })),
      control('Mark', select([['tick', '✓ Tick'], ['cross', '✕ Cross'], ['fill', '■ Filled']], f.mark || 'tick', v => { f.mark = v; changed(); })),
      control('Colour', color), control('Hand-drawn', hand, 'check'));
    card.append(grid); return card;
  }

  // ---- font size: number + slider + fit
  const size = el('input', { type: 'number', min: FONT_MIN, max: FONT_MAX, value: f.font_size || 24 });
  const slider = el('input', { type: 'range', min: FONT_MIN, max: FONT_MAX, value: size.value });
  const setSize = v => { v = clamp(Math.round(+v || 24), FONT_MIN, FONT_MAX); f.font_size = v; size.value = v; slider.value = v; changed(); };
  size.oninput = () => { if (size.value !== '') setSize(size.value); }; size.onchange = () => setSize(size.value); slider.oninput = () => setSize(slider.value);
  const fit = el('button', { type: 'button', class: 'secondary fit-btn', text: 'Fit to box', title: 'Largest font size at which the sample value fits inside the box' });
  fit.onclick = async e => {
    e.stopPropagation(); liveFocus = key;
    const row = $('liveLabels').checked || !rows ? null : clamp((+$('liveRow').value || 1) - 1, 0, rows - 1);
    try { setSize((await api('/api/fit-size', { template_id: t.id, field: f, row })).size); } catch (err) { msg('mappingStatus', err.message, true); }
  };

  if (f.type === 'signature') {
    grid.append(control(f.type === 'signature' ? 'Max size (auto-fits)' : 'Font size', el('div', { class: 'size-control' }, size, slider)),
      control('Style', select(FAMILIES.slice(3), FAMILIES.slice(3).some(x => x[0] === f.font_family) ? f.font_family : 'signature', v => { f.font_family = v; changed(); })),
      control('Alignment', select([['left', 'Left'], ['center', 'Center'], ['right', 'Right']], f.text_align || 'left', v => { f.text_align = v; changed(); })),
      control('Vertical', select([['middle', 'Middle'], ['top', 'Top'], ['bottom', 'Bottom']], f.vertical_align || 'middle', v => { f.vertical_align = v; changed(); })),
      control('Ink colour', color));
    card.append(grid, el('p', { class: 'hint', text: 'If the value is an image file name from the library it is placed as a scanned signature; otherwise the text is written in a slanted signature style, sized to fit the box.' }));
    return card;
  }

  grid.append(
    control('Font size (image px)', el('div', { class: 'size-control' }, size, slider, fit), 'span2'),
    control('Font', select(FAMILIES, f.font_family || 'sans', v => { f.font_family = v; changed(); })),
    control('Style', select([['regular', 'Regular'], ['bold', 'Bold'], ['italic', 'Italic'], ['bold_italic', 'Bold italic']], f.font_style || 'regular', v => { f.font_style = v; changed(); })),
    control('Alignment', select([['left', 'Left'], ['center', 'Center'], ['right', 'Right']], f.text_align || 'left', v => { f.text_align = v; changed(); })),
    control('Vertical', select([['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']], f.vertical_align || (+f.comb > 0 ? 'middle' : 'top'), v => { f.vertical_align = v; changed(); })),
    control('Text colour', color),
    control('Text fitting', select([['exact', 'Exact size'], ['shrink', 'Shrink to fit'], ['wrap', 'Wrap at size']], f.fit_mode || 'exact', v => { f.fit_mode = v; changed(); })),
    control('Character boxes', el('input', { type: 'number', min: 0, max: 200, value: f.comb || 0, title: 'One character per box. 0 = normal text.', onchange: e => { f.comb = clamp(+e.target.value || 0, 0, 200); rebuild(); } })),
    control('Wrap lines', el('input', { type: 'checkbox', checked: !!f.multiline, onchange: e => { f.multiline = e.target.checked; changed(); } }), 'check'),
    control('Handwriting effect', hand, 'check'));
  card.append(grid);

  // ---- value formatting
  const fmt = el('details', { class: 'formatting' }, el('summary', { text: 'Value formatting' + (f.case || f.date_format || f.derive || +f.mask_keep || f.prefix || f.suffix ? ' •' : '') }));
  const fg = el('div', { class: 'field-style-controls' });
  fg.append(
    control('Use', select([['', 'Value as is'], ['age', 'Age from date'], ['initials', 'Initials'], ['first_word', 'First word'], ['last_word', 'Last word'], ['digits', 'Digits only']], f.derive || '', v => { f.derive = v; changed(); })),
    control('Date format', select([['', 'Unchanged'], ['DD-MM-YYYY', 'DD-MM-YYYY'], ['DD/MM/YYYY', 'DD/MM/YYYY'], ['DD.MM.YYYY', 'DD.MM.YYYY'], ['YYYY-MM-DD', 'YYYY-MM-DD'], ['MM/DD/YYYY', 'MM/DD/YYYY'], ['DDMMYYYY', 'DDMMYYYY (for boxes)'], ['DD MMM YYYY', 'DD MMM YYYY'], ['DD Month YYYY', 'DD Month YYYY']], f.date_format || '', v => { f.date_format = v; changed(); })),
    control('Case', select([['', 'Unchanged'], ['upper', 'UPPERCASE'], ['lower', 'lowercase'], ['title', 'Title Case']], f.case || '', v => { f.case = v; changed(); })),
    control('Mask: keep last', el('input', { type: 'number', min: 0, max: 50, value: f.mask_keep || 0, title: '0 = no masking. 4 turns 1234 5678 9012 into XXXX XXXX 9012', oninput: e => { f.mask_keep = +e.target.value || 0; changed(); } })),
    control('Prefix', el('input', { value: f.prefix || '', placeholder: 'e.g. +91 ', oninput: e => { f.prefix = e.target.value; changed(); } })),
    control('Suffix', el('input', { value: f.suffix || '', oninput: e => { f.suffix = e.target.value; changed(); } })));
  fmt.append(fg); card.append(fmt);
  return card;
}

function mappingUI() {
  const sel = $('bulkTemplateSelect'); sel.innerHTML = '';
  if (!selectionInitialized && templates.length) { selectedIds = new Set(templates.map(t => t.id)); selectionInitialized = true; }
  templates.forEach(t => {
    const c = el('input', { type: 'checkbox', value: t.id, checked: selectedIds.has(t.id), onchange: () => { c.checked ? selectedIds.add(t.id) : selectedIds.delete(t.id); mappingUI(); } });
    c.dataset.templateCheck = '1';
    sel.append(el('label', { class: 'template-check' }, c, t.name));
  });
  const activeTemplates = templates.filter(t => selectedIds.has(t.id));
  liveControls(activeTemplates);
  const chips = $('chips'); chips.innerHTML = '';
  columns.forEach(col => { const b = el('span', { class: 'chip', text: col, draggable: true }); b.ondragstart = e => e.dataTransfer.setData('text/plain', col); chips.append(b); });
  if (!columns.length) chips.innerHTML = '<p class="hint">Load data in step 1 to see columns.</p>';
  const targets = $('targets'); targets.innerHTML = '';
  activeTemplates.forEach(t => t.fields.forEach((f, fi) => targets.append(mappingCard(t, f, fi))));
  if (!activeTemplates.some(t => t.fields.length)) targets.innerHTML = '<p class="hint">No fields yet. Add fields in the Coordinate Picker.</p>';
  scheduleLive();
}
$('liveTemplate').onchange = () => { liveFocus = null; scheduleLive(); };
$('liveRow').oninput = scheduleLive; $('liveLabels').onchange = scheduleLive;
$('liveZoomIn').onclick = () => { const c = $('liveCanvas'); liveZoom = Math.min(4, (liveZoom || c.clientWidth / c.width) * 1.25); applyLiveZoom(); };
$('liveZoomOut').onclick = () => { const c = $('liveCanvas'); liveZoom = Math.max(.1, (liveZoom || c.clientWidth / c.width) / 1.25); applyLiveZoom(); };
$('liveZoomFit').onclick = () => { liveZoom = 0; applyLiveZoom(); };
$('liveZoom100').onclick = () => { liveZoom = 1; applyLiveZoom(); };
$('liveCanvas').onclick = e => {
  const t = liveTemplate(); if (!t) return;
  const r = $('liveCanvas').getBoundingClientRect(), px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
  const i = t.fields.findIndex(f => px >= f.x && px <= f.x + f.w && py >= f.y && py <= f.y + f.h);
  if (i >= 0) focusField(fieldKey(t, i), true);
};

// ---- auto-map: match field labels to column names
const SYNONYMS = [
  [/father|husband|guardian/, ['FATHER_NAME', 'FATHERS_NAME', 'GUARDIAN']], [/mother/, ['MOTHER_NAME']],
  [/first ?name|given/, ['FIRST_NAME', 'FIRSTNAME']], [/last ?name|surname/, ['LAST_NAME', 'SURNAME', 'LASTNAME']],
  [/date of birth|\bdob\b|birth/, ['DOB', 'DATE_OF_BIRTH', 'BIRTH_DATE']], [/mobile|phone|contact|tel/, ['PHONE', 'MOBILE', 'CONTACT']],
  [/e-?mail/, ['EMAIL', 'EMAIL_ID']], [/\bpan\b/, ['PAN', 'PAN_NUMBER']], [/aadha+r|\buid\b/, ['AADHAAR', 'AADHAR', 'UID']],
  [/gender|\bsex\b/, ['GENDER', 'SEX']], [/marital/, ['MARITAL_STATUS']], [/pin|postal|zip/, ['PINCODE', 'PIN', 'POSTCODE']],
  [/city|town/, ['CITY']], [/state/, ['STATE']], [/address/, ['ADDRESS']], [/photo/, ['PHOTO']],
  [/signature|sign/, ['SIGNATURE', 'NAME']], [/name|applicant/, ['NAME', 'FULL_NAME']],
];
const norm = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]+/g, '');
function guessColumn(f) {
  if (f.type === 'checkbox' && f.check_value) { // the column whose values include this option
    const want = f.check_value.toLowerCase();
    const col = columns.find(c => preview.some(r => String(r[c] || '').toLowerCase() === want));
    if (col) return col;
  }
  const label = norm(f.label); const exact = columns.find(c => norm(c) === label); if (exact) return exact;
  const low = String(f.label || '').toLowerCase();
  for (const [re, names] of SYNONYMS) if (re.test(low)) { const c = columns.find(c => names.map(norm).includes(norm(c))); if (c) return c; }
  return columns.find(c => norm(c).length > 2 && (label.includes(norm(c)) || norm(c).includes(label) && label.length > 2)) || '';
}
$('autoMap').onclick = () => {
  if (!columns.length) return msg('mappingStatus', 'Load data first.', true);
  let n = 0;
  templates.filter(t => selectedIds.has(t.id)).forEach(t => t.fields.forEach(f => {
    if (fieldColumns(f).length) return;
    const c = guessColumn(f); if (!c) return;
    f.column = c; f.columns = []; n++;
    const sample = String(preview[0]?.[c] || '');
    // Numbers with spaces (Aadhaar "1234 5678 9012") going into character boxes: keep digits only.
    if (+f.comb > 0 && /^[\d\s-]+$/.test(sample) && sample.replace(/\D/g, '').length <= f.comb) f.derive = f.derive || 'digits';
    if (+f.comb > 0 && f.type === 'dob') f.date_format = f.date_format || 'DDMMYYYY';
  }));
  msg('mappingStatus', n ? `Auto-mapped ${n} field(s). Check them in the live preview.` : 'No new matches found.');
  mappingUI();
};

async function persistMappings() {
  const chosen = selectedTemplateIds();
  if (!chosen.length) throw new Error('Select at least one template.');
  for (const t of templates.filter(t => chosen.includes(t.id))) await api('/api/template-save', { id: t.id, name: t.name, fields: t.fields });
  await refresh();
  // refresh() replaces the template objects; rebuild the cards so later edits are not lost.
  if (!$('step3').classList.contains('hidden')) mappingUI();
}
$('saveMappings').onclick = async () => { try { await persistMappings(); msg('mappingStatus', 'Mappings and settings saved.'); } catch (e) { msg('mappingStatus', e.message, true); } };

/* ================================================================ Tool 3, step 3: preview + scan effects */
const PRESETS = { none: [0, 0, 0, 0, false, false], light: [0.6, 0.5, 4, 85, true, false], medium: [1.5, 0.9, 8, 70, true, true], heavy: [3, 1.4, 14, 45, true, true] };
function applyPreset() { const [r, b, n, j, t, p] = PRESETS[$('rPreset').value]; $('rRotate').value = r; $('rBlur').value = b; $('rNoise').value = n; $('rJpeg').value = j; $('rTint').checked = t; $('rPen').checked = p; }
$('rPreset').onchange = applyPreset; applyPreset();
function realism() { return { preset: $('rPreset').value, rotate: $('rRotate').value, blur: $('rBlur').value, noise: $('rNoise').value, jpeg_min: $('rJpeg').value, tint: $('rTint').checked, pen_ink: $('rPen').checked }; }
function previewUI() {
  const s = $('previewTemplate'), old = s.value; s.innerHTML = '';
  const chosen = [...selectedIds];
  templates.filter(t => !chosen.length || chosen.includes(t.id)).forEach(t => s.append(el('option', { value: t.id, text: t.name })));
  if ([...s.options].some(o => o.value === old)) s.value = old;
  $('previewRow').max = Math.max(1, rows);
}
$('renderPreview').onclick = async () => {
  try {
    msg('validation', 'Rendering…');
    await persistMappings();
    const d = await api('/api/preview', { template_id: $('previewTemplate').value, row: Math.max(1, +$('previewRow').value || 1) - 1, apply_realism: $('previewRealism').checked, realism: realism(), annotations: $('previewAnnotations').checked, seed: 0 });
    const r = d.truth.realism || {};
    const fx = Object.keys(r).length ? ` Scan effects: ${r.rotation_deg != null ? `rotated ${r.rotation_deg}°, ` : ''}${r.blur_radius != null ? `blur ${r.blur_radius}px, ` : ''}${r.jpeg_quality ? `JPEG q${r.jpeg_quality}` : ''}.` : '';
    msg('validation', `Record ${d.row} of ${d.rows} · ${d.width} × ${d.height}px.${fx}` + (d.problems.length ? ` ⚠ ${d.problems.join(' · ')}` : ' All fields fit.'), d.problems.length > 0);
    $('previewResult').innerHTML = '';
    $('previewResult').append(el('img', { src: d.url + '?v=' + Date.now(), alt: 'Completed form preview', class: 'large-preview' }));
    $('previewResult').append(el('details', { class: 'truth' }, el('summary', { text: 'Answer data for this record (JSON)' }), el('pre', { text: JSON.stringify(d.truth, null, 1) })));
  } catch (e) { msg('validation', e.message, true); }
};

/* ================================================================ Tool 3, step 4: generate (background job) */
let jobId = null, jobTimer = null;
function summaryUI() {
  const n = [...selectedIds].length, pages = $('outMode').value === 'all' ? n : 1;
  $('summary').innerHTML = '';
  $('summary').append(el('div', { text: `Data rows: ${rows}` }), el('div', { text: `Selected templates: ${n}` }),
    el('div', { text: `Output: ${rows} ${$('outFormat').value === 'pdf' ? 'PDF file(s)' : 'record(s)'} · ${pages} page(s) each` }),
    el('div', { text: `Scan effects: ${$('rPreset').selectedOptions[0].text}` }), el('div', { text: `Answer files: ${$('outTruth').checked ? 'yes' : 'no'}` }));
}
['outFormat', 'outMode', 'outTruth'].forEach(id => $(id).onchange = summaryUI);
function fmtTime(s) { return s == null ? '' : s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`; }
function showJob(d) {
  $('jobBox').classList.remove('hidden');
  $('jobBar').style.width = (d.total ? 100 * d.done / d.total : 0) + '%';
  const st = { running: 'Rendering', zipping: 'Packing ZIP', done: 'Finished', cancelled: 'Cancelled', error: 'Stopped by an error', queued: 'Starting' }[d.status] || d.status;
  $('jobText').textContent = `${st}: ${d.done} / ${d.total} records` + (d.eta_seconds ? ` · about ${fmtTime(d.eta_seconds)} left` : '');
  $('jobCancel').classList.toggle('hidden', !['running', 'queued'].includes(d.status));
  $('jobResume').classList.toggle('hidden', !['cancelled', 'error'].includes(d.status));
  if (d.error) msg('generateStatus', d.error, true);
  else if (d.status === 'done') msg('generateStatus', `Generated ${d.done} record(s): one per data row.` + (d.warnings?.length ? ` Note: ${d.warnings.join(' ')}` : ''));
  else if (d.status === 'cancelled') msg('generateStatus', `Cancelled after ${d.done} record(s). Download what's done, or resume.`);
  const dl = $('downloads'); dl.innerHTML = '';
  if (d.zip) dl.append(el('a', { class: 'download', href: d.zip, text: d.status === 'done' ? 'Download all forms (ZIP)' : `Download the ${d.done} finished record(s) (ZIP)` }));
  if (d.manifest) dl.append(el('a', { class: 'download', href: d.manifest, text: 'Download manifest (CSV)' }));
  if (d.annotations) dl.append(el('a', { class: 'download', href: d.annotations, text: 'Download answer data (JSONL)' }));
}
async function pollJob() {
  clearTimeout(jobTimer); if (!jobId) return;
  try {
    const d = await api('/api/jobs/' + jobId); showJob(d);
    if (['running', 'zipping', 'queued'].includes(d.status)) jobTimer = setTimeout(pollJob, 700);
  } catch (e) { msg('generateStatus', e.message, true); localStorage.removeItem('formforgeJob'); }
}
$('generate').onclick = async () => {
  try {
    await persistMappings();
    const d = await api('/api/generate', { template_ids: selectedTemplateIds().length ? selectedTemplateIds() : [...selectedIds], format: $('outFormat').value, mode: $('outMode').value, ground_truth: $('outTruth').checked, realism: realism() });
    jobId = d.id; localStorage.setItem('formforgeJob', jobId); $('downloads').innerHTML = ''; msg('generateStatus', d.warnings?.length ? d.warnings.join(' ') : ''); showJob(d); pollJob();
  } catch (e) { msg('generateStatus', e.message, true); }
};
$('jobCancel').onclick = async () => { if (jobId) { await api(`/api/jobs/${jobId}/cancel`, {}); pollJob(); } };
$('jobResume').onclick = async () => { if (jobId) { try { showJob(await api(`/api/jobs/${jobId}/resume`, {})); pollJob(); } catch (e) { msg('generateStatus', e.message, true); } } };

/* ================================================================ start-up */
(async () => {
  await refresh();
  try { const d = await api('/api/data'); if (d.columns.length) accept(d); } catch (e) { /* no data yet */ }
  jobId = localStorage.getItem('formforgeJob'); if (jobId) pollJob(); // re-attach to a job still running after a page reload
})();
