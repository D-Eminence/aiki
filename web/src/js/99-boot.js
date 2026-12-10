/* ================= Aiki: start-up =================
   Served by the Aiki server: sign in and sync. Opened as a plain file: the offline app. */
async function detectServer(){
  if(location.protocol==='file:')return null;
  try{
    const r=await fetch('/api/config',{credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}});
    if(!r.ok)return null;const j=await r.json();
    if(j&&j.server===true){try{localStorage.setItem('aiki.off.cfg',JSON.stringify(j))}catch(e){}return j}
    return null
  }catch(e){
    /* no connection: reuse the settings this device saw last time, so the installed app opens instead of the plain offline app */
    try{const c=JSON.parse(localStorage.getItem('aiki.off.cfg')||'null');if(c&&c.server===true)return c}catch(_){}
    return null}}
async function bootServer(cfg){
  SRV.on=true;SRV.cfg=cfg;loadPlansFromConfig();applyAppsConfig();db=serverFresh();Sync.reset();installServerBlobs();
  applyTheme();route=parseHash();
  $('#app').innerHTML=authShell('<p class="ak-muted" role="status">Loading…</p>');
  PWA.start();
  /* a sign-out made while offline could not reach the server: finish it now */
  try{if(localStorage.getItem('aiki.logout')){await POST('/api/auth/logout',{});localStorage.removeItem('aiki.logout')}}catch(e){if(!(e instanceof ApiError&&e.status===0))try{localStorage.removeItem('aiki.logout')}catch(_){}}
  let me=null;
  try{me=await GET('/api/auth/me')}catch(e){if(e instanceof ApiError&&e.status===0){if(!(await bootFromCopy()))renderOffline();return}}
  addEventListener('hashchange',()=>{if(SRV.on)handleReturnParams()});
  route=parseHash();
  /* coming back from "Continue with Google": the server put the result in the address (?g=reason, ?joined=workspace, ?gnote=...) */
  const gerr=route.q.get('g'),joined=route.q.get('joined'),gnote=route.q.get('gnote');
  if(gerr||joined||gnote){history.replaceState(null,'',location.pathname+(me?'#/today':'#/'));route=parseHash()}
  if(me&&joined){try{localStorage.setItem('aiki.cur.'+me.user.id,joined)}catch(e){}}
  if(me){
    let inv=null;
    if(route.name==='invite'&&route.params[0]){try{inv={...(await GET('/api/invites/'+encodeURIComponent(route.params[0]))),token:route.params[0]}}catch(e){toast(e.message,'err')}}
    try{
      await enterApp(me.user,{invite:inv});
      if(joined)toast('You joined the workspace.');
      if(gnote==='takeover')toast('You are signed in with Google. The old password on this account was turned off. Use "Forgot your password?" if you want one again.');
      if(gerr&&gerr!=='state')toast(GERR[gerr]||'Google sign-in did not finish.','err')   // "state" while signed in is only an old link replayed by the Back button
    }catch(e){console.error(e);if(e instanceof ApiError&&e.status===0){if(!(await bootFromCopy()))renderOffline()}else{ui.auth={mode:'login',err:e.message};SRV.ready=false;renderGate()}}
  }else{route=parseHash();ui.auth=ui.auth||{mode:'login'};if(gerr)ui.auth.err=GERR[gerr]||'Google sign-in did not finish.';renderGate()}}
const GERR={off:'Google sign-in is not available right now.',busy:'Too many tries. Wait a minute and try again.',state:'That Google sign-in link expired, was already used, or was opened in a different browser. Press Continue with Google to try again.',denied:'Google sign-in was cancelled.',failed:'Google could not finish signing you in. Try again in a moment.',unverified:'Google says that email address is not confirmed, so it cannot be used here.',closed:'New sign-ups are closed right now. If someone invited you, open the link in their invitation.',disabled:'This account is turned off.',other:'That email is already linked to a different Google account.',invite:'This invitation is no longer valid.',invite_email:'That invitation was sent to a different email address than the Google account you picked.'};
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
