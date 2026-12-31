/* ================= Aiki: what is waiting on you =================
   The "Needs your attention" card on Today: work given to you with a live countdown and what a missed deadline costs, reviews and
   policies waiting on you, meetings and calls, and unread messages. Reminders come as toasts (and a browser pop-up when Aiki is in
   another tab) at 3 hours, 1 hour, 15 minutes and when a deadline passes. A thin warning bar follows you on other screens while a
   deadline is under 3 hours away. Everything here is worked out on this device from what the sync already sent, so the countdowns
   and reminders run while Aiki is open. The server still decides and records the penalty itself. */
const ATT_H=3600000,ATT_MIN=60000,ATT_RANK={late:0,urgent:1,soon:2,ok:3};
const ATT={dismissed:new Set(),timer:null,shown:7};
const attOn=()=>!!(SRV.on&&SRV.ready&&db&&db.cur&&W());
const attTz=()=>(W()&&W().tz)||(db&&db.user&&db.user.tz)||'Africa/Lagos';

/* the end of a due day in the workspace's time zone: a to-do due on the 12th is late from the 13th, 00:00, the same rule as the server's */
function attOffset(ts,tz){const p=tzParts(ts,tz);return Date.UTC(p.y,p.m-1,p.d,p.h,p.mi)-Math.floor(ts/ATT_MIN)*ATT_MIN}
function attEndOfDay(key,tz){
  const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(key||'');if(!m)return null;
  try{const g=Date.UTC(+m[1],+m[2]-1,+m[3]+1,0,0);let t=g-attOffset(g,tz);t=g-attOffset(t,tz);return t}catch(e){return fromKey(key)+DAY}}
function attSpan(ms){
  const m=Math.max(0,Math.floor(ms/ATT_MIN));if(m<1)return 'under a minute';if(m<60)return m+' min';
  const h=Math.floor(m/60);if(h<24)return h+' h'+(m%60?' '+(m%60)+' min':'');
  const d=Math.floor(h/24);return d+(d===1?' day':' days')+(h%24?' '+(h%24)+' h':'')}

/* what a missed deadline costs, in the words of the workspace's own rules */
const attAmount=r=>r&&r.on?[r.points?plural(r.points,'point'):'',r.naira?moneyN(r.naira):''].filter(Boolean).join(' and '):'';
function attPenalty(kind,late,recorded){
  if(kind==='self')return late?(recorded?'Your streak went back to 0.':'The day has ended, so your streak goes back to 0.'):'If it is still open when the day ends, your streak goes back to 0. No money is taken.';
  const amt=attAmount(rulesOf()[kind==='policy'?'policy':'late']);
  if(late&&recorded)return amt?'Penalty recorded in Scores. Your streak went back to 0.':'Your streak went back to 0.';
  if(late)return amt?`The deadline has passed. ${amt} and your streak reset are recorded the next time Aiki checks.`:'The deadline has passed. Your streak is reset the next time Aiki checks.';
  return amt?`Missing it costs ${amt} and sends your streak back to 0.`:'Missing it sends your streak back to 0. No penalty amount is set.'}
const attPenShort=(kind)=>{if(kind==='self')return 'streak resets if missed';const a=attAmount(rulesOf()[kind==='policy'?'policy':'late']);return a?'costs '+a+' if missed':'streak resets if missed'};

/* everything that needs this person, soonest first */
function attItems(t0=now()){
  if(!attOn())return [];const ws=W(),tz=attTz(),out=[];
  const sevOf=left=>left<=0?'late':left<=3*ATT_H?'urgent':left<=DAY?'soon':'ok';
  const add=o=>out.push(Object.assign({sev:'ok',at:null,pen:'',penShort:'',btn:''},o));
  for(const t of openTodos(ws)){
    const mine=personIdOf(t.assignee)==='me',shared=!!t.everyone;
    if(!mine&&!shared)continue;
    if(t.status==='review')continue;  // handed in: it is waiting on the reviewer, not on you
    const given=mine&&needsReview(t),self=mine&&!given,at=t.due?attEndOfDay(t.due,tz):null,left=at==null?null:at-t0;
    if(self&&!t.application&&(at==null||left>2*DAY||-left>2*DAY))continue;  // your own to-dos only count when they are close, or just missed
    if(t.application&&at==null)continue;  // an application counts down from the day it has a closing date
    const kind=given?'work':self?'self':'shared',by=given?assignerOf(t):null;
    add({key:'w'+t.id,kind:'work',icon:'todo',id:t.id,act:'openTodo',title:t.title,at,left,
      sub:`${t.key} · ${t.application?'application':given?'from '+(by?(by.id==='me'?'you':by.name):'someone'):self?'your own to-do':'for everyone'}`,
      sev:left==null?'ok':sevOf(left),pen:left==null||kind==='shared'||t.application?'':attPenalty(kind==='self'?'self':'work',left<=0,!!t.penLate)+(given&&t.penalty?` ${left<=0?'The penalty set on it':'The person who gave it also set'}: ${penText(t.penalty)}.`:''),
      penShort:kind==='shared'||t.application?'':attPenShort(kind==='self'?'self':'work')+(given&&t.penalty?' · '+penText(t.penalty):''),recorded:!!t.penLate,nodl:left==null})}
  for(const t of reviewQueue())add({key:'r'+t.id,kind:'review',icon:'star',id:t.id,act:'openReviewFor',title:'Review: '+t.title,sev:'soon',
    sub:`${(assigneeOf(t.assignee)||{}).name||'Someone'} handed it in ${ago(t.submittedAt||t.updated)}`,btn:'Review'});
  for(const p of policiesToAgree()){
    const at=p.due?attEndOfDay(p.due,tz):null,left=at==null?null:at-t0,rec=p.penAt!=null&&p.penAt===p.ver;
    add({key:'p'+p.id,kind:'policy',icon:'shield',id:p.id,go:'/policies',title:'Agree to: '+p.title,at,left,sub:'Policy · read it and agree',sev:left==null?'soon':sevOf(left),
      pen:left==null?'':attPenalty('policy',left<=0,rec),penShort:attPenShort('policy'),recorded:rec})}
  const meta=(ws.calls||{}),liveIds=new Set((meta.live||[]).map(c=>c.id));
  for(const c of (meta.live||[]).filter(x=>!x.on))add({key:'l'+c.id,kind:'live',icon:c.kind==='audio'?'phone':'video',id:c.id,act:'clJoin',callKind:c.kind,title:(c.title||'Call')+' is on now',sev:'urgent',
    sub:`${c.byName||'Someone'} · ${plural(c.n||1,'person','people')} on the call`,btn:'Join'});
  for(const c of (meta.upcoming||[])){
    if(liveIds.has(c.id))continue;const left=c.at-t0;if(left<-30*ATT_MIN)continue;
    add({key:'m'+c.id,kind:'meeting',icon:'calendar',id:c.id,go:'/call/'+c.id,title:c.title||'Meeting',at:c.at,left,sub:`${clSched(c.at)}${c.byName?' · set up by '+c.byName:''}`,
      sev:left<=15*ATT_MIN?'urgent':left<=3*ATT_H?'soon':'ok',btn:'Open'})}
  const tk=tkUnread();if(tk>0)add({key:'tk',kind:'msg',icon:'chats',go:'/talk',title:plural(tk,'unread team message'),sub:'Team chat',sev:'soon'});
  const ib=unreadCount();if(ib>0)add({key:'ib',kind:'msg',icon:'inbox',go:'/inbox',title:plural(ib,'unread inbox item'),sub:'Inbox',sev:'ok'});
  out.sort((a,b)=>ATT_RANK[a.sev]-ATT_RANK[b.sev]||(a.at==null?Infinity:a.at)-(b.at==null?Infinity:b.at));
  return out.filter(x=>!shutView(x.key==='tk'?'talk':x.key==='ib'?'inbox':{work:'todos',review:'todos',policy:'policies',live:'calls',meeting:'calls'}[x.kind]))}

/* the little countdown on the right of a row */
function attCd(it,t0=now()){
  if(it.at==null)return it.kind==='work'&&it.nodl?'No deadline':'';
  const left=it.at-t0;
  if(it.kind==='meeting')return left>=ATT_MIN?'in '+attSpan(left):left>-ATT_MIN?'starting now':'started '+attSpan(-left)+' ago';
  return left>0?attSpan(left)+' left':attSpan(-left)+' overdue'}
function attRow(it,t0){
  const cd=attCd(it,t0),act=it.act?`data-act="${it.act}" data-id="${esc(it.id)}"${it.callKind?` data-kind="${esc(it.callKind)}"`:''}`:`data-act="attGo" data-to="${esc(it.go)}"`;
  return `<div class="lrow link att-row att-${it.sev}" role="button" tabindex="0" data-key="row" ${act}><span class="att-ic" aria-hidden="true">${ic(it.icon)}</span>
   <div class="grow"><div class="t clip">${esc(it.title)}</div><div class="s clip">${esc(it.sub)}</div>${it.pen?`<div class="att-pen">${ic('alert','ak-ic--sm')}<span>${esc(it.pen)}</span></div>`:''}</div>
   ${cd?`<span class="att-cd att-cd--${it.sev}"${it.at!=null?` data-at="${it.at}" data-ck="${it.kind==='meeting'?'m':'w'}"`:''}>${esc(cd)}</span>`:''}${it.btn?`<span class="ak-btn ak-btn--secondary ak-btn--sm" aria-hidden="true">${it.btn}</span>`:''}</div>`}
function attCard(items=attItems()){
  if(!items.length)return '';const t0=now(),shown=items.slice(0,ATT.shown),hid=items.length-shown.length;
  const warn=items.filter(i=>i.sev==='late'||i.sev==='urgent').length,sig=items.map(i=>i.key+i.sev).join('|');
  return `<section class="ak-card flush att" id="att" data-sig="${esc(sig)}" style="margin-bottom:var(--space-4)${warn?';border-color:var(--bar-blocked)':''}" aria-labelledby="h-att">
   <div class="card-h" style="padding:var(--space-4) var(--space-4) 0"><h2 id="h-att">Needs your attention</h2><span class="ak-chip ak-chip--${warn?'blocked':'count'}">${items.length}</span></div>
   ${shown.map(i=>attRow(i,t0)).join('')}${hid>0?`<a class="lrow link" style="text-decoration:none;color:inherit" href="#/todos"><span class="grow">${hid} more</span><span class="ak-help">All to-dos</span></a>`:''}
   <div class="att-foot ak-help">Countdowns and reminders run while Aiki is open.</div></section>`}
A.attGo=el=>go(el.dataset.to);

/* the warning bar on other screens: only deadlines that are under 3 hours away, or were just missed */
function attStripItems(items){return items.filter(i=>(i.kind==='work'||i.kind==='policy')&&i.at!=null&&(i.sev==='urgent'||(i.sev==='late'&&-i.left<DAY))&&!ATT.dismissed.has(i.key+i.sev)&&!(i.kind==='work'&&i.sev==='late'&&i.recorded))}
function attStripInner(items=attItems()){
  if(!attOn()||(typeof route!=='undefined'&&route&&route.name==='today'))return '';
  const s=attStripItems(items);if(!s.length)return '';const i=s[0],more=s.length-1,late=i.sev==='late',cd=attCd(i);
  return `<div class="needs-ok att-warn att-warn--${i.sev}" role="${late?'alert':'status'}"><span aria-hidden="true">${ic(late?'alert':'clock','ak-ic--sm')}</span>
   <span class="att-warn-t grow"><b>${esc(i.title)}</b> · <span data-at="${i.at}" data-ck="w">${esc(cd)}</span>${i.penShort?' · '+esc(i.penShort):''}${more?` · and ${more} more`:''}</span>
   <button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" ${i.kind==='policy'?`data-act="attGo" data-to="/policies"`:`data-act="openTodo" data-id="${esc(i.id)}"`}>Open</button>
   <button type="button" class="iconbtn" data-act="attDismiss" data-k="${esc(i.key+i.sev)}" aria-label="Dismiss this warning">${ic('x','ak-ic--sm')}</button></div>`}
A.attDismiss=el=>{ATT.dismissed.add(el.dataset.k);attPaintStrip()};
/* the bar is its own fixed element, not part of the sidebar: on a phone the sidebar is not there */
function attPaintStrip(items){
  let bar=$('#att-bar');const h=attStripInner(items);
  if(!bar){if(!h)return;bar=document.createElement('div');bar.id='att-bar';bar.setAttribute('role','region');bar.setAttribute('aria-label','Deadline warning');document.body.appendChild(bar)}
  if(bar.dataset.h!==h){bar.innerHTML=h;bar.dataset.h=h}
  bar.hidden=!h;document.body.classList.toggle('att-has-bar',!!h);
  document.documentElement.style.setProperty('--att-h',h?bar.offsetHeight+'px':'0px')}

/* keep what is on screen true as the clock moves: numbers change in place, the card is rebuilt only when something crosses a line */
function attPaintCard(items){
  const box=$('#att');
  if(!items.length){if(box&&route.name==='today')bgRerender();return}
  if(!box){if(route.name==='today')bgRerender();return}
  const sig=items.map(i=>i.key+i.sev).join('|');
  if(box.dataset.sig!==sig){if(isTyping&&isTyping()&&box.contains(document.activeElement))return;box.outerHTML=attCard(items);return}
  const t0=now();$$('#att .att-cd[data-at]').forEach(e=>{const it=items.find(i=>String(i.at)===e.dataset.at&&attCd(i,t0)),cd=it?attCd(it,t0):'';if(cd&&e.textContent!==cd)e.textContent=cd})}
function attTickNumbers(){const t0=now();$$('#att-bar [data-at]').forEach(e=>{const at=+e.dataset.at,left=at-t0;e.textContent=left>0?attSpan(left)+' left':attSpan(-left)+' overdue'})}

/* ---------- reminders ---------- */
/* what this device has already been told is kept per person and workspace, so a reminder comes once and a reload does not repeat it. The first time on a
   device nothing counts as new: what is already close or late is marked as told, and the card shows it. */
const attKey=()=>'aiki.att.'+((SRV.user&&SRV.user.id)||'u')+'.'+db.cur;
const ATT_STEPS=[['h3',3*ATT_H],['h1',ATT_H],['m15',15*ATT_MIN],['late',0]];
const attMine=()=>openTodos(W()).filter(t=>t.status!=='review'&&((personIdOf(t.assignee)==='me'&&needsReview(t))||t.everyone));
const attSettled=it=>(it.kind==='work'||it.kind==='policy')&&it.left!=null&&it.left<=0&&(it.recorded||-it.left>DAY);
function attCrossed(it){
  if(it.at==null||it.left==null)return [];
  if(it.kind==='meeting')return it.left>0&&it.left<=ATT_H?['h1']:[];  // the floating banner covers the last 15 minutes
  if(it.kind!=='work'&&it.kind!=='policy')return [];
  if(attSettled(it))return ATT_STEPS.map(x=>x[0]);
  return ATT_STEPS.filter(x=>it.left<=x[1]).map(x=>x[0])}
function attSave(s){try{const lim=now()-4*DAY;for(const k of Object.keys(s.fired))if(s.fired[k]<lim)delete s.fired[k];s.seen=(s.seen||[]).slice(-400);localStorage.setItem(attKey(),JSON.stringify(s))}catch(e){}}
function attStore(){
  let st=null;try{st=JSON.parse(localStorage.getItem(attKey())||'null')}catch(e){}
  if(st&&st.fired)return st;
  st={fired:{},seen:attMine().map(t=>t.id)};const t0=now();for(const it of attItems(t0))for(const k of attCrossed(it))st.fired[it.key+'|'+k]=t0;
  attSave(st);return st}
function attRemind(items,t0=now()){
  const st=attStore(),fresh=[];
  for(const it of items){
    const cr=attCrossed(it);if(!cr.length)continue;
    const top=cr[cr.length-1],isNew=!st.fired[it.key+'|'+top]&&!attSettled(it);
    cr.forEach(k=>{st.fired[it.key+'|'+k]=st.fired[it.key+'|'+k]||t0});
    if(isNew)fresh.push({it,step:top})}
  attSave(st);if(!fresh.length)return;
  if(fresh.length>2){const msg=`${fresh.length} deadlines and meetings need you soon.`;toast(msg,'',{label:'See',fn:()=>go('/today')});notify('Aiki',msg);return}
  for(const {it,step} of fresh){
    const meet=it.kind==='meeting',late=step==='late';
    const when=meet?`starts in ${attSpan(it.left)}`:late?'is overdue':`is due in ${attSpan(it.left)}`;
    const msg=`“${it.title.replace(/^(Review|Agree to): /,'')}” ${when}.${meet?'':' '+(it.pen||'')}`.trim();
    toast(msg,late?'err':'',{label:'Open',fn:()=>it.act==='openTodo'?showTodo(it.id):go(it.go||'/today')});notify(late?'Deadline missed':meet?'Meeting soon':'Deadline coming up',msg)}}

/* new work given to you: say so as soon as it arrives */
function attAfterSync(){
  if(!attOn())return;
  const st=attStore(),seen=new Set(st.seen||[]),fresh=attMine().filter(t=>!seen.has(t.id));
  if(!fresh.length)return;
  fresh.forEach(t=>st.seen.push(t.id));attSave(st);
  const label=t=>{const b=t.everyone?null:assignerOf(t),d=t.due?dueInfo(t.due):null;return t.everyone?`New for everyone: “${t.title}”`:`${b?b.name:'Someone'} gave you “${t.title}”`+(d?` · due ${d.lbl.toLowerCase()}`:'')};
  const msg=fresh.length===1?label(fresh[0]):`${fresh.length} new to-dos were given to you.`;
  toast(msg,'',{label:'Open',fn:()=>fresh.length===1?showTodo(fresh[0].id):go('/today')});notify('New work for you',msg)}

/* ---------- the clock ---------- */
function attTick(){
  if(!attOn())return;const items=attItems();
  attRemind(items);attPaintCard(items);attPaintStrip(items);attTickNumbers()}
if(!ATT.timer){ATT.timer=setInterval(attTick,20000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)attTick()})}
