"""Reproduce browser-specific HTTP responses using only captured, public organizer assets."""
import hashlib
import json
from contextlib import contextmanager
from io import BytesIO
from unittest.mock import patch

import requests
from PIL import Image

from crawler import enrich
from crawler.tests.identity_replay import FIXTURES, Replay

CAPTURE = json.loads((FIXTURES / "browser.json").read_text(encoding="utf8"))
CASES = CAPTURE["races"]
# The 10 km and 5 km views also zoom and translate the map using :target.
MARKERS = {"half": (545, 120), "ten": (300, 329), "five": (222, 427)}
ZOOMED = {"ten": (352, 297), "five": (333, 381)}


def visible_turns(raw):
    with Image.open(BytesIO(raw)) as image:
        if image.format != "PNG" or image.size != (750, 533):
            return ()
        rgb = image.convert("RGB")
        turns = []
        for name, (x, y) in [*MARKERS.items(), *ZOOMED.items()]:
            region = rgb.crop((x-16, y-16, x+16, y+16))
            if any(color == (229, 83, 29) and count > 100 for count, color in region.getcolors(1024)):
                turns.append(name)
        return tuple(turns)


class BrowserReplay(Replay):
    def __init__(self, browser, files, live=False):
        super().__init__(browser, files, live=live, sources=CAPTURE, races=CASES)
        self.ordinary = self.documents.copy()
        self.documents = {**self.ordinary, **CAPTURE["denied"]}
        self.retries = 0
        self.image_requests = []

    @contextmanager
    def ordinary_page(self, original):
        self.retries += 1
        self.documents = self.ordinary
        with self.browser.new_context(offline=True, service_workers="block") as ctx:
            page = ctx.new_page()
            self.prepare(page)
            with patch.object(page, "wait_for_timeout"):
                yield page

    def crawl(self, *args, **kwargs):
        with patch.object(enrich, "_ordinary_page", self.ordinary_page):
            return super().crawl(*args, **kwargs)

    def response(self, url, kind):
        if kind == "Document" and self.pages and self.pages[-1] in CAPTURE["denied"]:
            # Permit only the exact HTTPS equivalent of the registered URL after a denial.
            self.declared.add(self.pages[0].replace("http://", "https://", 1))
        if kind == "Image":
            self.image_requests.append(url)
            if url not in self.images:
                self.missing.append(url)
        return super().response(url, kind)

    def image_review(self, raw):
        # Chromium font rendering varies by OS. Check the map itself before replaying a verdict.
        if visible_turns(raw):
            return dict(kind="course_diagram", has_map=True, has_route=True, edition_year=None, is_bib=False)
        return CAPTURE["reviews"].get(hashlib.sha256(raw).hexdigest()) or super().image_review(raw)


def verify_capture(session, number, data, files):
    root = requests.Request("GET", CASES[str(number)]["officialUrl"]).prepare().url
    assert session.pages[0] == root
    assert not session.missing and not session.undiscovered and not session.errors
    print(number, len(session.pages), len(set(session.image_requests)), session.calls)
    {"624": _verify_624, "716": _verify_716, "804": _verify_804}[str(number)](session, data, files)


def _verify_804(session, data, files):
    assert [CAPTURE["pages"][u]["status"] for u in session.pages[:3]] == [307, 302, 200]
    assert session.retries == 0
    assert data["detailUrl"] in session.pages
    courses = [u for u in session.pages if u.endswith("info.php?page=courses")]
    assert courses and courses[0] in session.links
    assert any("map=1" in u for u in session.image_requests)
    maps = files.get("course", [])
    assert len(maps) == 4, session.race["_media"]
    assert all(name.endswith(".png") and mime == "image/png" for name, _, mime in maps)
    assert {visible_turns(raw) for _, raw, _ in maps} == {("half",), ("ten",), ("five",), tuple(MARKERS)}
    assert not files.get("giveaway") and session.race["_report"]["giveaway_images"] == "NOT_ANNOUNCED"
    assert not any(item["result"] == "IMAGE_DOWNLOAD_FAILED" for item in session.race["_media"])


def _verify_624(session, data, files):
    assert "대회 개최 취소 안내" in data.get("cancellation", ""), session.race["_trace"]
    assert set(data) == {"identity", "detailUrl", "noticeUrl", "cancellation"}
    assert not files and not session.calls and not session.assets
    secure = session.pages[0].replace("http://", "https://")
    assert session.pages[1:] == [secure, secure] and session.retries == 1
    assert data["detailUrl"] == data["noticeUrl"] == secure
    assert [(step["status"], step["reason"]) for step in session.race["_trace"]] == [
        (403, "PAGE_LOAD_FAILED"), (403, "PAGE_LOAD_FAILED"), (200, "CANCELLATION_REVIEW")]
    assert set(session.race["_report"].values()) == {"CANCELLATION_REVIEW"}


def _verify_716(session, data, files):
    assert data["detailUrl"] in session.pages and session.retries == 1
    assert [step["status"] for step in session.race["_trace"][:3]] == [403, 403, 200]
    assert "distances" not in data and session.race["lockedFields"] == ["distances"]
    assert any(step["reason"] == "MATCHED" for step in session.race["_trace"])
    assert any(u.endswith("/info/course.asp") and u in session.links for u in session.pages)
    assert any(u.endswith("/back_dot.png") for u in session.image_requests)
    assert not any(u.endswith(("/back_dot.png", "/home_bottom_bg_01.png")) for u in session.assets)
    assert not session.race["_report"].get("course_images")
    expected = {v["sha256"] for u, v in session.images.items() if "/course_" in u}
    assert len(expected) == 3
    assert {hashlib.sha256(b).hexdigest() for _, b, _ in files.get("course", [])} == expected
    shirt, medal = ("20261215_155057_0111171.jpg", "20261215_154827_0073116.jpg")
    kit = {v["sha256"] for u, v in session.images.items() if u.endswith((shirt, medal))}
    assert len(kit) == len(files.get("giveaway", [])) == 2
    assert {hashlib.sha256(b).hexdigest() for _, b, _ in files["giveaway"]} == kit
    assert all(any(u.endswith(name) for u in session.assets) for name in (shirt, medal))
    excluded = ("155638_0699642.jpg", "115901_0563472.jpg", "115952_0878322.jpg")
    assert not any(u.endswith(excluded) or "/board/upload" in u for u in session.assets), session.assets
