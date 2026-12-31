/* ================= Aiki: UI primitives, router, shell, palette ================= */
const A={}, IN={}, CH={}, V={}, DR={}, ui={drawer:null,todoView:'board',todoFilter:{q:'',pri:'',who:''},fileFilter:'all',appTab:'personal',appCat:'All',appQ:'',inboxFilter:'all',settingsTab:'profile',draft:'',attach:[]};
const NAV=[['today','Today','home'],['chat','Chat','chat'],['talk','Team chat','chats'],['calls','Calls','phone'],['todos','To-dos','todo'],['files','Files','files'],['inbox','Inbox','inbox'],['routines','Routines','bolt'],['applications','Applications','send'],['helpers','Helpers','helper'],['abilities','Abilities','book'],['apps','Apps','plug'],['spaces','Spaces','users'],['polls','Polls','poll'],['docs','Documents','library'],['members','Members','team'],['policies','Policies','shield']];
/* Scores and Policies are for teams on the server: the single-person offline app has no use for them */
/* Whoever runs Aiki can switch parts of it off. The server refuses them; here the menus stay as they are and opening such a part only
   says it is unavailable, so nothing tells the person whether it was switched off for them or for everybody. */
const VIEW_PART={chat:'ai',helpers:'ai',abilities:'ai',talk:'talk',calls:'calls',todos:'todos',files:'files',routines:'routines',applications:'applications',apps:'connections',polls:'polls',docs:'docs',policies:'policies'};
const shutView=id=>!!(SRV.on&&SRV.user&&(SRV.user.off||[]).includes(VIEW_PART[id]));
const adminLink=()=>SRV.on&&SRV.user&&SRV.user.admin?`<a class="ak-nav" href="/admin">${ic('shield')}<span>Admin</span></a>`:'';
const navItems=()=>NAV.filter(n=>SRV.on||!['members','policies','polls','docs','talk','calls','applications'].includes(n[0]));
const go=p=>{if(location.hash==='#'+p)renderCurrent();else location.hash='#'+p};

/* ---------- toast ---------- */
function toast(msg,kind='',act){const box=$('#toasts');if(!box)return;const t=document.createElement('div');t.className='toast'+(kind==='err'?' err':'');t.innerHTML=`<span>${esc(msg)}</span>${act?`<button type="button">${esc(act.label)}</button>`:''}`;if(act)t.querySelector('button').onclick=()=>{act.fn();t.remove()};box.appendChild(t);while(box.children.length>3)box.firstChild.remove();setTimeout(()=>t.remove(),act?7000:4200)}

/* ---------- overlay / dialog ---------- */
const stack=[];
const FOCUSABLE='a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
function overlay(inner,o={}){
  const prev=document.activeElement,ov=document.createElement('div');ov.className='overlay'+(o.cls?' '+o.cls:'');ov.innerHTML=inner;$('#layer').appendChild(ov);
  const ctl={el:ov,close(){const i=stack.indexOf(ctl);if(i>-1)stack.splice(i,1);ov.remove();if(prev&&prev.focus&&document.contains(prev))try{prev.focus({preventScroll:true})}catch(e){};o.onClose&&o.onClose()},$:s=>ov.querySelector(s),$$:s=>[...ov.querySelectorAll(s)]};
  ov.addEventListener('mousedown',e=>{if(e.target===ov&&!o.sticky)ctl.close()});
  ov.addEventListener('click',e=>{if(e.target.closest('[data-dclose]'))ctl.close()});
  stack.push(ctl);const first=ov.querySelector(o.focus||'[data-autofocus]')||ov.querySelector('input:not([type=hidden]),textarea,select')||ov.querySelector('.ak-dialog button:not(.dlg-x)')||ov.querySelector(FOCUSABLE);first&&setTimeout(()=>first.focus({preventScroll:true}),30);return ctl}
function dialog(o){
  const acts=(o.actions||[]).map((a,i)=>`<button type="button" class="ak-btn ${a.kind==='primary'||!a.kind?'':'ak-btn--'+(a.kind==='danger'?'danger':a.kind)}" data-dact="${i}"${a.id?` id="${a.id}"`:''}>${esc(a.label)}</button>`).join('');
  const ctl=overlay(`<div class="ak-dialog${o.wide?' wide':''}" role="dialog" aria-modal="true" aria-labelledby="dlgt"><button type="button" class="iconbtn dlg-x" data-dclose aria-label="Close">${ic('x')}</button><div><h2 class="dlg-title" id="dlgt">${esc(o.title||'')}</h2>${o.sub?`<p class="dlg-sub">${esc(o.sub)}</p>`:''}</div><div class="dlg-body ak-stack">${o.body||''}</div>${acts?`<footer>${acts}</footer>`:''}</div>`,{cls:o.cls,sticky:o.sticky,onClose:o.onClose});
  ctl.el.addEventListener('click',async e=>{const b=e.target.closest('[data-dact]');if(!b)return;const a=o.actions[+b.dataset.dact];const r=a.fn?await a.fn(ctl):undefined;if(r!==false&&a.close!==false)ctl.close()});
  ctl.el.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('input:not([type=checkbox]):not([type=radio]):not([type=file])')&&!e.isComposing){const p=ctl.el.querySelector('[data-dact].primary-act')||ctl.el.querySelector('footer .ak-btn:not(.ak-btn--ghost):not(.ak-btn--secondary):not(.ak-btn--danger)');if(p){e.preventDefault();p.click()}}});
  ctl.val=n=>{const e=ctl.el.querySelector(`[name="${n}"]`);return e?(e.type==='checkbox'?e.checked:e.value):''};
  return ctl}
function confirmDlg({title,text,label='Confirm',danger,fn}){return dialog({title,body:`<p style="margin:0">${esc(text)}</p>`,actions:[{label:'Cancel',kind:'ghost'},{label,kind:danger?'danger':'primary',fn}]})}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){if(popEl){closePop();e.preventDefault();return}const t=stack[stack.length-1];if(t){t.close();e.preventDefault();return}if(ui.drawer){closeDrawer();return}}
  if(e.key==='Tab'){const t=stack[stack.length-1];if(!t)return;const f=[...t.el.querySelectorAll(FOCUSABLE)].filter(x=>x.offsetParent!==null);if(!f.length)return;const a=f[0],z=f[f.length-1];if(e.shiftKey&&document.activeElement===a){z.focus();e.preventDefault()}else if(!e.shiftKey&&document.activeElement===z){a.focus();e.preventDefault()}}
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();openPalette()}
  else if(e.key==='/'&&!e.metaKey&&!e.ctrlKey&&!e.altKey&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)&&!document.activeElement.isContentEditable&&!stack.length&&db&&!gated()){e.preventDefault();openPalette()}
});

/* ---------- popovers / menus ---------- */
let popEl=null,popFns=[];
function closePop(){if(!popEl)return;popEl.scrim.remove();popEl.el.remove();const a=popEl.anchor;popEl=null;if(a&&document.contains(a))try{a.focus({preventScroll:true})}catch(e){}}
function pop(anchor,html,o={}){closePop();const scrim=document.createElement('div');scrim.className='pop-scrim';const el=document.createElement('div');el.className='pop';el.innerHTML=html;$('#layer').append(scrim,el);popEl={el,scrim,anchor};scrim.onclick=closePop;
  const r=anchor.getBoundingClientRect(),w=el.offsetWidth,h=el.offsetHeight,vw=innerWidth,vh=innerHeight;let left=o.align==='right'?r.right-w:r.left;left=clamp(left,8,vw-w-8);let top=r.bottom+6;if(top+h>vh-8)top=Math.max(8,r.top-h-6);el.style.left=left+'px';el.style.top=top+'px';
  const f=el.querySelector('[data-mi],button,a,input');f&&setTimeout(()=>f.focus({preventScroll:true}),10);return el}
function popMenu(anchor,items,o={}){popFns=items;return pop(anchor,`<div class="ak-menu" role="menu">${items.map((it,i)=>it.sep?'<hr>':it.head?`<div class="ak-overline" style="padding:4px 12px 0">${esc(it.head)}</div>`:`<button type="button" class="ak-menuitem${it.danger?' danger':''}" role="menuitem${it.checked!=null?'radio':''}"${it.checked!=null?` aria-checked="${it.checked}"`:''} data-mi="${i}">${it.icon?ic(it.icon,'ak-ic--sm'):it.checked?ic('check','ak-ic--sm'):''}<span class="grow">${esc(it.label)}</span>${it.badge?`<span class="ak-chip ak-chip--count wsb" aria-label="${it.badge} waiting">${it.badge>99?'99+':it.badge}</span>`:''}</button>`).join('')}</div>`,o)}
document.addEventListener('keydown',e=>{if(!popEl||!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;const items=[...popEl.el.querySelectorAll('[data-mi],.ak-menu button,.ak-menu a')];if(!items.length)return;const i=items.indexOf(document.activeElement);let n=e.key==='ArrowDown'?i+1:e.key==='ArrowUp'?i-1:e.key==='Home'?0:items.length-1;n=(n+items.length)%items.length;items[n].focus();e.preventDefault()});

/* ---------- drawer ---------- */
function openDrawer(type,id){ui.drawer={type,id};renderDrawer(true)}
function closeDrawer(){ui.drawer=null;$('#drawer-root')?.remove()}
function renderDrawer(force){
  let root=$('#drawer-root');
  if(!ui.drawer){root&&root.remove();return}
  const spec=DR[ui.drawer.type]&&DR[ui.drawer.type](ui.drawer);if(!spec){closeDrawer();return}
  if(root&&!force&&root.contains(document.activeElement)&&/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))return;
  const html=`<div class="drawer-scrim" data-act="drawerClose"></div><div class="drawer" role="dialog" aria-modal="false" aria-label="${esc(spec.label||'Details')}"><header>${spec.head}<button type="button" class="iconbtn right" data-act="drawerClose" aria-label="Close">${ic('x')}</button></header><div class="body">${spec.body}</div>${spec.foot?`<footer>${spec.foot}</footer>`:''}</div>`;
  if(!root){root=document.createElement('div');root.id='drawer-root';$('#layer').appendChild(root);root.innerHTML=html;const f=root.querySelector('[data-autofocus]');f&&setTimeout(()=>f.focus({preventScroll:true}),40)}
  else{const st=root.querySelector('.body')?.scrollTop||0;const ae=document.activeElement;const key=ae&&ae.id&&root.contains(ae)?ae.id:null;root.innerHTML=html;const b=root.querySelector('.body');if(b)b.scrollTop=st;if(key){const n=document.getElementById(key);n&&n.focus({preventScroll:true})}}
}
A.drawerClose=()=>closeDrawer();

/* ---------- events (delegation) ---------- */
document.addEventListener('click',e=>{const a=e.target.closest('a.skip');if(!a)return;e.preventDefault();const m=$('#main');if(m){m.setAttribute('tabindex','-1');m.focus({preventScroll:false})}});
document.addEventListener('click',e=>{
  const mi=e.target.closest('[data-mi]');if(mi&&popEl){const it=popFns[+mi.dataset.mi];closePop();it&&it.fn&&it.fn();return}
  const el=e.target.closest('[data-act]');if(!el||el.disabled||el.getAttribute('aria-disabled')==='true')return;const f=A[el.dataset.act];if(!f)return;
  if(el.tagName==='A'&&el.getAttribute('href')==='#')e.preventDefault();
  if(popEl&&popEl.el.contains(el)&&el.dataset.keep===undefined)closePop();
  try{const r=f(el,e);if(r&&typeof r.then==='function')r.catch(x=>actFail(x,el))}catch(x){actFail(x,el)}});
/* a button that throws must never look dead: say so, and keep the cause in the console for a bug report */
function actFail(x,el){try{console.error('Aiki: the "'+((el&&el.dataset&&el.dataset.act)||'?')+'" button failed',x)}catch(_){}toast('That did not open. Reload the page once and try again. If it keeps happening, tell us which button it was.','err')}
document.addEventListener('input',e=>{const el=e.target.closest('[data-in]');if(el&&IN[el.dataset.in])IN[el.dataset.in](el,e)});
document.addEventListener('change',e=>{const el=e.target.closest('[data-ch]');if(el&&CH[el.dataset.ch])CH[el.dataset.ch](el,e)});
document.addEventListener('keydown',e=>{const el=e.target.closest('[data-key]');if(el&&KEY_H[el.dataset.key])KEY_H[el.dataset.key](el,e)});
const KEY_H={};
let pendingRender=false;
document.addEventListener('focusout',()=>{if(pendingRender){setTimeout(()=>{if(!isTyping()){pendingRender=false;renderCurrent()}},0)}});
const isTyping=()=>{const a=document.activeElement;return a&&/INPUT|TEXTAREA|SELECT/.test(a.tagName)&&$('#main')&&$('#main').contains(a)&&!a.closest('[data-force]')};
function bgRerender(){refreshChrome();if(isTyping()){pendingRender=true;return}rerender()}

/* ---------- theme ---------- */
function themePref(){try{return localStorage.getItem('aiki.theme')||'system'}catch(e){return 'system'}}
function applyTheme(){const p=themePref();document.documentElement.setAttribute('data-theme',p==='system'?(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):p);const m=document.querySelector('meta[name=theme-color]');if(m)m.content=getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()||'#3340A3'}
function setTheme(p){try{localStorage.setItem('aiki.theme',p)}catch(e){}applyTheme()}
matchMedia('(prefers-color-scheme: dark)').addEventListener&&matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(themePref()==='system')applyTheme()});
A.theme=el=>{setTheme(el.dataset.v);$$('[data-act=theme]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.v===el.dataset.v)))};
const themeSeg=()=>`<div class="ak-seg" role="group" aria-label="Theme" style="width:100%">${[['system','System'],['light','Light'],['dark','Dark']].map(([v,l])=>`<button type="button" data-act="theme" data-v="${v}" data-keep style="flex:1" aria-pressed="${themePref()===v}">${l}</button>`).join('')}</div>`;

/* ---------- router ---------- */
let route={name:'',params:[],q:new URLSearchParams()},lastKey='';
function parseHash(){const h=location.hash.replace(/^#\/?/,'');const [p,q]=h.split('?');const parts=p.split('/').filter(Boolean).map(decodeURIComponent);if(parts[0]==='scores')parts.splice(0,1,'members','scores');return {name:parts[0]||'today',params:parts.slice(1),q:new URLSearchParams(q||'')}}
function onRoute(){if(typeof GU!=='undefined'&&GU.on)return;route=parseHash();closePop();if(route.name!=='chat')ui.helperId=null;if(ui.drawer&&!(ui.drawer.type==='member'?route.name==='members':route.name==='todos'||route.name==='spaces'))closeDrawer();renderCurrent(true)}
addEventListener('hashchange',onRoute);

/* ---------- shell ---------- */
let navCache='',tabCache='',topCache='';
function renderShell(){
  $('#app').innerHTML=`<div class="app"><aside class="ak-sidebar" aria-label="Main"><div class="sidebar-top" id="sbtop"></div><button type="button" class="navsearch" data-act="palette" aria-label="Search or jump to">${ic('search')}<span>Search</span><kbd>Ctrl K</kbd></button><nav id="navlinks" aria-label="Pages"></nav><div id="needsok"></div><div style="flex:1"></div><button type="button" class="ak-usercard" data-act="acctMenu" id="usercard" aria-haspopup="menu"></button></aside><main id="main" class="main" tabindex="-1"></main><nav class="ak-tabbar" id="tabbar" aria-label="Main"></nav></div>`;navCache=tabCache=topCache=''}
function refreshChrome(){
  if(!$('.app'))return;const ws=W(),cur=route.name;
  const top=`<button type="button" class="ak-ws" data-act="wsMenu" aria-haspopup="menu" aria-label="Workspace: ${esc(ws.name)}">${LOGO()}<span class="nm">${esc(ws.name)}</span>${wsOthersChip()}${ic('chev','ak-ic--sm')}</button>`;if(top!==topCache){$('#sbtop').innerHTML=top;topCache=top}
  const open=shutView('todos')?0:openTodos().length,unread=unreadCount();
  const nav=navItems().map(([id,l,i])=>`<a class="ak-nav" href="#/${id}"${cur===id?' aria-current="page"':''}>${ic(i)}<span>${l}</span>${id==='todos'&&open?`<span class="ak-chip ak-chip--count" aria-label="${open} open">${open}</span>`:''}${id==='policies'&&policiesToAgree().length?`<span class="ak-chip ak-chip--count" aria-label="${policiesToAgree().length} to agree to">${policiesToAgree().length}</span>`:''}${id==='spaces'?wsOthersChip():''}${id==='polls'&&pollsToVote().length?`<span class="ak-chip ak-chip--count" aria-label="${pollsToVote().length} to vote on">${pollsToVote().length}</span>`:''}${id==='calls'&&clMeta().live.filter(c=>!c.on).length?`<span class="ak-chip ak-chip--count" aria-label="${clMeta().live.filter(c=>!c.on).length} calls going on">${clMeta().live.filter(c=>!c.on).length}</span>`:''}${id==='talk'&&tkUnread()?`<span class="ak-chip ak-chip--count" aria-label="${tkUnread()} unread">${tkUnread()>99?'99+':tkUnread()}</span>`:''}${id==='inbox'&&unread?`<span class="ak-chip ak-chip--count" aria-label="${unread} unread">${unread}</span>`:''}</a>`).join('')+adminLink();
  if(nav!==navCache){$('#navlinks').innerHTML=nav;navCache=nav}
  const pa=pendingApprovals().length;$('#needsok').innerHTML=(SRV.on&&!SRV.online?`<div class="needs-ok" role="status">${ic('wifi','ak-ic--sm')}Offline. Changes are kept here and sync when you are back.</div>`:'')+(pa?`<a class="needs-ok" href="#/inbox">${ic('alert','ak-ic--sm')}${plural(pa,'thing')} need${pa===1?'s':''} your OK</a>`:'')+teamStrip();attPaintStrip();
  $('#usercard').innerHTML=`<span class="ak-avatar">${esc(initials(db.user.name))}</span><span class="grow clip">${esc(db.user.name||'You')}</span>${ic('chev','ak-ic--sm')}`;
  const tabs=[['today','Today','home'],['chat','Chat','chat'],['todos','To-dos','todo'],['files','Files','files']];const more=!tabs.some(t=>t[0]===cur);
  const tb=tabs.map(([id,l,i])=>`<a class="ak-tab" href="#/${id}"${cur===id?' aria-current="page"':''}>${ic(i)}${l}${id==='todos'&&open?`<span class="ak-chip ak-chip--count">${open}</span>`:''}</a>`).join('')+`<button type="button" class="ak-tab" data-act="moreSheet"${more?' aria-current="page"':''}>${ic('more')}More${(unread+pa+policiesToAgree().length+pollsToVote().length+wsBadgeOthers())?`<span class="ak-chip ak-chip--count">${unread+pa+policiesToAgree().length+pollsToVote().length+wsBadgeOthers()}</span>`:''}</button>`;
  if(tb!==tabCache){$('#tabbar').innerHTML=tb;tabCache=tb}
  if(typeof clFloat==='function')clFloat();
}
/* true while the sign-in or welcome screens should show instead of the app */
const gated=()=>SRV.on?(!SRV.ready||!db.user.onboarded):(!db.user.onboarded||db.user.signedOut);
function renderCurrent(routeChanged){
  if(gated()){renderGate();return}
  if(!$('.app'))renderShell();
  refreshChrome();
  const main=$('#main'),v=V[route.name]||V.chat,key=route.name+'/'+route.params.join('/');
  const same=key===lastKey&&!routeChanged;lastKey=key;
  const ae=document.activeElement,fk=ae&&main.contains(ae)&&ae.dataset&&ae.dataset.act?{act:ae.dataset.act,id:ae.dataset.id,v:ae.dataset.v}:null;
  const st=main.scrollTop;main.classList.toggle('fixed',!!v.fixed);
  try{if(shutView(route.name))main.innerHTML=`<div class="page">${empty('alert','Unavailable','This service is unavailable right now.','<a class="ak-btn ak-btn--secondary" href="#/today">Go to Today</a>')}</div>`;else v.render(main,route)}catch(err){console.error(err);main.innerHTML=`<div class="page"><div class="ak-banner ak-banner--error">${ic('alert','ak-ic--sm')}Something went wrong showing this page. <button class="ak-btn ak-btn--secondary ak-btn--sm" data-act="reload">Reload</button></div></div>`}
  if(fk){const sel=`[data-act="${fk.act}"]`+(fk.id!=null?`[data-id="${CSS.escape(fk.id)}"]`:'')+(fk.v!=null?`[data-v="${CSS.escape(fk.v)}"]`:'');const n=main.querySelector(sel);n&&n.focus({preventScroll:true})}
  if(same&&!v.fixed)main.scrollTop=st;else if(!same){main.scrollTop=0;if(routeChanged&&!stack.length&&!(ae&&ae.closest&&ae.closest('.pop'))){const h=main.querySelector('h1');if(h){h.setAttribute('tabindex','-1');h.focus({preventScroll:true})}}}
  renderDrawer();
  document.title=(v.title?v.title(route)+' · ':'')+'Aiki'}
A.reload=()=>location.reload();
const pageHead=(title,sub,actions='')=>`<div class="pagehead"><div><h1>${esc(title)}</h1>${sub?`<p class="sub">${sub}</p>`:''}</div>${actions?`<div class="actions">${actions}</div>`:''}</div>`;
const empty=(icon,title,text,btn='')=>`<div class="ak-empty"><div class="badge">${ic(icon,'ak-ic--lg')}</div><h2 class="ak-h3">${esc(title)}</h2><p>${text}</p>${btn}</div>`;

/* ---------- account + workspace menus, more sheet ---------- */
A.acctMenu=el=>{pop(el,`<div class="ak-menu" role="menu"><div class="ak-row" style="padding:4px"><span class="ak-avatar ak-avatar--lg">${esc(initials(db.user.name))}</span><div class="ak-grow"><div style="font-weight:600">${esc(db.user.name||'You')}</div><div class="ak-help">${esc(db.user.email||'Local account')}</div></div></div><div class="ak-row"><a class="ak-btn ak-btn--secondary ak-btn--sm ak-grow" href="#/settings/profile">${ic('gear','ak-ic--sm')}Settings</a><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm ak-grow" data-act="invite">${ic('plus','ak-ic--sm')}Invite</button></div><hr><div class="ak-overline" style="padding:0 12px">Theme</div><div style="padding:0 4px">${themeSeg()}</div><hr><button type="button" class="ak-menuitem" style="background:none;border:0;width:100%;text-align:left;color:var(--ink)" data-act="signOut">${ic('logout','ak-ic--sm')}Sign out</button></div>`,{align:'left'})};
/* every workspace this person belongs to (when signed in to the server, db.ws holds only the one that is open) */
const wsChoices=()=>SRV.on&&SRV.workspaces&&SRV.workspaces.length?SRV.workspaces.map(w=>({id:w.id,name:w.name})):Object.values(db.ws).map(w=>({id:w.id,name:w.name}));
A.wsMenu=el=>{wbLoad();const items=wsChoices().map(w=>({label:w.name,checked:w.id===db.cur,badge:wsBadge(w.id),fn:()=>switchWs(w.id)}));if(SRV.on&&WB.inv.length)items.push({sep:true},...WB.inv.map(i=>({label:'Join '+i.workspace,icon:'plus',fn:()=>invAccept(i.id)})));items.push({sep:true},{label:'New workspace',icon:'plus',fn:newWsDialog},{label:'Workspace settings',icon:'gear',fn:()=>go('/settings/workspace')});popMenu(el,items)};
function switchWs(id){if(id===db.cur)return;if(SRV.on){switchServerWs(id);return}mut(d=>{d.cur=id});toast('Switched to '+W().name);go('/chat')}
function newWsDialog(){dialog({title:'New workspace',sub:'A separate space for another business, class or group. It has its own to-dos, files and routines.',body:`<div class="ak-field"><label for="nw">Name</label><input id="nw" name="n" class="ak-input" placeholder="Amina's business" data-autofocus></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Create workspace',fn:d=>{const n=d.val('n').trim();if(!n){toast('Give the workspace a name.','err');return false}if(SRV.on){createServerWs(n);return}const id=uid('w');mut(x=>{x.ws[id]=newWs(id,n);x.cur=id;seedWorkspace(x.ws[id],'blank',x.user.name||'there')});toast('Workspace created');go('/chat')}}]})}
A.moreSheet=el=>{
  const rest=navItems().filter(n=>!['today','chat','todos','files'].includes(n[0])),pa=pendingApprovals().length,btn='style="background:none;border:0;width:100%;text-align:left"';
  dialog({title:'More',cls:'sheet',body:`<div class="ak-row" style="padding:4px;gap:12px"><span class="ak-avatar ak-avatar--lg">${esc(initials(db.user.name))}</span><div class="ak-grow" style="min-width:0"><div style="font-weight:600;overflow-wrap:anywhere">${esc(db.user.name||'You')}</div><div class="ak-help" style="overflow-wrap:anywhere">${esc(db.user.email||'Local account')}</div></div><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" style="flex:none" data-act="signOut" data-dclose>${ic('logout','ak-ic--sm')}Sign out</button></div>${pa?`<a class="needs-ok" href="#/inbox" data-dclose>${ic('alert','ak-ic--sm')}${plural(pa,'thing')} need${pa===1?'s':''} your OK</a>`:''}${teamStrip(true)}<div class="ak-stack" style="gap:2px">${rest.map(([id,l,i])=>`<a class="ak-nav" href="#/${id}" data-dclose>${ic(i)}${l}${id==='inbox'&&unreadCount()?`<span class="ak-chip ak-chip--count">${unreadCount()}</span>`:''}${id==='spaces'?wsOthersChip():''}</a>`).join('')}${adminLink()}<a class="ak-nav" href="#/settings/profile" data-dclose>${ic('gear')}Settings</a><button type="button" class="ak-nav" ${btn} data-act="palette" data-dclose>${ic('search')}Search</button><button type="button" class="ak-nav" ${btn} data-act="invite" data-dclose>${ic('plus')}Invite people</button>${installRow()}<button type="button" class="ak-nav" ${btn} data-act="wsSheet" data-dclose aria-haspopup="dialog">${ic('users')}<span class="clip" style="flex:1">Workspace: ${esc(W().name)}</span>${ic('chev','ak-ic--sm')}</button></div><div><div class="ak-overline" style="margin-bottom:8px">Theme</div>${themeSeg()}</div><p class="ak-help" style="margin:0;text-align:center"><a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a> · <a href="/terms" target="_blank" rel="noopener">Terms of Service</a></p>`})};
/* phone: switch workspace, add one, or open its settings (on a desktop these live in the menu at the top of the sidebar) */
A.wsSheet=()=>{wbLoad();const btn='style="background:none;border:0;width:100%;text-align:left"';dialog({title:'Workspaces',cls:'sheet',body:`<div class="ak-stack" style="gap:2px">${wsChoices().map(w=>`<button type="button" class="ak-nav" ${btn} data-act="switchWsTo" data-id="${esc(w.id)}" data-dclose${w.id===db.cur?' aria-current="true"':''}>${w.id===db.cur?ic('check'):'<span style="width:24px;flex:none"></span>'}<span class="clip" style="flex:1;${w.id===db.cur?'font-weight:600':''}">${esc(w.name)}</span>${wsChip(w.id)}</button>`).join('')}${SRV.on?WB.inv.map(i=>`<button type="button" class="ak-nav" ${btn} data-act="invJoin" data-id="${esc(i.id)}" data-dclose>${ic('plus')}<span class="clip" style="flex:1">Join ${esc(i.workspace)}</span></button>`).join(''):''}</div><div class="ak-stack" style="gap:2px"><button type="button" class="ak-nav" ${btn} data-act="newWs" data-dclose>${ic('plus')}New workspace</button><a class="ak-nav" href="#/settings/workspace" data-dclose>${ic('gear')}Workspace settings</a></div>`})};
A.switchWsTo=el=>switchWs(el.dataset.id);
A.newWs=()=>newWsDialog();
A.palette=()=>{stack.forEach(s=>s.el.classList.contains('sheet')&&s.close());setTimeout(openPalette,0)};
A.signOut=()=>{if(SRV.on){serverSignOut();return}mut(d=>{d.user.signedOut=true});location.hash='#/';renderCurrent()};

/* ---------- command palette ---------- */
function paletteItems(){
  const ws=W(),it=[];const P=(g,label,icon,fn,hint='')=>it.push({g,label,icon,fn,hint,k:label.toLowerCase()});
  navItems().forEach(([id,l,i])=>P('Go to',l,i,()=>go('/'+id)));P('Go to','Settings','gear',()=>go('/settings/profile'));
  P('Do','New chat','chat',()=>{ui.draft='';go('/chat?new=1')},'Chat');P('Do','New to-do','plus',()=>{go('/todos');setTimeout(()=>A.newTodo(),50)},'To-dos');P('Do','New routine','bolt',()=>{go('/routines');setTimeout(()=>A.newRoutine(),50)});P('Do','New helper','helper',()=>{go('/helpers');setTimeout(()=>A.newHelper(),50)});P('Do','New folder','folderplus',()=>{go('/files');setTimeout(()=>A.newFolder(),50)});P('Do','New document','doc',()=>{go('/files');setTimeout(()=>A.newDoc(),50)});P('Do','Upload a file','up',()=>{go('/files');setTimeout(()=>$('#fileinp')?.click(),80)});
  P('Do','Invite people','users',()=>A.invite());P('Do',(document.documentElement.dataset.theme==='dark'?'Switch to light theme':'Switch to dark theme'),'moon',()=>{setTheme(document.documentElement.dataset.theme==='dark'?'light':'dark')});
  ws.todos.slice(0,60).forEach(t=>P('To-dos',t.title,'todo',()=>{go('/todos');openDrawer('todo',t.id)},t.key));
  ws.files.slice(0,60).forEach(f=>P('Files',f.name,'doc',()=>go('/files/open/'+f.id)));
  ws.chats.slice(0,30).forEach(c=>P('Chats',c.title,'chat',()=>go('/chat/'+c.id)));
  ws.helpers.forEach(h=>P('Helpers',h.name,'helper',()=>go('/helpers/'+h.id)));
  ws.routines.forEach(r=>P('Routines',r.name,'bolt',()=>go('/routines')));
  APPS.forEach(a=>P('Apps',a.name,'plug',()=>go('/apps')));
  return it}
function score(q,k){if(!q)return 1;if(k.startsWith(q))return 4;if(k.includes(' '+q))return 3;if(k.includes(q))return 2;let i=0;for(const c of k){if(c===q[i])i++;if(i===q.length)return 1}return 0}
function openPalette(){
  if(!db||gated())return;if(stack.some(s=>s.el.classList.contains('pal')))return;
  const all=paletteItems();let list=[],sel=0;
  const ctl=overlay(`<div class="ak-dialog palette" role="dialog" aria-modal="true" aria-label="Search or jump to"><input type="text" id="palq" placeholder="Search to-dos, files, chats, or type a command" autocomplete="off" aria-controls="pall" role="combobox" aria-expanded="true"><div class="pal-list" id="pall" role="listbox"></div></div>`,{cls:'pal',focus:'#palq'});
  const render=()=>{const q=ctl.$('#palq').value.trim().toLowerCase();list=all.map(x=>({x,s:score(q,x.k)})).filter(r=>r.s>0).sort((a,b)=>b.s-a.s).slice(0,q?30:14).map(r=>r.x);sel=Math.min(sel,Math.max(0,list.length-1));let g='',h='';list.forEach((x,i)=>{if(x.g!==g){g=x.g;h+=`<div class="pal-grp ak-overline">${esc(g)}</div>`}h+=`<div class="pal-item" role="option" id="po${i}" data-i="${i}" aria-selected="${i===sel}">${ic(x.icon,'ak-ic--sm')}<span class="clip">${esc(x.label)}</span>${x.hint?`<span class="hint">${esc(x.hint)}</span>`:''}</div>`});ctl.$('#pall').innerHTML=h||`<div class="pal-grp dim" style="padding:16px">Nothing matches "${esc(q)}".</div>`;const s=ctl.$(`#po${sel}`);s&&s.scrollIntoView({block:'nearest'})};
  const run=i=>{const x=list[i];if(!x)return;ctl.close();setTimeout(()=>x.fn(),30)};
  ctl.$('#palq').addEventListener('input',()=>{sel=0;render()});
  ctl.$('#palq').addEventListener('keydown',e=>{if(e.key==='ArrowDown'){sel=Math.min(list.length-1,sel+1);render();e.preventDefault()}else if(e.key==='ArrowUp'){sel=Math.max(0,sel-1);render();e.preventDefault()}else if(e.key==='Enter'){run(sel);e.preventDefault()}});
  ctl.$('#pall').addEventListener('click',e=>{const r=e.target.closest('[data-i]');r&&run(+r.dataset.i)});render()}

/* ---------- invite (local only) ---------- */
A.invite=()=>SRV.on?inviteDialog():dialog({title:'Invite people',sub:'Add a teammate to this workspace. In this prototype everything stays in your browser, so invitations are saved here and cannot be accepted by someone on another device yet.',body:`<div class="ak-field"><label for="iv1">Name</label><input id="iv1" name="n" class="ak-input" placeholder="Tunde Bello" data-autofocus></div><div class="ak-field"><label for="iv2">Email</label><input id="iv2" name="e" class="ak-input" type="email" inputmode="email" placeholder="tunde@example.com"></div><div class="ak-field"><label for="iv3">Role</label><select id="iv3" name="r" class="ak-select"><option>Member</option><option>Admin</option><option>Guest</option></select></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Add to workspace',fn:d=>{const n=d.val('n').trim(),e=d.val('e').trim();if(!n){toast('Add a name.','err');return false}if(e&&!/^\S+@\S+\.\S+$/.test(e)){toast('That email needs an @ and a dot, like tunde@gmail.com.','err');return false}mut(x=>{W().members.push({id:uid('m'),name:n,email:e,role:d.val('r'),status:'invited'})});toast(n+' added as '+d.val('r'))}}]});
