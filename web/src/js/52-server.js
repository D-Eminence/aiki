/* ================= Aiki: server-backed features =================
   Everything here runs only when the page is served by the Aiki server (SRV.on). */
let LIVE_APPS=new Set(['gdrive','gmail','gcal']);
function aiOn(){return SRV.on?!!(W().ai&&W().ai.enabled):!!(db.settings.apiKey&&db.settings.apiKey.trim())}
const TS={};
const errToast=(e,upgrade)=>toast((e&&e.message)||'Something went wrong. Try again.','err',upgrade&&e&&/^limit_/.test(e.code||'')?{label:'See plans',fn:()=>go('/settings/billing')}:undefined);

/* ---------- state ---------- */
function serverFresh(){return {v:1,user:{id:'',name:'',email:'',lang:'en',tz:guessTz(),onboarded:false,signedOut:false},settings:{apiKey:'',webSearch:false,model:'claude-sonnet-5-5',mode:'default',notif:{ring:true,push:true,email:false,whatsapp:false,quiet:false},twofa:false,plan:'free',noteDismissed:false,chatNoteDismissed:false},cur:'',ws:{}}}
/* a plain cookie that tells the server this browser has signed in, so the home page opens the app instead of the welcome page */
function markIn(on){try{document.cookie='aiki_in='+(on?'1':'')+'; Path=/; SameSite=Lax; Max-Age='+(on?2592000:0)+(location.protocol==='https:'?'; Secure':'')}catch(e){}}
function setUser(u){
  markIn(true);SRV.user=u;SRV.workspaces=u.workspaces||[];if(WB.user!==u.id){WB.user=u.id;WB.counts={};WB.at=0;WB.inv=[];WB.invKey='';WB.invAt=0;WB.verify=false}const p=u.prefs||{};
  db.user=Object.assign(db.user||{},{id:u.id,name:u.name,email:u.email,lang:u.lang||'en',tz:u.tz||guessTz(),onboarded:!!u.onboarded,signedOut:false,emailVerified:!!u.emailVerified,hasPassword:u.hasPassword!==false,google:!!u.google});
  const s=db.settings;s.notif=Object.assign({push:true,email:false,whatsapp:false,quiet:false,ring:true},p.notif||{});s.mode=p.mode||'default';s.noteDismissed=!!p.noteDismissed;s.chatNoteDismissed=!!p.chatNoteDismissed;s.twofa=false}
function wsFromSnapshot(s){
  const w={id:s.id,name:s.name,seq:s.seq||1,helpers:[],todos:[],files:[],folders:[],inbox:[],routines:[],apps:{},spaces:[],members:[],chats:[],approvals:[],activity:[],customAbilities:[],usage:{},template:s.template||null,created:s.created||now()};
  for(const c of Object.values(COLL))w[c]=s[c]||[];
  w.chats.forEach(c=>{c.msgs=c.msgs||[]});
  w.files.forEach(f=>{f.text=''});
  Object.assign(w,{members:s.members||[],apps:s.apps||{},usage:s.usage||{},ai:s.ai||{enabled:false},role:s.role,plan:s.plan,planStatus:s.planStatus,planRenews:s.planRenews,tz:s.tz,rules:s.rules,scores:s.scores,board:s.board||{tiers:[],rows:[]},ledger:s.ledger,policyAcks:s.policyAcks,pollVotes:s.pollVotes,talk:s.talk||{unread:0,stamp:0},calls:s.calls||{live:[],soon:[],upcoming:[]}});
  return ensureWs(w)}
function applyAppsConfig(){
  // Say exactly what the server really does with each Google app. The words come from the server (the same settings that decide what is asked of Google);
  // the catalog in 00-core.js holds the narrow wording as a fallback, and the offline catalog promises nothing more than that.
  const c=SRV.cfg||{},copy=c.googleCopy||{};
  LIVE_APPS=new Set(c.googleApps||['gdrive','gmail','gcal']);
  for(const a of APPS)if(copy[a.id])Object.assign(a,copy[a.id])}
function loadPlansFromConfig(){const p=SRV.cfg&&SRV.cfg.plans;if(!p)return;PLANS=Object.fromEntries(Object.entries(p).map(([id,x])=>[id,{name:x.name,price:x.price,limit:x.limit,perks:x.perks,purchasable:x.purchasable}]))}
const lastWsKey=()=>'aiki.cur.'+(SRV.user?SRV.user.id:'');
async function loadWorkspace(wid,o={}){
  SRV.checking=false;tkReset();if(typeof clWorkspaceChanged==='function')clWorkspaceChanged(wid);Sync.stop();SRV.ready=false;
  let ws,cached=Sync.restore(wid);
  if(cached){ws=cached.ws;db.ws={[wid]:ws};db.cur=wid;Sync.revive(cached);try{localStorage.removeItem(Sync.cacheKey())}catch(e){}}
  else{let snap=null;if(EARLY.snap&&EARLY.wid===wid){try{snap=await EARLY.snap}catch(e){}}EARLY.snap=null;   // asked for already while the page was starting (see earlyStart)
    if(!snap||!snap.cursor&&snap.cursor!==0)snap=await GET('/api/w/'+encodeURIComponent(wid)+'/snapshot');ws=wsFromSnapshot(snap);db.ws={[wid]:ws};db.cur=wid;Sync.adopt(ws,snap.cursor)}
  applyMeta({name:ws.name,members:ws.members,apps:ws.apps,usage:ws.usage,ai:ws.ai,role:ws.role,plan:ws.plan,planStatus:ws.planStatus,planRenews:ws.planRenews,template:ws.template,seq:ws.seq});
  try{localStorage.setItem(lastWsKey(),wid);localStorage.setItem('aiki.lastws',wid)}catch(e){}
  SRV.ready=true;ui.chatId=null;ui.helperId=null;ui.draft='';ui.attach=[];
  Sync.start();Sync.saveCopy();wbLoad(true);
  if(cached){Sync.kick()}
  return ws}
async function enterApp(user,o={}){
  setUser(user);
  let wid=null;
  try{wid=localStorage.getItem('aiki.cur.'+user.id)}catch(e){}
  const live=SRV.workspaces.filter(w=>!w.suspended);   // a workspace an admin paused cannot be opened
  if(!live.some(w=>w.id===wid))wid=live[0]&&live[0].id;
  if(!wid&&SRV.workspaces.length&&!o.invite)toast('An admin paused your access to '+(SRV.workspaces[0].name||'your workspace')+'.','err');
  if(o.invite){
    try{const r=await POST('/api/invites/'+encodeURIComponent(o.invite.token)+'/accept');wid=r.workspaceId;setUser((await GET('/api/auth/me')).user);toast('You joined '+o.invite.workspace)}
    catch(e){toast(e.message,'err')}}
  if(!wid){await finishNoWorkspace(true);return}
  try{await loadWorkspace(wid)}catch(e){
    if(e instanceof ApiError&&e.status===0){if(!(await bootFromCopy()))renderOffline();return}
    if(e instanceof ApiError&&(e.status===404||(e.status===403&&e.code==='suspended'))){await finishNoWorkspace(true);return}
    throw e}
  if(o.invited||o.invite){db.user.onboarded=true;Sync.touch()}
  ui.authKey='';ui.auth=null;ui.onb=null;
  afterAuthRoute();
  if(!location.hash||location.hash==='#'||location.hash==='#/')location.hash='#/today';
  route=parseHash();renderCurrent(true);
  handleReturnParams()}
async function finishNoWorkspace(announce){
  try{
    const r=await POST('/api/w',{name:(db.user.name?firstName():'My')+"'s workspace"});
    const me=await GET('/api/auth/me');setUser(me.user);await loadWorkspace(r.id);
    ui.auth=null;route=parseHash();renderCurrent(true);if(announce)toast('We made you a new workspace.')
  }catch(e){errToast(e)}}
/* No connection at start-up: open the copy of the workspace this device kept the last time it was online. Changes made now
   are kept as unsent edits and go to the server once the connection is back (see Sync). */
async function bootFromCopy(saved){
  const c=saved||await Sync.loadCopy();if(!c)return false;
  /* `saved` is the quick start of a returning person: the connection is not known to be down, and syncing waits for confirmSaved */
  SRV.online=!!saved;SRV.fromCopy=true;setUser(c.user);
  const wid=c.wid,j=Sync.restore(wid)||c,ws=j.ws;
  db.ws={[wid]:ws};db.cur=wid;Sync.revive(j);
  applyMeta({name:ws.name,members:ws.members,apps:ws.apps,usage:ws.usage,ai:ws.ai,role:ws.role,plan:ws.plan,planStatus:ws.planStatus,planRenews:ws.planRenews,template:ws.template,seq:ws.seq});
  SRV.ready=true;ui.chatId=null;ui.helperId=null;ui.draft='';ui.attach=[];
  if(!saved)Sync.start();
  ui.authKey='';ui.auth=null;ui.onb=null;
  route=parseHash();
  if(!location.hash||location.hash==='#'||location.hash==='#/')location.hash='#/today';
  route=parseHash();renderCurrent(true);
  return true}
/* The device copy is on screen (quickStart in 99-boot.js). Ask the server, behind it, whether this is still the same signed-in
   person; only then are changes sent and fetched. A session that has ended shows the sign-in page (sessionLost). */
let _confirming=false;
async function confirmSaved(){
  if(!SRV.checking||_confirming)return;_confirming=true;
  const uid=SRV.user&&SRV.user.id,wid=db.cur;let me=null;
  try{me=(EARLY.me&&await EARLY.me)||await GET('/api/auth/me')}
  catch(e){EARLY.me=null;_confirming=false;if(SRV.user)setTimeout(confirmSaved,8000);return}
  EARLY.me=null;_confirming=false;
  if(!SRV.checking||!SRV.user||!me||!me.user)return;
  if(me.user.id!==uid){SRV.ready=false;Sync.stop();await Sync.dropCopy();location.reload();return}   // someone else signed in on this browser
  setUser(me.user);SRV.checking=false;SRV.fromCopy=false;
  const w=SRV.workspaces.find(x=>x.id===wid);
  if(!w||w.suspended){Sync.lost();return}
  Sync.start();Sync.kick();wbLoad(true);refreshChrome();handleReturnParams()}
/* the connection is back: refresh who we are (plan, workspaces) and show the server's version of things */
function leaveCopyMode(){
  if(!SRV.fromCopy)return;
  if(SRV.checking){confirmSaved();return}
  GET('/api/auth/me').then(r=>{setUser(r.user);SRV.fromCopy=false;if(typeof refreshChrome==='function')refreshChrome();Sync.kick()}).catch(()=>{})}
function renderOffline(){
  $('#app').innerHTML=authShell(`<div><h1 class="ak-h2" tabindex="-1">You are offline</h1><p class="ak-muted" style="margin:6px 0 0">Aiki could not reach the server, and this device has no saved copy of your workspace yet. Connect to the internet and sign in once, and Aiki will open without a connection from then on.</p></div><button type="button" class="ak-btn ak-btn--lg" data-act="reload">Try again</button>`)}
async function switchServerWs(id){
  try{await Sync.flush()}catch(e){}
  try{await loadWorkspace(id);toast('Switched to '+W().name);go('/chat');renderCurrent(true)}catch(e){errToast(e)}}
async function createServerWs(name){
  try{
    try{await Sync.flush()}catch(e){}
    const r=await POST('/api/w',{name,template:'blank'});setUser((await GET('/api/auth/me')).user);await loadWorkspace(r.id);
    mut(()=>{seedWorkspace(W(),'blank',firstName())},{silent:true});toast('Workspace created');go('/chat');renderCurrent(true)
  }catch(e){errToast(e,true)}}

/* ---------- welcome screens ---------- */
function onbNotesServer(){
  const ai=W().ai&&W().ai.enabled;
  return `<div class="perm">${ic('check','ak-ic--sm')}<span><strong>Your work is saved to your account.</strong> Open Aiki on any device and it is all there.</span></div><div class="perm">${ic('check','ak-ic--sm')}<span><strong>${ai?'Helpers use Claude.':'The helper starts as a simple demo.'}</strong> ${ai?'They can add to-dos, set routines, write documents, read your files and draft emails.':'It can add to-dos, set routines, write documents and read CSV files. The workspace owner can turn on the full AI helper in Settings.'}</span></div><div class="perm">${ic('check','ak-ic--sm')}<span><strong>Nothing is sent without your OK.</strong> Emails wait for you to approve them.</span></div>`}
async function serverFinishOnboarding(){
  const o=ui.onb,name=(o.name||'').trim()||db.user.name,was=(db.user.name||'').trim().split(/\s+/)[0],body={template:o.tpl};
  // the workspace was named after the account before a display name was chosen: rename it too, unless someone already has
  const renameWs=name!==db.user.name&&W().role==='owner'&&W().name===was+"'s workspace";
  mut(d=>{d.user.name=name;d.user.lang=o.lang;d.user.onboarded=true;const me=W().members.find(m=>m.id==='me');if(me)me.name=name;
    if(renameWs){W().name=body.name=firstName()+"'s workspace";const w=SRV.workspaces.find(x=>x.id===d.cur);if(w)w.name=W().name}
    seedWorkspace(W(),o.tpl,firstName())},{silent:true});
  PATCH('/api/w/'+encodeURIComponent(db.cur),body).catch(()=>{});
  ui.onb=null;location.hash='#/today';route=parseHash();renderCurrent(true)}

/* ---------- chat: the server runs the helper ---------- */
async function serverSend(text,files){
  const ws=W();let chat=curChat(),isNew=!chat;
  const mid=uid('m'),cid=chat?chat.id:uid('c');
  const um={id:mid,role:'user',text,files:files.map(f=>({id:f.id,name:f.name})),at:now()};
  if(isNew){chat={id:cid,title:titleOf(text),helper:ui.helperId&&helperOf(ui.helperId)?ui.helperId:'aiki',at:now(),msgs:[]};ws.chats.unshift(chat);Sync.sh.chat.set(cid,{f:fieldsOf('chat',chat)})}
  else{if(chat.title.length<=12&&text.length>12&&chat.msgs.length<4)chat.title=titleOf(text);chat.at=now()}
  chat.msgs.push(um);Sync.sh.msg.set(mid,{f:fieldsOf('msg',um),parent:cid});
  const draftBack={text,files};
  ui.draft='';ui.attach=[];ui.chatId=chat.id;ui.stick=true;ui.helperId=null;
  if(isNew){location.hash='#/chat/'+chat.id}
  else{const box=$('#msgs-in');box&&box.insertAdjacentHTML('beforeend',msgHtml(um,chat));const ta=$('#cmp');if(ta){ta.value='';autosize(ta)}$('#attrow')&&($('#attrow').innerHTML='');const c=$('#msgs');c&&(c.scrollTop=c.scrollHeight)}
  const undo=()=>{
    const i=chat.msgs.findIndex(m=>m.id===mid);if(i>-1)chat.msgs.splice(i,1);Sync.sh.msg.delete(mid);
    if(isNew){const j=ws.chats.findIndex(c=>c.id===cid);if(j>-1)ws.chats.splice(j,1);Sync.sh.chat.delete(cid);if(route.name==='chat'&&route.params[0]===cid)go('/chat')}
    else{const n=document.getElementById('m_'+mid);n&&n.remove()}
    ui.draft=draftBack.text;ui.attach=draftBack.files;const ta=$('#cmp');if(ta){ta.value=ui.draft;autosize(ta)}refreshAtt&&$('#attrow')&&refreshAtt();updateSendBtn&&updateSendBtn()};
  try{
    const r=await POST(WU('/chats/'+encodeURIComponent(cid)+'/send'),{text,msgId:mid,files:files.map(f=>({id:f.id})),chat:isNew?{title:chat.title,helper:chat.helper}:undefined,mode:db.settings.mode});
    if(db.cur!==ws.id)return;
    Sync.applyUpsert({k:'msg',id:r.userMsg.id,parent:cid,data:r.userMsg.data},true);
    Sync.applyUpsert({k:'msg',id:r.assistant.id,parent:cid,data:r.assistant.data},false);
    const am=chat.msgs.find(m=>m.id===r.assistant.id);if(am&&ui.chatId===cid)patchMsg(cid,am);updateSendBtn();
    Sync.kickPull()
  }catch(e){
    undo();
    if(e.code==='no_ai'){ws.ai={...(ws.ai||{}),enabled:false};toast('The AI helper is not available, so the demo helper will answer.');return sendMessage(text,files)}
    if(e.status===0)toast('Could not send that. Check your internet connection and try again.','err');
    else errToast(e,true)}}
async function serverStop(){const c=curChat();if(!c)return;try{await POST(WU('/chats/'+encodeURIComponent(c.id)+'/stop'));toast('Stopping…')}catch(e){errToast(e)}}
async function serverSendApproval(a){
  const btn=$(`[data-ap="${a.id}"] [data-act="apSend"]`);if(btn){btn.disabled=true;btn.textContent='Sending…'}
  try{await POST(WU('/approvals/'+encodeURIComponent(a.id)+'/send'),{to:a.to,subject:a.subject,body:a.body});toast('Sent from your Gmail');await Sync.pull()}
  catch(e){
    if(btn){btn.disabled=false;btn.textContent='Send'}
    if(e.code==='needs_gmail'){connectDialog('gmail',{note:'Connect Gmail to send this email. When you come back, press Send again.'})}
    else errToast(e)}}
async function serverRunRoutine(r){
  try{await POST(WU('/routines/'+encodeURIComponent(r.id)+'/run'));toast(r.nudge?`“${r.name}” sent to your phone.`:`Running “${r.name}”. The result will show up in your Inbox.`)}
  catch(e){errToast(e,true)}}

/* ---------- files: stored on the server ---------- */
function installServerBlobs(){
  idb.get=id=>KEEP.file(id);
  idb.put=async()=>{};
  idb.del=id=>KEEP.del(KEEP.key(id))}
/* Servers on Vercel take at most 4.5 MB per request, so they ask for bigger files in pieces (config uploadChunkMb). */
const chunkBytes=()=>Math.floor(((SRV.cfg&&SRV.cfg.uploadChunkMb)||0)*1048576);
async function withRetry(fn){for(let t=1;;t++){try{return await fn()}catch(e){if(t>=4||!(e instanceof ApiError)||!(e.status===0||e.status>=500||e.status===429))throw e;await new Promise(r=>setTimeout(r,800*t))}}}
async function chunkedUpload(blob,meta){
  const s=await POST(WU('/files/uploads'),Object.assign({size:blob.size},meta));
  const tok=encodeURIComponent(s.upload);
  for(let n=0;n<s.chunks;n++){
    const piece=blob.slice(n*s.chunkSize,Math.min(blob.size,(n+1)*s.chunkSize));
    await withRetry(()=>api('PUT',WU('/files/uploads/'+tok+'/'+n),piece))}
  return await withRetry(()=>POST(WU('/files/uploads/'+tok+'/complete')))}
async function serverIngest(file,o={}){
  const maxMb=(SRV.cfg&&SRV.cfg.maxUploadMb)||25;
  if(file.size>maxMb*1048576){toast(`${file.name} is bigger than ${maxMb} MB, so I skipped it.`,'err');return null}
  const lk=o.todo||o.policy||o.doc,fd=new FormData(),id=uid('f');fd.append('file',file,file.name);fd.append('id',id);if(o.folder&&!lk)fd.append('folder',o.folder);fd.append('vis',lk?'shared':'private');if(o.todo)fd.append('todo',o.todo);if(o.policy)fd.append('policy','1');if(o.doc)fd.append('doc','1');
  try{
    const cb=chunkBytes();
    const j=cb&&file.size>cb?await chunkedUpload(file,{name:file.name,id,folder:lk?null:(o.folder||null),vis:lk?'shared':'private',todo:o.todo||null,policy:!!o.policy,doc:!!o.doc}):await api('POST',WU('/files'),fd);
    let rec=W().files.find(x=>x.id===j.file.id);
    if(!rec){rec=Object.assign({id:j.file.id},j.file.data,{text:''});W().files.unshift(rec);Sync.sh.file.set(rec.id,{f:fieldsOf('file',rec)})}
    if(!lk)mut(()=>{logActivity(`You added ${rec.name}`,'me')},{silent:true});
    return rec
  }catch(e){errToast(e,true);return null}}
const _saving={};
function serverSaveText(f,v){
  f.text=v;const prev=_saving[f.id]||Promise.resolve();
  _saving[f.id]=prev.then(async()=>{
    try{
      /* on Vercel (4.5 MB per request) text that grows past ~4 MB once JSON-encoded is sent in pieces instead */
      const cb=chunkBytes(),big=cb&&v.length>cb/8&&JSON.stringify(v).length>cb;
      const j=big?await chunkedUpload(new Blob([v],{type:'text/plain'}),{name:f.name,replace:f.id}):await api('PUT',WU('/files/'+encodeURIComponent(f.id)+'/text'),{text:v},{keepalive:v.length<50000});
      const d=j.file.data;f.size=d.size;f.edited=d.edited;const kb=new Blob([v],{type:'text/plain'});KEEP.put(KEEP.key(f.id),KEEP.ver(f),kb,kb.size);const sh=Sync.sh.file.get(f.id);if(sh)sh.f.edited=JSON.stringify(d.edited);
      const s=$('#fsave');if(s)s.textContent='Saved'
    }catch(e){const s=$('#fsave');if(s)s.textContent='Not saved. '+(e.status===0?'You are offline.':e.message);if(e.status!==0)errToast(e,true)}})}

/* ---------- apps: real Google connections ---------- */
/* "Gmail, Google Calendar and Google Drive": only the apps this server has switched on (GOOGLE_APPS) */
function liveAppNames(){const n=APPS.filter(a=>LIVE_APPS.has(a.id)).map(a=>a.id==='gmail'&&SRV.cfg.googleReading!==true?'Gmail (sending)':a.id==='gdrive'&&SRV.cfg.googleDrive!=='all'?'Google Drive (files you choose)':a.name);return n.length>1?n.slice(0,-1).join(', ')+' and '+n[n.length-1]:(n[0]||'')}
function appsBanner(){
  if(!SRV.cfg.google)return `<div class="ak-banner ak-banner--warn" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span><strong>Google is not connected to this server yet.</strong> The person who runs Aiki needs to add Google sign-in details first. The README explains how.</span></div>`;
  return `<div class="ak-banner ak-banner--info" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span><strong>${liveAppNames()?liveAppNames()+(LIVE_APPS.size>1?' connect':' connects')+' for real.':'No apps can be connected yet.'}</strong> Email is sent only after you approve it, and helpers see only what you connect and choose. The other apps are coming soon.</span></div>`}
function serverConnectDialog(a,o={}){
  if(!LIVE_APPS.has(a.id)){dialog({title:a.name,sub:'Coming soon',body:`<p style="margin:0">${esc(a.name)} is not available yet.${liveAppNames()?` ${esc(liveAppNames())} ${LIVE_APPS.size>1?'work':'works'} today.`:''}</p>`,actions:[{label:'OK',kind:'secondary'}]});return}
  if(!SRV.cfg.google){dialog({title:`Connect ${a.name}`,body:`<div class="ak-banner ak-banner--warn">${ic('info','ak-ic--sm')}<span>Google sign-in is not set up on this server yet. The person who runs Aiki needs to add Google credentials.</span></div>`,actions:[{label:'OK',kind:'secondary'}]});return}
  const admin=['owner','admin'].includes(W().role),scope=appScope(),u=SRV.cfg.googleUse||{},narrow=appState(a.id)==='narrow';
  // The same four statements as the Privacy Policy, shown before the person is sent to Google: what is asked for, what Aiki can never do, what is kept and sent where, how to undo it.
  dialog({title:`Connect ${a.name}`,sub:o.note||a.desc,body:`<div class="ak-stack" style="gap:var(--space-2)"><div class="ak-overline">What Aiki asks Google for</div>${a.perms.map(p=>`<div class="perm">${ic('check','ak-ic--sm')}<span>${esc(p)}</span></div>`).join('')}${a.never?`<div class="perm">${ic('info','ak-ic--sm')}<span>${esc(a.never)}</span></div>`:''}</div>
    ${narrow?`<div class="ak-banner ak-banner--warn">${ic('alert','ak-ic--sm')}<span>This connection was made with a broader Google permission than Aiki now asks for. Continuing ends the old permission with Google and asks you for the narrower one.</span></div>`:''}
    ${admin?`<div class="ak-field"><label for="ca_s">Who can use it</label><select id="ca_s" name="scope" class="ak-select"><option value="personal"${scope==='personal'?' selected':''}>Just me</option><option value="workspace"${scope==='workspace'?' selected':''}>Everyone in this workspace</option></select></div>`:''}
    <div class="ak-stack" style="gap:var(--space-2)"><div class="ak-overline">What happens to it</div>${[u.keep,u.send,u.limited,u.undo].filter(Boolean).map(t=>`<p class="ak-help" style="margin:0">${esc(t)}</p>`).join('')}<p class="ak-help" style="margin:0">Read the <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a> and the <a href="/terms" target="_blank" rel="noopener">Terms of Service</a>.</p></div>
    <p class="ak-help" style="margin:0">You will go to Google to sign in and agree, then come back here. Google may show a notice that Aiki has not been verified yet while it is being reviewed. That is expected.</p>`,
   actions:[{label:'Cancel',kind:'ghost'},{label:'Continue to Google',fn:async d=>{try{const r=await POST(WU('/apps/'+a.id+'/connect'),{scope:admin?d.val('scope')||'personal':'personal'});try{sessionStorage.setItem('aiki.connectWs',db.cur)}catch(e){}location.href=r.url}catch(e){errToast(e,true);return false}}}]})}
function serverManageDialog(a,c){
  const st=appState(a.id),warn=st==='warn',narrow=st==='narrow',redo=warn||narrow,uses=allAbilities().filter(x=>x.needs===a.id).map(x=>x.name);
  dialog({title:a.name,body:`<div class="ak-stack" style="gap:var(--space-2)"><div class="ak-row"><span class="ak-chip ak-chip--${redo?'review':'done'}">${warn?'Needs reconnecting':narrow?'Reconnect to use the narrower permission':'Connected'}</span><span class="ak-help">${c.scope==='workspace'?'For the whole workspace':'Just for you'} · since ${fullDate(c.at)}</span></div>${c.account?`<div style="font-size:14px">Google account: <strong>${esc(c.account)}</strong></div>`:''}${uses.length?`<div class="ak-help">Used by: ${esc(uses.join(', '))}</div>`:''}</div>${warn?`<div class="ak-banner ak-banner--warn">${ic('alert','ak-ic--sm')}<span>Google stopped accepting this connection, so helpers cannot use it. Reconnect to fix it.</span></div>`:''}${narrow?`<div class="ak-banner ak-banner--warn">${ic('alert','ak-ic--sm')}<span><strong>Reconnect to use the narrower permission.</strong> This connection was made with a broader Google permission than Aiki now asks for. Aiki does not use the extra permission. Reconnecting ends it with Google and asks you for only what is listed below.</span></div>`:''}<div class="ak-stack" style="gap:var(--space-2)"><div class="ak-overline">Allowed to</div>${a.perms.map(p=>`<div class="perm">${ic('check','ak-ic--sm')}<span>${esc(p)}</span></div>`).join('')}${a.never?`<div class="perm">${ic('info','ak-ic--sm')}<span>${esc(a.never)}</span></div>`:''}</div>`,
   actions:[{label:'Disconnect',kind:'danger',fn:async()=>{try{await DEL(WU('/apps/'+a.id));await Sync.pull();toast(a.name+' disconnected');rerender()}catch(e){errToast(e);return false}}},{label:redo?'Reconnect':'Done',kind:redo?'primary':'secondary',fn:()=>{if(redo){setTimeout(()=>serverConnectDialog(a),50)}}}]})}
async function handleReturnParams(){
  if(!SRV.on||!SRV.ready)return;
  if(route.name==='reset'&&route.params[0]){location.reload();return}   // a reset link opened in a tab that is already running
  const q=route.q,sp=new URLSearchParams(location.search);
  const pending=()=>{try{return sessionStorage.getItem('aiki.connectWs')}catch(e){return null}};
  if(route.name==='apps'&&(q.get('connected')||q.get('error'))){
    const app=q.get('connected')||q.get('app'),err=q.get('error'),name=(APPBY[app]||{}).name||'The app';
    const ws=pending();try{sessionStorage.removeItem('aiki.connectWs')}catch(e){}
    history.replaceState(null,'',location.pathname+'#/apps');route=parseHash();
    if(ws&&ws!==db.cur&&SRV.workspaces.some(w=>w.id===ws)){try{await loadWorkspace(ws)}catch(e){}}else await Sync.pull().catch(()=>{});
    const MSG={state:'That sign-in link expired. Try connecting again.',access:'You do not have access to that workspace.',denied:`${name} was not connected because you did not allow access.`,scopes:`${name} needs all of its permissions ticked at Google. Connect again and keep them ticked.`,google:'Google could not finish the connection. Try again in a moment.',limit:'Your plan does not allow another app. See plans to add more.'};
    if(err)toast(MSG[err]||'The connection did not finish.','err');else toast(app==='gdrive'&&SRV.cfg.googleDrive==='picked'?'Google Drive is connected. Now choose the files helpers may read.':`${name} is connected`);
    renderCurrent(true);
    /* straight after connecting Drive for the first time, open Google's picker: that is the step that matters next */
    const dg=(W().apps||{}).gdrive;
    if(!err&&app==='gdrive'&&SRV.cfg.googleDrive==='picked'&&dg&&dg.access==='picked'&&dg.mine&&!(dg.files||[]).length)setTimeout(()=>{if(route.name==='apps')openDrivePicker()},400);
    return}
  const ref=q.get('reference')||q.get('trxref')||sp.get('reference')||sp.get('trxref');
  if(route.name==='settings'&&route.params[0]==='billing'&&ref||(ref&&sp.get('reference'))){
    history.replaceState(null,'',location.pathname+'#/settings/billing');route=parseHash();
    try{const r=await GET(WU('/billing/verify?reference='+encodeURIComponent(ref)));await Sync.pull();SRV.billing=null;toast(r.plan&&r.plan!=='free'?`You are now on the ${(PLANS[r.plan]||{}).name||r.plan} plan`:'Payment received. Your plan will update in a moment.');renderCurrent(true)}
    catch(e){errToast(e)}}}

/* ---------- people ---------- */
function inviteDialog(){
  const owner=W().role==='owner',admin=owner||W().role==='admin';
  if(!admin){dialog({title:'Invite people',body:'<p style="margin:0">Only the owner or an admin can invite people to this workspace.</p>',actions:[{label:'OK',kind:'secondary'}]});return}
  dialog({title:'Invite people',sub:SRV.cfg.email?'We email them a link to join this workspace.':'This server cannot send email, so you will get a link to share with them yourself.',body:`<div class="ak-field"><label for="iv2">Email</label><input id="iv2" name="e" class="ak-input" type="email" inputmode="email" placeholder="tunde@example.com" data-autofocus></div><div class="ak-field"><label for="iv3">Role</label><select id="iv3" name="r" class="ak-select"><option value="member">Member: can use everything except settings</option>${owner?'<option value="admin">Admin: can also manage helpers and people</option>':''}<option value="guest">Guest: can look and comment</option></select></div>`,
   actions:[{label:'Cancel',kind:'ghost'},{label:'Send invitation',fn:async d=>{const e=d.val('e').trim();if(!validEmail(e)){toast('That email needs an @ and a dot, like tunde@gmail.com.','err');return false}
     try{const r=await POST(WU('/invites'),{email:e,role:d.val('r')});await Sync.pull();
       if(r.link)setTimeout(()=>linkDialog(e,r.link),60);else toast('Invitation sent to '+e);rerender()}catch(er){errToast(er,true);return false}}}]})}
function linkDialog(email,link){dialog({title:'Share this link',sub:`Send it to ${email}. It works once and expires in 7 days.`,body:`<div class="ak-row"><input class="ak-input ak-grow" readonly value="${esc(link)}" id="lk1" data-focus="select" aria-label="Invitation link"><button type="button" class="ak-btn ak-btn--secondary" data-act="copyLink" data-for="lk1">Copy</button></div>`,actions:[{label:'Done',kind:'secondary'}]})}
A.copyLink=async el=>{const i=$('#'+el.dataset.for);try{await navigator.clipboard.writeText(i.value);toast('Link copied')}catch(e){i.select();toast('Press Ctrl+C to copy','err')}};
const myUid=()=>SRV.user&&SRV.user.id;
const planOf=()=>PLANS[W().plan]||PLANS.free;
const ROLE_BY_LABEL={Admin:'admin',Member:'member',Guest:'guest'};
CH.srvRole=async el=>{const m=W().members.find(x=>x.id===el.dataset.id);if(!m||!m.uid)return;try{await PATCH(WU('/members/'+encodeURIComponent(m.uid)),{role:ROLE_BY_LABEL[el.value]});await Sync.pull();toast('Role saved')}catch(e){errToast(e);rerender()}};
A.srvRemove=el=>{const m=W().members.find(x=>x.id===el.dataset.id);if(!m)return;const me=m.id==='me';
  confirmDlg({title:me?`Leave ${W().name}?`:`Remove ${m.name}?`,text:me?'You will lose access to this workspace and to everything you made private in it.':'They lose access to this workspace and the files they made private in it.',label:me?'Leave workspace':'Remove',danger:true,fn:async()=>{
    try{await DEL(WU('/members/'+encodeURIComponent(m.uid)));
      if(me){const u=(await GET('/api/auth/me')).user;setUser(u);const nx=u.workspaces[0];if(nx)await loadWorkspace(nx.id);else await finishNoWorkspace();toast('You left the workspace');go('/today');renderCurrent(true)}
      else{await Sync.pull();toast(m.name+' removed');rerender()}}catch(e){errToast(e);return false}}})};
A.srvRevoke=async el=>{try{await DEL(WU('/invites/'+encodeURIComponent(el.dataset.id)));await Sync.pull();toast('Invitation cancelled');rerender()}catch(e){errToast(e)}};

/* ---------- settings tabs ---------- */
const meterRow=(label,used,limit,fmt=x=>x.toLocaleString('en-NG'))=>{const un=limit==null||limit===Infinity,pct=un?0:Math.min(100,Math.round(used/Math.max(1,limit)*100));return `<div class="ak-stack" style="gap:4px"><div class="ak-row"><span class="ak-grow">${esc(label)}</span><span>${fmt(used)}${un?' · no limit':' of '+fmt(limit)}</span></div>${un?'':`<div class="meter" role="progressbar" aria-valuemin="0" aria-valuemax="${limit}" aria-valuenow="${used}" aria-label="${esc(label)}"><i style="width:${pct}%"></i></div>`}</div>`};
TS.profile=()=>`<h2>Profile</h2>${field('pf_n','Display name',`<input id="pf_n" class="ak-input" autocomplete="nickname" value="${esc(db.user.name)}" maxlength="60" data-ch="setProfile" data-f="name">`,`The name you see in Aiki, and your teammates see in chats, calls and to-dos.${db.user.google?' It can be different from your Google name, and signing in with Google will not change it.':''}`)}${field('pf_e','Email',`<div class="ak-row"><input id="pf_e" class="ak-input ak-grow" value="${esc(db.user.email)}" readonly><button type="button" class="ak-btn ak-btn--secondary" data-act="changeEmail">Change</button></div>`,db.user.emailVerified?'Confirmed.':'Not confirmed yet.')}${field('pf_l','Language',`<select id="pf_l" class="ak-select" data-ch="setProfile" data-f="lang">${LANGS.map(([v,l])=>`<option value="${v}"${db.user.lang===v?' selected':''}>${l}</option>`).join('')}</select>`,'Screens are in English for now. This sets voice typing and the language helpers reply in.')}${field('pf_t','Time zone',`<select id="pf_t" class="ak-select" data-ch="setProfile" data-f="tz">${TZS.map(([v,l])=>`<option value="${v}"${db.user.tz===v?' selected':''}>${esc(l)}</option>`).join('')}</select>`,'Routines and due dates use this time zone.')}`;
A.changeEmail=()=>db.user.hasPassword===false?toast('Set a password in Settings > Security first, then you can change your email.','err'):dialog({title:'Change your email',body:`<div class="ak-field"><label for="ce1">New email</label><input id="ce1" name="e" type="email" class="ak-input" inputmode="email" data-autofocus></div><div class="ak-field"><label for="ce2">Your password</label><input id="ce2" name="p" type="password" class="ak-input" autocomplete="current-password"></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Change email',fn:async d=>{const e=d.val('e').trim();if(!validEmail(e)){toast('That email needs an @ and a dot.','err');return false}try{const r=await PATCH('/api/auth/me',{email:e,password:d.val('p')});setUser(r.user);toast('Email changed');rerender()}catch(er){errToast(er);return false}}}]});
TS.workspace=()=>{const ws=W(),tpl=ws.template&&TEMPLATES[ws.template],can=['owner','admin'].includes(ws.role);return `<h2>Workspace</h2>${field('ws_n','Workspace name',`<input id="ws_n" class="ak-input" value="${esc(ws.name)}" maxlength="50" data-ch="srvWsName" ${can?'':'disabled'}>`,can?'':'Only the owner or an admin can rename the workspace.')}<div class="ak-card ak-stack" style="gap:6px"><div class="ak-row"><span class="ak-help ak-grow">Your role</span><strong>${esc(cap(ws.role||'member'))}</strong></div><div class="ak-row"><span class="ak-help ak-grow">Plan</span><strong>${esc(planOf().name)}</strong></div><div class="ak-row"><span class="ak-help ak-grow">Started from</span><strong>${esc(tpl?tpl.title:'Blank')}</strong></div><div class="ak-row"><span class="ak-help ak-grow">To-dos</span><strong>${ws.todos.length}</strong></div><div class="ak-row"><span class="ak-help ak-grow">Files</span><strong>${ws.files.length}</strong></div><div class="ak-row"><span class="ak-help ak-grow">Helpers, routines</span><strong>${ws.helpers.length}, ${ws.routines.length}</strong></div></div>${ws.role==='owner'?`<div class="ak-card ak-stack" style="border-color:var(--danger)"><h3 class="ak-h3">Delete this workspace</h3><p class="ak-muted" style="margin:0;font-size:14px">Permanently deletes its to-dos, files, chats, routines and helpers for everyone in it. If it has a paid plan, the plan is cancelled.</p><button type="button" class="ak-btn ak-btn--danger" style="align-self:flex-start" data-act="srvDelWs">Delete workspace</button></div>`:''}`};
CH.srvWsName=async el=>{const v=el.value.trim();if(!v){el.value=W().name;toast('The workspace needs a name.','err');return}try{await PATCH('/api/w/'+encodeURIComponent(db.cur),{name:v});W().name=v;const w=SRV.workspaces.find(x=>x.id===db.cur);if(w)w.name=v;refreshChrome();toast('Saved')}catch(e){el.value=W().name;errToast(e)}};
A.srvDelWs=()=>{const ws=W();dialog({title:`Delete ${ws.name}?`,body:`<p style="margin:0">This permanently deletes everything in this workspace for everyone in it. It cannot be undone.</p><div class="ak-field"><label for="dw1">Type DELETE to confirm</label><input id="dw1" name="c" class="ak-input" autocomplete="off" data-autofocus></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Delete workspace',kind:'danger',fn:async d=>{if(d.val('c').trim()!=='DELETE'){toast('Type DELETE in capital letters to confirm.','err');return false}
  try{Sync.stop();SRV.ready=false;await DEL('/api/w/'+encodeURIComponent(ws.id));try{localStorage.removeItem('aiki.srv.'+db.user.id+'.'+ws.id)}catch(e){}
    const u=(await GET('/api/auth/me')).user;setUser(u);if(u.workspaces[0])await loadWorkspace(u.workspaces[0].id);else await finishNoWorkspace();toast('Workspace deleted');go('/today');renderCurrent(true)}
  catch(e){SRV.ready=true;Sync.start();errToast(e);return false}}}]})};
TS.members=()=>{
  const ws=W(),admin=['owner','admin'].includes(ws.role),owner=ws.role==='owner',lim=planOf().members||null,seats=ws.members.length;
  const limit=(SRV.billing&&SRV.billing.limits&&SRV.billing.limits.members)||null;
  return `<h2>Members</h2><p class="ak-muted" style="margin:0">People in <strong>${esc(ws.name)}</strong>${limit?`. Your ${esc(planOf().name)} plan has room for ${limit} ${limit===1?'person':'people'}, including pending invitations.`:'.'} <a href="#/members">Open the Members page</a> to see streaks, leave comments${admin?', pause someone’s access':''} and more.</p><div class="ak-card flush members">${ws.members.map(m=>{const me=m.id==='me',inv=m.status==='invited',own=m.role==='Owner',canEdit=admin&&!me&&!own&&!inv&&(owner||m.role!=='Admin');
    return `<div class="lrow">${avatarHtml({type:'person',...m})}<div class="grow"><div class="t clip">${esc(m.name||'You')}${me?' (you)':''}</div><div class="s clip">${esc(m.email||'')}${inv?' · invited':m.status==='suspended'?' · paused':''}</div></div>${canEdit?`<label class="sr" for="rl_${m.id}">Role for ${esc(m.name)}</label><select id="rl_${m.id}" class="ak-select" style="width:auto" data-ch="srvRole" data-id="${m.id}">${['Admin','Member','Guest'].filter(r=>owner||r!=='Admin'||m.role==='Admin').map(r=>`<option${m.role===r?' selected':''}>${r}</option>`).join('')}</select><button type="button" class="iconbtn" data-act="srvRemove" data-id="${m.id}" aria-label="Remove ${esc(m.name)}">${ic('trash','ak-ic--sm')}</button>`:inv&&admin?`<span class="ak-chip">${esc(m.role)}</span><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="srvRevoke" data-id="${m.id}">Cancel invite</button>`:`<span class="ak-chip">${esc(m.role)}</span>${me&&!own?`<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="srvRemove" data-id="me">Leave</button>`:''}`}</div>`}).join('')}</div>${admin?`<button type="button" class="ak-btn" style="align-self:flex-start" data-act="invite">${ic('plus','ak-ic--sm')} Invite someone</button>`:`<p class="ak-help" style="margin:0">Only the owner or an admin can invite people.</p>`}`};
async function loadBilling(){try{SRV.billing=await GET(WU('/billing'));if(route.name==='settings'&&['billing','members'].includes(route.params[0]))rerender()}catch(e){}}
TS.billing=()=>{
  const ws=W(),b=SRV.billing;if(!b){loadBilling();return `<h2>Plans and usage</h2><p class="ak-muted" role="status">Loading…</p>`}
  const owner=ws.role==='owner',cur=b.plan,st=b.status,pay=SRV.cfg.paystack&&b.paystack!==false;
  const when=b.renews?new Date(b.renews).toLocaleDateString('en-GB',{day:'numeric',month:'long',year:'numeric'}):'';
  const banner=st==='past_due'?`<div class="ak-banner ak-banner--error" role="alert">${ic('alert','ak-ic--sm')}<span><strong>Your last payment did not go through.</strong> Update your card to keep the ${esc(planOf().name)} plan.${owner&&b.canManage?' <button type="button" class="linkbtn" data-act="srvManage">Update payment details</button>':''}</span></div>`:st==='cancelling'?`<div class="ak-banner ak-banner--warn">${ic('info','ak-ic--sm')}<span>Your ${esc(planOf().name)} plan is cancelled and stays active until <strong>${esc(when||'the end of the period')}</strong>. After that the workspace moves to Free. Nothing is deleted.</span></div>`:cur!=='free'&&when?`<div class="ak-banner ak-banner--info">${ic('info','ak-ic--sm')}<span>Your ${esc(planOf().name)} plan renews on <strong>${esc(when)}</strong>.</span></div>`:'';
  const own=ws.usage&&!ws.usage.platformKey;
  const L=b.limits,U=b.usage;
  const ffa=!!(b.freeForAll&&cur==='free');  /* the server runs "free for all": no limits and nothing to buy */
  const freeBanner=ffa?`<div class="ak-banner ak-banner--info">${ic('check','ak-ic--sm')}<span><strong>Aiki is free for everyone right now.</strong> There is no limit on helper actions, routines, people, apps or files.</span></div>`:'';
  return `<h2>Plans and usage</h2>${freeBanner}${!ffa&&!pay&&!SRV.cfg.paystack?`<div class="ak-banner ak-banner--warn">${ic('info','ak-ic--sm')}<span><strong>Payments are not set up on this server yet.</strong> Plans cannot be bought until the person who runs Aiki adds Paystack details.</span></div>`:''}${banner}
  <div class="ak-card ak-stack">${meterRow('Helper actions today',U.actionsToday,own?null:L.actions_per_day)}${own?`<span class="ak-help">This workspace uses its own Claude key, so Aiki does not limit helper actions.</span>`:`<span class="ak-help">Each time a helper works for you in Chat or in a routine counts once. The count resets every day.</span>`}${meterRow('People',U.seats,L.members)}${meterRow('Routines',U.routines,L.routines)}${meterRow('Storage',Math.round(U.storageBytes/1048576),L.storage_mb,x=>x>=1024?(x/1024).toFixed(1)+' GB':x+' MB')}</div>
  ${ffa?'':`<div class="plans">${Object.entries(PLANS).map(([id,p])=>{const isCur=id===cur,rank={free:0,plus:1,business:2},up=rank[id]>rank[cur],buy=owner&&pay&&up&&p.purchasable;
    return `<div class="ak-card plan${isCur?' cur':''}"><div class="ak-row"><strong class="ak-h3 ak-grow">${esc(p.name)}</strong>${isCur?'<span class="ak-chip ak-chip--done">Current</span>':''}</div><div class="price">${p.price?money(p.price)+'<span class="ak-help" style="font:400 14px var(--font-sans)"> / month</span>':'Free'}</div><ul>${p.perks.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>${isCur?'':buy?`<button type="button" class="ak-btn" data-act="srvCheckout" data-id="${id}">Upgrade to ${esc(p.name)}</button>`:up?`<span class="ak-help">${!owner?'Only the workspace owner can change the plan.':!pay?'Not available yet.':'Not available yet.'}</span>`:id==='free'?'':`<span class="ak-help">To move down, cancel your current plan. It stays until the end of the period.</span>`}</div>`}).join('')}</div>`}
  ${owner&&cur!=='free'?`<div class="ak-row" style="flex-wrap:wrap">${b.canManage?`<button type="button" class="ak-btn ak-btn--secondary" data-act="srvManage">Manage payment details</button>`:''}${st!=='cancelling'&&b.canManage?`<button type="button" class="ak-btn ak-btn--ghost" data-act="srvCancelPlan">Cancel plan</button>`:''}</div>`:''}
  <p class="ak-help">Prices are in naira per month and are charged by Paystack. Aiki never sees your card details.</p>`};
A.srvCheckout=async el=>{el.disabled=true;const t=el.textContent;el.textContent='Opening Paystack…';try{const r=await POST(WU('/billing/checkout'),{plan:el.dataset.id});if(r.url)location.href=r.url;else throw new ApiError(502,'paystack','Paystack did not return a payment page.')}catch(e){el.disabled=false;el.textContent=t;errToast(e)}};
A.srvManage=async()=>{try{const r=await POST(WU('/billing/manage'));window.open(r.url,'_blank','noopener')}catch(e){errToast(e)}};
A.srvCancelPlan=()=>confirmDlg({title:'Cancel your plan?',text:'You keep everything you paid for until the current period ends. After that the workspace moves to the Free plan. Nothing is deleted, but limits apply again.',label:'Cancel plan',danger:true,fn:async()=>{try{await POST(WU('/billing/cancel'));SRV.billing=null;await Sync.pull();toast('Plan cancelled. It stays active until the period ends.');rerender()}catch(e){errToast(e);return false}}});
TS.notifications=()=>{const n=db.settings.notif,perm=window.Notification?Notification.permission:'unsupported',em=SRV.cfg.email;return `<h2>Notifications</h2><p class="ak-muted" style="margin:0">Alerts when a message arrives, work is given to you, a meeting is about to start, a routine finishes or a helper needs your OK.</p>${sw('nf_p',n.push,'<strong>Notifications</strong><br><span class="ak-help">The main switch. Off means no notifications at all, on any of your devices.</span>','notifToggle','data-k="push"')}${pushCard()}${remindSwitches()}${sw('nf_e',n.email&&em,`<strong>Email me routine results</strong><br><span class="ak-help">${em?`Sent to ${esc(db.user.email)} when a routine finishes.`:'This server cannot send email yet.'}</span>`,'notifToggle','data-k="email"',!em)}${sw('nf_q',n.quiet,'<strong>Quiet hours</strong><br><span class="ak-help">No notifications or emails from 10 PM to 7 AM your time.</span>','notifToggle','data-k="quiet"')}${sw('nf_r',n.ring!==false,'<strong>Ring for calls</strong><br><span class="ak-help">Plays a ring when someone starts a call while Aiki is open. With Aiki closed or your device locked, a call arrives as a notification that sounds and vibrates like your other alerts. A web app cannot take over the screen the way a phone call does.</span>','notifToggle','data-k="ring"')}${sw('nf_w',false,'<strong>WhatsApp alerts</strong><br><span class="ak-help">Coming soon.</span>','noop','',true)}`};
TS.security=()=>{loadSessions();const hp=db.user.hasPassword!==false;return `<h2>Security</h2>${db.user.google?`<div class="ak-card ak-stack"><h3 class="ak-h3">Google</h3><p class="ak-muted" style="margin:0;font-size:14px">You can sign in with the Google account ${esc(db.user.email)}.${hp?'':' This account has no password.'}</p></div>`:''}<div class="ak-card ak-stack"><h3 class="ak-h3">${hp?'Change password':'Set a password'}</h3>${hp?'':'<p class="ak-muted" style="margin:0;font-size:14px">Optional. With a password you can also sign in with your email, change your email address and delete your account the usual way. If you signed in with Google a while ago, sign in again first.</p>'}<form data-submit="srvPassword" class="ak-stack" novalidate><input type="text" autocomplete="username" value="${esc(db.user.email)}" hidden readonly>${hp?pwField('sp_c','Current password','current-password'):''}${pwField('sp_n',hp?'New password':'Password','new-password',hp?'At least 8 characters. Other devices are signed out when you change it.':'At least 8 characters. Other devices are signed out when you set it.')}<button type="submit" class="ak-btn" style="align-self:flex-start">${hp?'Change password':'Set password'}</button></form></div><div class="ak-card ak-stack"><h3 class="ak-h3">Where you are signed in</h3><div id="sess" class="ak-muted" style="font-size:14px">Loading…</div></div><div class="ak-card ak-stack"><h3 class="ak-h3">Sign out</h3><p class="ak-muted" style="margin:0;font-size:14px">Signs you out on this device.</p><button type="button" class="ak-btn ak-btn--secondary" style="align-self:flex-start" data-act="signOut">${ic('logout','ak-ic--sm')} Sign out</button></div><div class="ak-card ak-stack"><h3 class="ak-h3">What leaves this account</h3><p class="ak-muted" style="margin:0;font-size:14px">Your messages, and any files or email a helper reads to do a task, are sent to Anthropic to get replies${W().ai&&W().ai.ownKey?' using this workspace\'s own Claude key':''}. Gmail, Calendar and Drive are read only when you connect them and a task needs them. Email is sent only after you approve it.</p></div>`};
async function loadSessions(){
  try{
    const r=await GET('/api/auth/sessions'),box=$('#sess');if(!box)return;
    const ua=s=>{const x=s.userAgent||'';const b=/Edg\//.test(x)?'Edge':/Chrome\//.test(x)?'Chrome':/Firefox\//.test(x)?'Firefox':/Safari\//.test(x)?'Safari':'Browser',o=/Android/.test(x)?'Android':/iPhone|iPad/.test(x)?'iOS':/Windows/.test(x)?'Windows':/Mac OS/.test(x)?'Mac':/Linux/.test(x)?'Linux':'';return b+(o?' on '+o:'')};
    box.innerHTML=`<div class="ak-stack" style="gap:8px">${r.sessions.map(s=>`<div class="ak-row"><div class="ak-grow"><strong>${esc(ua(s))}</strong>${s.current?' <span class="ak-chip ak-chip--done">This device</span>':''}<div class="ak-help">Last active ${ago(s.lastUsed)}</div></div>${s.current?'':`<button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="srvEndSession" data-id="${esc(s.id)}">Sign out</button>`}</div>`).join('')}</div>${r.sessions.length>1?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" style="align-self:flex-start;margin-top:8px" data-act="srvEndOthers">Sign out everywhere else</button>`:''}`
  }catch(e){const box=$('#sess');if(box)box.textContent='Could not load your sessions.'}}
A.srvEndSession=async el=>{try{await DEL('/api/auth/sessions/'+encodeURIComponent(el.dataset.id));toast('Signed out');loadSessions()}catch(e){errToast(e)}};
A.srvEndOthers=async()=>{try{await POST('/api/auth/sessions/revoke-others',{});toast('Signed out everywhere else');loadSessions()}catch(e){errToast(e)}};
A.srvPassword=async f=>{const v=readForm(f),hp=db.user.hasPassword!==false;if((hp&&!v.sp_c)||!v.sp_n){toast(hp?'Fill in both passwords.':'Type the password you want.','err');return}if(v.sp_n.length<8){toast('Use at least 8 characters for the new password.','err');return}
  const done=busyBtn(f,'Changing…');try{await POST('/api/auth/password',{current:v.sp_c||'',new:v.sp_n});if(hp)toast('Password changed');else{setUser((await GET('/api/auth/me')).user);toast('Password set');rerender()}f.reset();done();loadSessions()}catch(e){done();errToast(e)}};
TS.data=()=>`<h2>Your data</h2><div class="ak-card ak-stack"><h3 class="ak-h3">Export</h3><p class="ak-muted" style="margin:0;font-size:14px">Downloads everything in your account as one zip file: your workspaces, to-dos, chats, routines and the files themselves. Your Claude key and Google sign-ins are never included.</p>${SRV.cfg&&SRV.cfg.exportPartMb?`<button type="button" class="ak-btn ak-btn--secondary" style="align-self:flex-start" data-act="srvExport">${ic('download','ak-ic--sm')} Export my data</button><div id="expParts" class="ak-stack" aria-live="polite"></div>`:`<a class="ak-btn ak-btn--secondary" style="align-self:flex-start" href="/api/account/export" download>${ic('download','ak-ic--sm')} Export my data</a>`}</div><div class="ak-card ak-stack" style="border-color:var(--danger)"><h3 class="ak-h3">Delete my account</h3><p class="ak-muted" style="margin:0;font-size:14px">Permanently deletes your account and every workspace you own, with all their files. In workspaces you only belong to, your private items are deleted and you are removed. Export first if you might want anything back.</p><button type="button" class="ak-btn ak-btn--danger" style="align-self:flex-start" data-act="srvDelAccount">Delete my account</button></div>`;
/* big exports come in several zip files on servers that limit how long one download may take (Vercel) */
A.srvExport=async el=>{
  const box=$('#expParts');el.disabled=true;
  try{
    const {parts}=await GET('/api/account/export/info');
    if(parts<=1){const a=document.createElement('a');a.href='/api/account/export';a.download='';document.body.appendChild(a);a.click();a.remove();if(box)box.innerHTML='';return}
    if(box)box.innerHTML=`<p class="ak-muted" style="margin:0;font-size:14px">Your export is big, so it comes as ${parts} zip files. Download each one; the first also holds your to-dos, chats and settings.</p>`+
      Array.from({length:parts},(_,i)=>`<a class="ak-btn ak-btn--secondary" style="align-self:flex-start" href="/api/account/export?part=${i+1}" download>${ic('download','ak-ic--sm')} Part ${i+1} of ${parts}</a>`).join('')
  }catch(e){errToast(e)}finally{el.disabled=false}};
A.srvDelAccount=()=>{const hp=db.user.hasPassword!==false;return dialog({title:'Delete your account?',body:`<p style="margin:0">This permanently deletes your account and the workspaces you own. It cannot be undone.</p>${hp?'<div class="ak-field"><label for="da1">Your password</label><input id="da1" name="p" type="password" class="ak-input" autocomplete="current-password" data-autofocus></div>':''}<div class="ak-field"><label for="da2">Type DELETE to confirm</label><input id="da2" name="c" class="ak-input" autocomplete="off"></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Delete my account',kind:'danger',fn:async d=>{if(d.val('c').trim()!=='DELETE'){toast('Type DELETE in capital letters to confirm.','err');return false}
  try{Sync.stop();await POST('/api/account/delete',{password:hp?d.val('p'):'',confirm:d.val('c').trim()});markIn(false);Sync.dropCopy();SRV.ready=false;SRV.user=null;db=serverFresh();Sync.reset();ui.auth={mode:'login',msg:'Your account was deleted.'};ui.authKey='';history.replaceState(null,'',location.pathname+'#/');route=parseHash();renderGate()}
  catch(e){Sync.start();errToast(e);return false}}}]})};
TS.developer=()=>{
  /* On the hosted app Aiki provides the AI: nobody types a Claude key. The key field only exists when the server allows it (ALLOW_OWN_API_KEY). */
  const ws=W(),ai=ws.ai||{},admin=['owner','admin'].includes(ws.role),own=!!SRV.cfg.ownKey,ownOn=own&&!!ai.ownKey;
  const status=ownOn?'On, using this workspace\'s own Claude key.':ai.enabled?'On. Aiki provides the AI for you.':'Off. Helpers use the simple built-in demo.';
  const lim=ws.usage&&ws.usage.limit;
  const usage=ai.enabled&&!ownOn?(lim?` You have used ${usedToday()} of ${lim} helper actions today.`:' There is no daily limit on helper actions.'):'';
  return `<h2>AI helper</h2><div class="ak-banner ak-banner--${ai.enabled?'info':'warn'}">${ic(ai.enabled?'check':'info','ak-ic--sm')}<span><strong>${ai.enabled?'The AI helper is on.':'The AI helper is off.'}</strong> ${esc(status)}${usage}</span></div>
  ${admin?`${own?`<p class="ak-muted" style="margin:0;font-size:14px">${SRV.cfg.ai?'Aiki provides the AI for you, within the daily limit of your plan. If you add your own Claude API key instead, helpers use it with no limit from Aiki and you pay Anthropic directly.':'Add a Claude API key to turn on the AI helper for this workspace. You pay Anthropic directly for what it uses.'} The key is stored encrypted on the server and is never shown again.</p>
  ${field('dv_k','Claude API key',`<div class="ak-row"><input id="dv_k" type="password" class="ak-input ak-grow" autocomplete="off" spellcheck="false" placeholder="${ai.ownKey?'A key is saved. Paste a new one to replace it.':'sk-ant-…'}" data-ch="srvKey"><button type="button" class="ak-btn ak-btn--secondary" data-act="keyShow" aria-controls="dv_k">Show</button></div>`,'Use a key with a spend limit.')}`:`<p class="ak-muted" style="margin:0;font-size:14px">Aiki provides the AI for you. You can choose the model and allow web search here.</p>`}
  ${field('dv_m','Model',`<input id="dv_m" class="ak-input" list="models" value="${esc(ai.model||'')}" placeholder="${esc(SRV.cfg.defaultModel||'claude-sonnet-5-5')}" data-ch="srvModel" autocomplete="off" spellcheck="false"><datalist id="models"><option value="claude-sonnet-5-6"><option value="claude-sonnet-5-5"><option value="claude-opus-5-5"><option value="claude-haiku-5-5"></datalist>`,own?'Leave empty for the default. Use a model your key can access.':'Leave empty for the default.')}
  ${sw('dv_w',!!ai.webSearch,`<strong>Allow web search</strong><br><span class="ak-help">Lets helpers with the Research ability look things up.${own?' Billed by your Claude account when you use your own key.':''}</span>`,'srvWeb')}
  <div class="ak-row" style="flex-wrap:wrap"><button type="button" class="ak-btn" data-act="srvKeyTest" ${ai.enabled?'':'disabled'}>Test connection</button>${ownOn?`<button type="button" class="ak-btn ak-btn--ghost" data-act="srvKeyRemove">Remove my key</button>`:''}</div><div id="key_res" class="ak-help" role="status" aria-live="polite"></div>`:`<p class="ak-muted" style="margin:0">Only the owner or an admin can change the AI helper.</p>`}`};
async function savePart(body,msg){try{await PUT(WU('/ai'),body);await Sync.pull();toast(msg);rerender()}catch(e){errToast(e)}}
CH.srvKey=el=>{const v=el.value.trim();if(!v)return;savePart({key:v},'Key saved')};
CH.srvModel=el=>savePart({model:el.value.trim()},'Model saved');
A.srvWeb=()=>savePart({webSearch:!(W().ai&&W().ai.webSearch)},'Saved');
A.srvKeyRemove=()=>confirmDlg({title:'Remove your key?',text:SRV.cfg.ai?'Helpers go back to the key Aiki provides, with your plan\'s daily limit.':'Helpers go back to the built-in demo.',label:'Remove key',danger:true,fn:()=>{savePart({key:''},'Key removed')}});
A.srvKeyTest=async el=>{const res=$('#key_res');el.disabled=true;const t=el.textContent;el.textContent='Testing…';res.textContent='';try{const r=await POST(WU('/ai/test'));res.textContent=r.message;res.style.color=r.ok?'var(--status-done-ink)':'var(--status-blocked-ink)'}catch(e){res.textContent=e.message;res.style.color='var(--status-blocked-ink)'}el.disabled=false;el.textContent=t};
TS.about=()=>`<h2>About Aiki</h2>${installCard()}<div class="ak-card ak-stack"><div class="ak-row">${LOGO(40)}<div><strong class="ak-h3">Aiki</strong><div class="ak-help">Version 1.0</div></div></div><div><strong>How it works</strong><ul style="margin:6px 0 0;padding-left:1.2em;font-size:14px;line-height:22px"><li>Your to-dos, files, chats, routines and settings are saved to your account and sync between your devices.</li><li>Helpers run on the Aiki server with Claude, and routines run on schedule even when you are offline.</li><li>Gmail, Google Calendar and Google Drive connect with your Google account.</li><li>If you lose your connection, you can keep working. Changes sync when you are back online.</li></ul></div><div><strong>Not ready yet</strong><ul style="margin:6px 0 0;padding-left:1.2em;font-size:14px;line-height:22px"><li>WhatsApp, Paystack, Flutterwave, Notion, Slack and GitHub are coming soon.</li><li>Screens are in English only for now.</li></ul></div><p class="ak-help" style="margin:0"><a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a> · <a href="/terms" target="_blank" rel="noopener">Terms of Service</a></p><p class="ak-help" style="margin:0">Aiki is a working name that has not been checked for trademarks.</p></div><div class="ak-card ak-stack"><strong>Keyboard shortcuts</strong><div style="font-size:14px;line-height:28px"><kbd>Ctrl</kbd> / <kbd>⌘</kbd> + <kbd>K</kbd> search and commands<br><kbd>/</kbd> open search<br><kbd>Enter</kbd> send a message, <kbd>Shift</kbd> + <kbd>Enter</kbd> new line<br><kbd>Esc</kbd> close a window</div></div>`;
document.addEventListener('focusin',e=>{const i=e.target;if(i&&i.dataset&&i.dataset.focus==='select'&&i.select)i.select()});
