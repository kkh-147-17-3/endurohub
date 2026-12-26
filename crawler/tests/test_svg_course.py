"""Additional organizer layouts using the archived route diagram as a browser image."""
from collections import Counter

import pytest

from crawler import enrich
from crawler.tests.browser_replay import BrowserReplay, CAPTURE, visible_turns
from crawler.tests.identity_replay import fulfill, replay_browser


@pytest.fixture(scope="module")
def archive():
    with replay_browser("resources-browser.zip") as bundle:
        yield bundle


@pytest.fixture
def diagram(archive):
    image = next(v for v in CAPTURE["images"].values() if v["mime"].startswith("image/svg+xml"))
    return BrowserReplay(*archive).read(image["sha256"])


@pytest.fixture
def scan(archive, diagram, monkeypatch):
    def run(html, *, verdict="course", fields=("course_images",), redirects=None):
        requests, classified = Counter(), []

        def respond(event):
            # Playwright routes don't intercept the second hop of a 302. Fulfil both locally.
            url = event["request"]["url"]
            if event["resourceType"] not in {"Document", "Image"}:
                return fulfill(cdp, event, 204, {}, b"")
            requests[url] += 1
            if event["resourceType"] == "Document":
                return fulfill(cdp, event, 200, {"Content-Type": "text/html; charset=utf-8"}, html.encode())
            if redirects and url in redirects:
                return fulfill(cdp, event, 302, {"Location": redirects[url]}, b"")
            fulfill(cdp, event, 200, {"Content-Type": "image/svg+xml; charset=utf-8"}, diagram)

        def classify(raw, *_):
            classified.append(raw)
            return verdict

        monkeypatch.setattr(enrich, "classify_image", classify)
        monkeypatch.setattr(enrich, "_download_image", lambda *_: pytest.fail("no standalone SVG fetch"))
        with archive[0].new_context(offline=True, service_workers="block") as ctx:
            page = ctx.new_page()
            cdp = ctx.new_cdp_session(page)
            cdp.on("Fetch.requestPaused", respond)
            cdp.send("Fetch.enable", {})
            enrich._watch_images(page)
            page.goto("https://event.example/2027/guide")
            race = {"title": "2027 봄 마라톤", "raceDate": "2027-03-13", "identity": "test"}
            state = {"downloads": {}, "report": {}}
            enrich._classify_images(page, race, set(fields), state, {})
        return requests, classified, state

    return run


def test_cdn_svg_without_cors_is_rendered_from_the_loaded_element(scan):
    requests, classified, state = scan("""
        <style>body{margin:0} img{display:block}</style>
        <base href="https://maps.example/2027/">
        <img alt="10km 코스" src="../course.svg#ten">
    """)
    assert requests == {"https://event.example/2027/guide": 1, "https://maps.example/course.svg": 1}
    assert len(classified) == 1, state
    assert visible_turns(classified[0]) == ("ten",)
    assert state["downloads"]["course"][0][1:] == (classified[0], "image/png")


def test_redirected_extensionless_course_uses_the_loaded_svg_only(scan):
    redirects = {"https://event.example/2027/image?id=5": "https://event.example/assets/route.svg"}
    requests, classified, state = scan('<img alt="5km 코스" src="image?id=5#five">', redirects=redirects)
    assert len(requests) == 3 and set(requests.values()) == {1}
    assert [visible_turns(b) for b in classified] == [("five",)]
    assert state["downloads"]["course"][0][1:] == (classified[0], "image/png")


def test_hidden_maps_and_decorations_do_not_spend_the_six_candidate_budget(scan):
    hidden = "".join(f'<img hidden alt="코스" src="hidden-{i}.svg#half">' for i in range(7))
    _, classified, state = scan(hidden + """
        <img src="logo.svg" alt="대회 코스">
        <img src="cloud.svg" alt="코스 안내">
        <img alt="2024 다른 마라톤 코스" src="old.svg">
        <img alt="5km 코스" src="current.svg#five">
    """)
    assert [visible_turns(b) for b in classified] == [("five",)], state
    assert not state["report"]


def test_directly_embedded_course_is_a_png_but_an_inline_logo_is_not(scan, diagram):
    doc = diagram.decode().replace("코리아오픈레이스 코스 안내도", "봄 마라톤 코스 안내도")
    logo = doc.replace("봄 마라톤 코스 안내도", "대회 로고")
    requests, classified, state = scan("<style>body{margin:0}svg{display:block}</style>" + doc + logo)
    assert len(requests) == 1
    assert [visible_turns(b) for b in classified] == [("half", "ten", "five")]
    assert state["downloads"]["course"][0][1:] == (classified[0], "image/png")


def test_identically_rendered_course_is_reviewed_once_even_under_another_url(scan):
    _, classified, state = scan("""
        <img alt="하프 코스" src="map.svg#half">
        <img alt="하프 코스" src="map.svg#half">
        <img alt="하프 코스" src="another-path.svg#half">
    """)
    assert len(classified) == len(state["downloads"]["course"]) == 1
    assert visible_turns(classified[0]) == ("half",)


def test_lazy_link_cannot_promote_a_different_visible_element_to_its_map(scan):
    _, classified, state = scan("""
        <img alt="5km 코스" data-src="route.svg#five" src="preview.svg#half">
        <img hidden alt="" src="route.svg#five">
    """)
    assert not classified and not state["downloads"]


@pytest.mark.parametrize("verdict", ["scenery", "venue_map", "giveaway", "unknown", "placeholder"])
def test_svg_never_overrides_image_verdict_or_becomes_a_gift(scan, verdict):
    _, classified, state = scan('<img src="route.svg" alt="공식 코스 지도">', verdict=verdict,
                                fields=("course_images", "giveaway_images"))
    assert len(classified) == 1 and classified[0].startswith(b"\x89PNG")
    assert not state["downloads"]
    expected = {"placeholder": "NOT_ANNOUNCED", "unknown": "PENDING_REVIEW"}.get(verdict, "IMAGE_REJECTED")
    assert state["report"] == {"course_images": expected}
