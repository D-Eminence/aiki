'use strict';
/* ================= Aiki: core (utils, icons, catalogues, store, domain) ================= */
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const uid=(p='x')=>p+'_'+Math.random().toString(36).slice(2,9)+Date.now().toString(36).slice(-3);
const now=()=>Date.now(), DAY=864e5, pad=n=>String(n).padStart(2,'0');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
const initials=n=>(String(n||'?').trim().split(/\s+/).slice(0,2).map(w=>w[0]).join('')||'?').toUpperCase();
const cap=s=>s?s[0].toUpperCase()+s.slice(1):s;
const plural=(n,a,b)=>n+' '+(n===1?a:(b||a+'s'));
const money=n=>'₦'+Math.round(n).toLocaleString('en-NG');

/* ---------- icons (24px grid, 1.75px stroke) ---------- */
const IC={
home:'<path d="M4 11l8-7 8 7"/><path d="M6 10v9h12v-9"/>',
chat:'<path d="M5 6h14a1 1 0 011 1v9a1 1 0 01-1 1h-8l-4 3v-3H5a1 1 0 01-1-1V7a1 1 0 011-1z"/>',
todo:'<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4 6l1.2 1.2L7 5.4M4 12l1.2 1.2L7 11.4M4 18l1.2 1.2L7 17.4"/>',
files:'<path d="M4 7a1 1 0 011-1h4l2 2h8a1 1 0 011 1v9a1 1 0 01-1 1H5a1 1 0 01-1-1V7z"/>',
folderplus:'<path d="M4 7a1 1 0 011-1h4l2 2h8a1 1 0 011 1v9a1 1 0 01-1 1H5a1 1 0 01-1-1V7z"/><path d="M12 11v5M9.5 13.5h5"/>',
inbox:'<path d="M4 13l2-7h12l2 7v5a1 1 0 01-1 1H5a1 1 0 01-1-1v-5z"/><path d="M4 13h5l1 2h4l1-2h5"/>',
bolt:'<path d="M13 3L5 13h6l-1 8 8-10h-6l1-8z"/>',
helper:'<rect x="5" y="8" width="14" height="10" rx="3"/><path d="M12 8V5M9 13v1M15 13v1"/><circle cx="12" cy="4" r="1"/>',
book:'<path d="M5 5a2 2 0 012-2h11v16H7a2 2 0 00-2 2V5z"/><path d="M9 7h6"/>',
plug:'<path d="M9 4v4M15 4v4"/><path d="M6 8h12v3a6 6 0 01-12 0V8z"/><path d="M12 17v3"/>',
users:'<circle cx="9" cy="9" r="3"/><path d="M3.5 19a5.5 5.5 0 0111 0"/><circle cx="17" cy="10" r="2.5"/><path d="M16 14.2A4.5 4.5 0 0120.5 19"/>',
plus:'<path d="M12 5v14M5 12h14"/>',mic:'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/>',
send:'<path d="M12 19V5M6 11l6-6 6 6"/>',clip:'<path d="M20 11l-8 8a5 5 0 01-7-7l8-8a3.5 3.5 0 015 5l-8 8a2 2 0 01-3-3l7-7"/>',
chev:'<path d="M6 9l6 6 6-6"/>',back:'<path d="M15 5l-7 7 7 7"/>',more:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
search:'<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',check:'<path d="M5 12l4 4 10-10"/>',
alert:'<path d="M12 4l9 16H3L12 4z"/><path d="M12 10v4M12 17.5v.01"/>',
gear:'<circle cx="12" cy="12" r="3"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4"/>',
doc:'<path d="M7 3h7l5 5v13H7V3z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
spark:'<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z"/>',
clock:'<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',up:'<path d="M12 16V5M7 9l5-5 5 5M5 19h14"/>',
run:'<path d="M12 4a8 8 0 108 8"/>',wifi:'<path d="M4 9a12 12 0 0116 0M7 12.5a8 8 0 0110 0M10 16a4 4 0 014 0"/><path d="M12 19.5v.01"/>',
mail:'<rect x="4" y="6" width="16" height="12" rx="2"/><path d="M4 8l8 6 8-6"/>',
trash:'<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v6M14 11v6"/>',edit:'<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
download:'<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',copy:'<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a1 1 0 011-1h9"/>',
play:'<path d="M8 5v14l11-7z"/>',x:'<path d="M6 6l12 12M18 6L6 18"/>',user:'<circle cx="12" cy="8" r="4"/><path d="M4 20a8 8 0 0116 0"/>',
bell:'<path d="M6 16v-5a6 6 0 0112 0v5l2 2H4l2-2z"/><path d="M10 21h4"/>',lock:'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>',
globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 010 18M12 3a14 14 0 000 18"/>',
calendar:'<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
filter:'<path d="M4 6h16M7 12h10M10 18h4"/>',list:'<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
grid:'<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>',
history:'<path d="M4 12a8 8 0 108-8M4 4v5h5M12 8v4l3 2"/>',shield:'<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/>',
card:'<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M7 15h3"/>',link:'<path d="M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1"/>',
stop:'<rect x="6" y="6" width="12" height="12" rx="2"/>',menu:'<path d="M4 7h16M4 12h16M4 17h16"/>',
image:'<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="M4 17l5-4 4 3 3-2 4 3"/>',
table:'<rect x="4" y="5" width="16" height="14" rx="1"/><path d="M4 10h16M10 5v14"/>',info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
flag:'<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',sun:'<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4"/>',
moon:'<path d="M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z"/>',logout:'<path d="M10 4H5a1 1 0 00-1 1v14a1 1 0 001 1h5M15 8l4 4-4 4M19 12H9"/>',
key:'<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',refresh:'<path d="M20 11a8 8 0 00-14-4M4 5v4h4M4 13a8 8 0 0014 4M20 19v-4h-4"/>',
ext:'<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5"/>',
star:'<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9L12 3z"/>',
poll:'<path d="M5 20V11M12 20V4M19 20v-6"/>',library:'<path d="M5 4v16M10 4v16"/><path d="M14.5 5.5l4.4 14M14.5 5.5l-.4.1"/>',
pin:'<path d="M12 21s7-6.2 7-11a7 7 0 00-14 0c0 4.8 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
whatsapp:'<path d="M4 20l1.3-4.2A8 8 0 1112 20a8 8 0 01-3.8-.9L4 20z"/>'
};
const ic=(n,c='')=>`<svg class="ak-ic ${c}" viewBox="0 0 24 24" aria-hidden="true">${IC[n]||IC.info}</svg>`;
const LOGO=(s=28)=>`<svg class="logo-sm" width="${s}" height="${s}" viewBox="0 0 96 96" aria-hidden="true"><rect width="96" height="96" rx="24" fill="#3340A3"/><g fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"><path d="M24 70L36 58.5"/><path d="M44 50.8L56 39.3"/></g><circle cx="68" cy="28" r="7" fill="#F4A524"/></svg>`;

/* ---------- time + timezone ---------- */
const TZS=[['Africa/Lagos','Lagos (GMT+1)'],['Africa/Accra','Accra (GMT)'],['Africa/Nairobi','Nairobi (GMT+3)'],['Africa/Johannesburg','Johannesburg (GMT+2)'],['Africa/Cairo','Cairo'],['Europe/London','London'],['America/New_York','New York'],['Asia/Dubai','Dubai']];
const guessTz=()=>{try{const z=Intl.DateTimeFormat().resolvedOptions().timeZone;return TZS.some(t=>t[0]===z)?z:'Africa/Lagos'}catch(e){return 'Africa/Lagos'}};
function tzOffset(ts,tz){const p=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:tz,hourCycle:'h23',year:'numeric',month:'numeric',day:'numeric',hour:'numeric',minute:'numeric',second:'numeric'}).formatToParts(new Date(ts)).map(x=>[x.type,+x.value]));return Date.UTC(p.year,p.month-1,p.day,p.hour,p.minute,p.second)-Math.floor(ts/1000)*1000}
function zonedToUtc(y,m,d,h,mi,tz){let g=Date.UTC(y,m-1,d,h,mi);let u=g-tzOffset(g,tz);u=g-tzOffset(u,tz);return u}
function tzParts(ts,tz){const p=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:tz,hourCycle:'h23',year:'numeric',month:'numeric',day:'numeric',hour:'numeric',minute:'numeric',weekday:'short'}).formatToParts(new Date(ts)).map(x=>[x.type,x.value]));return {y:+p.year,m:+p.month,d:+p.day,h:+p.hour,mi:+p.minute,wd:['Sun','Mon','Tue','Wed','Thu','Fri','Sat'].indexOf(p.weekday)}}
const DN=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'], DNL=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
const dkey=(ts=now())=>{const d=new Date(ts);return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())};
const fromKey=k=>{const [y,m,d]=k.split('-').map(Number);return new Date(y,m-1,d).getTime()};
function ago(ts){const s=(now()-ts)/1000;if(s<45)return 'just now';if(s<3600)return Math.round(s/60)+' min ago';if(s<86400&&dkey(ts)===dkey())return new Date(ts).toLocaleTimeString('en-GB',{hour:'numeric',minute:'2-digit',hour12:true}).toUpperCase();if(dkey(ts)===dkey(now()-DAY))return 'Yesterday';return new Date(ts).toLocaleDateString('en-GB',{day:'numeric',month:'short'})}
function fullDate(ts){return new Date(ts).toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short',year:'numeric'})+', '+new Date(ts).toLocaleTimeString('en-GB',{hour:'numeric',minute:'2-digit',hour12:true}).toUpperCase()}
function dueInfo(k){if(!k)return null;const diff=Math.round((fromKey(k)-fromKey(dkey()))/DAY);const lbl=diff===0?'Today':diff===1?'Tomorrow':diff===-1?'Yesterday':diff<0?`${-diff} days late`:diff<7?DN[new Date(fromKey(k)).getDay()]:new Date(fromKey(k)).toLocaleDateString('en-GB',{day:'numeric',month:'short'});return {diff,lbl,late:diff<0}}
const addDays=(n,from=now())=>dkey(from+n*DAY);
function fmtTime(t){const [h,m]=t.split(':').map(Number);return (h%12||12)+':'+pad(m)+' '+(h<12?'AM':'PM')}
function fmtSize(b){return b<1024?b+' B':b<1048576?Math.round(b/1024)+' KB':(b/1048576).toFixed(1)+' MB'}

/* ---------- catalogues ---------- */
const STATUS=[['todo','To do'],['progress','In progress'],['review','In review'],['done','Done'],['blocked','Blocked'],['cancelled','Cancelled']];
const PRIO=[['urgent','Urgent'],['high','High'],['medium','Medium'],['low','Low']];
const SN=Object.fromEntries(STATUS), PN=Object.fromEntries(PRIO), PRANK={urgent:0,high:1,medium:2,low:3};
const BOARD_COLS=['todo','progress','review','done'];
/* what to tell someone when the AI helper is off. On the hosted app nobody enters a key: the person who runs Aiki sets the AI up. */
function aiOffHint(){return SRV.on?'ask the person who runs Aiki to turn on the AI helper':'add a Claude API key in [Settings](#/settings/developer)'}
const ABIL=[
 {id:'write_doc',name:'Write a document',desc:'Drafts reports, letters, proposals and checklists in Files.',icon:'doc'},
 {id:'plan',name:'Plan my week',desc:'Turns your to-dos and due dates into a clear order of work.',icon:'clock'},
 {id:'todo',name:'Manage to-dos',desc:'Creates, updates and assigns to-dos from what you say.',icon:'todo'},
 {id:'routine',name:'Set up routines',desc:'Turns "every Monday at 9" into a scheduled routine.',icon:'bolt'},
 {id:'sheet',name:'Analyse a sheet',desc:'Reads CSV files in Files and reports totals, averages and top items.',icon:'table'},
 {id:'notes',name:'Summarise notes',desc:'Reads text files and gives the main points.',icon:'book'},
 {id:'email',name:'Send email',desc:'Drafts an email and sends only after your OK.',icon:'mail',needs:'gmail',asks:true},
 {id:'followup',name:'Follow up',desc:'Finds overdue to-dos and writes polite reminders. Nothing is sent until you say OK.',icon:'refresh',asks:true},
 {id:'research',name:'Research',desc:'Searches the web and cites sources. Needs web search to be allowed in Settings.',icon:'search',needsKey:true},
 {id:'whatsapp',name:'Reply on WhatsApp',desc:'Answers customer messages and asks before sending.',icon:'whatsapp',needs:'whatsapp',asks:true},
 {id:'payments',name:'Check payments',desc:'Looks up payments and unpaid invoices. Never moves money without asking.',icon:'card',needs:'paystack',asks:true}
];
const AB=Object.fromEntries(ABIL.map(a=>[a.id,a]));
const APPS=[
 {id:'gdrive',name:'Google Drive',cat:'Productivity',init:'Gd',desc:'Choose the files helpers may read.',n:132,perms:["See and read only the files you choose in Google's file picker (read only)"],never:'Aiki cannot see, list or search the rest of your Drive, and cannot create, change or delete files.'},
 {id:'gmail',name:'Gmail',cat:'Messaging',init:'Gm',desc:'Send the emails you approve.',n:24,perms:['Send email from your Gmail, only after you approve each one'],never:'Aiki never reads, searches or lists your inbox or any message. It cannot send anything you have not approved.'},
 {id:'gcal',name:'Google Calendar',cat:'Productivity',init:'Gc',desc:'See your upcoming events.',n:18,perms:['See your calendar events (read only)'],never:'Aiki cannot create, change or delete events, and cannot see your list of calendars or their settings.'},
 {id:'whatsapp',name:'WhatsApp Business',cat:'Messaging',init:'Wa',desc:'Message customers and reply from one place.',n:12,perms:['Read messages sent to your business number','Reply after you approve']},
 {id:'paystack',name:'Paystack',cat:'Payments',init:'Ps',desc:'See payments and unpaid invoices. Always asks first.',n:9,perms:['See transactions and customers','Create payment links after you approve']},
 {id:'flutterwave',name:'Flutterwave',cat:'Payments',init:'Fw',desc:'See payments and settlements. Always asks first.',n:11,perms:['See transactions','Create payment links after you approve']},
 {id:'notion',name:'Notion',cat:'Productivity',init:'Nt',desc:'Read and update pages and databases.',n:31,perms:['Read pages you share with Aiki','Update pages after you approve']},
 {id:'slack',name:'Slack',cat:'Messaging',init:'Sl',desc:'Read channels you choose and post updates.',n:28,perms:['Read channels you pick','Post only after you approve']},
 {id:'github',name:'GitHub',cat:'Developer tools',init:'Gh',desc:'Issues, pull requests and repositories.',n:45,perms:['Read repositories you pick','Create issues after you approve']}
];
const APPBY=Object.fromEntries(APPS.map(a=>[a.id,a]));
const LANGS=[['en','English (Nigeria)','en-NG'],['pcm','Nigerian Pidgin','en-NG'],['ha','Hausa','ha-NG'],['yo','Yoruba','yo-NG'],['ig','Igbo','ig-NG']];
let PLANS={free:{name:'Free',price:0,limit:20,perks:['20 helper actions a day','1 workspace','Chat, to-dos, files, routines']},plus:{name:'Plus',price:5000,limit:200,perks:['200 helper actions a day','Unlimited routines','All apps']},business:{name:'Business',price:25000,limit:1000,perks:['1,000 helper actions a day','Spaces and roles','More helper actions']}};

/* ---------- store ---------- */
const KEY='aiki.v1';
let db=null;
const W=()=>db.ws[db.cur];
const ME=()=>({type:'person',id:'me'});
function newWs(id,name){return {id,name,seq:100,helpers:[{id:'aiki',name:'Aiki',job:'Your main helper. Reads across your workspace and can suggest new helpers for special jobs.',abilities:['write_doc','plan','todo','routine','sheet','notes','email','followup','research'],scope:'Workspace',builtin:true,conc:1,instr:''}],todos:[],files:[],folders:[],inbox:[],routines:[],apps:{},spaces:[],members:[{id:'me',name:db.user.name||'You',email:db.user.email||'',role:'Owner',status:'active'}],chats:[],approvals:[],activity:[],customAbilities:[],usage:{day:dkey(),used:0},template:null,created:now()}}
function fresh(){db={v:1,user:{name:'',email:'',lang:'en',tz:guessTz(),onboarded:false,signedOut:false},settings:{apiKey:'',webSearch:false,model:'claude-sonnet-5-5',mode:'default',notif:{push:true,email:true,whatsapp:false,quiet:false},twofa:false,plan:'free',noteDismissed:false,chatNoteDismissed:false},cur:'w1',ws:{}};db.ws.w1=newWs('w1','My workspace');return db}
function load(){try{db=JSON.parse(localStorage.getItem(KEY))}catch(e){db=null}if(!db||db.v!==1)fresh();migrate()}
/* how a workspace scores assigned work (the server holds the real values: these are what a fresh workspace starts with) */
const DEFAULT_RULES={late:{on:false,points:5,naira:0},low:{on:false,points:3,naira:0},policy:{on:false,points:5,naira:0},rework:{on:false,points:2,naira:0},goodStars:3};
function migrate(){for(const w of Object.values(db.ws)){w.policies=w.policies||[];w.polls=w.polls||[];w.docs=w.docs||[];w.customAbilities=w.customAbilities||[];w.approvals=w.approvals||[];w.activity=w.activity||[];w.usage=w.usage||{day:dkey(),used:0}}}
let saveFail=false;
function save(){if(SRV.on){Sync.touch();return}try{localStorage.setItem(KEY,JSON.stringify(db));saveFail=false}catch(e){if(!saveFail){saveFail=true;toast('Your browser storage is full. Delete files you do not need so Aiki can keep saving.','err')}}}
let rq=false;
function mut(fn,o={}){fn(db);save();if(o.silent)refreshChrome();else rerender()}
function rerender(){if(rq)return;rq=true;queueMicrotask(()=>{rq=false;renderCurrent()})}

/* ---------- domain: create things (all take an optional workspace so seeds can use them) ---------- */
function addTodo(o,ws=W()){const t=Object.assign({id:uid('t'),key:'AK-'+(ws.seq++),title:'Untitled to-do',desc:'',status:'todo',priority:'medium',assignee:null,due:null,space:null,comments:[],log:[],created:now(),updated:now()},o);ws.todos.unshift(t);return t}
function addFolder(o,ws=W()){const f=Object.assign({id:uid('d'),name:'New folder',vis:'private',created:now()},o);ws.folders.push(f);return f}
function addFile(o,ws=W()){const f=Object.assign({id:uid('f'),name:'Untitled document',kind:'doc',folder:null,vis:'private',size:0,text:'',by:'me',at:now(),edited:now()},o);if(f.text&&!f.size)f.size=new Blob([f.text]).size;ws.files.unshift(f);return f}
function addInbox(o,ws=W()){const i=Object.assign({id:uid('i'),title:'Update',kind:'system',from:{type:'helper',id:'aiki'},at:now(),unread:true,thread:[],ref:null},o);ws.inbox.unshift(i);return i}
function addApproval(o,ws=W()){const a=Object.assign({id:uid('a'),kind:'email',to:'',subject:'',body:'',state:'pending',helper:'aiki',at:now(),inboxId:null},o);ws.approvals.unshift(a);return a}
function logActivity(text,helper='aiki',ws=W()){ws.activity.unshift({id:uid('l'),at:now(),text,helper});if(ws.activity.length>60)ws.activity.length=60}
function bump(ws=W()){if(SRV.on)return;if(ws.usage.day!==dkey()){ws.usage={day:dkey(),used:0}}ws.usage.used++}
const usedToday=(ws=W())=>SRV.on?(ws.usage&&ws.usage.used||0):ws.usage.day===dkey()?ws.usage.used:0;
/* helper actions allowed today: the plan's limit, or no limit when the workspace uses its own Claude key */
const actionLimit=(ws=W())=>SRV.on?(ws.usage&&ws.usage.platformKey&&ws.usage.limit?ws.usage.limit:Infinity):PLANS[db.settings.plan].limit;
function helperOf(id,ws=W()){return ws.helpers.find(h=>h.id===id)||ws.helpers[0]}
function personOf(id,ws=W()){return ws.members.find(m=>m.id===id)||ws.members[0]}
function assigneeOf(a,ws=W()){if(!a)return null;return a.type==='helper'?{...helperOf(a.id,ws),type:'helper'}:{...personOf(a.id,ws),type:'person'}}
function avatarHtml(a,sz=''){if(!a)return `<span class="ak-avatar ${sz}" title="Unassigned" role="img" aria-label="Unassigned">${ic('user','ak-ic--sm')}</span>`;return a.type==='helper'?`<span class="ak-avatar ak-avatar--helper ${sz}" title="${esc(a.name)} (helper)" role="img" aria-label="${esc(a.name)}, helper">${ic('helper',sz==='ak-avatar--lg'?'':'ak-ic--sm')}</span>`:`<span class="ak-avatar ${sz}" title="${esc(a.name)}" role="img" aria-label="${esc(a.name)}">${esc(initials(a.name))}</span>`}
const enabled=(h,abil)=>h.abilities.includes(abil);
const appOn=id=>{const a=W().apps[id];return !!a&&a.state!=='off'};
const appState=id=>{const a=W().apps[id];if(!a)return 'off';if(SRV.on)return a.state==='warn'?'warn':a.broader?'narrow':'on';return now()-a.at>30*DAY?'warn':'on'};
const openTodos=(ws=W())=>ws.todos.filter(t=>t.status!=='done'&&t.status!=='cancelled');
const pendingApprovals=(ws=W())=>ws.approvals.filter(a=>a.state==='pending');
const unreadCount=(ws=W())=>ws.inbox.filter(i=>i.unread).length;
const fileKind=n=>{const e=(n.split('.').pop()||'').toLowerCase();return ['csv','tsv','xlsx','xls'].includes(e)?'sheet':['png','jpg','jpeg','gif','webp','svg'].includes(e)?'image':e==='pdf'?'pdf':['txt','md','doc','docx','rtf','json','log'].includes(e)?'doc':'other'};
const isTextName=n=>/\.(txt|md|csv|tsv|json|log)$/i.test(n);

/* ---------- schedule maths ---------- */
function computeNext(r,from=now()){
  const [hh,mm]=(r.time||'09:00').split(':').map(Number),tz=r.tz||db.user.tz;
  if(r.freq==='hourly'){const p=tzParts(from,tz);let t=zonedToUtc(p.y,p.m,p.d,p.h,0,tz)+3600e3;while(t<=from)t+=3600e3;return t}
  const days=r.freq==='daily'?[0,1,2,3,4,5,6]:r.freq==='weekdays'?[1,2,3,4,5]:(r.days&&r.days.length?r.days:[1]);
  const p0=tzParts(from,tz);
  for(let i=0;i<9;i++){const base=Date.UTC(p0.y,p0.m-1,p0.d+i);const d=new Date(base);const t=zonedToUtc(d.getUTCFullYear(),d.getUTCMonth()+1,d.getUTCDate(),hh,mm,tz);const wd=d.getUTCDay();if(days.includes(wd)&&t>from)return t}
  return from+DAY
}
function schedText(r){const t=fmtTime(r.time||'09:00');if(r.freq==='hourly')return 'Every hour';if(r.freq==='daily')return 'Every day at '+t;if(r.freq==='weekdays')return 'Weekdays at '+t;const ds=(r.days&&r.days.length?r.days:[1]).slice().sort((a,b)=>a-b).map(d=>DN[d]).join(', ');return (r.freq==='weekly'&&(r.days||[]).length<=1?'Every '+DNL[(r.days||[1])[0]]:'On '+ds)+' at '+t}
function nextText(ts,tz){tz=tz||db.user.tz;const p=tzParts(ts,tz),n=tzParts(now(),tz),diff=Math.round((Date.UTC(p.y,p.m-1,p.d)-Date.UTC(n.y,n.m-1,n.d))/DAY),t=fmtTime(pad(p.h)+':'+pad(p.mi));return diff===0?'Today, '+t:diff===1?'Tomorrow, '+t:DN[p.wd]+' '+p.d+' '+['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][p.m-1]+', '+t}
function addRoutine(o,ws=W()){const r=Object.assign({id:uid('r'),name:'New routine',prompt:'',helper:'aiki',freq:'weekdays',time:'09:00',days:[1],tz:db.user.tz,on:true,askFirst:true,runs:[],created:now(),next:0,tpl:null},o);r.next=computeNext(r);ws.routines.unshift(r);return r}

/* ---------- file blobs (IndexedDB, with in-memory fallback) ---------- */
const mem=new Map();
const idb={db:null,open(){return new Promise((res,rej)=>{if(this.db)return res(this.db);try{const r=indexedDB.open('aiki-files',1);r.onupgradeneeded=()=>r.result.createObjectStore('b');r.onsuccess=()=>{this.db=r.result;res(this.db)};r.onerror=()=>rej(r.error)}catch(e){rej(e)}})},
 async put(k,v){try{const d=await this.open();await new Promise((res,rej)=>{const t=d.transaction('b','readwrite');t.objectStore('b').put(v,k);t.oncomplete=res;t.onerror=()=>rej(t.error)})}catch(e){mem.set(k,v)}},
 async get(k){try{const d=await this.open();return await new Promise((res,rej)=>{const q=d.transaction('b').objectStore('b').get(k);q.onsuccess=()=>res(q.result||mem.get(k)||null);q.onerror=()=>rej(q.error)})}catch(e){return mem.get(k)||null}},
 async del(k){mem.delete(k);try{const d=await this.open();await new Promise(res=>{const t=d.transaction('b','readwrite');t.objectStore('b').delete(k);t.oncomplete=res;t.onerror=res})}catch(e){}}};
async function fileText(f){if(f.text!=null&&f.text!==''||!f.blob)return f.text||'';const b=await idb.get(f.id);return b?await b.text():''}

/* ---------- starter content ---------- */
const csvOf=rows=>rows.map(r=>r.join(',')).join('\n');
function sampleCsv(kind){
 if(kind==='shop'){const items=[['Rice 5kg',9500],['Palm oil 1L',2800],['Indomie carton',7200],['Sugar 1kg',1900],['Bottled water',1500],['Tomato paste',800]],rows=[['Date','Item','Qty','Amount']];let s=7;for(let i=0;i<24;i++){const it=items[(i*5+3)%items.length],q=1+((i*s)%6);s=(s*3+1)%11;rows.push([addDays(-24+i),it[0],q,it[1]*q])}return csvOf(rows)}
 if(kind==='school')return csvOf([['Name','Maths','English','Science'],['Amina',78,84,71],['Chidi',65,70,68],['Funmi',91,88,93],['Ibrahim',54,61,58],['Ngozi',82,79,85],['Tunde',70,66,74],['Zainab',88,92,90]]);
 if(kind==='community')return csvOf([['Member','Month','Amount'],['Mama Ade','Jan',5000],['Bro Tayo','Jan',10000],['Sis Hauwa','Jan',7500],['Mama Ade','Feb',5000],['Bro Tayo','Feb',10000],['Sis Hauwa','Feb',2500],['Mr Okon','Feb',15000]]);
 return csvOf([['Client','Invoice','Amount','Status'],['Kemi Stores','INV-101',120000,'Paid'],['Bright Foods','INV-102',85000,'Unpaid'],['Kemi Stores','INV-103',60000,'Unpaid'],['Arewa Tech','INV-104',230000,'Paid'],['Bright Foods','INV-105',45000,'Paid']])}
function welcomeDoc(name){return `Welcome to Aiki, ${name}\n\nAiki is a workspace where you say what you need and a helper gets it done.\n\nTry these in Chat:\n- "Plan my week"\n- "Add a to-do to call the supplier tomorrow"\n- "Remind me every weekday at 6pm to count the till"\n- "Write a report for this month"\n- "Summarise ${'the sample sheet in Files'}"\n- "Email Tunde to say the invoice is ready"\n\nAnything that leaves the app waits for your OK first.\n\n${SRV.on?'Your files, to-dos and chats are saved to your Aiki account, so you can open them from any device.':'Your files, to-dos and chats live in this browser. Nothing is uploaded anywhere.'}`}
const TEMPLATES={
 shop:{title:'Run my shop or business',blurb:'Sales, stock, suppliers and invoices',csv:'Sales/March-sales.csv',build(ws,n){
   addFolder({id:'d_sales',name:'Sales',vis:'shared'},ws);addFolder({id:'d_sup',name:'Suppliers',vis:'private'},ws);addFolder({id:'d_staff',name:'Staff',vis:'shared'},ws);
   addFile({name:'March-sales.csv',kind:'sheet',folder:'d_sales',vis:'shared',text:sampleCsv('shop')},ws);
   addTodo({title:'Chase the three unpaid invoices',desc:'Send a polite reminder to each customer with the invoice attached.',priority:'high',due:addDays(1),assignee:{type:'helper',id:'aiki'}},ws);
   addTodo({title:'Reply to supplier about the delivery date',priority:'urgent',due:dkey(),assignee:ME()},ws);
   addTodo({title:'Count stock and list what to reorder',priority:'medium',due:addDays(3),assignee:ME()},ws);
   addTodo({title:"Plan next week's shifts",desc:'Use the staff availability sheet in Files.',priority:'medium',due:addDays(4),status:'progress'},ws);
   addTodo({title:'Update shelf price labels',priority:'low',status:'done'},ws);
   addRoutine({name:'Monday sales summary',prompt:'Read the latest sales sheet in Files and give me a one-page summary.',freq:'weekly',days:[1],time:'08:00',tpl:'sales'},ws);
   addRoutine({name:'End-of-day cash-up reminder',prompt:'Remind me to count the till and note the total.',freq:'weekdays',time:'18:00',tpl:'custom'},ws);
   ws.helpers.push({id:'h_follow',name:'Follow-ups',job:'Chases unpaid invoices and overdue to-dos, after your OK.',abilities:['followup','todo','email'],scope:'Workspace',conc:1,instr:''})}},
 school:{title:'Teach or study',blurb:'Lessons, marks, homework and parents',csv:'Results/Class3-scores.csv',build(ws,n){
   addFolder({id:'d_les',name:'Lesson plans',vis:'private'},ws);addFolder({id:'d_res',name:'Results',vis:'shared'},ws);
   addFile({name:'Class3-scores.csv',kind:'sheet',folder:'d_res',vis:'shared',text:sampleCsv('school')},ws);
   addTodo({title:"Prepare Friday's quiz",priority:'high',due:addDays(2),assignee:ME()},ws);
   addTodo({title:'Mark Class 3 homework',priority:'medium',due:addDays(1),status:'progress',assignee:ME()},ws);
   addTodo({title:'Remind parents about the term report',priority:'medium',due:addDays(5),assignee:{type:'helper',id:'aiki'}},ws);
   addTodo({title:'Order exercise books',priority:'low'},ws);
   addRoutine({name:'Friday homework reminder',prompt:'Remind me to set homework for next week.',freq:'weekly',days:[5],time:'15:00',tpl:'custom'},ws);
   addRoutine({name:'Plan my day',prompt:'Plan my day from my to-dos.',freq:'weekdays',time:'07:00',tpl:'plan'},ws)}},
 community:{title:'Run a group or community',blurb:'Meetings, contributions and announcements',csv:'Contributions/Contributions.csv',build(ws,n){
   addFolder({id:'d_min',name:'Minutes',vis:'shared'},ws);addFolder({id:'d_con',name:'Contributions',vis:'private'},ws);
   addFile({name:'Contributions.csv',kind:'sheet',folder:'d_con',vis:'private',text:sampleCsv('community')},ws);
   addTodo({title:"Confirm the hall for Saturday's meeting",priority:'urgent',due:dkey(),assignee:ME()},ws);
   addTodo({title:'Send last meeting minutes to members',priority:'high',due:addDays(2),assignee:{type:'helper',id:'aiki'}},ws);
   addTodo({title:'Collect February contributions',priority:'medium',due:addDays(6),status:'progress'},ws);
   addRoutine({name:'Weekly announcements draft',prompt:'Draft this week\'s announcements for members.',freq:'weekly',days:[4],time:'17:00',tpl:'custom'},ws);
   ws.helpers.push({id:'h_notes',name:'Meeting notes',job:'Turns meeting notes into clear minutes and to-dos.',abilities:['notes','write_doc','todo'],scope:'Workspace',conc:1,instr:''})}},
 freelance:{title:'Freelance or client work',blurb:'Clients, proposals and invoices',csv:'Invoices/Invoices.csv',build(ws,n){
   addFolder({id:'d_cli',name:'Clients',vis:'private'},ws);addFolder({id:'d_inv',name:'Invoices',vis:'private'},ws);
   addFile({name:'Invoices.csv',kind:'sheet',folder:'d_inv',text:sampleCsv('freelance')},ws);
   addTodo({title:'Send invoice to Bright Foods',priority:'high',due:dkey(),assignee:ME()},ws);
   addTodo({title:'Draft proposal for the new project',priority:'medium',due:addDays(3),assignee:{type:'helper',id:'aiki'}},ws);
   addTodo({title:'Follow up on the Arewa Tech quote',priority:'medium',due:addDays(2)},ws);
   addRoutine({name:'Friday weekly report',prompt:'Summarise my week: what is done, what is open, what is overdue.',freq:'weekly',days:[5],time:'16:00',tpl:'report'},ws)}},
 blank:{title:'Just exploring',blurb:'Start empty and see what Aiki does',build(){}}
};
function seedWorkspace(ws,tpl,name){
  ws.template=tpl;const t=TEMPLATES[tpl]||TEMPLATES.blank;t.build(ws,name);
  addFile({name:'Welcome to Aiki.txt',kind:'doc',text:welcomeDoc(name)},ws);
  addInbox({title:'Welcome to Aiki',kind:'system',thread:[{who:{type:'helper',id:'aiki'},at:now(),text:`Hi ${name}. I am Aiki. Tell me what you need in Chat, or open To-dos to see what I set up for you.\n\nAnything that sends, spends or deletes will wait for your OK.`}]},ws);
  logActivity(`Set up your workspace from the "${t.title}" template`,'aiki',ws)}
