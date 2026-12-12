/* ---------- Members: everyone in the workspace, their streaks, comments about them, and (for admins) invite, pause, remove. Scores live here too. ---------- */
const MEMN={};   /* comments about a person, per workspace and person: {notes, at, busy, err} */
const MEMD={};   /* what is typed in the comment box, per person (so a refresh does not wipe it) */
const memKey=uid=>db.cur+':'+uid;
const memList=()=>(W().members||[]);
const memByUid=uid=>memList().find(m=>m.uid===uid)||null;
const memBoard=m=>(((W().board||{}).rows)||[]).find(r=>r.id===m.id)||null;
const memScore=m=>(W().scores||[]).find(r=>r.id===m.id)||null;
const memFirst=m=>((m&&m.name)||'').trim().split(/\s+/)[0]||'them';
const memIsMe=m=>!!m&&(m.id==='me'||m.uid===myUid());
/* what the signed-in person may do to this member (the server checks the same rules) */
function memCan(m){
  const ws=W(),owner=ws.role==='owner',admin=owner||ws.role==='admin';
  const other=!memIsMe(m)&&m.role!=='Owner';
  return {admin,edit:admin&&other&&m.status!=='invited'&&(owner||m.role!=='Admin'),cancel:admin&&m.status==='invited',owner}}

V.members={title:()=>'Members',render(el,r){
  const tab=r&&r.params&&r.params[0]==='scores'?'scores':'people';
  if(!SRV.on){el.innerHTML=`<div class="page">${pageHead('Members','People in this workspace')}<div class="ak-banner ak-banner--info">${ic('info','ak-ic--sm')}<span>Members are for teams. Sign in to a workspace on the server to see and invite people.</span></div></div>`;return}
  const admin=isAdmin(),ms=memList(),on=ms.filter(m=>m.status==='active'),paused=ms.filter(m=>m.status==='suspended').length,wait=ms.filter(m=>m.status==='invited').length;
  const sub=tab==='scores'?'Streaks, reviews and penalties on assigned work and policies':`${plural(on.length+paused,'person','people')}${paused?` · ${paused} paused`:''}${wait?` · ${wait} waiting to join`:''}`;
  el.innerHTML=`<div class="page">${pageHead('Members',sub,admin&&tab==='people'?`<button type="button" class="ak-btn" data-act="invite">${ic('plus','ak-ic--sm')} Invite people</button>`:'')}
   <div class="ak-tabs" role="tablist" aria-label="Members" style="margin-bottom:var(--space-4)">${[['people','People'],['scores','Scores']].map(([v,l])=>`<button type="button" role="tab" id="mem-tab-${v}" aria-selected="${tab===v}" data-act="memTab" data-v="${v}">${l}</button>`).join('')}</div>
   <div role="tabpanel" aria-labelledby="mem-tab-${tab}">${tab==='scores'?scoresHtml():memPeopleHtml()}</div></div>`;
  if(tab==='people')memFilter()}};
function memPeopleHtml(){
  const ms=memList().slice().sort((a,b)=>{const rk=x=>x.status==='invited'?2:x.status==='suspended'?1:0;return rk(a)-rk(b)});
  return `<div class="toolbar" role="search"><input class="ak-input" type="search" placeholder="Search people" aria-label="Search people" value="${esc(ui.memQ||'')}" data-in="memSearch"></div>
   <section class="ak-card flush members" aria-label="People in ${esc(W().name)}">${ms.map(memRow).join('')||`<div class="lrow ak-muted">Nobody here yet.</div>`}<div class="lrow ak-muted" id="mem-none" hidden>Nobody matches that search.</div></section>
   <p class="ak-help" style="margin-top:var(--space-3)">Everyone here can see who is in the workspace and how long their streak is. Open a person to see their streak and to leave a comment${isAdmin()?'. As an admin you can also change roles, pause someone’s access, or remove them':''}.</p>`}
function memRow(m){
  const me=memIsMe(m),inv=m.status==='invited',sus=m.status==='suspended',guest=m.role==='Guest',can=memCan(m),tiers=(W().board||{}).tiers||[];
  const b=!inv&&!guest?memBoard(m):null;
  const chips=[`<span class="ak-chip ak-chip--todo">${esc(m.role)}</span>`];
  if(sus)chips.push(`<span class="ak-chip ak-chip--blocked">${ic('lock','ak-ic--sm')}Paused</span>`);
  if(inv)chips.push(`<span class="ak-chip ak-chip--review">${ic('mail','ak-ic--sm')}Invited</span>`);
  if(b)chips.push(`${b.tier?tierChip(b.tier,tiers):''}<span class="ak-help">${b.streak?b.streak+' in a row':'No streak yet'}</span>`);
  const inner=`${avatarHtml({type:'person',...m})}<div class="grow" style="min-width:0"><div class="t clip">${esc(m.name||'You')}${me?' (you)':''}</div><div class="s clip">${esc(m.email||'')}</div><div class="mem-meta">${chips.join('')}</div></div>`;
  const menu=can.edit||can.cancel?`<button type="button" class="iconbtn" data-act="memMenu" data-id="${esc(m.id)}" aria-label="Actions for ${esc(m.name||'this person')}" aria-haspopup="menu">${ic('more')}</button>`:'';
  return `<div class="lrow mem-row${sus?' paused':''}" data-q="${esc(((m.name||'')+' '+(m.email||'')+' '+m.role).toLowerCase())}">${m.uid&&!inv?`<button type="button" class="mem-main" data-act="memOpen" data-id="${esc(m.uid)}" aria-label="Open ${esc(m.name||'this person')}">${inner}</button>`:`<div class="mem-main">${inner}</div>`}${menu}</div>`}
function memFilter(){
  const q=(ui.memQ||'').trim().toLowerCase(),rows=[...document.querySelectorAll('.mem-row')];let n=0;
  for(const r of rows){const hit=!q||(r.dataset.q||'').includes(q);r.hidden=!hit;if(hit)n++}
  const none=$('#mem-none');if(none)none.hidden=!(rows.length&&!n)}
IN.memSearch=el=>{ui.memQ=el.value;memFilter()};
A.memTab=el=>go(el.dataset.v==='scores'?'/members/scores':'/members');
A.memOpen=el=>{const uid=el.dataset.id;openDrawer('member',uid);memLoad(uid)};

/* ----- the actions on a person ----- */
async function memRole(m,label){
  try{await PATCH(WU('/members/'+encodeURIComponent(m.uid)),{role:ROLE_BY_LABEL[label]});await Sync.pull();toast(m.name+' is now '+label.toLowerCase().replace(/^a /,''));rerender();renderDrawer(true)}catch(e){errToast(e)}}
function memPause(m,on){
  const go_=async()=>{try{await POST(WU('/members/'+encodeURIComponent(m.uid)+'/suspend'),{suspended:on});await Sync.pull();toast(on?m.name+' is paused':m.name+' can use the workspace again');rerender();renderDrawer(true)}catch(e){errToast(e);return false}};
  if(!on)return go_();
  confirmDlg({title:`Pause ${m.name}?`,text:`${m.name} will not be able to open this workspace until you resume them. They stay on the list, and nothing they made is deleted. You can resume them at any time.`,label:'Pause access',danger:true,fn:go_})}
A.memMenu=el=>{
  const m=memList().find(x=>x.id===el.dataset.id);if(!m)return;const can=memCan(m);
  if(can.cancel){popMenu(el,[{label:'Cancel invitation',icon:'trash',danger:true,fn:()=>A.srvRevoke({dataset:{id:m.id}})}],{align:'right'});return}
  if(!can.edit)return;
  const roles=['Admin','Member','Guest'].filter(r=>can.owner||r!=='Admin');
  popMenu(el,[{head:'Role'},...roles.map(r=>({label:r,checked:m.role===r,fn:()=>{if(m.role!==r)memRole(m,r)}})),{sep:true},
    m.status==='suspended'?{label:'Resume access',icon:'play',fn:()=>memPause(m,false)}:{label:'Pause access',icon:'lock',fn:()=>memPause(m,true)},
    {label:'Remove from workspace',icon:'trash',danger:true,fn:()=>A.srvRemove({dataset:{id:m.id}})}],{align:'right'})};
A.memPause=el=>{const m=memByUid(el.dataset.id);if(m)memPause(m,el.dataset.on==='1')};
A.memRemove=el=>{const m=memByUid(el.dataset.id);if(m)A.srvRemove({dataset:{id:m.id}})};
CH.memRole=el=>{const m=memByUid(el.dataset.id);if(m&&m.role!==el.value)memRole(m,el.value)};

/* ----- comments about a person ----- */
async function memLoad(uid,force){
  const k=memKey(uid),c=MEMN[k]||(MEMN[k]={notes:null,at:0,busy:false,err:''});
  if(c.busy||(!force&&c.notes&&now()-c.at<30000))return;
  c.busy=true;
  try{const r=await GET(WU('/members/'+encodeURIComponent(uid)+'/notes'));c.notes=r.notes||[];c.err='';c.at=now()}
  catch(e){c.err=(e&&e.message)||'Could not load the comments.'}
  c.busy=false;
  if(ui.drawer&&ui.drawer.type==='member'&&ui.drawer.id===uid)renderDrawer()}
IN.memDraft=el=>{MEMD[memKey(el.dataset.id)]=Object.assign(MEMD[memKey(el.dataset.id)]||{aud:'person'},{text:el.value})};
CH.memAud=el=>{const k=memKey(el.dataset.id);MEMD[k]=Object.assign(MEMD[k]||{text:''},{aud:el.value})};
A.memNoteSend=async el=>{
  const uid=el.dataset.id,m=memByUid(uid),k=memKey(uid),d=MEMD[k]||{},ta=$('#mn_t'),text=((ta&&ta.value)||d.text||'').trim(),aud=d.aud||'person';
  if(!m)return;if(!text){toast('Write something first.','err');ta&&ta.focus();return}
  el.disabled=true;
  try{const r=await POST(WU('/members/'+encodeURIComponent(uid)+'/notes'),{body:text,audience:aud});
    const c=MEMN[k]||(MEMN[k]={notes:[],at:now(),busy:false,err:''});c.notes=(c.notes||[]).concat([r.note]);c.at=now();
    MEMD[k]={text:'',aud};toast(aud==='person'?`Only ${memFirst(m)} can read it`:'Everyone in the workspace can read it');renderDrawer(true)}
  catch(e){errToast(e);el.disabled=false}};
A.memNoteDel=async el=>{
  const uid=el.dataset.uid,k=memKey(uid),c=MEMN[k];
  try{await DEL(WU('/member-notes/'+encodeURIComponent(el.dataset.id)));if(c&&c.notes)c.notes=c.notes.filter(n=>n.id!==el.dataset.id);renderDrawer(true)}catch(e){errToast(e)}};

function memNoteHtml(n,m){
  const me=memIsMe(m),first=memFirst(m),who=n.mine?'You':(n.byName||'Someone');
  const aud=n.audience==='everyone'?`<span class="ak-chip ak-chip--progress" title="Everyone in the workspace can read this">${ic('globe','ak-ic--sm')}Everyone</span>`
    :`<span class="ak-chip ak-chip--review" title="Only ${esc(me?'you and '+(n.byName||'the writer'):first+' and '+(n.mine?'you':n.byName||'the writer'))} can read this">${ic('lock','ak-ic--sm')}${me?'Only you':'Only '+esc(first)}</span>`;
  const canDel=n.mine||(n.audience==='everyone'&&isAdmin());
  return `<li class="mem-note${n.mine?' mine':''}"><div class="ak-row" style="gap:8px;flex-wrap:wrap"><strong>${esc(who)}</strong><span class="ak-help">${esc(ago(n.at))}</span>${aud}${canDel?`<button type="button" class="iconbtn right" data-act="memNoteDel" data-id="${esc(n.id)}" data-uid="${esc(m.uid)}" aria-label="Delete this comment">${ic('trash','ak-ic--sm')}</button>`:''}</div><p style="margin:6px 0 0;white-space:pre-wrap;overflow-wrap:anywhere">${esc(n.body)}</p></li>`}
function memCommentsHtml(m){
  const me=memIsMe(m),c=MEMN[memKey(m.uid)]||{},first=memFirst(m),d=MEMD[memKey(m.uid)]||{text:'',aud:'person'},guestMe=isGuest();
  if(guestMe)return '';
  let list;
  if(c.err&&!c.notes)list=`<div class="ak-banner ak-banner--error" role="alert">${ic('alert','ak-ic--sm')}<span>${esc(c.err)} <button type="button" class="linkbtn" data-act="memNotesRetry" data-id="${esc(m.uid)}">Try again</button></span></div>`;
  else if(!c.notes)list=`<p class="ak-muted" role="status">Loading comments…</p>`;
  else if(!c.notes.length)list=`<p class="ak-muted" style="margin:0">${me?'Nobody has commented on you yet.':'No comments yet.'}</p>`;
  else list=`<ul class="mem-notes" style="list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:var(--space-2)">${c.notes.map(n=>memNoteHtml(n,m)).join('')}</ul>`;
  const form=me||m.status==='invited'?'':`<div class="ak-stack" style="gap:var(--space-2)"><div class="ak-field"><label for="mn_t">Comment about ${esc(m.name)}</label><textarea id="mn_t" class="ak-textarea" rows="3" maxlength="2000" placeholder="Write a comment" data-in="memDraft" data-id="${esc(m.uid)}">${esc(d.text||'')}</textarea></div>
    <fieldset class="mem-aud"><legend class="ak-label">Who can read it</legend>
     <label><input type="radio" name="mn_a" value="person" data-ch="memAud" data-id="${esc(m.uid)}"${(d.aud||'person')==='person'?' checked':''}><span><strong>Only ${esc(first)}</strong><br><span class="ak-help">${esc(first)} and you. Nobody else, not even admins.</span></span></label>
     <label><input type="radio" name="mn_a" value="everyone" data-ch="memAud" data-id="${esc(m.uid)}"${d.aud==='everyone'?' checked':''}><span><strong>Everyone in the workspace</strong><br><span class="ak-help">Everyone who is a member can read it.</span></span></label></fieldset>
    <div><button type="button" class="ak-btn" data-act="memNoteSend" data-id="${esc(m.uid)}">${ic('send','ak-ic--sm')} Comment</button></div></div>`;
  return `<section class="ak-stack" aria-labelledby="mem-ch"><h3 class="ak-h3" id="mem-ch" style="margin:0">${me?'Comments about you':'Comments'}</h3>${list}${form}</section>`}
A.memNotesRetry=el=>{memLoad(el.dataset.id,true)};

DR.member=s=>{
  const m=memByUid(s.id);if(!m)return null;
  const ws=W(),me=memIsMe(m),can=memCan(m),guest=m.role==='Guest',sus=m.status==='suspended',tiers=(ws.board||{}).tiers||[];
  const b=guest?null:memBoard(m),sc=memScore(m),c=MEMN[memKey(m.uid)];
  if(!c||(!c.busy&&(!c.notes||now()-c.at>=30000)))setTimeout(()=>memLoad(m.uid),0);
  const tile=(n,l,sub)=>`<div class="ak-card ak-stat"><span class="num">${n}</span><span class="lbl">${l}</span><span class="sub">${sub}</span></div>`;
  const tierName=b&&b.tier?((tiers.find(t=>t.id===b.tier)||{}).name||''):'';
  const stats=b?`<div class="mem-stats">${tile(b.streak,'Streak',b.streak?'in a row':'none yet')}${tile(b.best,'Best streak','so far')}${tile(esc(tierName||'None'),'Tier','by streak')}</div>`:'';
  const money=sc&&(can.admin||me)?`<div class="mem-stats two">${tile(sc.points,'Points','')}${tile(moneyN(sc.naira),'Penalties recorded','')}</div>`:'';
  const roleSel=can.edit?`<div class="ak-field"><label for="mem_role">Role</label><select id="mem_role" class="ak-select" data-ch="memRole" data-id="${esc(m.uid)}">${['Admin','Member','Guest'].filter(r=>can.owner||r!=='Admin'||m.role==='Admin').map(r=>`<option${m.role===r?' selected':''}>${r}</option>`).join('')}</select></div>`:'';
  const acts=can.edit?`<section class="ak-stack" aria-labelledby="mem-ah"><h3 class="ak-h3" id="mem-ah" style="margin:0">Manage access</h3>${roleSel}
    <div class="wrap-row">${sus?`<button type="button" class="ak-btn ak-btn--secondary" data-act="memPause" data-id="${esc(m.uid)}" data-on="0">${ic('play','ak-ic--sm')} Resume access</button>`:`<button type="button" class="ak-btn ak-btn--secondary" data-act="memPause" data-id="${esc(m.uid)}" data-on="1">${ic('lock','ak-ic--sm')} Pause access</button>`}<button type="button" class="ak-btn ak-btn--secondary danger" data-act="memRemove" data-id="${esc(m.uid)}">${ic('trash','ak-ic--sm')} Remove</button></div>
    <span class="ak-help">${sus?`${esc(m.name)} cannot open this workspace right now. Nothing they made was deleted.`:'Pausing blocks their access and can be undone. Removing takes them out of the workspace.'}</span></section>`:'';
  const body=`<div class="ak-stack" style="gap:var(--space-4)">
   ${sus?`<div class="ak-banner ak-banner--warn">${ic('lock','ak-ic--sm')}<span>${me?'Your access is paused.':`${esc(m.name)}’s access is paused by an admin.`}</span></div>`:''}
   <div class="ak-stack" style="gap:2px"><div class="ak-help">${esc(m.email||'')}</div>${m.joined?`<div class="ak-help">Joined ${esc(new Date(m.joined).toLocaleDateString('en-GB',{day:'numeric',month:'long',year:'numeric'}))}</div>`:''}</div>
   ${stats}${money}${acts}${memCommentsHtml(m)}</div>`;
  return {label:m.name||'Member',head:`<div class="ak-row" style="gap:12px;min-width:0;flex:1">${avatarHtml({type:'person',...m},'ak-avatar--lg')}<div style="min-width:0"><h2 class="ak-h3" style="margin:0;overflow-wrap:anywhere">${esc(m.name||'You')}${me?' (you)':''}</h2><div class="wrap-row" style="margin-top:4px"><span class="ak-chip ak-chip--todo">${esc(m.role)}</span>${sus?`<span class="ak-chip ak-chip--blocked">${ic('lock','ak-ic--sm')}Paused</span>`:''}${b&&b.tier?tierChip(b.tier,tiers):''}</div></div></div>`,body}};
