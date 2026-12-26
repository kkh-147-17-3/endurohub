from contextlib import nullcontext
import unittest
from unittest.mock import MagicMock, patch

from crawler import enrich
from crawler.models import DistanceFee, EnrichExtraction


class EventLinkTests(unittest.TestCase):
    def test_a_starting_price_is_never_a_confirmed_course_fee(self):
        for label in ["50,000 원~", "참가비 50,000원부터", "참가비 최저 5만원",
                      "참가비 5만원 ~ 8만원", "10K 50,000원～"]:
            with self.subTest(label=label):
                rows = enrich._guide_courses("종목 Full / 32K / Half | 10K " + label,
                                             [{"name": "10K", "fee": 50000}, {"name": "32K", "fee": 50000}])
                self.assertEqual([row.get("fee") for row in rows], [None, None])
        rows = enrich._guide_courses("참가비 50,000원~ 종목별 참가비 10K 60,000원 5K 50,000원",
                                     [{"name": "10K"}, {"name": "5K"}])
        self.assertEqual([row.get("fee") for row in rows], [60000, 50000])

    def test_large_webp_is_sent_for_review_as_a_bounded_rgb_preview(self):
        from io import BytesIO
        from PIL import Image
        from crawler import extraction_api
        original = BytesIO()
        Image.new("RGBA", (3200, 1600), (0, 0, 0, 0)).save(original, "WEBP")
        with patch.object(extraction_api, "_extract") as extract:
            extraction_api.classify_image(original.getvalue(), "코스")
        with Image.open(BytesIO(extract.call_args.args[2])) as preview:
            self.assertEqual(preview.size, (1600, 800))
            self.assertEqual(preview.mode, "RGB")
            self.assertEqual(preview.format, "JPEG")
            self.assertEqual(preview.getpixel((0, 0)), (255, 255, 255))

    def test_korean_organizer_referrer_is_a_valid_http_header(self):
        with patch.object(enrich, "read_public") as get:
            enrich._download_image("https://example.org/map.jpg", "https://경포마라톤.kr/대회")
        ref = get.call_args.kwargs["headers"]["Referer"]
        self.assertTrue(ref.isascii())
        self.assertIn(".kr/%EB%8C%80%ED%9A%8C", ref)

    def test_on_site_surcharge_is_not_another_course_entry_fee(self):
        guide = "참가부문 : 18km 10km - 참가인원 50명 - 참가비 : 29,800원 - 현장접수 시 참가비+5,000원"
        self.assertEqual(enrich._guide_courses(guide, []), [
            {"name": "18km", "fee": 29800}, {"name": "10km", "fee": 29800},
        ])
        self.assertEqual(enrich._guide_courses("참가부문 : 5km 10km - 참가비 : 3만원 / 4만원", []),
                         [{"name": "5km"}, {"name": "10km"}])

    def test_fee_table_on_registration_page_overrides_bad_model_pairing(self):
        root = "https://club.example/incheon2027"
        race = {"title": "인천 K 마라톤", "slug": "k", "location": "아시아드 주경기장",
                "officialUrl": root, "identity": "one", "sportLabel": "러닝", "raceDate": "2027-04-11",
                "distances": [{"name": "42.195km", "fee": 40000}], "missing": ["distances", "course_images"]}
        page = MagicMock()
        page.inner_text.side_effect = lambda _: {
            root: "인천 K 마라톤 2027.4.11 아시아드 주경기장 풀코스 10km 5km",
            root + "/apply": "종목 · 참가비풀코스 80,000원 / 10km 60,000원 / 5km 40,000원",
            root + "/course": "코스 안내 준비 중입니다",
        }[page.url]
        page.eval_on_selector_all.side_effect = lambda s, js: [
            {"text": "참가신청", "href": root + "/apply"}, {"text": "코스 안내", "href": root + "/course"},
        ] if "a[href]" in s else []
        wrong = EnrichExtraction(distances=[DistanceFee(name="풀코스", fee=40000)])
        with (patch.object(enrich, "_goto", side_effect=lambda p, u, s: setattr(p, "url", u)),
              patch.object(enrich, "extract_text", return_value=wrong),
              patch.object(enrich, "_classify_images") as classify):
            payload, _ = enrich.enrich_race(page, race, {})
        self.assertEqual(payload["distances"], [{"name": "풀코스", "fee": 80000},
                                                {"name": "10km", "fee": 60000}, {"name": "5km", "fee": 40000}])
        self.assertEqual(classify.call_count, 1)

    def test_audit_reports_only_nonmaps_and_never_posts_in_dry_run(self):
        race = {"title": "인천 K-마라톤", "slug": "k",
                "courseAudit": {"urls": ["https://example.org/road.jpg", "https://example.org/map.jpg"],
                                "token": "test"}}
        with (patch.object(enrich, "_download_image", return_value=("x.jpg", b"data", "image/jpeg")),
              patch.object(enrich, "classify_image", side_effect=["other", "course"] * 2),
              patch.object(enrich.requests, "post") as post):
            enrich._audit_courses(race, dry_run=True)
            post.assert_not_called()
            enrich._audit_courses(race, dry_run=False)
            self.assertEqual(post.call_args.kwargs["json"], {"token": "test", "exclude": [0]})

    def test_fee_match_never_uses_suffix_and_handles_won_separators(self):
        rows = [{"name": "42.195km"}, {"name": "10km"}, {"name": "5km"}, {"name": "15km"}]
        enrich._parse_vision_fees("5km 40,000원, 10K 60,000원, 풀코스 80,000원", rows)
        self.assertEqual([r.get("fee") for r in rows], [80000, 60000, 40000, None])
        race = {"title": "인천K", "slug": "k", "sportLabel": "달리기", "raceDate": "2027-04-11"}
        page = MagicMock()
        page.inner_text.return_value = "5km 40000원 " * 25
        result = EnrichExtraction(distances=[DistanceFee(name="5km", fee=40000)])
        state = {"payload": {}, "existing": [{"name": "42.195km"}, {"name": "5km"}]}
        with patch.object(enrich, "extract_text", return_value=result):
            enrich._harvest(page, race, {"fee"}, state, {})
        self.assertEqual(state["payload"]["distances"], [{"name": "42.195km"}, {"name": "5km", "fee": 40000}])

    def test_enrichment_never_sends_previous_event_fees_to_extraction(self):
        text = ("2027.01.30 (토) 겨울편 참가비 11K 80,000원 "
                "지난 대회 2025.08.24 (일) 트레일런 참가비 44K 100,000원")
        race = dict(title="겨울편", raceDate="2027-01-30", sportLabel="트레일런", identity="winter", slug="winter")
        state = {"payload": {}, "downloads": {}}
        with (patch.object(enrich, "_page_text", return_value=text),
              patch.object(enrich, "extract_text", return_value=None) as extract,
              patch.object(enrich, "_vision_fallback", return_value=None) as fallback):
            enrich._harvest(MagicMock(), race, {"distances"}, state, {})
        self.assertNotIn("44K", extract.call_args.args[1])
        self.assertIn("11K", extract.call_args.args[1])
        fallback.assert_not_called()

    def test_map_inside_another_races_poster_is_not_a_course(self):
        from crawler import extraction_api
        for title, expected in [("제2회 GO대관령 노르딕워킹 페스티벌", "other"),
                                ("대관령 시리즈 겨울편", "course"), (None, "course")]:
            result = extraction_api._RaceImage(kind="course", has_route=True, has_map=True, edition_year=None,
                                                is_bib=False, event_title=title)
            with (patch.object(extraction_api, "_review_preview", return_value=b"preview"),
                  patch.object(extraction_api, "_extract", return_value=result)):
                self.assertEqual(extraction_api.classify_image(b"map", "2027 대관령 시리즈 겨울편", "2027-01-30"), expected)

    def test_road_photo_is_not_a_map_even_if_its_filename_says_course(self):
        from crawler import extraction_api
        for observed, expected in [
            (dict(kind="course", has_map=False, has_route=False), "other"),
            (dict(kind="course", has_map=True, has_route=False), "other"),
            (dict(kind="course", has_map=True, has_route=True), "course"),
            (dict(kind="giveaway", has_map=False, has_route=False), "giveaway"),
        ]:
            with (patch.object(extraction_api, "_review_preview", return_value=b"test"),
                  patch.object(extraction_api, "_extract", side_effect=lambda prompt, schema, img: schema(**observed, edition_year=None, is_bib=False))):
                self.assertEqual(extraction_api.classify_image(b"test", "course.jpg"), expected)

    def test_spaced_labels_distinguish_registration_from_race_date(self):
        race = {"title": "2027 인천k-마라톤", "raceDate": "2027-04-11", "location": "인천아시아드주경기장(예정)"}
        page = MagicMock(url="https://club.or.kr/run")
        page.eval_on_selector_all.return_value = [{"text": "대회개요", "href": page.url + "/about"}]
        text = ("대 회 명 2027 인천 K-마라톤대회 2027 INCHEON K-MARATHON 접수기간 2026년 10월 22일 "
                "일 정 2027년 4월 11일(일) 08:00 장 소 출발지 - 인천아시아드주경기장 (예정) 종 목 풀코스")
        self.assertEqual(enrich._candidate_links(page, {"course_images"}, page.url, race), [page.url + "/about"])
        self.assertTrue(enrich._matches_event(text, race))
        self.assertFalse(enrich._matches_event(text.replace("4월 11일", "4월 12일"), race))

    def test_labeled_official_details_survive_incomplete_extraction_without_invented_fees(self):
        page = MagicMock(url="https://run.example/event")
        race = {"title": "오름 달리기", "sportLabel": "달리기", "slug": "oreum",
                "raceDate": "2027-10-01", "identity": "ok"}
        state = {"payload": {}, "downloads": {}}
        page.inner_text.return_value = ("참가부문 : 18km 10km - 참가인원 : 50명 - 참가비 : 29,800원 - "
                                        "기념품은 완주서예작품입니다 - 추첨 경품 자전거")
        wrong = EnrichExtraction(distances=[DistanceFee(name="18km", fee=50000)],
                                 giveaways=["기념품", "자전거"])
        with patch.object(enrich, "extract_text", return_value=wrong):
            enrich._harvest(page, race, {"distances", "giveaways"}, state, {})
        self.assertEqual(state["payload"], {
            "distances": [{"name": "18km", "fee": 29800}, {"name": "10km", "fee": 29800}],
            "giveaways": ["완주서예작품"],
        })

    def test_shared_gift_notice_requires_matching_product_and_no_mismatched_map(self):
        base = "https://team.example/"
        race = {"title": "별빛런", "location": "시청 앞", "raceDate": "2027-05-09", "slug": "star",
                "identity": "one", "officialUrl": base, "sportLabel": "러닝",
                "missing": ["giveaway_images", "course_images", "giveaways"]}
        pages = {
            base: ("다음 대회", [("별빛런", "info?id=1"), ("완주기념품", "gift"), ("사은품", "bag")]),
            base + "info?id=1": ("별빛런 2027.5.9 시청 앞 완주서예작품", [("코스", "map?id=2")]),
            base + "gift": ("완주기념품은 서예작품입니다", []),
            base + "bag": ("가방과 손수건입니다", []),
            base + "map?id=2": ("다른 코스", []),
        }
        page = MagicMock()
        page.inner_text.side_effect = lambda _: pages[page.url][0]
        page.eval_on_selector_all.side_effect = lambda s, js: [
            {"text": t, "href": base + p} for t, p in pages[page.url][1]] if "a[href]" in s else []
        scanned = []
        with (patch.object(enrich, "_goto", side_effect=lambda p, u, s: setattr(p, "url", u)),
              patch.object(enrich, "extract_text", return_value=EnrichExtraction(giveaways=["완주서예작품"])),
              patch.object(enrich, "_classify_images", side_effect=lambda p, *args: scanned.append(p.url))):
            enrich.enrich_race(page, race, {})
        self.assertEqual(scanned, [base + "info?id=1", base + "gift"])

    def test_vision_classifies_context_images_and_rejects_unrelated_photos(self):
        page = MagicMock(url="https://club.example/run/42")
        page.eval_on_selector_all.return_value = [
            {"meta": "", "src": "01.jpg", "context": "18km 코스", "w": 900, "h": 500},
            {"meta": "", "src": "02.jpg", "context": "완주기념품", "w": 700, "h": 600},
            {"meta": "course", "src": "03.jpg", "context": "주차장 위치", "w": 900, "h": 500},
            {"meta": "course", "src": "icon.jpg", "context": "", "w": 20, "h": 20},
        ]
        state = {"payload": {}, "downloads": {}}
        race = {"identity": "token", "title": "고성 산길", "raceDate": "2027-04-03"}
        remaining = {"course_images", "giveaway_images"}
        with (patch.object(enrich, "_download_image", side_effect=lambda url, ref: ("x.jpg", url.encode(), "image/jpeg")),
              patch.object(enrich, "classify_image", side_effect=["course", "giveaway", "other"]) as classify):
            enrich._harvest(page, race, remaining, state, {})
        self.assertFalse(remaining)
        self.assertEqual(classify.call_count, 3)
        self.assertIn("18km 코스", classify.call_args_list[0].args[1])
        self.assertEqual({k: [v[1].split(b"/")[-1] for v in vs] for k, vs in state["downloads"].items()},
                         {"course": [b"01.jpg"], "giveaway": [b"02.jpg"]})

    def test_do_not_mix_schedule_rows_or_wrong_details(self):
        race = {"title": "한빛 마라톤", "raceDate": "2027-04-03", "location": "한빛공원"}
        self.assertTrue(enrich._matches_event("제5회 한빛 마라톤 2027.4.3 한빛 공원", race))
        for text in ("한빛 마라톤 2026.4.3 서울 / 봄 축제 2027.4.3 한빛공원",
                     "한빛 마라톤 대회일 2027.4.5 신청일 2027.4.3 한빛공원",
                     "한빛 마라톤 대회일 2027.4.3 대회장소 부산역 참가비 10000원 작년 한빛공원",
                     "대회명 다른 대회 대회일 2027.4.3 한빛공원 더보기 한빛 마라톤"):
            with self.subTest(text=text):
                self.assertFalse(enrich._matches_event(text, race))

    def test_match_only_the_official_edition_and_follow_its_course_link(self):
        root = "https://club.example/"
        race = {"title": "경주 통포트레일", "raceDate": "2026-12-27", "slug": "trail",
                "location": "경주남산 통일전주차장", "officialUrl": root, "identity": "token",
                "sportLabel": "트레일", "missing": ["distances", "giveaways", "course_images"]}
        pages = {
            root: ("오늘의 추천 대회 5km " * 25, [("경주 통포트레일", "detail"), ("대회코스", "other")]),
            root + "detail": ("대 회 명 : 경주남산-통포트레일런 대회일시 : 2026년 12월27일(일) 09시 "
                              "대회장소 : 경주남산 통일전주차장 참가부문 : 18km 10km 참가비 29,800원 "
                              "기념품은 완주서예작품입니다", [("대회코스", "map")]),
            root + "map": ("코스", []),
        }
        page = MagicMock()
        page.inner_text.side_effect = lambda _: pages[page.url][0]
        page.eval_on_selector_all.side_effect = lambda s, js: [
            {"text": t, "href": root + p} for t, p in pages[page.url][1]] if "a[href]" in s else []
        result = EnrichExtraction(distances=[DistanceFee(name=n, fee=29800) for n in ["18km", "10km"]],
                                  giveaways=["완주서예작품"])
        with (patch.object(enrich, "_goto", side_effect=lambda p, u, s: setattr(p, "url", u)) as goto,
              patch.object(enrich, "extract_text", return_value=result) as extract,
              patch.object(enrich, "_vision_fallback", return_value=None)):
            payload, _ = enrich.enrich_race(page, race, {})
        self.assertEqual([call.args[1] for call in goto.call_args_list], list(pages))
        self.assertEqual(payload["detailUrl"], root + "detail")
        self.assertEqual(payload["giveaways"], ["완주서예작품"])
        self.assertEqual(payload["distances"][1], {"name": "10km", "fee": 29800})
        self.assertEqual(extract.call_count, 1)
        self.assertIn("완주자", extract.call_args.args[0])

    def test_slow_site_retry_extends_only_the_time_limit_for_that_run(self):
        page = MagicMock(spec=enrich.Page)
        race = {"slug": "slow", "officialUrl": "https://club.example/", "missing": []}
        for seconds in (360, 120):
            with self.subTest(seconds=seconds), patch.object(enrich.time, "monotonic", return_value=10), (
                    patch.object(enrich, "NAVIGATION_SECONDS", seconds)
                    if seconds != 120 else nullcontext()), patch.object(enrich, "_harvest"):
                enrich.enrich_race(page, race, {})
                self.assertEqual(page._race_budget, {"until": 10 + seconds, "visits": 1, "actions": 0})
                with patch.object(enrich.time, "monotonic", return_value=10 + seconds):
                    with self.assertRaises(TimeoutError):
                        enrich._goto(page, race["officialUrl"], race["slug"])

    def test_last_ranked_subpage_is_reachable_after_the_landing_page(self):
        root = "https://club.example/"
        race = {"title": "강변마라톤", "raceDate": "2027-03-13", "location": "강변광장",
                "slug": "river", "officialUrl": root, "identity": "token", "missing": ["giveaways"]}
        page = MagicMock(spec=enrich.Page)
        page.goto.side_effect = lambda url, **kwargs: setattr(page, "url", url)
        links = [root + str(i) for i in range(1, 16)]
        page.inner_text.side_effect = lambda *_: (
            "대회명 강변마라톤 일시 2027년 3월 13일 장소 강변광장" if page.url == links[-1] else "목록")
        with (patch.object(enrich, "_candidate_links", return_value=links),
              patch.object(enrich, "_matched_guide", return_value=False),
              patch.object(enrich, "_harvest")):
            payload, _ = enrich.enrich_race(page, race, {})
        self.assertEqual(payload["detailUrl"], links[-1])
        self.assertEqual(page.goto.call_count, 16)
        with self.assertRaises(TimeoutError):
            enrich._goto(page, root + "16", "river")
        self.assertEqual(page.goto.call_count, 16)

    def test_event_link_before_generic_menus_and_no_other_hosts(self):
        page = MagicMock(url="https://club.co.kr/")
        page.eval_on_selector_all.return_value = [
            {"text": "대회안내 참가신청", "href": page.url + "menu"},
            {"text": "경주 통포트레일", "href": "https://other.co.kr/wrong"},
            {"text": "2025 경주 통포트레일", "href": page.url + "old"},
            {"text": "경주 통포트레일", "href": page.url + "run?id=336"},
        ]
        race = {"title": "2026 경주 통포트레일", "raceDate": "2026-12-27"}
        links = enrich._candidate_links(page, {"fee"}, page.url, race)
        self.assertEqual(links, [page.url + "run?id=336", page.url + "menu"])


class EnrichDryRunTests(unittest.TestCase):
    @patch.dict("os.environ", OPENAI_API_KEY="old", clear=True)
    @patch.object(enrich.config, "ADMIN_SECRET", "test-secret")
    @patch.object(enrich, "fetch_targets", return_value=[])
    @patch.object(enrich, "sync_playwright")
    def test_missing_shared_key_stops_before_fetching_targets(self, browser, fetch):
        with self.assertRaisesRegex(RuntimeError, "LLM_API_KEY"):
            enrich.run()
        fetch.assert_not_called()
        browser.assert_not_called()

    @patch.dict("os.environ", LLM_API_KEY="shared", LLM_PROVIDER="openai")
    def test_dry_run_uses_both_extractors_without_saving_fields_or_images(self) -> None:
        race = {
            "slug": "example-race",
            "title": "테스트 마라톤",
            "sportLabel": "런닝",
            "raceDate": "2027-01-03",
            "officialUrl": "https://race.example/",
            "missing": ["distances", "giveaways", "course_images"],
        }
        playwright = MagicMock()
        browser = playwright.chromium.launch.return_value
        context = browser.new_context.return_value
        page = context.new_page.return_value
        poster = MagicMock()
        poster.evaluate.return_value = ["guide.png", "대회요강", 1000, 1400]
        poster.screenshot.return_value = b"test-poster"
        text = "종목 10km " + "대회 안내 " * 40
        extraction = EnrichExtraction(distances=[DistanceFee(name="10km", fee=20000)])

        with (
            patch.object(enrich.config, "ADMIN_SECRET", "test-secret"),
            patch.object(enrich, "fetch_targets", return_value=[race]) as fetch_targets,
            patch.object(enrich, "sync_playwright", return_value=nullcontext(playwright)),
            patch.object(enrich, "_goto"),
            patch.object(enrich, "_page_text", return_value=text),
            patch.object(enrich, "_pick_image_el", return_value=poster) as pick_image,
            patch.object(enrich, "extract_text", return_value=extraction) as extract_text,
            patch.object(enrich, "extract_poster", return_value="완주메달") as extract_poster,
            patch.object(enrich, "_course_image_urls", return_value=["https://race.example/course.png"]),
            patch.object(enrich, "_download_image", return_value=("course.png", b"test-map", "image/png")),
            patch.object(enrich, "classify_image", return_value="course") as classify,
            patch.object(enrich, "_patch") as save_fields,
            patch.object(enrich, "_upload_course_images") as save_images,
            self.assertLogs(enrich.logger.name, level="INFO") as logs,
        ):
            summary = enrich.run(limit=1, dry_run=True)

        fetch_targets.assert_called_once_with(1)
        extract_text.assert_called_once()
        classify.assert_called_once_with(b"test-map", race["title"], race["raceDate"])
        self.assertIn("종목 10km", extract_text.call_args.args[1])
        extract_poster.assert_called_once()
        self.assertEqual(extract_poster.call_args.args[0], b"test-poster")
        pick_image.assert_called_once_with(page, "img")
        save_fields.assert_not_called()
        save_images.assert_not_called()
        poster.screenshot.assert_called_once()
        context.close.assert_called_once()
        browser.close.assert_called_once()
        self.assertEqual(summary, {"total": 1, "filled": 1, "unfilled": 0, "errors": 0})
        report = "\n".join(logs.output)
        for value in ("10km", "20000", "완주메달", "course_images(1)"):
            self.assertIn(value, report)
