const $=id=>document.getElementById(id);let selectedIds=new Set();let selectionInitialized=false;let templates=[],active=null,fields=[],columns=[],rows=0,preview=[],start=null,box=null,scale=1;
function msg(id,s,err=false){$(id).textContent=s;$(id).style.color=err?'#b33':'#657386'}
function openTool(name){$('dashboard').classList.add('hidden');document.querySelectorAll('.tool-screen').forEach(x=>x.classList.add('hidden'));({coordinates:'coordinatesTool',templates:'templatesTool',bulk:'bulkTool'}[name]&&$( {coordinates:'coordinatesTool',templates:'templatesTool',bulk:'bulkTool'}[name]).classList.remove('hidden'));if(name==='templates')managerUI();if(name==='bulk')go(2)}
function go(n){[2,3,4,5].forEach(i=>$('step'+i).classList.toggle('hidden',i!==n));document.querySelectorAll('.steps button').forEach(b=>b.classList.toggle('active',+b.dataset.step===n));if(n===3)mappingUI();if(n===4)previewUI();if(n===5)$('summary').textContent=`Data rows: ${rows}. Selected templates: ${selectedTemplateIds().length}. One row produces one completed form.`}
function selectedTemplateIds(){return [...document.querySelectorAll('[data-template-check]:checked')].map(x=>x.value)}
document.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openTool(b.dataset.open));document.querySelectorAll('[data-home]').forEach(b=>b.onclick=()=>{document.querySelectorAll('.tool-screen').forEach(x=>x.classList.add('hidden'));$('dashboard').classList.remove('hidden');managerUI()});$('homeButton').onclick=()=>{document.querySelectorAll('.tool-screen').forEach(x=>x.classList.add('hidden'));$('dashboard').classList.remove('hidden');managerUI()};document.querySelectorAll('.steps button').forEach(b=>b.onclick=()=>go(+b.dataset.step));document.querySelectorAll('[data-next]').forEach(b=>b.onclick=()=>go(+b.dataset.next));
function pointer(e){let r=$('formImage').getBoundingClientRect();return{x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))}}
function paint(){let o=$('overlay');o.innerHTML='';fields.forEach(f=>{let d=document.createElement('div');d.className='fieldbox '+(f.type==='photo'?'photo ':'')+(f.type==='signature'?'signature':'');Object.assign(d.style,{left:f.x*100+'%',top:f.y*100+'%',width:f.w*100+'%',height:f.h*100+'%'});let s=document.createElement('span');s.textContent=f.label;d.append(s);if(f.type!=='photo')d.append(sampleText(f.label,f.font_size));o.append(d)});if(box){let d=document.createElement('div');d.className='fieldbox';if($('fieldType').value!=='photo')d.append(sampleText($('fieldLabel').value.trim()||'Sample text',+$('fontSize').value||20));Object.assign(d.style,{left:box.x*100+'%',top:box.y*100+'%',width:box.w*100+'%',height:box.h*100+'%'});o.append(d)}fieldList()}
// Text drawn at the field's font size, scaled to how large the form is currently displayed.
function sampleText(text,size){let im=$('formImage'),k=im.naturalWidth?im.clientWidth/im.naturalWidth:1,e=document.createElement('div');e.className='sample';e.textContent=text;e.style.fontSize=Math.max(1,(size||20)*k)+'px';return e}
function fieldList(){let el=$('fields');el.innerHTML='';fields.forEach((f,i)=>{let r=document.createElement('div');r.className='fieldrow';r.textContent=`${f.label}: X ${f.x.toFixed(3)}, Y ${f.y.toFixed(3)}, W ${f.w.toFixed(3)}, H ${f.h.toFixed(3)}`;let b=document.createElement('button');b.textContent='Delete';b.onclick=()=>{fields.splice(i,1);paint()};r.append(b);el.append(r)})}
$('overlay').onpointerdown=e=>{if(!active)return;start=pointer(e);box={x:start.x,y:start.y,w:0,h:0};$('overlay').setPointerCapture(e.pointerId);paint()};$('overlay').onpointermove=e=>{if(!start)return;let p=pointer(e);box={x:Math.min(p.x,start.x),y:Math.min(p.y,start.y),w:Math.abs(p.x-start.x),h:Math.abs(p.y-start.y)};let im=$('formImage'),x=Math.round(box.x*im.naturalWidth),y=Math.round(box.y*im.naturalHeight),w=Math.round(box.w*im.naturalWidth),h=Math.round(box.h*im.naturalHeight);$('coords').innerHTML=`Start X <b>${x}</b> · Start Y <b>${y}</b><br>End X <b>${x+w}</b> · End Y <b>${y+h}</b><br>Width <b>${w}px</b> · Height <b>${h}px</b>`;paint()};$('overlay').onpointerup=()=>{if(!start)return;start=null;if(box.w<.003||box.h<.003){box=null;paint();return}let type=$('fieldType').value;fields.push({...box,type,label:$('fieldLabel').value.trim()||type,font_size:+$('fontSize').value||20,column:''});box=null;paint()};
async function refresh(){templates=await(await fetch('/api/templates')).json();managerUI()}
function managerUI(){let el=$('managerTemplates');if(!el)return;el.innerHTML='';if(!templates.length){el.innerHTML='<p class=empty-state>No saved templates yet. Create one in the Coordinate Picker.</p>';return}templates.forEach(t=>{let c=document.createElement('article');c.className='template-card';let im=document.createElement('img');im.src='/api/image/'+encodeURIComponent(t.image);let body=document.createElement('div'),h=document.createElement('h3'),m=document.createElement('p'),f=document.createElement('p'),btn=document.createElement('button');h.textContent=t.name;m.textContent=`${t.width} × ${t.height}px · ${(t.fields||[]).length} fields`;f.textContent=(t.fields||[]).map(x=>`${x.label} (${x.type})`).join(' · ')||'No fields configured';btn.className='secondary';btn.textContent='Edit coordinates';btn.onclick=()=>{openTool('coordinates');load(t.id)};body.append(h,m,f,btn);c.append(im,body);el.append(c)})}
async function load(id){active=templates.find(t=>t.id===id);if(!active)return;fields=JSON.parse(JSON.stringify(active.fields||[]));let im=new Image();im.onload=()=>{$('empty').classList.add('hidden');$('stage').classList.remove('hidden');$('formImage').src=im.src;$('dimensions').textContent=`${im.naturalWidth} × ${im.naturalHeight} px`;scale=Math.min(1,($('stage').parentElement.clientWidth-40)/im.naturalWidth);$('formImage').style.width=scale*im.naturalWidth+'px';paint()};im.src='/api/image/'+encodeURIComponent(active.image)+'?v='+Date.now();$('formName').value=active.name;$('saveTemplate').disabled=false}
$('uploadForm').onclick=async()=>{let f=$('formFile').files[0];if(!f)return msg('formStatus','Choose a form image or PDF.',true);let fd=new FormData();fd.append('file',f);fd.append('name',$('formName').value||f.name);let r=await fetch('/api/form-upload',{method:'POST',body:fd}),d=await r.json();if(!r.ok)return msg('formStatus',d.error,true);await refresh();load(d.templates[0].id);msg('formStatus',`Loaded ${d.templates.length} page template(s). Select a page from Saved templates.`)};
$('saveTemplate').onclick=async()=>{let r=await fetch('/api/template-save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:active.id,name:$('formName').value||active.name,fields})}),d=await r.json();if(!r.ok)return msg('formStatus',d.error,true);msg('formStatus','Template saved.');await refresh()};
function zoom(f){if(!active)return;let im=$('formImage');scale=Math.max(.3,Math.min(3,scale*f));im.style.width=(im.naturalWidth*scale)+'px';paint()}$('zoomIn').onclick=()=>zoom(1.2);$('zoomOut').onclick=()=>zoom(1/1.2);$('zoomFit').onclick=()=>active&&load(active.id);
function accept(d,id){columns=d.columns;rows=d.rows;preview=d.preview;msg(id,`Loaded ${d.filename}: ${rows} rows, ${columns.length} columns.`);let t=document.createElement('table');let tr=document.createElement('tr');columns.forEach(c=>{let th=document.createElement('th');th.textContent=c;tr.append(th)});t.append(tr);preview.forEach(row=>{let r=document.createElement('tr');columns.forEach(c=>{let td=document.createElement('td');td.textContent=row[c]||'';r.append(td)});t.append(r)});$('dataPreview').innerHTML='';$('dataPreview').append(t)}
$('uploadData').onclick=async()=>{let f=$('dataFile').files[0];if(!f)return msg('dataStatus','Choose CSV or Excel.',true);let fd=new FormData();fd.append('file',f);let r=await fetch('/api/data-upload',{method:'POST',body:fd}),d=await r.json();if(!r.ok)return msg('dataStatus',d.error,true);accept(d,'dataStatus')};$('makeRandom').onclick=async()=>{let r=await fetch('/api/data-synthetic',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({count:+$('randomCount').value,seed:$('seed').value,format:$('randomFormat').value})}),d=await r.json();if(!r.ok)return msg('randomStatus',d.error,true);accept(d,'randomStatus')};
$('uploadPhotos').onclick=async()=>{let fd=new FormData();[...$('photoFiles').files].forEach(f=>fd.append('files',f));let r=await fetch('/api/photo-upload',{method:'POST',body:fd}),d=await r.json();msg('photoStatus',`Uploaded ${d.saved.length} photo images.`)};
/* ---------- Mapping screen with live, to-scale preview ---------- */
let liveFocus=null,liveZoom=0,liveToken=0,liveTimer=null;const fontFaces={},liveImages={};
const FONT_MIN=6,FONT_MAX=120;
function fieldKey(t,i){return t.id+'#'+i}
function scheduleLive(){clearTimeout(liveTimer);liveTimer=setTimeout(livePreview,40)}
function ensureFont(family,style){
 family=family||'sans';style=style||'regular';const k=family+'|'+style;
 if(!fontFaces[k]){const name='ff_'+family+'_'+style;fontFaces[k]=new FontFace(name,`url(/api/font/${family}/${style})`).load().then(f=>{document.fonts.add(f);return `"${name}"`}).catch(()=>family==='serif'?'serif':family==='mono'?'monospace':'sans-serif')}
 return fontFaces[k]}
function templateImage(t){
 if(!liveImages[t.image])liveImages[t.image]=new Promise((ok,bad)=>{let im=new Image();im.onload=()=>ok(im);im.onerror=bad;im.src='/api/image/'+encodeURIComponent(t.image)});
 return liveImages[t.image]}
function sampleRow(){const v=$('liveRow')?.value;return v===''||v==null||!preview.length?null:preview[+v]||null}
function fieldColumns(f){return f.columns&&f.columns.length?f.columns:(f.column?[f.column]:[])}
function sampleValue(f,row){
 const cols=fieldColumns(f);
 if(row&&cols.length){const sep=f.separator??' ';const v=cols.map(c=>String(row[c]??'').trim()).filter(Boolean).join(sep).trim();if(v)return{text:v,sample:false}}
 return{text:f.label||f.type||'Sample',sample:true}}
/* Mirrors render() in app.py: same font file, size in original-image pixels, wrapping, shrink, alignment. */
function layoutText(ctx,f,value,fontName,bw,bh){
 let size=Math.max(6,Math.min(200,parseInt(f.font_size||20)));const fit=f.fit_mode||'exact';
 const multiline=!!f.multiline||f.type==='address'||fit==='wrap';
 const setFont=()=>ctx.font=`${size}px ${fontName}`;setFont();
 const tw=t=>ctx.measureText(t).width;
 const wrap=()=>{let out=[];(value.split(/\r?\n/).length?value.split(/\r?\n/):[value]).forEach(par=>{let cur='';par.split(/\s+/).filter(Boolean).forEach(w=>{let c=(cur+' '+w).trim();if(!cur||tw(c)<=bw)cur=c;else{out.push(cur);cur=w}});if(cur)out.push(cur)});return out};
 let lines;
 if(multiline)lines=wrap();else{lines=[value];if(fit==='shrink')while(size>6&&tw(value)>bw){size--;setFont()}}
 const lh=s=>Math.max(s+3,Math.floor(s*1.25));
 let lineH=lh(size),maxLines=Math.max(1,Math.floor(bh/lineH));
 if(lines.length>maxLines&&fit==='shrink'){
  while(size>6&&lines.length>Math.max(1,Math.floor(bh/lh(size)))){size--;setFont();lineH=lh(size);if(multiline)lines=wrap()}
  maxLines=Math.max(1,Math.floor(bh/lineH))}
 const dropped=Math.max(0,lines.length-maxLines);lines=lines.slice(0,maxLines);
 const widest=Math.max(0,...lines.map(tw));
 return{lines,size,lineH,dropped,widest,overflowW:Math.max(0,Math.round(widest-bw)),overflowH:Math.max(0,lines.length*lineH-bh)}}
async function livePreview(){
 const sel=$('liveTemplate'),canvas=$('liveCanvas');if(!sel||!canvas)return;
 const t=templates.find(x=>x.id===sel.value);const token=++liveToken;
 if(!t){canvas.width=canvas.height=0;$('liveInfo').textContent='Select a template above.';return}
 const im=await templateImage(t).catch(()=>null);if(!im||token!==liveToken)return;
 const fonts={};for(const f of t.fields||[]){if(f.type!=='photo'){const k=(f.font_family||'sans')+'|'+(f.font_style||'regular');fonts[k]=fonts[k]||await ensureFont(f.font_family,f.font_style)}}
 if(token!==liveToken)return;
 const W=im.naturalWidth,H=im.naturalHeight;canvas.width=W;canvas.height=H;
 const ctx=canvas.getContext('2d');ctx.drawImage(im,0,0);const row=sampleRow();
 const stroke=Math.max(1,Math.round(W/700));
 (t.fields||[]).forEach((f,i)=>{
  const x=Math.round(f.x*W),y=Math.round(f.y*H),bw=Math.max(1,Math.round(f.w*W)),bh=Math.max(1,Math.round(f.h*H));
  const focused=liveFocus===fieldKey(t,i);let status;
  if(f.type==='photo'){ctx.fillStyle='#2459d322';ctx.fillRect(x,y,bw,bh);ctx.fillStyle='#2459d3';ctx.font=`${Math.max(10,Math.min(bw,bh)/6)}px sans-serif`;ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('Photo',x+bw/2,y+bh/2);ctx.textAlign='left';status={ok:true,text:`Photo box ${bw} × ${bh}px`}}
  else{
   const v=sampleValue(f,row);const fn=fonts[(f.font_family||'sans')+'|'+(f.font_style||'regular')];
   const L=layoutText(ctx,f,v.text,fn,bw,bh);const total=L.lines.length*L.lineH;const va=f.vertical_align||'top';
   const sy=va==='middle'?y+Math.max(0,Math.floor((bh-total)/2)):va==='bottom'?y+Math.max(0,bh-total):y;
   ctx.textBaseline='alphabetic';const asc=ctx.measureText('Hg').fontBoundingBoxAscent??L.size*.93;
   ctx.fillStyle=f.text_color||'#141414';ctx.globalAlpha=v.sample?.55:1;
   L.lines.forEach((ln,n)=>{const lw=ctx.measureText(ln).width,al=f.text_align||'left';const tx=al==='center'?x+Math.max(0,Math.floor((bw-lw)/2)):al==='right'?x+Math.max(0,bw-lw):x;ctx.fillText(ln,tx,sy+n*L.lineH+asc)});
   ctx.globalAlpha=1;
   const bad=L.overflowW>0||L.overflowH>0||L.dropped>0;
   const notes=[];if(L.overflowW)notes.push(`${L.overflowW}px too wide`);if(L.overflowH)notes.push(`${L.overflowH}px too tall`);if(L.dropped)notes.push(`${L.dropped} line(s) cut off`);
   status={ok:!bad,text:`Box ${bw} × ${bh}px · font ${L.size}px${L.size!==parseInt(f.font_size||20)?' (shrunk)':''} · line ${L.lineH}px`+(bad?' · ⚠ '+notes.join(', '):' · fits')+(v.sample?' · showing label (no data mapped)':'')}}
  ctx.setLineDash(focused?[]:[stroke*4,stroke*3]);ctx.lineWidth=focused?stroke*3:stroke;
  ctx.strokeStyle=!status.ok?'#d22':focused?'#2459d3':'#16834b';ctx.strokeRect(x,y,bw,bh);ctx.setLineDash([]);
  const card=document.querySelector(`[data-field-key="${CSS.escape(fieldKey(t,i))}"] .fit-status`);if(card){card.textContent=status.text;card.classList.toggle('bad',!status.ok)}
 });
 applyLiveZoom();
 $('liveInfo').textContent=`${W} × ${H}px · fonts are in image pixels`+(row?'':' · showing field labels (load data for real values)')}
function applyLiveZoom(){const c=$('liveCanvas');if(!c)return;c.style.width=liveZoom?Math.round(c.width*liveZoom)+'px':'100%';$('liveZoomLabel').textContent=liveZoom?Math.round(liveZoom*100)+'%':'Fit'}
async function fitFontToBox(t,f){
 const im=await templateImage(t);const W=im.naturalWidth,H=im.naturalHeight;const bw=Math.max(1,Math.round(f.w*W)),bh=Math.max(1,Math.round(f.h*H));
 const fn=await ensureFont(f.font_family,f.font_style);const ctx=document.createElement('canvas').getContext('2d');const v=sampleValue(f,sampleRow()).text;
 const fits=s=>{const L=layoutText(ctx,{...f,font_size:s,fit_mode:f.fit_mode==='shrink'?'exact':f.fit_mode},v,fn,bw,bh);return!L.overflowW&&!L.overflowH&&!L.dropped};
 let lo=FONT_MIN,hi=FONT_MAX;if(!fits(lo))return lo;while(lo<hi){const m=Math.ceil((lo+hi)/2);if(fits(m))lo=m;else hi=m-1}return lo}
function liveControls(activeTemplates){
 const sel=$('liveTemplate'),old=sel.value;sel.innerHTML='';
 activeTemplates.forEach(t=>{let o=document.createElement('option');o.value=t.id;o.textContent=t.name;sel.append(o)});
 if([...sel.options].some(o=>o.value===old))sel.value=old;
 const rs=$('liveRow'),oldR=rs.value;rs.innerHTML='';
 if(preview.length)preview.forEach((_,i)=>{let o=document.createElement('option');o.value=i;o.textContent='Row '+(i+1);rs.append(o)});
 else{let o=document.createElement('option');o.value='';o.textContent='Field labels (no data yet)';rs.append(o)}
 if([...rs.options].some(o=>o.value===oldR))rs.value=oldR;}
function mappingUI(){
 let sel=$('bulkTemplateSelect');sel.innerHTML='';
 if(!selectionInitialized){selectedIds=new Set(templates.map(t=>t.id));selectionInitialized=true}
 templates.forEach(t=>{let l=document.createElement('label');l.className='template-check';let c=document.createElement('input');c.type='checkbox';c.dataset.templateCheck='1';c.value=t.id;c.checked=selectedIds.has(t.id);c.onchange=()=>{if(c.checked)selectedIds.add(t.id);else selectedIds.delete(t.id);mappingUI()};l.append(c,document.createTextNode(t.name));sel.append(l)});
 let activeTemplates=templates.filter(t=>selectedTemplateIds().includes(t.id));
 liveControls(activeTemplates);
 let chips=$('chips');chips.innerHTML='';columns.forEach(col=>{let b=document.createElement('span');b.className='chip';b.textContent=col;b.draggable=true;b.ondragstart=e=>e.dataTransfer.setData('text/plain',col);chips.append(b)});
 if(!columns.length)chips.innerHTML='<p class="hint">Load data in step 1 to see columns.</p>';
 let targets=$('targets');targets.innerHTML='';
 activeTemplates.forEach(t=>t.fields.forEach((f,fi)=>{
  const key=fieldKey(t,fi);const changed=()=>scheduleLive();
  let r=document.createElement('div');r.className='target mapping-target'+(liveFocus===key?' focused':'');r.dataset.fieldKey=key;
  r.onclick=e=>{if(liveFocus===key&&$('liveTemplate').value===t.id)return;liveFocus=key;document.querySelectorAll('.mapping-target.focused').forEach(x=>x.classList.remove('focused'));r.classList.add('focused');if($('liveTemplate').value!==t.id)$('liveTemplate').value=t.id;scheduleLive()};
  r.ondragover=e=>{e.preventDefault();r.classList.add('dragover')};r.ondragleave=()=>r.classList.remove('dragover');
  r.ondrop=e=>{e.preventDefault();let col=e.dataTransfer.getData('text/plain');if(f.mapping_mode==='concat'){f.columns=f.columns||[];if(!f.columns.includes(col))f.columns.push(col)}else{f.column=col;f.columns=[]}liveFocus=key;mappingUI()};
  let title=document.createElement('b');title.textContent=t.name+' / '+f.label;r.append(title);
  let fitStatus=document.createElement('div');fitStatus.className='fit-status';r.append(fitStatus);
  let mode=document.createElement('select');[['single','Single column'],['concat','Concatenate columns']].forEach(([v,label])=>{let o=document.createElement('option');o.value=v;o.textContent=label;mode.append(o)});mode.value=f.mapping_mode||((f.columns||[]).length>1?'concat':'single');mode.onchange=()=>{f.mapping_mode=mode.value;if(mode.value==='single'){f.column=(f.columns||[])[0]||f.column||'';f.columns=[]}else{f.columns=f.column?[f.column]:[];f.column=''}mappingUI()};r.append(mode);
  let first=document.createElement('select');let blank=document.createElement('option');blank.value='';blank.textContent='Choose first / source column';first.append(blank);columns.forEach(col=>{let o=document.createElement('option');o.value=col;o.textContent=col;first.append(o)});
  first.value=mode.value==='concat'?(f.columns||[])[0]||'':f.column||'';first.onchange=()=>{if(mode.value==='concat'){f.columns=[first.value,...(f.columns||[]).slice(1)].filter(Boolean)}else f.column=first.value;changed()};r.append(first);
  if(mode.value==='concat'){let second=document.createElement('select');let b2=document.createElement('option');b2.value='';b2.textContent='Choose second column';second.append(b2);columns.forEach(col=>{let o=document.createElement('option');o.value=col;o.textContent=col;second.append(o)});second.value=(f.columns||[])[1]||'';second.onchange=()=>{f.columns=[first.value,second.value].filter(Boolean);f.column='';changed()};r.append(second);let sep=document.createElement('input');sep.className='mapping-separator';sep.value=f.separator??' ';sep.placeholder='Separator (space by default)';sep.title='Text inserted between values';sep.oninput=()=>{f.separator=sep.value;changed()};r.append(sep)}
  if(f.type==='photo'){targets.append(r);return}
  let style=document.createElement('div');style.className='field-style-controls';
  const addControl=(label,node)=>{let wrap=document.createElement('label');wrap.textContent=label;wrap.append(node);style.append(wrap)};
  let sizeWrap=document.createElement('div');sizeWrap.className='size-control';
  let size=document.createElement('input');size.type='number';size.min=FONT_MIN;size.max=FONT_MAX;size.value=f.font_size||24;
  let slider=document.createElement('input');slider.type='range';slider.min=FONT_MIN;slider.max=FONT_MAX;slider.value=size.value;
  const setSize=v=>{v=Math.max(FONT_MIN,Math.min(FONT_MAX,Math.round(+v||24)));f.font_size=v;size.value=v;slider.value=v;changed()};
  size.oninput=()=>{if(size.value!=='')setSize(size.value)};size.onchange=()=>setSize(size.value);slider.oninput=()=>setSize(slider.value);
  let auto=document.createElement('button');auto.type='button';auto.className='secondary fit-btn';auto.textContent='Fit to box';auto.title='Largest font size where the sample text fits inside the selected rectangle';
  auto.onclick=async e=>{e.stopPropagation();liveFocus=key;setSize(await fitFontToBox(t,f))};
  sizeWrap.append(size,slider,auto);addControl('Font size (image px)',sizeWrap);
  let family=document.createElement('select');[['sans','Sans'],['serif','Serif'],['mono','Monospace']].forEach(([v,l])=>{let o=document.createElement('option');o.value=v;o.textContent=l;family.append(o)});family.value=f.font_family||'sans';family.onchange=()=>{f.font_family=family.value;changed()};addControl('Font family',family);
  let styleSelect=document.createElement('select');[['regular','Regular'],['bold','Bold'],['italic','Italic'],['bold_italic','Bold italic']].forEach(([v,l])=>{let o=document.createElement('option');o.value=v;o.textContent=l;styleSelect.append(o)});styleSelect.value=f.font_style||'regular';styleSelect.onchange=()=>{f.font_style=styleSelect.value;changed()};addControl('Font style',styleSelect);
  let align=document.createElement('select');[['left','Left'],['center','Center'],['right','Right']].forEach(([v,l])=>{let o=document.createElement('option');o.value=v;o.textContent=l;align.append(o)});align.value=f.text_align||'left';align.onchange=()=>{f.text_align=align.value;changed()};addControl('Alignment',align);
  let valign=document.createElement('select');[['top','Top'],['middle','Middle'],['bottom','Bottom']].forEach(([v,l])=>{let o=document.createElement('option');o.value=v;o.textContent=l;valign.append(o)});valign.value=f.vertical_align||'top';valign.onchange=()=>{f.vertical_align=valign.value;changed()};addControl('Vertical',valign);
  let color=document.createElement('input');color.type='color';color.value=f.text_color||'#141414';color.oninput=()=>{f.text_color=color.value;changed()};addControl('Text color',color);
  let fit=document.createElement('select');[['exact','Exact size (do not shrink)'],['shrink','Shrink to fit field'],['wrap','Wrap at selected size']].forEach(([v,l])=>{let o=document.createElement('option');o.value=v;o.textContent=l;fit.append(o)});fit.value=f.fit_mode||'exact';fit.onchange=()=>{f.fit_mode=fit.value;changed()};addControl('Text fitting',fit);
  let multi=document.createElement('input');multi.type='checkbox';multi.checked=!!f.multiline;multi.onchange=()=>{f.multiline=multi.checked;changed()};addControl('Wrap text',multi);
  r.append(style);targets.append(r);
 }));
 scheduleLive();
}
$('liveTemplate').onchange=()=>{liveFocus=null;scheduleLive()};$('liveRow').onchange=scheduleLive;
$('liveZoomIn').onclick=()=>{const c=$('liveCanvas');const cur=liveZoom||c.clientWidth/c.width;liveZoom=Math.min(4,cur*1.25);applyLiveZoom()};
$('liveZoomOut').onclick=()=>{const c=$('liveCanvas');const cur=liveZoom||c.clientWidth/c.width;liveZoom=Math.max(.1,cur/1.25);applyLiveZoom()};
$('liveZoomFit').onclick=()=>{liveZoom=0;applyLiveZoom()};$('liveZoom100').onclick=()=>{liveZoom=1;applyLiveZoom()};
$('liveCanvas').onclick=e=>{const t=templates.find(x=>x.id===$('liveTemplate').value);if(!t)return;const c=$('liveCanvas'),r=c.getBoundingClientRect();const px=(e.clientX-r.left)/r.width,py=(e.clientY-r.top)/r.height;
 const i=(t.fields||[]).findIndex(f=>px>=f.x&&px<=f.x+f.w&&py>=f.y&&py<=f.y+f.h);if(i<0)return;liveFocus=fieldKey(t,i);
 const card=document.querySelector(`[data-field-key="${CSS.escape(liveFocus)}"]`);document.querySelectorAll('.mapping-target.focused').forEach(x=>x.classList.remove('focused'));if(card){card.classList.add('focused');card.scrollIntoView({behavior:'smooth',block:'center'})}scheduleLive()};
async function persistMappings(){
 const chosen=selectedTemplateIds();
 if(!chosen.length)throw new Error('Select at least one template.');
 const targets=templates.filter(t=>chosen.includes(t.id));
 for(const t of targets){
  let response=await fetch('/api/template-save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:t.id,name:t.name,fields:t.fields})});
  if(!response.ok){let data=await response.json();throw new Error(data.error||'Could not save field mappings.')}
 }
 await refresh();
 // refresh() replaces the template objects; rebuild the cards so later edits are not lost.
 if(!$('step3').classList.contains('hidden'))mappingUI();
}
$('saveMappings').onclick=async()=>{try{await persistMappings();msg('mappingStatus','Mappings and font settings saved. Preview will use these settings.')}catch(e){msg('mappingStatus',e.message,true)}};
function previewUI(){let s=$('previewTemplate');let old=s.value;s.innerHTML='';let chosen=selectedTemplateIds();templates.filter(t=>!chosen.length||chosen.includes(t.id)).forEach(t=>{let o=document.createElement('option');o.value=t.id;o.textContent=t.name;s.append(o)});if([...s.options].some(o=>o.value===old))s.value=old}
$('renderPreview').onclick=async()=>{
 try{
  await persistMappings();
  let rowNumber=Math.max(1,+$('previewRow').value||1);
  let r=await fetch('/api/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({template_id:$('previewTemplate').value,row:rowNumber-1})});
  let d=await r.json();if(!r.ok)return msg('validation',d.error,true);
  $('validation').textContent=`Previewing spreadsheet record ${d.row} of ${d.rows}. Image dimensions: ${d.width} × ${d.height}px. Font and concatenation settings have been applied.`;
  $('previewResult').innerHTML='';let image=document.createElement('img');image.src=d.url+'?v='+Date.now();image.alt='Completed form preview';image.className='large-preview';$('previewResult').append(image);
 }catch(e){msg('validation',e.message,true)}
};
$('generate').onclick=async()=>{
 try{
  await persistMappings();
  const chosen=selectedTemplateIds();
  let r=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({template_ids:chosen})});
  let d=await r.json();if(!r.ok)return msg('generateStatus',d.error,true);
  msg('generateStatus',`Successfully generated ${d.count} forms from ${rows} spreadsheet records. One output was created for each input row.`);
  $('zip').href=d.zip;$('manifest').href=d.manifest;$('zip').textContent='Download all forms (ZIP)';$('manifest').textContent='Download manifest (CSV)';$('zip').classList.remove('hidden');$('manifest').classList.remove('hidden');
 }catch(e){msg('generateStatus',e.message,true)}
};refresh();

$('fontSize').oninput=()=>active&&paint();$('fieldLabel').oninput=()=>active&&box&&paint();
