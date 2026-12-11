/* ================= Aiki: calls and meetings, the connection (signed-in teams) =================
   Audio and video go straight between the browsers on the call (WebRTC). The server only introduces them (small messages passed
   through it), says who is present, and writes the permanent record of the call. Everyone connects to everyone, so this suits a
   handful of people (the server sets the limit). The call screen and pages are in the next file. */
Object.assign(IC,{
  hangup:'<path d="M3 14c5-5 13-5 18 0l-2 3.5-3.5-1.5v-2.5a10 10 0 00-7 0V16L5 17.5z"/>',
  notes:'<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 12h7M9 16h5"/>',
  hand:'<path d="M8 13V6.5a1.5 1.5 0 013 0V11M11 11V4.5a1.5 1.5 0 013 0V11M14 11V6.5a1.5 1.5 0 013 0V14a6 6 0 01-6 6h-.5a5 5 0 01-4-2L4.2 14.6a1.5 1.5 0 012.3-1.9L8 14"/>',
  smile:'<circle cx="12" cy="12" r="9"/><path d="M8 14.5a4.5 4.5 0 008 0M9 9.5h.01M15 9.5h.01"/>',
  screen:'<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4M9.5 10.5L12 8l2.5 2.5M12 8v5"/>'});

const CL={s:null,det:{},hist:null,histErr:'',dismissed:new Set(),tick:null,more:false};
const clU=(s,p)=>'/api/w/'+encodeURIComponent(s.ws)+p;
const clSid=()=>Math.random().toString(36).slice(2,10)+Math.random().toString(36).slice(2,8);
const clMeta=()=>((W()||{}).calls)||{live:[],soon:[],upcoming:[]};
const clLiveIn=rid=>clMeta().live.find(c=>c.roomId===rid)||null;
const clSupported=()=>typeof RTCPeerConnection!=='undefined'&&!!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia);
const clDur=sec=>{sec=Math.max(0,Math.round(sec));const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60;return h?`${h}:${pad(m)}:${pad(s)}`:`${m}:${pad(s)}`};
const clLong=sec=>{sec=Math.max(0,Math.round(sec));if(sec<60)return sec+' s';const m=Math.round(sec/60);return m<60?m+' min':Math.floor(m/60)+' h '+pad(m%60)+' min'};
const clWhen=ms=>ms?new Date(ms).toLocaleString('en-GB',{weekday:'short',day:'numeric',month:'short',hour:'numeric',minute:'2-digit',hour12:true}).replace(/\bam\b/,'AM').replace(/\bpm\b/,'PM'):'';
// A meeting's time is shown the same way to everyone: in West Africa Time (Lagos, WAT), with the viewer's own time beside it only when that is different.
const clSched=ms=>{if(!ms)return '';const f=(t,z)=>new Date(t).toLocaleString('en-GB',{timeZone:z,weekday:'short',day:'numeric',month:'short',hour:'numeric',minute:'2-digit',hour12:true}).replace(/\bam\b/,'AM').replace(/\bpm\b/,'PM');
  const w=f(ms,'Africa/Lagos')+' WAT';return new Date(ms).getTimezoneOffset()===-60?w:w+' ('+f(ms)+' your time)'};
const clTime=ms=>ms?new Date(ms).toLocaleTimeString('en-GB',{hour:'numeric',minute:'2-digit',hour12:true}).toUpperCase():'';
const clKindWord=c=>c.kind==='audio'?'Audio call':'Video call';
const clTitle=c=>c.title||(c.roomKind==='channel'&&c.roomName?'#'+c.roomName:c.roomId?clKindWord(c):'Meeting');
const clName=(s,uid)=>{const p=(s.people||[]).find(x=>x.uid===uid)||s.known[uid];return (p&&p.name)||'Someone'};
const clInCall=()=>!!CL.s&&!CL.s.over;

/* ---------- microphone and camera ---------- */
const CL_AUDIO={echoCancellation:true,noiseSuppression:true,autoGainControl:true};
const CL_VIDEO={width:{ideal:640},height:{ideal:360},frameRate:{ideal:24,max:30},facingMode:'user'};
async function clMedia(kind){
  const out={atrack:null,vtrack:null,why:'',unsupported:false};
  if(!clSupported()){out.unsupported=true;out.why='This browser cannot make calls. Try a recent Chrome, Edge, Firefox or Safari.';return out}
  const md=navigator.mediaDevices;let st=null,err=null;
  const grab=async c=>{try{return await md.getUserMedia(c)}catch(e){err=e;return null}};
  if(kind==='video')st=await grab({audio:CL_AUDIO,video:CL_VIDEO});
  if(!st)st=await grab({audio:CL_AUDIO});
  if(st){out.atrack=st.getAudioTracks()[0]||null;out.vtrack=st.getVideoTracks()[0]||null}
  const n=err&&err.name;
  if(!out.atrack)out.why=n==='NotAllowedError'||n==='SecurityError'?'Your browser is blocking the microphone. Allow it for this site (the lock icon in the address bar), then rejoin. For now you can only listen.':'No microphone was found, so you can only listen.';
  else if(kind==='video'&&!out.vtrack)out.why=n==='NotAllowedError'?'Your browser is blocking the camera, so you joined with sound only.':'No camera was found, or it could not start, so you joined with sound only.';
  return out}
function clStopTracks(s){[s.atrack,s.vtrack,s.screenTrack].forEach(t=>{try{t&&t.stop()}catch(e){}});s.atrack=s.vtrack=s.screenTrack=null;s.sharing=false;if(s.localScr){try{s.localScr.srcObject=null}catch(e){}s.localScr=null}}

/* ---------- starting and joining ---------- */
function clNewSession(r,media){
  const c=r.call;
  const s={id:c.id,ws:db.cur,sid:r.sid,call:c,ice:r.ice||[],options:r.options||{},host:!!r.host,atrack:media.atrack,vtrack:media.vtrack,mic:!!media.atrack,cam:!!media.vtrack,
    why:media.why,peers:{},tiles:{},known:{},people:r.people||[],notes:r.notes||[],notesN:(r.notes||[]).length,recordings:r.recordings||[],recording:null,rec:null,
    after:0,mafter:0,rafter:r.rmax||0,msgs:(r.messages||[]),chatSeen:0,emojis:r.reactions||['👍','👏','❤️','😂','😮','🎉','🙏','🔥'],reactOpen:false,hand:false,handsSeen:{},lastSay:0,
    fast:now()+20000,fail:0,sendq:Promise.resolve(),panel:'',timer:null,started:now(),over:null,rejoining:false,paintKey:'',seen:{},needTap:false};
  for(const p of s.people)s.known[p.uid]={name:p.name};
  s.mafter=s.msgs.reduce((a,m)=>Math.max(a,m.id),0);s.chatSeen=s.mafter;
  return s}
function clWire(s,others){
  for(const o of others){s.known[o.uid]={name:o.name};clPeerNew(s,o.uid,o.name,o.sid,tkMe()<o.uid,true)}
  clStartLoop(s);clKeepAwake(s);
  if(!CL.tick)CL.tick=setInterval(clTick,1000)}
/* start a call from a chat (roomId) or with chosen people, or join one that is going on (joinId) */
async function clEnter({roomId,people,emails,kind='video',title,agenda,scheduledFor,joinId,callKind}){
  if(!SRV.on||!tkCanWrite())return null;
  if(CL.s&&!CL.s.over){if(joinId&&CL.s.id===joinId){go('/call/'+joinId);return CL.s}toast('You are already on a call. Leave it first.','err');go('/call/'+CL.s.id);return null}
  if(!clSupported()){dialog({title:'Calls need a newer browser',body:'<p style="margin:0">This browser cannot use a microphone and camera for calls. Open Aiki in a recent Chrome, Edge, Firefox or Safari.</p>',actions:[{label:'Close',kind:'ghost'}]});return null}
  const sid=clSid(),want=joinId?(callKind||'video'):kind;
  const scheduled=!joinId&&scheduledFor&&scheduledFor>now()+60000;
  const media=scheduled?{atrack:null,vtrack:null,why:''}:await clMedia(want);
  let r;
  try{
    if(joinId)r=await POST(WU('/calls/'+encodeURIComponent(joinId)+'/join'),{sid});
    else{r=await POST(WU('/calls'),{roomId:roomId||null,people:people||[],emails:emails||[],kind:want,title:title||'',agenda:agenda||'',scheduledFor:scheduledFor||null,sid});
      if(r.existing)r=await POST(WU('/calls/'+encodeURIComponent(r.call.id)+'/join'),{sid})}
  }catch(e){[media.atrack,media.vtrack].forEach(t=>{try{t&&t.stop()}catch(x){}});errToast(e);return null}
  if(scheduled||r.call.status==='scheduled'){toast('Meeting set up.');CL.det[r.call.id]=null;go('/call/'+r.call.id);return null}
  r.sid=sid;const s=clNewSession(r,media);CL.s=s;
  clWire(s,r.others||[]);
  go('/call/'+s.id);clFloat();return s}
A.clStart=el=>clEnter({roomId:el.dataset.room,kind:el.dataset.kind});
A.clJoin=el=>{const c=clMeta().live.find(x=>x.id===el.dataset.id)||{};clEnter({joinId:el.dataset.id,callKind:el.dataset.kind||c.kind})};

/* ---------- the loop that keeps the call going: who is here, messages from others ---------- */
function clStartLoop(s){clearTimeout(s.timer);s.timer=setTimeout(()=>clPoll(s),400)}
async function clPoll(s){
  if(CL.s!==s||s.over)return;
  let again=true;
  try{
    const r=await GET(clU(s,'/calls/'+encodeURIComponent(s.id)+'/poll?after='+s.after+'&mafter='+s.mafter+'&rafter='+s.rafter));
    s.fail=0;if(s.offline){s.offline=false;clPaint()}
    for(const g of r.signals){s.after=Math.max(s.after,g.id);clOnSignal(s,g)}
    s.people=r.people;for(const p of r.people)s.known[p.uid]={name:p.name};
    s.call.status=r.status;
    for(const m of r.msgs||[]){s.mafter=Math.max(s.mafter,m.id);clChatMerge(s,m)}
    for(const x of r.reacts||[]){s.rafter=Math.max(s.rafter,x.id);if(x.by!==tkMe())clFly(s,x.by,x.emoji)}
    const mine=r.people.find(p=>p.uid===tkMe());
    if(mine&&s.hand&&mine.state&&mine.state.hand===false&&now()-(s.handTs||0)>4000){s.hand=false;clAnnounce('The host lowered your hand.')}   // someone else put it down
    clHandsSeen(s);
    if(s.sharing&&mine&&!(mine.state&&mine.state.share)&&now()-(s.shareTs||0)>4000){clShareStop(s,false);toast('Your screen share was stopped.');clAnnounce('Your screen share was stopped.')}
    clShareSeen(s);
    if(r.status!=='live'){clOver(s,r.endedBy?'Ended by '+r.endedBy+'.':'The call ended.');again=false}
    else if(!r.on){again=false;clRejoin(s)}
    else{
      clSyncPeople(s);for(const p of Object.values(s.peers))clTunePeer(s,p);
      const was=s.recording&&s.recording.id;s.recording=r.recording;
      if(r.recording&&r.recording.id!==was&&r.recording.by!==tkMe()&&!document.hidden)toast(r.recording.byName+' started recording this call.');
      if(r.notes!==s.notesN){s.notesN=r.notes;clLoadDetail(s)}}
  }catch(e){s.fail++;if(s.fail>=3&&!s.offline){s.offline=true;clPaint()}
    if(e&&(e.status===404||e.status===403||(s.guest&&e.status===401))){clOver(s,'You can no longer take part in this call.');again=false}}
  if(again&&CL.s===s&&!s.over){clPaint();s.timer=setTimeout(()=>clPoll(s),s.fast>now()?1000:2500)}}
async function clLoadDetail(s){
  try{const d=await GET(clU(s,'/calls/'+encodeURIComponent(s.id)));if(CL.s!==s)return;s.notes=d.notes;s.notesN=d.notes.length;s.recordings=d.recordings;s.call=d.call;s.host=d.host;clPaint()}catch(e){}}
/* the server dropped us (a long network gap, or the browser slept): come back in with a new session id */
async function clRejoin(s){
  if(s.rejoining||s.over)return;s.rejoining=true;s.offline=true;if(s.sharing){clShareStop(s,false);toast('Your screen share stopped because the connection dropped.')}clPaint();
  for(const id of Object.keys(s.peers))clDrop(s,id);
  s.sid=clSid();s.after=0;
  try{
    const r=await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/join'),{sid:s.sid});
    s.rejoining=false;s.offline=false;s.fast=now()+20000;s.people=r.people;s.msgs=r.messages||s.msgs;s.mafter=s.msgs.reduce((a,m)=>Math.max(a,m.id),0);s.rafter=r.rmax||0;
    for(const o of r.others||[]){s.known[o.uid]={name:o.name};clPeerNew(s,o.uid,o.name,o.sid,tkMe()<o.uid,true)}
    clStartLoop(s);clPaint()}
  catch(e){s.rejoining=false;if(e&&e.status&&e.status!==0&&e.status<500&&e.status!==429)clOver(s,(e&&e.message)||'The call is not available any more.');else{s.timer=setTimeout(()=>clRejoin(s),3000)}}}
function clSyncPeople(s){
  const me=tkMe(),here=(s.people||[]).filter(p=>p.present&&p.uid!==me);
  for(const id of Object.keys(s.peers))if(!here.some(p=>p.uid===id))clDrop(s,id);
  for(const p of here){
    if(!s.peers[p.uid]){s.fast=Math.max(s.fast,now()+15000);
      s.seen[p.uid]=s.seen[p.uid]||now();
      if(now()-s.seen[p.uid]>9000){delete s.seen[p.uid];clPeerNew(s,p.uid,p.name,'',tkMe()<p.uid,true)}}  // they never called us: call them
    else delete s.seen[p.uid]}}

/* ---------- one connection to one other person ---------- */
function clPeerNew(s,uid,name,sid,polite,offer){
  if(s.peers[uid])return s.peers[uid];
  const pc=new RTCPeerConnection({iceServers:s.ice});
  const audioEl=document.createElement('audio');audioEl.autoplay=true;audioEl.setAttribute('playsinline','');
  const p={uid,name,sid:sid||'',pc,polite,making:false,ignore:false,stream:new MediaStream(),audioEl,q:Promise.resolve(),state:'connecting',since:now(),restarts:0};
  s.peers[uid]=p;clMediaBox().appendChild(audioEl);audioEl.srcObject=p.stream;
  pc.ontrack=e=>{
    const vs=clVids(p);if(e.track.kind==='video'&&vs.length>1&&e.transceiver===vs[1]){e.track.onunmute=e.track.onmute=()=>clPaintStage();clPaintStage();return}   // the second picture on the line is a shared screen, not a camera
    if(!p.stream.getTracks().includes(e.track))p.stream.addTrack(e.track);
    if(e.track.kind==='audio'){audioEl.srcObject=p.stream;audioEl.play().catch(()=>{s.needTap=true;clPaint()});clMixAdd(s,p)}
    if(e.track.kind==='video'){p.hasVideo=true;e.track.onunmute=()=>clPaintTiles();e.track.onmute=()=>clPaintTiles()}
    clPaintTiles()};
  pc.onicecandidate=e=>{if(e.candidate)clSend(s,p,'ice',{cand:e.candidate})};
  pc.onnegotiationneeded=async()=>{
    try{p.making=true;await pc.setLocalDescription();clSend(s,p,'offer',{desc:pc.localDescription})}catch(e){}finally{p.making=false}};
  pc.onconnectionstatechange=()=>{
    p.state=pc.connectionState;p.since=now();clearTimeout(p.fixT);
    if(p.state==='connected')clTunePeer(s,p);
    if(p.state==='failed'){p.restarts++;try{pc.restartIce()}catch(e){}}
    else if(p.state==='disconnected')p.fixT=setTimeout(()=>{if(p.pc.connectionState==='disconnected'){try{p.pc.restartIce()}catch(e){}}},4000);
    clPaint()};
  if(offer){  // we are the one calling: ask for both sound and picture, and send what we have
    pc.addTransceiver(s.atrack||'audio',{direction:'sendrecv'});
    pc.addTransceiver(s.vtrack||'video',{direction:'sendrecv'});
    pc.addTransceiver(s.screenTrack||'video',{direction:'sendrecv'})}   // a second picture line, ready for a shared screen: starting or stopping a share needs no new negotiation
  return p}
/* a connection carries two pictures: the camera (first) and the shared screen (second) */
const clVids=p=>p.pc.getTransceivers().filter(t=>t.receiver&&t.receiver.track&&t.receiver.track.kind==='video');
const clScrTx=p=>clVids(p)[1]||null;
function clDrop(s,uid){
  const p=s.peers[uid];if(!p)return;delete s.peers[uid];clearTimeout(p.fixT);
  try{p.pc.ontrack=p.pc.onicecandidate=p.pc.onnegotiationneeded=p.pc.onconnectionstatechange=null;p.pc.close()}catch(e){}
  try{p.audioEl.srcObject=null;p.audioEl.remove()}catch(e){}
  const t=s.tiles[uid];if(t){t.remove();delete s.tiles[uid]}
  clPaint()}
function clSend(s,p,kind,body){
  const payload=JSON.stringify(Object.assign({sid:s.sid,to:p.sid||undefined},body));
  s.sendq=s.sendq.then(()=>POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/signal'),{to:p.uid,kind,payload}).catch(()=>{}))}
function clOnSignal(s,g){
  let m;try{m=JSON.parse(g.payload)}catch(e){return}
  if(m.to&&m.to!==s.sid)return;
  let p=s.peers[g.from];
  if(p&&m.sid&&p.sid&&m.sid!==p.sid){clDrop(s,g.from);p=null}  // they came back in with a new session
  if(!p){if(g.kind!=='offer')return;p=clPeerNew(s,g.from,clName(s,g.from),m.sid,tkMe()<g.from,false)}
  if(!p.sid)p.sid=m.sid||'';
  s.fast=Math.max(s.fast,now()+15000);
  p.q=p.q.then(()=>clHandle(s,p,g.kind,m)).catch(()=>{})}
/* "perfect negotiation": whichever side is the polite one gives way if both start at once */
async function clHandle(s,p,kind,m){
  const pc=p.pc;
  if(kind==='ice'){try{await pc.addIceCandidate(m.cand)}catch(e){if(!p.ignore)console.warn('ice',e&&e.message)}return}
  const desc=m.desc;if(!desc)return;
  const clash=desc.type==='offer'&&(p.making||pc.signalingState!=='stable');
  p.ignore=!p.polite&&clash;if(p.ignore)return;
  await pc.setRemoteDescription(desc);
  if(desc.type==='offer'){
    let vi=0;
    for(const t of pc.getTransceivers()){
      const k=t.receiver&&t.receiver.track&&t.receiver.track.kind;if(!k)continue;
      try{t.direction='sendrecv'}catch(e){}
      const want=k==='audio'?s.atrack:(vi++===0?s.vtrack:s.screenTrack);
      try{await t.sender.replaceTrack(want||null)}catch(e){}}
    await pc.setLocalDescription();clSend(s,p,'answer',{desc:pc.localDescription})}}

/* ---------- microphone, camera ---------- */
function clSetState(s){
  const me=(s.people||[]).find(p=>p.uid===tkMe());if(me)me.state=Object.assign({},me.state,{mic:s.mic,cam:s.cam,hand:s.hand,handAt:s.hand?((me.state&&me.state.handAt)||now()):null});
  POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/state'),{mic:s.mic,cam:s.cam,hand:s.hand}).catch(()=>{})}
A.clHand=()=>{const s=CL.s;if(!s)return;s.hand=!s.hand;s.handTs=now();clSetState(s);clPaint();clAnnounce(s.hand?'You raised your hand.':'You lowered your hand.')};
A.clMic=()=>{const s=CL.s;if(!s)return;
  if(!s.atrack){toast(s.why||'There is no microphone to turn on.','err');return}
  s.mic=!s.mic;s.atrack.enabled=s.mic;clSetState(s);clPaint()};
A.clCam=async()=>{const s=CL.s;if(!s)return;
  if(s.cam){s.cam=false;if(s.vtrack){try{s.vtrack.stop()}catch(e){}s.vtrack=null}
    for(const p of Object.values(s.peers)){const c=clVids(p)[0];if(c&&c.sender.track)c.sender.replaceTrack(null).catch(()=>{})}
    clSetState(s);clPaint();return}
  try{const st=await navigator.mediaDevices.getUserMedia({video:CL_VIDEO});s.vtrack=st.getVideoTracks()[0];s.cam=true;s.localStream=null;
    for(const p of Object.values(s.peers)){
      const t=clVids(p)[0];
      if(t){try{t.direction='sendrecv'}catch(e){}t.sender.replaceTrack(s.vtrack).catch(()=>{})}}
    clSetState(s);clPaint()}
  catch(e){toast(e&&e.name==='NotAllowedError'?'Your browser is blocking the camera. Allow it for this site, then try again.':'No camera could be started.','err')}};
/* ---------- sharing the screen ---------- */
const clCanShare=()=>!!(navigator.mediaDevices&&navigator.mediaDevices.getDisplayMedia);
const clSharer=s=>(s.people||[]).find(p=>p.present&&p.uid!==tkMe()&&p.state&&p.state.share)||null;
A.clShare=async()=>{
  const s=CL.s;if(!s||s.over)return;
  if(s.sharing){clShareStop(s,true);return}
  const other=clSharer(s);
  if(other){toast(other.name+' is already sharing their screen. They need to stop first.','err');return}
  if(!clCanShare()){toast('This browser cannot share the screen. Try Chrome, Edge, Firefox or Safari on a computer.','err');return}
  let st;
  try{st=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:{max:15}},audio:false})}
  catch(e){if(!e||e.name!=='NotAllowedError'&&e.name!=='AbortError')toast('Could not start sharing your screen.','err');return}   // closing the picker is not an error
  const tr=st.getVideoTracks()[0];if(!tr)return;
  try{tr.contentHint='detail'}catch(e){}
  try{await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/state'),{mic:s.mic,cam:s.cam,hand:s.hand,share:true})}   // the server lets only one person share
  catch(e){try{tr.stop()}catch(_){}errToast(e);return}
  if(s.over||CL.s!==s){try{tr.stop()}catch(e){}return}
  s.screenTrack=tr;s.sharing=true;s.shareTs=now();
  const me=(s.people||[]).find(p=>p.uid===tkMe());if(me)me.state=Object.assign({},me.state,{share:true,shareAt:now()});
  tr.onended=()=>{if(CL.s===s&&s.screenTrack===tr)clShareStop(s,true)};   // the browser's own "Stop sharing" button
  s.localScr=document.createElement('video');s.localScr.muted=true;s.localScr.setAttribute('playsinline','');s.localScr.srcObject=new MediaStream([tr]);s.localScr.play().catch(()=>{});
  for(const p of Object.values(s.peers))clSendScreen(s,p);
  clPaint();clAnnounce('You are sharing your screen.')};
function clSendScreen(s,p){
  const t=clScrTx(p);if(!t)return;
  try{t.direction='sendrecv'}catch(e){}
  t.sender.replaceTrack(s.screenTrack||null).catch(()=>{});
  p.tuned=null;clTunePeer(s,p)}
function clShareStop(s,tell){
  const tr=s.screenTrack;s.screenTrack=null;s.sharing=false;
  for(const p of Object.values(s.peers)){const t=clScrTx(p);if(t&&t.sender.track)t.sender.replaceTrack(null).catch(()=>{})}
  if(tr){tr.onended=null;try{tr.stop()}catch(e){}}
  if(s.localScr){try{s.localScr.srcObject=null}catch(e){}s.localScr=null}
  const me=(s.people||[]).find(p=>p.uid===tkMe());if(me)me.state=Object.assign({},me.state,{share:false,shareAt:null});
  if(tell)POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/state'),{mic:s.mic,cam:s.cam,hand:s.hand,share:false}).catch(()=>{});
  if(CL.s===s&&!s.over){clPaint();clAnnounce('You stopped sharing your screen.')}}
A.clStopShare=el=>{const s=CL.s;if(!s||!el.dataset.u)return;POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/stop-share'),{uid:el.dataset.u}).then(()=>{const p=(s.people||[]).find(x=>x.uid===el.dataset.u);if(p&&p.state)p.state=Object.assign({},p.state,{share:false});clPaint()}).catch(errToast)};
/* tell people when someone else starts or stops sharing (for screen readers too) */
function clShareSeen(s){
  const sh=clSharer(s),k=sh?sh.uid:'';
  if(k!==(s.shareSeen||'')){const was=s.shareSeen;s.shareSeen=k;if(k)clAnnounce(sh.name+' is sharing their screen.');else if(was)clAnnounce('The screen share ended.')}}
async function clKeepAwake(s){try{if(navigator.wakeLock){s.lock=await navigator.wakeLock.request('screen')}}catch(e){}}
document.addEventListener('visibilitychange',()=>{const s=CL.s;if(!document.hidden&&s&&!s.over){clKeepAwake(s);for(const v of document.querySelectorAll('.cl-tile video'))v.play().catch(()=>{});for(const p of Object.values(s.peers))p.audioEl.play().catch(()=>{})}});

/* ---------- leaving, ending ---------- */
function clMediaBox(){let b=$('#cl-media');if(!b){b=document.createElement('div');b.id='cl-media';b.hidden=true;document.body.appendChild(b)}return b}
function clTeardown(s){
  clearTimeout(s.timer);
  for(const id of Object.keys(s.peers))clDrop(s,id);
  clStopTracks(s);try{s.lock&&s.lock.release()}catch(e){}
  if(s.mix){try{s.mix.ac.close()}catch(e){}s.mix=null}
  for(const t of Object.values(s.tiles))t.remove();s.tiles={}}
function clOver(s,msg){
  if(s.over)return;
  const finish=()=>{clTeardown(s);s.over=msg;clPaint();clFloat();if(s.guest)guRender();else if(route.name==='call'&&route.params[0]===s.id)renderCurrent();else toast(msg)};
  if(s.rec)clRecStop(s).then(finish);else finish()}
async function clLeave(s,opts={}){
  if(!s||s.over)return;
  if(s.rec)await clRecStop(s);
  clTeardown(s);s.over=opts.msg||'You left the call.';
  try{await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/leave'),{})}catch(e){}
  CL.s=null;CL.det[s.id]=null;clFloat();
  if(s.guest){GU.left=s.over;GU.phase='over';guRender();guPoll();return}
  if(route.name==='call'&&route.params[0]===s.id)renderCurrent(true);}
A.clLeave=()=>{const s=CL.s;if(!s)return;
  if(s.host&&Object.values(s.peers).length&&s.call.status==='live'){
    dialog({title:'Leave the call?',body:`<p style="margin:0">Leave and let the others carry on, or end it for everyone.</p>`,actions:[{label:'Stay',kind:'ghost'},{label:'End for everyone',kind:'danger',fn:async()=>{try{await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/end'),{})}catch(e){errToast(e);return false}clLeave(s,{msg:'You ended the call.'})}},{label:'Leave',kind:'secondary',fn:()=>{clLeave(s)}}]});return}
  clLeave(s)};
addEventListener('pagehide',()=>{const s=CL.s;if(s&&!s.over&&SRV.on){try{if(s.rec&&s.rec.mr&&s.rec.mr.state!=='inactive')s.rec.mr.stop()}catch(e){}apiRaw('POST',clU(s,'/calls/'+encodeURIComponent(s.id)+'/leave'),{},{keepalive:true}).catch(()=>{})}});

/* ---------- recording: the person who presses Record saves a mixed copy; everyone on the call is told ---------- */
function clMixAdd(s,p){
  if(!s.mix||!p)return;
  try{if(p.mixSrc)p.mixSrc.disconnect();const a=p.stream.getAudioTracks();if(a.length){p.mixSrc=s.mix.ac.createMediaStreamSource(new MediaStream([a[0]]));p.mixSrc.connect(s.mix.dest)}}catch(e){}}
function clMixLocal(s){
  if(!s.mix)return;try{if(s.mix.local)s.mix.local.disconnect();if(s.atrack){s.mix.local=s.mix.ac.createMediaStreamSource(new MediaStream([s.atrack]));s.mix.local.connect(s.mix.dest)}}catch(e){}}
function clDrawFrame(s){
  const m=s.mix;if(!m)return;const cv=m.cv,g=m.g,W_=cv.width,H_=cv.height;
  g.fillStyle='#16151b';g.fillRect(0,0,W_,H_);
  const list=clTileList(s),n=list.length||1;
  const tile=(t,x,y,tw,th)=>{
    const v=t.video,ok=t.cam&&v&&v.readyState>=2&&v.videoWidth>0;
    g.save();g.beginPath();g.rect(x+2,y+2,tw-4,th-4);g.clip();
    if(ok){const k=Math.max((tw-4)/v.videoWidth,(th-4)/v.videoHeight),w=v.videoWidth*k,h=v.videoHeight*k;g.drawImage(v,x+(tw-w)/2,y+(th-h)/2,w,h)}
    else{g.fillStyle='#2b2a35';g.fillRect(x,y,tw,th);g.fillStyle='#4a4f9e';const r=Math.min(tw,th)*.18;g.beginPath();g.arc(x+tw/2,y+th/2,r,0,7);g.fill();g.fillStyle='#fff';g.font=`600 ${Math.round(r*.9)}px sans-serif`;g.textAlign='center';g.textBaseline='middle';g.fillText(initials(t.name),x+tw/2,y+th/2)}
    g.restore();
    g.font='600 14px sans-serif';g.fillStyle='rgba(0,0,0,.55)';g.fillRect(x+8,y+th-34,Math.min(tw-16,g.measureText(t.name).width+28),26);g.fillStyle='#fff';g.textAlign='left';g.textBaseline='middle';g.fillText(t.name.slice(0,28),x+16,y+th-21)};
  const sv=clStageVideo(s);
  if(sv){   // a shared screen: big, with the faces in a column on the right
    const sw=Math.round(W_*.78);
    g.fillStyle='#000';g.fillRect(0,0,sw,H_);
    const k=Math.min(sw/sv.videoWidth,H_/sv.videoHeight),w=sv.videoWidth*k,h=sv.videoHeight*k;g.drawImage(sv,(sw-w)/2,(H_-h)/2,w,h);
    const show=list.slice(0,6),th=Math.min(H_/show.length,(W_-sw)*.75),y0=(H_-th*show.length)/2;
    show.forEach((t,i)=>tile(t,sw,y0+i*th,W_-sw,th))}
  else{
    const cols=n===1?1:n<=4?2:n<=9?3:4,rows=Math.ceil(n/cols),tw=W_/cols,th=H_/rows;
    list.forEach((t,i)=>tile(t,(i%cols)*tw,Math.floor(i/cols)*th,tw,th))}
  g.fillStyle='#e5484d';g.beginPath();g.arc(24,24,7,0,7);g.fill();g.fillStyle='#fff';g.font='600 14px sans-serif';g.textAlign='left';g.textBaseline='middle';g.fillText('Recording',38,24)}
/* the picture of the shared screen, if there is one on screen right now (this browser's own, or someone else's) */
function clStageVideo(s){
  const v=s.sharing?s.localScr:(($('#cl-stage')||{}).querySelector?$('#cl-stage').querySelector('video'):null);
  return v&&v.readyState>=2&&v.videoWidth>0?v:null}
function clRecMime(video){
  const c=video?['video/webm;codecs=vp9,opus','video/webm;codecs=vp8,opus','video/webm','video/mp4']:['audio/webm;codecs=opus','audio/webm','audio/mp4','audio/ogg;codecs=opus'];
  return typeof MediaRecorder!=='undefined'?(c.find(t=>MediaRecorder.isTypeSupported(t))||''):''}
A.clRecord=()=>{
  const s=CL.s;if(!s||s.over)return;
  if(s.rec){confirmDlg({title:'Stop recording?',text:'What was recorded so far is saved in this call’s record.',label:'Stop recording',danger:true,fn:()=>{clRecStop(s)}});return}
  if(s.recording){toast(s.recording.byName+' is already recording this call.');return}
  if(typeof MediaRecorder==='undefined'){toast('This browser cannot record calls. Try Chrome, Edge or Firefox on a computer.','err');return}
  dialog({title:'Record this call?',body:`<p style="margin:0">Everyone on the call sees a “Recording” notice the moment you start, and a note is added to the call’s record.</p><p class="ak-help" style="margin:0">The recording has what everyone says${s.call.kind==='video'?' and shows':''}. It is kept with the call so people in this conversation can watch it, until a workspace admin deletes it. If the browser tab is hidden while recording, the picture can be choppy.</p>`,
    actions:[{label:'Not now',kind:'ghost'},{label:'Start recording',fn:()=>clRecStart(s)}]})};
async function clRecStart(s){
  const video=s.call.kind==='video',mime=clRecMime(video);
  try{
    const r=await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/recordings'),{mime:mime||(video?'video/webm':'audio/webm')});
    const ac=new (window.AudioContext||window.webkitAudioContext)();ac.resume&&ac.resume();
    const dest=ac.createMediaStreamDestination(),cv=document.createElement('canvas');cv.width=960;cv.height=540;
    s.mix={ac,dest,cv,g:cv.getContext('2d'),local:null};clMixLocal(s);for(const p of Object.values(s.peers))clMixAdd(s,p);
    const tracks=[...dest.stream.getAudioTracks()];
    if(video){clDrawFrame(s);s.mix.iv=setInterval(()=>clDrawFrame(s),66);tracks.push(...cv.captureStream(15).getVideoTracks())}
    const mr=new MediaRecorder(new MediaStream(tracks),Object.assign(mime?{mimeType:mime}:{},{videoBitsPerSecond:600000,audioBitsPerSecond:64000}));
    const rec={id:r.recording.id,mr,n:0,queue:[],busy:false,failed:false,started:now(),maxMb:r.maxMb,done:null};s.rec=rec;
    mr.ondataavailable=e=>{if(e.data&&e.data.size){rec.queue.push(e.data);clRecPump(s)}};
    rec.done=new Promise(res=>{mr.onstop=()=>res()});
    mr.start(8000);clPaint();toast('Recording. Everyone on the call can see the notice.')}
  catch(e){if(s.mix){try{s.mix.ac.close()}catch(x){}clearInterval(s.mix.iv);s.mix=null}errToast(e)}}
async function clRecPump(s){
  const rec=s.rec;if(!rec||rec.busy)return;rec.busy=true;
  while(rec.queue.length&&!rec.failed){
    const blob=rec.queue[0];let ok=false,code='';
    for(let i=0;i<4&&!ok;i++){
      try{await PUT(clU(s,'/calls/'+encodeURIComponent(s.id)+'/recordings/'+encodeURIComponent(rec.id)+'/'+rec.n),blob);ok=true}
      catch(e){code=(e&&e.code)||'';if(code==='recording_full'||code==='out_of_order'||code==='not_yours')break;await new Promise(r=>setTimeout(r,800*(i+1)))}}
    if(ok){rec.queue.shift();rec.n++}
    else{rec.failed=code||'failed';rec.queue.length=0;
      toast(code==='recording_full'?'The recording reached its size limit and was stopped. What was recorded is saved.':'The recording could not be saved and was stopped. What was saved so far is kept.','err');
      try{if(rec.mr.state!=='inactive')rec.mr.stop()}catch(e){}}}
  rec.busy=false}
async function clRecStop(s){
  const rec=s.rec;if(!rec)return;
  try{if(rec.mr.state!=='inactive')rec.mr.stop()}catch(e){}
  await Promise.race([rec.done,new Promise(r=>setTimeout(r,3000))]);
  for(let i=0;i<150&&(rec.busy||rec.queue.length)&&!rec.failed;i++){clRecPump(s);await new Promise(r=>setTimeout(r,200))}
  if(s.mix){clearInterval(s.mix.iv);try{s.mix.ac.close()}catch(e){}s.mix=null}
  s.rec=null;
  try{await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/recordings/'+encodeURIComponent(rec.id)+'/stop'),{seconds:Math.round((now()-rec.started)/1000)})}catch(e){}
  clLoadDetail(s);clPaint()}

/* ---------- a once-a-second tick for clocks, and the little bar that follows you around the app ---------- */
function clTick(){
  const s=CL.s;
  if(s&&!s.over){const t=$('#cl-timer');if(t)t.textContent=clDur((now()-s.started)/1000);const f=$('#cl-ftime');if(f)f.textContent=clDur((now()-s.started)/1000)}
  const soon=clMeta().soon.some(x=>x.at-now()<15*60000);
  if(!s&&!soon&&!clMeta().live.length&&CL.tick){clearInterval(CL.tick);CL.tick=null}
  if(soon)clFloat()}
function clFloat(){
  if(!SRV.on||!db||!db.cur||!SRV.ready){const o=$('#cl-float');o&&o.remove();return}
  let box=$('#cl-float');if(!box){box=document.createElement('div');box.id='cl-float';box.setAttribute('role','region');box.setAttribute('aria-label','Calls');document.body.appendChild(box)}
  const s=CL.s,onScreen=route&&route.name==='call'&&s&&route.params[0]===s.id,me=tkMe(),rows=[];
  if(s&&!s.over&&!onScreen)rows.push(`<div class="cl-fr in"><span class="dot" aria-hidden="true"></span><span class="grow clip"><b>On a call</b> · ${esc(clTitle(s.call))} · <span id="cl-ftime">${clDur((now()-s.started)/1000)}</span></span>${s.rec?`<span class="cl-recpill" role="img" aria-label="You are recording">${ic('record','ak-ic--sm')}</span>`:''}<a class="ak-btn ak-btn--sm" href="#/call/${esc(s.id)}">Return</a><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="clLeave">Leave</button></div>`);
  if(!s||s.over){
    const here=c=>route&&((route.name==='talk'&&!!route.params[0]&&route.params[0]===c.roomId)||route.name==='calls'||(route.name==='call'&&route.params[0]===c.id));  // this screen already offers Join
    for(const c of clMeta().live.filter(x=>!x.on&&!CL.dismissed.has('l'+x.id)&&!here(x)).slice(0,2))
      rows.push(`<div class="cl-fr ring"><span class="ico" aria-hidden="true">${ic(c.kind==='audio'?'phone':'video','ak-ic--sm')}</span><span class="grow clip"><b>${esc(c.by===me?'Your call':(c.byName||'Someone'))}</b> ${c.by===me?'is going on':'is on a call'}${c.title?' · '+esc(c.title):''} · ${esc(plural(c.n,'person','people'))}</span><button type="button" class="ak-btn ak-btn--sm" data-act="clJoin" data-id="${esc(c.id)}" data-kind="${esc(c.kind)}">Join</button><button type="button" class="iconbtn" data-act="clDismiss" data-id="l${esc(c.id)}" aria-label="Dismiss">${ic('x','ak-ic--sm')}</button></div>`);
    for(const c of clMeta().soon.filter(x=>!CL.dismissed.has('s'+x.id)&&!clMeta().live.some(l=>l.id===x.id)&&!here({id:x.id})).slice(0,1)){
      const mins=Math.round((c.at-now())/60000);
      rows.push(`<div class="cl-fr"><span class="ico" aria-hidden="true">${ic('calendar','ak-ic--sm')}</span><span class="grow clip"><b>${esc(c.title||'Meeting')}</b> ${mins<=0?'is starting now':'starts in '+mins+' min'}</span><a class="ak-btn ak-btn--sm" href="#/call/${esc(c.id)}">Open</a><button type="button" class="iconbtn" data-act="clDismiss" data-id="s${esc(c.id)}" aria-label="Dismiss">${ic('x','ak-ic--sm')}</button></div>`)}}
  const html=rows.join('');
  if(box.dataset.k!==html){box.innerHTML=html;box.dataset.k=html}
  box.hidden=!html;document.body.classList.toggle('cl-has-float',!!html)}
A.clDismiss=el=>{CL.dismissed.add(el.dataset.id);clFloat()};
/* called by the sync when the workspace says who is on a call or what is about to start */
function callsMetaChanged(old,cur){
  if(!SRV.on||!cur)return;
  const had=new Set(((old&&old.live)||[]).map(c=>c.id));
  for(const c of cur.live)if(!had.has(c.id)&&!c.on&&c.by!==tkMe()&&!document.hidden&&!(CL.s&&!CL.s.over))clRing(c);
  if(cur.live.length||cur.soon.length){if(!CL.tick)CL.tick=setInterval(clTick,1000)}
  clFloat();refreshChrome();
  if(route.name==='talk'){tkPaintHead();tkPaintThread(false)}
  if(route.name==='calls')renderCurrent();
  if(route.name==='call'&&!(CL.s&&CL.s.id===route.params[0]&&!CL.s.over)){CL.det[route.params[0]]=null;renderCurrent()}}
function clRing(c){try{if(typeof Notification!=='undefined'&&Notification.permission==='granted'&&document.hidden)new Notification((c.byName||'Someone')+' started a call',{body:c.title||'Open Aiki to join'})}catch(e){}}

/* the person opened another workspace: leave the call they were on, and forget what was cached */
function clWorkspaceChanged(wid){
  CL.det={};CL.hist=null;CL.dismissed=new Set();
  const s=CL.s;if(s&&!s.over&&s.ws!==wid)clLeave(s)}

/* ---------- more people means smaller pictures: everyone sends to everyone, so the load grows with the head count ---------- */
const CL_Q=[{v:900000,a:48000,d:1,f:24},{v:500000,a:40000,d:1.25,f:24},{v:260000,a:32000,d:1.5,f:15},{v:140000,a:28000,d:2,f:12}];
const CL_S=[{v:1500000,f:10,d:1},{v:900000,f:8,d:1},{v:500000,f:6,d:1.25},{v:300000,f:5,d:1.5}];   // a shared screen: sharp, few frames, smaller as more people each need a copy
const clBucket=n=>n<=3?0:n<=5?1:n<=8?2:3;
async function clTunePeer(s,p){
  const n=Math.max(1,(s.people||[]).filter(x=>x.present).length),b=clBucket(n);
  if(p.tuned===b||p.pc.connectionState!=='connected')return;p.tuned=b;const q=CL_Q[b];
  const scr=clScrTx(p);
  for(const t of p.pc.getTransceivers()){
    const k=t.receiver&&t.receiver.track&&t.receiver.track.kind;if(!k||!t.sender)continue;
    try{const prm=t.sender.getParameters();if(!prm.encodings||!prm.encodings.length)prm.encodings=[{}];
      if(k==='video'&&t===scr)Object.assign(prm.encodings[0],{maxBitrate:CL_S[b].v,scaleResolutionDownBy:CL_S[b].d,maxFramerate:CL_S[b].f});
      else if(k==='video')Object.assign(prm.encodings[0],{maxBitrate:q.v,scaleResolutionDownBy:q.d,maxFramerate:q.f});else prm.encodings[0].maxBitrate=q.a;
      await t.sender.setParameters(prm)}catch(e){}}}

/* ---------- hands, reactions ---------- */
function clAnnounce(text){const l=$('#cl-live');if(l){l.textContent='';setTimeout(()=>{l.textContent=text},30)}}
/* someone raised a hand: say so once */
function clHandsSeen(s){
  const me=tkMe();
  for(const p of s.people||[]){
    const up=!!(p.present&&p.state&&p.state.hand),was=!!s.handsSeen[p.uid];
    if(up&&!was&&p.uid!==me&&now()-s.lastSay>1500){s.lastSay=now();clAnnounce(p.name+' raised a hand.');if(!s.panel||s.panel!=='people')toast(p.name+' raised a hand')}
    s.handsSeen[p.uid]=up}}
A.clReactBar=()=>{const s=CL.s;if(!s)return;s.reactOpen=!s.reactOpen;clPaint()};
A.clReact=async el=>{
  const s=CL.s;if(!s)return;const e=el.dataset.e;s.reactOpen=false;clPaint();
  clFly(s,tkMe(),e);
  try{await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/react'),{emoji:e})}catch(x){if(!x||x.code!=='not_on_call')toast((x&&x.message)||'Could not send that.','err')}};
/* a reaction floats up from the sender's picture */
function clFly(s,uid,emoji){
  const tile=s.tiles[uid],reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
  if(!tile||!tile.isConnected)return;
  const el=document.createElement('span');el.className='cl-fly'+(reduce?' still':'');el.textContent=emoji;el.setAttribute('aria-hidden','true');
  if(!reduce)el.style.left=(18+Math.random()*60)+'%';
  tile.appendChild(el);setTimeout(()=>el.remove(),reduce?2200:2600);
  if(uid!==tkMe()&&now()-s.lastSay>1500){s.lastSay=now();clAnnounce(clName(s,uid)+' reacted '+emoji)}}

/* ---------- chat inside the call (kept in the call's record) ---------- */
function clChatMerge(s,m){
  let i=s.msgs.findIndex(x=>x.id===m.id);
  if(i<0&&m.cid)i=s.msgs.findIndex(x=>x.cid===m.cid&&(x.pending||x.failed));
  if(i>=0)s.msgs[i]=m;else s.msgs.push(m);
  s.msgs=s.msgs.filter(x=>!x.pending&&!x.failed).sort((a,b)=>a.id-b.id).concat(s.msgs.filter(x=>x.pending||x.failed));
  if(m.by!==tkMe()&&s.panel!=='chat')s.chatNew=true}
const clChatUnread=s=>s.panel==='chat'?0:s.msgs.filter(m=>!m.pending&&!m.failed&&m.id>s.chatSeen&&m.by!==tkMe()).length;
async function clChatDeliver(s,m){
  try{const j=await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/messages'),{body:m.body,cid:m.cid});s.mafter=Math.max(s.mafter,j.message.id);clChatMerge(s,j.message)}
  catch(e){m.pending=false;m.failed=(e&&e.message)||'Could not send.'}
  clPaint()}
A.clSay=()=>{
  const s=CL.s,ta=$('#clchat');if(!s||!ta)return;const text=ta.value.trim();if(!text)return;
  const cid='c'+clSid();s.msgs.push({id:'p_'+cid,cid,by:tkMe(),name:(db.user&&db.user.name)||'You',body:text,at:now(),pending:true});
  ta.value='';s.chatDraft='';autosize(ta);const b=$('#clsay');if(b)b.disabled=true;
  clChatDeliver(s,s.msgs[s.msgs.length-1]);clPaint()};
A.clSayRetry=el=>{const s=CL.s;if(!s)return;const m=s.msgs.find(x=>x.id===el.dataset.id);if(!m)return;m.failed=null;m.pending=true;clChatDeliver(s,m);clPaint()};
A.clSayDiscard=el=>{const s=CL.s;if(!s)return;s.msgs=s.msgs.filter(x=>x.id!==el.dataset.id);clPaint()};
A.clLower=async el=>{const s=CL.s;if(!s)return;try{await POST(clU(s,'/calls/'+encodeURIComponent(s.id)+'/lower-hand'),{uid:el.dataset.u});const p=(s.people||[]).find(x=>x.uid===el.dataset.u);if(p&&p.state)p.state.hand=false;clPaint()}catch(e){errToast(e)}};
