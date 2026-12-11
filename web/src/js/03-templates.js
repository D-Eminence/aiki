/* ================= Aiki: more starting points =================
   Each template is plain data, turned into a workspace by tplBuild():
     spaces   [id, name, what it is for]
     folders  [id, name, 'shared' | 'private']
     files    [name, 'doc' | 'sheet', folder id, text]
   routines {name, prompt, freq, time, days, tpl}      helpers {id, name, job, abilities}
   The first five (shop, school, community, freelance, blank) are in 00-core.js. Team and project work comes first on purpose.
   Starting points never add to-dos: every to-do in a workspace is one its owner or a teammate made. */
function tplBuild(o){
  return function(ws){
    const sp={};
    (o.spaces||[]).forEach(([id,name,desc])=>{sp[id]='s_'+id;ws.spaces.push({id:'s_'+id,name,desc,members:['me'],created:now()})});
    (o.folders||[]).forEach(([id,name,vis])=>addFolder({id:'d_'+id,name,vis:vis||'shared'},ws));
    (o.files||[]).forEach(([name,kind,folder,text])=>addFile({name,kind,folder:folder?'d_'+folder:null,vis:'shared',text:typeof text==='function'?text():text},ws));
    (o.routines||[]).forEach(r=>{const x={tpl:'custom',...r};if(r.days)x.days=r.days.slice();addRoutine(x,ws)});
    (o.helpers||[]).forEach(h=>ws.helpers.push({scope:'Workspace',conc:1,instr:'',...h}))}}
const tplDef=(title,blurb,o)=>({title,blurb,build:tplBuild(o)});

/* the sample sheets and documents */
const SHEETS={
  tasks:csvOf([['Task','Owner','Priority','Status','Due'],['Prepare the monthly report','Amina','High','In progress','Fri'],['Fix the checkout page','Tunde','Urgent','To do','Wed'],['Call the new supplier','Ngozi','Medium','To do','Thu'],['Update the price list','Chidi','Low','Done','Mon']]),
  milestones:csvOf([['Milestone','Owner','Due','Status'],['Kick-off meeting','Amina','Week 1','Done'],['Requirements agreed','Tunde','Week 2','In progress'],['First version ready','Ngozi','Week 6','To do'],['Review and sign-off','Amina','Week 8','To do'],['Launch','Chidi','Week 10','To do']]),
  risks:csvOf([['Risk','Likelihood','Impact','Owner','What we will do'],['Key person is away','Medium','High','Amina','Name a back-up for each task'],['Costs go over budget','Medium','High','Tunde','Check spending every Friday'],['Scope keeps growing','High','Medium','Ngozi','Write down what is out of scope']]),
  backlog:csvOf([['Item','Type','Priority','Status','Estimate (days)'],['Sign-in with a phone number','Feature','High','Planned',3],['Slow loading on weak networks','Bug','Urgent','In progress',2],['Export a report as PDF','Feature','Medium','Backlog',2],['Dark mode','Feature','Low','Backlog',3]]),
  metrics:csvOf([['Month','Customers','Revenue','Costs'],['Sep',12,240000,310000],['Oct',19,380000,330000],['Nov',31,620000,350000]]),
  clients:csvOf([['Client','Project','Stage','Owner','Value'],['Bright Foods','Brand refresh','Design','Amina',450000],['Arewa Tech','Website','Proposal sent','Tunde',900000],['Kemi Stores','Social media','Live','Ngozi',150000]]),
  content:()=>csvOf([['Date','Channel','Post','Owner','Status'],[addDays(1),'Instagram','Customer story','Amina','Draft'],[addDays(2),'Facebook','Weekend offer','Ngozi','Approved'],[addDays(4),'Newsletter','Monthly update','Chidi','Idea'],[addDays(6),'WhatsApp status','New arrivals','Amina','Idea']]),
  hiring:()=>csvOf([['Role','Candidate','Stage','Interviewer','Date'],['Sales assistant','Bola A.','Interview','Amina',addDays(2)],['Accountant','Ife O.','Shortlisted','Tunde',addDays(4)],['Driver','Sani M.','Applied','',''],['Sales assistant','Joy E.','Offer sent','Amina','']]),
  guests:csvOf([['Name','Contact','RSVP','Table'],['Mr and Mrs Bello','0803 000 0000','Yes',1],['Dr Okafor','0805 000 0000','Maybe',2],['Hajiya Zainab','0809 000 0000','Yes',1],['Pastor Ade','0807 000 0000','No','']]),
  eventBudget:csvOf([['Item','Estimate','Actual','Paid'],['Venue',250000,250000,'Yes'],['Catering',400000,'','No'],['Sound and lights',120000,'','No'],['Photographer',80000,'','No']]),
  menu:()=>csvOf([['Date','Covers','Sales','Food cost','Notes'],[addDays(-3),84,246000,92000,''],[addDays(-2),61,181000,70000,'Rain'],[addDays(-1),97,298000,101000,'Birthday party']]),
  rent:()=>csvOf([['Unit','Tenant','Rent per month','Paid until','Status'],['Flat 1','Mr Yusuf',150000,addDays(-5),'Overdue'],['Flat 2','Mrs Eze',180000,addDays(20),'Paid'],['Shop A','Mama Tola',220000,addDays(8),'Paid'],['Flat 3','','','','Vacant']]),
  season:()=>csvOf([['Crop','Plot','Plant by','Harvest','Status'],['Maize','North field',addDays(7),addDays(110),'Land cleared'],['Cassava','River side',addDays(14),addDays(280),'Planned'],['Tomatoes','Greenhouse',addDays(3),addDays(75),'Seedlings']]),
  deliveries:csvOf([['Order','Customer','Driver','Status','Due'],['ORD-301','Kemi Stores','Musa','On the way','Today'],['ORD-302','Bright Foods','Sani','Packed','Today'],['ORD-303','Arewa Tech','','Waiting for a driver','Tomorrow']]),
  reading:csvOf([['Paper','Author','Read','Key point'],['Mobile money and small traders','Okoye 2022','Yes','Fees matter more than distance'],['Health records in clinics','Bello 2021','No',''],['Survey methods guide','Adams 2019','No','']]),
  volunteers:csvOf([['Name','Role','Phone','Available'],['Amina B.','Registration','0803 000 0000','Sat'],['Tunde A.','Setup','0805 000 0000','Fri, Sat'],['Ngozi C.','Catering','0809 000 0000','Sat']]),
};
const DOCS={
  meeting:`Weekly team meeting\nDate:           Led by:           Notes by:\n\n1. Wins since last time\n-\n\n2. What is blocked\n-\n\n3. Priorities for this week (one owner for each)\n-\n\n4. Decisions made\n-\n\n5. Actions (what, who, by when)\n-\n`,
  teamRules:`How our team works\n\n- Everything we do is a to-do with one owner and a due date.\n- We update our to-dos before the daily stand-up.\n- If something will be late, we say so before the deadline, not after.\n- Finished work is reviewed by the person who asked for it.\n- We answer messages within one working day.\n\nChange this to fit your team, then add it under Policies so everyone can agree to it.`,
  plan:`Project plan\n\nGoal (one sentence):\n\nWho it is for:\n\nHow we will know it worked:\n\nScope (what is in):\n\nOut of scope (what is not):\n\nMilestones and dates: see Milestones.csv\n\nBudget:\n\nProject owner:      Sponsor:\n\nTeam and roles:\n\nHow we report progress: weekly status every Friday.\n`,
  release:`Release checklist\n\n[ ] All planned items are done or moved to the next sprint\n[ ] Bugs marked urgent are fixed\n[ ] Tested on a phone and a laptop\n[ ] Tested on a slow connection\n[ ] Release notes written\n[ ] Backup taken\n[ ] Team told about the release time\n[ ] Someone is on call for the first day\n`,
  update:`Monthly update for supporters\n\nHighlights this month:\n-\n\nNumbers (customers, revenue, costs): see Metrics.csv\n\nWhat went wrong and what we learned:\n-\n\nWhat we need help with (introductions, advice, money):\n-\n\nNext month:\n-\n`,
  proposal:`Proposal for [client]\n\nWhat you asked for:\n\nWhat we will do:\n\nWhat you will get (deliverables and dates):\n\nPrice and payment terms:\n\nWhat we need from you:\n\nHow to say yes:\n`,
  brief:`Campaign brief\n\nGoal (one measurable result):\n\nWho we are talking to:\n\nMain message:\n\nChannels and dates:\n\nBudget:\n\nHow we will measure it:\n\nApprover:\n`,
  hire:`New hire checklist\n\nBefore day one\n[ ] Signed offer and staff policies\n[ ] Accounts and tools ready\n[ ] A buddy chosen\n\nDay one\n[ ] Welcome and tour\n[ ] Meet the team\n[ ] First small task assigned\n\nFirst month\n[ ] Weekly check-in with their manager\n[ ] Goals agreed in writing\n[ ] Feedback at the end of the month\n`,
  runofshow:`Run of show\n\nTime      What happens                 Who\n08:00     Venue open, setup            Volunteers\n10:00     Guests arrive                Registration\n11:00     Programme starts             MC\n13:00     Lunch                        Catering\n15:00     Closing and thanks           Host\n16:00     Pack up                      Volunteers\n`,
  outline:`Thesis outline\n\nWorking title:\n\nResearch question:\n\n1. Introduction\n2. Literature review\n3. Method\n4. Results\n5. Discussion\n6. Conclusion\n\nSupervisor:        Next meeting:\n`,
};
const STANDUP={name:'Daily stand-up summary',prompt:'Look at my to-dos. Tell me what moved yesterday, what is due today, and anything blocked or overdue, grouped by owner.',freq:'weekdays',time:'09:00',days:[1,2,3,4,5]};
const FRIDAY={name:'Friday status report',prompt:'Write this week\'s status report from my to-dos: done, in progress, late, and what is planned for next week.',freq:'weekly',days:[5],time:'16:00',tpl:'report'};

Object.assign(TEMPLATES,{
 team:tplDef('Manage a team','Assign work, daily stand-ups and weekly reviews',{
   spaces:[['team','Our team','Day-to-day work for the whole team']],
   folders:[['plans','Plans'],['meet','Meeting notes'],['rules','Team rules']],
   files:[['Team tasks.csv','sheet','plans',SHEETS.tasks],['Weekly meeting notes.txt','doc','meet',DOCS.meeting],['How our team works.txt','doc','rules',DOCS.teamRules]],
   routines:[STANDUP,FRIDAY],
   helpers:[{id:'h_standup',name:'Stand-up helper',job:'Collects updates, spots blockers and drafts the stand-up summary.',abilities:['notes','todo','followup','plan']}]}),
 project:tplDef('Run a project','Plan, milestones, risks and weekly status',{
   spaces:[['proj','Project','Plan, tasks and decisions for this project']],
   folders:[['plan','Plan'],['risk','Risks and decisions'],['stat','Status reports']],
   files:[['Project plan.txt','doc','plan',DOCS.plan],['Milestones.csv','sheet','plan',SHEETS.milestones],['Risk register.csv','sheet','risk',SHEETS.risks]],
   routines:[{name:'Monday project check-in',prompt:'For each milestone, list what is overdue, what is due this week and what is blocked.',freq:'weekly',days:[1],time:'08:30'},FRIDAY],
   helpers:[{id:'h_reporter',name:'Project reporter',job:'Reads the milestones and to-dos and writes the weekly status.',abilities:['sheet','write_doc','plan','todo']}]}),
 product:tplDef('Build a product or software','Backlog, bugs, sprints and releases',{
   spaces:[['prod','Product','Backlog, bugs and releases']],
   folders:[['spec','Specs'],['rel','Releases']],
   files:[['Backlog.csv','sheet','spec',SHEETS.backlog],['Release checklist.txt','doc','rel',DOCS.release]],
   routines:[STANDUP,{name:'Sprint retro notes',prompt:'Collect what went well and badly this sprint from the done and late to-dos.',freq:'weekly',days:[5],time:'15:00'}],
   helpers:[{id:'h_notes',name:'Release notes writer',job:'Turns finished to-dos into clear release notes.',abilities:['write_doc','notes','todo']}]}),
 agency:tplDef('Run an agency or studio','Clients, deliverables, approvals and invoices',{
   spaces:[['cli','Client work','Projects and deliverables for clients']],
   folders:[['cli','Clients'],['prop','Proposals'],['inv','Invoices','private']],
   files:[['Client tracker.csv','sheet','cli',SHEETS.clients],['Proposal template.txt','doc','prop',DOCS.proposal]],
   routines:[{name:'Monday client check',prompt:'For each client, list what is due this week and what is waiting for their approval.',freq:'weekly',days:[1],time:'08:30'},FRIDAY],
   helpers:[{id:'h_cli',name:'Client follow-ups',job:'Chases approvals and unpaid invoices, after your OK.',abilities:['followup','todo','email']}]}),
 marketing:tplDef('Marketing and content','Campaigns, content calendar and social posts',{
   spaces:[['mkt','Marketing','Campaigns and content']],
   folders:[['cal','Content calendar'],['brief','Campaign briefs']],
   files:[['Content calendar.csv','sheet','cal',SHEETS.content],['Campaign brief template.txt','doc','brief',DOCS.brief]],
   routines:[{name:'Monday content plan',prompt:'Read the content calendar and tell me what must be posted this week and by whom.',freq:'weekly',days:[1],time:'08:00'},{name:'Friday results summary',prompt:'Summarise how this week\'s posts did and what to repeat.',freq:'weekly',days:[5],time:'16:00'}]}),
 people:tplDef('People and HR','Hiring, onboarding, leave and staff policies',{
   spaces:[['hr','People','Hiring and staff matters']],
   folders:[['hire','Hiring'],['staff','Staff files','private']],
   files:[['Hiring tracker.csv','sheet','hire',SHEETS.hiring],['New hire checklist.txt','doc','hire',DOCS.hire]],
   routines:[{name:'Monday people tasks',prompt:'List open hiring steps, leave requests waiting and staff to-dos that are overdue.',freq:'weekly',days:[1],time:'08:30'}]}),
 events:tplDef('Plan an event','Venue, vendors, guests, budget and the day itself',{
   spaces:[['evt','Event','Everything for this event']],
   folders:[['guests','Guests'],['money','Budget and vendors'],['plan','Programme']],
   files:[['Guest list.csv','sheet','guests',SHEETS.guests],['Budget.csv','sheet','money',SHEETS.eventBudget],['Run of show.txt','doc','plan',DOCS.runofshow]],}),
 startup:tplDef('Start-up founder','Customers, product, fundraising and your team',{
   spaces:[['biz','Start-up','Customers, product and money']],
   folders:[['met','Metrics'],['inv','Investors']],
   files:[['Metrics.csv','sheet','met',SHEETS.metrics],['Monthly update.txt','doc','inv',DOCS.update]],
   routines:[{name:'Monday focus',prompt:'From my to-dos, tell me the three things that matter most this week.',freq:'weekly',days:[1],time:'08:00',tpl:'plan'},FRIDAY]}),
 food:tplDef('Restaurant, café or food business','Menu, suppliers, shifts and daily cash-up',{
   folders:[['sales','Daily sales'],['sup','Suppliers','private'],['staff','Staff']],
   files:[['Daily sales.csv','sheet','sales',SHEETS.menu]],
   routines:[{name:'Opening checklist',prompt:'Remind me of the opening checklist: stock, cleaning, float.',freq:'weekdays',time:'07:00'},{name:'End-of-day cash-up',prompt:'Remind me to count the till and note sales and food cost.',freq:'weekdays',time:'21:00'}]}),
 clinic:tplDef('Clinic or health practice','Appointments, stock and staff rota (admin only)',{
   folders:[['admin','Admin'],['staff','Staff rota']],
   routines:[{name:'Monday admin list',prompt:'List this week\'s admin to-dos: stock, rota, renewals.',freq:'weekly',days:[1],time:'08:00'}]}),
 property:tplDef('Property and rentals','Tenants, rent, repairs and inspections',{
   folders:[['ten','Tenants','private'],['rep','Repairs']],
   files:[['Rent roll.csv','sheet','ten',SHEETS.rent]],
   routines:[{name:'Rent reminders',prompt:'From the rent roll, list rent that is overdue or due this week and draft a polite reminder for each.',freq:'weekly',days:[1],time:'08:00',tpl:'sales'}]}),
 farm:tplDef('Farm or agribusiness','Planting, inputs, labour and buyers',{
   folders:[['crop','Crops'],['cost','Costs']],
   files:[['Season plan.csv','sheet','crop',SHEETS.season]],}),
 logistics:tplDef('Delivery and logistics','Orders, drivers, routes and customer follow-up',{
   folders:[['ord','Orders'],['veh','Vehicles']],
   files:[['Deliveries.csv','sheet','ord',SHEETS.deliveries]],
   routines:[{name:'Morning dispatch list',prompt:'List today\'s deliveries by driver and flag anything late.',freq:'weekdays',time:'07:00'}]}),
 research:tplDef('Research or thesis','Reading, chapters and supervisor meetings',{
   folders:[['read','Reading'],['chap','Chapters','private']],
   files:[['Reading list.csv','sheet','read',SHEETS.reading],['Thesis outline.txt','doc','chap',DOCS.outline]],
   routines:[{name:'Weekly writing plan',prompt:'Plan my writing for the week from my to-dos.',freq:'weekly',days:[1],time:'07:30',tpl:'plan'}]}),
 personal:tplDef('Personal life and goals','Weekly plan, bills, habits and family',{
   folders:[['home','Home and bills','private']],
   routines:[{name:'Morning plan',prompt:'Plan my day from my to-dos.',freq:'weekdays',time:'07:00',tpl:'plan'},{name:'Sunday review',prompt:'Review my week: what I finished, what slipped, and what to do first on Monday.',freq:'weekly',days:[0],time:'18:00',tpl:'report'}]}),
 ngo:tplDef('Non-profit or faith group','Programmes, volunteers, donors and reports',{
   spaces:[['prog','Programmes','Planning for programmes and events']],
   folders:[['vol','Volunteers'],['don','Donors','private'],['rep','Reports']],
   files:[['Volunteers.csv','sheet','vol',SHEETS.volunteers],['Run of show.txt','doc','rep',DOCS.runofshow]],
   routines:[{name:'Weekly announcements draft',prompt:'Draft this week\'s announcements for members and volunteers.',freq:'weekly',days:[4],time:'17:00'}]}),
});

/* The order on the onboarding screen: team and project work first, and the groups the choices are sorted into. */
const TEMPLATE_GROUPS=[
  ['Teams and projects',['team','project','product','agency','marketing','people','events','startup']],
  ['Business and work',['shop','food','clinic','property','farm','logistics','freelance']],
  ['Learning and personal',['school','research','personal']],
  ['Community',['community','ngo']],
  ['Not sure yet',['blank']]];
(function(){const old={...TEMPLATES};for(const k of Object.keys(TEMPLATES))delete TEMPLATES[k];for(const [,ids] of TEMPLATE_GROUPS)for(const id of ids)if(old[id])TEMPLATES[id]=old[id];for(const k of Object.keys(old))if(!(k in TEMPLATES))TEMPLATES[k]=old[k]})();
const DEFAULT_TEMPLATE=TEMPLATE_GROUPS[0][1][0];
