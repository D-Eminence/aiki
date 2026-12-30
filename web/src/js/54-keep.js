/* ================= Aiki: what is kept on this device so it opens at once =================
   Documents that were opened (and the most recent ones, fetched quietly) and the last answer of the Applications page are
   kept in IndexedDB. A kept document is used while it matches what the workspace lists (same change time and size). With no
   connection the kept copy is used whatever its age. All of it is removed on sign-out, when a session ends and when a
   workspace is no longer open to this person (Sync.dropCopy and Sync.lost). */
const KEEP={
  TOTAL:80*1048576,ONE:20*1048576,db:null,opening:null,flying:new Map(),timer:null,gen:0,warming:false,
  on(){return !!(SRV.on&&PWA.on()&&window.indexedDB)},
  open(){
    if(this.db)return Promise.resolve(this.db);if(this.opening)return this.opening;
    this.opening=new Promise((res,rej)=>{try{const r=indexedDB.open('aiki-kept',1);
      r.onupgradeneeded=()=>{r.result.createObjectStore('b');r.result.createObjectStore('m')};
      r.onsuccess=()=>{this.db=r.result;res(this.db)};r.onerror=()=>rej(r.error)}catch(e){rej(e)}}).finally(()=>{this.opening=null});
    return this.opening},
  async tx(mode,fn){const d=await this.open();return new Promise((res,rej)=>{const t=d.transaction(['b','m'],mode),out=fn(t.objectStore('b'),t.objectStore('m'));t.oncomplete=()=>res(out);t.onerror=t.onabort=()=>rej(t.error)})},
  key(id){return (SRV.user?SRV.user.id:'x')+':'+db.cur+':'+id},
  ver(f){return (f.edited||f.at||0)+':'+(f.size||0)},
  async meta(k){try{const o=await this.tx('readonly',(b,m)=>m.get(k));return o.result||null}catch(e){return null}},
  async get(k){try{const o=await this.tx('readonly',(b,m)=>({b:b.get(k),m:m.get(k)}));return o.m.result&&o.b.result!==undefined?{v:o.m.result.v,val:o.b.result}:null}catch(e){return null}},
  async put(k,v,val,size){
    if(!this.on()||size>this.ONE)return;
    try{await this.tx('readwrite',(b,m)=>{b.put(val,k);m.put({v,size,t:Date.now()},k)});await this.trim()}catch(e){}},
  async used(k){try{await this.tx('readwrite',(b,m)=>{const q=m.get(k);q.onsuccess=()=>{if(q.result)m.put({...q.result,t:Date.now()},k)}})}catch(e){}},
  async del(k){try{await this.tx('readwrite',(b,m)=>{b.delete(k);m.delete(k)})}catch(e){}},
  clear(){this.gen++;clearTimeout(this.timer);return this.tx('readwrite',(b,m)=>{b.clear();m.clear()}).catch(()=>{})},
  /* over the limit: the ones not used for longest go first */
  async trim(){
    const o=await this.tx('readonly',(b,m)=>({k:m.getAllKeys(),v:m.getAll()}));
    const all=o.k.result.map((k,i)=>({k,...o.v.result[i]})).sort((a,b)=>a.t-b.t);
    let sum=all.reduce((n,x)=>n+(x.size||0),0);
    for(const x of all){if(sum<=this.TOTAL)break;await this.del(x.k);sum-=x.size||0}},

  /* the contents of a file in the workspace: the kept copy when it is current, else the server's (which is then kept) */
  file(id){
    const f=fileById(id),k=this.key(id),ver=f?this.ver(f):'',url=WU('/files/'+encodeURIComponent(id)+'/content'),fk=k+'|'+ver;
    if(this.flying.has(fk))return this.flying.get(fk);
    const p=(async()=>{
      const hit=this.on()?await this.get(k):null;
      if(hit&&hit.v===ver){this.used(k);return hit.val}
      const gen=this.gen;
      try{
        const r=await apiRaw('GET',url);
        if(!r.ok){if(r.status>=500&&hit)return hit.val;if(r.status===404||r.status===403)this.del(k);return null}
        const b=await r.blob();if(f&&gen===this.gen)await this.put(k,ver,b,b.size);return b
      }catch(e){return hit?hit.val:null}
    })().finally(()=>this.flying.delete(fk));
    this.flying.set(fk,p);return p},

  /* small answers from the server, shown at once next time while a fresh one is asked for */
  async data(name){const h=this.on()?await this.get(this.key('~'+name)):null;return h?h.val:null},
  keepData(name,val){try{return this.put(this.key('~'+name),'data',val,JSON.stringify(val).length)}catch(e){return Promise.resolve()}},

  /* fetch the most recent documents before they are asked for: less on a phone, nothing when data saving is on */
  warmSoon(){clearTimeout(this.timer);this.timer=setTimeout(()=>this.warm().catch(()=>{}),4000)},
  async warm(){
    if(this.warming||!this.on()||!SRV.ready||!SRV.online||SRV.checking||document.hidden)return;
    const c=navigator.connection||{};if(c.saveData||/2g$/.test(c.effectiveType||''))return;
    const phone=c.type?c.type==='cellular':matchMedia('(pointer:coarse)').matches,one=(phone?2:6)*1048576;
    let left=(phone?8:30)*1048576;
    const ws=db.cur,gen=this.gen;this.warming=true;
    try{
      const recent=W().files.filter(f=>f.blob&&(f.size||0)<=one).sort((a,b)=>(b.edited||b.at)-(a.edited||a.at)).slice(0,30);
      for(const f of recent){
        if(db.cur!==ws||gen!==this.gen||!SRV.ready||!SRV.online||document.hidden)break;
        if((f.size||0)>left)continue;left-=f.size||0;
        const m=await this.meta(this.key(f.id));if(m&&m.v===this.ver(f))continue;
        await this.file(f.id)}
    }finally{this.warming=false}}
};
