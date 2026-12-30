/* ================= Aiki: server connection (API client) =================
   The same page works two ways. Opened as a file it is the offline app (data in this browser).
   Served by the Aiki server it signs in, syncs with the server and lets the server run helpers and routines. */
const SRV={on:false,cfg:null,user:null,workspaces:[],ready:false,online:true,fromCopy:false,authMsg:'',checking:false};
class ApiError extends Error{constructor(status,code,message,body){super(message);this.status=status;this.code=code||'error';this.body=body||null;this.friendly=message}}
/* A guest on a meeting (someone outside the workspace who typed the PIN) has no account: their pass goes with every call-room request instead */
const GUEST={pass:'',wid:'',cid:''};
let _refresh=null;
function refreshSession(){
  if(_refresh)return _refresh;
  _refresh=fetch('/api/auth/refresh',{method:'POST',credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}}).then(r=>r.ok).catch(()=>false);
  _refresh.finally(()=>setTimeout(()=>{_refresh=null},50));
  return _refresh}
const NO_REFRESH=/^\/api\/auth\/(login|signup|refresh|forgot|reset|verify|resend)\b/;
async function apiRaw(method,path,body,o={}){
  const opt={method,credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}};
  if(GUEST.pass&&path.startsWith('/api/w/'))opt.headers['X-Meet-Pass']=GUEST.pass;
  if(o.keepalive)opt.keepalive=true;
  if(typeof FormData!=='undefined'&&body instanceof FormData)opt.body=body;
  else if(typeof Blob!=='undefined'&&body instanceof Blob){opt.headers['content-type']='application/octet-stream';opt.body=body}
  else if(body!==undefined){opt.headers['content-type']='application/json';opt.body=JSON.stringify(body)}
  let r;
  try{r=await fetch(path,opt)}catch(e){setOnline(false);throw new ApiError(0,'offline','You are offline. Your changes are kept on this device and will sync when you are back online.')}
  setOnline(true);
  if(r.status===401&&!o.retried&&!GUEST.pass&&!NO_REFRESH.test(path)){
    if(await refreshSession())return apiRaw(method,path,body,{...o,retried:true});
    sessionLost();
  }
  return r}
async function api(method,path,body,o={}){
  const r=await apiRaw(method,path,body,o);
  let j=null;try{j=await r.json()}catch(e){}
  if(!r.ok){const er=(j&&j.error)||{};throw new ApiError(r.status,er.code,er.message||(r.status===429?'Too many requests. Wait a moment and try again.':r.status>=500?'The server had a problem. Try again in a moment.':'Something went wrong.'),j)}
  return j}
const GET=(p,o)=>api('GET',p,undefined,o), POST=(p,b,o)=>api('POST',p,b===undefined?{}:b,o), PATCH=(p,b)=>api('PATCH',p,b), PUT=(p,b,o)=>api('PUT',p,b,o), DEL=(p)=>api('DELETE',p);
const WU=(p='')=>'/api/w/'+encodeURIComponent(db.cur)+p;
function setOnline(v){if(SRV.online===v)return;SRV.online=v;if(typeof refreshChrome==='function'&&db&&SRV.ready)refreshChrome();if(v&&SRV.ready&&typeof Sync!=='undefined'){Sync.kick();if(SRV.fromCopy&&typeof leaveCopyMode==='function')leaveCopyMode()}}
addEventListener('online',()=>setOnline(true));
addEventListener('offline',()=>setOnline(false));
let _lostShown=false;
function sessionLost(){
  if(!SRV.on||!SRV.user||_lostShown)return;_lostShown=true;
  try{Sync.persist()}catch(e){}Sync.stop();Sync.dropCopy();SRV.checking=false;if(typeof markIn==='function')markIn(false);SRV.user=null;SRV.ready=false;SRV.authMsg='Your session ended, so please sign in again. Changes you made while signed out are kept and will sync after you sign in.';
  setTimeout(()=>{_lostShown=false;renderGate()},0)}
