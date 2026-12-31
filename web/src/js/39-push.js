/* ================= Aiki: notifications when the app is closed (Web Push) =================
   Settings > Notifications has a card that signs this device up: phone, laptop or another browser. The server then sends messages, work for
   you, meetings and reminders to every signed-up device, even when Aiki is not open. The server makes its own key (GET /api/push/key), so
   nothing has to be set up by hand. iPhones and iPads only allow it for an app added to the Home Screen. */
const PUSH={st:'',busy:false,checked:false};
const pushOk=()=>!!(SRV.on&&location.protocol!=='file:'&&'serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window&&PWA.on());
function pushKeyBytes(b64u){const p='='.repeat((4-b64u.length%4)%4),b=atob((b64u+p).replace(/-/g,'+').replace(/_/g,'/'));return Uint8Array.from(b,c=>c.charCodeAt(0))}
async function pushReg(){
  const ready=navigator.serviceWorker.ready,late=new Promise((_,no)=>setTimeout(()=>no(new Error('The app is still starting. Try again in a moment.')),8000));
  return Promise.race([ready,late])}
/* what this device is doing right now: unsupported, ios (needs installing first), denied, off, on */
async function pushCheck(){
  if(!pushOk()){PUSH.st=PWA.ios()&&!PWA.standalone()?'ios':'unsupported';PUSH.checked=true;return}
  if(Notification.permission==='denied'){PUSH.st='denied';PUSH.checked=true;return}
  try{const reg=await navigator.serviceWorker.getRegistration('/');const sub=reg&&await reg.pushManager.getSubscription();PUSH.st=sub?'on':'off'}catch(e){PUSH.st='off'}
  PUSH.checked=true}
const pushScreen=()=>route&&route.name==='settings'&&route.params[0]==='notifications';
const pushRedraw=()=>{if(pushScreen())renderCurrent()};
A.pushOn=async()=>{
  if(PUSH.busy)return;PUSH.busy=true;pushRedraw();
  try{
    const perm=Notification.permission==='granted'?'granted':await Notification.requestPermission();
    if(perm!=='granted'){PUSH.st=perm==='denied'?'denied':'off';if(perm==='denied')toast('Your browser is blocking notifications for Aiki.','err');return}
    const reg=await pushReg(),{key}=await GET('/api/push/key');
    let sub=await reg.pushManager.getSubscription();
    if(!sub){
      try{sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:pushKeyBytes(key)})}
      catch(e){ // an old sign-up made with another key blocks a new one: drop it and try once more
        const old=await reg.pushManager.getSubscription();if(old)await old.unsubscribe();
        sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:pushKeyBytes(key)})}}
    const j=sub.toJSON();
    await POST('/api/push/subscribe',{endpoint:j.endpoint,keys:j.keys});
    if(db.settings.notif.push===false)mut(d=>{d.settings.notif.push=true});
    PUSH.st='on';toast('Notifications are on for this device.')}
  catch(e){PUSH.st=Notification.permission==='denied'?'denied':'off';toast((e&&e.message)||'Could not turn notifications on. Try again.','err')}
  finally{PUSH.busy=false;pushRedraw()}};
async function pushLeave(){   // this device stops getting notifications (also used when someone signs out)
  try{
    if(!('serviceWorker' in navigator))return;
    const reg=await navigator.serviceWorker.getRegistration('/'),sub=reg&&reg.pushManager&&await reg.pushManager.getSubscription();
    if(sub){try{await POST('/api/push/unsubscribe',{endpoint:sub.endpoint})}catch(e){}try{await sub.unsubscribe()}catch(e){}}
  }catch(e){}
  PUSH.st=PUSH.st==='on'?'off':PUSH.st}
A.pushOff=async()=>{
  if(PUSH.busy)return;PUSH.busy=true;pushRedraw();
  try{await pushLeave();toast('Notifications are off for this device.')}finally{PUSH.busy=false;pushRedraw()}};
A.pushTest=async()=>{
  if(PUSH.busy)return;PUSH.busy=true;pushRedraw();
  try{const r=await POST('/api/push/test',{});toast(r.sent?'Sent. It should show up on your devices in a moment.':'No device is signed up yet.',r.sent?undefined:'err')}
  catch(e){errToast(e)}
  finally{PUSH.busy=false;pushRedraw()}};
A.remindToggle=el=>{const k=el.dataset.k,on=db.settings.notif[k]!==false;mut(d=>{d.settings.notif[k]=!on})};

/* the card on the Notifications settings tab */
function pushCard(){
  if(!PUSH.checked&&!PUSH.busy)pushCheck().then(pushRedraw);
  const st=PUSH.st,b=PUSH.busy?' disabled':'';
  let head,body='';
  if(!PUSH.checked){head='Checking this device…'}
  else if(st==='on'){head='On for this device';body=`<div class="wrap-row"><button type="button" class="ak-btn ak-btn--secondary" data-act="pushTest"${b}>Send a test</button><button type="button" class="ak-btn ak-btn--secondary" data-act="pushOff"${b}>Turn off on this device</button></div>`}
  else if(st==='off'){head='Off on this device';body=`<div><button type="button" class="ak-btn" data-act="pushOn"${b}>${PUSH.busy?'Turning on…':'Turn on for this device'}</button></div>`}
  else if(st==='denied'){head='Blocked by your browser';body=`<div class="ak-banner ak-banner--warn">${ic('alert','ak-ic--sm')}<span>Your browser is blocking notifications for Aiki. Allow them in the site settings next to the address bar, then come back here.</span></div>`}
  else if(st==='ios'){head='Add Aiki to your Home Screen first';body=`<p class="ak-help" style="margin:0">iPhones and iPads only allow notifications for apps on the Home Screen. Tap Share, then Add to Home Screen, open Aiki from there and come back to this page.</p>${PWA.canInstall()?`<div><button type="button" class="ak-btn ak-btn--secondary" data-act="installApp">Show me how</button></div>`:''}`}
  else{head='Not available in this browser';body=`<p class="ak-help" style="margin:0">This browser cannot show notifications when Aiki is closed. A recent Chrome, Edge, Firefox or Safari can.</p>`}
  return `<div class="ak-card ak-stack"><div><h3 class="ak-h3">When Aiki is closed</h3><p class="ak-help" style="margin:4px 0 0">Get messages, work given to you, meetings and reminders on this phone or computer even when Aiki is not open. Turn it on once on each device you use.</p></div><div class="ak-row">${ic('bell','ak-ic--sm')}<strong>${esc(head)}</strong></div>${body}</div>`}

/* the choices about reminders: all on unless switched off here */
function remindSwitches(){
  const n=db.settings.notif,on=k=>n[k]!==false,all=on('remind');
  const row=(k,t,h)=>sw('nf_'+k,all&&on(k),`<strong>${t}</strong><br><span class="ak-help">${h}</span>`,'remindToggle',`data-k="${k}"`,!all);
  return `<div class="ak-card ak-stack"><div><h3 class="ak-h3">Reminders</h3><p class="ak-help" style="margin:4px 0 0">Aiki can nudge you from time to time, on the devices where notifications are on. Times are in your own time zone.</p></div>
    ${sw('nf_remind',all,'<strong>Send me reminders</strong><br><span class="ak-help">The kinds below. Messages and work given to you still arrive at once.</span>','remindToggle','data-k="remind"')}
    ${row('remindDigest','Morning summary','About 8 AM: to-dos due today, overdue work, work waiting for your review, unread chat, new Inbox items and meetings today.')}
    ${row('remindWork','Afternoon nudge','About 3 PM, only if work due today, overdue, or waiting for your review is still open.')}
    ${row('remindApply','Application deadlines','In the morning, a week, three days and one day before an application closes, and on the day.')}
    ${row('remindMeet','Meetings and calls','An hour before and 10 minutes before a meeting you are invited to.')}
    ${row('remindChat','Chat you have not read','Messages that have waited 10 minutes. At most one reminder an hour.')}</div>`}
