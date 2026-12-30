/* ---------- screenshots and links shared from a phone ---------- */
const AP_BOX='shared-inbox';
let apSending=false;
/* a big screenshot is made smaller before it is sent: the words stay readable and the upload stays quick */
async function apShrink(blob){
  if(!/^image\//.test(blob.type)||blob.size<1500000)return blob;
  try{const bm=await createImageBitmap(blob),k=Math.min(1,1400/bm.width,3000/bm.height),c=document.createElement('canvas');
    c.width=Math.round(bm.width*k);c.height=Math.round(bm.height*k);
    const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.drawImage(bm,0,0,c.width,c.height);bm.close();
    const out=await new Promise(res=>c.toBlob(res,'image/jpeg',.85));
    return out&&out.size<blob.size?out:blob}catch(e){return blob}}
async function apSendShared(blob){const r=await api('POST',WU('/applications/share'),await apShrink(blob));if(r&&r.id)AP.sent.add(r.id)}
async function apTakeShared(){
  if(apSending||!SRV.on||!SRV.user||!window.caches)return;
  apSending=true;
  try{const box=await caches.open(AP_BOX),keys=await box.keys();let sent=0;
    for(const k of keys){
      const res=await box.match(k);if(!res){await box.delete(k);continue}
      try{await apSendShared(await res.blob());sent++;await box.delete(k)}
      catch(e){toast(e.message||'That could not be added.','err');if(e.status&&e.status<500)await box.delete(k);else break}}   /* kept for later when the connection or server failed */
    if(sent){toast(sent===1?'Added. Aiki is reading it.':sent+' added. Aiki is reading them.');AP.seen='';await apLoad()}}
  catch(e){}
  apSending=false}
A.apShot=()=>{const f=document.createElement('input');f.type='file';f.accept='image/png,image/jpeg,image/webp';f.multiple=true;f.id='ap_shot';f.style.display='none';
  f.onchange=async()=>{let sent=0;for(const file of [...f.files].slice(0,20)){try{await apSendShared(file);sent++}catch(e){toast(e.message||'That could not be added.','err')}}
    f.remove();if(sent){toast(sent===1?'Added. Aiki is reading it.':sent+' added. Aiki is reading them.');AP.seen='';await apLoad()}};
  document.getElementById('ap_shot')?.remove();document.body.appendChild(f);f.click()};
let AP_NEW_KEY=null;
const apShareUrl=()=>location.origin+'/api/share';
function apKeyShow(key){
  return `<div class="ak-stack" style="gap:8px"><label class="ak-help" for="ap_k">Your key (shown only now)</label><input id="ap_k" class="ak-input" readonly value="Bearer ${esc(key)}"></div>`}
A.apPhone=()=>{AP_NEW_KEY=null;const has=!!(AP.data&&AP.data.settings.shareKey);
  const d=dialog({title:'Share from your phone',wide:true,body:`<p style="margin:0"><strong>Android:</strong> install Aiki (browser menu, then “Install app”). Then in Instagram or your photos, press Share and choose Aiki.</p>
  <p style="margin:0"><strong>iPhone:</strong> make this shortcut once, in the Shortcuts app.</p>
  <ol style="margin:0;padding-left:1.2em;line-height:28px"><li>Press <b>+</b> and name it <b>Send to Aiki</b>.</li><li>In its details (ⓘ), turn on <b>Show in Share Sheet</b>.</li><li>Add the action <b>Get Contents of URL</b>, with this address: <code style="overflow-wrap:anywhere">${esc(apShareUrl())}</code></li><li>Open its options. Method: <b>POST</b>. Add a header named <b>Authorization</b> and paste your key as its value.</li><li>Request Body: <b>Form</b>. Add a <b>File</b> field named <b>item</b> and set it to <b>Shortcut Input</b>.</li><li>Add the action <b>Show Result</b>.</li></ol>
  <div id="ap_key"></div><p class="ak-help" style="margin:0">Aiki never keeps the picture. The copy in your phone’s gallery is yours to delete. The key can only add to your list; keep it to yourself.${has?' Showing a new key turns the old one off.':''}</p>`,
    actions:[{label:'Copy the address',kind:'secondary',fn:async()=>{await apCopy(apShareUrl(),'Address copied.');return false}},
      {label:has?'New key':'Get my key',kind:'secondary',fn:async()=>{try{if(!AP_NEW_KEY){AP_NEW_KEY=(await POST(WU('/applications/share-key'))).key;d.el.querySelector('#ap_key').innerHTML=apKeyShow(AP_NEW_KEY);if(AP.data)AP.data.settings.shareKey=true}
          await apCopy('Bearer '+AP_NEW_KEY,'Key copied. Paste it as the Authorization value.')}catch(e){toast(e.message,'err')}return false}},
      ...(has?[{label:'Turn key off',kind:'ghost',fn:async()=>{try{await DEL(WU('/applications/share-key'));AP.data.settings.shareKey=false;toast('The key is off.')}catch(e){toast(e.message,'err')}}}]:[]),
      {label:'Done'}]})};
