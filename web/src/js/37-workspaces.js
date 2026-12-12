/* ================= Aiki: every workspace, with what is waiting in each =================
   The list on the Spaces page, the switcher menu and the sidebar button show a number beside each workspace before it is opened.
   The workspace that is open is counted from what is on screen (so it is live); the others are asked from the server every so often.
   The number is: unread Inbox items + unread team chat + open work that someone gave you or that was given to everyone. */
const WB={counts:{},at:0,busy:false,inv:[],invKey:'',invAt:0,invBusy:false,verify:false};
const wbWaiting=ws=>!ws?0:unreadCount(ws)+((ws.talk||{}).unread||0)+(ws.todos||[]).filter(t=>!['done','cancelled','review'].includes(t.status)&&(t.everyone||(personIdOf(t.assignee)==='me'&&needsReview(t)))).length;
const wsBadge=id=>SRV.on?(id===db.cur?wbWaiting(W()):(WB.counts[id]||0)):wbWaiting(db.ws[id]);
const wsBadgeOthers=()=>wsChoices().filter(w=>w.id!==db.cur).reduce((n,w)=>n+wsBadge(w.id),0);
const wsBadgeText=n=>n>99?'99+':String(n);
const wsOthersChip=()=>{const n=wsBadgeOthers()+(SRV.on?WB.inv.length:0);return n?`<span class="ak-chip ak-chip--count wsb" aria-label="${n} waiting in your other workspaces or invitations">${wsBadgeText(n)}</span>`:''};
const wsChip=(id,cls='')=>{const n=wsBadge(id);return n?`<span class="ak-chip ak-chip--count wsb ${cls}" aria-label="${n} waiting">${wsBadgeText(n)}</span>`:''};

function wsRows(){
  return wsChoices().map(w=>{
    const here=w.id===db.cur,info=(SRV.workspaces||[]).find(x=>x.id===w.id)||{},role=info.role,n=wsBadge(w.id);
    const sub=[here?'Open now':info.suspended?'Paused by an admin':'Tap to open',role?role[0].toUpperCase()+role.slice(1):''].filter(Boolean).join(' · ');
    const act=here?'':' role="button" tabindex="0" data-key="row" data-act="switchWsTo" data-id="'+esc(w.id)+'"';
    return `<div class="lrow wsrow${here?' here':' link'}"${act}${here?' aria-current="true"':''}><span class="wsmark" aria-hidden="true">${esc(initials(w.name))}</span><div class="grow"><div class="t clip">${esc(w.name)}</div><div class="s">${esc(sub)}${n?` · <b>${n} waiting</b>`:''}</div></div>${wsChip(w.id)}${here?ic('check','ak-ic--sm'):''}</div>`}).join('')}
/* invitations sent to this person's email address, shown with their workspaces so a workspace they were invited to cannot go missing */
function invRows(){
  const out=WB.inv.map(i=>`<div class="lrow wsrow inv"><span class="wsmark" aria-hidden="true">${esc(initials(i.workspace))}</span><div class="grow"><div class="t clip">${esc(i.workspace)}</div><div class="s">${esc(i.inviter?'Invited by '+i.inviter:'You were invited')} · ${esc(i.role[0].toUpperCase()+i.role.slice(1))}</div></div><button type="button" class="ak-btn ak-btn--sm" data-act="invJoin" data-id="${esc(i.id)}">Join</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="invNo" data-id="${esc(i.id)}">Decline</button></div>`);
  if(WB.verify)out.push(`<div class="lrow wsrow inv"><div class="grow"><div class="t">Someone invited your email address</div><div class="s">Confirm the address to see the invitation here, or open the link in the email you were sent.</div></div><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="invConfirm">Confirm email</button></div>`);
  return out.length?`<div class="ak-overline" style="padding:var(--space-3) var(--space-4) 0">Invitations waiting for you</div>${out.join('')}<div class="ak-overline" style="padding:var(--space-3) var(--space-4) 0">Your workspaces</div>`:''}
const wsList=()=>invRows()+wsRows();
function wsCard(){
  return `<section class="ak-card flush" aria-labelledby="ws-h" style="margin-bottom:var(--space-5)"><div class="card-h" style="padding:var(--space-4) var(--space-4) 0"><h2 id="ws-h">Your workspaces</h2><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm more" data-act="newWs">${ic('plus','ak-ic--sm')} New workspace</button></div><div id="wslist">${wsList()}</div></section>`}

/* redraw whatever shows the numbers */
function wbPaint(){refreshChrome();const l=$('#wslist');if(l)l.innerHTML=wsList()}
async function wbLoad(force){
  invLoad();
  if(!SRV.on||!SRV.ready||WB.busy||(SRV.workspaces||[]).length<2)return;
  if(!force&&now()-WB.at<10000)return;
  WB.busy=true;
  try{const r=await GET('/api/workspace-badges');WB.at=now();const c=(r&&r.counts)||{};if(JSON.stringify(c)!==JSON.stringify(WB.counts)){WB.counts=c;wbPaint()}}
  catch(e){}finally{WB.busy=false}}
if(!WB.timer){WB.timer=setInterval(()=>{if(!document.hidden)wbLoad()},30000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)wbLoad()})}

async function invLoad(force){
  if(!SRV.on||!SRV.ready||WB.invBusy)return;
  if(!force&&now()-WB.invAt<20000)return;
  WB.invBusy=true;
  try{const r=await GET('/api/invites/mine');WB.invAt=now();const k=JSON.stringify([r.invites,!!r.needsVerify]);
    if(k!==WB.invKey){WB.invKey=k;WB.inv=r.invites||[];WB.verify=!!r.needsVerify;wbPaint()}}
  catch(e){}finally{WB.invBusy=false}}
if(!WB.itimer){WB.itimer=setInterval(()=>{if(!document.hidden)invLoad()},60000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)invLoad()})}
A.invJoin=el=>invAccept(el.dataset.id,el);
async function invAccept(id,el){
  if(el)el.disabled=true;
  try{const r=await POST('/api/invites/mine/'+encodeURIComponent(id)+'/accept');
    try{await Sync.flush()}catch(e){}
    setUser((await GET('/api/auth/me')).user);WB.invKey='';await invLoad(true);
    await loadWorkspace(r.workspaceId);toast('You joined '+W().name);go('/today');renderCurrent(true)}
  catch(e){if(el)el.disabled=false;errToast(e)}}
A.invNo=async el=>{try{await POST('/api/invites/mine/'+encodeURIComponent(el.dataset.id)+'/decline');await invLoad(true);toast('Invitation declined')}catch(e){errToast(e)}};
A.invConfirm=async()=>{
  let r;try{r=await POST('/api/invites/mine/confirm')}catch(e){errToast(e);return}
  if(r.verified){await invLoad(true);return}
  if(!r.emailed){toast('This Aiki cannot send email. Use the link in the invitation email instead.','err');return}
  const email=(SRV.user&&SRV.user.email)||'';
  dialog({title:'Confirm your email',sub:'We sent a 6-digit code to '+email+'.',body:`<div class="ak-field"><label for="icode">Code</label><input id="icode" name="c" class="ak-input" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="123456" data-autofocus></div>`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Confirm',fn:async d=>{
      try{await POST('/api/auth/verify-code',{email,code:d.val('c')});if(SRV.user)SRV.user.emailVerified=true;db.user.emailVerified=true;toast('Email confirmed');await invLoad(true)}
      catch(e){toast(e.message||'That code did not work.','err');return false}}}]})};
