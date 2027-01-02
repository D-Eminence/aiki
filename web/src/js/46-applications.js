/* ---------- Applications: grant, programme and job forms drafted from saved answers. The person checks and submits each one. ---------- */
const AP={data:null,ws:null,err:'',busy:null,again:false,timer:0,seen:'',at:0,watch:0,fill:null,sent:new Set()};
const APD={};        /* what is being typed, by field, so a refresh never wipes it */
const AP_KIND={received:['Received',''],shortlisted:['Shortlisted','done'],interview:['Interview','review'],accepted:['Accepted','done'],rejected:['Not selected','cancelled'],action_needed:['Needs you','blocked'],other:['Reply','']};
const apScope=()=>ui.apScope==='org'?'org':'me';
const apOrg=()=>(AP.data&&AP.data.settings.orgName)||'My organisation';
const apName=s=>s==='org'?apOrg():'Me';
const apBySoonest=(a,b)=>(a.deadline||'9999').localeCompare(b.deadline||'9999');
const apItem=id=>(AP.data?AP.data.items:[]).find(i=>i.id===id);
const apHost=u=>{try{return new URL(u).hostname.replace(/^www\./,'')}catch(e){return ''}};
const apTitle=i=>i.title||apHost(i.url)||'New application';
const apHere=()=>route.name==='applications';
const apTyping=()=>{const a=document.activeElement;return !!(a&&$('#main')&&$('#main').contains(a)&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))};
const apToday=iso=>!!iso&&new Date(iso).toDateString()===new Date().toDateString();
const apText=v=>Array.isArray(v)?v.join('; '):String(v==null?'':v);

function apLoad(){
  if(!SRV.on)return Promise.resolve();
  if(AP.busy){AP.again=true;return AP.busy}   /* a change made while loading is picked up by a second pass */
  clearTimeout(AP.timer);AP.again=false;
  AP.busy=apFetch().finally(()=>{AP.busy=null;if(AP.again)return apLoad()});
  return AP.busy}
async function apFetch(){
  const ws=db.cur;
  /* the list as it was last time, on screen (and readable offline) while a fresh one is asked for */
  if(AP.ws!==ws){const k=await KEEP.data('applications');if(k&&ws===db.cur){AP.data=k;AP.ws=ws;AP.err='';if(apHere()&&!apTyping())rerender()}}
  try{
    const d=await GET(WU('/applications'));
    if(ws!==db.cur)return;
    KEEP.keepData('applications',d);
    const sig=JSON.stringify(d),changed=sig!==AP.seen||AP.ws!==ws;
    AP.data=d;AP.ws=ws;AP.seen=sig;AP.err='';AP.at=Date.now();
    const moved=apFollow(d);
    if((changed||moved)&&apHere()&&!apTyping())rerender();
    const making=d.items.some(i=>i.deck&&i.deck.making&&Date.now()-Date.parse(i.deck.making)<360000);
    const working=d.items.some(i=>i.status==='working'),next=!working&&d.items.filter(i=>i.status==='queued').sort(apBySoonest)[0];
    if(next)POST(WU(`/applications/${next.id}/redo`)).catch(()=>{});   /* one draft at a time, each in its own request */
    /* quickly while something is being drafted or searched for, slowly otherwise so new replies show up */
    const browsing=d.items.some(i=>i.browse&&i.browse.state==='running'||i.questions.some(q=>q.looking));
    if(apHere())AP.timer=setTimeout(()=>{if(apHere())apLoad()},working||next||making||browsing||d.settings.finding||Date.now()<AP.watch?4000:45000);
  }catch(e){AP.err=e.message||'Could not load your applications.';AP.at=Date.now();AP.ws=ws;if(apHere()&&!apTyping())rerender()}}
/* something just shared may be for the other tab: once it has been read, go to where it was filed */
function apFollow(d){let moved=false;
  for(const id of [...AP.sent]){const i=d.items.find(x=>x.id===id);
    if(i&&i.status==='working')continue;
    AP.sent.delete(id);
    if(i&&i.scope!==apScope()){ui.apScope=i.scope;moved=true;toast(`“${apTitle(i)}” is listed under ${apName(i.scope)}.`)}}
  return moved}
async function apDo(fn,ok){try{const r=await fn();if(ok)toast(ok);AP.seen='';await apLoad();rerender();return r}catch(e){toast(e.message||'That did not work.','err');return false}}
async function apCopy(text,ok){try{await navigator.clipboard.writeText(text);toast(ok)}catch(e){dialog({title:'Copy this',wide:true,body:`<textarea class="ak-textarea" rows="14" readonly data-autofocus>${esc(text)}</textarea><span class="ak-help">Select it all and copy it.</span>`,actions:[{label:'Close',kind:'secondary'}]})}}

/* ---------- the second check: copy everything, ask Claude, paste the corrections back (optional) ---------- */
function apPack(i){
  const lines=[`Please check this application before I submit it. Use what you know about me and ${i.scope==='org'?apOrg():'my background'}. Tell me anything that is wrong, weak or unproven, and do not invent anything.`,
    'For each answer you change, give it back exactly like this, so I can paste it into Aiki:',`[${i.fields[0]?i.fields[0].id:'f1'}]`,'the new answer','[end]','',
    `Application: ${apTitle(i)}`,`Applying as: ${apName(i.scope)}`];
  if(i.deadline)lines.push(`Deadline: ${i.deadline}`);
  if(i.openLink)lines.push(i.prefilled?`Filled form (private, do not share): ${i.openLink}`:`Form page: ${i.openLink}`);
  lines.push('','QUESTIONS AND DRAFTED ANSWERS');
  for(const f of i.fields){const a=i.answers[f.id];
    lines.push('',`[${f.id}] ${f.title}${f.required?' (required)':''}`);
    if(f.help)lines.push(`Note on the form: ${f.help}`);
    if(f.options&&f.options.length)lines.push(`Choices: ${f.options.join(' | ')}`);
    lines.push(f.declaration?'Answer: (I tick this myself)':f.type==='file'?'Answer: (file I attach myself)':`Answer: ${a?apText(a.value):'(empty)'}`);
    if(a&&(a.flags||[]).includes('check_numbers'))lines.push('Warning: a number here is not in my saved facts.')}
  if(i.questions.length)lines.push('','STILL OPEN',...i.questions.map(q=>`- ${q.q}`));
  return lines.join('\n')}
/* blocks like "[f3]\nnew text\n[end]" */
function apParse(text){
  const out={};let id=null,buf=[];
  const flush=()=>{if(id){const v=buf.join('\n').trim();if(v)out[id]=v}id=null;buf=[]};
  for(const line of String(text).split(/\r?\n/)){
    const m=line.match(/^\s*(?:\*\*)?\[([fq]\d+)\](?:\*\*)?\s*$/i);
    if(m){flush();id=m[1].toLowerCase()}else if(/^\s*\[end\]\s*$/i.test(line))flush();else if(!/^\s*```/.test(line)&&id)buf.push(line)}
  flush();return out}

/* ---------- page ---------- */
function apChip(i){
  const map={queued:['Waiting its turn',''],working:['Reading and drafting…','progress'],needs_info:['Needs your answers','review'],ready:['Ready to check','done'],manual:['Open it yourself',''],error:['Did not finish','blocked'],submitted:['Submitted','done'],skipped:['Skipped','cancelled']};
  const [l,c]=map[i.status]||[i.status,''];const r=i.replies&&i.replies[0];
  return `<span class="ak-chip${c?' ak-chip--'+c:''}">${l}</span>${r?`<span class="ak-chip${AP_KIND[r.kind]&&AP_KIND[r.kind][1]?' ak-chip--'+AP_KIND[r.kind][1]:''}">${ic('mail','ak-ic--sm')} ${(AP_KIND[r.kind]||AP_KIND.other)[0]}</span>`:''}${i.deadline?`<span class="ak-chip">${ic('clock','ak-ic--sm')} ${esc(i.deadline)}</span>`:''}`}
function apInput(key,f,value){
  const v=APD[key]!==undefined?APD[key]:value,attrs=`data-in="apType" data-k="${esc(key)}"`;
  if(f&&f.options&&f.options.length&&f.type!=='checkbox'&&!f.other)return `<select class="ak-select" ${attrs} id="${esc(key)}"><option value="">Choose…</option>${f.options.map(o=>`<option${apText(v)===o?' selected':''}>${esc(o)}</option>`).join('')}</select>`;
  if(f&&f.type==='checkbox'){const set=Array.isArray(v)?v:String(v||'').split(/\n|;/).map(x=>x.trim()).filter(Boolean);
    return `<div class="ak-stack" style="gap:2px" id="${esc(key)}">${f.options.map(o=>`<label class="ak-row" style="min-height:36px"><input type="checkbox" data-act="apTick" data-k="${esc(key)}" data-v="${esc(o)}"${set.includes(o)?' checked':''}> <span>${esc(o)}</span></label>`).join('')}</div>`}
  if(f&&f.type==='date')return `<input type="date" class="ak-input" ${attrs} id="${esc(key)}" value="${esc(apText(v))}">`;
  const long=!f||f.type==='long'||apText(v).length>70;
  const list=f&&f.options&&f.options.length?`<span class="ak-help">Choices: ${esc(f.options.join(' · '))}</span>`:'';
  return (long?`<textarea class="ak-textarea" rows="${apText(v).length>300?7:2}" ${attrs} id="${esc(key)}">${esc(apText(v))}</textarea>`:`<input class="ak-input" ${attrs} id="${esc(key)}" value="${esc(apText(v))}">`)+list}
/* a recommended answer beside each question; only what their own material states plainly goes straight into the box */
const apPre=q=>q.sure&&q.suggest&&['saved','file','application','chat'].includes(q.source)?q.suggest:'';
const apFrom=q=>({saved:'From your saved answers',file:`From your file “${q.from}”`,application:`From your application “${q.from}”`,chat:'From your chat with Aiki',web:'Found online',advice:'Aiki’s suggestion'})[q.source]||'';
function apSuggest(i,q,n){
  const src=q.source==='web'&&/^https?:/.test(q.from||'')?`<a href="${esc(q.from)}" target="_blank" rel="noopener noreferrer">Found online: ${esc(apHost(q.from))}</a>`:esc(apFrom(q));
  if(apPre(q))return `<span class="ak-help">${ic('check','ak-ic--sm')} ${src}. Check it, then Save answers.${q.note?' '+esc(q.note):''}</span>`;
  if(q.suggest)return `<div class="ak-stack" style="gap:4px;border:1px dashed var(--border-strong);border-radius:10px;padding:var(--space-2) var(--space-3)"><div style="white-space:pre-wrap;overflow-wrap:anywhere"><strong>Recommended:</strong> ${esc(q.suggest)}</div><div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="apUse" data-id="${i.id}" data-n="${n}">Use this</button><span class="ak-help ak-grow">${src}${q.note?' · '+esc(q.note):''}</span></div></div>`;
  return q.looking?`<span class="ak-help">${ic('clock','ak-ic--sm')} Looking for an answer to recommend…</span>`:''}
function apQuestions(i){
  const byId=Object.fromEntries(i.fields.map(f=>[f.id,f]));
  return `<div class="ak-stack" style="gap:var(--space-3)">${i.questions.map((q,n)=>{const f=q.fields.length===1?byId[q.fields[0]]:null,key=`q|${i.id}|${q.q}`;
    return `<div class="ak-field"><label for="${esc(key)}">${esc(q.q)}</label>${apInput(key,f,apPre(q))}${q.why?`<span class="ak-help">${esc(q.why)}</span>`:''}${apSuggest(i,q,n)}</div>`}).join('')}
   <label class="ak-row" style="min-height:36px"><input type="checkbox" data-act="apBoth" data-id="${i.id}"${APD['both|'+i.id]?' checked':''}> <span class="ak-help">These answers are true for me and for ${esc(apOrg())}</span></label>
   <div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)"><button type="button" class="ak-btn" data-act="apReply" data-id="${i.id}">Save answers</button>${i.questions.filter(q=>q.suggest&&!apPre(q)&&APD[`q|${i.id}|${q.q}`]===undefined).length>1?`<button type="button" class="ak-btn ak-btn--ghost" data-act="apUseAll" data-id="${i.id}">Use all recommendations</button>`:''}</div></div>`}
/* "Change this": say or type what you want, read the new version, take it or leave it */
const apWritable=f=>!f.declaration&&!['file','date','time'].includes(f.type)&&!(f.options&&f.options.length);
function apChange(i,f){
  if(!AP.data.ai||!apWritable(f))return '';
  const k=`${i.id}|${f.id}`;
  if(ui.apChange!==k)return `<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" style="align-self:flex-start" data-act="apChange" data-k="${k}">${ic('edit','ak-ic--sm')} Change this</button>`;
  const got=APD['p|'+k],busy=AP.writing===k;
  return `<div class="ak-stack apchange" style="gap:var(--space-2);border:1px dashed var(--border-strong);border-radius:10px;padding:var(--space-2) var(--space-3)">
    <textarea class="ak-textarea" rows="2" id="c|${k}" data-in="apType" data-k="c|${k}" aria-label="What should change" placeholder="Say what to change: shorter, more creative, another word…">${esc(APD['c|'+k]||'')}</textarea>
    <div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm ak-btn--icon" data-act="apMic" data-k="${k}" id="mic|${k}" aria-label="Dictate" aria-pressed="false">${ic('mic','ak-ic--sm')}</button><button type="button" class="ak-btn ak-btn--sm" data-act="apRewrite" data-k="${k}"${AP.writing?' disabled':''}>${busy?'Writing…':got?'Try again':'Change it'}</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="apChange" data-k="${k}">Close</button></div>
    ${got&&got.value?`<div style="white-space:pre-wrap;overflow-wrap:anywhere"><strong>New version:</strong> ${esc(got.value)}</div>`:''}${got&&got.note?`<span class="ak-help">${esc(got.note)}</span>`:''}
    ${got&&got.value?`<button type="button" class="ak-btn ak-btn--sm" style="align-self:flex-start" data-act="apTake" data-k="${k}">Use this</button>`:''}</div>`}
A.apChange=el=>{ui.apChange=ui.apChange===el.dataset.k?null:el.dataset.k;rerender()};
A.apMic=el=>{const k=el.dataset.k;dictate(el,()=>document.getElementById('c|'+k),box=>{APD['c|'+k]=box.value})};
A.apRewrite=async el=>{const k=el.dataset.k,[id,fid]=k.split('|'),i=apItem(id);if(!i||AP.writing)return;
  const ask=(APD['c|'+k]||'').trim();if(!ask){toast('Say or type what to change first.','err');return}
  const typed=APD['a|'+k],now=apText(typed!==undefined?typed:i.answers[fid]?i.answers[fid].value:'');
  AP.writing=k;delete APD['p|'+k];rerender();
  try{APD['p|'+k]=await POST(WU(`/applications/${id}/rewrite`),{field:fid,ask,now})}catch(e){toast(e.message||'That did not work.','err')}
  AP.writing=null;rerender()};
A.apTake=async el=>{const k=el.dataset.k,[id,fid]=k.split('|'),got=APD['p|'+k];if(!got||!got.value)return;
  if(await apDo(()=>PATCH(WU('/applications/'+id),{answers:{[fid]:got.value}}),'Answer changed and saved')){delete APD['p|'+k];delete APD['c|'+k];delete APD['a|'+k];ui.apChange=null;rerender()}};
function apReview(i){
  return `<div class="ak-stack" style="gap:var(--space-3);border-top:1px solid var(--border);padding-top:var(--space-3)">${i.fields.map(f=>{const a=i.answers[f.id],key=`a|${i.id}|${f.id}`;
    const tag=a?`<span class="ak-help">${a.source==='you'?'Your words':a.source==='saved'?'From your saved answers':'Drafted'}${(a.flags||[]).includes('check_numbers')?' · <strong style="color:var(--danger)">check the numbers</strong>':''}</span>`:'';
    const body=f.declaration?`<span class="ak-help">${ic('lock','ak-ic--sm')} A promise or consent: read it and tick it yourself on the form.</span>`:f.type==='file'?`<span class="ak-help">${ic('clip','ak-ic--sm')} Attach this file yourself on the form.</span>`:apInput(key,f,a?a.value:'');
    return `<div class="ak-field"><label for="${esc(key)}">${esc(f.title)}${f.required?' *':''}</label>${body}${tag}${apChange(i,f)}</div>`}).join('')}
   <button type="button" class="ak-btn ak-btn--secondary" style="align-self:flex-start" data-act="apSaveEdits" data-id="${i.id}">Save changes</button>
   <div style="position:sticky;bottom:var(--space-3);display:flex;justify-content:flex-end;pointer-events:none"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" style="pointer-events:auto;box-shadow:var(--shadow-pop)" data-act="apOpen" data-id="${i.id}">Hide answers</button></div></div>`}
/* what the call's own pages say: who may apply, what to send, any rule about AI */
function apRules(i){
  const c=i.check;if(!c)return '';
  const mark={yes:['check','inherit'],no:['x','var(--danger)'],unknown:['info','inherit']};
  const open=c.rules.filter(r=>r.meets==='unknown').length,bad=c.rules.filter(r=>r.meets==='no').length;
  const head=bad?'You may not qualify':open?`Who may apply: ${plural(open,'rule')} to confirm`:c.rules.length?'You meet the rules on who may apply':'What they ask';
  const needs=c.needs.filter(n=>n.kind!=='other'||n.required);
  const shown=!!APD['rules|'+i.id];
  return `<div class="ak-help"><button type="button" class="linkbtn" style="min-height:32px;text-align:left" data-act="apRules" data-id="${i.id}" aria-expanded="${shown}">${head}${needs.length?` · ${plural(needs.length,'thing')} to send or arrange`:''}</button>${shown?`<div class="ak-stack" style="gap:var(--space-2);padding-top:var(--space-2)">
    ${c.summary?`<div>${esc(c.summary)}</div>`:''}
    ${c.rules.map(r=>`<div class="ak-row" style="align-items:flex-start"><span style="color:${mark[r.meets][1]}" aria-label="${r.meets==='yes'?'Met':r.meets==='no'?'Not met':'Not known'}">${ic(mark[r.meets][0],'ak-ic--sm')}</span><span class="ak-grow">${esc(r.rule)}${r.why?` <span class="ak-muted">${esc(r.why)}</span>`:''}</span></div>`).join('')}
    ${c.needs.map(n=>`<div>${ic('clip','ak-ic--sm')} ${esc(n.text)}${n.required?' (required)':''}</div>`).join('')}
    ${c.ai==='none_found'?'<div>I saw no rule about using AI. Their full terms are still yours to accept.</div>':c.aiWords?`<div>Their rule on AI: “${esc(c.aiWords)}”</div>`:''}
    <div>${c.read.length?'Read: '+c.read.map(u=>`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(apHost(u))}</a>`).join(' · '):'I could not open their page, so check these yourself.'}${c.read.length&&!c.official?' · not the organisers’ own page':''}</div></div>`:''}</div>`}
function apDeck(i){
  const d=i.deck;if(!d)return '';
  if(d.making&&Date.now()-Date.parse(d.making)<360000)return `<div class="ak-help">${ic('clock','ak-ic--sm')} Making the pitch deck for this one…</div>`;
  if(d.pdf)return `<div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)"><a class="ak-btn ak-btn--secondary ak-btn--sm" href="#/files/open/${esc(d.pdf)}">${ic('doc','ak-ic--sm')} Deck for this one (PDF)</a><a class="ak-btn ak-btn--ghost ak-btn--sm" href="#/files/open/${esc(d.pptx)}">PowerPoint</a><span class="ak-help">${plural(d.slides,'slide')}${d.check&&d.check.length?` · <strong style="color:var(--danger)">check these figures: ${esc(d.check.join(', '))}</strong>`:''}</span></div>`;
  if(d.wanted||d.making)return `<div class="ak-help">${ic('clock','ak-ic--sm')} The pitch deck for this one is next in line.</div>`;
  return d.problem?`<div class="ak-help">${ic('alert','ak-ic--sm')} ${esc(d.problem)}</div>`:''}
/* the website's own form, being filled in a browser that runs away from this device */
function apBrowse(i){
  if(i.status==='submitted'||i.status==='skipped'||i.status==='working'||i.status==='queued')return '';
  if(!i.url||i.blocked||(i.check&&i.check.ai==='no_ai_writing'))return '';
  const b=i.browse;
  const btn=(act,label,kind='secondary')=>`<button type="button" class="ak-btn ak-btn--${kind} ak-btn--sm" data-act="${act}" data-id="${i.id}">${label}</button>`;
  const live=(label,primary)=>b.live?`<a class="ak-btn ak-btn--sm${primary?'':' ak-btn--secondary'}" href="${esc(b.live)}" target="_blank" rel="noopener noreferrer">${ic('ext','ak-ic--sm')} ${label}</a>`:'';
  const row=x=>`<div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)">${x}</div>`;
  const box=(kind,title,body)=>`<div class="ak-stack" style="gap:var(--space-2);border:1px solid ${kind==='info'?'var(--border)':'var(--danger)'};border-radius:12px;padding:var(--space-3)"><div>${ic(kind==='info'?'info':'alert','ak-ic--sm')} <strong>${title}</strong> ${esc(b.say||'')}</div>${body}</div>`;
  if(!b)return AP.data.settings.browser?row(btn('apBrowse',`${ic('play','ak-ic--sm')} Fill it in the cloud browser`,'secondary')):'';
  if(b.state==='running')return box('info','Filling it for you.',row(live('Watch',false))+'<span class="ak-help">You can leave. Your phone is told when it needs you.</span>');
  if(b.state==='needs_you')return box('warn','Needs you.',row(live('Open the live page',true)+btn('apBrowse','Carry on')+btn('apBrowseStop','Stop','ghost')));
  if(b.state==='filled')return box('info',`Filled ${plural(b.filled,'box','boxes')}.`,row(live('Open the live page and submit',true)+btn('apDone','I submitted it')+btn('apBrowse','Fill again','ghost')+btn('apBrowseStop','Close','ghost'))+'<span class="ak-help">Check every box, tick what is yours, then press Submit there. An unused page closes after about 10 minutes.</span>');
  return box('error','Could not fill it.',row(btn('apBrowse','Try again')+btn('apBrowseStop','Dismiss','ghost')))}
function apCard(i){
  const open=ui.apOpen===i.id,done=i.status==='submitted'||i.status==='skipped';
  const btn=(act,label,kind='secondary',icon='')=>`<button type="button" class="ak-btn ak-btn--${kind} ak-btn--sm" data-act="${act}" data-id="${i.id}">${icon?ic(icon,'ak-ic--sm')+' ':''}${label}</button>`;
  const link=(label,primary)=>i.openLink?`<a class="ak-btn ak-btn--sm${primary?'':' ak-btn--secondary'}" href="${esc(i.openLink)}" target="_blank" rel="noopener noreferrer">${ic('ext','ak-ic--sm')} ${label}</a>`:'';
  let actions='';
  const popup=!!(AP.fill&&AP.fill.id===i.id);   /* shown in the small window the Aiki Fill button opened */
  if(popup&&(i.status==='ready'||i.status==='needs_info'))actions=btn('apPut','Fill the page','primary','check')+btn('apDone','I submitted it','secondary','check')+btn('apOpen',open?'Hide answers':'Review answers','ghost','edit')+btn('apCheck','Copy for Claude to check','ghost','copy')+btn('apFix','Paste corrections','ghost');
  else if(i.status==='ready'||i.status==='needs_info')actions=link(i.prefilled?'Open filled form':'Open the form',i.status==='ready')+btn('apDone','I submitted it','secondary','check')+btn('apOpen',open?'Hide answers':'Review answers','ghost','edit')+btn('apCheck','Copy for Claude to check','ghost','copy')+btn('apFix','Paste corrections','ghost');
  else if(i.status==='manual')actions=(i.check&&i.check.fit==='no'&&i.check.ai!=='no_ai_writing'?btn('apAnyway','Draft anyway','primary','play'):!i.check&&i.url&&AP.data.ai?btn('apRedo','Read their rules and draft','primary','play'):'')+link('Open page',false)+btn('apLink','Add form link')+btn('apPasteQ','Paste questions')+btn('apDone','I submitted it','ghost','check');
  else if(i.status==='error')actions=btn('apRedo','Try again','secondary','play')+link('Open page',false)+btn('apPasteQ','Paste questions','ghost');
  else if(done)actions=link('Open',false)+btn('apReopen','Move back to my list','ghost');
  const yours=i.yours.length&&(i.status==='ready'||i.status==='needs_info')?`<div class="ak-help">Yours to do on the form: ${esc(i.yours.map(y=>(y.why==='file'?'attach ':'tick ')+y.title).join(' · ').slice(0,300))}</div>`:'';
  const replies=(i.replies||[]).map(r=>`<div class="ak-banner ak-banner--info" style="margin:0">${ic('mail','ak-ic--sm')}<span><strong>${(AP_KIND[r.kind]||AP_KIND.other)[0]}${r.due?' · by '+esc(r.due):''}.</strong> ${esc(r.summary)}<br><span class="ak-help">${esc(r.from)} · ${esc(r.subject)}</span></span></div>`).join('');
  return `<article class="ak-card ak-stack" aria-label="${esc(apTitle(i))}"><div class="ak-row" style="align-items:flex-start"><div class="ak-grow" style="min-width:0"><h3 class="ak-h3" style="margin:0;overflow-wrap:anywhere">${esc(apTitle(i))}</h3>${apHost(i.url)?`<div class="ak-help">${esc(apHost(i.url))}</div>`:''}</div><button type="button" class="iconbtn" data-act="apMenu" data-id="${i.id}" aria-label="More for ${esc(apTitle(i))}" aria-haspopup="menu">${ic('more')}</button></div>
  <div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)">${apChip(i)}</div>
  ${i.note?`<div class="ak-help">${esc(i.note)}</div>`:''}${i.blocked?`<div class="ak-banner ak-banner--warn" style="margin:0">${ic('alert','ak-ic--sm')}<span>Their terms do not allow AI agents or bots on the form. Type it in yourself.</span></div>`:''}${replies}${apRules(i)}${done?'':apDeck(i)}${yours}
  ${popup?'':apBrowse(i)}
  ${i.status==='needs_info'&&i.questions.length?apQuestions(i):''}
  <div class="ak-row" style="flex-wrap:wrap">${actions}</div>${i.byPage&&!popup&&i.status==='ready'?'<div class="ak-help">To put these on the form, open it and click your Aiki Fill bookmark.</div>':''}${i.leftOut.length&&i.status==='ready'?`<div class="ak-help">${plural(i.leftOut.length,'long answer')} did not fit in the link. Copy ${i.leftOut.length===1?'it':'them'} from Review answers.</div>`:''}
  ${open&&i.fields.length?apReview(i):''}</article>`}
function apBody(){
  const d=AP.data,scope=apScope(),all=d.items,mine=all.filter(i=>i.scope===scope).sort((a,b)=>(a.deadline||'9999').localeCompare(b.deadline||'9999'));   /* soonest deadline first */
  const sentToday=s=>all.filter(i=>i.scope===s&&i.status==='submitted'&&apToday(i.submittedAt)).length;
  const count=(s,st)=>all.filter(i=>i.scope===s&&st.includes(i.status)).length;
  const facts=d.facts.filter(f=>f.scope===scope||f.scope==='both');
  const groups=[['Needs your answers',['needs_info']],['Ready to check and submit',['ready']],['Being drafted',['working','queued']],['Open these yourself',['manual','error']],['Submitted',['submitted']],['Skipped',['skipped']]];
  return `<div class="ak-card ak-row" style="flex-wrap:wrap;gap:var(--space-4);margin-bottom:var(--space-4)"><div class="ak-grow" style="min-width:200px"><strong>Submitted today: ${sentToday('me')+sentToday('org')}</strong><div class="ak-help">${sentToday('me')} for you · ${sentToday('org')} for ${esc(apOrg())}</div></div><div class="ak-help">${count(scope,['ready'])} ready · ${count(scope,['needs_info'])} need answers · ${count(scope,['submitted'])} submitted in all</div></div>
  <div class="ak-tabs" role="tablist" aria-label="Who the application is for" style="margin-bottom:var(--space-4)">${['me','org'].map(s=>{const n=count(s,['ready','needs_info','manual']);return `<button type="button" role="tab" aria-selected="${scope===s}" data-act="apTab" data-v="${s}">${esc(apName(s))}${n?` <span class="ak-chip ak-chip--count">${n}</span>`:''}</button>`}).join('')}</div>
  ${!d.ai?`<div class="ak-banner ak-banner--warn" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span>The AI helper is off, so only answers you have already saved are filled in. Finding new calls and matching replies are off too.</span></div>`:''}
  ${facts.length?'':`<div class="ak-banner ak-banner--info" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span><strong>Start here.</strong> Tell Aiki about ${scope==='org'?esc(apOrg()):'yourself'} once, and it is used on every form. <button type="button" class="linkbtn" data-act="apFacts">Add your background</button></span></div>`}
  ${d.settings.zoho&&d.settings.zoho.problem?`<div class="ak-banner ak-banner--warn" style="margin-bottom:var(--space-4)">${ic('alert','ak-ic--sm')}<span>Zoho replies: ${esc(d.settings.zoho.problem)}</span></div>`:''}
  ${d.settings.mailProblem?`<div class="ak-banner ak-banner--warn" style="margin-bottom:var(--space-4)">${ic('alert','ak-ic--sm')}<span>Reply tracking: ${esc(d.settings.mailProblem)}</span></div>`:''}
  <div class="ak-card ak-stack" style="margin-bottom:var(--space-5)"><label for="ap_add" style="font-weight:600">Add applications for ${scope==='org'?esc(apOrg()):'yourself'}</label><textarea id="ap_add" class="ak-textarea" rows="3" data-in="apType" data-k="add" placeholder="Paste one or more form links. Or paste the questions themselves.">${esc(APD.add||'')}</textarea><div class="ak-row" style="flex-wrap:wrap"><button type="button" class="ak-btn" data-act="apAdd">${ic('plus','ak-ic--sm')} Add and draft</button><button type="button" class="ak-btn ak-btn--secondary" data-act="apShot">${ic('plus','ak-ic--sm')} Add screenshot</button><a class="linkbtn" href="#/routines">Automate with a routine</a><span class="ak-help ak-grow">${d.settings.finding?'Searching for new calls…':d.settings.lastFind?`Last search: ${d.settings.lastFind.added} found${d.settings.lastFind.problem?'. '+esc(d.settings.lastFind.problem):''}`:'Aiki fills the form. You check it and press Submit.'}</span></div></div>
  ${mine.length?groups.map(([label,st])=>{const list=mine.filter(i=>st.includes(i.status));if(!list.length)return '';
      return `<section style="margin-bottom:var(--space-5)" aria-label="${label}"><h2 class="ak-h3" style="margin-bottom:var(--space-3)">${label} · ${list.length}</h2><div class="ak-stack" style="gap:var(--space-3)">${list.map(apCard).join('')}</div></section>`}).join('')
    :empty('send','Nothing here yet','Paste a form link above, or press Find new to search for open calls.')}`}
V.applications={title:()=>'Applications',render(el,r){
  if(!SRV.on){el.innerHTML=`<div class="page">${pageHead('Applications','Forms drafted for you')}<div class="ak-banner ak-banner--info">${ic('info','ak-ic--sm')}<span>Applications needs the full Aiki service. Sign in to use it.</span></div></div>`;return}
  const shared=r&&r.q&&r.q.get('add');
  if(shared){APD.add=shared.slice(0,4000);route.q.delete('add');history.replaceState(null,'','#/applications')}
  if(r&&r.q&&r.q.get('shared')){route.q.delete('shared');history.replaceState(null,'','#/applications')}
  setTimeout(apTakeShared,0);
  if(AP.ws!==db.cur){AP.data=null;AP.seen='';Object.keys(APD).forEach(k=>{if(k!=='add')delete APD[k]})}
  if(Date.now()-AP.at>3000||AP.ws!==db.cur)setTimeout(apLoad,0);
  if(r&&r.q&&r.q.get('fill')){el.innerHTML=`<div class="page">${pageHead('Fill this form','Check the answers, then put them on the page.')}${AP.data?apFillBody():'<p class="ak-muted">Loading…</p>'}</div>`;return}
  const acts=AP.data?`<button type="button" class="ak-btn" data-act="apFind">${ic('search','ak-ic--sm')} Find new</button>${AP.data.ai&&AP.data.items.some(i=>i.scope===apScope()&&i.url&&!i.check&&['manual','needs_info','ready','error'].includes(i.status))?`<button type="button" class="ak-btn ak-btn--secondary" data-act="apCheckAll">${ic('check','ak-ic--sm')} Read all the rules</button>`:''}<button type="button" class="ak-btn ak-btn--secondary" data-act="apFacts">${ic('book','ak-ic--sm')} Saved answers</button><button type="button" class="ak-btn ak-btn--secondary" data-act="apWebsites">${ic('ext','ak-ic--sm')} Website forms</button><button type="button" class="ak-btn ak-btn--secondary" data-act="apCloud">${ic('play','ak-ic--sm')} Cloud browser</button><button type="button" class="ak-btn ak-btn--secondary" data-act="apPhone">${ic('send','ak-ic--sm')} Share from phone</button><button type="button" class="ak-btn ak-btn--secondary" data-act="apInbox">${ic('mail','ak-ic--sm')} Reply tracking</button>${AP.data.gmail.canRead&&(AP.data.settings.mail.me||AP.data.settings.mail.org)?`<button type="button" class="ak-btn ak-btn--secondary" data-act="apMail">${ic('mail','ak-ic--sm')} Check replies</button>`:''}<button type="button" class="ak-btn ak-btn--ghost" data-act="apSetup">${ic('gear','ak-ic--sm')} Set up</button>`:'';
  el.innerHTML=`<div class="page">${pageHead('Applications','Aiki fills each form from what you have told it. You check it and submit.',acts)}${AP.data?apBody():AP.err?`<div class="ak-banner ak-banner--error">${ic('alert','ak-ic--sm')}${esc(AP.err)}</div>`:'<p class="ak-muted">Loading…</p>'}</div>`}};

/* ---------- actions ---------- */
IN.apType=el=>{APD[el.dataset.k]=el.value};
A.apTick=el=>{const k=el.dataset.k;const box=el.closest('.ak-stack');APD[k]=[...box.querySelectorAll('input[type=checkbox]:checked')].map(x=>x.dataset.v)};
A.apBoth=el=>{APD['both|'+el.dataset.id]=el.checked};
A.apTab=el=>{ui.apScope=el.dataset.v;ui.apOpen=null;rerender()};
A.apOpen=el=>{const id=el.dataset.id,closing=ui.apOpen===id;ui.apOpen=closing?null:id;rerender();
  if(closing)document.querySelector(`[data-act="apOpen"][data-id="${id}"]`)?.closest('article')?.scrollIntoView({block:'nearest'})};   /* closed from far down: stay on that application */
A.apAdd=async()=>{const text=(APD.add||'').trim();if(!text){toast('Paste a link or the questions first.','err');return}
  const r=await apDo(()=>POST(WU('/applications'),{text,scope:apScope()}));
  if(r){delete APD.add;toast(r.added.length?`${plural(r.added.length,'application')} added. Drafting now.`:'That one is already on your list.');rerender()}};
A.apReply=async el=>{const i=apItem(el.dataset.id);if(!i)return;
  const replies=i.questions.map(q=>{const typed=APD[`q|${i.id}|${q.q}`];return {q:q.q,answer:apText(typed!==undefined?typed:apPre(q)).trim(),both:!!APD['both|'+i.id]}}).filter(x=>x.answer);
  if(!replies.length){toast('Type at least one answer.','err');return}
  const r=await apDo(()=>POST(WU(`/applications/${i.id}/replies`),{replies}),'Saved for this and future forms');
  if(r)replies.forEach(x=>delete APD[`q|${i.id}|${x.q}`])};
A.apUse=el=>{const i=apItem(el.dataset.id),q=i&&i.questions[+el.dataset.n];if(!q)return;APD[`q|${i.id}|${q.q}`]=q.suggest;rerender();
  if(/\[[^\]]*\]/.test(q.suggest))toast('Fill in the part in [brackets] before saving.')};
A.apUseAll=el=>{const i=apItem(el.dataset.id);if(!i)return;for(const q of i.questions){const k=`q|${i.id}|${q.q}`;if(q.suggest&&APD[k]===undefined&&!/\[[^\]]*\]/.test(q.suggest))APD[k]=q.suggest}
  rerender();toast('Check each one, then Save answers. Any with [brackets] are left for you.')};
A.apSaveEdits=async el=>{const i=apItem(el.dataset.id);if(!i)return;const answers={};
  for(const f of i.fields){const k=`a|${i.id}|${f.id}`;if(APD[k]===undefined)continue;const before=i.answers[f.id]?i.answers[f.id].value:'';if(apText(APD[k])!==apText(before))answers[f.id]=APD[k]}
  if(!Object.keys(answers).length){toast('Nothing changed.');return}
  const r=await apDo(()=>PATCH(WU('/applications/'+i.id),{answers}),'Changes saved');
  if(r)Object.keys(answers).forEach(f=>delete APD[`a|${i.id}|${f}`])};
A.apDone=el=>{const id=el.dataset.id;confirmDlg({title:'Did you press Submit on the form?',text:'Mark it only after the form says your response was recorded. Aiki then counts it and watches for a reply.',label:'Yes, it is submitted',fn:()=>{apDo(()=>PATCH(WU('/applications/'+id),{status:'submitted'}),'Counted as submitted')}})};
A.apReopen=el=>apDo(()=>PATCH(WU('/applications/'+el.dataset.id),{status:'open'}));
A.apRedo=el=>apDo(()=>POST(WU(`/applications/${el.dataset.id}/redo`)),'Drafting again');
A.apCheck=el=>{const i=apItem(el.dataset.id);i&&apCopy(apPack(i),'Copied. Paste it to Claude, then use Paste corrections.')};
A.apFix=el=>{const i=apItem(el.dataset.id);if(!i)return;dialog({title:'Paste corrections',sub:`For “${esc(apTitle(i))}”. Paste Claude’s reply. Only the blocks that start with a question number, like [f3], are used.`,wide:true,body:`<textarea name="t" class="ak-textarea" rows="10" data-autofocus placeholder="[f3]&#10;The new answer&#10;[end]"></textarea>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Apply corrections',fn:async d=>{
  const got=apParse(d.val('t')),ids=new Set(i.fields.filter(f=>!f.declaration&&f.type!=='file').map(f=>f.id)),answers={};
  for(const [k,v] of Object.entries(got))if(ids.has(k)){const f=i.fields.find(x=>x.id===k);answers[k]=f.type==='checkbox'?v.split(/\n|;/).map(x=>x.trim()).filter(Boolean):v}
  if(!Object.keys(answers).length){const seen=Object.keys(got);toast(seen.length?`This application has no question ${seen.slice(0,4).map(x=>'['+x+']').join(', ')} to change. Use Paste corrections on the card the text was written for.`:'I found no corrections in that text.','err');return false}
  const r=await apDo(()=>PATCH(WU('/applications/'+i.id),{answers}),`${plural(Object.keys(answers).length,'answer')} updated`);
  if(!r)return false;Object.keys(APD).filter(k=>k.startsWith(`a|${i.id}|`)).forEach(k=>delete APD[k]);ui.apOpen=i.id;rerender()}}]})};
const apAsk=(title,sub,body,label,send)=>dialog({title,sub,wide:true,body,actions:[{label:'Cancel',kind:'ghost'},{label,fn:async d=>{const v=d.val('t').trim();if(!v){toast('Nothing to add yet.','err');return false}return (await apDo(()=>send(v)))!==false}}]});
A.apLink=el=>apAsk('Add the form link','The Google Form behind this call.','<input name="t" class="ak-input" data-autofocus placeholder="https://forms.gle/…">','Draft it',v=>PATCH(WU('/applications/'+el.dataset.id),{url:v}));
A.apPasteQ=el=>apAsk('Paste the questions','Copy every question from the form, with any word limits and choices.','<textarea name="t" class="ak-textarea" rows="10" data-autofocus></textarea>','Draft answers',v=>PATCH(WU('/applications/'+el.dataset.id),{pasted:v}));
A.apMenu=el=>{const i=apItem(el.dataset.id);if(!i)return;const other=i.scope==='me'?'org':'me';
  popMenu(el,[{label:'Move to '+apName(other),icon:'users',fn:()=>apDo(()=>PATCH(WU('/applications/'+i.id),{scope:other}),'Moved. Drafting again for '+apName(other))},
    ...(i.status==='submitted'||i.status==='skipped'?[]:[{label:'Draft again',icon:'play',fn:()=>apDo(()=>POST(WU(`/applications/${i.id}/redo`)))},...(AP.data.ai?[{label:i.deck&&i.deck.pdf?'Make the deck again':'Make a pitch deck',icon:'doc',fn:()=>apDo(()=>POST(WU(`/applications/${i.id}/deck`)),'Making the deck. It appears here in a minute or two.')}]:[]),{label:'Skip this one',icon:'x',fn:()=>apDo(()=>PATCH(WU('/applications/'+i.id),{status:'skipped'}))}]),
    {label:'Delete',icon:'trash',danger:true,fn:()=>confirmDlg({title:'Delete this application?',text:'Its drafted answers go with it. Your saved answers stay.',label:'Delete',danger:true,fn:()=>{apDo(()=>DEL(WU('/applications/'+i.id)),'Deleted')}})}],{align:'right'})};
A.apRules=el=>{APD['rules|'+el.dataset.id]=!APD['rules|'+el.dataset.id];rerender()};
A.apAnyway=el=>apDo(()=>POST(WU(`/applications/${el.dataset.id}/anyway`)),'Drafting it');
A.apCheckAll=async()=>{const r=await apDo(()=>POST(WU('/applications/check-all/run'),{scope:apScope()}));
  if(r)toast(r.queued?`Reading the rules of ${plural(r.queued,'call')}, soonest deadline first.`:'Nothing new to read.')};
A.apBrowse=el=>apDo(()=>POST(WU(`/applications/${el.dataset.id}/browse`)),'Working on it. You can leave this page.');
A.apBrowseStop=el=>apDo(()=>DEL(WU(`/applications/${el.dataset.id}/browse`)),'Closed');
A.apCloud=()=>{if(!AP.data)return;const on=AP.data.settings.browser;
  dialog({title:'Cloud browser',sub:'Aiki fills a website’s form on a computer in the cloud, so yours can be off. You watch from your phone, and only you press Submit.',wide:true,
    body:`${on?'<div class="ak-banner ak-banner--info" style="margin:0">'+ic('check','ak-ic--sm')+'<span>Connected. Every application now has “Fill it in the cloud browser”. To change the account, enter it again.</span></div>':''}
    <ol class="ak-stack" style="gap:var(--space-2);padding-left:20px;margin:0"><li>Make a free account at <a href="https://dash.cloudflare.com/sign-up" target="_blank" rel="noopener noreferrer">dash.cloudflare.com</a>.</li><li>Open <strong>Workers &amp; Pages</strong> and copy your <strong>Account ID</strong>.</li><li>Open <a href="https://dash.cloudflare.com/profile/api-tokens" target="_blank" rel="noopener noreferrer">API Tokens</a>, press <strong>Create Token</strong>, then <strong>Create Custom Token</strong>. Under permissions choose <strong>Account</strong>, <strong>Browser Rendering</strong>, <strong>Edit</strong>.</li><li>Paste both here.</li></ol>
    <div class="ak-field"><label for="ap_cf_a">Account ID</label><input id="ap_cf_a" name="account" class="ak-input" autocomplete="off" spellcheck="false"></div>
    <div class="ak-field"><label for="ap_cf_t">API token</label><input id="ap_cf_t" name="token" type="password" class="ak-input" autocomplete="off"></div>
    <label class="ak-row" style="min-height:36px"><input type="checkbox" name="hold"${on&&on.hold?' checked':''}> <span>I pay for Workers (US$5 a month): keep a filled form open for 30 minutes</span></label>
    <span class="ak-help">Cloudflare’s free plan gives about 10 browser minutes a day, roughly one form. The paid plan gives 10 hours a month. Some websites refuse cloud browsers; fill those yourself.</span>`,
    actions:[...(on?[{label:'Disconnect',kind:'ghost',fn:()=>{apDo(()=>DEL(WU('/applications/browser/connect')),'Disconnected')}}]:[]),{label:'Cancel',kind:'ghost'},{label:'Connect',fn:async d=>{const account=d.val('account').trim(),token=d.val('token').trim();
      if(!/^[0-9a-f]{32}$/i.test(account)){toast('The Account ID is 32 letters and numbers.','err');return false}
      if(token.length<30){toast('Paste the whole API token.','err');return false}
      return (await apDo(()=>POST(WU('/applications/browser/connect'),{account,token,hold:!!d.val('hold')}),'Cloud browser connected'))!==false}}]})};
A.apFind=()=>apDo(()=>POST(WU('/applications/find/run'),{scope:apScope()}),'Searching. New calls appear here in a few minutes.');
A.apFacts=()=>{if(!AP.data)return;const s=apScope(),who=apName(s);
  const rows=AP.data.facts.filter(f=>f.scope===s||f.scope==='both');
  const d=dialog({title:'Saved answers for '+who,sub:'Used on every form. Edit them here whenever something changes.',wide:true,
    body:`<div class="ak-field"><label for="ap_fq">What is this?</label><input id="ap_fq" name="q" class="ak-input" value="Background about ${esc(s==='org'?apOrg():'me')}"></div><div class="ak-field"><label for="ap_fa">Answer or notes</label><textarea id="ap_fa" name="a" class="ak-textarea" rows="6" placeholder="Paste a profile, CV text or fact sheet. Only write things that are true."></textarea></div><label class="ak-row" style="min-height:36px"><input type="checkbox" name="both"> <span>True for both me and ${esc(apOrg())}</span></label>
    <div class="ak-stack" style="gap:var(--space-2);max-height:40vh;overflow:auto">${rows.map(f=>`<div class="ak-row" style="align-items:flex-start;border-top:1px solid var(--border);padding-top:8px"><div class="ak-grow" style="min-width:0"><strong style="font-size:14px;overflow-wrap:anywhere">${esc(f.question)}</strong>${f.scope==='both'?' <span class="ak-chip">Both</span>':''}<div class="ak-help" style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(f.answer.slice(0,400))}${f.answer.length>400?'…':''}</div></div><button type="button" class="linkbtn" data-fedit="${esc(f.id)}">Edit</button><button type="button" class="iconbtn" data-fdel="${esc(f.id)}" aria-label="Forget ${esc(f.question)}">${ic('trash','ak-ic--sm')}</button></div>`).join('')||'<p class="ak-muted" style="margin:0">Nothing saved yet.</p>'}</div>`,
    actions:[{label:'Close',kind:'ghost'},{label:'Save',fn:async c=>{const question=c.val('q').trim(),answer=c.val('a').trim();if(!question||!answer){toast('Fill in both boxes.','err');return false}
      return (await apDo(()=>POST(WU('/applications/facts/save'),{question,answer,scope:c.val('both')?'both':s}),'Saved'))!==false}}]});
  d.el.addEventListener('click',async e=>{const ed=e.target.closest('[data-fedit]'),del=e.target.closest('[data-fdel]');
    if(ed){const f=rows.find(x=>x.id===ed.dataset.fedit);d.$('#ap_fq').value=f.question;d.$('#ap_fa').value=f.answer;d.$('[name=both]').checked=f.scope==='both';d.$('#ap_fa').focus()}
    if(del){if(await apDo(()=>DEL(WU('/applications/facts/'+del.dataset.fdel)),'Forgotten')!==false){d.close();A.apFacts()}}})};
A.apSetup=()=>{if(!AP.data)return;const st=AP.data.settings,g=AP.data.gmail;
  const pick=s=>`<div class="ak-field"><label for="ap_m_${s}">Gmail that gets replies for ${s==='org'?esc(apOrg()):'you'}</label><select id="ap_m_${s}" name="m_${s}" class="ak-select"><option value="">Do not watch</option>${g.accounts.map(a=>`<option value="${esc(a.id)}"${st.mail[s]===a.id?' selected':''}>${esc(a.email||'Gmail')} (${esc(a.workspace)})${a.canRead?'':' · connect again to allow reading'}</option>`).join('')}</select></div>`;
  dialog({title:'Set up Applications',wide:true,body:`<div class="ak-field"><label for="ap_org">Your organisation’s name</label><input id="ap_org" name="org" class="ak-input" maxlength="80" value="${esc(st.orgName)}" placeholder="The company or group you apply for"></div>
    ${g.canRead?`${pick('me')}${pick('org')}<span class="ak-help">One workspace holds one Gmail. To add a second, create or switch to another workspace, connect Gmail under Apps there, then choose it here. Aiki reads likely reply emails and sends their text to the AI to match them.</span>`:`<span class="ak-help">To have replies noted here, use <strong>Reply tracking</strong> at the top of this page.</span>`}
    <div class="ak-field"><label for="ap_e_me">Google account that fills your own forms (optional)</label><input id="ap_e_me" name="e_me" type="email" class="ak-input" value="${esc(st.emails.me)}"></div>
    <div class="ak-field"><label for="ap_e_org">Google account that fills the organisation’s forms (optional)</label><input id="ap_e_org" name="e_org" type="email" class="ak-input" value="${esc(st.emails.org)}"></div>
    <div class="ak-switchrow"><button type="button" class="ak-switch" id="ap_daily" role="switch" aria-checked="${st.daily}" aria-labelledby="ap_dl" data-act="swToggle"></button><span id="ap_dl"><strong>Search for new calls every morning</strong><br><span class="ak-help">Uses your saved answers to judge what fits. You get a notification when they are ready.</span></span></div>`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:async d=>{const body={orgName:d.val('org'),daily:d.$('#ap_daily').getAttribute('aria-checked')==='true',emails:{me:d.val('e_me'),org:d.val('e_org')}};
      if(g.canRead)body.mail={me:d.val('m_me'),org:d.val('m_org')};
      const ok=await apDo(()=>PUT(WU('/applications/settings/save'),body),'Saved');if(ok===false)return false;
      if(body.mail&&(body.mail.me||body.mail.org)&&AP.data.ai)apCheckMail(true)}}]})};
function apCheckMail(quiet){AP.watch=Date.now()+60000;POST(WU('/applications/mail/check')).then(()=>{if(!quiet)toast('Looking for replies…');apLoad()}).catch(e=>{if(!quiet)toast(e.message||'Could not check.','err')})}
A.apMail=()=>apCheckMail(false);
