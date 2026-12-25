"""Replay the officialUrl from a public race API snapshot in offline Chromium."""
import base64
import hashlib
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote, urldefrag, urlsplit

import pytest
from playwright.sync_api import Error, sync_playwright

from crawler import enrich, extraction_api
from crawler.models import DistanceFee, EnrichExtraction


FIXTURES = Path(__file__).parent / "fixtures" / "official_pages"
SOURCES = json.loads((FIXTURES / "sources.json").read_text(encoding="utf-8"))
RACES = json.loads((FIXTURES / "races.json").read_text(encoding="utf-8"))["races"]
URL = SOURCES["urls"]
PAGES = {url: (FIXTURES / f"{name}.html").read_bytes() for name, url in URL.items()}
ASSETS = json.loads((FIXTURES / "images.json").read_text(encoding="utf-8"))["images"]


def load_assets():
    images = {}
    for url, entry in ASSETS.items():
        if "path" in entry:
            body = (FIXTURES / entry["path"]).read_bytes()
            if hashlib.sha256(body).hexdigest() != entry["sha256"]:
                raise ValueError(f"Image snapshot changed: {entry['path']}")
            images[url] = body
    return images


class OfficialPageTests(unittest.TestCase):
    live_ai = False

    @pytest.fixture(autouse=True)
    def select_ai(self, pytestconfig):
        self.live_ai = pytestconfig.getoption("--live-ai")

    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        try:
            cls.browser = pw.chromium.launch()
        except Error as exc:
            if "Executable doesn't exist" not in str(exc):
                raise
            cls.browser = pw.chromium.launch(channel="chrome")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context(offline=True, service_workers="block")
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.visited = []
        self.images = {}
        self.unknown = []
        # Playwright route handlers see only the first hop. CDP catches 302/308 targets too.
        self.cdp = context.new_cdp_session(self.page)
        self.cdp.on("Fetch.requestPaused", self.replay)
        self.cdp.send("Fetch.enable", {})
        self.enterContext(patch.object(self.page, "wait_for_timeout"))
        self.http = self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError))
        self.completed = []
        if self.live_ai:
            self.model = self.enterContext(patch.object(enrich, "extract_text", wraps=enrich.extract_text))
            extract = extraction_api._extract

            def record(prompt, schema, image=None):
                try:
                    result = extract(prompt, schema, image)
                except Exception as exc:
                    # The production crawler logs and continues. A live test cannot silently fall back.
                    message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
                    pytest.fail(f"{schema.__name__} 판독 실패: {message}", pytrace=False)
                self.completed.append(schema)
                return result

            self.enterContext(patch.object(extraction_api, "_extract", new=record))
        else:
            self.model = self.enterContext(patch.object(enrich, "extract_text", return_value=EnrichExtraction()))
            self.enterContext(patch.object(enrich, "extract_poster", return_value=None))
            self.vision = self.enterContext(patch.object(
                extraction_api, "_extract", return_value=extraction_api._RaceImage(
                    kind="other", has_map=False, has_route=False, edition_year=None, is_bib=False,
                ),
            ))
        self.enterContext(patch.object(enrich, "read_public", side_effect=self.local_image))
        self.download = self.enterContext(patch.object(enrich, "_download_image", wraps=enrich._download_image))

    def local_image(self, url, **kwargs):
        if url not in self.images:
            self.unknown.append(url)
            raise AssertionError("Image did not come from a local page")
        return SimpleNamespace(content=self.images[url], headers={"Content-Type": ASSETS[url]["mime"]},
                               raise_for_status=lambda: None)

    def replay(self, event):
        url = event["request"]["url"]
        kind = event["resourceType"]
        if kind == "Document":
            self.visited.append(url)
        status, headers, body = 200, {}, b""
        if kind == "Document" and url in SOURCES["redirects"]:
            redirect = SOURCES["redirects"][url]
            status = redirect["status"]
            headers["Location"] = redirect["location"]
        elif kind == "Document" and url in PAGES:
            headers["Content-Type"] = "text/html; charset=utf-8"
            headers["Content-Security-Policy"] = "script-src 'self'; object-src 'none'; form-action 'none'"
            body = PAGES[url]
        elif kind == "Script" and url == SOURCES["menuUrl"]:
            headers["Content-Type"] = "application/javascript"
            body = (FIXTURES / "pohang-menu.js").read_bytes()
        elif kind == "Image" and url in self.assets:
            headers["Content-Type"] = ASSETS[url]["mime"]
            self.images[url] = body = self.assets[url]
        elif kind == "Image" and url in ASSETS:
            status = ASSETS[url]["status"]
        elif urlsplit(url).path == "/favicon.ico":
            status = 204
        else:
            self.unknown.append(url)
            status = 404
        self.cdp.send("Fetch.fulfillRequest", {
            "requestId": event["requestId"], "responseCode": status,
            "responseHeaders": [{"name": k, "value": v} for k, v in headers.items()],
            "body": base64.b64encode(body).decode("ascii"),
        })

    def tearDown(self):
        self.assertEqual(self.unknown, [], "Missing local snapshot")
        self.http.assert_not_called()

    def crawl(self, race_id, *missing, **overrides):
        db = RACES[str(race_id)]
        race = dict(db, identity="local", missing=list(missing), **overrides)
        self.assertEqual(race["officialUrl"], db["officialUrl"])
        self.visited.clear()
        self.images.clear()
        self.completed.clear()
        # Observe real link discovery without supplying any candidate URLs to the crawler.
        discover = enrich._candidate_links
        discovered = set()

        def track(*args, **kwargs):
            links = discover(*args, **kwargs)
            discovered.update(urldefrag(link).url for link in links)
            return links

        with patch.object(enrich, "_candidate_links", side_effect=track):
            result = enrich.enrich_race(self.page, race, {})
        root = db["officialUrl"]
        first = root if urlsplit(root).path else root + "/"
        self.assertEqual(self.visited[0], first)
        for previous, current in zip(self.visited, self.visited[1:]):
            redirect = SOURCES["redirects"].get(previous)
            if redirect:
                self.assertEqual(current, redirect["location"])
            else:
                self.assertIn(current, discovered)
        documents = [u for u in self.visited if u in PAGES]
        self.assertGreaterEqual(len(set(documents)), 2, self.visited)
        if self.live_ai and result[0].get("detailUrl"):
            if "distances" in missing or "giveaways" in missing:
                self.assertIn(EnrichExtraction, self.completed, "실제 본문 응답 없음")
            if "course_images" in missing or "giveaway_images" in missing:
                self.assertIn(extraction_api._RaceImage, self.completed, "실제 이미지 판독 응답 없음")
        return result

    def test_01_find_gyeongju_in_shared_schedule(self):
        payload, _ = self.crawl(597, "distances")
        if self.live_ai:
            self.assertEqual(self.completed, [EnrichExtraction])
        self.assertEqual(self.visited, [URL["trail-index"], URL["gyeongju"]])
        self.assertEqual(payload["detailUrl"], URL["gyeongju"])

    def test_02_recover_missing_distance_and_correct_common_price(self):
        if not self.live_ai:
            self.model.return_value = EnrichExtraction(distances=[DistanceFee(name="18km", fee=50000)])
        payload, _ = self.crawl(597, "distances", distances=[{"name": "18km"}])
        self.assertEqual(payload["detailUrl"], URL["gyeongju"])
        self.assertEqual(payload["distances"], [
            {"name": "18km", "fee": 29800}, {"name": "10km", "fee": 29800},
        ])

    def test_03_extract_specific_finisher_gift(self):
        if not self.live_ai:
            self.model.return_value = EnrichExtraction(giveaways=["기념품", "완주기념품"])
        payload, images = self.crawl(597, "giveaways", "giveaway_images", giveaways=["완주기념품"])
        self.assertEqual(payload["giveaways"], ["완주서예작품"])
        self.assertEqual(self.visited, [URL["trail-index"], URL["gyeongju"], URL["trail-gift"]])
        if self.live_ai:
            # A shared notice can lack the product name required for automatic attachment.
            # Check its photo separately without bypassing the crawler's association rule.
            photo, = [data for url, data in self.images.items() if "/data/9005/" in url]
            if not any(data == photo for _, data, _ in images.get("giveaway", [])):
                self.assertEqual(enrich.classify_image(photo, "완주기념품 공지"), "giveaway")

    def test_04_follow_map_link_for_the_same_event(self):
        def observe(prompt, schema, image):
            is_map = "경주통포 18k.jpg" in unquote(prompt)
            return schema(kind="course" if is_map else "other", has_map=is_map, has_route=is_map, edition_year=None, is_bib=False)

        if not self.live_ai:
            self.vision.side_effect = observe
        _, images = self.crawl(597, "course_images")
        self.assertEqual(self.visited, [URL["trail-index"], URL["gyeongju"], URL["gyeongju-course"]])
        url, = [u for u, ref in (c.args for c in self.download.call_args_list)
                if ref == URL["gyeongju-course"] and unquote(u).endswith("경주통포 18k.jpg")]
        self.assertEqual(hashlib.sha256(self.images[url]).hexdigest(), ASSETS[url]["sha256"])
        self.assertEqual(list(images), ["course"])
        (filename, data, mime), = images["course"]
        self.assertEqual((filename, mime), ("course.jpg", "image/jpeg"))
        self.assertEqual(data, self.images[url])

    def test_05_reject_a_guide_for_another_year(self):
        # Same organizer root. Busan is an entry in its schedule, not a separate DB record.
        self.assertEqual(self.crawl(597, "giveaways", raceDate="2025-12-27"), ({}, {}))
        self.assertEqual(self.visited[1], URL["gyeongju"])
        busan = dict(title="부산 영도태종대트레일", raceDate="2027-03-21", location="부산영도 남항대교밑 수변야외공연장")
        self.assertEqual(self.crawl(597, "giveaways", **busan), ({}, {}))
        self.assertEqual(self.visited[1], URL["busan"])
        self.model.assert_not_called()

    def test_06_same_day_does_not_identify_an_event(self):
        self.assertEqual(RACES["805"]["raceDate"], RACES["764"]["raceDate"])
        for race_id, name in [(764, "incheon"), (805, "buan")]:
            with self.subTest(race_id=race_id):
                payload, images = self.crawl(race_id, "course_images")
                self.assertEqual(payload["detailUrl"], URL[name])
                self.assertIn(URL[name + "-course"], self.visited)
                if self.live_ai and name == "buan":
                    route, = [data for url, data in self.images.items() if "buan-2027-course-map.jpg" in url]
                    self.assertTrue(any(data == route for _, data, _ in images.get("course", [])))
        for field in ("location", "title"):
            with self.subTest(mismatch=field):
                result = self.crawl(805, "course_images", **{field: RACES["764"][field]})
                self.assertEqual(result, ({}, {}))

    def test_07_use_incheon_application_fees_not_qualifying_distance(self):
        if not self.live_ai:
            self.model.return_value = EnrichExtraction(distances=[DistanceFee(name="풀코스", fee=40000)])
        payload, _ = self.crawl(764, "distances", distances=[{"name": "42.195km", "fee": 40000}])
        self.assertEqual(self.visited[1:], [URL["incheon-home"], URL["incheon"], URL["incheon-apply"]])
        self.assertIn("하프 코스는 없습니다", enrich._page_text(self.page))
        self.assertEqual(payload["distances"], [
            {"name": "풀코스", "fee": 80000}, {"name": "10km", "fee": 60000}, {"name": "5km", "fee": 40000},
        ])

    def test_08_course_teaser_and_preparing_page_are_not_maps(self):
        if not self.live_ai:
            self.vision.return_value = extraction_api._RaceImage(kind="course", has_map=False, has_route=False, edition_year=None, is_bib=False)
        _, images = self.crawl(764, "course_images")
        self.assertEqual(self.visited[1:], [URL["incheon-home"], URL["incheon"], URL["incheon-course"]])
        self.assertIn("코스 안내 준비 중", enrich._page_text(self.page))
        self.assertEqual(images, {})
        # Recheck the actual photo linked from the root as an existing map, without writing.
        photo, = [u for u in self.images if "start-arch.jpg" in u]
        audit = dict(RACES["764"], courseAudit={"urls": [photo], "token": "local"})
        with patch.object(enrich.requests, "post") as post:
            enrich._audit_courses(audit, dry_run=False)
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs["json"], {"token": "local", "exclude": [0]})

    def test_09_do_not_harvest_awards_as_gifts(self):
        if not self.live_ai:
            self.model.return_value = EnrichExtraction(giveaways=["트로피", "상금"])
        payload, images = self.crawl(764, "giveaways", "giveaway_images")
        self.assertEqual(self.visited[1:], [URL["incheon-home"], URL["incheon"], URL["incheon-gift"]])
        self.assertNotIn(URL["incheon-awards"], self.visited)
        self.assertIn("시상내용", self.model.call_args.args[1])
        self.assertNotIn("giveaways", payload)
        self.assertEqual(images, {})

    def test_10_pohang_unannounced_classes_and_scripted_course_link(self):
        if not self.live_ai:
            self.model.return_value = EnrichExtraction(distances=[DistanceFee(name="10km", fee=40000)])
        payload, downloads = self.crawl(748, "distances", "course_images")
        self.assertEqual(self.visited[1:], [URL["pohang"], URL["pohang-course"]])
        self.model.assert_called_once()
        prompt = self.model.call_args.args[1]
        self.assertIn("참가종목 추후 안내 예정", prompt)
        self.assertIn("2026 포항철강마라톤대회 환불 및 종목변경 안내", prompt)
        self.assertEqual(payload, {"identity": "local", "detailUrl": URL["pohang"]})
        self.assertEqual(downloads, {})
