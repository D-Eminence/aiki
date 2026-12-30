/* ---------- reply tracking through a small script in the person's own Gmail ---------- */
let AP_SCRIPT=null;
const apWhen=iso=>{if(!iso)return 'not checked yet';const m=Math.max(0,Math.round((Date.now()-new Date(iso))/60000));
  return m<2?'checked just now':m<90?`checked ${m} minutes ago`:m<2880?`checked ${Math.round(m/60)} hours ago`:`last checked ${Math.round(m/1440)} days ago`};
A.apInbox=()=>{if(!AP.data)return;AP_SCRIPT=null;const boxes=AP.data.settings.inboxes||[];
  /* the script's code works once, so every copy of the script is a new one; the settings file never changes, and asking for it must not replace the code just copied */
  const get=async part=>{if(!AP_SCRIPT||part==='script'){const r=await POST(WU('/applications/inbox-script'));AP_SCRIPT={script:r.script.replace('__AIKI__',location.origin),manifest:r.manifest}}return AP_SCRIPT};
  const copy=(part,said)=>async()=>{try{await apCopy((await get(part))[part],said)}catch(e){toast(e.message||'That did not work.','err')}return false};
  const zb=AP.data.settings.zoho;
  dialog({title:'Reply tracking',wide:true,body:`${zb?`<div style="margin-bottom:var(--space-3)"><strong>${esc(zb.email)}</strong> <span class="ak-help">Zoho · ${esc(apWhen(zb.seen))}</span>${zb.problem?`<div class="ak-help">${esc(zb.problem)}</div>`:''}</div>`:''}${boxes.length?`<div class="ak-stack" style="gap:4px">${boxes.map(b=>`<div><strong>${esc(b.email)}</strong> <span class="ak-help">${esc(apWhen(b.seen))}</span></div>`).join('')}</div>`:''}
  <p style="margin:0">A small script in your own Gmail reads likely replies, <strong>read-only</strong>, every hour and sends them to Aiki. Aiki matches them to what you have submitted and notifies you. It works with your computer off. Do this once for each Gmail you apply with, up to five: they all report into the same list, across your workspaces.</p>
  <ol style="margin:0;padding-left:1.2em;line-height:28px"><li>Signed in to that Gmail, open <a href="https://script.google.com/home/projects/create" target="_blank" rel="noopener">script.google.com, new project</a>.</li><li>Press <b>Copy the script</b> below. Paste it over everything in <b>Code.gs</b>.</li><li>In <b>Project Settings</b> (the gear), tick <b>Show "appsscript.json"</b>. Back in the editor, press <b>Copy the settings file</b> here and paste it over everything in <b>appsscript.json</b>. Save both.</li><li>Open <b>Code.gs</b>, choose <b>connect</b>, press <b>Run</b>, then <b>Allow</b>. Google says it has not verified the app because it is your own script: press <b>Advanced</b>, then <b>Go to the project</b>.</li></ol>
  <p class="ak-help" style="margin:0">The script holds a code that works once, for 30 minutes. Aiki keeps a short note of each matching reply, not your inbox.</p>
  <p style="margin:0"><b>Mail on Zoho?</b> Zoho has no script: press <b>${zb?'Zoho settings':'Connect Zoho'}</b> instead.</p>`,
    actions:[{label:'Copy the script',kind:'secondary',fn:copy('script','Script copied.')},{label:'Copy the settings file',kind:'secondary',fn:copy('manifest','Settings file copied.')},
      ...(boxes.length?[{label:'Turn off',kind:'ghost',fn:async()=>{try{await DEL(WU('/applications/inboxes'));AP.data.settings.inboxes=[];toast('Reply tracking is off.')}catch(e){toast(e.message,'err')}}}]:[]),
      {label:zb?'Zoho settings':'Connect Zoho',kind:'secondary',fn:()=>{setTimeout(A.apZoho,0)}},
      {label:'Done'}]})};

/* ---------- Zoho: the person's own read-only key, pasted once ---------- */
const AP_ZOHO_SCOPES='ZohoMail.accounts.READ,ZohoMail.folders.READ,ZohoMail.messages.READ';
const AP_ZOHO_SITES=[['com','zoho.com'],['eu','zoho.eu'],['in','zoho.in'],['com.au','zoho.com.au'],['jp','zoho.jp'],['sa','zoho.sa'],['ca','zohocloud.ca']];
A.apZoho=()=>{if(!AP.data)return;const zb=AP.data.settings.zoho;
  /* never type=password: the browser would drop the person's saved sign-in into these boxes. The secret is masked by style instead */
  const field=(id,label,hint,hide)=>`<div class="ak-field"><label for="ap_z_${id}">${label}</label><input id="ap_z_${id}" name="${id}" type="text" class="ak-input" autocomplete="off" data-1p-ignore data-lpignore="true" spellcheck="false" placeholder="${hint}"${hide?' style="-webkit-text-security:disc"':''}></div>`;
  dialog({title:'Zoho Mail replies',wide:true,body:`${zb?`<p style="margin:0">Watching <strong>${esc(zb.email)}</strong>, ${esc(apWhen(zb.seen))}. To connect again, make a new code below.</p>`:''}
  <p style="margin:0">Make your own <strong>read-only</strong> key in Zoho, signed in to the mailbox you want watched. It works on the free plan. Aiki looks every hour, with your computer off.</p>
  <ol style="margin:0;padding-left:1.2em;line-height:28px"><li>Open <a href="https://api-console.zoho.com/" target="_blank" rel="noopener">api-console.zoho.com</a>, choose <b>Self Client</b> and press <b>Create</b>. Its <b>Client Secret</b> tab shows the ID and the secret.</li><li>In <b>Generate Code</b>, press <b>Copy permissions</b> here and paste into <b>Scope</b>. Choose <b>10 minutes</b>, type any description, press <b>Create</b>.</li><li>Paste the three values below and press <b>Connect</b> before the 10 minutes end.</li></ol>
  <div class="ak-field"><label for="ap_z_region">Zoho website you sign in at</label><select id="ap_z_region" name="region" class="ak-select">${AP_ZOHO_SITES.map(([v,l])=>`<option value="${v}">${l}</option>`).join('')}</select></div>
  ${field('id','Client ID','1000.…')}${field('secret','Client Secret','',true)}${field('code','Code','1000.…')}
  <p class="ak-help" style="margin:0">The key can only read. Aiki stores it encrypted, sends the text of likely replies to the AI to match them, and keeps a short note of each match.</p>`,
    actions:[{label:'Copy permissions',kind:'secondary',fn:async()=>{await apCopy(AP_ZOHO_SCOPES,'Permissions copied.');return false}},
      ...(zb?[{label:'Turn off',kind:'ghost',fn:async()=>{try{await DEL(WU('/applications/zoho'));AP.data.settings.zoho=null;toast('Zoho is no longer watched.')}catch(e){toast(e.message,'err')}}}]:[]),
      {label:'Cancel',kind:'ghost'},
      {label:'Connect',fn:async d=>{const body={region:d.val('region'),clientId:d.val('id'),clientSecret:d.val('secret'),code:d.val('code')};
        if(!body.clientId||!body.clientSecret||!body.code){toast('Paste all three values.','err');return false}
        try{const r=await POST(WU('/applications/zoho'),body);toast(`Connected ${r.email}. Looking for replies now.`);AP.watch=Date.now()+60000;apLoad()}
        catch(e){toast(e.message||'That did not work.','err');return false}}}]})};
