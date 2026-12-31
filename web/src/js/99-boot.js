/* ================= Aiki: start-up =================
   Served by the Aiki server: sign in and sync. Opened as a plain file: the offline app. */
/* The id of this copy of the app, filled in when it is built. The server reports the id of the newest copy, so a page that was
   opened (or kept by the offline copy) before a deploy can say so and offer a refresh. */
const BUILD_ID='__BUILD__',BN={shown:false,timer:null};
A.reloadApp=async()=>{try{if(window.caches)for(const k of await caches.keys())if(k.startsWith('aiki-'))await caches.delete(k)}catch(e){}location.reload()};
A.newVerHide=()=>{const b=$('#newver');b&&b.remove()};
function buildNotice(){
  if(BN.shown||$('#newver'))return;BN.shown=true;
  const b=document.createElement('div');b.id='newver';b.className='newver';b.setAttribute('role','status');
  b.innerHTML=`<span>A newer version of Aiki is ready.</span><button type="button" class="ak-btn ak-btn--sm" data-act="reloadApp">Refresh</button><button type="button" class="iconbtn" data-act="newVerHide" aria-label="Not now">${ic('x')}</button>`;
  document.body.appendChild(b)}
async function buildCheck(){
  if(!/^[0-9a-f]{12}$/.test(BUILD_ID)||BN.shown)return;
  try{const r=await fetch('/api/config',{cache:'no-store',headers:{'X-Requested-With':'aiki-web'}});if(!r.ok)return;const j=await r.json();
    if(j&&j.build&&j.build!==BUILD_ID)buildNotice()}catch(e){}}
function buildWatch(){
  buildCheck();
  if(!BN.timer){BN.timer=setInterval(()=>{if(!document.hidden)buildCheck()},300000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)buildCheck()})}}
/* Start-up used to ask one thing at a time: "is there a server?", then "who is signed in?", then "give me the workspace". On a slow connection each step
   waits a full round trip for the one before it. The three questions do not depend on each other for a returning person (this device remembers
   which workspace was open), so they are asked together, quietly. The real steps below use the answers when they came back fine and ask again the
   normal way when they did not, so nothing about signing in, expired sessions or other accounts on the same device changes. */
const EARLY={me:null,snap:null,wid:''};
function earlyStart(){
  if(location.protocol==='file:'||typeof fetch!=='function')return;
  try{
    if(localStorage.getItem('aiki.logout'))return;
    const ask=p=>fetch(p,{credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}}).then(r=>r.ok?r.json():null).catch(()=>null);
    EARLY.me=ask('/api/auth/me');
    const wid=localStorage.getItem('aiki.lastws'),h=location.hash||'';
    if(wid&&/^[\w-]{1,64}$/.test(wid)&&!/^#\/(meet|invite)\//.test(h)){EARLY.wid=wid;EARLY.snap=ask('/api/w/'+encodeURIComponent(wid)+'/snapshot')}
  }catch(e){EARLY.me=EARLY.snap=null}}
async function detectServer(){
  if(location.protocol==='file:')return null;
  window.__bootStep='the Aiki server';
  try{
    /* a returning device has the settings it saw last time, so it does not wait long for new ones */
    let stop=null,signal;
    if(typeof AbortController==='function'&&localStorage.getItem('aiki.off.cfg')){const a=new AbortController();signal=a.signal;stop=setTimeout(()=>a.abort(),6000)}
    const r=await fetch('/api/config',{credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'},signal});clearTimeout(stop);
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
  $('#app').innerHTML=authShell('<p class="ak-muted" role="status" data-boot-wait>Loading…</p>');window.__bootStep='your sign-in and workspace';
  PWA.start();
  /* a sign-out made while offline could not reach the server: finish it now */
  try{if(localStorage.getItem('aiki.logout')){await POST('/api/auth/logout',{});localStorage.removeItem('aiki.logout')}}catch(e){if(!(e instanceof ApiError&&e.status===0))try{localStorage.removeItem('aiki.logout')}catch(_){}}
  let me=null;
  try{me=(EARLY.me&&await EARLY.me)||await GET('/api/auth/me');EARLY.me=null}catch(e){EARLY.me=null;if(e instanceof ApiError&&e.status===0){if(!(await bootFromCopy()))renderOffline();return}}
  addEventListener('hashchange',()=>{if(SRV.on)handleReturnParams()});
  route=parseHash();
  /* someone outside the workspace opening the link from a meeting invitation: name and PIN, no account */
  if(route.name==='meet'&&route.params[0]){await bootGuest(route.params[0]);return}
  /* coming back from "Continue with Google": the server put the result in the address (?g=reason, ?joined=workspace, ?gnote=...) */
  const gerr=route.q.get('g'),joined=route.q.get('joined'),gnote=route.q.get('gnote');
  if(gerr||joined||gnote){history.replaceState(null,'',location.pathname+(me?'#/today':'#/'));route=parseHash()}
  if(me&&joined){try{localStorage.setItem('aiki.cur.'+me.user.id,joined)}catch(e){}}
  /* a "choose a new password" link comes first, even on a device that is already signed in: opening the app would lose the link */
  if(route.name==='reset'&&route.params[0]){ui.auth={mode:'login'};ui.authKey='';SRV.ready=false;renderGate();return}
  if(me&&route.name==='verify'&&route.params[0]){try{await POST('/api/auth/verify',{token:route.params[0]});me.user.emailVerified=true;toast('Your email is confirmed.')}catch(e){toast(e.message,'err')}}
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
/* A device that has signed in before does not wait for the server to show its own work: the saved copy is drawn at once and
   checked behind it (confirmSaved). Links that carry something to act on (an invitation, a reset, Google's answer) and a
   sign-out still to be sent go the normal way. */
async function quickStart(){
  if(location.protocol==='file:'||typeof indexedDB==='undefined')return false;
  try{
    if(localStorage.getItem('aiki.logout'))return false;
    const cfg=JSON.parse(localStorage.getItem('aiki.off.cfg')||'null');
    if(!cfg||cfg.server!==true||cfg.pwa===false)return false;
    if(/^#\/(meet|invite|reset|verify)\b/.test(location.hash||'')||/[?&](g|joined|gnote)=/.test(location.search+location.hash))return false;
    window.__bootStep='the copy saved on this device';
    const c=await Promise.race([Sync.loadCopy(),new Promise(r=>setTimeout(()=>r(null),2500))]);
    if(!c||!c.user.onboarded)return false;
    const pref=localStorage.getItem('aiki.cur.'+c.user.id);if(pref&&pref!==c.wid)return false;
    SRV.on=true;SRV.cfg=cfg;loadPlansFromConfig();applyAppsConfig();db=serverFresh();Sync.reset();installServerBlobs();
    applyTheme();route=parseHash();SRV.checking=true;
    EARLY.me=fetch('/api/auth/me',{credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}}).then(r=>r.ok?r.json():null).catch(()=>null);
    await bootFromCopy(c);
    addEventListener('hashchange',()=>{if(SRV.on)handleReturnParams()});
    PWA.start();confirmSaved();
    detectServer().then(f=>{if(f&&SRV.on){SRV.cfg=f;loadPlansFromConfig();applyAppsConfig();PWA.start()}});
    return true
  }catch(e){console.error(e);SRV.checking=false;EARLY.me=null;return false}}
async function boot(){
  if(await quickStart()){buildWatch();return}
  earlyStart();
  const cfg=await detectServer();
  if(cfg)await bootServer(cfg);else bootOffline();
  if(cfg)buildWatch()}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
