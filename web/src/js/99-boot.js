/* ================= Aiki: start-up =================
   Served by the Aiki server: sign in and sync. Opened as a plain file: the offline app. */
async function detectServer(){
  if(location.protocol==='file:')return null;
  try{
    const r=await fetch('/api/config',{credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}});
    if(!r.ok)return null;const j=await r.json();return j&&j.server===true?j:null
  }catch(e){return null}}
async function bootServer(cfg){
  SRV.on=true;SRV.cfg=cfg;loadPlansFromConfig();applyAppsConfig();db=serverFresh();Sync.reset();installServerBlobs();
  applyTheme();route=parseHash();
  $('#app').innerHTML=authShell('<p class="ak-muted" role="status">Loading…</p>');
  let me=null;
  try{me=await GET('/api/auth/me')}catch(e){if(e instanceof ApiError&&e.status===0){renderOffline();return}}
  addEventListener('hashchange',()=>{if(SRV.on)handleReturnParams()});
  route=parseHash();
  if(me){
    let inv=null;
    if(route.name==='invite'&&route.params[0]){try{inv={...(await GET('/api/invites/'+encodeURIComponent(route.params[0]))),token:route.params[0]}}catch(e){toast(e.message,'err')}}
    try{await enterApp(me.user,{invite:inv})}catch(e){console.error(e);if(e instanceof ApiError&&e.status===0)renderOffline();else{ui.auth={mode:'login',err:e.message};SRV.ready=false;renderGate()}}
  }else{route=parseHash();ui.auth=ui.auth||{mode:'login'};renderGate()}}
function bootOffline(){
  try{load()}catch(e){console.error(e);fresh()}
  let dirty=false;for(const w of Object.values(db.ws))for(const c of w.chats||[])for(const m of c.msgs||[])if(m.state==='working'){m.state='stopped';(m.steps||[]).forEach(s=>{if(s.state==='run')s.state='fail'});dirty=true}
  if(dirty)save();
  applyTheme();route=parseHash();
  if(db.user.onboarded&&!db.user.signedOut){for(const r of W().routines)if(r.on&&!r.next)r.next=computeNext(r)}
  renderCurrent();
  setTimeout(schedTick,1500)}
async function boot(){
  const cfg=await detectServer();
  if(cfg)await bootServer(cfg);else bootOffline()}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
