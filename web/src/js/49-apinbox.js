/* ---------- reply tracking through a small script in the person's own Gmail ---------- */
let AP_SCRIPT=null;
const apWhen=iso=>{if(!iso)return 'not checked yet';const m=Math.max(0,Math.round((Date.now()-new Date(iso))/60000));
  return m<2?'checked just now':m<90?`checked ${m} minutes ago`:m<2880?`checked ${Math.round(m/60)} hours ago`:`last checked ${Math.round(m/1440)} days ago`};
A.apInbox=()=>{if(!AP.data)return;AP_SCRIPT=null;const boxes=AP.data.settings.inboxes||[];
  /* the script's code works once, so every copy of the script is a new one; the settings file never changes, and asking for it must not replace the code just copied */
  const get=async part=>{if(!AP_SCRIPT||part==='script'){const r=await POST(WU('/applications/inbox-script'));AP_SCRIPT={script:r.script.replace('__AIKI__',location.origin),manifest:r.manifest}}return AP_SCRIPT};
  const copy=(part,said)=>async()=>{try{await apCopy((await get(part))[part],said)}catch(e){toast(e.message||'That did not work.','err')}return false};
  dialog({title:'Reply tracking',wide:true,body:`${boxes.length?`<div class="ak-stack" style="gap:4px">${boxes.map(b=>`<div><strong>${esc(b.email)}</strong> <span class="ak-help">${esc(apWhen(b.seen))}</span></div>`).join('')}</div>`:''}
  <p style="margin:0">A small script in your own Gmail reads likely replies, <strong>read-only</strong>, every hour and sends them to Aiki. Aiki matches them to what you have submitted and notifies you. It works with your computer off. Do this once for each Gmail you apply with, up to five: they all report into the same list, across your workspaces.</p>
  <ol style="margin:0;padding-left:1.2em;line-height:28px"><li>Signed in to that Gmail, open <a href="https://script.google.com/home/projects/create" target="_blank" rel="noopener">script.google.com, new project</a>.</li><li>Press <b>Copy the script</b> below. Paste it over everything in <b>Code.gs</b>.</li><li>In <b>Project Settings</b> (the gear), tick <b>Show "appsscript.json"</b>. Back in the editor, press <b>Copy the settings file</b> here and paste it over everything in <b>appsscript.json</b>. Save both.</li><li>Open <b>Code.gs</b>, choose <b>connect</b>, press <b>Run</b>, then <b>Allow</b>. Google says it has not verified the app because it is your own script: press <b>Advanced</b>, then <b>Go to the project</b>.</li></ol>
  <p class="ak-help" style="margin:0">The script holds a code that works once, for 30 minutes. Aiki keeps a short note of each matching reply, not your inbox.</p>`,
    actions:[{label:'Copy the script',kind:'secondary',fn:copy('script','Script copied.')},{label:'Copy the settings file',kind:'secondary',fn:copy('manifest','Settings file copied.')},
      ...(boxes.length?[{label:'Turn off',kind:'ghost',fn:async()=>{try{await DEL(WU('/applications/inboxes'));AP.data.settings.inboxes=[];toast('Reply tracking is off.')}catch(e){toast(e.message,'err')}}}]:[]),
      {label:'Done'}]})};
