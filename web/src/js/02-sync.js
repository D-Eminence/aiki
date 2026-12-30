/* ================= Aiki: sync engine =================
   The app keeps a working copy of the workspace in `db` and edits it the way the offline app always did.
   This engine watches those edits, turns them into small changes ("ops") for the server, and folds
   changes made elsewhere (other devices, helpers, routines) back in without trampling unsent edits. */
const COLL={helper:'helpers',ability:'customAbilities',space:'spaces',policy:'policies',poll:'polls',doc:'docs',todo:'todos',folder:'folders',file:'files',inbox:'inbox',routine:'routines',chat:'chats',approval:'approvals',activity:'activity'};
const NEWEST=new Set(['todo','file','inbox','routine','chat','approval','activity','policy','poll','doc']);
const HIDE={routine:['runs','next','last','lastError','running'],file:['size','mime','blob','text','sha','kind_locked','todo','policy','doc','docOf'],approval:['sentAt','sentTo','sentError'],
  todo:['assignedBy','submittedAt','firstSubmitted','review','doneAt','penLate','reworks'],policy:['penAt','ver','by','at'],poll:['by','at'],doc:['by','at','ver','history','upAt','upBy']};
const APPENDS=new Set(['comments','log','thread','steps']);
const ORDER=['helper','ability','space','policy','poll','doc','folder','todo','routine','chat','inbox','approval','activity'];
const CACHE_V=1;
const OFFLINE_KEY='offline:copy';
/* a tiny store for the on-device copy (IndexedDB). Separate from `idb`, which server mode points at the server's files. */
const kv={
  db:null,
  open(){return new Promise((res,rej)=>{if(this.db)return res(this.db);try{const r=indexedDB.open('aiki-offline',1);r.onupgradeneeded=()=>r.result.createObjectStore('k');r.onsuccess=()=>{this.db=r.result;res(this.db)};r.onerror=()=>rej(r.error)}catch(e){rej(e)}})},
  async put(k,v){const d=await this.open();await new Promise((res,rej)=>{const t=d.transaction('k','readwrite');t.objectStore('k').put(v,k);t.oncomplete=res;t.onerror=t.onabort=()=>rej(t.error)})},
  async get(k){const d=await this.open();return new Promise((res,rej)=>{const q=d.transaction('k').objectStore('k').get(k);q.onsuccess=()=>res(q.result===undefined?null:q.result);q.onerror=()=>rej(q.error)})},
  async del(k){try{const d=await this.open();await new Promise(res=>{const t=d.transaction('k','readwrite');t.objectStore('k').delete(k);t.oncomplete=t.onerror=t.onabort=()=>res()})}catch(e){}}
};
const fieldsOf=(kind,e)=>{const hide=HIDE[kind]||[],f={};for(const k in e){if(k==='id'||k==='msgs'||k[0]==='_'||hide.includes(k)||e[k]===undefined)continue;f[k]=JSON.stringify(e[k])}return f};
const dataOf=(kind,e)=>{const hide=HIDE[kind]||[],d={};for(const k in e){if(k==='id'||k==='msgs'||k[0]==='_'||hide.includes(k)||e[k]===undefined)continue;d[k]=e[k]}return JSON.parse(JSON.stringify(d))};
const isAppend=(o,n)=>{try{const a=JSON.parse(o),b=JSON.parse(n);return Array.isArray(a)&&Array.isArray(b)&&b.length>a.length&&JSON.stringify(b.slice(0,a.length))===o}catch(e){return false}};
const prefsOf=()=>({notif:db.settings.notif,mode:db.settings.mode,noteDismissed:!!db.settings.noteDismissed,chatNoteDismissed:!!db.settings.chatNoteDismissed,twofa:!!db.settings.twofa,onboarded:!!db.user.onboarded});
const profOf=()=>({name:db.user.name,lang:db.user.lang,tz:db.user.tz});
/* fill in anything an older saved copy of a workspace does not have yet */
function ensureWs(ws){for(const c of Object.values(COLL))if(!Array.isArray(ws[c]))ws[c]=[];ws.rules=ws.rules||JSON.parse(JSON.stringify(DEFAULT_RULES));ws.scores=ws.scores||[];ws.board=ws.board||{tiers:[],rows:[]};ws.ledger=ws.ledger||[];ws.policyAcks=ws.policyAcks||{};ws.pollVotes=ws.pollVotes||{};ws.calls=ws.calls||{live:[],soon:[],upcoming:[]};ws.talk=ws.talk||{unread:0,stamp:0};return ws}
const chatBusy=cid=>{const c=W().chats.find(x=>x.id===cid);return !!(c&&c.msgs.some(m=>m.state==='working'))};

const Sync={
  sh:{},cursor:0,es:null,timer:null,retryT:null,retryN:0,flushing:null,again:false,pullP:null,pullAgain:false,pullT:null,pollT:null,prof:null,msgNote:null,
  reset(){this.sh={};[...ORDER,'file','msg'].forEach(k=>this.sh[k]=new Map());this.cursor=0;this.prof=null},
  includeMsgs(){return !(W().ai&&W().ai.enabled)},
  find(kind,id){if(kind==='msg'){for(const c of W().chats){const m=c.msgs.find(x=>x.id===id);if(m)return m}return null}return (W()[COLL[kind]]||[]).find(x=>x.id===id)||null},

  /* ----- adopt a workspace copy: record what the server has so later edits show up as differences ----- */
  adopt(ws,cursor){
    ensureWs(ws);this.reset();this.cursor=cursor||0;
    for(const kind of [...ORDER,'file'])for(const e of ws[COLL[kind]]||[])this.sh[kind].set(e.id,{f:fieldsOf(kind,e)});
    for(const c of ws.chats||[])for(const m of c.msgs||[])this.sh.msg.set(m.id,{f:fieldsOf('msg',m),parent:c.id});
    this.prof={...profOf(),prefs:JSON.stringify(prefsOf())}},

  /* ----- finding what changed locally ----- */
  diff(ws){
    const ops=[],commits=[],uploads=[];
    const one=(kind,e,parent)=>{
      const sh=this.sh[kind].get(e.id),f=fieldsOf(kind,e);
      if(!sh){const op={k:kind,id:e.id,create:dataOf(kind,e)};if(parent)op.parent=parent;ops.push(op);commits.push({kind,id:e.id,f,parent});return}
      const set={},app={};let n=0;
      for(const k in f){if(sh.f[k]===f[k])continue;n++;if(APPENDS.has(k)&&sh.f[k]!==undefined&&isAppend(sh.f[k],f[k]))app[k]=JSON.parse(f[k]).slice(JSON.parse(sh.f[k]).length);else set[k]=e[k]}
      for(const k in sh.f)if(!(k in f)){set[k]=null;n++}
      if(n){const op={k:kind,id:e.id};if(Object.keys(set).length)op.set=set;if(Object.keys(app).length)op.app=app;ops.push(op);commits.push({kind,id:e.id,f,parent})}
    };
    for(const kind of ORDER){
      const list=ws[COLL[kind]]||[],cur=new Set(list.map(e=>e.id)),sh=this.sh[kind];
      for(const id of sh.keys())if(!cur.has(id)){ops.push({k:kind,id,del:true});commits.push({kind,id,del:true})}
      for(const e of NEWEST.has(kind)?list.slice().reverse():list)one(kind,e);
      if(kind==='chat'&&this.includeMsgs()){
        for(const c of list){const ids=new Set(c.msgs.map(m=>m.id));
          for(const [id,s] of this.sh.msg)if(s.parent===c.id&&!ids.has(id)){ops.push({k:'msg',id,del:true});commits.push({kind:'msg',id,del:true})}
          for(const m of c.msgs)one('msg',m,c.id)}}
    }
    // files: documents made in the app are uploaded; everything else about a file is an ordinary change
    const files=ws.files||[],cur=new Set(files.map(f=>f.id));
    for(const id of this.sh.file.keys())if(!cur.has(id)){ops.push({k:'file',id,del:true});commits.push({kind:'file',id,del:true})}
    for(const f of files.slice().reverse()){
      if(!this.sh.file.has(f.id)){if(!f._up&&!f.blob||(f.text&&!f._up))uploads.push(f);continue}
      one('file',f)}
    return {ops,commits,uploads}},
  pendingCount(){if(!SRV.ready||!W())return 0;const d=this.diff(W());return d.ops.length+d.uploads.length},

  /* ----- sending ----- */
  touch(){if(!SRV.ready)return;clearTimeout(this.timer);this.timer=setTimeout(()=>this.flush().catch(()=>{}),350)},
  kick(){if(!SRV.ready)return;clearTimeout(this.retryT);this.flush().catch(()=>{}).then(()=>this.kickPull())},
  flush(){
    if(this.flushing){this.again=true;return this.flushing}
    this.flushing=(async()=>{try{do{this.again=false;await this.flushOnce()}while(this.again)}finally{this.flushing=null}})();
    return this.flushing},
  async flushOnce(){
    if(!SRV.ready||SRV.checking||!db||!W())return;   // shown from the device copy: nothing is sent until the server has confirmed who this is
    const wid=db.cur;
    try{
      await this.syncProfile();
      const {ops,commits,uploads}=this.diff(W());
      /* batches of at most 100 changes and about 1 MB of text, so a request never nears Vercel's 4.5 MB body limit */
      const batches=[];let bo=[],bc=[],bn=0;
      ops.forEach((op,i)=>{const n=JSON.stringify(op).length;if(bo.length&&(bo.length>=100||bn+n>1e6)){batches.push([bo,bc]);bo=[];bc=[];bn=0}bo.push(op);bc.push(commits[i]);bn+=n});
      if(bo.length)batches.push([bo,bc]);
      for(const [part,cm] of batches){
        const res=await POST(WU('/sync/push'),{ops:part});
        if(db.cur!==wid)return;
        const ok=new Set(res.applied.map(a=>a.k+':'+a.id));
        cm.forEach(c=>{if(ok.has(c.kind+':'+c.id))this.commit(c)});
        let shown=0;for(const rj of res.rejected){this.rejected(rj,shown<2);shown++}
        for(const p of res.patches||[])this.patch(p);
        if(res.rejected.length||(res.patches||[]).length)bgRerender();
      }
      for(const f of uploads){if(db.cur!==wid)return;await this.upload(f)}
      this.retryN=0;this.persist();this.saveCopy()
    }catch(e){
      if(e instanceof ApiError){
        if(e.status===0||e.status>=500||e.status===429){this.retry(e.status===429?15000:0);this.persist();this.saveCopy();throw e}
        if((e.status===404&&/not_found/.test(e.code))||(e.status===403&&e.code==='suspended')){this.lost();return}
        if(e.status!==401){toast(e.message,'err')}
      }else console.error(e);
      throw e}},
  retry(ms){clearTimeout(this.retryT);const wait=ms||Math.min(30000,2000*Math.pow(2,this.retryN++));this.retryT=setTimeout(()=>this.flush().catch(()=>{}),wait)},
  commit(c){
    if(c.del){this.sh[c.kind].delete(c.id);if(c.kind==='chat')for(const [id,s] of [...this.sh.msg])if(s.parent===c.id)this.sh.msg.delete(id);return}
    this.sh[c.kind].set(c.id,{f:c.f,parent:c.parent})},
  rejected(rj,say){
    const {k,id,code,message,current}=rj;
    if(current&&current.deleted)this.removeLocal(k,id);
    else if(current&&current.data)this.applyUpsert(current,true);
    else this.removeLocal(k,id);
    if(say&&message&&!/^(gone|not_found|exists|server_owned)$/.test(code))toast(message,'err')},
  patch(p){
    const e=this.find(p.k,p.id);if(!e)return;Object.assign(e,p.set);
    const s=this.sh[p.k].get(p.id),hide=HIDE[p.k]||[];if(s)for(const k in p.set)if(!hide.includes(k))s.f[k]=JSON.stringify(p.set[k])},
  removeLocal(kind,id){
    if(kind==='msg'){for(const c of W().chats){const i=c.msgs.findIndex(m=>m.id===id);if(i>-1)c.msgs.splice(i,1)}this.sh.msg.delete(id);return}
    const l=W()[COLL[kind]];if(l){const i=l.findIndex(x=>x.id===id);if(i>-1)l.splice(i,1)}
    this.sh[kind]&&this.sh[kind].delete(id);
    if(kind==='chat')for(const [mid,s] of [...this.sh.msg])if(s.parent===id)this.sh.msg.delete(mid)},
  async upload(f){
    f._up=true;
    try{
      const j=await POST(WU('/files/doc'),{id:f.id,name:f.name,text:f.text||'',folder:f.folder||null,vis:f.vis==='shared'?'shared':'private'});
      const keep=f.text;Object.assign(f,j.file.data);f.text=keep;delete f._up;
      this.sh.file.set(f.id,{f:fieldsOf('file',f)});bgRerender()
    }catch(e){
      delete f._up;
      if(e instanceof ApiError&&e.status>0&&e.status<500&&e.status!==429&&e.status!==401){toast(e.message,'err');this.removeLocal('file',f.id);bgRerender();return}
      throw e}},
  async syncProfile(){
    if(!this.prof)return;const cur=profOf(),body={};
    for(const k in cur)if(cur[k]!==this.prof[k]&&cur[k])body[k]=cur[k];
    const ps=JSON.stringify(prefsOf());
    if(ps!==this.prof.prefs){const a=prefsOf(),b=JSON.parse(this.prof.prefs||'{}'),p={};for(const k in a)if(JSON.stringify(a[k])!==JSON.stringify(b[k]))p[k]=a[k];if(Object.keys(p).length)body.prefs=p}
    if(!Object.keys(body).length)return;
    const r=await PATCH('/api/auth/me',body);
    this.prof={...cur,prefs:ps};SRV.user=r.user},

  /* ----- receiving ----- */
  kickPull(){clearTimeout(this.pullT);this.pullT=setTimeout(()=>this.pull().catch(()=>{}),120)},
  pull(){
    if(this.pullP){this.pullAgain=true;return this.pullP}
    this.pullP=(async()=>{try{do{this.pullAgain=false;await this.pullOnce()}while(this.pullAgain)}finally{this.pullP=null}})();
    return this.pullP},
  async pullOnce(){
    if(!SRV.ready||SRV.checking||!db||!W())return;
    const wid=db.cur;let more=true,changed=false;this.msgNote={chat:new Map(),kinds:new Set(),ap:new Set()};this.early=[];
    while(more){
      let r;
      try{r=await GET(WU('/sync/pull?cursor='+this.cursor))}
      catch(e){if(e instanceof ApiError&&(e.status===404||(e.status===403&&e.code==='suspended'))){this.lost();return}throw e}
      if(db.cur!==wid)return;
      changed=this.applyPull(r)||changed;this.cursor=r.cursor;more=r.more}
    const n=this.msgNote;this.msgNote=null;
    if(changed){afterRemote(n);this.saveCopy()}},
  applyPull(r){
    let ch=false;
    for(const d of r.deletes||[])ch=this.applyDelete(d)||ch;
    /* Changes come in the order they were last made, so a chat written to after its messages arrives after them. Messages go
       last, and one whose chat is on a later page waits for it; otherwise it would be dropped and the chat shown without it. */
    for(const e of r.upserts||[])if(e.k!=='msg')ch=this.applyUpsert(e,false)||ch;
    const msgs=[...(this.early||[]),...(r.upserts||[]).filter(e=>e.k==='msg')];this.early=[];
    for(const e of msgs){if(W().chats.some(c=>c.id===e.parent))ch=this.applyUpsert(e,false)||ch;else this.early.push(e)}
    ch=applyMeta(r.meta)||ch;
    return ch},
  applyDelete(d){
    const had=!!this.find(d.k,d.id);
    if(d.k==='msg'){const c=W().chats.find(x=>x.id===d.parent);if(c){const i=c.msgs.findIndex(m=>m.id===d.id);if(i>-1)c.msgs.splice(i,1)}this.sh.msg.delete(d.id);if(had)this.note('msg',{chat:d.parent,m:null});return had}
    if(d.k==='file'){KEEP.del(KEEP.key(d.id));try{const u=urlCache.get(d.id);if(u){URL.revokeObjectURL(u);urlCache.delete(d.id)}}catch(e){}}
    this.removeLocal(d.k,d.id);if(had)this.note(d.k);return had},
  note(kind,x){const n=this.msgNote;if(!n)return;n.kinds.add(kind);if(kind==='msg'&&x)n.chat.set(x.chat,x.m||null)},
  applyUpsert(e,force){
    const kind=e.k;
    if(kind==='msg'){
      const chat=W().chats.find(c=>c.id===e.parent);if(!chat)return false;
      let m=chat.msgs.find(x=>x.id===e.id);
      if(!m){m={id:e.id,...e.data};chat.msgs.push(m);this.sh.msg.set(e.id,{f:fieldsOf('msg',m),parent:chat.id});this.note('msg',{chat:chat.id,m});return true}
      const c=this.mergeInto('msg',m,e.data,force);if(c)this.note('msg',{chat:chat.id,m});return c}
    const coll=COLL[kind];if(!coll)return false;
    const list=W()[coll];let obj=list.find(x=>x.id===e.id);
    if(!obj){
      obj={id:e.id,...e.data};if(kind==='chat')obj.msgs=[];
      if(kind==='file'&&obj.blob)obj.text='';
      if(NEWEST.has(kind))list.unshift(obj);else list.push(obj);
      this.sh[kind].set(e.id,{f:fieldsOf(kind,obj)});this.note(kind);if(kind==='approval')this.msgNote&&this.msgNote.ap.add(e.id);return true}
    const c=this.mergeInto(kind,obj,e.data,force);if(c){this.note(kind);if(kind==='approval')this.msgNote&&this.msgNote.ap.add(e.id)}return c},
  mergeInto(kind,obj,data,force){
    let sh=this.sh[kind].get(obj.id);if(!sh){sh={f:fieldsOf(kind,obj),parent:undefined};this.sh[kind].set(obj.id,sh)}
    const hide=HIDE[kind]||[];let changed=false;
    if(kind==='file'&&'edited' in data&&data.edited!==obj.edited){
      const u=urlCache.get(obj.id);if(u){URL.revokeObjectURL(u);urlCache.delete(obj.id)}   // the preview made from the old contents
      if(obj.text){obj.text='';changed=true}}
    for(const k of new Set([...Object.keys(data),...Object.keys(sh.f)])){
      if(k==='id'||k==='msgs'||k[0]==='_')continue;
      const has=k in data,rs=has?JSON.stringify(data[k]):undefined;
      if(hide.includes(k)){if(has&&JSON.stringify(obj[k])!==rs){obj[k]=data[k];changed=true}continue}
      const ls=k in obj&&obj[k]!==undefined?JSON.stringify(obj[k]):undefined;
      if(!force&&ls!==sh.f[k])continue;   // an edit of mine that has not been sent yet wins for now
      if(!has){if(k in obj){delete obj[k];changed=true}delete sh.f[k];continue}
      if(ls!==rs){obj[k]=data[k];changed=true}
      sh.f[k]=rs}
    if(kind==='todo')for(const k of HIDE.todo)if(k in obj&&!(k in data)){delete obj[k];changed=true}   // the server took it away (a to-do sent back, or reassigned)
    return changed},
  lost(){
    this.stop();SRV.ready=false;SRV.checking=false;KEEP.clear();
    const gone=db.cur;
    GET('/api/auth/me').then(r=>{setUser(r.user);
      const was=SRV.workspaces.find(x=>x.id===gone),why=was&&was.suspended?'An admin paused your access to '+(was.name||'that workspace')+'.':'That workspace is no longer available to you.';
      const w=SRV.workspaces.find(x=>x.id!==gone&&!x.suspended);   // a paused workspace cannot be opened: go to another one
      if(w)return loadWorkspace(w.id,{keepRoute:false}).then(()=>toast(why,'err'));return finishNoWorkspace().then(()=>toast(why,'err'))}).catch(()=>{})},

  /* ----- live updates ----- */
  helperBusy(){const w=W();return !!w&&(w.chats||[]).some(c=>(c.msgs||[]).some(m=>m.state==='working'))},
  start(){
    this.stop();const wid=db.cur;
    if(window.EventSource&&!(SRV.cfg&&SRV.cfg.live==='poll')){
      const es=new EventSource(WU('/events'));this.es=es;
      es.onmessage=ev=>{let j=null;try{j=JSON.parse(ev.data)}catch(_){}if(j&&j.t==='bye')return;if(j&&j.t==='hello'){this.kick();return}this.kickPull()};
      es.onerror=()=>{if(es.readyState===2&&this.es===es){this.es=null;setTimeout(async()=>{if(!SRV.ready||db.cur!==wid)return;if(await refreshSession())this.start();else GET('/api/auth/me').catch(()=>{})},3000)}}}
    /* safety-net polling, checked every 2.5 s: once a minute beside a live stream; without one, every 2.5 s while a helper
       is replying and every 15 s (polling mode) or 20 s (stream lost) otherwise */
    this.pollN=0;
    this.pollT=setInterval(()=>{
      if(document.hidden)return;this.pollN++;
      const every=this.es?24:this.helperBusy()?1:(SRV.cfg&&SRV.cfg.live==='poll')?6:8;
      if(this.pollN%every)return;
      if(this.pendingCount())this.kick();else this.pull().catch(()=>{})},2500)},
  stop(){clearTimeout(this.timer);clearTimeout(this.retryT);clearTimeout(this.pullT);clearInterval(this.pollT);if(this.es){try{this.es.close()}catch(e){}this.es=null}},

  /* ----- keep unsent edits across a reload or a dropped connection ----- */
  cacheKey(){return 'aiki.srv.'+(SRV.user?SRV.user.id:'x')+'.'+(db&&db.cur)},
  persist(){
    if(!SRV.ready||!db||!W()||!this.prof)return;
    try{
      const d=this.diff(W());
      if(!d.ops.length&&!d.uploads.length&&JSON.stringify(profOf())===JSON.stringify({name:this.prof.name,lang:this.prof.lang,tz:this.prof.tz})){localStorage.removeItem(this.cacheKey());return}
      const sh={};for(const k in this.sh)sh[k]=[...this.sh[k]];
      localStorage.setItem(this.cacheKey(),JSON.stringify({v:CACHE_V,ws:W(),sh,cursor:this.cursor,prof:this.prof}))
    }catch(e){}},
  restore(wid){
    try{
      const j=JSON.parse(localStorage.getItem('aiki.srv.'+SRV.user.id+'.'+wid)||'null');
      if(!j||j.v!==CACHE_V||!j.ws||j.ws.id!==wid)return null;return j
    }catch(e){return null}},
  revive(j){ensureWs(j.ws);this.reset();for(const k in j.sh)this.sh[k]=new Map(j.sh[k]);this.cursor=j.cursor||0;this.prof=j.prof||null},

  /* ----- a copy of the open workspace, so the installed app can open with no connection ----- */
  offT:null,
  saveCopy(){
    if(!SRV.ready||!SRV.user||!db||!W()||!this.prof||(typeof PWA!=='undefined'&&!PWA.on()))return;
    KEEP.warmSoon();
    clearTimeout(this.offT);
    this.offT=setTimeout(()=>{
      if(!SRV.ready||!SRV.user||!db||!W()||!this.prof)return;
      try{
        const sh={};for(const k in this.sh)sh[k]=[...this.sh[k]];
        kv.put(OFFLINE_KEY,JSON.stringify({v:CACHE_V,t:Date.now(),user:SRV.user,wid:db.cur,ws:W(),sh,cursor:this.cursor,prof:this.prof})).catch(()=>{})
      }catch(e){}},1500)},
  async loadCopy(){
    try{const j=JSON.parse((await kv.get(OFFLINE_KEY))||'null');return j&&j.v===CACHE_V&&j.user&&j.ws&&j.ws.id===j.wid?j:null}catch(e){return null}},
  dropCopy(){clearTimeout(this.offT);KEEP.clear();return kv.del(OFFLINE_KEY)}
};
addEventListener('pagehide',()=>{try{Sync.persist()}catch(e){}});
document.addEventListener('visibilitychange',()=>{if(document.hidden){try{Sync.persist();Sync.saveCopy()}catch(e){}}else if(SRV.ready){Sync.kick()}});

/* ---------- workspace details that come from the server and are not edited as items ---------- */
function applyMeta(m){
  if(!m)return false;const ws=W();let ch=false;
  const chg=new Set(),set=(k,v)=>{if(JSON.stringify(ws[k])!==JSON.stringify(v)){ws[k]=v;ch=true;chg.add(k)}};
  if(m.name!==undefined&&!(ws._nameDirty))set('name',m.name);
  if(m.rules!==undefined)set('rules',m.rules);if(m.scores!==undefined)set('scores',m.scores);if(m.board!==undefined)set('board',m.board);if(m.ledger!==undefined)set('ledger',m.ledger);if(m.policyAcks!==undefined)set('policyAcks',m.policyAcks);if(m.pollVotes!==undefined)set('pollVotes',m.pollVotes);const oldTalk=ws.talk,oldCalls=ws.calls;if(m.talk!==undefined)set('talk',m.talk);if(m.calls!==undefined)set('calls',m.calls);
  set('members',m.members);set('apps',m.apps);set('usage',m.usage);set('ai',m.ai);set('role',m.role);set('plan',m.plan);set('planStatus',m.planStatus);set('planRenews',m.planRenews);set('template',m.template);
  if(m.tz)ws.tz=m.tz;if(m.seq>ws.seq)ws.seq=m.seq;if(m.created)ws.created=m.created;
  if(db.settings.plan!==m.plan){db.settings.plan=m.plan;ch=true}
  if(['plan','planStatus','planRenews','members','usage'].some(k=>chg.has(k))){  // the billing screen caches limits and usage: keep it fresh
    if(typeof route!=='undefined'&&route&&route.name==='settings'&&['billing','members'].includes(route.params[0]))loadBilling();else SRV.billing=null}
  if(chg.has('talk')&&typeof talkMetaChanged==='function')talkMetaChanged(oldTalk,ws.talk);
  if(chg.has('calls')&&typeof callsMetaChanged==='function')callsMetaChanged(oldCalls,ws.calls);
  return ch}
function afterRemote(n){
  refreshChrome();attAfterSync();wbLoad();
  if(!n){bgRerender();return}
  if(route.name==='chat'){
    // update the open conversation in place so typing and scrolling are not disturbed
    for(const [cid,m] of n.chat)if(m&&cid===ui.chatId)patchMsg(cid,m);
    n.ap.forEach(id=>refreshApproval(id));
    if(n.kinds.has('chat')){const h=$('.chat-hist');if(h){const b=h.querySelector('[data-act=newChat]');h.innerHTML='';b&&h.appendChild(b);h.insertAdjacentHTML('beforeend',histHtml())}}
    updateSendBtn();
    if(n.kinds.has('helper')||(ui.chatId&&!curChat()))bgRerender();
    return}
  bgRerender()}
