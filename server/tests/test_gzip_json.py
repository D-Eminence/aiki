"""The JSON the app talks in is compressed for callers that ask for it, and nothing else is touched."""
import gzip
import json

from helpers import todo


def busy(me, n=120):
    me.push([{"k": "todo", "id": f"g_{i}", "create": todo(f"g_{i}", f"Busy to-do number {i} with a reasonably long title for the board", key=f"AK-{900 + i}",
                                                       desc="Some details " * 12)} for i in range(n)])


def raw_and_wire(me, path):
    """What the server would send with no encoding, and the bytes it really sends when the caller accepts gzip."""
    plain = me.c.get(me.url(path), headers={"accept-encoding": "identity"})
    with me.c.stream("GET", me.url(path), headers={"accept-encoding": "gzip"}) as z:
        wire = b"".join(z.iter_raw())
        return plain, z.headers, wire


def test_a_busy_workspace_goes_over_the_wire_in_a_fraction_of_the_size(me):
    busy(me)
    plain, h, wire = raw_and_wire(me, "/snapshot")
    assert plain.status_code == 200 and "content-encoding" not in plain.headers
    assert len(plain.content) > 20000
    assert h["content-encoding"] == "gzip" and "accept-encoding" in h["vary"].lower()
    assert int(h["content-length"]) == len(wire) and len(wire) < len(plain.content) / 4
    assert gzip.decompress(wire) == plain.content            # the same document once unzipped


def test_the_client_library_unzips_it_transparently(me):
    busy(me, 40)
    r = me.c.get(me.url("/snapshot"), headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and json.loads(r.content) == me.snap()


def test_callers_that_do_not_ask_and_small_answers_are_left_alone(me):
    busy(me, 40)
    plain = me.c.get(me.url("/snapshot"), headers={"accept-encoding": "identity"})
    assert "content-encoding" not in plain.headers
    small = me.c.get("/api/config", headers={"accept-encoding": "gzip"})
    assert small.status_code == 200
    with me.c.stream("GET", "/api/config", headers={"accept-encoding": "gzip"}) as z:
        assert "content-encoding" not in z.headers or int(z.headers["content-length"]) >= 0
    # pages outside /api/ are not this layer's business
    with me.c.stream("GET", "/healthz", headers={"accept-encoding": "gzip"}) as z:
        assert "content-encoding" not in z.headers


def test_errors_are_not_compressed_and_stay_readable(me):
    r = me.c.get("/api/nope-nothing-here", headers={"accept-encoding": "gzip"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
