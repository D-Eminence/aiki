"""Starting templates on the "What will you use Aiki for?" screen: every one builds into a sound workspace, the picker lists each once,
team and project work comes first, Skip for now starts empty, and the screen fits a small phone."""
import sys; sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *

t = T(); pg = t.pg; t.open()

# ---- the picker, before anyone chooses
pg.fill('#ob_n', 'Amina Bello'); pg.click('text=Continue'); pg.wait_for_timeout(300)
t.ok('What will you use Aiki for?' in pg.inner_text('#app'), 'the template screen opens after the name step')
ids = pg.evaluate("[...document.querySelectorAll('.tplgrid button')].map(b=>b.dataset.v)")
want = pg.evaluate("Object.keys(TEMPLATES)")
t.ok(len(ids) == len(set(ids)) and sorted(ids) == sorted(want), f'each of the {len(want)} templates is listed exactly once')
t.ok(len(ids) >= 20, f'there are plenty to pick from: {len(ids)}')
groups = pg.evaluate("[...document.querySelectorAll('.tplhead')].map(h=>h.textContent)")
t.ok(groups[0] == 'Teams and projects' and len(groups) == 5, 'grouped, with team and project work first: ' + ' | '.join(groups))
first = pg.evaluate("document.querySelector('.tplgrid button').innerText.replace(/\\n/g,' | ')")
t.ok('Manage a team' in first, 'the first choice is for teams: ' + first)
t.ok(pg.evaluate("document.querySelector('.tplgrid button[aria-pressed=true]').dataset.v") == 'team', 'the first one is selected to start with')
t.ok('never adds to-dos' in pg.inner_text('#app'), 'the screen says Aiki never adds to-dos for you')
t.ok(pg.locator('[data-act=onbSkip]').count() == 1 and 'Skip for now' in pg.inner_text('.onb-actions'), 'there is a Skip for now button')
t.shot('300_templates')

# ---- every template builds into a sound workspace
res = pg.evaluate("""(()=>{
  const out=[],okStatus=new Set(STATUS.map(s=>s[0])),okPrio=new Set(PRIO.map(p=>p[0]));
  for(const id of Object.keys(TEMPLATES)){
    const bad=[],ws=newWs('w_'+id,'Test');
    try{seedWorkspace(ws,id,'Amina')}catch(e){out.push([id,['threw: '+e.message]]);continue}
    const sp=new Set(ws.spaces.map(s=>s.id)),fo=new Set(ws.folders.map(f=>f.id)),keys=new Set();
    for(const x of ws.todos){
      if(!x.title||x.title.length>140)bad.push('title '+x.title);
      if(!okStatus.has(x.status))bad.push('status '+x.status);
      if(!okPrio.has(x.priority))bad.push('priority '+x.priority);
      if(x.due!=null&&!/^\\d{4}-\\d{2}-\\d{2}$/.test(x.due))bad.push('due '+x.due);
      if(x.space&&!sp.has(x.space))bad.push('space '+x.space);
      if(x.assignee&&!(x.assignee.type==='person'&&x.assignee.id==='me')&&!(x.assignee.type==='helper'&&x.assignee.id==='aiki'))bad.push('assignee '+JSON.stringify(x.assignee));
      if(keys.has(x.key))bad.push('key twice '+x.key);keys.add(x.key)}
    for(const f of ws.files){if(f.folder&&!fo.has(f.folder))bad.push('folder '+f.folder);if(!f.text||!f.size)bad.push('empty file '+f.name);if(f.kind==='sheet'&&f.text.split('\\n').length<3)bad.push('thin sheet '+f.name)}
    for(const r of ws.routines){if(!r.name||!r.prompt||!(r.next>Date.now()))bad.push('routine '+r.name)}
    for(const h of ws.helpers)for(const a of h.abilities)if(!AB[a])bad.push('ability '+a);
    for(const s of ws.spaces)if(!s.name||!s.members.length)bad.push('space '+s.name);
    const folderOf=new Set();ws.folders.forEach(f=>{if(folderOf.has(f.id))bad.push('folder twice '+f.id);folderOf.add(f.id)});
    out.push([id,bad,ws.todos.length,ws.spaces.length,ws.files.length,ws.routines.length,ws.template])}
  return out})()""")
problems = [(r[0], r[1]) for r in res if r[1]]
t.ok(not problems, 'every template builds with valid to-dos, files, spaces, routines and helpers' + (f': {problems}' if problems else ''))
withtodos = [r[0] for r in res if r[2]]
t.ok(not withtodos, 'no template adds to-dos: every to-do in a workspace is one a person made' + (f': {withtodos}' if withtodos else ''))
t.ok((next(r for r in res if r[0] == 'blank')[2], next(r for r in res if r[0] == 'blank')[3], next(r for r in res if r[0] == 'blank')[5]) == (0, 0, 0), 'Just exploring stays empty')
teamish = ['team', 'project', 'product', 'agency', 'marketing', 'people', 'events', 'startup', 'ngo']
weak = [r[0] for r in res if r[0] in teamish and r[3] < 1]
t.ok(not weak, 'team and project templates have a shared space' + (f': {weak}' if weak else ''))
print('   counts (todos/spaces/files/routines):', {r[0]: r[2:6] for r in res})

# ---- choosing one seeds the workspace; the old five still work
pg.click('button[data-v=project]'); pg.click('text=Continue'); pg.wait_for_timeout(300)
pg.click('text=Open my workspace'); pg.wait_for_timeout(600)
w = t.ws()
t.ok(w['template'] == 'project' and len(w['todos']) == 0 and len(w['spaces']) == 1, f"the project template made a space and {len(w['files'])} files, and no to-dos ({len(w['todos'])})")
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(500)
t.ok(pg.locator('.ak-task').count() == 0, 'the To-dos page starts empty')
t.shot('301_project_todos')

# ---- Skip for now: a new person, straight to an empty workspace
t.ctx.clear_cookies(); pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_timeout(500)
pg.fill('#ob_n', 'Tunde Ade'); pg.click('text=Continue'); pg.wait_for_timeout(300)
pg.click('[data-act=onbSkip]'); pg.wait_for_timeout(700)
w = t.ws()
t.ok(w['template'] == 'blank' and len(w['todos']) == 0 and t.state()['user']['onboarded'] is True, 'Skip for now opens an empty workspace')

# ---- it fits a small phone (no sideways scrolling, buttons inside the screen)
t.ctx.clear_cookies(); pg.evaluate("localStorage.clear()")
pg.set_viewport_size({'width': 320, 'height': 640}); pg.reload(); pg.wait_for_timeout(500)
pg.fill('#ob_n', 'Zainab'); pg.click('text=Continue'); pg.wait_for_timeout(300)
over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
t.ok(over <= 0, f'no sideways scrolling at 320px (overflow {over}px)')
box = pg.evaluate("(()=>{const r=document.querySelector('.onb-actions').getBoundingClientRect();return [r.left,r.right,r.bottom,innerWidth,innerHeight]})()")
t.ok(box[0] >= 0 and box[1] <= box[3] + 1 and box[2] <= box[4] + 1, f'the Continue bar stays on screen while the list scrolls: {box}')
pg.evaluate("window.scrollTo(0, 300)"); pg.wait_for_timeout(200)
box2 = pg.evaluate("(()=>{const r=document.querySelector('.onb-actions').getBoundingClientRect();return [r.bottom,innerHeight]})()")
t.ok(box2[0] <= box2[1] + 1, f'still visible after scrolling: {box2}')
t.shot('302_templates_phone')
t.done()
