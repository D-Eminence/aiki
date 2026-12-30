/* ---------- Applications on other websites: the "Aiki Fill" bookmark, and the small window it opens ---------- */

/* This function runs on the OTHER website, from the person's bookmark, so it must not use anything outside itself.
   It sends the questions (never what is already typed, and never passwords or card or ID numbers) to Aiki's window,
   and puts back only the answers the person sends from there. It never presses a submit button. */
function apFillScript(AIKI){
  if(location.origin===AIKI){alert('Open the application form first, then click Aiki Fill.');return}
  const SECRET=/password|passcode|\bpin\b|\botp\b|one[- ]?time|\bcvv\b|\bcvc\b|card number|\bbvn\b|\bnin\b|account number|national id|passport number|security code/i;
  const CONTROL='input,textarea,select,[contenteditable=""],[contenteditable="true"],[role="radio"],[role="checkbox"]';
  const clean=(s,n)=>String(s||'').replace(/\s+/g,' ').trim().slice(0,n);
  const bare=el=>{const c=el.cloneNode(true);c.querySelectorAll('input,select,textarea,button,option,script,style,svg').forEach(x=>x.remove());return clean(c.textContent,500)};
  const seen=el=>{if(!el.getClientRects().length)return false;const s=el.ownerDocument.defaultView.getComputedStyle(el);return s.visibility!=='hidden'&&s.display!=='none'};
  const byIds=(el,attr)=>clean((el.getAttribute(attr)||'').split(/\s+/).map(id=>{const r=el.getRootNode();const n=id&&r.getElementById&&r.getElementById(id);return n?bare(n):''}).join(' '),500);
  const controls=a=>a.querySelectorAll(CONTROL).length;
  const nearText=el=>{let a=el;for(let n=0;n<4&&a&&a.parentElement;n++){
    const p=a.previousElementSibling;if(p&&!controls(p)&&!p.matches(CONTROL)){const t=bare(p);if(t)return t}
    a=a.parentElement;if(controls(a)>1)break;const t=bare(a);if(t)return t}return ''};
  const labelOf=el=>(el.labels&&el.labels.length?clean([...el.labels].map(bare).join(' '),500):'')||byIds(el,'aria-labelledby')||clean(el.getAttribute('aria-label'),500)||nearText(el)||clean(el.getAttribute('placeholder')||el.getAttribute('name'),200);
  const optionLabel=el=>(el.labels&&el.labels.length?clean([...el.labels].map(bare).join(' '),300):'')||clean(el.getAttribute('aria-label'),300)||byIds(el,'aria-labelledby')||bare(el)||(el.nextSibling?clean(el.nextSibling.textContent,300):'')||clean(el.value,300);
  const groupTitle=els=>{let a=els[0].parentElement;while(a&&!els.every(e=>a.contains(e)))a=a.parentElement;
    const options=new Set(els.flatMap(e=>[e,...(e.labels||[])]));
    for(let n=0;n<4&&a;n++,a=a.parentElement){
      if(controls(a)>els.length)break;
      const legend=a.tagName==='FIELDSET'&&a.querySelector('legend');if(legend)return bare(legend);
      const named=byIds(a,'aria-labelledby')||clean(a.getAttribute('aria-label'),500);if(named)return named;
      const parts=[],walk=node=>{for(const k of node.childNodes){if(options.has(k))continue;if(k.nodeType===3)parts.push(k.textContent);else if(k.nodeType===1&&!/^(SCRIPT|STYLE|SVG)$/i.test(k.tagName))walk(k)}};
      walk(a);const t=clean(parts.join(' '),500);if(t)return t;
      const p=a.previousElementSibling;if(p&&!controls(p)){const s=bare(p);if(s)return s}}
    return ''};

  const roots=[],frames=[];
  const walkRoots=root=>{roots.push(root);root.querySelectorAll('*').forEach(el=>{if(el.shadowRoot)walkRoots(el.shadowRoot);
    if(el.tagName==='IFRAME'){let d=null;try{d=el.contentDocument}catch(e){}if(d&&d.body)walkRoots(d);else if(seen(el)&&el.src)frames.push(el.src)}})};
  walkRoots(document);

  const fields=[],map={},groups=new Map();let skipped=0;
  const add=(type,title,els,extra)=>{title=clean(title,500);const starred=/\*/.test(title);title=clean(title.replace(/\s*\*+\s*/g,' '),500);
    if(!title||SECRET.test(title)||fields.length>=120){skipped++;return}
    const key='k'+(fields.length+1);fields.push({key,type,title,help:extra.help||'',required:!!(extra.required||starred),options:extra.options||[]});map[key]={type,els}};
  const order=[];
  for(const root of roots)for(const el of root.querySelectorAll(CONTROL)){
    if(el.closest('nav,footer,[role="search"],#aiki-fill-panel'))continue;
    const tag=el.tagName,type=(el.getAttribute('type')||'').toLowerCase(),role=el.getAttribute('role'),auto=(el.getAttribute('autocomplete')||'').toLowerCase();
    if(tag==='INPUT'&&/^(hidden|password|submit|button|reset|image|search)$/.test(type))continue;
    if(/cc-|password|one-time-code/.test(auto)){skipped++;continue}
    if(el.disabled||el.readOnly||el.getAttribute('aria-disabled')==='true')continue;
    const native=tag==='INPUT'&&(type==='radio'||type==='checkbox'),aria=tag!=='INPUT'&&(role==='radio'||role==='checkbox');
    if(!seen(el)&&!(native&&el.labels&&[...el.labels].some(seen))&&!(type==='file'&&el.labels&&[...el.labels].some(seen)))continue;
    if(native||aria){
      const kind=native?type:role;
      const holder=el.closest('fieldset,[role="radiogroup"],[role="group"]')||(native&&el.name?el.form||root:el.parentElement&&el.parentElement.parentElement)||root;
      const id=kind+'|'+(native&&el.name?el.name:'');
      let by=groups.get(holder);if(!by){by={};groups.set(holder,by)}
      if(!by[id]){by[id]={kind,els:[]};order.push(by[id])}
      by[id].els.push(el);continue}
    order.push({el})}
  for(const o of order){
    if(o.kind){const els=o.els,options=els.map(optionLabel);
      const single=els.length===1&&o.kind==='checkbox';
      add(o.kind==='radio'?'choice':'checkbox',single?(options[0]||groupTitle(els)):(groupTitle(els)||options.join(' / ')),els,
        {options,required:els.some(e=>e.required||e.getAttribute('aria-required')==='true')});continue}
    const el=o.el,tag=el.tagName,type=(el.getAttribute('type')||'').toLowerCase();
    const title=labelOf(el),help=[],max=Number(el.getAttribute('maxlength'));
    const described=byIds(el,'aria-describedby');if(described)help.push(described);
    if(max>0&&max<100000)help.push('Maximum '+max+' characters.');
    const hint=clean(el.getAttribute('placeholder'),200);if(hint&&hint!==title)help.push('Hint in the box: '+hint);
    if(type==='url')help.push('A web link.');if(type==='email')help.push('An email address.');if(type==='number')help.push('A number only.');
    const extra={help:clean(help.join(' '),1000),required:el.required||el.getAttribute('aria-required')==='true'};
    if(tag==='SELECT'){extra.options=[...el.options].filter(x=>x.value!==''&&!x.disabled).map(x=>clean(x.textContent,300));add(el.multiple?'checkbox':'dropdown',title,[el],extra)}
    else add(type==='file'?'file':type==='date'?'date':type==='time'?'time':tag==='TEXTAREA'||el.isContentEditable?'long':'short',title,[el],extra)}

  const old=window.__aikiFill;if(old){window.removeEventListener('message',old.listen);clearTimeout(old.timer)}
  const panel=(text,build)=>{let p=document.getElementById('aiki-fill-panel');if(p)p.remove();
    p=document.createElement('div');p.id='aiki-fill-panel';p.style.cssText='position:fixed;right:16px;bottom:16px;z-index:2147483647;width:300px;max-width:90vw;background:#fff;color:#1d1c1a;border:1px solid #ccc;border-radius:10px;box-shadow:0 8px 30px rgba(0,0,0,.25);padding:14px;font:14px/1.45 system-ui,sans-serif;text-align:left';
    const line=document.createElement('div');line.textContent=text;p.appendChild(line);if(build)build(p);
    p.appendChild(button('Close',()=>p.remove()));document.body.appendChild(p)};
  const button=(label,fn)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.style.cssText='margin:8px 8px 0 0;padding:6px 12px;border:1px solid #888;border-radius:6px;background:#f4f4f2;color:#1d1c1a;cursor:pointer;font:inherit';b.addEventListener('click',fn);return b};
  if(!fields.length){panel(frames.length?'The form is inside a frame from another site. Open this address in its own tab and click Aiki Fill there: '+frames[0]:'I found no questions on this page. Open the page with the form on it and click Aiki Fill again.');return}

  const address=new URL(location.href);
  [...address.searchParams.keys()].forEach(k=>{if(/token|key|secret|session|sid|auth|code|sig|jwt/i.test(k))address.searchParams.delete(k)});
  const meta=document.querySelector('meta[name="description"]');
  const page={aiki:'fields',url:address.origin+address.pathname+address.search,title:clean(document.title,200),
    about:clean([...document.querySelectorAll('h1,h2')].map(h=>h.textContent).concat(meta?meta.content:'').join(' · '),1500),fields};

  const mark=(el,ok)=>{const box=el.type==='radio'||el.type==='checkbox'?(el.labels&&el.labels[0])||el.parentElement:el;box.style.outline='2px solid '+(ok?'#1f9d55':'#d97706');box.style.outlineOffset='2px'};
  const fire=(el,name)=>el.dispatchEvent(new (el.ownerDocument.defaultView.Event)(name,{bubbles:true}));
  const setValue=(el,value)=>{const w=el.ownerDocument.defaultView;const proto=(el.tagName==='TEXTAREA'?w.HTMLTextAreaElement:el.tagName==='SELECT'?w.HTMLSelectElement:w.HTMLInputElement).prototype;
    Object.getOwnPropertyDescriptor(proto,'value').set.call(el,value);fire(el,'input');fire(el,'change');fire(el,'focusout')};
  const same=(a,b)=>clean(a,300).toLowerCase()===clean(b,300).toLowerCase();
  const fill=values=>{let done=0,check=0;
    for(const key of Object.keys(values)){const f=map[key];if(!f||f.type==='file')continue;
      const v=values[key],list=(Array.isArray(v)?v:[v]).map(String),el=f.els[0];let ok=true;
      try{
        if(f.type==='choice'||(f.type==='checkbox'&&el.tagName!=='SELECT')){
          const names=f.els.map(optionLabel);let hit=0;
          f.els.forEach((e,i)=>{if(!list.some(x=>same(x,names[i])))return;hit++;if(!(e.checked||e.getAttribute('aria-checked')==='true'))e.click();mark(e,true)});
          ok=hit===list.length}
        else if(el.tagName==='SELECT'){const picks=[...el.options].filter(o=>list.some(x=>same(x,o.textContent)));ok=picks.length>0;
          if(ok&&el.multiple){picks.forEach(o=>o.selected=true);fire(el,'input');fire(el,'change')}else if(ok)setValue(el,picks[0].value);mark(el,ok)}
        else if(el.isContentEditable){const d=el.ownerDocument;el.focus();d.execCommand('selectAll');if(!d.execCommand('insertText',false,list.join(', ')))el.textContent=list.join(', ');fire(el,'input');mark(el,true)}
        else{let text=list.join(', ');if(el.type==='number')text=text.replace(/,/g,'').trim();
          if(el.maxLength>0&&text.length>el.maxLength){text=text.slice(0,el.maxLength);ok=false}
          el.focus();setValue(el,text);ok=ok&&el.value===text;mark(el,ok)}
      }catch(e){ok=false}
      if(ok)done++;else check++}
    panel('Aiki filled '+done+' answer'+(done===1?'':'s')+(check?'. Check the '+check+' it could not fill properly (orange, or still empty)':'')+'. Read the form, add any files and ticks yourself, then press Submit yourself.');
    return {done,check}};

  const popup=window.open(AIKI+'/?app=1&t='+Date.now()+'#/applications?fill=1','aikiFill','width=520,height=760');
  const byHand=()=>panel('If Aiki’s window cannot reach this page, carry it across by hand: copy the questions, paste them in Aiki, then paste its answers here.',p=>{
    p.appendChild(button('Copy the questions',()=>navigator.clipboard.writeText(JSON.stringify(page)).then(()=>{},()=>prompt('Copy this',JSON.stringify(page)))));
    const box=document.createElement('textarea');box.placeholder='Paste the answers from Aiki here';box.style.cssText='width:100%;box-sizing:border-box;margin-top:8px;height:60px;font:inherit;background:#fff;color:#1d1c1a;border:1px solid #888;border-radius:6px';p.appendChild(box);
    p.appendChild(button('Fill',()=>{try{const a=JSON.parse(box.value).aikiAnswers;if(a.origin!==location.origin){alert('Those answers were made for '+a.origin+', not this site.');return}fill(a.values)}catch(e){alert('Paste exactly what Aiki copied.')}}))});
  const listen=e=>{if(!popup||e.source!==popup||e.origin!==AIKI||!e.data)return;
    if(e.data.aiki==='ready'){clearTimeout(window.__aikiFill.timer);popup.postMessage(page,AIKI)}
    if(e.data.aiki==='answers'&&e.data.values){const r=fill(e.data.values);popup.postMessage({aiki:'filled',done:r.done,check:r.check},AIKI)}};
  window.addEventListener('message',listen);
  window.__aikiFill={listen,timer:setTimeout(byHand,popup?9000:0)};
}
const apBookmark=()=>'javascript:'+encodeURIComponent('('+apFillScript.toString()+')('+JSON.stringify(location.origin)+')');

/* ---------- Aiki's side of the button ---------- */
window.addEventListener('message',e=>{
  if(!window.opener||e.source!==window.opener||!e.data||typeof e.data!=='object')return;
  if(e.data.aiki==='fields'&&apTakePage(e.data,e.origin)){if(apHere())rerender()}
  if(e.data.aiki==='filled'&&AP.fill&&e.origin===AP.fill.origin){AP.fill.result=e.data;toast(`${plural(e.data.done,'answer')} put on the page${e.data.check?`, ${e.data.check} to check`:''}. Press Submit there yourself.`);if(apHere())rerender()}});
/* the page's address must belong to the site that sent it */
function apTakePage(data,origin){
  try{if(!/^https?:\/\//.test(origin)||new URL(data.url).origin!==origin||!Array.isArray(data.fields)||!data.fields.length)return false}catch(e){return false}
  AP.fill={origin,page:data,id:null,byHand:!window.opener};return true}
function apFillBody(){
  const F=AP.fill,d=AP.data;
  if(!F){
    if(window.opener)window.opener.postMessage({aiki:'ready'},'*');   /* carries nothing; the form page replies with its questions */
    return `<div class="ak-card ak-stack"><p style="margin:0">${window.opener?'Waiting for the form page…':'This window is not connected to a form page.'}</p><label for="ap_hand" class="ak-help">${window.opener?'Nothing happening? ':''}On the form, press “Copy the questions”, then paste here.</label><textarea id="ap_hand" class="ak-textarea" rows="4" data-in="apType" data-k="hand">${esc(APD.hand||'')}</textarea><button type="button" class="ak-btn ak-btn--secondary" style="align-self:flex-start" data-act="apHand">Use these questions</button></div>`}
  const host=apHost(F.page.url),i=F.id&&apItem(F.id);
  if(!i)return `<div class="ak-card ak-stack"><p style="margin:0"><strong>${plural(F.page.fields.length,'question')}</strong> found on <strong>${esc(host)}</strong>. Who is the application for?</p><div class="ak-row" style="flex-wrap:wrap">${['me','org'].map(s=>`<button type="button" class="ak-btn${s==='me'?'':' ak-btn--secondary'}" data-act="apPage" data-v="${s}"${F.busy?' disabled':''}>Draft for ${esc(apName(s))}</button>`).join('')}</div><span class="ak-help">Your answers reach ${esc(host)} only when you press “Fill the page”.</span></div>`;
  return `<div class="ak-banner ak-banner--info" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span>For <strong>${esc(host)}</strong>. ${i.status==='working'||i.status==='queued'?'Drafting now. This can take a few minutes; keep this window open.':'Read the answers, then press “Fill the page”. Only what you see here is sent to that site.'}</span></div>${apCard(i)}`}
A.apHand=()=>{let data;try{data=JSON.parse((APD.hand||'').trim())}catch(e){data=null}
  let origin='';try{origin=new URL(data.url).origin}catch(e){}
  if(!data||data.aiki!=='fields'||!apTakePage(data,origin)){toast('Paste exactly what “Copy the questions” gave you.','err');return}
  AP.fill.byHand=true;delete APD.hand;rerender()};
A.apPage=async el=>{const F=AP.fill;if(!F||F.busy)return;F.busy=true;rerender();
  const p=F.page,fields=p.fields.slice(0,200).map(f=>({key:f.key,type:f.type,title:String(f.title).slice(0,2000),help:String(f.help||'').slice(0,4000),required:!!f.required,options:(f.options||[]).slice(0,300).map(String)}));
  try{const r=await POST(WU('/applications/page'),{url:String(p.url).slice(0,2000),title:String(p.title||'').slice(0,300),about:String(p.about||'').slice(0,4000),scope:el.dataset.v,fields});
    F.id=r.id;ui.apOpen=r.id;ui.apScope=el.dataset.v;AP.seen='';await apLoad()}catch(e){toast(e.message||'That did not work.','err')}
  F.busy=false;rerender()};
A.apPut=()=>{const F=AP.fill,i=F&&apItem(F.id);if(!i)return;
  const values={};for(const f of i.fields){const a=i.answers[f.id];if(a&&f.key&&!f.declaration&&f.type!=='file')values[f.key]=a.value}
  if(!Object.keys(values).length){toast('There are no answers to put on the page yet.','err');return}
  if(F.byHand||!window.opener){apCopy(JSON.stringify({aikiAnswers:{origin:F.origin,values}}),'Copied. Paste it into the box on the form page.');return}
  window.opener.postMessage({aiki:'answers',values},F.origin)};   /* delivered only if that window still shows the same site */
A.apWebsites=()=>{const code=apBookmark();
  const d=dialog({title:'Fill forms on any website',wide:true,body:`<ol style="margin:0;padding-left:1.2em;line-height:28px"><li>Show your bookmarks bar: <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>B</kbd> (<kbd>⌘</kbd> on a Mac).</li><li>Drag this onto the bar, once: <a class="ak-btn ak-btn--sm" id="ap_mark" draggable="true" href="${esc(code)}">Aiki Fill</a></li><li>On any application form, click <strong>Aiki Fill</strong> in the bar. A small Aiki window opens.</li><li>Check the answers there, press <strong>Fill the page</strong>, then press Submit on the form yourself.</li></ol><p class="ak-help" style="margin:0">For a form with several pages, click it again on each page. It never reads passwords or card numbers, and never presses Submit. On a phone it is fiddly, so use a laptop for website forms.</p>`,
    actions:[{label:'Copy the bookmark’s address',kind:'secondary',fn:async()=>{await apCopy(code,'Copied. Make a new bookmark called Aiki Fill and paste this as its address.');return false}},{label:'Done'}]});
  d.el.querySelector('#ap_mark').addEventListener('click',e=>{e.preventDefault();toast('Drag it to your bookmarks bar, do not click it here.')})};
