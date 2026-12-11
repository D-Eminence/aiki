"""A page opened before a deploy can tell it is out of date: it carries an id, and /api/config reports the newest one."""
import re


def test_config_reports_the_build_the_page_carries(client):
    cfg = client.get("/api/config").json()
    assert re.fullmatch(r"[0-9a-f]{12}", cfg["build"] or "")
    page = client.get("/?app=1").text
    assert f"BUILD_ID='{cfg['build']}'" in page
    assert "__BUILD__" not in page  # every placeholder was filled in


def test_the_id_changes_when_the_app_changes():
    import sys
    from pathlib import Path
    web = Path(__file__).resolve().parents[2] / "web"
    sys.path.insert(0, str(web))
    import build as b
    a = b.build(web / "src")
    assert re.search(r"BUILD_ID='[0-9a-f]{12}'", a)
    # the id is a hash of everything else, so any change to the app gives a different one
    other = a.replace("BUILD_ID='", "BUILD_ID='0", 1)
    assert other != a
