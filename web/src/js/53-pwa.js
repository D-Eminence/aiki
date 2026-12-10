/* ================= Aiki: install and offline support =================
   Lets a phone or computer install Aiki like an app, and keeps a copy of the app itself on the device so it opens with no
   connection. The copy of the app is kept by the service worker (served from /sw.js, written in server/aiki/pwa.py).
   The data is kept by the sync engine (Sync.saveCopy in 02-sync.js, and bootFromCopy in 52-server.js). Only used when the page is served by an Aiki server. */
const PWA={
  prompt:null,
  standalone(){try{return matchMedia('(display-mode: standalone)').matches||matchMedia('(display-mode: minimal-ui)').matches||navigator.standalone===true}catch(e){return false}},
  ios(){const u=navigator.userAgent||'';return /iPad|iPhone|iPod/.test(u)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)},
  on(){return !!(SRV.on&&SRV.cfg&&SRV.cfg.pwa!==false)},
  /* is there something to offer? Chrome and Edge hand us a prompt; iPhones and iPads have none, so we explain the steps */
  canInstall(){return this.on()&&!this.standalone()&&(!!this.prompt||this.ios())},
  async install(){
    if(this.prompt){const p=this.prompt;this.prompt=null;try{p.prompt();await p.userChoice}catch(e){}return}
    if(this.ios())installSteps()},
  /* register the worker once the page has settled, so it never competes with opening the app */
  start(){
    if(!SRV.on||location.protocol==='file:')return;
    if(!this.on()){ // switched off on this server: clear out everything an earlier visit left on the device
      try{Sync.dropCopy()}catch(e){}
      if(!('serviceWorker' in navigator))return;
      navigator.serviceWorker.getRegistrations().then(rs=>rs.forEach(r=>r.unregister())).catch(()=>{});
      try{caches.keys().then(ks=>ks.forEach(k=>{if(k.startsWith('aiki-'))caches.delete(k)}))}catch(e){}
      return}
    /* the install files are only linked when an Aiki server is behind the page (the plain offline app has none) */
    for(const [rel,href] of [['manifest','/manifest.webmanifest'],['apple-touch-icon','/icons/apple-touch-icon.png']])if(!document.querySelector('link[rel="'+rel+'"]')){const l=document.createElement('link');l.rel=rel;l.href=href;document.head.appendChild(l)}
    if(!('serviceWorker' in navigator))return;
    const reg=()=>{navigator.serviceWorker.register('/sw.js',{scope:'/'}).catch(()=>{});
      try{if(navigator.storage&&navigator.storage.persist)navigator.storage.persist().catch(()=>{})}catch(e){}};
    if(document.readyState==='complete')reg();else addEventListener('load',reg,{once:true})}
};
addEventListener('beforeinstallprompt',e=>{e.preventDefault();PWA.prompt=e});
addEventListener('appinstalled',()=>{PWA.prompt=null;if(typeof toast==='function')toast('Aiki is installed. Open it from your home screen or apps list.')});

function installSteps(){
  dialog({title:'Install Aiki',body:`<ol class="ak-stack" style="margin:0;padding-left:1.3em;gap:8px;line-height:24px"><li>Tap the <strong>Share</strong> button in your browser (the square with an arrow pointing up).</li><li>Scroll down and tap <strong>Add to Home Screen</strong>.</li><li>Tap <strong>Add</strong>. Aiki now opens from your home screen like any other app, and works without a connection.</li></ol>`,actions:[{label:'Got it'}]})}

/* the row in the More menu (phone) and the card in Settings > About (desktop) */
function installRow(){return PWA.canInstall()?`<button type="button" class="ak-nav" style="background:none;border:0;width:100%;text-align:left" data-act="installApp" data-dclose>${ic('download')}Install Aiki on this device</button>`:''}
function installCard(){return PWA.canInstall()?`<div class="ak-card ak-stack"><strong>Install Aiki</strong><p class="ak-help" style="margin:0">Add Aiki to your home screen or apps list. It opens full screen like any other app and keeps working when your connection drops.</p><div><button type="button" class="ak-btn" data-act="installApp">${ic('download','ak-ic--sm')}Install Aiki</button></div></div>`:''}
A.installApp=()=>PWA.install();
