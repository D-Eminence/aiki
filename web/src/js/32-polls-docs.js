/* ================= Aiki: polls and the documents library (signed-in teams) =================
   Polls: a question with options that people vote on. The server keeps the votes (nobody can vote for somebody else), and shows
   the results to a person once they have voted, when the poll is closed, and always to whoever made it and to admins.
   Documents: product and project documentation the whole team can open, grouped by product or project, with new versions that
   keep the old ones. Both are for teams on the server: the single-person offline app does not have them. */
const LIB_EXT=ATTACH_EXT.concat(['txt','md','ppt','pptx']);
const LIB_ACCEPT=LIB_EXT.map(e=>'.'+e).join(',');
const canWrite=()=>SRV.on&&W()&&W().role!=='guest';
const canManage=x=>!!x&&(x.by==='me'||isAdmin());
const oid=()=>uid('o').replace(/[^A-Za-z0-9_-]/g,'').slice(0,20);
const dayLabel=k=>new Date(fromKey(k)).toLocaleDateString('en-GB',{day:'numeric',month:'short'});

/* ---------- polls ---------- */
const pollRes=p=>((W().pollVotes||{})[p.id])||{};
const pollIsOpen=p=>pollRes(p).open!==undefined?pollRes(p).open:(!p.closed&&!(p.closes&&p.closes<dkey()));
const pollsToVote=()=>(canWrite()?W().polls.filter(p=>p.by!=='me'&&pollIsOpen(p)&&!(pollRes(p).mine||[]).length):[]);
let pollPick={};   /* choices ticked but not saved yet, in a multiple-choice poll */
function pollChips(p){
  const r=pollRes(p),open=pollIsOpen(p),by=p.by==='me'?'You':whoName(p.by);
  return `<div class="wrap-row">${p.multi?'<span class="ak-chip ak-chip--todo">Choose several</span>':''}${p.anon?'<span class="ak-chip ak-chip--todo">Anonymous</span>':''}${open?(p.closes?`<span class="ak-chip ak-chip--progress">${ic('calendar','ak-ic--sm')}Closes ${esc(dayLabel(p.closes))}</span>`:''):`<span class="ak-chip ak-chip--cancelled">Closed</span>`}<span class="ak-help">${esc(by)} · ${ago(p.at)} · ${plural(r.total||0,'vote')}</span></div>`}
function pollBody(p){
  const r=pollRes(p),open=pollIsOpen(p),mine=r.mine||[],show=!!r.counts,total=Math.max(0,Object.values(r.counts||{}).reduce((a,b)=>a+b,0)),voters=r.total||0,can=canWrite()&&open;
  const pick=p.multi?(pollPick[p.id]||mine):mine;
  const opts=p.options.map(o=>{
    const n=show?(r.counts[o.id]||0):0,pct=show&&voters?Math.round(n/voters*100):0,on=pick.includes(o.id);
    const inner=`<span class="mark" aria-hidden="true">${p.multi?(on?ic('check','ak-ic--sm'):''):(on?'<i></i>':'')}</span><span class="grow" style="min-width:0"><span class="otext">${esc(o.text)}</span>${show?`<span class="obar"><span style="width:${pct}%"></span></span>`:''}</span>${show?`<span class="onum">${n}${voters?` · ${pct}%`:''}</span>`:''}`;
    return can?`<button type="button" class="popt${on?' on':''}" role="${p.multi?'checkbox':'radio'}" aria-checked="${on}" data-act="pollPick" data-id="${p.id}" data-o="${o.id}">${inner}</button>`:`<div class="popt static${mine.includes(o.id)?' on':''}">${inner}</div>`}).join('');
  let foot='';
  if(can&&p.multi){const changed=JSON.stringify([...pick].sort())!==JSON.stringify([...mine].sort());foot=`<div class="wrap-row"><button type="button" class="ak-btn ak-btn--sm" data-act="pollSave" data-id="${p.id}"${changed&&pick.length?'':' disabled'}>${mine.length?'Update my vote':'Vote'}</button>${mine.length?`<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="pollWithdraw" data-id="${p.id}">Withdraw my vote</button>`:''}</div>`}
  else if(can&&mine.length)foot=`<div class="wrap-row"><span class="ak-help">Your vote is saved. Tap another option to change it.</span><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="pollWithdraw" data-id="${p.id}">Withdraw my vote</button></div>`;
  else if(can)foot=`<span class="ak-help">${show?'':'Vote to see how everyone is voting.'}</span>`;
  else if(!open&&!show)foot='<span class="ak-help">This poll is closed.</span>';
  else if(canWrite()===false&&open)foot='<span class="ak-help">Guests can read polls but not vote.</span>';
  const who=show&&r.who&&voters?`<details class="pwho"><summary>Who voted</summary>${p.options.map(o=>{const ids=(r.who[o.id]||[]);return `<div><strong>${esc(o.text)}</strong>: ${ids.length?ids.map(i=>esc(whoName(i))).join(', '):'<span class="ak-muted">nobody</span>'}</div>`}).join('')}</details>`:'';
  return `<div class="ak-stack" style="gap:var(--space-2)" role="${p.multi?'group':'radiogroup'}" aria-label="${esc(p.title)}">${opts}</div>${foot}${who}`}
function pollCard(p){
  const manage=canManage(p),open=pollIsOpen(p);
  return `<section class="ak-card ak-stack" aria-label="${esc(p.title)}"><div><h2 class="ak-h3" style="margin:0;overflow-wrap:anywhere">${esc(p.title)}</h2>${p.desc?`<p style="margin:6px 0 0;overflow-wrap:anywhere">${esc(p.desc)}</p>`:''}</div>${pollChips(p)}${pollBody(p)}${manage?`<div class="wrap-row"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="pollEdit" data-id="${p.id}">${ic('edit','ak-ic--sm')} Edit</button>${open?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="pollClose" data-id="${p.id}">Close poll now</button>`:p.closed?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="pollReopen" data-id="${p.id}">Reopen</button>`:''}<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" style="color:var(--danger)" data-act="pollDelete" data-id="${p.id}">${ic('trash','ak-ic--sm')} Delete</button></div>`:''}</section>`}
ui.pollView=ui.pollView||'open';
V.polls={title:()=>'Polls',render(el){
  const ws=W(),all=ws.polls.slice().sort((a,b)=>(b.at||0)-(a.at||0)),open=all.filter(pollIsOpen),closed=all.filter(p=>!pollIsOpen(p)),list=ui.pollView==='closed'?closed:open;
  const add=canWrite()?`<button type="button" class="ak-btn" data-act="newPoll">${ic('plus','ak-ic--sm')} New poll</button>`:'';
  el.innerHTML=`<div class="page">${pageHead('Polls','Ask the team and see what it thinks',add)}
   <div class="ak-seg" role="group" aria-label="Show" style="margin-bottom:var(--space-4)">${[['open','Open ('+open.length+')'],['closed','Closed ('+closed.length+')']].map(([v,l])=>`<button type="button" data-act="pollView" data-v="${v}" aria-pressed="${ui.pollView===v}">${l}</button>`).join('')}</div>
   <div class="ak-stack" style="gap:var(--space-4)">${list.length?list.map(pollCard).join(''):empty('poll',ui.pollView==='closed'?'No closed polls':'No open polls',canWrite()?'Ask the team where to meet, which feature to build first, or anything else. Everyone is told when a poll starts.':'When someone starts a poll, it shows up here.',ui.pollView==='closed'?'':add)}</div></div>`}};
A.pollView=el=>{ui.pollView=el.dataset.v;rerender()};
async function sendVote(p,choices){
  try{const j=await POST(WU('/polls/'+encodeURIComponent(p.id)+'/vote'),{choices});W().pollVotes[p.id]=j.results;delete pollPick[p.id];rerender();Sync.pull().catch(()=>{});return true}
  catch(e){errToast(e);if(e&&e.code==='closed')Sync.pull().then(rerender).catch(()=>{});return false}}
A.pollPick=el=>{
  const p=W().polls.find(x=>x.id===el.dataset.id);if(!p)return;const o=el.dataset.o;
  if(!p.multi){sendVote(p,[o]).then(ok=>ok&&toast('Vote saved'));return}
  const cur=(pollPick[p.id]||(pollRes(p).mine||[])).slice(),i=cur.indexOf(o);if(i>=0)cur.splice(i,1);else cur.push(o);pollPick[p.id]=cur;
  const y=window.scrollY;rerender();window.scrollTo(0,y);const b=$(`[data-act=pollPick][data-id="${p.id}"][data-o="${o}"]`);b&&b.focus()};
A.pollSave=el=>{const p=W().polls.find(x=>x.id===el.dataset.id);if(p)sendVote(p,pollPick[p.id]||[]).then(ok=>ok&&toast('Vote saved'))};
A.pollWithdraw=el=>{const p=W().polls.find(x=>x.id===el.dataset.id);if(p)sendVote(p,[]).then(ok=>ok&&toast('Vote withdrawn'))};
A.pollClose=el=>{const p=W().polls.find(x=>x.id===el.dataset.id);if(!p)return;confirmDlg({title:'Close this poll?',text:'Nobody can vote after this, and everyone can see the results.',label:'Close poll',fn:()=>{mut(()=>{p.closed=true});Sync.kick();toast('Poll closed')}})};
A.pollReopen=el=>{const p=W().polls.find(x=>x.id===el.dataset.id);if(!p)return;mut(()=>{p.closed=false;if(p.closes&&p.closes<dkey())p.closes=null});Sync.kick();toast('Poll reopened')};
A.pollDelete=el=>{const p=W().polls.find(x=>x.id===el.dataset.id);if(!p)return;confirmDlg({title:'Delete this poll?',text:`“${p.title}” and all its votes are removed. This cannot be undone.`,label:'Delete poll',danger:true,fn:()=>{mut(()=>{W().polls=W().polls.filter(x=>x.id!==p.id)});toast('Poll deleted')}})};
function pollFields(p){
  const locked=!!p&&(pollRes(p).total||0)>0,opts=p?p.options.map(o=>({id:o.id,text:o.text})):[{id:oid(),text:''},{id:oid(),text:''},{id:oid(),text:''}];
  const row=(o,i)=>`<div class="ak-row" data-orow="${esc(o.id)}"><input class="ak-input" data-opt maxlength="100" value="${esc(o.text)}" placeholder="Option ${i+1}" aria-label="Option ${i+1}"${locked?' disabled':''}>${locked?'':`<button type="button" class="iconbtn" data-orm aria-label="Remove option ${i+1}">${ic('x')}</button>`}</div>`;
  return `<div class="ak-field"><label for="pl_t">Question</label><input id="pl_t" name="title" class="ak-input" maxlength="200" value="${esc(p?p.title:'')}" placeholder="Where should the team lunch be?" data-autofocus></div>
   <div class="ak-field"><label for="pl_d">Details (optional)</label><textarea id="pl_d" name="desc" class="ak-textarea" rows="2" maxlength="1000">${esc(p?p.desc:'')}</textarea></div>
   <div class="ak-field"><span style="font:600 14px/20px var(--font-sans)" id="pl_ol">Options</span><div class="ak-stack" style="gap:var(--space-2)" id="pl_opts" aria-labelledby="pl_ol">${opts.map(row).join('')}</div>${locked?'<span class="ak-help">Votes have been cast, so the options cannot change any more.</span>':`<div><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" id="pl_add">${ic('plus','ak-ic--sm')} Add option</button></div>`}</div>
   <label class="ak-switchrow" for="pl_m" style="cursor:pointer"><input type="checkbox" id="pl_m" name="multi" ${p&&p.multi?'checked':''}${locked?' disabled':''} style="width:22px;height:22px;flex:none"><span>People can choose more than one option</span></label>
   <label class="ak-switchrow" for="pl_a" style="cursor:pointer"><input type="checkbox" id="pl_a" name="anon" ${p&&p.anon?'checked':''}${locked?' disabled':''} style="width:22px;height:22px;flex:none"><span>Anonymous: nobody sees who voted for what</span></label>
   <div class="ak-field"><label for="pl_c">Closes on (optional)</label><input id="pl_c" name="closes" type="date" class="ak-input" value="${esc((p&&p.closes)||'')}"><span class="ak-help">After this day nobody can vote. You can also close the poll yourself.</span></div>`}
function wirePollDialog(ctl,locked){
  if(locked)return;
  const box=ctl.$('#pl_opts'),renum=()=>[...box.querySelectorAll('[data-orow]')].forEach((r,i)=>{const inp=r.querySelector('[data-opt]');inp.placeholder='Option '+(i+1);inp.setAttribute('aria-label','Option '+(i+1));const b=r.querySelector('[data-orm]');b&&b.setAttribute('aria-label','Remove option '+(i+1))});
  ctl.el.addEventListener('click',e=>{
    if(e.target.closest('#pl_add')){const n=box.querySelectorAll('[data-orow]').length;if(n>=10){toast('A poll can have up to 10 options.','err');return}
      const d=document.createElement('div');d.className='ak-row';d.dataset.orow=oid();d.innerHTML=`<input class="ak-input" data-opt maxlength="100" aria-label="Option ${n+1}" placeholder="Option ${n+1}"><button type="button" class="iconbtn" data-orm aria-label="Remove option ${n+1}">${ic('x')}</button>`;box.appendChild(d);d.querySelector('input').focus();return}
    const rm=e.target.closest('[data-orm]');if(rm){if(box.querySelectorAll('[data-orow]').length<=2){toast('A poll needs at least two options.','err');return}rm.closest('[data-orow]').remove();renum()}})}
function readPoll(d,p){
  const title=d.val('title').trim();if(!title){toast('Write the question for the poll.','err');d.$('#pl_t').focus();return null}
  const rows=[...d.$$('[data-orow]')].map(r=>({id:r.dataset.orow,text:r.querySelector('[data-opt]').value.trim()})).filter(o=>o.text);
  if(rows.length<2){toast('Add at least two options.','err');return null}
  return {title,desc:d.val('desc').trim(),options:rows,multi:d.$('#pl_m').checked,anon:d.$('#pl_a').checked,closes:d.val('closes')||null}}
A.newPoll=()=>{const ctl=dialog({title:'New poll',sub:'Everyone on the team is told, and can vote.',body:pollFields(null),actions:[{label:'Cancel',kind:'ghost'},{label:'Start poll',fn:d=>{
  const v=readPoll(d);if(!v)return false;
  mut(()=>{W().polls.unshift({id:uid('q'),...v,closed:false,by:'me',at:now()})});toast('Poll started. Everyone was told.');ui.pollView='open'}}]});wirePollDialog(ctl,false)};
A.pollEdit=el=>{const p=W().polls.find(x=>x.id===el.dataset.id);if(!p)return;const locked=(pollRes(p).total||0)>0;
  const ctl=dialog({title:'Edit poll',body:pollFields(p),actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:d=>{
    const v=readPoll(d,p);if(!v)return false;mut(()=>{p.title=v.title;p.desc=v.desc;p.closes=v.closes;if(!locked){p.options=v.options;p.multi=v.multi;p.anon=v.anon}});toast('Saved')}}]});wirePollDialog(ctl,locked)};

/* ---------- documents ---------- */
const docFile=d=>fileById(d.fileId);
const docGroups=()=>[...new Set((W().docs||[]).map(d=>d.group).filter(Boolean))].sort((a,b)=>a.localeCompare(b));
ui.docFilter=ui.docFilter||{q:'',group:''};
const kindIcon=f=>/\.pptx?$/i.test((f&&f.name)||'')?'doc':FILE_ICON[(f&&f.kind)||'other']||'files';
function docRow(d){
  const f=docFile(d),manage=canManage(d),by=d.by==='me'?'You':whoName(d.by),up=d.upBy&&d.upBy!==d.by?` · new version by ${esc(d.upBy==='me'?'you':whoName(d.upBy))}`:'';
  return `<section class="ak-card ak-stack" aria-label="${esc(d.title)}"><div class="ak-row" style="align-items:flex-start;flex-wrap:nowrap"><span class="attico">${ic(kindIcon(f))}</span><div class="grow" style="min-width:0"><h3 class="ak-h3" style="margin:0;overflow-wrap:anywhere">${esc(d.title)}</h3>${d.desc?`<p style="margin:4px 0 0;overflow-wrap:anywhere">${esc(d.desc)}</p>`:''}<div class="wrap-row" style="margin-top:6px">${d.group?`<span class="ak-chip ak-chip--progress">${esc(d.group)}</span>`:''}${(d.ver||1)>1?`<span class="ak-chip ak-chip--review">Version ${d.ver}</span>`:''}${f?`<span class="ak-help">${esc(extOf(f.name).toUpperCase())} · ${fmtSize(f.size||0)}</span>`:''}</div><div class="ak-help" style="margin-top:4px">Added by ${esc(by)} · updated ${ago(d.upAt||d.at)}${up}</div></div></div>
   <div class="wrap-row">${f?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="tdOpenFile" data-id="${f.id}">${ic('doc','ak-ic--sm')} Open</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="fileDownload" data-id="${f.id}">${ic('download','ak-ic--sm')} Download</button>`:'<span class="ak-help">The file is not available.</span>'}${(d.history||[]).length?`<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="docHistory" data-id="${d.id}">${ic('history','ak-ic--sm')} Versions</button>`:''}${manage?`<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="docVersion" data-id="${d.id}">${ic('up','ak-ic--sm')} Upload new version</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="docEdit" data-id="${d.id}">${ic('edit','ak-ic--sm')} Edit</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" style="color:var(--danger)" data-act="docDelete" data-id="${d.id}">${ic('trash','ak-ic--sm')} Delete</button>`:''}</div></section>`}
function docList(){
  const F=ui.docFilter,q=(F.q||'').toLowerCase().trim();
  let list=W().docs.filter(d=>(!F.group||(F.group==='none'?!d.group:d.group===F.group))&&(!q||(d.title+' '+d.desc+' '+d.group+' '+((docFile(d)||{}).name||'')).toLowerCase().includes(q)));
  if(!list.length)return empty('library',W().docs.length?'No documents match':'No documents yet',W().docs.length?'Try a different search or group.':'Add your product requirements, specs, runbooks, meeting notes and plans here, so everyone finds the latest version in one place.',W().docs.length?'<button type="button" class="ak-btn ak-btn--secondary" data-act="docClear">Clear filters</button>':(canWrite()?`<button type="button" class="ak-btn" data-act="addLibDoc">${ic('plus','ak-ic--sm')} Add document</button>`:''));
  const groups=[...new Set(list.map(d=>d.group||''))].sort((a,b)=>!a?1:!b?-1:a.localeCompare(b));
  return groups.map(g=>`<div class="ak-stack" style="gap:var(--space-3)"><h2 class="ak-h3" style="margin:0">${g?esc(g):'No group'} <span class="ak-help">${list.filter(d=>(d.group||'')===g).length}</span></h2>${list.filter(d=>(d.group||'')===g).sort((a,b)=>(b.upAt||b.at||0)-(a.upAt||a.at||0)).map(docRow).join('')}</div>`).join('')}
V.docs={title:()=>'Documents',render(el){
  const F=ui.docFilter,gs=docGroups(),add=canWrite()?`<button type="button" class="ak-btn" data-act="addLibDoc">${ic('plus','ak-ic--sm')} Add document</button>`:'';
  el.innerHTML=`<div class="page">${pageHead('Documents','Product and project documentation, in one place for the whole team',add)}
   <div class="toolbar" role="search"><input class="ak-input" type="search" id="dq" placeholder="Search documents" aria-label="Search documents" value="${esc(F.q)}" data-in="docQ"><select class="ak-select" style="width:auto" aria-label="Product or project" data-ch="docGroup"><option value="">All products and projects</option>${gs.map(g=>`<option value="${esc(g)}"${F.group===g?' selected':''}>${esc(g)}</option>`).join('')}${W().docs.some(d=>!d.group)?`<option value="none"${F.group==='none'?' selected':''}>No group</option>`:''}</select></div>
   <div class="ak-stack" style="gap:var(--space-5)" id="doc-body">${docList()}</div></div>`}};
IN.docQ=el=>{ui.docFilter.q=el.value;const b=$('#doc-body');if(b)b.innerHTML=docList()};
CH.docGroup=el=>{ui.docFilter.group=el.value;const b=$('#doc-body');if(b)b.innerHTML=docList()};
A.docClear=()=>{ui.docFilter={q:'',group:''};rerender()};
const groupInput=(val,id='nd_g')=>`<div class="ak-field"><label for="${id}">Product or project</label><input id="${id}" name="group" class="ak-input" maxlength="60" list="${id}_l" value="${esc(val||'')}" placeholder="Payments app" autocomplete="off"><datalist id="${id}_l">${[...new Set(docGroups().concat((W().spaces||[]).map(s=>s.name)))].map(g=>`<option value="${esc(g)}">`).join('')}</datalist><span class="ak-help">Documents with the same name are kept together.</span></div>`;
const docFields=(d={})=>`<div class="ak-field"><label for="nd_t">Title</label><input id="nd_t" name="title" class="ak-input" maxlength="120" value="${esc(d.title||'')}" placeholder="Product requirements" data-autofocus></div>${groupInput(d.group)}<div class="ak-field"><label for="nd_d">What is it? (optional)</label><textarea id="nd_d" name="desc" class="ak-textarea" rows="3" maxlength="2000">${esc(d.desc||'')}</textarea></div>`;
function pickLibFile(inp){const f=inp&&inp.files&&inp.files[0];if(!f)return null;if(!LIB_EXT.includes(extOf(f.name))){toast('Use a PDF, Word, Excel, PowerPoint, CSV, text, Markdown or picture file.','err');return undefined}return f}
A.addLibDoc=()=>{const ctl=dialog({title:'Add a document',sub:'Everyone on the team can open it.',body:`<div class="ak-field"><label for="nd_f">File</label><input id="nd_f" type="file" class="ak-input" accept="${LIB_ACCEPT}"><span class="ak-help">PDF, Word, Excel, PowerPoint, CSV, text, Markdown or a picture, up to ${(SRV.cfg&&SRV.cfg.maxUploadMb)||25} MB.</span></div>${docFields()}`,
  actions:[{label:'Cancel',kind:'ghost'},{label:'Add document',fn:async d=>{
    const f=pickLibFile(d.$('#nd_f'));if(f===undefined)return false;if(!f){toast('Choose the file to add.','err');return false}
    let title=d.val('title').trim()||f.name.replace(/\.[^.]+$/,'').replace(/[-_]+/g,' ').trim();if(!title){toast('Give the document a title.','err');d.$('#nd_t').focus();return false}
    const rec=await serverIngest(f,{doc:true});if(!rec)return false;
    mut(()=>{W().docs.unshift({id:uid('g'),title,desc:d.val('desc').trim(),group:d.val('group').trim(),fileId:rec.id,by:'me',ver:1,at:now(),upAt:now(),upBy:'me',history:[]});logActivity(`You added the document “${title}”`,'me')});
    toast('Document added')}}]});
  const nf=ctl.$('#nd_f'),nt=ctl.$('#nd_t');nf&&nt&&nf.addEventListener('change',()=>{const f=nf.files[0];if(f&&!nt.value)nt.value=f.name.replace(/\.[^.]+$/,'').replace(/[-_]+/g,' ').trim()})};
A.docEdit=el=>{const d=W().docs.find(x=>x.id===el.dataset.id);if(!d)return;
  dialog({title:'Edit document',body:docFields(d),actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:x=>{const title=x.val('title').trim();if(!title){toast('Give the document a title.','err');return false}mut(()=>{d.title=title;d.desc=x.val('desc').trim();d.group=x.val('group').trim()});toast('Saved')}}]})};
A.docVersion=el=>{const d=W().docs.find(x=>x.id===el.dataset.id);if(!d)return;
  dialog({title:'Upload a new version',sub:`“${d.title}” becomes version ${(d.ver||1)+1}. The current version is kept in its history.`,body:`<div class="ak-field"><label for="nv_f">New file</label><input id="nv_f" type="file" class="ak-input" accept="${LIB_ACCEPT}"></div>`,
   actions:[{label:'Cancel',kind:'ghost'},{label:'Upload',fn:async x=>{
     const f=pickLibFile(x.$('#nv_f'));if(f===undefined)return false;if(!f){toast('Choose the new file.','err');return false}
     const rec=await serverIngest(f,{doc:true});if(!rec)return false;
     try{mut(()=>{d.fileId=rec.id},{silent:true});await Sync.flush();await Sync.pull();toast('New version uploaded');rerender()}catch(e){errToast(e);return false}}}]})};
A.docHistory=el=>{const d=W().docs.find(x=>x.id===el.dataset.id);if(!d)return;
  const cur={fileId:d.fileId,ver:d.ver||1,at:d.upAt||d.at,by:d.upBy||d.by,name:(docFile(d)||{}).name,current:true},rows=[cur].concat((d.history||[]).slice().reverse());
  const row=h=>{const f=fileById(h.fileId);return `<div class="lrow"><span class="attico">${ic(kindIcon(f))}</span><div class="grow"><div class="t">Version ${h.ver}${h.current?' (current)':''}</div><div class="s" style="overflow-wrap:anywhere">${esc(h.name||(f&&f.name)||'file')}</div><div class="s">${esc(h.by==='me'?'You':whoName(h.by))} · ${ago(h.at)}${f?' · '+fmtSize(f.size||0):''}</div></div>${f?`<button type="button" class="iconbtn" data-act="tdOpenFile" data-id="${f.id}" aria-label="Open version ${h.ver}">${ic('ext')}</button><button type="button" class="iconbtn" data-act="fileDownload" data-id="${f.id}" aria-label="Download version ${h.ver}">${ic('download')}</button>`:'<span class="ak-help">Removed</span>'}</div>`};
  dialog({title:'Versions',sub:d.title,body:`<div class="ak-card flush">${rows.map(row).join('')}</div>`,actions:[{label:'Close',kind:'ghost'}]})};
A.docDelete=el=>{const d=W().docs.find(x=>x.id===el.dataset.id);if(!d)return;
  confirmDlg({title:'Delete this document?',text:`“${d.title}” and all of its versions are deleted for everyone. This cannot be undone.`,label:'Delete document',danger:true,fn:()=>{mut(()=>{W().docs=W().docs.filter(x=>x.id!==d.id);W().files=W().files.filter(f=>f.docOf!==d.id)});toast('Document deleted')}})};
