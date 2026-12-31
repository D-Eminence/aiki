/* ================= Aiki: sign in, sign up and account screens (server mode) ================= */
document.addEventListener('submit',e=>{const f=e.target&&e.target.closest&&e.target.closest('form[data-submit]');if(!f)return;e.preventDefault();const fn=A[f.dataset.submit];fn&&fn(f)});
const homeLink=()=>SRV.cfg&&SRV.cfg.landing?'<a class="onb-home right" href="/home">← Home page</a>':'';
const authShell=inner=>`<main class="onb" id="main"><div class="onb-card ak-card"><div class="ak-row">${LOGO(40)}<span class="ak-display" style="font-size:28px;line-height:32px">Aiki</span>${homeLink()}</div>${inner}<p class="ak-help" style="margin:var(--space-4) 0 0;text-align:center"><a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a> · <a href="/terms" target="_blank" rel="noopener">Terms of Service</a></p></div></main>`;
const pwField=(id,label,ac,help='')=>field(id,label,`<div class="ak-row"><input id="${id}" name="${id}" type="password" class="ak-input ak-grow" autocomplete="${ac}" spellcheck="false" maxlength="128" required><button type="button" class="ak-btn ak-btn--secondary" data-act="pwShow" data-for="${id}" aria-controls="${id}">Show</button></div>`,help);
A.pwShow=el=>{const i=$('#'+el.dataset.for);if(!i)return;const show=i.type==='password';i.type=show?'text':'password';el.textContent=show?'Hide':'Show'};
const authErr=a=>a.err?`<div class="ak-banner ak-banner--error" role="alert">${ic('alert','ak-ic--sm')}<span>${esc(a.err)}</span></div>`:'';
const authInfo=a=>a.msg?`<div class="ak-banner ak-banner--info" role="status">${ic('info','ak-ic--sm')}<span>${esc(a.msg)}</span></div>`:'';
function setAuth(patch,rerenderNow=true){ui.auth=Object.assign(ui.auth||{mode:'login'},patch);if(rerenderNow)renderAuthGate()}
function busyBtn(f,label){const b=f.querySelector('button[type=submit]');if(b){b.disabled=true;b.dataset.l=b.textContent;b.textContent=label}return ()=>{if(b){b.disabled=false;b.textContent=b.dataset.l}}}

/* "Continue with Google": the server does the whole round trip and returns to #/today, or to #/login?g=<reason> */
const googleOn=()=>!!(SRV.cfg&&SRV.cfg.googleSignin);
const authRule='<hr style="flex:1;border:0;border-top:1px solid var(--border,#d9dbe8);margin:0">';
const googleBlock=inv=>googleOn()?`<div class="ak-row" style="gap:12px;align-items:center" aria-hidden="true">${authRule}<span class="ak-muted" style="font-size:14px">or</span>${authRule}</div><button type="button" class="ak-btn ak-btn--secondary ak-btn--lg" data-act="authGoogle"${inv?` data-inv="${esc(inv.token)}"`:''}>${ic('user','ak-ic--sm')} Continue with Google</button>`:'';
A.authGoogle=el=>{const q=new URLSearchParams({tz:guessTz()});if(el.dataset.inv)q.set('invite',el.dataset.inv);el.disabled=true;el.textContent='Opening Google…';location.assign('/api/auth/google/start?'+q)};

/* which screen to show: the link in the address bar wins (invite, confirm email, reset password) */
async function routeAuth(){
  const k=route.name+'/'+(route.params[0]||'');if(ui.authKey===k)return;ui.authKey=k;
  const tok=route.params[0];
  if(route.name==='invite'&&tok){
    setAuth({mode:'invite',busy:true,err:'',invite:null,token:tok});
    try{const info=await GET('/api/invites/'+encodeURIComponent(tok));setAuth({busy:false,invite:{...info,token:tok},email:info.email})}
    catch(e){setAuth({busy:false,mode:'login',err:e.message||'This invitation is no longer valid.'})}
  }else if(route.name==='reset'&&tok){setAuth({mode:'reset',token:tok,err:'',msg:''})}
  else if(route.name==='verify'&&tok){
    setAuth({mode:'verify',busy:true,err:'',msg:''});
    try{await POST('/api/auth/verify',{token:tok});setAuth({busy:false,mode:'login',msg:'Your email is confirmed. Sign in to continue.'})}
    catch(e){setAuth({busy:false,mode:'verify_failed',err:e.message})}}}

function renderAuthGate(){
  const app=$('#app');if(!app)return;if(typeof closeDrawer==='function')closeDrawer();
  if(!ui.auth)ui.auth={mode:'login'};
  routeAuth();
  const a=ui.auth,signups=SRV.cfg&&SRV.cfg.signups;let body='',title='Sign in';
  if(SRV.authMsg&&a.mode==='login'&&!a.msg){a.msg=SRV.authMsg;SRV.authMsg=''}
  const m=a.mode;
  if(m==='login'||(m==='invite'&&a.invite&&a.invite.hasAccount)){
    const inv=m==='invite'?a.invite:null;
    body=`<div><h1 class="ak-h2" tabindex="-1">${inv?`Join ${esc(inv.workspace)}`:'Welcome back'}</h1><p class="ak-muted" style="margin:6px 0 0">${inv?`${esc(inv.inviter||'Someone')} invited you as ${esc(cap(inv.role))}. Sign in as ${esc(inv.email)} to accept.`:'Sign in to your workspace.'}</p></div>${authInfo(a)}${authErr(a)}
    <form data-submit="authLogin" class="ak-stack" novalidate>${field('au_e','Email',`<input id="au_e" name="email" type="email" class="ak-input" autocomplete="username" inputmode="email" value="${esc(inv?inv.email:a.email||'')}" ${inv?'readonly':''} required ${inv?'':'data-autofocus'}>`)}${pwField('au_p','Password','current-password')}<button type="submit" class="ak-btn ak-btn--lg">${inv?'Sign in and join':'Sign in'}</button></form>
    ${googleBlock(inv)}
    <div class="ak-row" style="flex-wrap:wrap;gap:var(--space-3)"><button type="button" class="linkbtn" data-act="authMode" data-v="forgot">Forgot your password?</button>${signups&&!inv?`<button type="button" class="linkbtn right" data-act="authMode" data-v="signup">Create an account</button>`:''}</div>`}
  else if(m==='signup'||m==='invite'){
    const inv=m==='invite'?a.invite:null;title='Create your account';
    if(m==='invite'&&a.busy)body=`<p class="ak-muted" role="status">Checking your invitation…</p>`;
    else if(!signups&&!inv)body=`<div><h1 class="ak-h2" tabindex="-1">Sign-ups are closed</h1><p class="ak-muted" style="margin:6px 0 0">New accounts are not being accepted right now. If someone invited you, open the link in their invitation.</p></div><button type="button" class="ak-btn ak-btn--secondary" data-act="authMode" data-v="login">Back to sign in</button>`;
    else body=`<div><h1 class="ak-h2" tabindex="-1">${inv?`Join ${esc(inv.workspace)}`:'Say what you need. A helper gets it done.'}</h1><p class="ak-muted" style="margin:6px 0 0">${inv?`${esc(inv.inviter||'Someone')} invited you as ${esc(cap(inv.role))}. Create your account to join.`:'Create your free account. Your work is saved and available from any device.'}</p></div>${authInfo(a)}${authErr(a)}
    <form data-submit="authSignup" class="ak-stack" novalidate>${field('au_n','What should we call you?',`<input id="au_n" name="name" class="ak-input" autocomplete="name" maxlength="80" value="${esc(a.name||'')}" placeholder="Amina Bello" required data-autofocus>`)}${field('au_e','Email',`<input id="au_e" name="email" type="email" class="ak-input" autocomplete="username" inputmode="email" value="${esc(inv?inv.email:a.email||'')}" ${inv?'readonly':''} placeholder="amina@example.com" required>`)}${pwField('au_p','Password','new-password','At least 8 characters. A short phrase you will remember works well.')}<button type="submit" class="ak-btn ak-btn--lg">${inv?'Create account and join':'Create account'}</button></form>
    ${googleBlock(inv)}
    ${inv?'':`<div class="ak-row"><span class="ak-muted" style="font-size:14px">Already have an account?</span><button type="button" class="linkbtn" data-act="authMode" data-v="login">Sign in</button></div>`}`}
  else if(m==='forgot')body=`<div><h1 class="ak-h2" tabindex="-1">Reset your password</h1><p class="ak-muted" style="margin:6px 0 0">Enter your email and we will send you a link to choose a new password.</p></div>${authErr(a)}<form data-submit="authForgot" class="ak-stack" novalidate>${field('au_e','Email',`<input id="au_e" name="email" type="email" class="ak-input" autocomplete="username" inputmode="email" value="${esc(a.email||'')}" required data-autofocus>`)}<button type="submit" class="ak-btn ak-btn--lg">Send reset link</button></form><button type="button" class="linkbtn" style="align-self:flex-start" data-act="authMode" data-v="login">Back to sign in</button>`;
  else if(m==='forgot_sent')body=`<div><h1 class="ak-h2" tabindex="-1">Check your email</h1><p class="ak-muted" style="margin:6px 0 0">If there is an account for <strong>${esc(a.email||'that address')}</strong>, a link to reset the password is on its way. It works for one hour.</p></div>${SRV.cfg&&!SRV.cfg.email?`<div class="ak-banner ak-banner--warn">${ic('info','ak-ic--sm')}<span>This server cannot send email yet, so the link is not delivered. Ask the person who runs Aiki to set up email, or to reset it for you.</span></div>`:''}<button type="button" class="ak-btn ak-btn--secondary" data-act="authMode" data-v="login">Back to sign in</button>`;
  else if(m==='reset')body=`<div><h1 class="ak-h2" tabindex="-1">Choose a new password</h1></div>${authErr(a)}<form data-submit="authReset" class="ak-stack" novalidate>${pwField('au_p','New password','new-password','At least 8 characters.')}<button type="submit" class="ak-btn ak-btn--lg">Save password</button></form>`;
  else if(m==='verify')body=`<p class="ak-muted" role="status">Confirming your email…</p>`;
  else if(m==='verify_failed')body=`<div><h1 class="ak-h2" tabindex="-1">That link did not work</h1><p class="ak-muted" style="margin:6px 0 0">${esc(a.err||'It may have expired.')} Enter your email to get a new code and link.</p></div><form data-submit="authResend" class="ak-stack" novalidate>${field('au_e','Email',`<input id="au_e" name="email" type="email" class="ak-input" autocomplete="username" inputmode="email" required data-autofocus>`)}<button type="submit" class="ak-btn ak-btn--lg">Send a new code</button></form>`;
  else if(m==='verify_pending')body=`<div><h1 class="ak-h2" tabindex="-1">Confirm your email</h1><p class="ak-muted" style="margin:6px 0 0">We sent a 6-digit code to <strong>${esc(a.email||'your email')}</strong>. Type it below. It works for 15 minutes. The email also has a button that confirms in one click.</p></div>${authInfo(a)}${authErr(a)}${SRV.cfg&&!SRV.cfg.email?`<div class="ak-banner ak-banner--warn">${ic('info','ak-ic--sm')}<span>This server cannot send email yet. Ask the person who runs Aiki to set up email.</span></div>`:''}<form data-submit="authVerifyCode" class="ak-stack" novalidate>${field('au_c','6-digit code',`<input id="au_c" name="code" class="ak-input" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]*" maxlength="7" spellcheck="false" style="letter-spacing:6px;font-size:20px" required data-autofocus>`)}<button type="submit" class="ak-btn ak-btn--lg">Confirm</button></form><div class="ak-row" style="flex-wrap:wrap"><button type="button" class="ak-btn ak-btn--secondary" data-act="authResendNow">Send a new code</button><button type="button" class="linkbtn" data-act="authMode" data-v="login">Back to sign in</button></div>`;
  app.innerHTML=authShell(body);document.title=title+' · Aiki';
  const f=$('[data-autofocus]');if(f)f.focus();else{const h=$('h1');h&&h.focus()}}

A.authMode=el=>{ui.auth=Object.assign(ui.auth||{},{mode:el.dataset.v,err:'',msg:'',pw:''});if(['invite','reset','verify'].includes(route.name)){history.replaceState(null,'',location.pathname+'#/');route=parseHash();ui.authKey=''}renderAuthGate()};
function readForm(f){const o={};for(const el of f.elements)if(el.name)o[el.name]=el.value;return o}
function afterAuthRoute(){if(['invite','reset','verify'].includes(route.name)){history.replaceState(null,'',location.pathname+'#/today');route=parseHash();ui.authKey=''}}

A.authLogin=async f=>{
  const v=readForm(f),a=ui.auth;
  if(!validEmail(v.email)){setAuth({err:'That email needs an @ and a dot, like amina@gmail.com.',email:v.email});return}
  if(!v.au_p){setAuth({err:'Enter your password.',email:v.email});return}
  const done=busyBtn(f,'Signing in…');
  try{
    const r=await POST('/api/auth/login',{email:v.email,password:v.au_p});
    await enterApp(r.user,{invite:a.mode==='invite'?a.invite:null})
  }catch(e){done();setAuth({err:e.message,email:v.email,msg:''});if(e.code==='email_unverified')setAuth({mode:'verify_pending',email:v.email,err:'',msg:e.message,pw:v.au_p})}};
A.authSignup=async f=>{
  const v=readForm(f),a=ui.auth,inv=a.mode==='invite'?a.invite:null;
  if(!v.name.trim()){setAuth({err:'Tell us what to call you.',email:v.email,name:v.name});return}
  if(!validEmail(v.email)){setAuth({err:'That email needs an @ and a dot, like amina@gmail.com.',email:v.email,name:v.name});return}
  if((v.au_p||'').length<8){setAuth({err:'Use at least 8 characters for your password.',email:v.email,name:v.name});return}
  const done=busyBtn(f,'Creating your account…');
  try{
    const r=await POST('/api/auth/signup',{name:v.name.trim(),email:v.email,password:v.au_p,tz:guessTz(),invite:inv?inv.token:null});
    if(r.verificationRequired){done();setAuth({mode:'verify_pending',email:v.email,err:'',msg:'',pw:v.au_p});return}
    await enterApp(r.user,{invited:!!inv,fresh:true})
  }catch(e){done();setAuth({err:e.message,email:v.email,name:v.name})}};
A.authForgot=async f=>{
  const v=readForm(f);if(!validEmail(v.email)){setAuth({err:'That email needs an @ and a dot, like amina@gmail.com.',email:v.email});return}
  const done=busyBtn(f,'Sending…');
  try{await POST('/api/auth/forgot',{email:v.email});setAuth({mode:'forgot_sent',email:v.email,err:''})}catch(e){done();setAuth({err:e.message,email:v.email})}};
A.authReset=async f=>{
  const v=readForm(f),a=ui.auth;if((v.au_p||'').length<8){setAuth({err:'Use at least 8 characters for your password.'});return}
  const done=busyBtn(f,'Saving…');
  try{await POST('/api/auth/reset',{token:a.token,password:v.au_p});
    try{await POST('/api/auth/logout',{});if(typeof markIn==='function')markIn(false)}catch(_){}   // whoever was signed in here, start again with the new password
    history.replaceState(null,'',location.pathname+'#/');route=parseHash();ui.authKey='';setAuth({mode:'login',err:'',msg:'Your password is changed. Sign in with the new one.'})}
  catch(e){done();setAuth({err:e.message})}};
A.authResend=async f=>{const v=readForm(f);const done=busyBtn(f,'Sending…');try{await POST('/api/auth/resend',{email:v.email});setAuth({mode:'verify_pending',email:v.email,err:'',msg:'If that account needs confirming, a new code and link are on their way.'})}catch(e){done();setAuth({err:e.message})}};
A.authResendNow=async()=>{try{await POST('/api/auth/resend',{email:ui.auth.email});setAuth({msg:'A new code is on its way. Use the newest email.',err:''})}catch(e){setAuth({err:e.message,msg:''})}};
/* the 6-digit code from the confirmation email. The password they just typed is kept in memory only so we can sign them in right after */
A.authVerifyCode=async f=>{
  const v=readForm(f),a=ui.auth,code=(v.code||'').replace(/\s+/g,'');
  if(!/^\d{6}$/.test(code)){setAuth({err:'The code has 6 digits. Check the email and try again.',msg:''});return}
  busyBtn(f,'Checking…');
  try{
    await POST('/api/auth/verify-code',{email:a.email,code});
    const pw=a.pw;a.pw='';
    if(pw){try{const r=await POST('/api/auth/login',{email:a.email,password:pw});await enterApp(r.user,{fresh:true});return}catch(e){}}
    setAuth({mode:'login',err:'',msg:'Your email is confirmed. Sign in to continue.',email:a.email})
  }catch(e){setAuth({err:e.message,msg:''})}};

/* ---------- signing out ---------- */
async function serverSignOut(){
  let pending=0;try{await Sync.flush()}catch(e){}try{pending=Sync.pendingCount()}catch(e){}
  const go=async()=>{
    Sync.stop();try{await pushLeave()}catch(e){}try{await POST('/api/auth/logout',{})}catch(e){if(e instanceof ApiError&&e.status===0){try{localStorage.setItem('aiki.logout','1')}catch(_){}}}
    try{localStorage.removeItem(Sync.cacheKey())}catch(e){}
    Sync.dropCopy();SRV.fromCopy=false;
    markIn(false);
    SRV.ready=false;SRV.user=null;db=serverFresh();Sync.reset();ui.auth={mode:'login'};ui.authKey='';ui.chatId=null;
    history.replaceState(null,'',location.pathname+'#/');route=parseHash();renderGate()};
  if(pending)confirmDlg({title:'Sign out with unsent changes?',text:`${plural(pending,'change')} could not be sent to the server yet because you seem to be offline. If you sign out now they are lost.`,label:'Sign out anyway',danger:true,fn:go});
  else go()}
