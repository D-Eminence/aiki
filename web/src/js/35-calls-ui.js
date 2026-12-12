/* ================= Aiki: calls and meetings, the screens (signed-in teams) =================
   The call screen (grid, controls, people and notes), the page for one call's permanent record, the Calls page with history,
   the new-meeting form, and the call buttons and lines that appear inside team chat. */

/* ---------- what is shown on the call screen ---------- */
function clTile(s,uid){
  let t=s.tiles[uid];if(t)return t;
  t=document.createElement('div');t.className='cl-tile';t.dataset.uid=uid;
  const v=document.createElement('video');v.muted=true;v.autoplay=true;v.setAttribute('playsinline','');v.setAttribute('aria-hidden','true');
  t.innerHTML='<div class="cl-av" aria-hidden="true"></div><div class="cl-name"><span class="n"></span><span class="mi"></span></div><div class="cl-st"></div><span class="cl-hand" role="img" aria-label="Hand raised" hidden>✋</span>';
  t.insertBefore(v,t.firstChild);t.vid=v;s.tiles[uid]=t;return t}
function clTileList(s){
  const me=tkMe(),out=[];
  out.push({uid:me,name:(db.user&&db.user.name)||'You',me:true,hand:s.hand,cam:!!(s.cam&&s.vtrack),mic:s.mic,video:clTile(s,me).vid,tile:clTile(s,me)});
  for(const p of (s.people||[]).filter(x=>x.present&&x.uid!==me)){
    const peer=s.peers[p.uid],t=clTile(s,p.uid);
    out.push({uid:p.uid,name:p.name,me:false,away:!!(p.state&&p.state.away),hand:!!(p.state&&p.state.hand),cam:!!(p.state&&p.state.cam)&&!!(peer&&peer.hasVideo),mic:!(p.state&&p.state.mic===false),video:t.vid,tile:t,peer})}
  return out}
function clPaintTiles(){
  const s=CL.s;if(!s||s.over)return;const grid=$('#cl-grid');if(!grid)return;
  const list=clTileList(s),n=list.length,portrait=grid.clientHeight>grid.clientWidth;
  const want=n===1?1:n===2?(portrait?1:2):n<=4?2:n<=9?(portrait?2:3):(portrait?2:4),cols=Math.max(1,Math.min(want,Math.floor((grid.clientWidth+8)/148)));   // a tile is never narrower than ~140px: more rows, and the grid scrolls, instead
  grid.style.setProperty('--cols',cols);grid.style.setProperty('--rows',Math.ceil(n/cols));
  for(const t of list){
    const d=t.tile,v=t.video;
    if(t.me){const want=t.cam?s.vtrack:null;if(d._trk!==want){d._trk=want;v.srcObject=want?new MediaStream([want]):null}}
    else{const ps=t.peer&&t.peer.stream;if(ps&&v.srcObject!==ps)v.srcObject=ps;if(!ps)v.srcObject=null}
    d.classList.toggle('nocam',!t.cam);d.classList.toggle('me',t.me);d.querySelector('.cl-hand').hidden=!t.hand;
    d.querySelector('.cl-av').textContent=initials(t.name);
    d.querySelector('.n').textContent=t.me?'You':t.name+(t.away?' (away)':'');
    d.querySelector('.mi').innerHTML=t.mic?'':ic('micoff','ak-ic--sm');d.querySelector('.mi').title=t.mic?'':'Microphone off';
    let st='';if(!t.me){const ps=t.peer?t.peer.state:'new';st=!t.peer||ps==='new'||ps==='connecting'?'Connecting…':ps==='disconnected'?'Connection is weak…':ps==='failed'?'Cannot connect':''}
    d.querySelector('.cl-st').textContent=st;d.classList.toggle('bad',st==='Cannot connect')}
  const key=list.map(t=>t.uid).join(',');
  if(grid.dataset.k!==key||list.some(t=>t.tile.parentNode!==grid)){grid.replaceChildren(...list.map(t=>t.tile));grid.dataset.k=key}
  for(const t of list)if(t.video.paused&&t.video.srcObject)t.video.play().catch(()=>{})}
addEventListener('resize',()=>{if(CL.s&&!CL.s.over&&$('#cl-grid'))clPaintTiles()});

function clBarHtml(s){
  const rec=!!s.rec,unread=clChatUnread(s);
  const b=(act,icon,label,short,o={})=>`<button type="button" class="cl-b${o.off?' off':''}${o.cls?' '+o.cls:''}" data-act="${act}"${o.v?` data-v="${o.v}"`:''}${o.pressed===undefined?'':` aria-pressed="${o.pressed}"`} aria-label="${esc(label)}">${ic(icon)}<span>${esc(short)}</span>${o.badge||''}</button>`;
  return b('clMic',s.mic?'mic':'micoff',s.mic?'Mute microphone':'Unmute microphone',s.mic?'Mute':'Unmute',{off:!s.mic||!s.atrack})
   +b('clCam',s.cam?'video':'videooff',s.cam?'Turn camera off':'Turn camera on','Video',{off:!s.cam})
   +(clCanShare()?b('clShare','screen',s.sharing?'Stop sharing your screen':'Share your screen',s.sharing?'Stop share':'Share',{pressed:!!s.sharing,cls:s.sharing?'on-share':''}):'')
   +(clPipOk()?b('clPip','pip',s.pip?'Bring the call back from the floating window':'Float the call over other windows and apps',s.pip?'Dock':'Float',{pressed:!!s.pip,cls:s.pip?'on-share':''}):'')
   +b('clHand','hand','Raise hand','Hand',{pressed:s.hand,cls:s.hand?'on-hand':''})
   +b('clReactBar','smile','Send a reaction','React',{pressed:s.reactOpen})
   +b('clPanel','chats','Chat with everyone on the call','Chat',{v:'chat',pressed:s.panel==='chat',badge:unread?`<i class="cnt">${unread>9?'9+':unread}</i>`:''})
   +(s.options&&s.options.recordings?b('clRecord','record',rec?'Stop recording':'Record this call',rec?'Stop':'Record',{cls:rec?'on':''}):'')
   +`<button type="button" class="cl-b leave" data-act="clLeave" aria-label="Leave the call">${ic('hangup')}<span>Leave</span></button>`}
function clPeopleHtml(s){
  const me=tkMe(),here=(s.people||[]).filter(p=>p.present);
  const st=p=>p.uid===me?{mic:s.mic,cam:s.cam,hand:s.hand,handAt:(p.state&&p.state.handAt)||0}:(p.state||{});
  const hands=here.filter(p=>st(p).hand).sort((a,b)=>(st(a).handAt||0)-(st(b).handAt||0));
  const handRows=hands.map((p,i)=>`<div class="lrow"><span class="cl-n">${i+1}</span>${avatarHtml({type:'person',name:p.name},'ak-avatar--sm')}<div class="grow"><div class="t clip">${esc(p.name)}${p.uid===me?' (you)':''}</div></div>${s.host&&p.uid!==me?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clLower" data-u="${esc(p.uid)}">Lower</button>`:p.uid===me?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clHand">Lower</button>`:''}</div>`).join('');
  const rows=here.map(p=>{const x=st(p);
    return `<div class="lrow">${avatarHtml({type:'person',name:p.name},'ak-avatar--sm')}<div class="grow"><div class="t clip">${esc(p.name)}${p.uid===me?' (you)':''}${x.hand?' ✋':''}</div><div class="ak-help">${x.mic===false?'Microphone off':'Microphone on'} · ${x.cam?'Camera on':'Camera off'}${(p.uid===me?s.sharing:x.share)?' · Sharing their screen':''}</div></div>${s.host&&x.share&&p.uid!==me?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clStopShare" data-u="${esc(p.uid)}">Stop sharing</button>`:`<span class="ak-help">${esc(clTime(p.joinedAt))}</span>`}${s.host&&String(p.uid).startsWith('g_')?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clRemoveGuest" data-id="${esc(s.id)}" data-u="${esc(p.uid)}" data-n="${esc(p.name)}">Remove</button>`:''}</div>`}).join('');
  const gone=(s.people||[]).filter(p=>!p.present&&p.joins);
  return `${hands.length?`<div class="ak-overline">Hands up</div><div class="ak-card flush" id="cl-hands">${handRows}</div>`:''}<div class="ak-overline"${hands.length?' style="margin-top:12px"':''}>${plural(here.length,'person','people')} on the call</div><div class="ak-card flush">${rows||'<div class="ak-help" style="padding:12px">Just you so far.</div>'}</div>${gone.length?`<div class="ak-overline" style="margin-top:12px">Left</div><div class="ak-help">${gone.map(p=>esc(p.name)+' at '+esc(clTime(p.leftAt))).join(' · ')}</div>`:''}`}
function clChatHtml(s){
  const me=tkMe();
  if(!s.msgs.length)return '<div class="ak-help">No messages yet. What you write here is seen by everyone on the call and kept in its record. It cannot be edited or deleted.</div>';
  return s.msgs.map((m,i)=>{const prev=s.msgs[i-1],cont=prev&&prev.by===m.by&&m.at-prev.at<120000&&!m.failed;
    const state=m.failed?`<span class="cl-fail">Not sent. <button type="button" class="linkbtn" data-act="clSayRetry" data-id="${esc(m.id)}">Try again</button> · <button type="button" class="linkbtn" data-act="clSayDiscard" data-id="${esc(m.id)}">Discard</button></span>`:m.pending?'<span class="cl-fail">Sending…</span>':'';
    return `<div class="cl-msg${m.by===me?' mine':''}${cont?' cont':''}">${cont?'':`<div class="who"><b>${m.by===me?'You':esc(m.name||'Someone')}</b> <span>${esc(clTime(m.at))}</span></div>`}<div class="tx">${tkLink(m.body)}</div>${state}</div>`}).join('')}
function clNotesHtml(s){
  return s.notes.length?s.notes.map(n=>`<div class="cl-note"><div class="who"><b>${esc(n.name||'Aiki')}</b> <span>${esc(clTime(n.at))}</span></div><div class="tx">${tkLink(n.body)}</div></div>`).join(''):'<div class="ak-help">No notes yet. Notes are shared with everyone on this call and kept in its record. They cannot be edited or deleted.</div>'}
function clPanelFill(s){
  const pn=$('#cl-panel');if(!pn)return;
  pn.hidden=!s.panel;$('#cl-room').classList.toggle('with-panel',!!s.panel);
  if(!s.panel)return;
  if(s.panel==='chat')s.chatSeen=Math.max(s.chatSeen,s.mafter);
  if(pn.dataset.tab!==s.panel){
    pn.dataset.tab=s.panel;
    const tab=(v,l)=>`<button type="button" role="tab" class="cl-tab" data-act="clPanel" data-v="${v}" aria-selected="${s.panel===v}">${l}</button>`;
    const foot=s.panel==='chat'?`<div class="cl-pf"><textarea id="clchat" class="ak-textarea" rows="1" maxlength="1000" placeholder="Message everyone on the call" aria-label="Message everyone on the call" data-in="clchat" data-key="clchat"></textarea><button type="button" class="ak-btn" id="clsay" data-act="clSay" aria-label="Send">${ic('send','ak-ic--sm')}</button></div>`
      :s.panel==='notes'?`<div class="cl-pf"><textarea id="clnote" class="ak-textarea" rows="2" maxlength="2000" placeholder="Add a note for everyone" aria-label="Add a note" data-in="clnote" data-key="clnote"></textarea><button type="button" class="ak-btn" id="clnotego" data-act="clNote">Add note</button></div>`:'';
    pn.innerHTML=`<div class="cl-ph"><div class="cl-tabs" role="tablist" aria-label="Call details">${tab('people','People')}${tab('chat','Chat')}${s.guest?'':tab('notes','Notes')}</div><button type="button" class="iconbtn" data-act="clPanel" data-v="" aria-label="Close this panel">${ic('x')}</button></div><div class="cl-pb" id="cl-pb" role="tabpanel"></div>${foot}`;
    const ta=$('#clnote');if(ta){ta.value=s.noteDraft||'';autosize(ta);$('#clnotego').disabled=!ta.value.trim()}
    const tc=$('#clchat');if(tc){tc.value=s.chatDraft||'';autosize(tc);$('#clsay').disabled=!tc.value.trim()}}
  const body=s.panel==='people'?clPeopleHtml(s):s.panel==='chat'?clChatHtml(s):s.guest?clPeopleHtml(s):clNotesHtml(s),pb=$('#cl-pb');
  if(pb&&pb.dataset.k!==body){const bottom=pb.scrollHeight-pb.scrollTop-pb.clientHeight<60;pb.innerHTML=body;pb.dataset.k=body;if(bottom||s.panel!=='people')pb.scrollTop=pb.scrollHeight}}
IN.clchat=el=>{const s=CL.s;if(s)s.chatDraft=el.value;autosize(el);const b=$('#clsay');if(b)b.disabled=!el.value.trim()};
KEY_H.clchat=(el,e)=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse()){e.preventDefault();A.clSay()}};
IN.clnote=el=>{const s=CL.s;if(s)s.noteDraft=el.value;autosize(el);const b=$('#clnotego');if(b)b.disabled=!el.value.trim()};
KEY_H.clnote=(el,e)=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse()){e.preventDefault();A.clNote()}};
A.clPanel=el=>{const s=CL.s;if(!s)return;const v=el.dataset.v||'';const tabClick=!!el.closest('.cl-tabs');s.panel=(s.panel===v&&!tabClick)?'':v;s.reactOpen=false;clPaint();if(!coarse()){const t=s.panel==='notes'?$('#clnote'):s.panel==='chat'?$('#clchat'):null;t&&t.focus()}};
A.clNote=async()=>{
  const s=CL.s,ta=$('#clnote');if(!s||!ta)return;const text=ta.value.trim();if(!text)return;
  try{const j=await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/notes'),{body:text});s.notes.push(j.note);s.notesN=s.notes.length;s.noteDraft='';ta.value='';autosize(ta);$('#clnotego').disabled=true;clPaint()}
  catch(e){errToast(e)}};
function clBanners(s){
  const out=[],rec=s.rec?{byName:'You'}:s.recording;
  if(rec)out.push(`<div class="cl-ban rec">${ic('record','ak-ic--sm')}<span>${rec.byName==='You'?'You are recording this call. Everyone on it can see this notice.':esc(rec.byName)+' is recording this call. What is said and shown is being saved to the call’s record.'}</span></div>`);
  if(s.offline)out.push(`<div class="cl-ban warn">${ic('wifi','ak-ic--sm')}<span>Connection lost. Trying to get you back into the call…</span></div>`);
  if(s.net&&s.net.level)out.push(`<div class="cl-ban warn" role="status">${ic('wifi','ak-ic--sm')}<span>${esc(CL_NET_TXT[s.net.level])}</span></div>`);
  if(s.why)out.push(`<div class="cl-ban">${ic('alert','ak-ic--sm')}<span>${esc(s.why)}</span><button type="button" class="iconbtn" data-act="clWhyClose" aria-label="Dismiss">${ic('x','ak-ic--sm')}</button></div>`);
  if(s.needTap)out.push(`<div class="cl-ban warn" role="alert" data-act="clTap">${ic('alert','ak-ic--sm')}<span>Your browser is holding back the sound. Tap anywhere to hear everyone.</span><button type="button" class="ak-btn ak-btn--sm" data-act="clTap">Hear everyone</button></div>`);
  const bad=Object.values(s.peers).some(p=>p.state==='failed');
  if(s.viaRelay&&!(s.net&&s.net.level))out.push(`<div class="cl-ban" role="status">${ic('info','ak-ic--sm')}<span>This call is connecting through a relay, so video is lighter to save data. Voice stays clear.</span></div>`);
  if(bad&&!s.options.relay)out.push(`<div class="cl-ban warn">${ic('alert','ak-ic--sm')}<span>Cannot connect to someone. Some phone networks and offices block direct calls. Ask your workspace owner to set up a relay (TURN) for Aiki, or try a different network.</span></div>`);
  return out.join('')}
A.clWhyClose=()=>{const s=CL.s;if(s){s.why='';clPaint()}};
A.clTap=()=>{const s=CL.s;if(!s)return;clPrime();clHeal(s);setTimeout(()=>{if(CL.s===s&&!s.over&&clAudioOk(s)){s.needTap=false;clPaint()}},400)};
function clPaint(){
  const s=CL.s,root=$('#cl-room');if(!root||!s||s.over||root.dataset.sid!==s.id)return;
  $('#cl-title').textContent=clTitle(s.call);
  const n=Math.max(1,(s.people||[]).filter(p=>p.present).length);
  $('#cl-sub').innerHTML=`<span id="cl-timer">${clDur((now()-s.started)/1000)}</span>${s.call.kind==='audio'?' · Audio call':''}`;
  const up=(s.people||[]).filter(p=>p.present&&(p.uid===tkMe()?s.hand:p.state&&p.state.hand)).length;
  const pill=`<button type="button" class="cl-pill${s.panel==='people'?' on':''}" data-act="clPanel" data-v="people" aria-label="${esc(plural(n,'person','people'))} on this call${up?', '+plural(up,'hand')+' raised':''}">${ic('users','ak-ic--sm')}<span>${n}</span>${up?`<span class="hands" aria-hidden="true">✋ ${up}</span>`:''}</button>`;
  const pp=$('#cl-people');if(pp.dataset.k!==pill){pp.innerHTML=pill;pp.dataset.k=pill}
  const rb=$('#cl-react');rb.hidden=!s.reactOpen;if(s.reactOpen&&!rb.dataset.k){rb.dataset.k='1';rb.innerHTML=s.emojis.map(e=>`<button type="button" class="cl-emo" data-act="clReact" data-e="${e}" aria-label="React with ${e}">${e}</button>`).join('')}
  const recOn=!!(s.rec||s.recording);$('#cl-rec').hidden=!recOn;
  const bn=clBanners(s),bx=$('#cl-banner');if(bx.dataset.k!==bn){bx.innerHTML=bn;bx.dataset.k=bn}
  const bar=clBarHtml(s),bb=$('#cl-bar');if(bb.dataset.k!==bar){bb.innerHTML=bar;bb.dataset.k=bar;bb.classList.toggle('many',bb.children.length>7)}
  clPanelFill(s);clPaintStage();clPaintTiles()}
/* the shared screen: big, with everyone's faces in a strip beside it (or under it on a phone) */
function clPaintStage(){
  const s=CL.s,st=$('#cl-stage'),body=st&&st.parentNode;if(!s||!st)return;
  const me=tkMe(),other=s.sharing?null:clSharer(s),who=s.sharing?{uid:me,name:'You'}:other;
  body.classList.toggle('sharing',!!who);st.hidden=!who;
  const grid=$('#cl-grid');if(grid)grid.classList.toggle('strip',!!who);
  if(!who){if(st.dataset.k){st.replaceChildren();st.dataset.k=''}return}
  if(st.dataset.k!==who.uid){
    st.dataset.k=who.uid;
    if(who.uid===me)st.innerHTML=`<div class="cl-mine">${ic('screen')}<h2>You are sharing your screen</h2><p>Everyone on the call can see it. If you share the window or tab this call is in, people will see a mirror of themselves.</p><button type="button" class="ak-btn" data-act="clShare">Stop sharing</button></div>`;
    else{
      st.innerHTML=`<video muted autoplay playsinline aria-label="${esc(who.name)}’s shared screen"></video><div class="cl-wait">Loading ${esc(who.name)}’s screen…</div><div class="cl-sbar"><span class="who">${esc(who.name)} is sharing their screen</span>${s.host?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clStopShare" data-u="${esc(who.uid)}">Stop sharing</button>`:''}${document.fullscreenEnabled?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clFull">Full screen</button>`:''}</div>`;
      const v=st.querySelector('video'),w=st.querySelector('.cl-wait'),sync=()=>{w.hidden=v.videoWidth>0};
      v.addEventListener('loadeddata',sync);v.addEventListener('resize',sync);v.addEventListener('emptied',sync);sync()}}
  if(who.uid!==me){
    const p=s.peers[who.uid],tx=p&&clScrTx(p),tr=tx&&tx.receiver.track,v=st.querySelector('video');
    if(tr&&v&&v._tid!==tr.id){v._tid=tr.id;v.srcObject=new MediaStream([tr]);v.play().catch(()=>{})}
    const w=st.querySelector('.cl-wait');if(w&&v)w.hidden=v.videoWidth>0}}
A.clFull=()=>{const st=$('#cl-stage');if(st&&st.requestFullscreen)st.requestFullscreen().catch(()=>{})};
function clRoomMode(){const s=CL.s;return !!s&&!s.over&&route&&route.name==='call'&&route.params[0]===s.id}
function clRenderRoom(el,s){
  if(el.querySelector('#cl-room')&&el.querySelector('#cl-room').dataset.sid===s.id){clPaint();return}
  const back=s.call.roomId?'#/talk/'+esc(s.call.roomId):'#/calls';
  el.innerHTML=`<div class="cl-room" id="cl-room" data-sid="${esc(s.id)}"><header class="cl-top">${s.guest?'':`<a class="iconbtn cl-min" href="${back}" aria-label="Go back to Aiki. The call keeps going.">${ic('back')}</a>`}<div class="grow"><h1 class="cl-title clip" id="cl-title"></h1><div class="cl-sub" id="cl-sub"></div></div><span id="cl-people"></span><span class="cl-recpill" id="cl-rec" hidden role="img" aria-label="This call is being recorded">${ic('record','ak-ic--sm')} Recording</span></header><div id="cl-banner" class="cl-bans" role="status"></div><div class="cl-body"><div class="cl-stage" id="cl-stage" hidden></div><div class="cl-grid" id="cl-grid"></div><aside class="cl-panel" id="cl-panel" hidden aria-label="Call details"></aside><div class="cl-reactbar" id="cl-react" hidden role="group" aria-label="Reactions"></div></div><div class="cl-live" id="cl-live" role="status" aria-live="polite"></div><footer class="cl-bar" id="cl-bar" aria-label="Call controls"></footer></div>`;
  clPaint()}

/* ---------- inviting people by email, and the PIN for people outside the workspace (host only) ---------- */
function clInviteHtml(d){
  const c=d.call;if(!d.host||!(c.status==='live'||c.status==='scheduled'))return '';
  const link=location.origin+'/#/meet/'+c.id,inv=d.invites||[];
  const rows=inv.map(i=>`<div class="lrow"><div class="grow"><div class="t clip">${esc(i.email)}</div><div class="ak-help">${i.kind==='member'?'In this workspace · joins with one click':'Outside the workspace · joins with the PIN'}${i.sentAt?' · sent '+esc(clWhen(i.sentAt)):''}${i.sent>1?' ('+i.sent+' times)':''}</div></div></div>`).join('');
  const pin=d.pin?`<div class="cl-pin"><div class="grow"><div class="ak-overline">PIN for people outside the workspace</div><div class="cl-pinv" id="cl-pinv" aria-label="PIN ${esc(String(d.pin).split('').join(' '))}">${esc(d.pin)}</div></div><div class="wrap-row"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clPinCopy" data-pin="${esc(d.pin)}">Copy PIN</button><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clPinNew" data-id="${esc(c.id)}">New PIN</button></div></div>
    <div class="cl-pin"><div class="grow"><div class="ak-overline">Link for guests</div><div style="font-size:14px;overflow-wrap:anywhere">${esc(link)}</div></div><div class="wrap-row"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clPinCopy" data-pin="${esc(link)}" data-what="Link">Copy link</button></div></div>`:'';
  return `<section class="ak-stack"><h2 class="ak-h3">Invite by email</h2><div class="ak-card ak-stack" style="padding:var(--space-4)">${pin}
    <form data-submit="clInvite" data-id="${esc(c.id)}" class="ak-stack" novalidate><div class="ak-field"><label for="cli">Email addresses</label><textarea id="cli" name="e" class="ak-textarea" rows="2" maxlength="1500" placeholder="name@example.com, another@example.com" autocomplete="off" spellcheck="false"></textarea><span class="ak-help">Add several at once (up to 30), separated by commas, spaces or new lines. People in this workspace get a link and join with one click. Everyone else gets the link and the PIN. Sending an address again sends it again.</span></div><div><button type="submit" class="ak-btn ak-btn--secondary">Send invitations</button></div></form>
    ${rows?`<div class="ak-card flush">${rows}</div>`:''}<p class="ak-help" style="margin:0">Guests can talk, see and chat on this call only. They cannot see notes, recordings or anything else in the workspace. A new PIN stops the old one working; people already inside stay until you remove them.</p></div></section>`}
A.clInvite=async f=>{
  const id=f.dataset.id,emails=[...new Set(f.e.value.split(/[\s,;]+/).map(x=>x.trim().toLowerCase()).filter(Boolean))],bad=emails.find(x=>!validEmail(x));
  if(!emails.length){toast('Type at least one email address.','err');f.e.focus();return}
  if(bad){toast(`"${bad}" is not an email address. Check it, or take it out.`,'err');f.e.focus();return}
  const done=busyBtn(f,'Sending…');
  try{const r=await POST(WU('/calls/'+encodeURIComponent(id)+'/invite'),{emails});await clLoadOne(id);toast(r.sent===1?'Invitation sent.':`${r.sent} invitations sent.`)}
  catch(e){done();errToast(e)}};
A.clPinCopy=async el=>{try{await navigator.clipboard.writeText(el.dataset.pin);toast((el.dataset.what||'PIN')+' copied')}catch(e){toast('Could not copy. Select it and copy it by hand.','err')}};
A.clPinNew=el=>confirmDlg({title:'Make a new PIN?',text:'The old PIN stops working. People who are already on the call stay. Send the new PIN to anyone who still needs to join.',label:'New PIN',fn:async()=>{try{const r=await POST(WU('/calls/'+encodeURIComponent(el.dataset.id)+'/pin'),{});await clLoadOne(el.dataset.id);toast('New PIN: '+r.pin)}catch(e){errToast(e)}}});
A.clRemoveGuest=el=>confirmDlg({title:`Remove ${el.dataset.n}?`,text:'They are taken off the call and cannot get back in with the same PIN entry. Make a new PIN too if you do not want them to type it again.',label:'Remove',danger:true,fn:async()=>{try{await POST(WU('/calls/'+encodeURIComponent(el.dataset.id)+'/remove'),{uid:el.dataset.u});await clLoadOne(el.dataset.id);toast('Removed')}catch(e){errToast(e)}}});

/* ---------- one call's permanent record ---------- */
async function clLoadOne(id){
  try{const d=await GET(WU('/calls/'+encodeURIComponent(id)));CL.det[id]=d}
  catch(e){CL.det[id]={err:(e&&e.message)||'Could not load this call.',status:e&&e.status}}
  if(route.name==='call'&&route.params[0]===id&&!clRoomMode())renderCurrent()}
const clMB=b=>b>=1048576?(b/1048576).toFixed(1)+' MB':Math.max(1,Math.round(b/1024))+' KB';
function clRecordHtml(d){
  const c=d.call,me=tkMe(),live=c.status==='live',sch=c.status==='scheduled';
  const dur=c.startedAt&&c.endedAt?(c.endedAt-c.startedAt)/1000:0;
  const sub=live?`Live now · started ${clWhen(c.startedAt)}`:sch?`Scheduled for ${clSched(c.scheduledFor)}`:c.status==='cancelled'?`Cancelled · was for ${clSched(c.scheduledFor)}`:`${clWhen(c.startedAt)} · ${clLong(dur)} · ${plural(d.people.filter(p=>p.joins).length,'person','people')} took part${c.endedBy?' · ended by '+esc(c.endedBy):''}`;
  const acts=[];
  if(live||sch)acts.push(`<button type="button" class="ak-btn" data-act="clJoin" data-id="${esc(c.id)}" data-kind="${esc(c.kind)}">${ic(c.kind==='audio'?'phone':'video','ak-ic--sm')} ${live?'Join call':'Start meeting now'}</button>`);
  if(sch){   // put the meeting in a calendar: a link Google Calendar opens with the details filled in, and a file any calendar app can import. No Google permission is needed.
    const t0=c.scheduledFor,f=t=>new Date(t).toISOString().replace(/[-:]|\.\d{3}/g,''),link=location.origin+'/?app=1#/call/'+c.id;
    const g='https://calendar.google.com/calendar/render?action=TEMPLATE&text='+encodeURIComponent(clTitle(c))+'&dates='+f(t0)+'/'+f(t0+30*60000)+'&details='+encodeURIComponent((c.agenda?c.agenda+'\n\n':'')+'Join in Aiki: '+link)+'&location='+encodeURIComponent(link);
    acts.push(`<a class="ak-btn ak-btn--secondary" href="${esc(g)}" target="_blank" rel="noopener">${ic('calendar','ak-ic--sm')} Add to Google Calendar</a>`);
    acts.push(`<a class="ak-btn ak-btn--secondary" href="${esc(WU('/calls/'+encodeURIComponent(c.id)+'/calendar.ics'))}" download="meeting.ics">Download for other calendars</a>`)}
  if(sch&&d.host)acts.push(`<button type="button" class="ak-btn ak-btn--secondary" data-act="clCancel" data-id="${esc(c.id)}">Cancel meeting</button>`);
  if(live&&d.host)acts.push(`<button type="button" class="ak-btn ak-btn--secondary" data-act="clEndAll" data-id="${esc(c.id)}">End for everyone</button>`);
  if(c.roomId)acts.push(`<a class="ak-btn ak-btn--secondary" href="#/talk/${esc(c.roomId)}">Open the chat</a>`);
  const people=d.people.map(p=>`<div class="lrow">${avatarHtml({type:'person',name:p.name},'ak-avatar--sm')}<div class="grow"><div class="t clip">${esc(p.name)}${p.uid===me?' (you)':''}${p.uid===c.by?' · host':''}</div><div class="ak-help">${p.joins?`Joined ${esc(clTime(p.firstJoined))}${p.present?' · on the call now':p.leftAt?', left '+esc(clTime(p.leftAt)):''}${p.joins>1?` · joined ${p.joins} times`:''}`:'Invited, did not join'}</div></div><span class="ak-help">${p.joins?esc(clLong(p.seconds)):''}</span>${d.host&&(live||sch)&&String(p.uid).startsWith('g_')&&!(p.state&&p.state.removed)?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clRemoveGuest" data-id="${esc(c.id)}" data-u="${esc(p.uid)}" data-n="${esc(p.name)}">Remove</button>`:''}</div>`).join('');
  const notes=d.notes.length?d.notes.map(n=>`<div class="cl-note"><div class="who"><b>${esc(n.name||'Aiki')}</b> <span>${esc(clWhen(n.at))}</span></div><div class="tx">${tkLink(n.body)}</div></div>`).join(''):'<div class="ak-help">No notes yet.</div>';
  const recs=d.recordings.map(r=>{
    const url=WU('/calls/'+encodeURIComponent(c.id)+'/recordings/'+encodeURIComponent(r.id)+'/file'),audio=r.mime.startsWith('audio/');
    if(r.deleted)return `<div class="cl-rec"><div class="ak-help">Recording by ${esc(r.byName)} on ${esc(clWhen(r.startedAt))} was deleted by ${esc(r.deletedBy||'an admin')} on ${esc(clWhen(r.deletedAt))}.</div></div>`;
    if(r.running)return `<div class="cl-rec"><div class="ak-help">${ic('record','ak-ic--sm')} ${esc(r.byName)} is recording right now.</div></div>`;
    if(!r.parts)return `<div class="cl-rec"><div class="ak-help">A recording by ${esc(r.byName)} saved nothing.</div></div>`;
    return `<div class="cl-rec"><div class="ak-help">Recorded by ${esc(r.byName)} · ${esc(clWhen(r.startedAt))} · ${esc(clLong(r.seconds))} · ${esc(clMB(r.size))}</div>${audio?`<audio controls preload="none" src="${esc(url)}"></audio>`:`<video controls preload="none" playsinline src="${esc(url)}"></video>`}<div class="wrap-row"><a class="ak-btn ak-btn--secondary ak-btn--sm" href="${esc(url)}?download=1" download>${ic('download','ak-ic--sm')} Download</a>${d.admin?`<button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clDelRec" data-id="${esc(c.id)}" data-rid="${esc(r.id)}">${ic('trash','ak-ic--sm')} Delete recording</button>`:''}</div></div>`}).join('');
  const form=c.status==='cancelled'?'':`<div class="cl-pf"><textarea id="cld" class="ak-textarea" rows="2" maxlength="2000" placeholder="Add a note" aria-label="Add a note" data-in="cld" data-key="cld"></textarea><button type="button" class="ak-btn" id="cldgo" data-act="clNoteLater" data-id="${esc(c.id)}">Add note</button></div>`;
  return `<div class="page"><a class="linkbtn" href="${c.roomId?'#/talk/'+esc(c.roomId):'#/calls'}">${ic('back','ak-ic--sm')} ${c.roomId?'Back to chat':'All calls'}</a>${pageHead(clTitle(c),esc(sub),acts.join(''))}
   ${CL.s&&CL.s.id===c.id&&CL.s.over?`<div class="ak-banner">${ic('alert','ak-ic--sm')}<span>${esc(CL.s.over)}</span></div>`:''}
   ${c.agenda?`<section class="ak-card" style="padding:var(--space-4)"><div class="ak-overline">Agenda</div><div style="white-space:pre-wrap;overflow-wrap:anywhere">${tkLink(c.agenda)}</div></section>`:''}
   <section class="ak-stack"><h2 class="ak-h3">People</h2><div class="ak-card flush">${people||'<div class="ak-help" style="padding:12px">Nobody yet.</div>'}</div></section>
   ${clInviteHtml(d)}
   ${d.messages&&d.messages.length?`<section class="ak-stack"><h2 class="ak-h3">Chat during the call</h2><div class="ak-card" style="padding:var(--space-4)">${d.messages.map(m=>`<div class="cl-note"><div class="who"><b>${esc(m.name||'Someone')}</b> <span>${esc(clTime(m.at))}</span></div><div class="tx">${tkLink(m.body)}</div></div>`).join('')}</div></section>`:''}
   <section class="ak-stack"><h2 class="ak-h3">Notes</h2><div class="ak-card" style="padding:var(--space-4)">${notes}</div>${form}</section>
   ${recs?`<section class="ak-stack"><h2 class="ak-h3">Recordings</h2>${recs}</section>`:''}
   <p class="ak-help">Every call keeps this record. Nobody can delete or change it, and notes cannot be edited. Only a workspace admin can delete a recording, and the record then shows that it was deleted.</p></div>`}
V.call={get fixed(){return clRoomMode()},title:()=>'Call',render(el,r){
  const id=r.params[0]||'';
  if(!SRV.on){el.innerHTML=`<div class="page">${pageHead('Calls','')}${empty('phone','Calls need an account','Sign in to a workspace to call your team.')}</div>`;return}
  if(clRoomMode()){clRenderRoom(el,CL.s);return}
  const d=CL.det[id];
  if(!d){CL.det[id]={loading:true};clLoadOne(id);el.innerHTML=`<div class="page"><div class="ak-help" style="padding:24px">Loading…</div></div>`;return}
  if(d.loading){el.innerHTML=`<div class="page"><div class="ak-help" style="padding:24px">Loading…</div></div>`;return}
  if(d.err){el.innerHTML=`<div class="page">${pageHead('Call','')}<div class="ak-banner ak-banner--error">${ic('alert','ak-ic--sm')}<span>${esc(d.status===404?'That call was not found, or you are not part of it.':d.err)}</span></div><a class="ak-btn ak-btn--secondary" href="#/calls">All calls</a></div>`;return}
  const keep=$('#cld'),draft=keep?keep.value:(CL.drafts&&CL.drafts[id])||'';
  el.innerHTML=clRecordHtml(d);
  const ta=$('#cld');if(ta){ta.value=draft;autosize(ta);$('#cldgo').disabled=!ta.value.trim()}}};
CL.drafts={};
IN.cld=el=>{CL.drafts[route.params[0]]=el.value;autosize(el);const b=$('#cldgo');if(b)b.disabled=!el.value.trim()};
KEY_H.cld=(el,e)=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse()){e.preventDefault();const b=$('#cldgo');b&&!b.disabled&&b.click()}};
A.clNoteLater=async el=>{
  const ta=$('#cld');if(!ta||!ta.value.trim())return;
  try{await POST(WU('/calls/'+encodeURIComponent(el.dataset.id)+'/notes'),{body:ta.value.trim()});CL.drafts[el.dataset.id]='';ta.value='';await clLoadOne(el.dataset.id);toast('Note added')}catch(e){errToast(e)}};
A.clCancel=el=>confirmDlg({title:'Cancel this meeting?',text:'People are told in the chat. The meeting stays in your history as cancelled.',label:'Cancel meeting',danger:true,fn:async()=>{try{await POST(WU('/calls/'+encodeURIComponent(el.dataset.id)+'/cancel'),{});CL.det[el.dataset.id]=null;CL.hist=null;renderCurrent()}catch(e){errToast(e);return false}}});
A.clEndAll=el=>confirmDlg({title:'End the call for everyone?',text:'Everyone on the call is disconnected. The record of the call stays.',label:'End for everyone',danger:true,fn:async()=>{try{await POST(WU('/calls/'+encodeURIComponent(el.dataset.id)+'/end'),{});CL.det[el.dataset.id]=null;renderCurrent()}catch(e){errToast(e);return false}}});
A.clDelRec=el=>confirmDlg({title:'Delete this recording?',text:'The video file is removed for good. The call’s record keeps a line saying who deleted it and when.',label:'Delete recording',danger:true,fn:async()=>{try{await DEL(WU('/calls/'+encodeURIComponent(el.dataset.id)+'/recordings/'+encodeURIComponent(el.dataset.rid)));await clLoadOne(el.dataset.id);toast('Recording deleted')}catch(e){errToast(e);return false}}});

/* ---------- the Calls page: live now, coming up, history ---------- */
async function clLoadHist(more){
  try{
    const q=more&&CL.hist&&CL.hist.calls.length?'?before='+CL.hist.calls[CL.hist.calls.length-1].createdAt:'';
    const r=await GET(WU('/calls'+q));
    CL.histErr='';CL.hist=more&&CL.hist?{calls:CL.hist.calls.concat(r.calls),upcoming:CL.hist.upcoming,more:r.more,options:r.options}:{calls:r.calls,upcoming:r.upcoming,more:r.more,options:r.options}}
  catch(e){CL.histErr=(e&&e.message)||'Could not load calls.';if(!CL.hist)CL.hist={calls:[],upcoming:[],more:false,options:{}}}
  if(route.name==='calls')renderCurrent()}
function clRowHtml(c){
  const n=(c.people||[]).filter(p=>p.joined),names=n.slice(0,3).map(p=>p.name.split(' ')[0]).join(', ')+(n.length>3?' +'+(n.length-3):'');
  const dur=c.startedAt&&c.endedAt?clLong((c.endedAt-c.startedAt)/1000):'';
  const st=c.status==='live'?'Live now':c.status==='scheduled'?'Coming up':c.status==='cancelled'?'Cancelled':'';
  const when=c.status==='scheduled'?clSched(c.scheduledFor):c.status==='cancelled'?(c.scheduledFor?clSched(c.scheduledFor):clWhen(c.createdAt)):clWhen(c.startedAt||c.createdAt);
  const where=c.roomName&&c.roomKind==='channel'?' · #'+c.roomName:'';
  return `<a class="lrow link cl-row" href="#/call/${esc(c.id)}"><span class="ico">${ic(c.status==='scheduled'||c.status==='cancelled'?'calendar':c.kind==='audio'?'phone':'video')}</span><span class="grow"><span class="t clip">${esc(clTitle(c))}</span><span class="ak-help clip">${esc(when)}${esc(where)}${dur?' · '+esc(dur):''}${names?' · '+esc(names):''}</span></span>${st?`<span class="ak-chip${c.status==='live'?' ak-chip--live':''}">${st}</span>`:''}</a>`}
V.calls={title:()=>'Calls',render(el){
  if(!SRV.on){el.innerHTML=`<div class="page">${pageHead('Calls','Talk with the people in your workspace')}${empty('phone','Calls need an account','Sign in to a workspace to call your team.')}</div>`;return}
  if(!CL.hist){el.innerHTML=`<div class="page">${pageHead('Calls','Voice and video with your team. Every call keeps a record.')}<div class="ak-help">Loading…</div></div>`;clLoadHist();return}
  const h=CL.hist,live=clMeta().live,mine=tkCanWrite();
  const liveHtml=live.length?`<section class="ak-stack"><h2 class="ak-h3">Live now</h2><div class="ak-card flush">${live.map(c=>`<div class="lrow cl-row"><span class="ico">${ic(c.kind==='audio'?'phone':'video')}</span><span class="grow"><span class="t clip">${esc(c.title||(c.roomId?clKindWord(c):'Meeting'))}</span><span class="ak-help clip">${esc(c.byName||'Someone')} · ${esc(plural(c.n,'person','people'))} on it</span></span>${CL.s&&!CL.s.over&&CL.s.id===c.id?`<a class="ak-btn ak-btn--sm" href="#/call/${esc(c.id)}">Return</a>`:mine?`<button type="button" class="ak-btn ak-btn--sm" data-act="clJoin" data-id="${esc(c.id)}" data-kind="${esc(c.kind)}">Join</button>`:''}</div>`).join('')}</div></section>`:'';
  const up=h.upcoming.length?`<section class="ak-stack"><h2 class="ak-h3">Coming up</h2><div class="ak-card flush">${h.upcoming.map(clRowHtml).join('')}</div></section>`:'';
  const past=h.calls.filter(c=>c.status!=='live');
  const hist=`<section class="ak-stack"><h2 class="ak-h3">History</h2>${past.length?`<div class="ak-card flush">${past.map(clRowHtml).join('')}</div>`:`<div class="ak-help">No calls yet. Start one from a chat, or set up a meeting.</div>`}${h.more?`<button type="button" class="ak-btn ak-btn--secondary" data-act="clMore">Show earlier calls</button>`:''}<p class="ak-help">Every call is kept here with who took part, when and for how long, plus its notes and recordings. Nobody can delete a call.</p></section>`;
  el.innerHTML=`<div class="page">${pageHead('Calls','Voice and video with your team. Every call keeps a record.',mine?`<button type="button" class="ak-btn" data-act="clMeeting">${ic('plus','ak-ic--sm')} New meeting</button>`:'')}${CL.histErr?`<div class="ak-banner ak-banner--error">${ic('alert','ak-ic--sm')}<span>${esc(CL.histErr)}</span></div>`:''}${liveHtml}${up}${hist}</div>`}};
A.clMore=()=>clLoadHist(true);

/* ---------- set up a meeting ---------- */
A.clMeeting=()=>{
  if(!tkCanWrite())return;
  const people=W().members.filter(m=>m.uid&&m.status!=='invited'&&m.status!=='suspended'&&m.uid!==tkMe()&&m.role!=='Guest');
  if(!TK.loaded)tkLoadRooms();
  const rooms=TK.rooms.filter(r=>!r.archived);
  // Times are typed in West Africa Time (Lagos) unless the person picks their own device's zone. Lagos is UTC+1 all year (no daylight saving),
  // so a fixed offset is exact. Every calculation below works on "wall clock" values: a moment shifted by the zone's offset and read with the UTC getters.
  const WAT=3600000,devOff=-new Date().getTimezoneOffset()*60000,sameZone=devOff===WAT;
  let off=WAT,zname='Africa/Lagos';
  const loc=ms=>{const d=new Date(ms+off);return d.getUTCFullYear()+'-'+pad(d.getUTCMonth()+1)+'-'+pad(d.getUTCDate())+'T'+pad(d.getUTCHours())+':'+pad(d.getUTCMinutes())};   // what a date-and-time field wants
  const parse=v=>{const m=/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(v||'');return m?Date.UTC(+m[1],+m[2]-1,+m[3],+m[4],+m[5])-off:NaN};
  const hm=ms=>new Date(ms).toLocaleTimeString([],{timeZone:zname,hour:'numeric',minute:'2-digit'});
  const quickTimes=()=>{const n=new Date(Date.now()+off),y=n.getUTCFullYear(),mo=n.getUTCMonth(),d=n.getUTCDate();
    const at9=k=>Date.UTC(y,mo,d+k,9,0,0)-off,dow=k=>new Date(Date.UTC(y,mo,d+k)).getUTCDay();
    const soon=Math.floor((Date.now()+off+3600000)/3600000)*3600000-off;
    let k=2;while(dow(k)!==1)k++;   // the first Monday that is at least two days away, so it is never the same as "tomorrow"
    return [['Next hour',soon],['Tomorrow '+hm(at9(1)),at9(1)],[new Date(at9(k)).toLocaleDateString([],{timeZone:zname,weekday:'short'})+' '+hm(at9(k)),at9(k)]]};
  const quickHtml=()=>quickTimes().map(([l],i)=>`<button type="button" class="ak-btn ak-btn--sm ak-btn--secondary" data-clq="${i}">${esc(l)}</button>`).join('');
  let dev='';try{dev=Intl.DateTimeFormat().resolvedOptions().timeZone||''}catch(e){}
  const zhelp=()=>`${off===WAT?'West Africa Time (Lagos, WAT)':'Your device’s time zone'+(dev?' ('+dev+')':'')}. Everyone sees the meeting in West Africa Time, and in their own time too when that is different.`;
  const rows=people.map(m=>`<label class="tk-pick" for="clp_${esc(m.uid)}"><input type="checkbox" id="clp_${esc(m.uid)}" name="who" value="${esc(m.uid)}" style="width:22px;height:22px;flex:none">${avatarHtml({type:'person',name:m.name},'ak-avatar--sm')}<span class="grow clip"><span class="t">${esc(m.name)}</span><span class="s clip">${esc(m.role)}</span></span></label>`).join('');
  // When and the date come first, so the time can be picked without scrolling the sheet on a phone; the agenda (optional) is last.
  const ctl=dialog({title:'New meeting',sub:'Say when it is and who is invited. Everyone invited sees it under Calls.',wide:true,
    body:`<div class="ak-field"><label for="clt">Title</label><input id="clt" name="t" class="ak-input" maxlength="120" placeholder="Weekly review" data-autofocus></div>
     <div class="two keep" style="gap:var(--space-3)"><div class="ak-field"><label for="clh">When</label><select id="clh" name="when" class="ak-select"><option value="now">Start now</option><option value="later">Later</option></select></div>
     <div class="ak-field"><label for="clk">Type</label><select id="clk" name="k" class="ak-select"><option value="video">Video</option><option value="audio">Audio only</option></select></div></div>
     <div class="ak-field" id="clwhen" hidden><label for="cld2">Date and time (WAT)</label><input id="cld2" name="at" type="datetime-local" class="ak-input" value="${loc(quickTimes()[0][1])}" min="${loc(Date.now()+120000)}" aria-describedby="cld2h cld2e">
       <div class="cl-quick" id="clq" role="group" aria-label="Quick times">${quickHtml()}</div>
       ${sameZone?'':`<label for="clz" class="cl-zl">Time zone</label><select id="clz" class="ak-select"><option value="wat" selected>West Africa Time, Lagos (WAT)</option><option value="dev">This device${dev?': '+esc(dev):''}</option></select>`}
       <span class="ak-help" id="cld2h">${esc(zhelp())}</span><span class="ak-help cl-err" id="cld2e" role="alert" hidden></span></div>
     <div class="ak-field"><label for="clw">Who</label><select id="clw" name="room" class="ak-select"><option value="">People I choose</option>${rooms.map(r=>`<option value="${esc(r.id)}">${esc(r.kind==='channel'?'Everyone in #'+r.name:tkTitle(r))}</option>`).join('')}</select></div>
     <div class="ak-stack" id="clpeople" style="gap:var(--space-1);max-height:min(30vh,240px);overflow:auto" role="group" aria-label="People">${rows||'<div class="ak-help">There is nobody else in this workspace yet. Invite people in Settings, Members.</div>'}</div>
     <div class="ak-field"><label for="cle">Invite by email (optional)</label><textarea id="cle" name="e" class="ak-textarea" rows="3" maxlength="1500" placeholder="name@example.com, another@example.com" autocomplete="off" spellcheck="false" aria-describedby="clec clee"></textarea><span class="ak-help" id="clec" aria-live="polite">Add as many people as you like in one go (up to 30), separated by commas, spaces or new lines. Each gets their own invitation to this same meeting.</span><span class="ak-help cl-err" id="clee" hidden></span><span class="ak-help">People in this workspace get a link and join with one click. Anyone else gets a link and a PIN from you, and can join from any browser with no account.</span></div>
     <div class="ak-field"><label for="cla">Agenda (optional)</label><textarea id="cla" name="a" class="ak-textarea" rows="2" maxlength="1000" placeholder="What the meeting is for"></textarea></div>`,
    actions:[{label:'Cancel',kind:'ghost'},{label:'Set up meeting',id:'clgo',fn:async d=>{
      const room=d.val('room'),ids=[...d.el.querySelectorAll('[name=who]:checked')].map(x=>x.value),later=d.val('when')==='later';
      const emails=[...new Set(d.val('e').split(/[\s,;]+/).map(x=>x.trim().toLowerCase()).filter(Boolean))],badMail=emails.find(x=>!validEmail(x));
      if(badMail){toast(`"${badMail}" is not an email address. Check it, or take it out.`,'err');return false}
      if(emails.length>30){toast(`That is ${emails.length} addresses. Up to 30 can be invited to one meeting at a time.`,'err');return false}
      if(!room&&!ids.length&&!emails.length){toast('Pick at least one person, type an email address, or choose a conversation.','err');return false}
      let at=null;
      if(later){at=parse(d.val('at'));
        if(!at||at<Date.now()+60000){const e=d.$('#cld2e'),f=d.$('#cld2');e.textContent=at?'That time has passed. Pick a time that is still to come.':'Pick a date and a time.';e.hidden=false;f.setAttribute('aria-invalid','true');
          e.scrollIntoView({block:'nearest'});return false}}
      d.close();await clEnter({roomId:room||null,people:room?[]:ids,emails,kind:d.val('k'),title:d.val('t').trim(),agenda:d.val('a').trim(),scheduledFor:at});return false}}]});
  const upd=()=>{const later=ctl.val('when')==='later',w=ctl.$('#clwhen'),was=w.hidden;
    ctl.$('#clpeople').hidden=!!ctl.val('room');w.hidden=!later;ctl.$('#clgo').textContent=later?'Set up meeting':'Start meeting';
    // the field appears under the sheet's fold on a small screen: bring it into view rather than leave the person guessing
    if(later&&was)requestAnimationFrame(()=>w.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'}))};
  ctl.el.addEventListener('input',e=>{if(e.target.id!=='cle')return;
    const em=[...new Set(e.target.value.split(/[\s,;]+/).map(x=>x.trim().toLowerCase()).filter(Boolean))],bad=em.find(x=>!validEmail(x)),n=ctl.$('#clec'),er=ctl.$('#clee');
    n.textContent=em.length?`${plural(em.length,'address','addresses')}, one invitation each.`:'Add as many people as you like in one go (up to 30), separated by commas, spaces or new lines. Each gets their own invitation to this same meeting.';
    // only call an address wrong once the person has moved on from it: the last piece may still be being typed
    const done=/[\s,;]$/.test(e.target.value),chk=done?bad:em.slice(0,-1).find(x=>!validEmail(x));
    er.hidden=!chk;er.textContent=chk?`"${chk}" is not an email address.`:'';e.target.toggleAttribute('aria-invalid',!!chk)});
  ctl.el.addEventListener('change',e=>{
    if(e.target.id==='clz'){   // keep the same moment, shown in the other zone
      const f=ctl.$('#cld2'),ms=parse(f.value);off=e.target.value==='dev'?devOff:WAT;zname=e.target.value==='dev'?undefined:'Africa/Lagos';
      f.min=loc(Date.now()+120000);if(ms)f.value=loc(ms);ctl.$('#clq').innerHTML=quickHtml();ctl.$('#cld2h').textContent=zhelp();ctl.$('label[for=cld2]').textContent=off===WAT?'Date and time (WAT)':'Date and time (your time)'}
    upd()});
  upd();
  ctl.el.addEventListener('click',e=>{const q=e.target.closest('[data-clq]');if(!q)return;const f=ctl.$('#cld2');f.value=loc(quickTimes()[+q.dataset.clq][1]);f.dispatchEvent(new Event('input',{bubbles:true}))});
  ctl.el.addEventListener('input',e=>{if(e.target.id!=='cld2')return;ctl.$('#cld2e').hidden=true;e.target.removeAttribute('aria-invalid')})};

/* ---------- inside team chat: call buttons in the header, and lines in the conversation ---------- */
function tkCallButtons(r){
  if(!SRV.on||r.archived)return '';
  const live=clLiveIn(r.id);
  if(live){const inIt=CL.s&&!CL.s.over&&CL.s.id===live.id;
    return inIt?`<a class="ak-btn ak-btn--sm cl-joinbtn" href="#/call/${esc(live.id)}">${ic('video','ak-ic--sm')} Return to call</a>`
      :(tkCanWrite()?`<button type="button" class="ak-btn ak-btn--sm cl-joinbtn" data-act="clJoin" data-id="${esc(live.id)}" data-kind="${esc(live.kind)}">${ic(live.kind==='audio'?'phone':'video','ak-ic--sm')} Join call · ${live.n}</button>`:'')}
  if(!tkCanWrite())return '';
  return `<button type="button" class="iconbtn" data-act="clStart" data-room="${esc(r.id)}" data-kind="audio" aria-label="Start an audio call" title="Audio call">${ic('phone')}</button><button type="button" class="iconbtn" data-act="clStart" data-room="${esc(r.id)}" data-kind="video" aria-label="Start a video call" title="Video call">${ic('video')}</button>`}
function tkCallLine(p){
  const live=p.callId?clMeta().live.find(c=>c.id===p.callId):null,me=tkMe();
  const text=p.by?`${p.by===me?'You':esc(p.name||'Someone')} ${esc(p.body)}`:esc(p.body);
  const icon=/meeting|cancelled/i.test(p.body)?'calendar':/audio/i.test(p.body)?'phone':'video';
  const act=live?(CL.s&&!CL.s.over&&CL.s.id===live.id?`<a class="ak-btn ak-btn--sm" href="#/call/${esc(live.id)}">Return</a>`:(tkCanWrite()?`<button type="button" class="ak-btn ak-btn--sm" data-act="clJoin" data-id="${esc(live.id)}" data-kind="${esc(live.kind)}">Join</button>`:''))
    :(p.callId?`<a class="ak-btn ak-btn--secondary ak-btn--sm" href="#/call/${esc(p.callId)}">Details</a>`:'');
  return `<div class="tk-call${live?' live':''}"><span class="ico" aria-hidden="true">${ic(icon,'ak-ic--sm')}</span><span class="grow tx">${text}${live?` · ${esc(plural(live.n,'person','people'))} on it now`:''}</span>${act}</div>`}
