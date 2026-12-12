/* ================= Aiki: team chat (signed-in teams) =================
   Channels (everyone in the workspace), private groups, and one-to-one messages. This is not the helper chat ("Chat"):
   it is people talking to people. The server keeps everything; the page asks for what changed whenever the workspace's
   normal sync says something in chat moved (ws.talk.stamp), so there is no second connection to keep alive. */
Object.assign(IC,{
  chats:'<path d="M4 5h11a1 1 0 011 1v7a1 1 0 01-1 1H9l-4 3v-3H4a1 1 0 01-1-1V6a1 1 0 011-1z"/><path d="M19 9h1a1 1 0 011 1v7l-3-2h-5"/>',
  hash:'<path d="M5 9h14M5 15h14M10 4L8 20M16 4l-2 16"/>',
  phone:'<path d="M6 4h3l2 5-2.5 1.5a11 11 0 005 5L15 13l5 2v3a2 2 0 01-2 2A14 14 0 014 6a2 2 0 012-2z"/>',
  video:'<rect x="3" y="6" width="12" height="12" rx="2"/><path d="M15 10l6-3v10l-6-3"/>',
  videooff:'<path d="M9 6h4a2 2 0 012 2v3l6-4v10l-4-2.7M3 8v8a2 2 0 002 2h8M3 3l18 18"/>',
  micoff:'<path d="M9 5a3 3 0 016 0v5M9 9v2a3 3 0 004.5 2.6M5 11a7 7 0 0011.6 5.2M19 11a7 7 0 01-.4 2.3M12 18v3M3 3l18 18"/>',
  record:'<circle cx="12" cy="12" r="6" fill="currentColor" stroke="none"/>',
  lockc:'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>'});

const TK={rooms:[],loaded:false,loadErr:'',posts:{},drafts:{},editing:null,editText:'',opening:null,lastUnread:0,toastAt:0};
function tkReset(){TK.rooms=[];TK.loaded=false;TK.loadErr='';TK.posts={};TK.drafts={};TK.editing=null;TK.opening=null;TK.lastUnread=0}
const tkMe=()=>(SRV.user&&SRV.user.id)||'';
const tkCanWrite=()=>SRV.on&&W()&&W().role!=='guest';
const tkUnread=()=>((W()||{}).talk||{}).unread||0;
const tkRoom=id=>TK.rooms.find(r=>r.id===id)||null;
const tkOthers=r=>(r.people||[]).filter(p=>p.uid!==tkMe());
function tkTitle(r){
  if(r.kind==='channel')return r.name;
  const o=tkOthers(r).map(p=>p.name);
  if(r.kind==='dm')return o[0]||'Someone';
  return r.name||(o.slice(0,3).join(', ')+(o.length>3?' and '+(o.length-3)+' more':''))||'Group';
}
const tkClock=ms=>new Date(ms).toLocaleTimeString('en-GB',{hour:'numeric',minute:'2-digit',hour12:true}).toUpperCase();
const tkDay=ms=>{const k=dkey(ms);return k===dkey()?'Today':k===dkey(now()-DAY)?'Yesterday':new Date(ms).toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'})};
const tkLink=s=>esc(s).replace(/(https?:\/\/[^\s<]+[^\s<.,;:!?)\]'"])/g,u=>`<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);

/* ---------- talking to the server ---------- */
function tkSetMeta(m){if(m&&m.stamp!==undefined){const ws=W();if(ws)ws.talk={unread:m.unread||0,stamp:m.stamp||0};TK.lastUnread=m.unread||0;refreshChrome()}}
async function tkLoadRooms(){
  try{const r=await GET(WU('/talk'));TK.rooms=r.rooms;TK.loaded=true;TK.loadErr='';tkSetMeta(r)}
  catch(e){TK.loadErr=(e&&e.message)||'Could not load chat.';TK.loaded=true}}
function tkMerge(rid,incoming){
  const p=TK.posts[rid]||(TK.posts[rid]={list:[],more:false,now:0,loaded:true});
  for(const x of incoming){
    let i=p.list.findIndex(y=>y.id===x.id);
    if(i<0&&x.cid)i=p.list.findIndex(y=>y.pending&&y.cid===x.cid||y.failed&&y.cid===x.cid);
    if(i>=0)p.list[i]=x;else p.list.push(x)}
  const sent=p.list.filter(x=>!x.pending&&!x.failed).sort((a,b)=>a.id-b.id),unsent=p.list.filter(x=>x.pending||x.failed);
  p.list=sent.concat(unsent)}
async function tkOpen(rid){
  if(TK.posts[rid]&&TK.posts[rid].loaded){tkFetchNew(rid).then(()=>{if(route.name==='talk'&&route.params[0]===rid){tkPaintThread(false);tkMarkRead(rid)}});return}
  try{const r=await GET(WU('/talk/rooms/'+encodeURIComponent(rid)+'/posts?limit=50'));TK.posts[rid]={list:[],more:r.more,now:r.now,loaded:true};tkMerge(rid,r.posts)}
  catch(e){if(e&&e.status===404){toast('That conversation is not available to you.','err');TK.rooms=TK.rooms.filter(x=>x.id!==rid);if(route.name==='talk')go('/talk');return}errToast(e);return}
  if(route.name==='talk'&&route.params[0]===rid){tkPaintThread(true);tkMarkRead(rid)}}
async function tkFetchNew(rid){
  const p=TK.posts[rid];if(!p)return;
  try{const r=await GET(WU('/talk/rooms/'+encodeURIComponent(rid)+'/posts?since='+Math.max(0,p.now-5000)));p.now=r.now;if(r.posts.length)tkMerge(rid,r.posts)}catch(e){}}
async function tkMarkRead(rid){
  const r=tkRoom(rid);if(!r||document.hidden)return;
  const had=r.unread;if(!had)return;
  r.unread=0;tkPaintList();
  try{tkSetMeta(await POST(WU('/talk/rooms/'+encodeURIComponent(rid)+'/read'),{}))}catch(e){r.unread=had}}
let tkT=null;
/* called by the sync when the workspace says chat moved */
function talkMetaChanged(old,cur){
  if(!SRV.on||!cur)return;
  clearTimeout(tkT);tkT=setTimeout(tkSync,150);
  if(route.name!=='talk'&&(cur.unread||0)>((old&&old.unread)||0)&&now()-TK.toastAt>20000){TK.toastAt=now();toast('New message in team chat','',{label:'Open',fn:()=>go('/talk')})}}
async function tkSync(){
  if(!SRV.ready||route.name!=='talk')return;
  const rid=route.params[0];
  await tkLoadRooms();if(route.name!=='talk')return;
  if(rid&&TK.posts[rid]){await tkFetchNew(rid)}
  tkPaintList();if(rid){tkPaintHead();tkPaintThread(false);if(!document.hidden)tkMarkRead(rid)}}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&route&&route.name==='talk'&&route.params[0]&&SRV.on&&db&&db.cur)tkMarkRead(route.params[0])});

/* ---------- painting ---------- */
function tkRowHtml(r){
  const t=tkTitle(r),active=route.params[0]===r.id,l=r.last,prev=l?((l.kind==='call'?'Call · ':l.by===tkMe()?'You: ':(r.kind==='dm'?'':(l.name?l.name.split(' ')[0]+': ':'')))+l.body):(r.kind==='channel'?(r.topic||'No messages yet'):'No messages yet');
  const lead=r.kind==='channel'?`<span class="tk-ico">${ic(r.archived?'lockc':'hash','ak-ic--sm')}</span>`:r.kind==='group'?`<span class="tk-ico">${ic('users','ak-ic--sm')}</span>`:avatarHtml({type:'person',name:t},'ak-avatar--sm');
  return `<a class="tk-row${active?' on':''}${r.unread?' unread':''}" href="#/talk/${esc(r.id)}"${active?' aria-current="page"':''} data-room="${esc(r.id)}">${lead}<span class="grow"><span class="t clip">${esc(t)}</span><span class="s clip">${esc(prev)}</span></span>${r.last?`<span class="tm">${esc(dkey(r.last.at)===dkey()?tkClock(r.last.at):tkDay(r.last.at))}</span>`:''}${r.unread?`<span class="ak-chip ak-chip--count" aria-label="${r.unread} unread">${r.unread>99?'99+':r.unread}</span>`:''}</a>`}
function tkPaintList(){
  const box=$('#tk-list');if(!box)return;
  const ch=TK.rooms.filter(r=>r.kind==='channel'&&!r.archived).sort((a,b)=>a.name.localeCompare(b.name));
  const old=TK.rooms.filter(r=>r.kind==='channel'&&r.archived);
  const pm=TK.rooms.filter(r=>r.kind!=='channel').sort((a,b)=>(b.lastAt||0)-(a.lastAt||0));
  box.innerHTML=`<div class="ak-overline tk-h">Channels</div>${ch.map(tkRowHtml).join('')||'<div class="ak-help" style="padding:4px 12px">No channels yet.</div>'}
   <div class="ak-overline tk-h">Groups and messages</div>${pm.map(tkRowHtml).join('')||`<div class="ak-help" style="padding:4px 12px">Start a group, or message one person.</div>`}${tkCanWrite()?`<div style="padding:4px 12px"><button type="button" class="linkbtn" data-act="tkGroups">Find or start a group</button></div>`:''}
   ${old.length?`<div class="ak-overline tk-h">Archived</div>${old.map(tkRowHtml).join('')}`:''}`}
function tkPaintHead(){
  const box=$('#tk-head');if(!box)return;const r=tkRoom(route.params[0]);if(!r)return;
  const sub=r.kind==='channel'?(r.archived?'Archived: nobody can post':r.topic||'Everyone in this workspace'):r.kind==='group'?(r.open?'Open group · ':'')+plural((r.people||[]).length,'person','people'):'Only you two can see this';
  box.innerHTML=`<a class="iconbtn tk-back" href="#/talk" aria-label="Back to all conversations">${ic('back')}</a><div class="grow"><h2 class="tk-title clip">${r.kind==='channel'?'# ':''}${esc(tkTitle(r))}</h2><div class="tk-sub clip">${esc(sub)}</div></div>${typeof tkCallButtons==='function'?tkCallButtons(r):''}<button type="button" class="iconbtn" data-act="tkInfo" aria-label="About this conversation">${ic('info')}</button>`}
function tkCanDelete(p,r){return !p.deleted&&p.kind==='text'&&(p.by===tkMe()||(r.kind==='channel'&&isAdmin()))}
function tkPostHtml(p,prev,r){
  let out='';
  if(!prev||tkDay(prev.at)!==tkDay(p.at))out+=`<div class="tk-day"><span>${esc(tkDay(p.at))}</span></div>`;
  if(p.kind==='system')return out+`<div class="tk-sys">${esc(p.body)}</div>`;
  if(p.kind==='call')return out+(typeof tkCallLine==='function'?tkCallLine(p):`<div class="tk-sys">${esc(p.body)}</div>`);
  const mine=p.by===tkMe(),cont=prev&&prev.kind==='text'&&prev.by===p.by&&p.at-prev.at<300000&&tkDay(prev.at)===tkDay(p.at);
  const who=!mine&&!cont&&r.kind!=='dm'?`<div class="tk-who">${esc(p.name||'Someone')}</div>`:'';
  let body;
  if(p.deleted)body=`<span class="tk-gone">This message was deleted</span>`;
  else if(TK.editing===p.id)body=`<textarea id="tke" class="ak-textarea tk-edit" rows="2" maxlength="4000" aria-label="Edit your message" data-key="tke" data-in="tke">${esc(TK.editText)}</textarea><div class="wrap-row"><button type="button" class="ak-btn ak-btn--sm" data-act="tkEditSave" data-id="${p.id}">Save</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="tkEditCancel">Cancel</button></div>`;
  else body=`<span class="tk-text">${tkLink(p.body)}</span>`;
  const state=p.failed?`<span class="tk-fail">Not sent. <button type="button" class="linkbtn" data-act="tkRetry" data-id="${esc(p.id)}">Try again</button> · <button type="button" class="linkbtn" data-act="tkDiscard" data-id="${esc(p.id)}">Discard</button></span>`:p.pending?`<span class="tk-pend">Sending…</span>`:`<span class="tk-tm">${esc(tkClock(p.at))}${p.edited?' · edited':''}</span>`;
  const menu=!p.pending&&!p.failed&&tkCanDelete(p,r)&&TK.editing!==p.id?`<button type="button" class="iconbtn tk-more" data-act="tkPostMenu" data-id="${p.id}" aria-label="Message options">${ic('more','ak-ic--sm')}</button>`:'';
  return out+`<div class="tk-msg${mine?' mine':''}${cont?' cont':''}" id="tkp_${esc(p.id)}">${menu}<div class="tk-bub">${who}${body}<div class="tk-meta">${state}</div></div></div>`}
function tkPaintThread(force){
  const rid=route.params[0],r=tkRoom(rid),p=TK.posts[rid],box=$('#tk-msgs'),inner=$('#tk-msgs-in');if(!r||!box||!inner)return;
  if(!p){inner.innerHTML='<div class="ak-help" style="text-align:center;padding:24px">Loading messages…</div>';return}
  const near=box.scrollHeight-box.scrollTop-box.clientHeight<100,editingBefore=document.activeElement&&document.activeElement.id==='tke';
  const older=p.more?`<div style="text-align:center"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="tkOlder">Show earlier messages</button></div>`:'';
  inner.innerHTML=older+p.list.map((x,i)=>tkPostHtml(x,p.list[i-1],r)).join('')||'<div class="ak-help" style="text-align:center;padding:24px">No messages yet. Say hello.</div>';
  if(force||near)box.scrollTop=box.scrollHeight;
  if(editingBefore||TK.editing){const t=$('#tke');if(t&&!editingBefore){t.focus()}}
}
function tkPaintComposer(){
  const box=$('#tk-comp');if(!box)return;const r=tkRoom(route.params[0]);if(!r)return;
  if(!tkCanWrite()){box.innerHTML='<div class="ak-help" style="padding:12px;text-align:center">Guests can read channels but not write in them.</div>';return}
  if(r.archived){box.innerHTML='<div class="ak-help" style="padding:12px;text-align:center">This channel is archived, so nobody can post in it.</div>';return}
  const keep=$('#tkc'),val=keep?keep.value:(TK.drafts[r.id]||'');
  box.innerHTML=`<div class="tk-compin"><textarea id="tkc" class="ak-textarea" rows="1" maxlength="4000" placeholder="Message ${esc(r.kind==='channel'?'#'+r.name:tkTitle(r))}" aria-label="Write a message" data-in="tkc" data-key="tkc"></textarea><button type="button" class="ak-btn tk-send" id="tksend" data-act="tkSend" aria-label="Send message" disabled>${ic('send')}</button></div>`;
  const ta=$('#tkc');ta.value=val;autosize(ta);$('#tksend').disabled=!ta.value.trim()}
IN.tkc=el=>{const rid=route.params[0];TK.drafts[rid]=el.value;autosize(el);const b=$('#tksend');if(b)b.disabled=!el.value.trim()};
IN.tke=el=>{TK.editText=el.value};
KEY_H.tkc=(el,e)=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse()){e.preventDefault();A.tkSend()}};
KEY_H.tke=(el,e)=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse()){e.preventDefault();const p=TK.editing;if(p)A.tkEditSave({dataset:{id:p}})}else if(e.key==='Escape'){e.stopPropagation();A.tkEditCancel()}};

/* ---------- the screen ---------- */
V.talk={fixed:true,title:()=>'Team chat',render(el,r){
  if(!SRV.on){el.innerHTML=`<div class="page">${pageHead('Team chat','Talk with the people in your workspace')}${empty('chats','Team chat needs an account','Sign in to a workspace to message your team.')}</div>`;return}
  const rid=r.params[0]||'';
  if(!TK.loaded){
    el.innerHTML=`<div class="talk"><aside class="tk-side"><div class="tk-top"><h1 class="tk-h1">Team chat</h1></div><div class="ak-help" style="padding:16px">Loading…</div></aside><section class="tk-main"></section></div>`;
    tkLoadRooms().then(()=>{if(route.name==='talk')renderCurrent()});return}
  if(TK.loadErr&&!TK.rooms.length){el.innerHTML=`<div class="page">${pageHead('Team chat','')}<div class="ak-banner ak-banner--error">${ic('alert','ak-ic--sm')}<span>${esc(TK.loadErr)}</span><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="tkRetryLoad">Try again</button></div></div>`;return}
  if(rid&&!tkRoom(rid)){
    if(!TK.triedOnce||TK.triedOnce!==rid){TK.triedOnce=rid;tkLoadRooms().then(()=>{if(route.name==='talk')renderCurrent()});return}
    TK.triedOnce=null;toast('That conversation is not available to you.','err');go('/talk');return}
  TK.triedOnce=null;
  if(el.dataset.tkroom===rid&&el.querySelector('.talk')){tkPaintList();tkPaintHead();tkPaintThread(false);return}
  el.dataset.tkroom=rid;
  const add=tkCanWrite()?`<button type="button" class="ak-btn ak-btn--sm" data-act="tkNew">${ic('plus','ak-ic--sm')} New message</button>`:'';
  const chan=isAdmin()?`<button type="button" class="iconbtn" data-act="tkNewChannel" aria-label="New channel" title="New channel">${ic('hash')}</button>`:'';
  const grp=tkCanWrite()?`<button type="button" class="iconbtn" data-act="tkGroups" aria-label="Find or start a group" title="Find or start a group">${ic('users')}</button>`:'';
  el.innerHTML=`<div class="talk${rid?' open':''}"><aside class="tk-side" aria-label="Conversations"><div class="tk-top"><h1 class="tk-h1">Team chat</h1><div class="actions">${chan}${grp}${add}</div></div><nav class="tk-list" id="tk-list" aria-label="Channels, groups and messages"></nav></aside>
   <section class="tk-main" aria-label="Conversation">${rid?`<header class="tk-head" id="tk-head"></header><div class="tk-msgs" id="tk-msgs" tabindex="0" aria-label="Messages" role="log" aria-live="polite"><div class="tk-msgs-in" id="tk-msgs-in"></div></div><div class="tk-comp" id="tk-comp"></div>`
    :`<div class="tk-none">${empty('chats','Pick a conversation','Open a channel, join a group, or start a message with one person or a group.',add)}</div>`}</section></div>`;
  tkPaintList();
  if(rid){tkPaintHead();tkPaintComposer();tkPaintThread(true);tkOpen(rid);
    if(!coarse()&&!stack.length){const ta=$('#tkc');ta&&ta.focus({preventScroll:true})}}
  if(rid&&TK.posts[rid]){const box=$('#tk-msgs');box&&(box.scrollTop=box.scrollHeight)}}};
A.tkRetryLoad=()=>{TK.loaded=false;renderCurrent()};

/* ---------- sending, editing, deleting ---------- */
function tkBump(rid,p){const r=tkRoom(rid);if(r){r.last={name:p.name,by:p.by,body:p.body.slice(0,140),kind:'text',at:p.at};r.lastAt=p.at;tkPaintList()}}
async function tkDeliver(rid,p){
  try{const j=await POST(WU('/talk/rooms/'+encodeURIComponent(rid)+'/posts'),{body:p.body,cid:p.cid});tkMerge(rid,[j.post]);tkBump(rid,j.post)}
  catch(e){p.pending=false;p.failed=(e&&e.message)||'Could not send.';if(e&&e.code==='archived'){tkLoadRooms().then(()=>{tkPaintComposer()})}}
  if(route.name==='talk'&&route.params[0]===rid){tkPaintThread(true)}}
A.tkSend=()=>{
  const rid=route.params[0],ta=$('#tkc');if(!ta||!rid)return;const text=ta.value.trim();if(!text)return;
  const cid='x'+uid('c').replace(/[^A-Za-z0-9]/g,'').slice(0,20);
  const p={id:'p_'+cid,cid,by:tkMe(),name:db.user.name||'You',kind:'text',body:text,at:now(),pending:true};
  const slot=TK.posts[rid]||(TK.posts[rid]={list:[],more:false,now:now()-5000,loaded:true});slot.list.push(p);
  ta.value='';TK.drafts[rid]='';autosize(ta);$('#tksend').disabled=true;tkPaintThread(true);tkDeliver(rid,p)};
A.tkRetry=el=>{const rid=route.params[0],p=((TK.posts[rid]||{}).list||[]).find(x=>x.id===el.dataset.id);if(!p)return;p.failed=null;p.pending=true;tkPaintThread(false);tkDeliver(rid,p)};
A.tkDiscard=el=>{const rid=route.params[0],s=TK.posts[rid];if(!s)return;s.list=s.list.filter(x=>x.id!==el.dataset.id);tkPaintThread(false)};
A.tkOlder=async()=>{
  const rid=route.params[0],s=TK.posts[rid];if(!s||!s.list.length)return;const first=s.list.find(x=>!x.pending&&!x.failed);if(!first)return;
  try{const r=await GET(WU('/talk/rooms/'+encodeURIComponent(rid)+'/posts?limit=50&before='+first.id));s.more=r.more;const box=$('#tk-msgs'),h=box?box.scrollHeight:0;tkMerge(rid,r.posts);tkPaintThread(false);if(box)box.scrollTop=box.scrollHeight-h}
  catch(e){errToast(e)}};
const tkFindPost=id=>{const s=TK.posts[route.params[0]];return s?s.list.find(x=>String(x.id)===String(id)):null};
A.tkPostMenu=el=>{
  const p=tkFindPost(el.dataset.id),r=tkRoom(route.params[0]);if(!p||!r)return;const items=[];
  if(p.by===tkMe()&&p.kind==='text')items.push({label:'Edit',icon:'edit',fn:()=>{TK.editing=p.id;TK.editText=p.body;tkPaintThread(false);const t=$('#tke');t&&(t.focus(),t.setSelectionRange(t.value.length,t.value.length))}});
  items.push({label:'Copy text',icon:'copy',fn:async()=>{try{await navigator.clipboard.writeText(p.body);toast('Copied')}catch(e){toast('Could not copy. Select the text and copy it.','err')}}});
  if(tkCanDelete(p,r))items.push({sep:true},{label:p.by===tkMe()?'Delete':'Delete (admin)',icon:'trash',danger:true,fn:()=>confirmDlg({title:'Delete this message?',text:'It is replaced by a note that it was deleted. This cannot be undone.',label:'Delete',danger:true,fn:async()=>{try{const j=await DEL(WU('/talk/posts/'+encodeURIComponent(p.id)));tkMerge(r.id,[j.post]);tkPaintThread(false)}catch(e){errToast(e);return false}}})});
  popMenu(el,items,{align:'right'})};
A.tkEditCancel=()=>{TK.editing=null;tkPaintThread(false);const t=$('#tkc');t&&t.focus()};
A.tkEditSave=async el=>{
  const rid=route.params[0],id=Number(el.dataset.id),text=(TK.editText||'').trim();if(!id)return;
  if(!text){toast('A message cannot be empty. Delete it instead.','err');return}
  const p=tkFindPost(id);if(p&&p.body===text){A.tkEditCancel();return}
  try{const j=await PATCH(WU('/talk/posts/'+id),{body:text});TK.editing=null;tkMerge(rid,[j.post]);tkPaintThread(false)}catch(e){errToast(e)}};

/* ---------- new conversation, new channel, about this conversation ---------- */
A.tkNew=()=>{
  if(!tkCanWrite())return;const people=W().members.filter(m=>m.uid&&m.status!=='invited'&&m.status!=='suspended'&&m.uid!==tkMe()&&m.role!=='Guest');
  if(!people.length){dialog({title:'New message',body:`<p style="margin:0">There is nobody else in this workspace yet. Invite someone in Settings, Members, then message them here.</p>`,actions:[{label:'Close',kind:'ghost'},{label:'Invite people',fn:()=>{go('/settings/members');}}]});return}
  const rows=people.map(m=>`<label class="tk-pick" for="tkp_${esc(m.uid)}"><input type="checkbox" id="tkp_${esc(m.uid)}" name="who" value="${esc(m.uid)}" style="width:22px;height:22px;flex:none">${avatarHtml({type:'person',name:m.name},'ak-avatar--sm')}<span class="grow clip"><span class="t">${esc(m.name)}</span><span class="s clip">${esc(m.role)}${m.email?' · '+esc(m.email):''}</span></span></label>`).join('');
  const ctl=dialog({title:'New message',sub:'Pick one person to message them, or several to start a group.',body:`<div class="ak-stack" style="gap:var(--space-1);max-height:min(50vh,360px);overflow:auto" role="group" aria-label="People">${rows}</div><div class="ak-field" id="tkgname" hidden><label for="tkgn">Group name (optional)</label><input id="tkgn" name="gname" class="ak-input" maxlength="80" placeholder="Store team"></div>`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Start',id:'tkstart',fn:async d=>{
      const ids=[...d.el.querySelectorAll('[name=who]:checked')].map(x=>x.value);if(!ids.length){toast('Pick at least one person.','err');return false}
      try{const j=await POST(WU('/talk/rooms'),ids.length===1?{kind:'dm',members:ids}:{kind:'group',name:d.val('gname').trim(),members:ids});
        await tkLoadRooms();go('/talk/'+j.room.id)}catch(e){errToast(e);return false}}}]});
  const upd=()=>{const n=ctl.$$('[name=who]:checked').length;ctl.$('#tkgname').hidden=n<2;ctl.$('#tkstart').textContent=n>1?'Start group':'Start'};
  ctl.el.addEventListener('change',upd);upd()};
const tkPickRows=(people,pre)=>people.map(m=>`<label class="tk-pick" for="${pre}_${esc(m.uid)}"><input type="checkbox" id="${pre}_${esc(m.uid)}" name="who" value="${esc(m.uid)}" style="width:22px;height:22px;flex:none">${avatarHtml({type:'person',name:m.name},'ak-avatar--sm')}<span class="grow clip"><span class="t">${esc(m.name)}</span><span class="s clip">${esc(m.role)}</span></span></label>`).join('');
/* groups: any member can start one, and an open group can be found and joined by anyone in the workspace */
A.tkGroups=async()=>{
  if(!tkCanWrite())return;
  let list;try{list=(await GET(WU('/talk/rooms/browse'))).groups||[]}catch(e){errToast(e);return}
  const rows=list.map(g=>`<div class="lrow"><span class="tk-ico">${ic('users','ak-ic--sm')}</span><div class="grow"><div class="t clip">${esc(g.name)}</div><div class="s clip">${esc(plural(g.people,'person','people'))}${g.topic?' · '+esc(g.topic):''}${g.by?' · started by '+esc(g.by):''}</div></div><button type="button" class="ak-btn ak-btn--sm" data-act="tkJoin" data-id="${esc(g.id)}">Join</button></div>`).join('');
  dialog({title:'Groups',sub:'Open groups that anyone in this workspace can join.',body:list.length?`<div class="ak-card flush" style="max-height:min(50vh,360px);overflow:auto">${rows}</div>`:`<p class="ak-help" style="margin:0">There are no open groups to join yet. Start one, and people can find it here.</p>`,
    actions:[{label:'Close',kind:'ghost'},{label:'New group',fn:()=>{setTimeout(()=>A.tkNewGroup(),0)}}]})};
A.tkJoin=async el=>{
  el.disabled=true;
  try{const j=await POST(WU('/talk/rooms/'+encodeURIComponent(el.dataset.id)+'/join'));stack.forEach(s=>s.close());await tkLoadRooms();go('/talk/'+j.room.id)}
  catch(e){el.disabled=false;errToast(e)}};
A.tkNewGroup=()=>{
  if(!tkCanWrite())return;const people=W().members.filter(m=>m.uid&&m.status!=='invited'&&m.status!=='suspended'&&m.uid!==tkMe()&&m.role!=='Guest');
  dialog({title:'New group',sub:'A group is a conversation for some of the people in this workspace.',
    body:`<div class="ak-field"><label for="tkgn2">Name</label><input id="tkgn2" name="n" class="ak-input" maxlength="80" placeholder="Rota swaps" data-autofocus></div><div class="ak-field"><label for="tkgt2">What is it for? (optional)</label><input id="tkgt2" name="t" class="ak-input" maxlength="200" placeholder="Trade shifts here"></div>
      <label class="tk-pick" for="tkgo"><input type="checkbox" id="tkgo" name="open" checked style="width:22px;height:22px;flex:none"><span class="grow"><span class="t">Anyone in this workspace can find and join it</span><span class="s">Turn this off for a private group: only the people you add can see it.</span></span></label>
      ${people.length?`<div class="ak-overline">Add people (optional for an open group)</div><div class="ak-stack" style="gap:var(--space-1);max-height:min(36vh,260px);overflow:auto" role="group" aria-label="People">${tkPickRows(people,'tkgp')}</div>`:''}`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Create group',fn:async d=>{
      const open=!!d.val('open'),n=d.val('n').trim(),ids=[...d.el.querySelectorAll('[name=who]:checked')].map(x=>x.value);
      if(open&&!n){toast('Give the group a name so people can find it.','err');return false}
      if(!open&&!ids.length){toast('Pick at least one person, or leave the group open to the workspace.','err');return false}
      try{const j=await POST(WU('/talk/rooms'),{kind:'group',name:n,topic:d.val('t').trim(),open,members:ids});await tkLoadRooms();go('/talk/'+j.room.id)}catch(e){errToast(e);return false}}}]})};
A.tkOpenToggle=async()=>{
  const r=tkRoom(route.params[0]);if(!r)return;
  try{await PATCH(WU('/talk/rooms/'+encodeURIComponent(r.id)),{open:!r.open});await tkLoadRooms();tkPaintList();tkPaintHead();await tkFetchNew(r.id);tkPaintThread(false);toast(r.open?'Now anyone in the workspace can find and join this group':'This group is now private')}catch(e){errToast(e)}};
A.tkNewChannel=()=>{
  if(!isAdmin())return;
  dialog({title:'New channel',sub:'Everyone in the workspace can read and write in a channel.',body:`<div class="ak-field"><label for="tkcn">Name</label><input id="tkcn" name="n" class="ak-input" maxlength="80" placeholder="sales" data-autofocus></div><div class="ak-field"><label for="tkct">What is it for? (optional)</label><input id="tkct" name="t" class="ak-input" maxlength="200" placeholder="Targets, leads and wins"></div>`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Create channel',fn:async d=>{const n=d.val('n').trim();if(!n){toast('Give the channel a name.','err');return false}
      try{const j=await POST(WU('/talk/rooms'),{kind:'channel',name:n,topic:d.val('t').trim()});await tkLoadRooms();go('/talk/'+j.room.id)}catch(e){errToast(e);return false}}}]})};
A.tkInfo=()=>{
  const r=tkRoom(route.params[0]);if(!r)return;
  const mine=r.by===tkMe(),canRemove=r.kind==='group'&&(isAdmin()||mine);
  let body='';
  if(r.kind==='channel')body=`<p style="margin:0">${r.topic?esc(r.topic):'Everyone in this workspace can read and write here.'}</p><p class="ak-help" style="margin:0">Channels are open to the whole workspace${r.archived?'. This one is archived: it stays readable but nobody can post.':'.'}</p>`;
  else if(r.kind==='dm')body=`<p style="margin:0">Only you and ${esc(tkTitle(r))} can see these messages. Admins cannot read them either.</p>`;
  else body=`<p class="ak-help" style="margin:0">${r.open?(r.topic?esc(r.topic)+'. ':'')+'Anyone in this workspace can find this group under Groups and join it.':'Only the people below can see this group. Admins cannot read it unless they are in it.'}</p><div class="ak-card flush">${(r.people||[]).map(p=>`<div class="lrow">${avatarHtml({type:'person',name:p.name},'ak-avatar--sm')}<div class="grow"><div class="t clip">${esc(p.name)}${p.uid===tkMe()?' (you)':''}</div></div>${canRemove&&p.uid!==tkMe()?`<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="tkRemove" data-u="${esc(p.uid)}">Remove</button>`:''}</div>`).join('')}</div>`;
  const acts=[{label:'Close',kind:'ghost'}];
  if(r.kind==='group'){acts.push({label:'Leave group',kind:'secondary',fn:async()=>{try{await DEL(WU('/talk/rooms/'+encodeURIComponent(r.id)+'/members/'+encodeURIComponent(tkMe())));TK.rooms=TK.rooms.filter(x=>x.id!==r.id);go('/talk');tkLoadRooms()}catch(e){errToast(e);return false}}},{label:'Add people',fn:()=>{setTimeout(()=>A.tkAdd(),0)}})}
  if(r.kind==='group'&&(isAdmin()||mine))acts.push({label:r.open?'Make private':'Open to the workspace',kind:'secondary',fn:()=>{setTimeout(()=>A.tkOpenToggle(),0)}});
  if(r.kind!=='dm'&&(r.kind==='group'||isAdmin())&&!r.archived)acts.push({label:'Rename',kind:'secondary',fn:()=>{setTimeout(()=>A.tkRename(),0)}});
  if(r.kind==='channel'&&isAdmin()&&!r.archived)acts.push({label:'Archive channel',kind:'danger',fn:()=>{setTimeout(()=>confirmDlg({title:'Archive this channel?',text:'It stays readable, but nobody can post in it any more.',label:'Archive',danger:true,fn:async()=>{try{await DEL(WU('/talk/rooms/'+encodeURIComponent(r.id)));await tkLoadRooms();tkPaintList();tkPaintHead();tkPaintComposer()}catch(e){errToast(e);return false}}}),0)}});
  dialog({title:(r.kind==='channel'?'# ':'')+tkTitle(r),body,actions:acts})};
A.tkRemove=async el=>{
  const r=tkRoom(route.params[0]);if(!r)return;
  try{await DEL(WU('/talk/rooms/'+encodeURIComponent(r.id)+'/members/'+encodeURIComponent(el.dataset.u)));await tkLoadRooms();stack.forEach(s=>s.close());tkPaintList();tkPaintHead();tkPaintThread(false);toast('Removed')}catch(e){errToast(e)}};
A.tkAdd=()=>{
  const r=tkRoom(route.params[0]);if(!r)return;const inn=new Set((r.people||[]).map(p=>p.uid));
  const people=W().members.filter(m=>m.uid&&m.status!=='invited'&&m.status!=='suspended'&&!inn.has(m.uid)&&m.role!=='Guest');
  if(!people.length){toast('Everyone in the workspace is already in this group.');return}
  dialog({title:'Add people',body:`<div class="ak-stack" style="gap:var(--space-1);max-height:min(50vh,360px);overflow:auto">${people.map(m=>`<label class="tk-pick" for="tka_${esc(m.uid)}"><input type="checkbox" id="tka_${esc(m.uid)}" name="who" value="${esc(m.uid)}" style="width:22px;height:22px;flex:none">${avatarHtml({type:'person',name:m.name},'ak-avatar--sm')}<span class="grow clip"><span class="t">${esc(m.name)}</span></span></label>`).join('')}</div>`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Add',fn:async d=>{const ids=[...d.el.querySelectorAll('[name=who]:checked')].map(x=>x.value);if(!ids.length){toast('Pick at least one person.','err');return false}
      try{await POST(WU('/talk/rooms/'+encodeURIComponent(r.id)+'/members'),{members:ids});await tkLoadRooms();tkPaintList();tkPaintHead();const s=TK.posts[r.id];if(s)await tkFetchNew(r.id);tkPaintThread(false)}catch(e){errToast(e);return false}}}]})};
A.tkRename=()=>{
  const r=tkRoom(route.params[0]);if(!r)return;
  dialog({title:r.kind==='channel'?'Rename channel':'Rename group',body:`<div class="ak-field"><label for="tkrn">Name</label><input id="tkrn" name="n" class="ak-input" maxlength="80" value="${esc(r.name)}" data-autofocus></div>${r.kind==='channel'||r.open?`<div class="ak-field"><label for="tkrt">Topic</label><input id="tkrt" name="t" class="ak-input" maxlength="200" value="${esc(r.topic)}"></div>`:''}`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:async d=>{const b={name:d.val('n')};if(r.kind==='channel'||r.open)b.topic=d.val('t');
      try{await PATCH(WU('/talk/rooms/'+encodeURIComponent(r.id)),b);await tkLoadRooms();tkPaintList();tkPaintHead();await tkFetchNew(r.id);tkPaintThread(false)}catch(e){errToast(e);return false}}}]})};
