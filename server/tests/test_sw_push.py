"""The service worker's push handler, run in Node with a pretend browser: what a message, a piece of work and a call each do on a
locked phone. (A real Chrome in the test sandbox refuses notification permission, so this is the way to run the real worker code.)"""
import json
import shutil
import subprocess
import textwrap

import pytest

from aiki import pwa

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

HARNESS = textwrap.dedent("""
    const listeners = {};
    let shown = [], now = 0, windows = [], closedAt = null;
    global.self = {
      addEventListener: (n, f) => { listeners[n] = f; },
      registration: {
        showNotification: async (title, o) => { shown.push({title, ...o, at: now}); },
        getNotifications: async ({tag}) => (closedAt !== null ? [] : shown.filter(n => n.tag === tag).slice(-1).map(n => ({close: () => { closedAt = now; }}))),
      },
      clients: {matchAll: async () => windows, claim: async () => {}, openWindow: async () => {}},
      skipWaiting: async () => {}, location: {origin: 'http://x'},
    };
    global.location = self.location;
    global.caches = {open: async () => ({put: async () => {}, match: async () => null}), keys: async () => [], delete: async () => {}};
    // time moves at once: a wait of 6 seconds takes no time, but is counted
    global.setTimeout = (f, ms) => { now += ms; Promise.resolve().then(f); return 0; };
    eval(process.env.SW_SRC);
    async function push(d, o = {}) {
      shown = []; closedAt = null; windows = o.windows || [];
      let p; await listeners.push({data: {json: () => d, text: () => ''}, waitUntil: x => { p = x; }});
      await p;
      if (o.afterFirst) {}   // (the call test below changes the world between rings through windows / closedAt)
      return shown;
    }
    (async () => {
      const out = {};
      out.message = await push({title: 'Tunde', body: 'Are you there?', url: '/u', tag: 'talk-1', urgency: 'high', kind: 'message'});
      out.work = await push({title: 'New work', body: 'Count', url: '/u', tag: 'w', urgency: 'high', kind: 'work'});
      out.reminder = await push({title: 'Due', body: 'x', url: '/u', tag: 'r', urgency: 'high'});
      out.call = await push({title: 'Amina started Standup', body: 'Tap to join', url: '/c', tag: 'meet-1', urgency: 'high', kind: 'call'});
      out.callAnswered = (await (async () => {   // the person dismisses it after the first ring
        shown = []; closedAt = null; windows = [];
        const orig = self.registration.getNotifications;
        self.registration.getNotifications = async () => [];   // the person dismissed it while it was ringing
        let p; await listeners.push({data: {json: () => ({title: 'Call', tag: 'meet-2', urgency: 'high', kind: 'call', url: '/c'})}, waitUntil: x => { p = x; }});
        await p; self.registration.getNotifications = orig; return shown;
      })());
      out.callWhileLooking = await push({title: 'Call', tag: 'meet-3', urgency: 'high', kind: 'call', url: '/c'}, {windows: [{visibilityState: 'visible', focused: true}]});
      out.forced = await push({title: 'Test', tag: 'test', kind: 'message', force: true}, {windows: [{visibilityState: 'visible', focused: true}]});
      console.log(JSON.stringify(out));
    })();
""")


@pytest.fixture(scope="module")
def run():
    src = pwa.SW.replace("__VERSION__", "test")
    r = subprocess.run(["node", "-e", HARNESS], env={"SW_SRC": src, "PATH": shutil.os.environ["PATH"]}, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_a_message_buzzes_once_and_does_not_stay_on_the_screen(run):
    (n,) = run["message"]
    assert n["vibrate"] == [120, 80, 120] and n["requireInteraction"] is False and n["silent"] is False and "actions" not in n


def test_assigned_work_buzzes_once(run):
    (n,) = run["work"]
    assert n["vibrate"] == [200, 100, 200] and n["requireInteraction"] is False


def test_an_urgent_reminder_without_a_kind_still_stays_until_tapped(run):
    (n,) = run["reminder"]
    assert n["requireInteraction"] is True


def test_a_call_keeps_ringing_with_a_join_button_until_it_has_rung_five_more_times(run):
    rings = run["call"]
    assert len(rings) == 6   # once, and again every 6 seconds for 30 seconds
    assert [r["at"] for r in rings] == [0, 6000, 12000, 18000, 24000, 30000]
    first = rings[0]
    assert first["requireInteraction"] is True and first["renotify"] is True and first["tag"] == "meet-1"
    assert [a["action"] for a in first["actions"]] == ["join", "dismiss"] and first["vibrate"][0] == 700


def test_a_call_stops_ringing_once_it_is_answered_or_dismissed(run):
    assert len(run["callAnswered"]) == 1


def test_a_call_does_not_ring_on_the_lock_screen_when_the_person_is_already_looking_at_aiki(run):
    assert run["callWhileLooking"] == []


def test_the_test_button_always_shows(run):
    assert len(run["forced"]) == 1
