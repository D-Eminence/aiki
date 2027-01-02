/* ================= Aiki: Chat view ================= */
const curChat=()=>W().chats.find(c=>c.id===ui.chatId)||null;
const aprv=id=>W().approvals.find(a=>a.id===id);
const validEmail=e=>/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test((e||'').trim());
const titleOf=t=>{const s=t.replace(/\s+/g,' ').trim();return s.length>48?s.slice(0,46).replace(/\s\S*$/,'')+'…':s||'New chat'};
const coarse=()=>matchMedia('(pointer:coarse)').matches;
const STARTERS=[['clock','Plan my week','Plan my week'],['todo','Add a to-do','Add a to-do to '],['doc','Write a document','Write a document about '],['table','Analyse a sheet','@sheet'],['bolt','Set up a routine','Remind me every weekday at 6pm to '],['mail','Draft an email','Email ']];

/* ---------- approval card (used in chat and inbox) ---------- */
function approvalHtml(a){
  const ed=ui.editAp===a.id,st=a.state,nm=a.toName?' to '+esc(a.toName):'';
  const head=`<div class="ak-row">${ic('mail')}<strong>${st==='pending'?`Send this email${nm}?`:`Email${nm}`}</strong><span class="ak-chip ak-chip--${st==='pending'?'review':st==='sent'?'done':'cancelled'}" style="margin-left:auto">${st==='pending'?'Needs your OK':st==='sent'?(SRV.on?'Sent':'Approved'):'Not sent'}</span></div>`;
  const mailto=`mailto:${encodeURIComponent(a.to||'')}?subject=${encodeURIComponent(a.subject)}&body=${encodeURIComponent(a.body)}`;
  if(ed)return `<div class="ak-approval" data-ap="${a.id}" id="ap_${a.id}">${head}<div class="approval-edit"><label for="ape_to_${a.id}">To</label><input class="ak-input" id="ape_to_${a.id}" type="email" inputmode="email" value="${esc(a.to)}" placeholder="name@example.com" data-autofocus><label for="ape_su_${a.id}">Subject</label><input class="ak-input" id="ape_su_${a.id}" value="${esc(a.subject)}"><label for="ape_bo_${a.id}">Message</label><textarea class="ak-textarea" id="ape_bo_${a.id}" rows="7">${esc(a.body)}</textarea></div><div class="actions"><button class="ak-btn" data-act="apSave" data-id="${a.id}">Save</button><button class="ak-btn ak-btn--ghost" data-act="apCancel" data-id="${a.id}">Cancel</button></div></div>`;
  const meta=`<div class="meta"><b>To</b><span>${a.to?esc(a.to):`<span style="color:var(--status-blocked-ink);font-weight:600">Add an email address</span>`}</span><b>Subject</b><span>${esc(a.subject)}</span></div><div class="body">${esc(a.body)}</div>`;
  const foot=st==='pending'?`<div class="actions"><button class="ak-btn" data-act="apSend" data-id="${a.id}">Send</button><button class="ak-btn ak-btn--secondary" data-act="apEdit" data-id="${a.id}">Edit first</button><button class="ak-btn ak-btn--ghost" data-act="apNo" data-id="${a.id}">Don't send</button><a class="linkbtn" style="margin-left:auto;align-self:center" href="${mailto}">Open in my email app</a></div>`:st==='sent'?(SRV.on?`<div class="state-line ok">${ic('check','ak-ic--sm')}Sent${a.sentTo?' to '+esc(a.sentTo):''} ${a.sentAt?ago(a.sentAt):''}</div>`:`<div class="state-line ok">${ic('check','ak-ic--sm')}Approved ${a.sentAt?ago(a.sentAt):''}</div><div class="ak-help">This prototype does not deliver email. <a href="${mailto}">Open it in your email app</a> to send it for real.</div>`):`<div class="state-line no">${ic('x','ak-ic--sm')}You chose not to send this.</div>`;
  return `<div class="ak-approval" data-ap="${a.id}" id="ap_${a.id}">${head}${meta}${foot}</div>`}
function refreshApproval(id){const a=aprv(id);if(!a)return;$$(`[data-ap="${id}"]`).forEach(n=>{const t=document.createElement('div');t.innerHTML=approvalHtml(a);n.replaceWith(t.firstChild)});const f=$(`[data-ap="${id}"] [data-autofocus]`);f&&f.focus();refreshChrome()}
A.apEdit=el=>{ui.editAp=el.dataset.id;refreshApproval(el.dataset.id)};
A.apCancel=el=>{ui.editAp=null;refreshApproval(el.dataset.id)};
A.apSave=el=>{const id=el.dataset.id,to=$('#ape_to_'+id).value.trim();if(to&&!validEmail(to)){toast('That email needs an @ and a dot, like tunde@gmail.com.','err');return}mut(()=>{const a=aprv(id);a.to=to;a.subject=$('#ape_su_'+id).value;a.body=$('#ape_bo_'+id).value},{silent:true});ui.editAp=null;refreshApproval(id);toast('Draft saved')};
function finishApproval(id,state){const a=aprv(id);mut(()=>{a.state=state;if(state==='sent')a.sentAt=now();const i=a.inboxId&&W().inbox.find(x=>x.id===a.inboxId);if(i){i.unread=false;i.thread.push({who:ME(),at:now(),text:state==='sent'?'You approved this email.':'You chose not to send this email.'})}logActivity(state==='sent'?`You approved an email${a.toName?' to '+a.toName:''}`:'You declined to send an email','me')},{silent:true});refreshApproval(id);if(route.name==='inbox'||route.name==='today')rerender()}
A.apSend=el=>{const a=aprv(el.dataset.id);if(!validEmail(a.to)){ui.editAp=a.id;refreshApproval(a.id);toast('Add the email address first.','err');return}
  if(SRV.on){serverSendApproval(a);return}
  const go=()=>{finishApproval(a.id,'sent');toast('Approved. This prototype does not deliver email: use "Open in my email app".')};
  if(!appOn('gmail')){connectDialog('gmail',{note:'Aiki sends email through your Gmail, only after you approve each one.',then:go});return}go()};
A.apNo=el=>finishApproval(el.dataset.id,'declined');

/* ---------- messages ---------- */
function msgHtml(m,chat){
  if(m.role==='user'){const files=(m.files||[]).length?`<div class="msg-att">${m.files.map(f=>`<span class="attach">${ic('clip','ak-ic--sm')}${esc(f.name)}</span>`).join('')}</div>`:'';return `<div class="ak-msg ak-msg--user" id="m_${m.id}"><div>${files}<div class="ak-bubble" style="white-space:pre-wrap">${esc(m.text)}</div></div></div>`}
  const h=helperOf(m.helper),last=chat&&chat.msgs[chat.msgs.length-1]===m;
  const steps=m.steps&&m.steps.length?`<div class="ak-steps" aria-live="polite">${m.steps.map(s=>`<div class="ak-step ak-step--${s.state==='run'?'run':s.state==='fail'?'fail':'done'}">${ic(s.state==='run'?'run':s.state==='fail'?'alert':'check','ak-ic--sm')}<span>${esc(s.label)}</span><span class="t">${s.state==='run'?'now':s.t?s.t+'s':''}</span></div>`).join('')}</div>`:'';
  const busy=m.state==='working'&&!m.text&&!(m.steps||[]).some(s=>s.state==='run');
  const bubble=m.text||busy?`<div class="ak-bubble">${m.text?md(m.text):`<span class="typing" role="status" aria-label="${esc(h.name)} is working"><i></i><i></i><i></i></span>`}</div>`:'';
  const blocks=(m.blocks||[]).map((b,bi)=>{if(b.type==='approval'){const a=aprv(b.id);return a?approvalHtml(a):''}if(b.type==='chips'&&(last||b.items.some(c=>c.kind==='go'))&&m.state!=='working')return `<div class="chips">${b.items.map((c,i)=>c.kind==='go'?`<a class="ak-pill" href="${esc(c.href)}">${esc(c.label)}</a>`:`<button type="button" class="ak-pill" data-act="chip" data-m="${m.id}" data-b="${bi}" data-i="${i}">${esc(c.label)}</button>`).join('')}</div>`;return ''}).join('');
  const tools=m.state==='done'&&m.text?`<div class="msg-tools"><button type="button" class="linkbtn" style="font-weight:500;text-decoration:none;color:var(--ink-muted)" data-act="copyMsg" data-m="${m.id}" aria-label="Copy this reply">${ic('copy','ak-ic--sm')} Copy</button></div>`:m.state==='stopped'?`<div class="ak-help">Stopped.</div>`:'';
  return `<div class="ak-msg ak-msg--helper" id="m_${m.id}">${avatarHtml({type:'helper',...h},'')}<div class="ak-grow">${steps}${bubble}${blocks}${tools}</div></div>`}
function patchMsg(chatId,m){if(ui.chatId!==chatId)return;const box=$('#msgs-in');if(!box)return;const chat=curChat();let n=document.getElementById('m_'+m.id);const html=msgHtml(m,chat);if(n){const t=document.createElement('div');t.innerHTML=html;n.replaceWith(t.firstChild)}else box.insertAdjacentHTML('beforeend',html);if(ui.stick!==false){const c=$('#msgs');c.scrollTop=c.scrollHeight}}
function updateSendBtn(){const b=$('#sendbtn');if(!b)return;const busy=SRV.on?chatBusy(ui.chatId):!!RUN[ui.chatId],ta=$('#cmp'),has=!!(ta&&ta.value.trim())||ui.attach.length>0;if(busy&&!has){b.innerHTML=ic('stop');b.setAttribute('aria-label','Stop');b.dataset.act='stop';b.disabled=false}else{b.innerHTML=ic('send');b.setAttribute('aria-label','Send');b.dataset.act='send';b.disabled=!has}}
A.copyMsg=async el=>{const chat=curChat(),m=chat&&chat.msgs.find(x=>x.id===el.dataset.m);if(!m)return;try{await navigator.clipboard.writeText(m.text);toast('Copied')}catch(e){toast('Could not copy. Select the text and copy it.','err')}};
A.chip=el=>{const chat=curChat();const m=chat.msgs.find(x=>x.id===el.dataset.m);const c=m.blocks[+el.dataset.b].items[+el.dataset.i];if(c.kind==='send'){if(/\s$/.test(c.text)){setDraft(c.text)}else sendMessage(c.text)}};
function setDraft(t){ui.draft=t;const ta=$('#cmp');if(ta){ta.value=t;autosize(ta);ta.focus();ta.setSelectionRange(t.length,t.length)}updateSendBtn()}
function autosize(ta){ta.style.height='auto';ta.style.height=Math.min(ta.scrollHeight,200)+'px'}
IN.draft=el=>{ui.draft=el.value;autosize(el);updateSendBtn()};
KEY_H.cmp=(el,e)=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse()){e.preventDefault();A.send()}};

/* ---------- send / stop ---------- */
async function sendMessage(text,files){
  files=files||ui.attach.slice();text=(text||'').trim();if(!text&&!files.length)return;if(!text)text='Please look at '+(files.length>1?'these files':'this file')+'.';
  if(SRV.on&&W().ai&&W().ai.enabled){return serverSend(text,files)}
  const ws=W();let chat=curChat(),isNew=!chat;
  mut(()=>{if(!chat){chat={id:uid('c'),title:titleOf(text),helper:ui.helperId&&helperOf(ui.helperId)?ui.helperId:'aiki',at:now(),msgs:[]};ws.chats.unshift(chat)}if(!isNew&&chat.title.length<=12&&text.length>12&&chat.msgs.length<4)chat.title=titleOf(text);chat.msgs.push({id:uid('m'),role:'user',text,files:files.map(f=>({id:f.id,name:f.name})),at:now()});chat.at=now()},{silent:true});
  ui.draft='';ui.attach=[];ui.chatId=chat.id;ui.stick=true;ui.helperId=null;
  if(isNew){location.hash='#/chat/'+chat.id}else{const box=$('#msgs-in');box&&box.insertAdjacentHTML('beforeend',msgHtml(chat.msgs[chat.msgs.length-1],chat));const ta=$('#cmp');if(ta){ta.value='';autosize(ta)}$('#attrow')&&($('#attrow').innerHTML='');const c=$('#msgs');c&&(c.scrollTop=c.scrollHeight);updateSendBtn()}
  await sleep(isNew?60:0);enqueue(chat,{text,files})}
A.send=()=>{const ta=$('#cmp');if(!ta)return;sendMessage(ta.value)};
A.stop=()=>{if(SRV.on&&W().ai&&W().ai.enabled){serverStop();return}const r=RUN[ui.chatId];if(r){r.stop=true;toast('Stopped')}};
A.newChat=()=>{ui.draft='';ui.attach=[];ui.helperId=null;go('/chat')};

/* ---------- attachments, mode, helper ---------- */
const attHtml=()=>ui.attach.map((f,i)=>`<span class="attach">${ic('clip','ak-ic--sm')}${esc(f.name)}<button type="button" data-act="unattach" data-i="${i}" aria-label="Remove ${esc(f.name)}">${ic('x','ak-ic--sm')}</button></span>`).join('');
function refreshAtt(){const r=$('#attrow');if(r)r.innerHTML=attHtml();updateSendBtn()}
A.unattach=el=>{ui.attach.splice(+el.dataset.i,1);refreshAtt()};
A.addMenu=el=>{const recent=W().files.filter(f=>!ui.attach.some(a=>a.id===f.id)).slice(0,6);const items=[{label:'Upload from this device',icon:'up',fn:()=>$('#chatfile').click()}];if(recent.length){items.push({sep:true},{head:'Add from Files'});recent.forEach(f=>items.push({label:f.name,icon:'doc',fn:()=>{ui.attach.push({id:f.id,name:f.name});refreshAtt()}}))}popMenu(el,items)};
CH.chatFiles=async el=>{for(const f of [...el.files]){const rec=await ingestFile(f,{quiet:true});if(rec)ui.attach.push({id:rec.id,name:rec.name})}el.value='';refreshAtt()};
A.modeMenu=el=>popMenu(el,[['default','Default'],['brief','Brief'],['detailed','Detailed']].map(([v,l])=>({label:l,checked:db.settings.mode===v,fn:()=>{mut(d=>{d.settings.mode=v},{silent:true});el.firstChild.textContent=l+' ';toast('Replies will be '+l.toLowerCase()+((SRV.on?(W().ai&&W().ai.enabled):db.settings.apiKey)?'':'. This applies when the AI helper is on.'))}})));
A.helperMenu=el=>popMenu(el,W().helpers.map(h=>({label:h.name,checked:(curChat()?curChat().helper:ui.helperId||'aiki')===h.id,fn:()=>{const c=curChat();if(c)mut(()=>{c.helper=h.id},{silent:true});else ui.helperId=h.id;rerender()}})));
A.starter=el=>{const [,,t]=STARTERS[+el.dataset.i];if(t==='@sheet'){const f=W().files.filter(x=>/\.(csv|tsv)$/i.test(x.name));if(!f.length){toast('Add a CSV file first with the + button.');return}popMenu(el,f.map(x=>({label:x.name,icon:'table',fn:()=>sendMessage('Analyse '+x.name)})));return}if(/\s$/.test(t))setDraft(t);else sendMessage(t)};
A.dismissNote=()=>{mut(d=>{d.settings.chatNoteDismissed=true});};

/* ---------- dictation ---------- */
let rec=null;
/* speaks into whichever box `ta()` finds (the page may be redrawn while listening) */
function dictate(el,ta,heard){const SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR){toast('Voice typing is not available in this browser. Use the microphone on your keyboard.','err');return}if(rec){rec.stop();return}
  const lang=(LANGS.find(l=>l[0]===db.user.lang)||LANGS[0])[2];rec=new SR();rec.lang=lang;rec.interimResults=true;rec.continuous=false;const base=ta()?ta().value:'',id=el.id;
  rec.onresult=e=>{let s='';for(const r of e.results)s+=r[0].transcript;const box=ta();if(!box)return;box.value=base+(base&&!/\s$/.test(base)?' ':'')+s;heard(box)};
  rec.onend=()=>{rec=null;const b=document.getElementById(id);if(b){b.classList.remove('rec');b.setAttribute('aria-pressed','false');b.setAttribute('aria-label','Dictate')}};
  rec.onerror=e=>{toast(e.error==='not-allowed'||e.error==='service-not-allowed'?'Allow the microphone in your browser to use voice typing.':e.error==='no-speech'?'I did not hear anything. Try again.':'Voice typing stopped ('+e.error+').','err')};
  try{rec.start();el.classList.add('rec');el.setAttribute('aria-pressed','true');el.setAttribute('aria-label','Stop dictating');toast('Listening in '+(LANGS.find(l=>l[0]===db.user.lang)||LANGS[0])[1]+'…')}catch(e){rec=null}}
A.mic=el=>dictate(el,()=>$('#cmp'),ta=>{ui.draft=ta.value;autosize(ta);updateSendBtn()});

/* ---------- chat menu / history ---------- */
A.chatMenu=el=>{const c=curChat();if(!c)return;popMenu(el,[{label:'Rename',icon:'edit',fn:()=>dialog({title:'Rename chat',body:`<div class="ak-field"><label for="rn">Name</label><input id="rn" name="n" class="ak-input" value="${esc(c.title)}" data-autofocus></div>`,actions:[{label:'Cancel',kind:'ghost'},{label:'Save',fn:d=>{const n=d.val('n').trim();if(!n)return false;mut(()=>{c.title=n})}}]})},{label:'Save to Files',icon:'files',fn:()=>{const txt=c.msgs.map(m=>(m.role==='user'?(db.user.name||'You'):helperOf(m.helper).name)+': '+m.text).join('\n\n');mut(()=>{addFile({name:c.title.replace(/[\\/:*?"<>|…]/g,'')+' (chat).txt',kind:'doc',text:txt})},{silent:true});toast('Saved to Files',' ',{label:'Open',fn:()=>go('/files')})}},{sep:true},{label:'Delete chat',icon:'trash',danger:true,fn:()=>confirmDlg({title:'Delete this chat?',text:'The conversation will be removed. Things the helper created (to-dos, files, routines) stay where they are.',label:'Delete chat',danger:true,fn:()=>{mut(()=>{W().chats=W().chats.filter(x=>x.id!==c.id)});go('/chat')}})}])};
function histHtml(){const cs=W().chats.slice().sort((a,b)=>b.at-a.at);if(!cs.length)return `<div class="ak-help" style="padding:12px 8px">Your chats will show up here.</div>`;let g='',h='';cs.forEach(c=>{const k=dkey(c.at)===dkey()?'Today':dkey(c.at)===dkey(now()-DAY)?'Yesterday':'Earlier';if(k!==g){g=k;h+=`<div class="ak-overline">${k}</div>`}h+=`<a class="hist-item" href="#/chat/${c.id}"${c.id===ui.chatId?' aria-current="page"':''}>${ic('chat','ak-ic--sm')}<span class="clip">${esc(c.title)}</span></a>`});return h}
A.histSheet=()=>dialog({title:'Chats',cls:'sheet',body:`<div class="ak-stack" style="gap:2px" data-dclose>${histHtml()}</div>`});

/* ---------- view ---------- */
V.chat={fixed:true,title:r=>'Chat',render(el,r){
  const ws=W(),id=r.params[0],chat=id?ws.chats.find(c=>c.id===id):null;if(id&&!chat){go('/chat');return}
  if(!id&&!r.q.get('new')&&false){}
  ui.chatId=chat?chat.id:null;if(!chat&&!r.params.length)ui.stick=true;
  const helper=helperOf(chat?chat.helper:ui.helperId||'aiki'),fn=firstName(),lim=actionLimit(),used=usedToday();
  const demo=SRV.on?!(ws.ai&&ws.ai.enabled):!db.settings.apiKey;
  const note=demo&&!db.settings.chatNoteDismissed?`<div class="ak-banner ak-banner--info chat-note">${ic('info','ak-ic--sm')}<span><strong>Demo helper.</strong> I can add to-dos, set up routines, write documents, read CSV files and draft emails. For open questions, ${SRV.on?'ask the person who runs Aiki to turn on the AI helper.':'add a Claude API key in <a href="#/settings/developer">Settings</a>.'}</span><button type="button" class="ak-btn ak-btn--secondary ak-btn--sm" data-act="dismissNote">Got it</button></div>`:'';
  const usage=used>=lim*.8?`<div class="ak-banner ak-banner--warn chat-note">${ic('alert','ak-ic--sm')}<span>You have used ${used} of ${lim} helper actions today.</span><a class="ak-btn ak-btn--sm" href="#/settings/billing">See plans</a></div>`:'';
  const body=chat?`<div class="msgs-in" id="msgs-in">${note}${usage}${chat.msgs.map(m=>msgHtml(m,chat)).join('')}</div>`:`<div class="hero"><h1 class="ak-display">What should we get done, ${esc(fn)}?</h1><p class="ak-muted" style="margin:0">Say it once. ${esc(helper.name)} does the work and asks before anything leaves the app.</p></div><div class="msgs-in" id="msgs-in">${note}${usage}<div class="ak-starters" role="group" aria-label="Ideas to start with" style="justify-content:center">${STARTERS.map((s,i)=>`<button type="button" class="ak-pill" data-act="starter" data-i="${i}">${ic(s[0],'ak-ic--sm')} ${s[1]}</button>`).join('')}</div></div>`;
  el.innerHTML=`<div class="chat"><aside class="chat-hist" aria-label="Chats"><button type="button" class="ak-btn ak-btn--secondary" data-act="newChat" style="justify-content:flex-start">${ic('plus','ak-ic--sm')} New chat</button>${histHtml()}</aside><section class="chat-main" aria-label="Conversation"><div class="chat-bar${chat?'':' nochat'}"><button type="button" class="iconbtn hist-btn" data-act="histSheet" aria-label="Chats">${ic('history')}</button><h1 class="grow clip" style="margin:0;font:600 16px/22px var(--font-sans)">${chat?esc(chat.title):'New chat'}</h1>${chat?`<span class="ak-chip">${esc(helper.name)}</span>`:''}<button type="button" class="iconbtn" data-act="newChat" aria-label="New chat" id="nc-m">${ic('plus')}</button>${chat?`<button type="button" class="iconbtn" data-act="chatMenu" aria-label="Chat options" aria-haspopup="menu">${ic('more')}</button>`:''}</div><div class="msgs" id="msgs" aria-live="off">${body}</div><div class="comp-wrap"><div class="comp-in"><div class="ak-composer" data-force><div class="att-row" id="attrow">${attHtml()}</div><textarea id="cmp" rows="1" aria-label="Message ${esc(helper.name)}" placeholder="Tell ${esc(helper.name)} what you need. Type or tap the mic." data-in="draft" data-key="cmp"></textarea><div class="bar"><button type="button" class="ak-btn ak-btn--ghost ak-btn--icon" data-act="addMenu" aria-label="Add a file" aria-haspopup="menu">${ic('plus')}</button><button type="button" class="ak-pill" data-act="modeMenu" aria-haspopup="menu"><span class="clip">${cap(db.settings.mode)}</span>${ic('chev','ak-ic--sm')}</button><button type="button" class="ak-pill" data-act="helperMenu" aria-haspopup="menu"><span class="clip">${esc(helper.name)}</span>${ic('chev','ak-ic--sm')}</button><button type="button" class="ak-btn ak-btn--ghost ak-btn--icon" style="margin-left:auto" data-act="mic" id="micbtn" aria-label="Dictate" aria-pressed="false">${ic('mic')}</button><button type="button" class="ak-btn ak-btn--icon ak-send" id="sendbtn" data-act="send" aria-label="Send" disabled>${ic('send')}</button></div></div><input type="file" id="chatfile" multiple hidden data-ch="chatFiles"></div></div></section></div>`;
  const ta=$('#cmp');ta.value=ui.draft||'';autosize(ta);updateSendBtn();
  const msgs=$('#msgs');msgs.onscroll=()=>{ui.stick=msgs.scrollHeight-msgs.scrollTop-msgs.clientHeight<90};if(chat){ui.stick=true;msgs.style.scrollBehavior='auto';msgs.scrollTop=msgs.scrollHeight;msgs.style.scrollBehavior=''}
  if(!coarse()&&!stack.length)ta.focus({preventScroll:true});
  const cm=$('.chat-main');cm.ondragover=e=>{if(e.dataTransfer&&[...e.dataTransfer.types].includes('Files'))e.preventDefault()};cm.ondrop=async e=>{if(!e.dataTransfer||!e.dataTransfer.files.length)return;e.preventDefault();for(const f of e.dataTransfer.files){const rec=await ingestFile(f,{quiet:true});if(rec)ui.attach.push({id:rec.id,name:rec.name})}refreshAtt()};
}};
