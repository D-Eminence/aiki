/* ================= Aiki: Routines + scheduler ================= */
const RT_TPL=[
 {id:'sales',name:'Monday sales summary',prompt:'Read the latest sales sheet in Files and give me a one-page summary.',freq:'weekly',days:[1],time:'08:00',blurb:'Totals and top items from your sales sheet'},
 {id:'plan',name:'Plan my day',prompt:'Plan my day from my to-dos.',freq:'weekdays',time:'07:00',blurb:'A short order of work each morning'},
 {id:'report',name:'Friday weekly report',prompt:'Summarise my week: what is done, what is open, what is overdue.',freq:'weekly',days:[5],time:'16:00',blurb:'What got done and what is still open'},
 {id:'cash',name:'End-of-day cash-up reminder',prompt:'Remind me to count the till and note the total.',freq:'weekdays',time:'18:00',blurb:'A nudge at closing time'},
 {id:'apps',group:'Applications',name:'Work on my applications',prompt:'Work on my applications. Then tell me, soonest deadline first, which ones need my answer or my Submit, and exactly what each needs.',freq:'daily',time:'08:00',blurb:'Reads rules, drafts, makes decks, and says what needs you'},
 {id:'appsfind',group:'Applications',name:'Find new calls for me',prompt:'Search the web for grants, competitions and programmes open now that fit my saved answers. Add the good ones to Applications with their deadlines, draft them, and list what you added and why each fits.',freq:'weekly',days:[1],time:'09:00',blurb:'A weekly search, added and drafted'},
 {id:'appsdue',group:'Applications',name:'Deadline watch',prompt:'List my applications due in the next 7 days that are not submitted, soonest first, with what each still needs from me. If none are due, say so in one line.',freq:'daily',time:'07:30',blurb:'Nothing closes without you knowing'},
 {id:'appsfill',group:'Applications',name:'Fill the next form',prompt:'Fill the one ready application with the soonest deadline in my cloud browser. Tell me which one it is so I can check it and press Submit. If none is ready, say what is holding the closest one back.',freq:'weekdays',time:'10:00',blurb:'One website form filled a day, ready for your Submit'},
 {id:'chase',group:'Work',name:'Chase what is late',prompt:'List my overdue to-dos. For each one that involves someone else, draft a short polite follow-up email for my OK.',freq:'weekdays',time:'09:00',blurb:'Follow-ups drafted, sent only when you say'},
 {id:'mailday',group:'Work',name:'Morning email digest',prompt:'Look at my email from the last day. Tell me what needs a reply or has a date in it, draft the replies for my OK, and add anything with a deadline to my to-dos.',freq:'weekdays',time:'07:45',blurb:'Needs Gmail connected under Apps'},
 {id:'meetprep',group:'Work',name:'Get me ready for tomorrow',prompt:'List my calls, meetings and due to-dos for tomorrow, and what I should prepare for each.',freq:'daily',time:'18:00',blurb:'Tomorrow on one page, the evening before'}
];
const rtById=id=>W().routines.find(r=>r.id===id);
/* Runs made on this device say ok/missed and are newest first; runs from the server say status and are oldest first. */
const runsOf=r=>(r.runs||[]).map(e=>e.status?Object.assign({},e,{ok:e.status==='ok',missed:e.status==='missed',preview:String(e.preview||'').replace(/[*`#\[\]]/g,'')}):e).sort((a,b)=>b.at-a.at);
const lastRun=r=>runsOf(r)[0];
function runLabel(e){return e.missed?'Missed':e.ok?'Ran':'Failed'}

/* ---------- running one routine ---------- */
const RT_BUSY=new Set();
async function runRoutine(r,o={}){
  if(RT_BUSY.has(r.id))return;RT_BUSY.add(r.id);
  const ws=W(),h=helperOf(r.helper,ws),entry={at:now(),ok:true,manual:!!o.manual,note:o.late?'Ran late: the app was closed at the scheduled time.':''};let text='',inboxId=null;
  try{
    const m=r.prompt.match(/^\s*remind me to\s+(.+?)\s*$/i);
    if(m){text=`**Reminder:** ${m[1].replace(/[.]+$/,'')}.`}
    else if(db.settings.apiKey.trim()){
      const tmp={id:uid('rt'),msgs:[{id:uid('m'),role:'user',text:r.prompt,at:now()}]},mm={id:uid('m'),role:'helper',helper:h.id,state:'working',steps:[],text:'',blocks:[]};tmp.msgs.push(mm);RUN[tmp.id]={m:mm,stop:false};
      try{await realReply(tmp,mm,{text:r.prompt,files:[]},h);text=mm.text}finally{delete RUN[tmp.id]}
      (mm.blocks||[]).forEach(b=>{if(b.type==='chips')b.items.forEach(c=>{if(c.kind==='go'&&/\/files\/open\//.test(c.href))text+=`\n\n[${c.label}](${c.href})`})})
    }else{
      const plan=await simulate(r.prompt,{helper:h,files:[],chat:null,routine:true});
      if(plan.kind==='blocked'||plan.kind==='fallback'){entry.ok=false;entry.note=plan.kind==='blocked'?'A needed ability is turned off for '+h.name+'.':'The demo helper could not do this. Add a Claude API key in Settings, or word it as a to-do, document, plan or file summary.';text=plan.text}
      else{let ids={};if(plan.effects)ids=plan.effects()||{};text=(plan.text||'').replace('@FILE',ids.fileId||'')}
    }
    mut(()=>{bump(ws);logActivity(`${o.manual?'You ran':'Ran'} the routine “${r.name}”`,h.id,ws)},{silent:true});
  }catch(e){console.error(e);entry.ok=false;entry.note=(e&&e.friendly)||'Something went wrong while running this routine.';text=entry.note}
  mut(()=>{const i=addInbox({title:`${r.name}${entry.ok?'':' (did not finish)'}`,kind:'routine',from:{type:'helper',id:h.id},thread:[{who:{type:'helper',id:h.id},at:now(),text:text||'Done.'}],ref:{type:'routine',id:r.id}},ws);inboxId=i.id;entry.inboxId=i.id;entry.preview=String(text).replace(/[*`#\[\]]/g,'').replace(/\s+/g,' ').trim().slice(0,90);r.runs.unshift(entry);if(r.runs.length>12)r.runs.length=12;r.next=computeNext(r)},{silent:true});
  RT_BUSY.delete(r.id);
  notify(r.name,entry.preview||'Routine finished');
  toast(entry.ok?`“${r.name}” ran`:`“${r.name}” did not finish`,entry.ok?'':'err',{label:'View',fn:()=>go('/inbox/'+inboxId)});
  bgRerender()}
function notify(title,body){try{const h=tzParts(now(),db.user.tz).h;if(db.settings.notif.quiet&&(h>=22||h<7))return;if(db.settings.notif.push&&window.Notification&&Notification.permission==='granted'&&document.hidden)new Notification(title,{body})}catch(e){}}
function schedTick(){
  if(SRV.on||!db||!db.user.onboarded||db.user.signedOut)return;const ws=W();let changed=false;
  for(const r of ws.routines){if(!r.on||!r.next||r.next>now())continue;
    const late=now()-r.next;
    if(late>2*3600e3){r.runs.unshift({at:r.next,ok:false,missed:true,note:'The app was closed at the scheduled time, so this run was skipped.'});if(r.runs.length>12)r.runs.length=12;r.next=computeNext(r);changed=true}
    else runRoutine(r,{late:late>5*60e3});
  }
  if(changed){save();bgRerender()}}
setInterval(schedTick,15000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)schedTick()});

/* ---------- page ---------- */
function routineCard(r){const h=helperOf(r.helper),lr=lastRun(r);
  return `<article class="ak-card ak-stack" aria-label="${esc(r.name)}"><div class="ak-row"><span class="ak-avatar ak-avatar--helper" aria-hidden="true">${ic('bolt','ak-ic--sm')}</span><div class="ak-grow"><h2 class="ak-h3" style="margin:0;overflow-wrap:anywhere">${esc(r.name)}</h2><div class="sched">${esc(schedText(r))}${r.solar?' · follows prayer time':''} · ${esc(h.name)}</div></div><button type="button" class="ak-switch" role="switch" aria-checked="${r.on}" aria-label="${esc(r.name)} is ${r.on?'on':'off'}" data-act="rtToggle" data-id="${r.id}"></button></div>
  <p class="ak-muted" style="margin:0;font-size:14px;line-height:20px">${esc(r.prompt)}</p>
  <div class="ak-row" style="flex-wrap:wrap;gap:var(--space-2)">${r.on?`<span class="ak-chip ak-chip--progress">${ic('clock','ak-ic--sm')} Next: ${esc(nextText(r.next,r.tz))}</span>`:`<span class="ak-chip ak-chip--cancelled">Paused</span>`}${r.askFirst?`<span class="ak-chip">Asks before sending</span>`:''}${lr?`<span class="ak-chip ${lr.ok?'ak-chip--done':lr.missed?'ak-chip--review':'ak-chip--blocked'}">${runLabel(lr)} ${ago(lr.at)}</span>`:`<span class="ak-chip">Not run yet</span>`}</div>
  ${lr&&lr.preview?`<div class="ak-help">Last result: ${esc(lr.preview)}${lr.inboxId?` <a href="#/inbox/${lr.inboxId}">Open</a>`:''}</div>`:''}${lr&&lr.note?`<div class="ak-help">${esc(lr.note)}</div>`:''}
  <div class="ak-row" style="flex-wrap:wrap"><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="rtRun" data-id="${r.id}">${ic('play','ak-ic--sm')} Run now</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="rtEdit" data-id="${r.id}">${ic('edit','ak-ic--sm')} Edit</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--sm" data-act="rtHistory" data-id="${r.id}">${ic('history','ak-ic--sm')} History (${r.runs.length})</button><button type="button" class="iconbtn right" style="min-width:36px;min-height:36px" data-act="rtDelete" data-id="${r.id}" aria-label="Delete ${esc(r.name)}">${ic('trash','ak-ic--sm')}</button></div></article>`}
V.routines={title:()=>'Routines',render(el){
  const ws=W(),list=ws.routines.slice().sort((a,b)=>String(a.time).localeCompare(String(b.time))),multi=Object.keys(db.ws).length>1;
  el.innerHTML=`<div class="page">${pageHead('Routines','Work that repeats, done for you on a schedule',`<button type="button" class="ak-btn" data-act="newRoutine">${ic('plus','ak-ic--sm')} New routine</button>`)}
  <div class="ak-banner ak-banner--info" style="margin-bottom:var(--space-4)">${ic('info','ak-ic--sm')}<span>${SRV.on?'<strong>Routines run on the Aiki server, even when you are not online.</strong> Results arrive in your Inbox, and by email if you turn that on in Settings. A run that is more than two hours late is marked Missed.':'<strong>Routines run while Aiki is open in a browser tab.</strong> If the app is closed at the scheduled time, that run is marked Missed. Running in the background needs the full Aiki service, which this prototype does not have yet.'}${multi&&!SRV.on?' Only the workspace you have open runs its routines.':''}</span></div>
  ${list.length?`<div class="grid g3">${list.map(routineCard).join('')}</div>`:empty('bolt','No routines yet','A routine is a job that repeats: a Monday summary, a daily plan, a closing-time reminder. Pick a template below or describe your own.')}
  ${(SRV.on?['Applications','Work','Simple']:['Simple']).map((g,n)=>`<section style="margin-top:var(--space-6)" aria-labelledby="h-tpl${n}"><h2 class="ak-h3" id="h-tpl${n}" style="margin-bottom:var(--space-3)">${g==='Simple'?'Start from a template':g==='Work'?'Automate your day':'Automate your applications'}</h2><div class="grid">${RT_TPL.filter(t=>(t.group||'Simple')===g).map(t=>`<button type="button" class="ak-card ak-stack" style="text-align:left;cursor:pointer;font:inherit;color:inherit" data-act="newRoutine" data-tpl="${t.id}"><div class="ak-row">${ic('bolt','ak-ic--sm')}<strong>${esc(t.name)}</strong></div><span class="ak-muted" style="font-size:14px;line-height:20px">${esc(t.blurb)}</span><span class="sched">${esc(schedText(t))}</span></button>`).join('')}</div></section>`).join('')}</div>`}};
A.rtToggle=el=>{const r=rtById(el.dataset.id);if(!r)return;mut(()=>{r.on=!r.on;if(r.on)r.next=computeNext(r)});toast(r.on?`“${r.name}” is on`:`“${r.name}” is paused`)};
A.rtRun=el=>{const r=rtById(el.dataset.id);if(!r)return;if(SRV.on){serverRunRoutine(r);return}toast('Running “'+r.name+'”…');runRoutine(r,{manual:true})};
A.rtDelete=el=>{const r=rtById(el.dataset.id);if(!r)return;confirmDlg({title:'Delete this routine?',text:`“${r.name}” will stop running. Its past results stay in your Inbox.`,label:'Delete routine',danger:true,fn:()=>{mut(()=>{W().routines=W().routines.filter(x=>x.id!==r.id)});toast('Routine deleted')}})};
A.rtHistory=el=>{const r=rtById(el.dataset.id);if(!r)return;dialog({title:r.name,sub:'Recent runs',body:r.runs.length?`<div class="ak-stack" style="gap:var(--space-2)">${runsOf(r).map(e=>`<div class="ak-row" style="align-items:flex-start"><span class="ak-chip ${e.ok?'ak-chip--done':e.missed?'ak-chip--review':'ak-chip--blocked'}">${runLabel(e)}</span><div class="ak-grow"><div style="font-size:14px">${fullDate(e.at)}${e.manual?' · run by you':''}</div>${e.note?`<div class="ak-help">${esc(e.note)}</div>`:e.preview?`<div class="ak-help">${esc(e.preview)}</div>`:''}</div>${e.inboxId?`<a class="linkbtn" href="#/inbox/${e.inboxId}" data-dclose>Open</a>`:''}</div>`).join('')}</div>`:'<p class="ak-muted" style="margin:0">It has not run yet. Use Run now to try it.</p>',actions:[{label:'Close',kind:'secondary'}]})};

/* ---------- create / edit dialog ---------- */
A.swToggle=el=>{el.setAttribute('aria-checked',String(el.getAttribute('aria-checked')!=='true'))};
A.dayToggle=el=>{el.setAttribute('aria-pressed',String(el.getAttribute('aria-pressed')!=='true'))};
CH.rtFreq=el=>{const f=el.value,d=el.closest('.ak-dialog');d.querySelector('#rt_days').hidden=f!=='weekly';d.querySelector('#rt_timew').hidden=f==='hourly'};
function routineDialog(r,tpl){
  const t=r||tpl||{},ws=W(),freq=t.freq||'weekdays',days=t.days&&t.days.length?t.days:[1],edit=!!r;
  dialog({title:edit?'Edit routine':'New routine',wide:true,body:`<div class="ak-field"><label for="rt_n">Name</label><input id="rt_n" name="n" class="ak-input" maxlength="60" value="${esc(t.name||'')}" placeholder="Monday sales summary" data-autofocus></div>
   <div class="ak-field"><label for="rt_p">What should the helper do?</label><textarea id="rt_p" name="p" class="ak-textarea" rows="3" placeholder="Read the latest sales sheet in Files and give me a one-page summary.">${esc(t.prompt||'')}</textarea><span class="ak-help">Write it the way you would say it in Chat. Start with "Remind me to…" for a simple reminder.</span></div>
   <div class="two" style="gap:var(--space-3)"><div class="ak-field"><label for="rt_f">How often</label><select id="rt_f" name="f" class="ak-select" data-ch="rtFreq">${[['hourly','Every hour'],['daily','Every day'],['weekdays','Weekdays (Mon to Fri)'],['weekly','On chosen days']].map(([v,l])=>`<option value="${v}"${freq===v?' selected':''}>${l}</option>`).join('')}</select></div><div class="ak-field" id="rt_timew"${freq==='hourly'?' hidden':''}><label for="rt_t">Time</label><input id="rt_t" name="t" type="time" class="ak-input" value="${t.time||'09:00'}"></div></div>
   <div class="ak-field" id="rt_days"${freq==='weekly'?'':' hidden'}><span style="font:600 14px/20px var(--font-sans)" id="rt_dl">Days</span><div class="days" role="group" aria-labelledby="rt_dl">${[1,2,3,4,5,6,0].map(d=>`<button type="button" data-act="dayToggle" data-d="${d}" aria-pressed="${days.includes(d)}" aria-label="${DNL[d]}">${DN[d].slice(0,2)}</button>`).join('')}</div></div>
   <div class="two" style="gap:var(--space-3)"><div class="ak-field"><label for="rt_h">Helper</label><select id="rt_h" name="h" class="ak-select">${ws.helpers.map(h=>`<option value="${h.id}"${(t.helper||'aiki')===h.id?' selected':''}>${esc(h.name)}</option>`).join('')}</select></div><div class="ak-field"><label for="rt_z">Time zone</label><select id="rt_z" name="z" class="ak-select">${TZS.map(([v,l])=>`<option value="${v}"${(t.tz||db.user.tz)===v?' selected':''}>${esc(l)}</option>`).join('')}</select></div></div>
   <div class="ak-switchrow"><button type="button" class="ak-switch" id="rt_a" role="switch" aria-checked="${t.askFirst===false?'false':'true'}" aria-labelledby="rt_al" data-act="swToggle"></button><span id="rt_al"><strong>Ask me before it sends anything</strong><br><span class="ak-help">Emails and messages always wait for your OK. Turn this off only for routines that stay inside Aiki.</span></span></div>`,
   actions:[{label:'Cancel',kind:'ghost'},{label:edit?'Save routine':'Create routine',fn:d=>{const n=d.val('n').trim(),p=d.val('p').trim(),f=d.val('f');if(!n){toast('Give the routine a name.','err');d.$('#rt_n').focus();return false}if(!p){toast('Say what the helper should do.','err');d.$('#rt_p').focus();return false}const dsel=d.$$('#rt_days .days button[aria-pressed=true]').map(b=>+b.dataset.d);if(f==='weekly'&&!dsel.length){toast('Pick at least one day.','err');return false}const tm=d.val('t')||'09:00';const patch={name:n,prompt:p,freq:f,time:tm,days:f==='weekly'?dsel:[1],helper:d.val('h'),tz:d.val('z'),askFirst:d.$('#rt_a').getAttribute('aria-checked')==='true'};
     mut(()=>{if(edit){Object.assign(r,patch);r.next=computeNext(r)}else{const nr=addRoutine({...patch,tpl:(tpl&&tpl.id)||'custom'});logActivity(`You set up the routine “${n}”`,'me')}});toast(edit?'Routine saved':'Routine created: next run '+nextText((edit?r:W().routines[0]).next,(edit?r:W().routines[0]).tz))}}]})}
A.newRoutine=el=>{const id=el&&el.dataset&&el.dataset.tpl;routineDialog(null,id?RT_TPL.find(x=>x.id===id):null)};
A.rtEdit=el=>{const r=rtById(el.dataset.id);r&&routineDialog(r)};
