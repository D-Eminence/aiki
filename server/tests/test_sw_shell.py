"""How the service worker opens the app page: from the saved copy at once (installed app, or any ?app=1 visit), the network first for everything else.
Run in Node with a pretend browser around the real worker code."""
import json
import shutil
import subprocess
import textwrap

import pytest

from aiki import pwa

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

HARNESS = textwrap.dedent("""
    const listeners = {};
    const store = new Map();
    let netCalls = 0, netMode = 'hang', waits = [];
    class Res { constructor(body, h = {}, ok = true) { this.body = body; this.headers = {get: k => h[k.toLowerCase()] || null}; this.ok = ok; }
                clone() { return this; } }
    global.Response = Res;
    global.self = {
      addEventListener: (n, f) => { listeners[n] = f; },
      registration: {}, clients: {matchAll: async () => [], claim: async () => {}}, skipWaiting: async () => {}, location: {origin: 'http://x'},
    };
    global.location = self.location;
    global.caches = {open: async () => ({put: async (k, v) => { store.set(typeof k === 'string' ? k : k.url, v); }, match: async k => store.get(typeof k === 'string' ? k : k.url) || null}),
                     keys: async () => [], delete: async () => {}};
    global.fetch = (req) => { netCalls++; if (netMode === 'hang') return new Promise(() => {}); if (netMode === 'fail') return Promise.reject(new Error('offline'));
                              return Promise.resolve(new Res('NEW-APP', {'x-aiki-page': 'app'})); };
    const realSetTimeout = global.setTimeout;
    // a wait of any length takes no time
    global.setTimeout = (f, ms) => { Promise.resolve().then(f); return 0; };
    eval(process.env.SW_SRC);
    async function nav(u) {
      const url = new URL('http://x' + u); let answer; waits = [];
      listeners.fetch({request: {method: 'GET', url: url.href, mode: 'navigate'}, respondWith: p => { answer = p; }, waitUntil: p => waits.push(p)});
      const r = await Promise.race([answer, new Promise(r => realSetTimeout(() => r('NO ANSWER'), 200))]);
      return typeof r === 'string' ? r : r.body;
    }
    (async () => {
      const out = {};
      store.set('/__app', new Res('SAVED-APP', {'x-aiki-page': 'app'}));
      store.set('/__landing', new Res('SAVED-LANDING', {'x-aiki-page': 'landing'}));
      netMode = 'hang';  out.appHangs = await nav('/?app=1');                    // the server is asleep or the line is dead
      netMode = 'ok';    netCalls = 0; out.appOk = await nav('/?app=1'); out.appFetched = netCalls;   // still asks for the newest copy, for next time
      await Promise.all(waits); out.kept = store.get('/__app').body;
      store.set('/__app', new Res('SAVED-APP', {'x-aiki-page': 'app'}));
      netMode = 'ok';    out.plainOk = await nav('/');                           // no ?app=1: the server decides between welcome page and app, so the network answers
      netMode = 'fail';  out.plainOffline = await nav('/');
      store.delete('/__app'); netMode = 'hang';
      out.noCopyYet = await nav('/?app=1');                                      // first ever visit: nothing saved, so it waits for the network (and falls back after the slow limit)
      console.log(JSON.stringify(out));
    })();
""")


@pytest.fixture(scope="module")
def run():
    src = pwa.SW.replace("__VERSION__", "test")
    r = subprocess.run(["node", "-e", HARNESS], env={"SW_SRC": src, "PATH": shutil.os.environ["PATH"]}, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_the_installed_app_opens_from_the_saved_copy_even_when_the_network_hangs(run):
    assert run["appHangs"] == "SAVED-APP"


def test_the_newest_copy_is_still_fetched_and_kept_for_next_time(run):
    assert run["appOk"] == "SAVED-APP" and run["appFetched"] == 1 and run["kept"] == "NEW-APP"


def test_a_visit_without_the_app_marker_still_asks_the_network_first(run):
    assert run["plainOk"] == "NEW-APP"
    assert run["plainOffline"] == "NEW-APP"        # offline: the copy kept from the last good answer


def test_with_nothing_saved_the_first_visit_does_not_pretend(run):
    assert run["noCopyYet"] != "SAVED-APP"
