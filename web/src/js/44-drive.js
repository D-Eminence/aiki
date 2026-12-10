/* ================= Aiki: Google Drive, the files you choose =================
   When this server uses "picked files" Drive, Aiki asks Google only for permission to see the files you choose in Google's own
   file picker (the drive.file permission). Helpers can read those files and nothing else in the Drive.
   The picker runs on a small page of its own (/drive-picker, shown in a frame over the app) because Google's picker needs script
   hosts the main app does not allow. It tells this page when it is done with a message; the server does the real work. */
const driveKind=m=>m==='application/vnd.google-apps.spreadsheet'?['table','Google Sheet']:m==='application/vnd.google-apps.presentation'?['doc','Google Slides']
  :m==='application/vnd.google-apps.document'?['doc','Google Doc']:m==='text/csv'?['table','CSV file']:m==='application/json'?['doc','JSON file']:['doc','Text file'];
function drivePanel(){
  if(!SRV.on)return '';
  const c=W().apps.gdrive;if(!c)return '';
  const mine=c.mine!==false;
  if(c.access==='off')return LIVE_APPS.has('gdrive')&&mine?`<div class="ak-banner ak-banner--warn" id="drive-panel" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span><strong>Google Drive needs to be connected again.</strong> This server now lets helpers read only the files you choose, so connect once more and then pick them. <button type="button" class="linkbtn" data-act="appConnect" data-id="gdrive">Connect again</button></span></div>`:'';
  if(c.access!=='picked')return '';
  const files=c.files||[];
  const row=f=>{const [i,l]=driveKind(f.mime);return `<div class="lrow"><span class="attico" aria-hidden="true">${ic(i)}</span><div class="grow"><div class="t clip">${esc(f.name)}</div><div class="s">${esc(l)} · added ${ago(f.at)}</div></div>${mine?`<button type="button" class="iconbtn" data-act="driveUnpick" data-id="${esc(f.id)}" aria-label="Stop helpers reading ${esc(f.name)}">${ic('x')}</button>`:''}</div>`};
  return `<section class="ak-card ak-stack" id="drive-panel" aria-labelledby="dp_h" style="margin-bottom:var(--space-4)">
    <div class="ak-row" style="flex-wrap:wrap"><h2 class="ak-h3 ak-grow" id="dp_h" style="margin:0">Google Drive: files helpers can read</h2>${mine?`<button type="button" class="ak-btn ak-btn--sm" data-act="drivePick">${ic('plus','ak-ic--sm')} Choose files</button>`:''}</div>
    <p class="ak-help" style="margin:0">${mine?'Helpers see only the files you choose here, and they only read them. Nothing else in your Drive is visible to Aiki.':`Only ${esc(c.account||'the person who connected Drive')} can choose files here.`}</p>
    ${files.length?`<div class="ak-card flush">${files.map(row).join('')}</div>`:`<p style="margin:0">${mine?'No files yet. Choose Google Docs, Sheets or Slides, or text or CSV files.':'No files have been chosen yet.'}</p>`}
    <p class="ak-help" style="margin:0">Taking a file off the list stops helpers using it. To end Aiki's access at Google completely, disconnect Google Drive with <strong>Manage</strong> on its card.</p></section>`}
function openDrivePicker(){
  if(!SRV.on||document.getElementById('dpick'))return;
  if(navigator.onLine===false){toast('You need to be online to choose Drive files.','err');return}
  const back=document.activeElement,wrap=document.createElement('div');
  wrap.id='dpick';wrap.className='dpick';wrap.setAttribute('role','dialog');wrap.setAttribute('aria-modal','true');wrap.setAttribute('aria-label','Choose Google Drive files');
  const fr=document.createElement('iframe');fr.title='Google Drive file picker';fr.src='/drive-picker?w='+encodeURIComponent(db.cur);fr.style.colorScheme='normal';
  const stuck=document.createElement('div');stuck.className='dpick-stuck';stuck.hidden=true;
  stuck.innerHTML=`<p style="margin:0 0 12px">Google Drive did not open. Check your connection and try again.</p><button type="button" class="ak-btn">Close</button>`;
  wrap.append(fr,stuck);document.body.appendChild(wrap);
  let wd=setTimeout(()=>{stuck.hidden=false},10000);
  const off=()=>{clearTimeout(wd);removeEventListener('message',on);removeEventListener('keydown',key);wrap.remove();try{back&&back.isConnected&&back.focus()}catch(e){}};
  const on=e=>{
    if(e.origin!==location.origin||e.source!==fr.contentWindow||!e.data||e.data.aiki!=='drive-picker')return;
    if(e.data.ready){clearTimeout(wd);return}
    off();
    if(e.data.done)toast(e.data.count===1?'1 file added for helpers to read':e.data.count+' files added for helpers to read');
    Sync.pull().then(()=>rerender()).catch(()=>{})};
  const key=e=>{if(e.key==='Escape'&&!stuck.hidden)off()};
  stuck.querySelector('button').addEventListener('click',off);
  addEventListener('message',on);addEventListener('keydown',key);
  fr.addEventListener('load',()=>{try{fr.focus()}catch(e){}})}
A.drivePick=()=>openDrivePicker();
A.driveUnpick=async el=>{
  const f=((W().apps.gdrive||{}).files||[]).find(x=>x.id===el.dataset.id);if(!f)return;
  try{await DEL(WU('/apps/gdrive/files/'+encodeURIComponent(f.id)));await Sync.pull();toast('Helpers can no longer read “'+f.name+'”');rerender()}catch(e){errToast(e)}};
