/* ================= Aiki: Files ================= */
const FILE_ICON={doc:'doc',sheet:'table',image:'image',pdf:'doc',other:'files'};
const MIME={csv:'text/csv;charset=utf-8',tsv:'text/tab-separated-values;charset=utf-8',txt:'text/plain;charset=utf-8',md:'text/markdown;charset=utf-8',json:'application/json;charset=utf-8',log:'text/plain;charset=utf-8',png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',gif:'image/gif',webp:'image/webp',svg:'image/svg+xml',pdf:'application/pdf'};
const extOf=n=>(n.split('.').pop()||'').toLowerCase();
const fileById=id=>W().files.find(f=>f.id===id);
const folderById=id=>W().folders.find(f=>f.id===id);
const urlCache=new Map();
async function blobOf(f){if(f.blob){const b=await idb.get(f.id);if(!b)return null;return b.type?b:new Blob([b],{type:(MIME[extOf(f.name)]||'').split(';')[0]})}return new Blob([(extOf(f.name)==='csv'?'﻿':'')+(f.text||'')],{type:MIME[extOf(f.name)]||'text/plain;charset=utf-8'})}
async function urlOf(f){if(urlCache.has(f.id))return urlCache.get(f.id);const b=await blobOf(f);if(!b)return null;const u=URL.createObjectURL(b);urlCache.set(f.id,u);return u}

/* read a File from the device into the workspace (used by Files and Chat) */
async function ingestFile(file,o={}){
  if(SRV.on)return serverIngest(file,o);
  if(file.size>25*1048576){toast(`${file.name} is bigger than 25 MB, so I skipped it.`,'err');return null}
  const kind=fileKind(file.name),asText=isTextName(file.name)&&file.size<=1.5*1048576;let rec;
  try{
    if(asText){const t=(await file.text()).replace(/^﻿/,'');mut(()=>{rec=addFile({name:file.name,kind,folder:o.folder||null,size:file.size,text:t,todo:o.todo||undefined});logActivity(`You added ${file.name}`,'me')},{silent:true})}
    else{mut(()=>{rec=addFile({name:file.name,kind,folder:o.folder||null,size:file.size,text:'',blob:true,todo:o.todo||undefined});logActivity(`You added ${file.name}`,'me')},{silent:true});await idb.put(rec.id,file)}
  }catch(e){console.error(e);toast(`I could not read ${file.name}.`,'err');return null}
  return rec}
async function uploadMany(files){let n=0;for(const f of files){if(await ingestFile(f,{folder:ui.folder}))n++}if(n){toast(n===1?'File added':n+' files added');rerender()}}
CH.fileUpload=async el=>{const files=[...el.files];el.value='';await uploadMany(files)};
A.pickFile=()=>{const i=$('#fileinp');i&&i.click()};

/* ---------- list ---------- */
const FILTERS=[['all','All'],['doc','Documents'],['sheet','Sheets'],['image','Images'],['other','Other']];
function tileHtml(f){const folder=f.folder&&folderById(f.folder);return `<div class="ak-filetile"><button type="button" class="tile-main" data-act="openFile" data-id="${f.id}" aria-label="Open ${esc(f.name)}"><div class="thumb"${f.kind==='image'?` data-thumb="${f.id}"`:''}>${ic(FILE_ICON[f.kind]||'files','ak-ic--lg')}</div><div class="name" title="${esc(f.name)}">${esc(f.name)}</div></button><div class="ak-row"><span class="ak-help ak-grow clip">${fmtSize(f.size||0)} · ${ago(f.edited||f.at)}${ui.fileQ||ui.fileFilter!=='all'?(folder?' · '+esc(folder.name):''):''}</span>${f.vis==='shared'?`<span class="ak-chip">Shared</span>`:''}<button type="button" class="iconbtn" style="min-width:36px;min-height:36px" data-act="fileMenu" data-id="${f.id}" aria-haspopup="menu" aria-label="Options for ${esc(f.name)}">${ic('more','ak-ic--sm')}</button></div></div>`}
function filesBody(){const ws=W(),q=(ui.fileQ||'').toLowerCase().trim(),F=ui.fileFilter,flat=!!q||F!=='all';
  const fl=ws.files.filter(f=>(!(f.todo||f.policy||f.doc)||!!q)&&(ui.folder?f.folder===ui.folder:(flat?true:!f.folder))&&(F==='all'||f.kind===F||(F==='other'&&!['doc','sheet','image'].includes(f.kind)))&&(!q||f.name.toLowerCase().includes(q))).sort((a,b)=>(b.edited||b.at)-(a.edited||a.at));
  const folders=!ui.folder&&!flat?ws.folders.slice().sort((a,b)=>a.name.localeCompare(b.name)):[];
  const drop=`<div class="ak-drop${ws.files.length?' compact':''}" data-act="pickFile" role="button" tabindex="0" data-key="row" id="dropzone">${ic('up','ak-ic--lg')}<strong>Drop files here, or tap to choose</strong><span class="ak-help">CSV, text, images and PDFs. Up to 25 MB each. Helpers can read CSV and text files.</span></div>`;
  let h='';
  if(!ws.files.length&&!ws.folders.length)return drop;
  h+=drop;
  if(folders.length)h+=`<div><div class="ak-overline" style="margin:var(--space-4) 0 var(--space-2)">Folders</div><div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(220px,1fr))">${folders.map(d=>`<div class="ak-folder"><button type="button" class="tile-main" style="flex-direction:row;align-items:center;gap:12px" data-act="openFolder" data-id="${d.id}" aria-label="Open folder ${esc(d.name)}"><span class="ico">${ic('files')}</span><span class="ak-grow"><span class="name" style="display:block;font:600 15px/20px var(--font-sans)">${esc(d.name)}</span><span class="ak-help">${plural(ws.files.filter(f=>f.folder===d.id).length,'file')} · ${d.vis==='shared'?'Shared':'Private'}</span></span></button><button type="button" class="iconbtn" data-act="folderMenu" data-id="${d.id}" aria-haspopup="menu" aria-label="Options for ${esc(d.name)}">${ic('more','ak-ic--sm')}</button></div>`).join('')}</div></div>`;
  h+=`<div>${folders.length||fl.length?`<div class="ak-overline" style="margin:var(--space-4) 0 var(--space-2)">${ui.folder?'Files in this folder':flat?'Matching files':'Files'}</div>`:''}${fl.length?`<div class="filegrid">${fl.map(tileHtml).join('')}</div>`:`<div class="ak-muted" style="padding:var(--space-4) 0">${flat?'No files match.':ui.folder?'This folder is empty. Drop files here to add them.':'No loose files here yet.'}</div>`}</div>`;
  const total=ws.files.reduce((s,f)=>s+(f.size||0),0);
  h+=`<p class="ak-help" style="margin-top:var(--space-5)">${plural(ws.files.length,'file')}, ${fmtSize(total)}. ${SRV.on?'Files are saved to your Aiki account.':'Files are kept in this browser on this device. Clearing your browser data removes them, so download anything you cannot lose.'}</p>`;
  return h}
function paintFiles(){const b=$('#files-body');if(!b)return;b.innerHTML=filesBody();$$('[data-thumb]',b).forEach(async n=>{const f=fileById(n.dataset.thumb);if(!f)return;const u=await urlOf(f);if(u&&document.contains(n))n.innerHTML=`<img alt="" src="${u}">`})}
V.files={title:()=>'Files',render(el,r){
  if(r.params[0]==='open')return renderFileOpen(el,r.params[1]);
  ui.folder=r.params[0]==='folder'?r.params[1]:null;const fo=ui.folder?folderById(ui.folder):null;if(ui.folder&&!fo){go('/files');return}
  el.innerHTML=`<div class="page">${ui.folder?`<nav class="crumbs" aria-label="Breadcrumb" style="margin-bottom:var(--space-3)"><a href="#/files">Files</a><span aria-hidden="true">/</span><span aria-current="page">${esc(fo.name)}</span></nav>`:''}${pageHead(fo?fo.name:'Files',ui.folder?'':'Everything you and your helpers save',`${!ui.folder?`<button type="button" class="ak-btn ak-btn--secondary" data-act="newFolder">${ic('folderplus','ak-ic--sm')} New folder</button>`:''}<button type="button" class="ak-btn ak-btn--secondary" data-act="newDoc">${ic('doc','ak-ic--sm')} New document</button><button type="button" class="ak-btn" data-act="pickFile">${ic('up','ak-ic--sm')} Upload</button>`)}
   <input type="file" id="fileinp" multiple hidden data-ch="fileUpload" aria-label="Choose files to upload">
   <div class="toolbar" role="search"><input class="ak-input" type="search" placeholder="Search files" aria-label="Search files" value="${esc(ui.fileQ||'')}" data-in="fileQ"><div class="wrap-row" role="group" aria-label="File type">${FILTERS.map(([v,l])=>`<button type="button" class="ak-pill" data-act="fileFilter" data-v="${v}" aria-pressed="${ui.fileFilter===v}">${l}</button>`).join('')}</div></div>
   <div id="files-body">${filesBody()}</div></div>`;
  paintFiles();
  const pg=el.querySelector('.page');pg.ondragover=e=>{if(e.dataTransfer&&[...e.dataTransfer.types].includes('Files')){e.preventDefault();const d=$('#dropzone');d&&d.classList.add('ak-drop--over')}};pg.ondragleave=e=>{if(!pg.contains(e.relatedTarget)){const d=$('#dropzone');d&&d.classList.remove('ak-drop--over')}};pg.ondrop=e=>{if(!e.dataTransfer||!e.dataTransfer.files.length)return;e.preventDefault();const d=$('#dropzone');d&&d.classList.remove('ak-drop--over');uploadMany([...e.dataTransfer.files])}}};
IN.fileQ=el=>{ui.fileQ=el.value;paintFiles()};
A.fileFilter=el=>{ui.fileFilter=el.dataset.v;rerender()};
A.openFolder=el=>go('/files/folder/'+el.dataset.id);
A.openFile=el=>go('/files/open/'+el.dataset.id);
/* Close goes back to where the file was opened from: a chat, a folder or the list. */
addEventListener('hashchange',e=>{const was=e.oldURL.split('#')[1]||'';if(!was.startsWith('/files/open/'))ui.fileFrom=was});
A.fileClose=el=>go(ui.fileFrom||(el.dataset.folder?'/files/folder/'+el.dataset.folder:'/files'));

/* ---------- create / rename / move / delete ---------- */
A.newFolder=()=>dialog({title:'New folder',body:`<div class="ak-field"><label for="nf1">Name</label><input id="nf1" name="n" class="ak-input" maxlength="60" placeholder="Invoices" data-autofocus></div><div class="ak-field"><label for="nf2">Who can see it</label><select id="nf2" name="v" class="ak-select"><option value="private">Only me</option><option value="shared">Everyone in this workspace</option></select></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Create folder',fn:d=>{const n=d.val('n').trim();if(!n){toast('Give the folder a name.','err');return false}mut(()=>{addFolder({name:n,vis:d.val('v')});logActivity(`You created the folder “${n}”`,'me')});toast('Folder created')}}]});
A.newDoc=()=>dialog({title:'New document',body:`<div class="ak-field"><label for="nd1">Name</label><input id="nd1" name="n" class="ak-input" maxlength="80" placeholder="Meeting notes" data-autofocus></div><div class="ak-help">It is saved as a text file you can edit here and download.</div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Create',fn:d=>{let n=d.val('n').trim();if(!n){toast('Give the document a name.','err');return false}if(!/\.[a-z0-9]{2,4}$/i.test(n))n+='.txt';let f;mut(()=>{f=addFile({name:n,kind:fileKind(n),folder:ui.folder||null,text:''});logActivity(`You created ${n}`,'me')},{silent:true});go('/files/open/'+f.id)}}]});
function renameDlg(f){dialog({title:'Rename file',body:`<div class="ak-field"><label for="rn1">Name</label><input id="rn1" name="n" class="ak-input" value="${esc(f.name)}" maxlength="100" data-autofocus></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:d=>{const n=d.val('n').trim();if(!n)return false;mut(()=>{f.name=n;f.kind=fileKind(n)})}}]})}
function moveDlg(f){const ws=W();dialog({title:'Move file',body:`<div class="ak-field"><label for="mv1">Folder</label><select id="mv1" name="d" class="ak-select"><option value="">Files (no folder)</option>${ws.folders.map(d=>`<option value="${d.id}"${f.folder===d.id?' selected':''}>${esc(d.name)}</option>`).join('')}</select></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Move',fn:d=>{mut(()=>{f.folder=d.val('d')||null});toast('Moved')}}]})}
A.fileMenu=el=>{const f=fileById(el.dataset.id);if(!f)return;popMenu(el,[{label:'Open',icon:'doc',fn:()=>go('/files/open/'+f.id)},{label:'Download',icon:'download',fn:()=>dl(f)},{label:'Rename',icon:'edit',fn:()=>renameDlg(f)},{label:'Move to folder',icon:'files',fn:()=>moveDlg(f)},{label:f.vis==='shared'?'Make private':'Share with workspace',icon:'users',fn:()=>{mut(()=>{f.vis=f.vis==='shared'?'private':'shared'});toast(f.vis==='shared'?'Shared with your workspace':'Only you can see this now')}},{sep:true},{label:'Delete',icon:'trash',danger:true,fn:()=>delFile(f)}],{align:'right'})};
function delFile(f,after){confirmDlg({title:'Delete this file?',text:`“${f.name}” will be ${SRV.on?'deleted':'removed from this browser'}. This cannot be undone.`,label:'Delete file',danger:true,fn:()=>{const u=urlCache.get(f.id);if(u){URL.revokeObjectURL(u);urlCache.delete(f.id)}idb.del(f.id);mut(()=>{W().files=W().files.filter(x=>x.id!==f.id);logActivity(`You deleted ${f.name}`,'me')});toast('Deleted');after&&after()}})}
A.folderMenu=el=>{const d=folderById(el.dataset.id);if(!d)return;popMenu(el,[{label:'Open',icon:'files',fn:()=>go('/files/folder/'+d.id)},{label:'Rename',icon:'edit',fn:()=>dialog({title:'Rename folder',body:`<div class="ak-field"><label for="rf1">Name</label><input id="rf1" name="n" class="ak-input" value="${esc(d.name)}" data-autofocus></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:x=>{const n=x.val('n').trim();if(!n)return false;mut(()=>{d.name=n})}}]})},{label:d.vis==='shared'?'Make private':'Share with workspace',icon:'users',fn:()=>mut(()=>{d.vis=d.vis==='shared'?'private':'shared'})},{sep:true},{label:'Delete folder',icon:'trash',danger:true,fn:()=>confirmDlg({title:'Delete this folder?',text:'The folder is removed. Files inside move back to Files, they are not deleted.',label:'Delete folder',danger:true,fn:()=>{mut(()=>{W().files.forEach(f=>{if(f.folder===d.id)f.folder=null});W().folders=W().folders.filter(x=>x.id!==d.id)});toast('Folder deleted')}})}],{align:'right'})};
async function dl(f){const b=await blobOf(f);if(!b){toast(SRV.on?'That file could not be loaded. Check your connection and try again.':'That file is no longer stored in this browser.','err');return}const u=URL.createObjectURL(b),a=document.createElement('a');a.href=u;a.download=f.name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),4000)}
A.fileDownload=el=>{const f=fileById(el.dataset.id);f&&dl(f)};
A.askAboutFile=el=>{const f=fileById(el.dataset.id);if(!f)return;ui.chatId=null;ui.helperId=null;ui.draft='';ui.attach=[{id:f.id,name:f.name}];go('/chat')};

/* ---------- open a file ---------- */
let fedT=null;
function saveFileText(id,v){const f=fileById(id);if(!f)return;if(SRV.on){serverSaveText(f,v);return}if(f.blob){f.blob=false;idb.del(id)}mut(()=>{f.text=v;f.size=new Blob([v]).size;f.edited=now()},{silent:true});const s=$('#fsave');if(s)s.textContent='Saved'}
IN.fileEdit=el=>{const s=$('#fsave');if(s)s.textContent='Saving…';clearTimeout(fedT);const id=el.dataset.id,v=el.value;fedT=setTimeout(()=>{fedT=null;saveFileText(id,v)},450)};
addEventListener('beforeunload',()=>{const t=$('#fed');if(fedT&&t){clearTimeout(fedT);saveFileText(t.dataset.id,t.value)}});
A.csvRaw=()=>{ui.csvRaw=!ui.csvRaw;rerender()};
function csvTable(text){const rows=parseCsv(text);if(!rows.length)return '<div class="ak-muted" style="padding:var(--space-4)">This file is empty.</div>';const head=rows[0],body=rows.slice(1,301);return `<div class="csv-wrap" tabindex="0" role="region" aria-label="Spreadsheet preview"><table><thead><tr>${head.map(h=>`<th scope="col">${esc(h)}</th>`).join('')}</tr></thead><tbody>${body.map(r=>`<tr>${head.map((_,i)=>`<td>${esc(r[i]==null?'':r[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>${rows.length>301?`<p class="ak-help">Showing the first 300 of ${rows.length-1} rows.</p>`:''}`}
function renderFileOpen(el,id){
  const f=fileById(id);if(!f){go('/files');return}
  const ext=extOf(f.name),fo=f.folder&&folderById(f.folder),text=isTextName(f.name),csv=/^(csv|tsv)$/.test(ext);
  const sync=!f.blob||(f.text&&f.text!=='');
  const actions=`<button type="button" class="ak-btn" data-act="fileClose" data-folder="${fo?fo.id:''}">${ic('x','ak-ic--sm')} Close</button><button type="button" class="ak-btn ak-btn--secondary" data-act="askAboutFile" data-id="${f.id}">${ic('spark','ak-ic--sm')} Ask a helper</button><button type="button" class="ak-btn ak-btn--secondary" data-act="fileDownload" data-id="${f.id}">${ic('download','ak-ic--sm')} Download</button><button type="button" class="iconbtn" data-act="fileMenu" data-id="${f.id}" aria-haspopup="menu" aria-label="More options">${ic('more')}</button>`;
  let body='';
  if(text&&csv&&!ui.csvRaw)body=`<div class="toolbar" style="margin:0"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="csvRaw">${ic('edit','ak-ic--sm')} Edit as text</button><span class="ak-help">${sync?plural(Math.max(0,parseCsv(f.text||'').length-1),'row'):''}</span></div><div id="fbody">${sync?csvTable(f.text||''):'<div class="ak-muted">Loading…</div>'}</div>`;
  else if(text)body=`${csv?`<div class="toolbar" style="margin:0"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="csvRaw">${ic('table','ak-ic--sm')} Show as table</button></div>`:''}<label class="sr" for="fed">Contents of ${esc(f.name)}</label><textarea id="fed" class="editor" data-in="fileEdit" data-id="${f.id}" spellcheck="true" ${sync?'':'disabled'}></textarea><div class="ak-help" id="fsave" aria-live="polite">${sync?'Changes save on their own':'Loading…'}</div>`;
  else if(f.kind==='image')body=`<img class="preview-img" id="fimg" alt="${esc(f.name)}">`;
  else if(ext==='pdf'){
    /* phones often cannot draw a PDF inside a page (or draw only its first page), so they also get it for their own PDF app */
    const inPage=navigator.pdfViewerEnabled!==false,phone=!inPage||matchMedia('(pointer:coarse)').matches;
    body=`<div class="ak-help" id="fload" role="status">Loading the preview. A large file can take a minute on a slow connection.</div>${phone?`<a class="ak-btn" id="fopen" download="${esc(f.name)}" style="display:none;align-self:flex-start">${ic('doc','ak-ic--sm')} Open in your PDF app</a>`:''}${inPage?`<iframe id="fpdf" title="${esc(f.name)}" style="width:100%;height:70vh;border:1px solid var(--border-hairline);border-radius:var(--radius-md);background:var(--surface-card)"></iframe>`:''}`}
  else body=empty('files','No preview for this file type','You can download it and open it in another app. Helpers can read CSV and text files.',`<button type="button" class="ak-btn" data-act="fileDownload" data-id="${f.id}">${ic('download','ak-ic--sm')} Download</button>`);
  el.innerHTML=`<div class="page"><nav class="crumbs" aria-label="Breadcrumb" style="margin-bottom:var(--space-3)"><a href="#/files">Files</a>${fo?`<span aria-hidden="true">/</span><a href="#/files/folder/${fo.id}">${esc(fo.name)}</a>`:''}<span aria-hidden="true">/</span><span aria-current="page" class="clip">${esc(f.name)}</span></nav>${pageHead(f.name,`${fmtSize(f.size||0)} · edited ${ago(f.edited||f.at)}`,actions)}<div class="ak-stack">${body}</div></div>`;
  const ed=$('#fed');
  const fill=async()=>{const t=await fileText(f);if(ed){ed.value=t;ed.disabled=false;const s=$('#fsave');s&&(s.textContent='Changes save on their own')}else if($('#fbody')){$('#fbody').innerHTML=csvTable(t)}};
  if(ed&&sync)ed.value=f.text||'';else if(text&&!sync)fill();
  if(f.kind==='image')urlOf(f).then(u=>{const i=$('#fimg');if(i&&u)i.src=u});
  if(ext==='pdf')urlOf(f).then(u=>{const i=$('#fpdf'),a=$('#fopen'),n=$('#fload');if(u&&a){a.href=u;a.style.display=''}if(u&&(i||a)){if(i)i.src=u;n&&n.remove()}else if(n)n.textContent='The preview could not be loaded. Check your connection and try again, or use Download.'})}
