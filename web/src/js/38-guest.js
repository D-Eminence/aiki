/* ================= Aiki: a meeting for someone outside the workspace =================
   The invitation email for a person who is not in the workspace has a link (#/meet/<meeting>) and a 6-digit PIN from the host. They type
   their name and the PIN, wait in a lobby until the host has started the meeting, and join the same call screen members use. They have no
   account: the server gives them a pass that works for that one meeting only (sent as X-Meet-Pass, see GUEST in the API file). Notes,
   recordings and everything else in the workspace stay out of reach. */
const GU={on:false,cid:'',info:null,err:'',phase:'form',me:null,name:'',busy:false,timer:null,left:''};
const guKey=cid=>'aiki.meet.'+cid;
const guSaved=cid=>{try{return JSON.parse(localStorage.getItem(guKey(cid))||'null')}catch(e){return null}};
const guSave=o=>{try{localStorage.setItem(guKey(o.cid),JSON.stringify(o))}catch(e){}};
const guForget=cid=>{try{localStorage.removeItem(guKey(cid))}catch(e){}};
const guGo=(phase,left)=>{GU.phase=phase;GU.left=left||'';GU.err='';guRender()};

/* who this page is for the call code: it asks for the signed-in person's id, the open workspace and the open call */
function guIdentity(o){
  GUEST.pass=o.pass;GUEST.wid=o.wid;GUEST.cid=o.cid;GU.me=o;
  SRV.user={id:o.id,name:o.name,email:''};db.cur=o.wid;db.user=Object.assign(db.user||{},{id:o.id,name:o.name})}

async function bootGuest(cid){
  GU.on=true;GU.cid=cid;
  try{GU.name=localStorage.getItem('aiki.meet.name')||''}catch(e){}
  $('#app').innerHTML=authShell('<p class="ak-muted" role="status">Loading…</p>');
  try{GU.info=await GET('/api/meet/'+encodeURIComponent(cid))}catch(e){GU.info=null;GU.err=(e&&e.message)||'This meeting was not found. Check the link in your invitation.'}
  const sv=GU.info&&guSaved(cid);
  if(sv&&sv.pass){   // they already typed the PIN on this device: check the pass still works
    try{guIdentity(sv);await GET('/api/w/'+encodeURIComponent(sv.wid)+'/calls/'+encodeURIComponent(cid));GU.phase='lobby'}
    catch(e){GUEST.pass='';GU.me=null;guForget(cid)}}
  guRender();guPoll()}

/* the lobby watches the meeting so the Join button wakes up as soon as the host starts it */
function guPoll(){
  clearTimeout(GU.timer);
  if(GU.phase==='room'||GU.phase==='over'||!GU.info)return;
  GU.timer=setTimeout(async()=>{
    try{const i=await GET('/api/meet/'+encodeURIComponent(GU.cid));const was=GU.info&&GU.info.status;GU.info=i;if(i.status!==was)guRender()}catch(e){}
    guPoll()},4000)}

function guWhen(i){
  if(!i)return '';
  if(i.status==='live')return 'It has started.';
  if(i.status==='scheduled')return i.scheduledFor?'Starts '+clWhen(i.scheduledFor)+'.':'It has not started yet.';
  if(i.status==='ended')return 'This meeting has ended.';
  if(i.status==='cancelled')return 'This meeting was cancelled.';
  return ''}
const guHead=i=>`<div><h1 class="ak-h2" tabindex="-1">${esc((i&&i.title)||'Meeting')}</h1><p class="ak-muted" style="margin:6px 0 0">${i&&i.byName?esc(i.byName)+' invited you. ':''}${esc(guWhen(i))}</p></div>`;
const guSignIn=()=>`<p class="ak-help" style="margin:0;text-align:center">In this workspace? <a href="/?app=1#/call/${esc(GU.cid)}">Sign in instead</a></p>`;

function guRender(){
  const app=$('#app');if(!app)return;
  const i=GU.info;
  if(GU.phase==='room'&&CL.s&&!CL.s.over){
    if(!$('.gapp'))app.innerHTML='<div class="gapp"><main class="main fixed" id="main"></main></div>';
    document.title=clTitle(CL.s.call)+' · Aiki';
    clRenderRoom($('#main'),CL.s);return}
  if(GU.phase==='room'){GU.phase='over';GU.left=(CL.s&&CL.s.over)||GU.left||'You left the meeting.'}
  let body;
  if(!i)body=`<div><h1 class="ak-h2" tabindex="-1">Meeting not found</h1><p class="ak-muted" style="margin:6px 0 0">${esc(GU.err||'Check the link in your invitation.')}</p></div>`;
  else if(GU.phase==='over'&&/no longer take part|removed you/.test(GU.left||'')){GUEST.pass='';GU.me=null;guForget(GU.cid);body=`<div><h1 class="ak-h2" tabindex="-1">${esc(/removed you/.test(GU.left)?GU.left:'You are no longer on this meeting')}</h1><p class="ak-muted" style="margin:6px 0 0">The host may have removed you, or the meeting is over. You can close this tab.</p></div>`}
  else if(GU.phase==='over')body=`<div><h1 class="ak-h2" tabindex="-1">${esc(GU.left||'You left the meeting.')}</h1><p class="ak-muted" style="margin:6px 0 0">${i.status==='live'&&GU.me?'The meeting is still going if you want to come back.':'You can close this tab.'}</p></div>${i.status==='live'&&GU.me?`<button type="button" class="ak-btn" data-act="guJoin" data-k="${i.kind==='audio'?'audio':'video'}">Join again</button>`:''}`;
  else if(!i.open&&!GU.me)body=`${guHead(i)}<div class="ak-banner ak-banner--info" role="status">${ic('info','ak-ic--sm')}<span>${i.status==='ended'?'This meeting has ended.':i.status==='cancelled'?'This meeting was cancelled.':'This meeting is not open to guests.'}</span></div>`;
  else if(GU.phase==='lobby'&&GU.me){
    const live=i.status==='live',video=i.kind!=='audio';
    body=`${guHead(i)}<p class="ak-help" style="margin:0">You will join as <b>${esc(GU.me.name)}</b>.</p>${GU.err?`<div class="ak-banner ak-banner--error" role="alert">${ic('alert','ak-ic--sm')}<span>${esc(GU.err)}</span></div>`:''}
      ${live?'':`<div class="ak-banner ak-banner--info" role="status">${ic('clock','ak-ic--sm')}<span>Waiting for ${esc(i.byName||'the host')} to start the meeting. This page lets you in as soon as it starts.</span></div>`}
      <div class="ak-stack" style="gap:var(--space-2)">${video?`<button type="button" class="ak-btn" data-act="guJoin" data-k="video"${live&&!GU.busy?'':' disabled'}>Join with video</button><button type="button" class="ak-btn ak-btn--secondary" data-act="guJoin" data-k="audio"${live&&!GU.busy?'':' disabled'}>Join with sound only</button>`:`<button type="button" class="ak-btn" data-act="guJoin" data-k="audio"${live&&!GU.busy?'':' disabled'}>Join the call</button>`}</div>
      <p class="ak-help" style="margin:0">Your browser will ask to use your microphone${video?' and camera':''}. Only people on this meeting can hear and see you.</p>`}
  else body=`${guHead(i)}${GU.err?`<div class="ak-banner ak-banner--error" role="alert">${ic('alert','ak-ic--sm')}<span>${esc(GU.err)}</span></div>`:''}
      <form data-submit="guEnter" class="ak-stack" novalidate>${field('gu_n','Your name',`<input id="gu_n" name="name" class="ak-input" autocomplete="name" maxlength="60" value="${esc(GU.name)}" placeholder="Amina Bello" required data-autofocus>`,'This is what everyone on the meeting sees.')}
      ${field('gu_p','Meeting PIN',`<input id="gu_p" name="pin" class="ak-input" inputmode="numeric" autocomplete="off" maxlength="12" placeholder="6 digits" required>`,'The 6 digits in your invitation email.')}
      <button type="submit" class="ak-btn">Continue</button></form>${guSignIn()}`;
  app.innerHTML=authShell(body);document.title=((i&&i.title)||'Meeting')+' · Aiki';
  const f=$('[data-autofocus]');if(f)f.focus();else{const h=$('h1');h&&h.focus()}}

A.guEnter=async f=>{
  const name=f.name.value.trim(),pin=f.pin.value.trim();
  if(!name||!pin){GU.name=name;GU.err=!name?'Type your name.':'Type the PIN from your invitation.';guRender();return}
  GU.name=name;try{localStorage.setItem('aiki.meet.name',name)}catch(e){}
  const done=busyBtn(f,'Checking…');
  try{
    const r=await POST('/api/meet/'+encodeURIComponent(GU.cid)+'/enter',{name,pin});
    guSave({pass:r.pass,wid:r.wid,id:r.id,name:r.name,cid:GU.cid});guIdentity({pass:r.pass,wid:r.wid,id:r.id,name:r.name,cid:GU.cid});
    try{GU.info=await GET('/api/meet/'+encodeURIComponent(GU.cid))}catch(e){}
    GU.err='';GU.phase='lobby';guRender();guPoll()}
  catch(e){done();GU.err=(e&&e.message)||'That did not work. Try again.';guRender();const p=$('#gu_p');p&&p.focus()}};

A.guJoin=async el=>{
  clPrime();
  if(GU.busy||!GU.me)return;GU.busy=true;GU.err='';
  const want=el.dataset.k==='audio'?'audio':'video',sid=clSid();
  const media=await clMedia(want);
  try{
    const r=await POST('/api/w/'+encodeURIComponent(GU.me.wid)+'/calls/'+encodeURIComponent(GU.cid)+'/join',{sid});
    r.sid=sid;r.options=Object.assign({},r.options,{recordings:false});r.host=false;
    const s=clNewSession(r,media);s.guest=true;CL.s=s;
    clWire(s,r.others||[]);GU.busy=false;GU.phase='room';clearTimeout(GU.timer);guRender()}
  catch(e){
    [media.atrack,media.vtrack].forEach(t=>{try{t&&t.stop()}catch(x){}});GU.busy=false;
    if(e&&e.code==='removed'){guForget(GU.cid);GUEST.pass='';GU.me=null;GU.err='';guGo('over','The host removed you from this meeting.');return}
    if(e&&e.status===401){guForget(GUEST.cid||GU.cid);GUEST.pass='';GU.me=null;GU.err='Your place expired. Type the PIN again.';GU.phase='form';guRender();return}
    GU.err=(e&&e.message)||'Could not join. Try again.';guRender();guPoll()}};
