/* ================= Aiki: every workspace, with what is waiting in each =================
   The list on the Spaces page, the switcher menu and the sidebar button show a number beside each workspace before it is opened.
   The workspace that is open is counted from what is on screen (so it is live); the others are asked from the server every so often.
   The number is: unread Inbox items + unread team chat + open work that someone gave you or that was given to everyone. */
const WB={counts:{},at:0,busy:false};
const wbWaiting=ws=>!ws?0:unreadCount(ws)+((ws.talk||{}).unread||0)+(ws.todos||[]).filter(t=>!['done','cancelled','review'].includes(t.status)&&(t.everyone||(personIdOf(t.assignee)==='me'&&needsReview(t)))).length;
const wsBadge=id=>SRV.on?(id===db.cur?wbWaiting(W()):(WB.counts[id]||0)):wbWaiting(db.ws[id]);
const wsBadgeOthers=()=>wsChoices().filter(w=>w.id!==db.cur).reduce((n,w)=>n+wsBadge(w.id),0);
const wsBadgeText=n=>n>99?'99+':String(n);
const wsOthersChip=()=>{const n=wsBadgeOthers();return n?`<span class="ak-chip ak-chip--count wsb" aria-label="${n} waiting in your other workspaces">${wsBadgeText(n)}</span>`:''};
const wsChip=(id,cls='')=>{const n=wsBadge(id);return n?`<span class="ak-chip ak-chip--count wsb ${cls}" aria-label="${n} waiting">${wsBadgeText(n)}</span>`:''};

function wsRows(){
  return wsChoices().map(w=>{
    const here=w.id===db.cur,role=((SRV.workspaces||[]).find(x=>x.id===w.id)||{}).role,n=wsBadge(w.id);
    const sub=[here?'Open now':'Tap to open',role?role[0].toUpperCase()+role.slice(1):''].filter(Boolean).join(' · ');
    const act=here?'':' role="button" tabindex="0" data-key="row" data-act="switchWsTo" data-id="'+esc(w.id)+'"';
    return `<div class="lrow wsrow${here?' here':' link'}"${act}${here?' aria-current="true"':''}><span class="wsmark" aria-hidden="true">${esc(initials(w.name))}</span><div class="grow"><div class="t clip">${esc(w.name)}</div><div class="s">${esc(sub)}${n?` · <b>${n} waiting</b>`:''}</div></div>${wsChip(w.id)}${here?ic('check','ak-ic--sm'):''}</div>`}).join('')}
function wsCard(){
  return `<section class="ak-card flush" aria-labelledby="ws-h" style="margin-bottom:var(--space-5)"><div class="card-h" style="padding:var(--space-4) var(--space-4) 0"><h2 id="ws-h">Your workspaces</h2><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm more" data-act="newWs">${ic('plus','ak-ic--sm')} New workspace</button></div><div id="wslist">${wsRows()}</div></section>`}

/* redraw whatever shows the numbers */
function wbPaint(){refreshChrome();const l=$('#wslist');if(l)l.innerHTML=wsRows()}
async function wbLoad(force){
  if(!SRV.on||!SRV.ready||WB.busy||(SRV.workspaces||[]).length<2)return;
  if(!force&&now()-WB.at<10000)return;
  WB.busy=true;
  try{const r=await GET('/api/workspace-badges');WB.at=now();const c=(r&&r.counts)||{};if(JSON.stringify(c)!==JSON.stringify(WB.counts)){WB.counts=c;wbPaint()}}
  catch(e){}finally{WB.busy=false}}
if(!WB.timer){WB.timer=setInterval(()=>{if(!document.hidden)wbLoad()},30000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)wbLoad()})}
