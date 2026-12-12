/* ================= Aiki: team work (reviews, files on to-dos, scores, policies) =================
   A to-do that someone gives to somebody else is not finished until the person who gave it has reviewed it: the
   assignee hands it in, the assigner rates it 1 to 5 stars with a comment, and only then is it fully done. Good work
   on time builds a streak; a missed deadline, a low rating or a policy not agreed to in time ends it, and the penalty
   the admin chose is recorded on both people. The server enforces all of it: this file only shows it and asks for it. */
const ATTACH_EXT=['png','jpg','jpeg','gif','webp','pdf','csv','xls','xlsx','doc','docx'];
const ATTACH_ACCEPT=ATTACH_EXT.map(e=>'.'+e).join(',');
const personIdOf=p=>p&&p.type==='person'?p.id:null;
const isAdmin=()=>!SRV.on||['owner','admin'].includes((W()||{}).role);
const isGuest=()=>SRV.on&&(W()||{}).role==='guest';
const memberOf=id=>W().members.find(m=>m.id===id&&m.status!=='invited');
const whoName=id=>id==='me'?'You':((memberOf(id)||{}).name||'Someone');
const rulesOf=()=>W().rules||DEFAULT_RULES;
const needsReview=t=>{const a=personIdOf(t.assignee),b=personIdOf(t.assignedBy);return !!(a&&b&&a!==b)};
const assignerOf=t=>memberOf(personIdOf(t.assignedBy));
const iAmBoss=t=>isAdmin()||personIdOf(t.assignedBy)==='me';
const closedTodo=t=>t.status==='done'&&!!t.review;
/* the person who assigned it reviews it; an admin can step in when that person has left */
const canReview=t=>{if(!needsReview(t))return false;const b=personIdOf(t.assignedBy);return b==='me'||(isAdmin()&&!memberOf(b))};
/* work for everyone, pinned work, and who may change what: the server decides, this only shows it. Members are sent just the to-dos that are theirs, given to everyone or pinned. */
const whoVal=t=>t.everyone?'everyone':t.assignee?t.assignee.type+':'+t.assignee.id:'none';
const onTodo=t=>personIdOf(t.assignee)==='me'||personIdOf(t.assignedBy)==='me'||(!t.assignee&&!t.pinned&&!t.everyone);
const canEditTodo=t=>!SRV.on||isAdmin()||!!t.everyone||onTodo(t);
const READ_ONLY='This to-do is pinned for everyone to read. Only the people on it, or an admin, can change it.';
const editGuard=t=>canEditTodo(t)||(toast(READ_ONLY,'err'),false);
const todoAv=(t,a,sz)=>t.everyone?`<span class="ak-avatar ${sz}" title="Everyone" role="img" aria-label="Everyone">${ic('users','ak-ic--sm')}</span>`:avatarHtml(a,sz);
const filesOf=t=>W().files.filter(f=>f.todo===t.id);
const statusLabel=t=>t.status==='done'&&t.review?'Fully done':SN[t.status];
const reviewQueue=()=>SRV.on?W().todos.filter(t=>t.status==='review'&&canReview(t)):[];
const policiesToAgree=()=>(SRV.on&&W()&&W().role!=='guest')?(W().policies||[]).filter(p=>p.by!=='me'&&!((W().policyAcks||{})[p.id]||{}).mine):[];
/* "2 to-dos waiting for your review" and "1 policy to agree to", shown above the page like the "needs your OK" strip */
function teamStrip(sheet){
  if(!SRV.on||!W())return '';const rq=reviewQueue().length,pp=policiesToAgree().length,pv=pollsToVote().length,d=sheet?' data-dclose':'';
  return (rq?`<a class="needs-ok" href="#/todos?f=review"${d}>${ic('star','ak-ic--sm')}${plural(rq,'to-do')} waiting for your review</a>`:'')+(pp?`<a class="needs-ok" href="#/policies"${d}>${ic('shield','ak-ic--sm')}${plural(pp,'policy','policies')} to agree to</a>`:'')+(pv?`<a class="needs-ok" href="#/polls"${d}>${ic('poll','ak-ic--sm')}${plural(pv,'poll')} to vote on</a>`:'')}
const starsHtml=n=>`<span class="stars" role="img" aria-label="${n} out of 5 stars">${'★'.repeat(n)}<i>${'★'.repeat(5-n)}</i></span>`;
const REASON_TEXT={late:'Missed the deadline',low:'Not done well',rework:'Sent back for rework',policy:'Policy not agreed in time',on_time:'Done well and on time',policy_ok:'Agreed to a policy on time',self_ok:'Finished your own to-do on time',self_late:'Missed the deadline on your own to-do',todopen:'Penalty set on the to-do'};

/* ---------- a penalty set on one to-do: what happens if the person it is given to misses the deadline ---------- */
const PEN_KINDS=[['none','No penalty'],['points','Points off'],['naira','A fixed amount (naira)'],['salary_pct','A share of salary'],['equity_pct','A share of equity'],['suspension','Suspension'],['sack','Sack'],['removal','Removal from the workspace']];
const PEN_UNIT={points:{u:'points',step:'1',ph:'How many'},naira:{u:'₦',step:'1',ph:'Amount'},salary_pct:{u:'% of salary',step:'0.01',ph:'0.01 to 100'},equity_pct:{u:'% of equity',step:'0.01',ph:'0.01 to 100'},suspension:{u:'days',step:'1',ph:'Days (optional)',opt:true}};
function penText(p){if(!p||!p.kind)return '';const k=p.kind,v=p.value,n=x=>Number(x).toLocaleString('en-NG');
  return k==='points'?plural(v,'point')+' off':k==='naira'?moneyN(v):k==='salary_pct'?n(v)+'% of salary':k==='equity_pct'?n(v)+'% of equity':k==='suspension'?(v?'Suspension for '+plural(v,'day'):'Suspension (an admin decides how long)'):k==='sack'?'Sack':k==='removal'?'Removal from the workspace':''}
/* the picker; "id" keeps its labels unique and "ch" is the change handler (CH[ch]) for the drawer, none in the New to-do dialog */
function penBox(id,p,o={}){if(!SRV.on)return '';const k=(p&&p.kind)||'none',u=PEN_UNIT[k];
  return `<div class="ak-field pen-box" id="${id}"${o.hidden?' hidden':''}><label for="${id}_k">Penalty if the deadline is missed (optional)</label><div class="two" style="gap:var(--space-3)"><select id="${id}_k" name="pk" class="ak-select" data-ch="penKind" data-pen="k"${o.ch?` data-pch="${o.ch}"`:''}${o.dis?' disabled':''}>${PEN_KINDS.map(([v,l])=>`<option value="${v}"${k===v?' selected':''}>${l}</option>`).join('')}</select><div class="pen-val"${u?'':' hidden'}><input id="${id}_v" name="pv" type="number" inputmode="decimal" min="0" step="${u?u.step:'1'}" class="ak-input" value="${p&&p.value!=null?esc(String(p.value)):''}" placeholder="${u?u.ph:''}" aria-label="Penalty amount"${o.ch?` data-ch="${o.ch}" data-pen="v"`:''}${o.dis?' disabled':''}><span class="pen-unit">${u?esc(u.u):''}</span></div></div><div class="ak-help">${o.help||'Only applies if there is a due date. Aiki keeps the record and tells you both. Shares of pay or equity, suspension, sacking and removal are carried out by an admin.'}</div></div>`}
CH.penKind=(el,e)=>{const box=el.closest('.pen-box');if(!box)return;const u=PEN_UNIT[el.value],val=box.querySelector('.pen-val'),inp=box.querySelector('input[name="pv"]');
  if(val)val.hidden=!u;if(inp){inp.step=u?u.step:'1';inp.placeholder=u?u.ph:'';inp.value='';const un=box.querySelector('.pen-unit');if(un)un.textContent=u?u.u:'';if(u&&!inp.value)setTimeout(()=>inp.focus({preventScroll:true}),0)}
  if(el.dataset.pch&&CH[el.dataset.pch])CH[el.dataset.pch](el,e)};
/* what the picker holds: {p} for a penalty (or null for none), {need:true} while an amount is still missing, {err} when it is not valid */
function penRead(box){const sel=box&&box.querySelector('select[name="pk"]');if(!sel||sel.value==='none')return {p:null};const k=sel.value,u=PEN_UNIT[k];if(!u)return {p:{kind:k}};
  const raw=((box.querySelector('input[name="pv"]')||{}).value||'').trim();if(!raw)return u.opt?{p:{kind:k}}:{need:true};
  const n=Number(raw);if(!isFinite(n))return {err:'The penalty amount must be a number.'};
  if(u.step==='0.01'){if(n<0.01||n>100)return {err:'A share must be between 0.01% and 100%.'};return {p:{kind:k,value:Math.round(n*100)/100}}}
  if(n<1||n!==Math.floor(n))return {err:'The penalty amount must be a whole number, 1 or more.'};
  if(k==='suspension'&&n>365)return {err:'A suspension can be at most 365 days.'};
  return {p:{kind:k,value:n}}}
CH.tdPen=el=>{const t=todoById(ui.drawer&&ui.drawer.id);if(!t||!editGuard(t))return;const r=penRead(el.closest('.pen-box'));if(r.need)return;if(r.err){toast(r.err,'err');return}
  if(penText(r.p)===penText(t.penalty))return;
  mut(()=>{if(r.p)t.penalty=r.p;else delete t.penalty;t.updated=now();t.log.push({who:ME(),at:now(),text:r.p?'set the penalty if missed: '+penText(r.p):'took the penalty off'})});
  toast(r.p?'Penalty saved.':'Penalty removed.');renderDrawer(true)};

/* ---------- what the person doing the work, and the person who gave it, may do ---------- */
/* returns false when the change is fine, a message when it is not, and true when it was handled by opening the review */
function reviewGuard(t,status){
  if(closedTodo(t)&&status!==t.status)return 'This to-do is fully done and closed. Add a new to-do instead.';
  if(!needsReview(t))return false;
  const boss=assignerOf(t),bn=boss?boss.name:'the person who assigned it';
  if(status==='done'){
    if(canReview(t)&&t.status==='review'){openReview(t.id);return true}
    if(canReview(t))return 'It has not been handed in yet. You can review it once '+((assigneeOf(t.assignee)||{}).name||'they')+' hands it in.';
    return 'This needs a review from '+bn+' before it is fully done. Hand it in for review.'}
  if(status==='cancelled'&&!iAmBoss(t))return 'Only '+bn+' or an admin can cancel this.';
  return false}
function submitForReview(t){
  if(!t||!needsReview(t)||personIdOf(t.assignee)!=='me')return false;
  setStatus(t.id,'review',true);const b=assignerOf(t);toast(`Handed in. ${b?b.name:'They'} will review it.`);return true}
A.tdSubmit=()=>{const t=todoById(ui.drawer&&ui.drawer.id);if(t&&submitForReview(t))renderDrawer(true)};
A.tdReview=()=>openReview(ui.drawer&&ui.drawer.id);
A.openReviewFor=el=>openReview(el.dataset.id);

/* ---------- the review: 1 to 5 stars and a comment ---------- */
function openReview(id){
  const t=todoById(id);if(!t)return;const a=assigneeOf(t.assignee),good=rulesOf().goodStars;let stars=0;
  const ctl=dialog({title:'Review this work',sub:`${a?a.name:'They'} handed in “${t.title}”.`,
   body:`<div class="ak-field"><span id="rv_l" style="font:600 14px/20px var(--font-sans)">How well was it done?</span><div class="starpick" role="radiogroup" aria-labelledby="rv_l">${[1,2,3,4,5].map(n=>`<button type="button" role="radio" aria-checked="false" aria-label="${n} star${n>1?'s':''}" data-rstar="${n}" data-on="false">★</button>`).join('')}</div><span class="ak-help" id="rv_h" aria-live="polite">${good>1?`${good} stars or more counts as done well and adds to their streak. Fewer ends the streak.`:'Every rating counts as done well.'}</span></div>
   <div class="ak-field"><label for="rv_c">Comment</label><textarea id="rv_c" name="comment" class="ak-textarea" rows="4" maxlength="2000" placeholder="What went well? What should change?"></textarea><span class="ak-help">Required for a low rating, or when you send it back.</span></div>`,
   actions:[{label:'Cancel',kind:'ghost'},{label:'Send back for rework',kind:'secondary',fn:c=>sendReview(c,'rework')},{label:'Finish and rate',fn:c=>sendReview(c,'accept')}]});
  const paint=()=>ctl.$$('[data-rstar]').forEach(b=>{const on=+b.dataset.rstar<=stars;b.dataset.on=String(on);b.setAttribute('aria-checked',String(+b.dataset.rstar===stars))});
  ctl.el.addEventListener('click',e=>{const b=e.target.closest('[data-rstar]');if(!b)return;stars=+b.dataset.rstar;paint()});
  ctl.el.addEventListener('keydown',e=>{const b=e.target.closest&&e.target.closest('[data-rstar]');if(!b||!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();stars=clamp((+b.dataset.rstar)+(e.key==='ArrowRight'?1:-1),1,5);paint();const n=ctl.$(`[data-rstar="${stars}"]`);n&&n.focus()});
  async function sendReview(c,decision){
    const comment=c.val('comment').trim();
    if(decision==='accept'){
      if(!stars){toast('Pick a rating from 1 to 5 stars.','err');return false}
      if(stars<good&&!comment){toast('Add a short comment to explain a low rating.','err');c.$('#rv_c').focus();return false}
    }else if(!comment){toast('Say what needs to change, so they know what to fix.','err');c.$('#rv_c').focus();return false}
    try{
      const j=await POST(WU('/todos/'+encodeURIComponent(id)+'/review'),{decision,stars:decision==='accept'?stars:undefined,comment});
      Sync.applyUpsert(j.todo,true);Sync.pull().catch(()=>{});
      toast(decision==='accept'?`Fully done. You rated it ${stars} out of 5.`:'Sent back with your comment.');
      rerender();if(ui.drawer)renderDrawer(true)
    }catch(e){errToast(e);return false}}}

/* ---------- the to-do panel: who gave it, the review, and files ---------- */
const isPersonalTodo=t=>SRV.on&&personIdOf(t.assignee)==='me'&&!needsReview(t);
/* a to-do you keep for yourself also counts toward your streak when it has a due date */
function personalNote(t){
  if(!isPersonalTodo(t)||!t.due)return '';
  if(t.penLate)return `<div class="ak-banner ak-banner--warn">${ic('alert','ak-ic--sm')}<span>The due day ended with this still open, so your streak went back to 0.</span></div>`;
  if(t.status==='done'||t.status==='cancelled')return '';
  return `<p class="ak-help" style="margin:0">Finish it by ${esc(dayLabel(t.due))} to add to your streak.</p>`}
/* after you finish one of your own to-dos, tell the person if their streak grew */
function streakWatch(t,status){
  if(!isPersonalTodo(t)||!t.due||status!=='done')return;
  const before=((W().scores||[]).find(s=>s.id==='me')||{}).streak||0;
  setTimeout(async()=>{try{await Sync.flush();await Sync.pull();const now_=((W().scores||[]).find(s=>s.id==='me')||{}).streak||0;if(now_>before)toast(`Streak: ${now_} in a row`);rerender()}catch(_){}},300)}
function reviewPanel(t){
  if(!needsReview(t))return personalNote(t);
  const b=assignerOf(t),bn=b?(b.id==='me'?'you':b.name):'the person who assigned it',a=assigneeOf(t.assignee),mineWork=personIdOf(t.assignee)==='me';
  let h=`<p class="ak-help" style="margin:0">Given by ${esc(b?(b.id==='me'?'you':b.name):'someone who has left')}. ${t.penLate?'The deadline passed, and that is recorded in Scores.':''}</p>`;
  if(t.review){
    const rb=t.review.by==='me'?'you':(memberOf(t.review.by)||{}).name||'the reviewer';
    h+=`<div class="ak-card ak-stack" style="gap:6px" aria-label="Review"><div class="ak-row">${starsHtml(t.review.stars)}<strong>${t.review.stars} out of 5</strong><span class="ak-chip ak-chip--${t.review.late?'blocked':'done'}" style="margin-left:auto">${t.review.late?'Late':'On time'}</span></div>${t.review.comment?`<div>${esc(t.review.comment)}</div>`:''}<div class="ak-help">Reviewed by ${esc(rb)} · ${ago(t.review.at)}</div></div>`}
  else if(t.status==='review')h+=canReview(t)?`<div class="ak-banner ak-banner--info">${ic('star','ak-ic--sm')}<span><strong>${esc(a?a.name:'They')} handed this in.</strong> Review it to finish it, or send it back with a comment.</span></div>`:`<div class="ak-banner ak-banner--info">${ic('clock','ak-ic--sm')}<span>Handed in. Waiting for ${esc(bn)} to review it.</span></div>`;
  else if(mineWork&&t.reworks)h+=`<div class="ak-banner ak-banner--warn">${ic('alert','ak-ic--sm')}<span>${esc(bn)} sent this back. Read the last comment, fix it and hand it in again.</span></div>`;
  return `<div class="ak-stack" style="gap:var(--space-2)">${h}</div>`}
function attachHtml(t){
  const fl=filesOf(t).slice().sort((a,b)=>(a.at||0)-(b.at||0)),can=!isGuest();
  const row=f=>`<div class="lrow"><span class="attico">${ic(FILE_ICON[f.kind]||'files')}</span><button type="button" class="attlink grow" data-act="tdOpenFile" data-id="${f.id}"><span class="t clip">${esc(f.name)}</span><span class="s clip">${fmtSize(f.size||0)} · ${esc(whoName(f.by))} · ${ago(f.at)}</span></button><button type="button" class="iconbtn" data-act="fileDownload" data-id="${f.id}" aria-label="Download ${esc(f.name)}">${ic('download')}</button>${f.by==='me'||isAdmin()?`<button type="button" class="iconbtn" data-act="tdFileDel" data-id="${f.id}" aria-label="Remove ${esc(f.name)}">${ic('trash')}</button>`:''}</div>`;
  return `<div class="ak-stack" id="att"><div class="ak-row"><h2 class="ak-h3" style="margin:0">Files</h2>${fl.length?`<span class="ak-help">${plural(fl.length,'file')}</span>`:''}<span class="grow"></span>${can?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="tdAttach">${ic('clip','ak-ic--sm')} Attach</button><input type="file" id="tdfile" multiple hidden accept="${ATTACH_ACCEPT}" data-ch="tdFiles" aria-label="Choose files to attach">`:''}</div>${fl.length?`<div class="ak-card flush">${fl.map(row).join('')}</div>`:`<div class="ak-help">Pictures, PDF, CSV, Excel and Word files. ${needsReview(t)?'Both of you can add files.':''}</div>`}</div>`}
A.tdAttach=()=>{const i=$('#tdfile');i&&i.click()};
CH.tdFiles=async el=>{
  const t=todoById(ui.drawer&&ui.drawer.id);const files=[...el.files];el.value='';if(!t||!files.length)return;let n=0;
  for(const f of files){
    if(!ATTACH_EXT.includes(extOf(f.name))){toast(`${f.name} was skipped. You can attach pictures, PDF, CSV, Excel and Word files.`,'err');continue}
    if(await ingestFile(f,{todo:t.id}))n++}
  if(n){toast(n===1?'File attached':n+' files attached');mut(()=>{t.updated=now()},{silent:true})}
  if(ui.drawer)renderDrawer(true)};
A.tdOpenFile=async el=>{
  const f=fileById(el.dataset.id);if(!f)return;const u=await urlOf(f);if(!u){toast('That file could not be loaded. Check your connection and try again.','err');return}
  if(f.kind==='image')dialog({title:f.name,wide:true,body:`<img class="preview-img" alt="${esc(f.name)}" src="${u}">`,actions:[{label:'Download',kind:'secondary',close:false,fn:()=>{dl(f);return false}},{label:'Close',kind:'ghost'}]});
  else if(extOf(f.name)==='pdf')dialog({title:f.name,wide:true,body:`<iframe title="${esc(f.name)}" src="${u}" style="width:100%;height:65vh;border:1px solid var(--border-hairline);border-radius:var(--radius-md);background:var(--surface-card)"></iframe>`,actions:[{label:'Download',kind:'secondary',close:false,fn:()=>{dl(f);return false}},{label:'Close',kind:'ghost'}]});
  else dl(f)};
A.tdFileDel=el=>{const f=fileById(el.dataset.id);if(!f)return;confirmDlg({title:'Remove this file?',text:`“${f.name}” will be deleted for everyone on this to-do.`,label:'Remove file',danger:true,fn:()=>{const u=urlCache.get(f.id);if(u){URL.revokeObjectURL(u);urlCache.delete(f.id)}idb.del(f.id);mut(()=>{W().files=W().files.filter(x=>x.id!==f.id)});toast('File removed');if(ui.drawer)renderDrawer(true)}})};
function todoBadges(t){const n=filesOf(t).length;return (t.everyone?`<span class="due">${ic('users','ak-ic--sm')}Everyone</span>`:t.pinned?`<span class="due">${ic('pin','ak-ic--sm')}Pinned</span>`:'')+(n?`<span class="due" title="${plural(n,'file')}">${ic('clip','ak-ic--sm')}${n}</span>`:'')+(t.review?`<span class="due">${starsHtml(t.review.stars)}</span>`:needsReview(t)&&t.status==='review'?`<span class="due">${ic('clock','ak-ic--sm')}Review</span>`:'')}

/* ---------- Scores ---------- */
const moneyN=n=>'₦'+Math.round(n||0).toLocaleString('en-NG');
function ruleLines(){
  const R=rulesOf(),g=R.goodStars,amt=r=>r.on?([r.points?plural(r.points,'point'):'',r.naira?moneyN(r.naira):''].filter(Boolean).join(' and ')||'no amount set'):'no penalty set';
  return [
   `Hand in a to-do someone gave you on time and get ${g} star${g>1?'s':''} or more: you earn points equal to the stars, and your streak goes up by 1.`,
   `Missing the deadline: streak back to 0, ${amt(R.late)}.`,
   `A review under ${g} star${g>1?'s':''}: streak back to 0, ${amt(R.low)}.`,
   `Not agreeing to a policy by its deadline: streak back to 0, ${amt(R.policy)}. Agreeing on time earns 1 point and adds to the streak.`,
   R.rework.on?`Work sent back for rework: streak back to 0, ${amt(R.rework)}.`:null,
   `Your own to-dos with a due date count too: finish by the due day for 1 point and a streak step (up to 5 a day). If the due day ends with it still open, the streak goes back to 0. There is no penalty amount, because nobody else is involved.`].filter(Boolean)}
function ledgerRow(e,admin){
  const bad=e.kind!=='earn',who=e.who==='me'?'You':whoName(e.who),oth=e.other&&e.other!==e.who?whoName(e.other):'',byTxt=oth?` · ${e.ref.type==='policy'?'published by':'assigned by'} ${esc(oth)}`:'';
  const amt=e.kind==='earn'?`<strong class="run-ok">+${plural(e.points,'point')}</strong>`:(e.points||e.naira)?`<strong class="run-bad">${e.points?'−'+plural(e.points,'point'):''}${e.points&&e.naira?' · ':''}${e.naira?moneyN(e.naira):''}</strong>`:e.reason==='todopen'&&e.note?`<strong class="run-bad">${esc(e.note)}</strong>`:`<span class="ak-muted">Streak ended</span>`;
  const open=e.ref.type==='todo'&&todoById(e.ref.id),link=open?` data-act="openTodoRef" data-id="${e.ref.id}" role="button" tabindex="0" data-key="row"`:e.ref.type==='policy'?` data-act="openPolicies" role="button" tabindex="0" data-key="row"`:'';
  return `<div class="lrow${link?' link':''}"${link}><span class="ak-avatar ak-avatar--sm" style="flex:none;${bad?'color:var(--status-blocked-ink)':'color:var(--status-done-ink)'}" aria-hidden="true">${ic(bad?'alert':'check','ak-ic--sm')}</span><div class="grow"><div class="t clip">${esc(e.label||REASON_TEXT[e.reason]||e.reason)}${e.waived?' <span class="ak-chip ak-chip--cancelled">Waived</span>':''}</div><div class="s clip">${esc(e.title)} · ${admin||e.who!=='me'?esc(who)+' · ':''}${ago(e.at)}${byTxt}</div>${e.note&&bad&&!(e.reason==='todopen'&&!e.points&&!e.naira)?`<div class="s">${esc(e.note)}</div>`:''}</div><div style="text-align:right;flex:none">${amt}</div>${admin&&bad&&!e.waived?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="waive" data-id="${e.id}">Waive</button>`:''}</div>`}
A.openTodoRef=el=>showTodo(el.dataset.id);
A.openPolicies=()=>go('/policies');
A.waive=el=>{const e=(W().ledger||[]).find(x=>x.id===el.dataset.id);if(!e)return;
  confirmDlg({title:'Waive this penalty?',text:`${whoName(e.who)} gets the ${[e.points?plural(e.points,'point'):'',e.naira?moneyN(e.naira):''].filter(Boolean).join(' and ')||'record'} back. Their streak is not restored.${e.reason==='todopen'&&!e.points&&!e.naira?' Aiki only kept the record of this one, so nothing else changes.':''}`,label:'Waive penalty',fn:async()=>{try{await POST(WU('/ledger/'+encodeURIComponent(e.id)+'/waive'));await Sync.pull();toast('Penalty waived');rerender()}catch(x){errToast(x);return false}}})};
function rulesCard(){
  const R=rulesOf(),defs=[['late','Missing a deadline','A to-do someone gave out is still not handed in when its due day ends.'],['low','A low review','The review is below the “done well” rating.'],['policy','Not agreeing to a policy in time','Someone has not agreed by the deadline.'],['rework','Work sent back for rework','Off by default: the reviewer sends it back for changes.']];
  const row=([k,l,d])=>{const r=R[k];return `<div class="rule"><div class="ak-switchrow"><button type="button" class="ak-switch" role="switch" aria-checked="${r.on}" aria-labelledby="rl_${k}" data-act="ruleToggle" data-r="${k}"></button><span id="rl_${k}"><strong>${l}</strong><br><span class="ak-help">${d}</span></span></div><div class="two" style="gap:var(--space-3)"><div class="ak-field"><label for="rp_${k}">Points off</label><input id="rp_${k}" class="ak-input" type="number" inputmode="numeric" min="0" max="1000" step="1" value="${r.points}" data-ch="ruleNum" data-r="${k}" data-f="points"${r.on?'':' disabled'}></div><div class="ak-field"><label for="rn_${k}">Naira recorded (₦)</label><input id="rn_${k}" class="ak-input" type="number" inputmode="numeric" min="0" step="100" value="${r.naira}" data-ch="ruleNum" data-r="${k}" data-f="naira"${r.on?'':' disabled'}></div></div></div>`};
  return `<div class="ak-card ak-stack" id="rules"><h2 class="ak-h3" style="margin:0">Penalty rules</h2><p class="ak-muted" style="margin:0;font-size:14px">Choose what happens by itself when someone misses. Aiki applies it, and records it for the person and for whoever assigned the work or published the policy. A missed deadline or a low review always ends the streak. The naira amount is a record only: Aiki never takes money.</p>${defs.map(row).join('')}<div class="ak-field" style="max-width:360px"><label for="rg">Counts as done well from</label><select id="rg" class="ak-select" data-ch="ruleGood">${[1,2,3,4,5].map(n=>`<option value="${n}"${R.goodStars===n?' selected':''}>${n} star${n>1?'s':''} and up</option>`).join('')}</select></div></div>`}
async function saveRules(patch){try{const j=await PUT(WU('/rules'),{rules:patch});W().rules=j.rules;toast('Saved');rerender()}catch(e){errToast(e);rerender()}}
A.ruleToggle=el=>{const r=el.dataset.r,cur=rulesOf()[r];saveRules({[r]:{...cur,on:!cur.on}})};
CH.ruleNum=el=>{const r=el.dataset.r,f=el.dataset.f,v=Number(el.value);if(!Number.isInteger(v)||v<0||v>(f==='points'?1000:1e8)){toast('Use a whole number, 0 or more.','err');rerender();return}saveRules({[r]:{...rulesOf()[r],[f]:v}})};
CH.ruleGood=el=>saveRules({goodStars:+el.value});
Object.assign(IC,{gem:'<path d="M6 4h12l4 5-10 11L2 9z"/><path d="M2 9h20M9 4l-2 5 5 11 5-11-2-5"/>'});
const tierChip=(id,tiers)=>{const t=(tiers||[]).find(x=>x.id===id);return t?`<span class="tier tier--${t.id}">${ic('gem','ak-ic--sm')}${esc(t.name)}</span>`:`<span class="tier tier--none">No streak yet</span>`};
/* everyone's streak, for everyone: ranked, with the tier each streak has reached */
function leaderboardCard(){
  const ws=W(),b=ws.board||{tiers:[],rows:[]};if(!SRV.on||!b.rows.length)return '';
  const rows=b.rows.slice().sort((x,y)=>y.streak-x.streak||y.best-x.best),nameOf=id=>id==='me'?(db.user.name||'You'):((memberOf(id)||{}).name||'Someone');
  let rank=0,prev=null;const ranked=rows.map((r,i)=>{if(r.streak!==prev){rank=i+1;prev=r.streak}return {...r,rank}});
  const me=rows.find(r=>r.id==='me'),up=me&&b.tiers.slice().reverse().find(t=>t.min>me.streak),ladder=b.tiers.slice().reverse();
  return `<section class="ak-card flush lb" style="margin-bottom:var(--space-4)" aria-labelledby="h-lb"><div class="ak-row" style="padding:var(--space-3) var(--space-4);flex-wrap:wrap"><h2 class="ak-h3" id="h-lb" style="margin:0">Leaderboard</h2><span class="ak-help">Streaks in ${esc(ws.name)}</span></div>
   ${me?`<div class="lrow lb-me"><div class="grow"><div class="t">${me.streak?`You are ${tierChip(me.tier,b.tiers)}`:'Start your streak'}</div><div class="s">${up?`${plural(up.min-me.streak,'more on-time job')} to reach ${esc(up.name)}.`:me.streak?'You are at the top tier. Keep it going.':''}</div></div></div>`:''}
   <ol class="lb-list" style="list-style:none;margin:0;padding:0">${ranked.map(r=>{const m=r.id==='me'?{type:'person',...personOf('me')}:{type:'person',...(memberOf(r.id)||{name:'Someone'})};return `<li class="lrow lb-row${r.id==='me'?' me':''}"><span class="lb-rank" aria-label="Rank ${r.rank}">${r.rank}</span>${avatarHtml(m,'ak-avatar--sm')}<div class="grow"><div class="t clip">${esc(nameOf(r.id))}${r.id==='me'?' (you)':''}</div><div class="s clip">Best streak ${r.best}</div></div>${tierChip(r.tier,b.tiers)}<span class="lb-n" title="Streak"><b>${r.streak}</b> in a row</span></li>`}).join('')}</ol>
   <div class="lb-key" role="note"><span class="ak-help">Tiers by streak:</span>${ladder.map(t=>`<span class="tier tier--${t.id}">${esc(t.name)} ${t.min}+</span>`).join('')}</div></section>`}
V.scores={title:()=>'Scores',render(el){
  const ws=W(),admin=isAdmin(),mine=(ws.scores||[]).find(s=>s.id==='me')||{points:0,streak:0,best:0,naira:0},led=ws.ledger||[];
  const tile=(n,l,s)=>`<div class="ak-card ak-stat"><span class="num">${n}</span><span class="lbl">${l}</span><span class="sub">${s}</span></div>`;
  const team=(ws.scores||[]).slice().sort((a,b)=>b.streak-a.streak||b.points-a.points);
  el.innerHTML=`<div class="page">${pageHead('Scores','Streaks, reviews and penalties on assigned work and policies')}
   <div class="ak-stats three" style="margin-bottom:var(--space-4)">${tile(mine.streak,'Your streak',(()=>{const r=((W().board||{}).rows||[]).find(x=>x.id==='me');return r&&r.tier?esc(((W().board.tiers||[]).find(t=>t.id===r.tier)||{}).name||'')+' tier · in a row':'on time and done well, in a row'})())}${tile(mine.points,'Your points','Best streak: '+mine.best)}${tile(moneyN(mine.naira),'Penalties recorded',mine.naira?'Recorded against you':'None')}</div>
   ${leaderboardCard()}
   ${admin?`<div class="ak-card flush" style="margin-bottom:var(--space-4)"><div class="ak-row" style="padding:var(--space-3) var(--space-4)"><h2 class="ak-h3" style="margin:0">Team</h2></div>${team.length?team.map(s=>{const m=s.id==='me'?{type:'person',...personOf('me')}:{type:'person',...(memberOf(s.id)||{name:'Someone'})};return `<div class="lrow">${avatarHtml(m,'ak-avatar--sm')}<div class="grow"><div class="t clip">${esc(m.name)}${s.id==='me'?' (you)':''}</div><div class="s clip">${plural(s.points,'point')} · best streak ${s.best}${s.naira?' · '+moneyN(s.naira)+' recorded':''}</div></div><span class="ak-chip ak-chip--${s.streak?'done':'todo'}" title="Streak">${s.streak} in a row</span></div>`}).join(''):'<div class="lrow ak-muted">No team members yet.</div>'}</div>`:''}
   <div class="ak-card ak-stack" style="margin-bottom:var(--space-4)"><h2 class="ak-h3" style="margin:0">How scores work</h2><ul style="margin:0;padding-left:1.2em;font-size:14px" class="ak-stack">${ruleLines().map(l=>`<li>${esc(l)}</li>`).join('')}</ul><span class="ak-help">To-dos you give to helpers, or leave unassigned, do not count.</span></div>
   <div class="ak-card flush" style="margin-bottom:var(--space-4)"><div class="ak-row" style="padding:var(--space-3) var(--space-4)"><h2 class="ak-h3" style="margin:0">${admin?'Record':'Your record'}</h2></div>${led.length?led.map(e=>ledgerRow(e,admin)).join(''):`<div class="lrow ak-muted">${admin?'Nothing recorded yet.':'Nothing recorded yet. Finish work someone gave you, on time and well, to start a streak.'}</div>`}</div>
   ${admin?rulesCard():''}</div>`}};

/* ---------- Policies ---------- */
const policyAck=p=>((W().policyAcks||{})[p.id])||{};
function policyDueChip(p,agreed){const d=dueInfo(p.due);if(!p.due||!d)return '';const late=d.late&&!agreed;return `<span class="ak-chip ak-chip--${late?'blocked':'todo'}">${ic('calendar','ak-ic--sm')}Agree by ${esc(new Date(fromKey(p.due)).toLocaleDateString('en-GB',{day:'numeric',month:'short'}))}${late?' · overdue':''}</span>`}
function policyCard(p){
  const ws=W(),admin=isAdmin(),ack=policyAck(p),mine=ack.mine,publisher=p.by==='me',f=p.fileId&&fileById(p.fileId),overdue=p.due&&dueInfo(p.due)&&dueInfo(p.due).late;
  let who='';
  if(publisher)who=`<span class="ak-help">You published this. Everyone else is asked to agree.</span>`;
  else if(ws.role==='guest')who='';
  else if(mine)who=`<span class="ak-chip ak-chip--done">${ic('check','ak-ic--sm')}You agreed on ${esc(fullDate(mine))}</span>`;
  else who=`<div class="ak-stack" style="gap:6px;align-items:flex-start"><button type="button" class="ak-btn" data-act="policyAgree" data-id="${p.id}">${ic('check','ak-ic--sm')} I have read and agree</button><span class="ak-help">${overdue?'The deadline has passed, so agreeing now is recorded as late. ':''}Saved with your name and the time.</span></div>`;
  let team='';
  if(admin&&ack.agreed){
    const n=(ack.agreed||[]).length,m=(ack.missing||[]).length,tot=n+m,pct=tot?Math.round(n/tot*100):0;
    team=`<div class="ak-stack" style="gap:6px"><div class="ak-row"><strong>${n} of ${tot} agreed</strong></div><div class="ak-bars"><div class="ak-bar" style="grid-template-columns:1fr"><div class="track"><div class="fill" style="width:${pct}%;background:var(--bar-done,var(--status-done-ink))"></div></div></div></div>${m?`<div class="wrap-row"><span class="ak-help">Still to agree:</span>${ack.missing.map(id=>`<span class="ak-chip ak-chip--todo">${esc(whoName(id))}</span>`).join('')}</div>`:'<span class="ak-help">Everyone has agreed.</span>'}</div>`}
  return `<section class="ak-card ak-stack" aria-label="${esc(p.title)}"><div class="ak-row" style="align-items:flex-start;flex-wrap:wrap"><div class="grow" style="min-width:0"><h2 class="ak-h3" style="margin:0;overflow-wrap:anywhere">${esc(p.title)}</h2>${p.desc?`<p style="margin:6px 0 0;overflow-wrap:anywhere">${esc(p.desc)}</p>`:''}</div><div class="wrap-row">${(p.ver||1)>1?`<span class="ak-chip ak-chip--review">Version ${p.ver}</span>`:''}${policyDueChip(p,!!mine||publisher)}</div></div>
   ${f?`<div class="ak-row"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="tdOpenFile" data-id="${f.id}">${ic('doc','ak-ic--sm')} Read “${esc(f.name.length>28?f.name.slice(0,26)+'…':f.name)}”</button><button type="button" class="iconbtn" data-act="fileDownload" data-id="${f.id}" aria-label="Download ${esc(f.name)}">${ic('download')}</button></div>`:'<span class="ak-help">The file for this policy is not available.</span>'}
   ${who}${team}${admin?`<div class="wrap-row"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="policyEdit" data-id="${p.id}">${ic('edit','ak-ic--sm')} Edit</button><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="policyRenew" data-id="${p.id}">${ic('refresh','ak-ic--sm')} Ask everyone to agree again</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" style="color:var(--danger)" data-act="policyDelete" data-id="${p.id}">${ic('trash','ak-ic--sm')} Delete</button></div>`:''}</section>`}
V.policies={title:()=>'Policies',render(el){
  const ws=W(),admin=isAdmin(),list=(ws.policies||[]).slice().sort((a,b)=>(b.at||0)-(a.at||0));
  const add=`<button type="button" class="ak-btn" data-act="newPolicy">${ic('plus','ak-ic--sm')} Add policy</button>`;
  el.innerHTML=`<div class="page">${pageHead('Policies','Rules and agreements your team reads and agrees to',admin?add:'')}<div class="ak-stack" style="gap:var(--space-4)">${list.length?list.map(policyCard).join(''):empty('shield','No policies yet',admin?'Upload your staff policy, code of conduct or an agreement. Everyone is asked to read it and agree by the deadline you set, and Aiki keeps the record.':'Nothing to agree to right now. When an admin adds a policy, it shows up here.',admin?add:'')}</div></div>`}};
async function pickPolicyFile(inp){const f=inp&&inp.files&&inp.files[0];if(!f)return null;if(!ATTACH_EXT.includes(extOf(f.name))){toast('Use a PDF, Word, Excel, CSV or picture file.','err');return undefined}return f}
const policyFields=(p={})=>`<div class="ak-field"><label for="np_t">Title</label><input id="np_t" name="title" class="ak-input" maxlength="120" value="${esc(p.title||'')}" placeholder="Staff code of conduct" data-autofocus></div><div class="ak-field"><label for="np_d">What it is about (optional)</label><textarea id="np_d" name="desc" class="ak-textarea" rows="3" maxlength="2000">${esc(p.desc||'')}</textarea></div><div class="ak-field"><label for="np_due">Agree by (optional)</label><input id="np_due" name="due" type="date" class="ak-input" value="${esc(p.due||'')}"><span class="ak-help">After this day, anyone who has not agreed gets the policy penalty you set in Scores.</span></div>`;
A.newPolicy=()=>dialog({title:'Add a policy',sub:'Upload the document your team needs to agree to.',body:`${policyFields()}<div class="ak-field"><label for="np_f">Document</label><input id="np_f" type="file" class="ak-input" accept="${ATTACH_ACCEPT}"><span class="ak-help">PDF, Word, Excel, CSV or a picture, up to ${(SRV.cfg&&SRV.cfg.maxUploadMb)||25} MB.</span></div>`,
  actions:[{label:'Cancel',kind:'ghost'},{label:'Publish',fn:async d=>{
    const title=d.val('title').trim();if(!title){toast('Give the policy a title.','err');d.$('#np_t').focus();return false}
    const f=await pickPolicyFile(d.$('#np_f'));if(f===undefined)return false;if(!f){toast('Choose the policy document to upload.','err');return false}
    const rec=await serverIngest(f,{policy:true});if(!rec)return false;
    mut(()=>{W().policies.unshift({id:uid('p'),title,desc:d.val('desc').trim(),fileId:rec.id,due:d.val('due')||null,by:'me',ver:1,at:now()});logActivity(`You published the policy “${title}”`,'me')});
    toast('Policy published. Everyone is asked to agree.')}}]});
A.policyEdit=el=>{const p=(W().policies||[]).find(x=>x.id===el.dataset.id);if(!p)return;
  dialog({title:'Edit policy',body:policyFields(p),actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:d=>{const title=d.val('title').trim();if(!title){toast('Give the policy a title.','err');return false}mut(()=>{p.title=title;p.desc=d.val('desc').trim();p.due=d.val('due')||null});toast('Saved')}}]})};
A.policyRenew=el=>{const p=(W().policies||[]).find(x=>x.id===el.dataset.id);if(!p)return;
  dialog({title:'Ask everyone to agree again',sub:`“${p.title}” becomes version ${(p.ver||1)+1}. Everyone is asked again, even if they agreed before.`,body:`<div class="ak-field"><label for="rn_f">New document (optional)</label><input id="rn_f" type="file" class="ak-input" accept="${ATTACH_ACCEPT}"><span class="ak-help">Leave it empty to keep the same document.</span></div><div class="ak-field"><label for="rn_due">Agree by (optional)</label><input id="rn_due" name="due" type="date" class="ak-input" value=""></div>`,
   actions:[{label:'Cancel',kind:'ghost'},{label:'Ask again',fn:async d=>{
     const f=await pickPolicyFile(d.$('#rn_f'));if(f===undefined)return false;
     try{
       if(f){const rec=await serverIngest(f,{policy:true});if(!rec)return false;mut(()=>{p.fileId=rec.id},{silent:true});await Sync.flush().catch(()=>{})}
       await POST(WU('/policies/'+encodeURIComponent(p.id)+'/renew'),{due:d.val('due')||''});await Sync.pull();toast('Everyone was asked to agree again.');rerender()
     }catch(e){errToast(e);return false}}}]})};
A.policyDelete=el=>{const p=(W().policies||[]).find(x=>x.id===el.dataset.id);if(!p)return;
  confirmDlg({title:'Delete this policy?',text:`“${p.title}” and everyone's agreements to it are removed. This cannot be undone.`,label:'Delete policy',danger:true,fn:()=>{mut(()=>{W().policies=W().policies.filter(x=>x.id!==p.id);if(p.fileId)W().files=W().files.filter(f=>f.id!==p.fileId)});toast('Policy deleted')}})};
A.policyAgree=el=>{const p=(W().policies||[]).find(x=>x.id===el.dataset.id);if(!p)return;
  dialog({title:'Agree to this policy?',sub:p.title,body:`<p style="margin:0">By agreeing, you confirm you have read and accept it. This is saved with your name and the time.</p>`,actions:[{label:'Not yet',kind:'ghost'},{label:'I have read and agree',fn:async()=>{try{const j=await POST(WU('/policies/'+encodeURIComponent(p.id)+'/agree'));await Sync.pull();toast(j.late?'Saved. The deadline had passed, so the policy penalty applies.':'Thank you. Your agreement is saved.',j.late?'err':'');rerender()}catch(e){errToast(e);return false}}}]})};
