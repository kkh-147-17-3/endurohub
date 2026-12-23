"""Exercise Instagram collection through official assessment and the read-only comparison."""

from datetime import date, datetime, timezone
import json
import unittest
from unittest.mock import MagicMock, patch

from crawler import instagram_preview, official_preview
from crawler.instagram_extract import InstagramExtraction
from crawler.instagram_preview import Account
from crawler.official_extract import Assessment, OfficialRace
from crawler.official_source import OfficialPage


NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)
HUG = "https://www.hugrun.kr/"
TRAIL = "https://rocknrun.kr/JTR"
TITLE = "2027 허그런"
DETAIL = "대회일시 2027.05.01 일반부 누구나 참가 가능 서울 한강공원"
HTML = f"<h1>{TITLE}</h1><p>{DETAIL}</p><p>접수기간 2027.01.01 ~ 2027.03.31</p>"
ROW = {"id": 5, "slug": "hug", "title": TITLE, "raceDate": "2027-05-01", "sport": "running",
       "officialUrl": HUG, "location": "한강공원", "status": "registration_open"}


def _post(name):
    return f"https://www.instagram.com/p/{name}/"


def _decision(title=TITLE, sport="marathon"):
    race = OfficialRace(title=title, discipline=sport, event_date="2027-05-01",
                        location="한강공원", region="서울", event_evidence="대회일시 2027.05.01",
                        amateur_evidence="일반부 누구나 참가 가능")
    return Assessment(decision="amateur", reason="일반부", event=race)


class LinkPipelineTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", OPENAI_API_KEY="fixture", INSTAGRAM_ACCESS_TOKEN="fixture",
                                     INSTAGRAM_IG_USER_ID="111", clear=True))
        self.accounts = []
        self.feeds = []
        self.pages = {HUG: HTML}
        for module in (official_preview, instagram_preview):
            self.enterContext(patch.object(module, "datetime")).now.return_value = NOW
            self.enterContext(patch.object(module, "_load_accounts", return_value=self.accounts))
            self.enterContext(patch.object(module, "extract_leads", side_effect=AssertionError("URL only")))
        self.graph = self.enterContext(patch("crawler.instagram_client.InstagramClient._graph_get"))
        self.http = self.enterContext(patch("requests.Session.request", side_effect=self._serve))
        self.extract = self.enterContext(patch("crawler.official_extract._extract", return_value=_decision()))
        self.rows = self.enterContext(patch.object(official_preview, "read_race_rows", return_value=[]))
        self.enterContext(patch.object(instagram_preview, "read_race_rows", side_effect=AssertionError("no DB")))

    def _serve(self, method, url, **kwargs):
        self.assertEqual(method.upper(), "GET")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertNotIn("Authorization", kwargs.get("headers", {}))
        content = self.pages[url]  # An unexpected request must fail even if a subsequent check succeeds.
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 200
        response.is_redirect = isinstance(content, dict)
        if response.is_redirect:
            response.headers = content
        elif isinstance(content, bytes):
            response.headers = {"Content-Type": "image/jpeg"}
            response.iter_content.return_value = [content]
        else:
            response.headers = {"Content-Type": "text/html; charset=utf-8"}
            response.iter_content.return_value = [content.encode()]
        return response

    def _feed(self, name, caption, *, sport="marathon", website=None):
        self.accounts.append(Account(name, "", (sport,), None, account_type="creator"))
        post = {"id": name, "caption": caption, "permalink": _post(name), "timestamp": NOW.isoformat()}
        self.feeds.append({"business_discovery": {"website": website, "media": {"data": [post]}}})

    def _preview(self):
        self.graph.side_effect = self.feeds
        result = official_preview.run(sports={a.disciplines[0] for a in self.accounts}, years={2027},
                                      event_from=date(2027, 1, 1), instagram_posts=2)
        self.assertFalse(result["db_write"])
        self.assertEqual(result["issues"], [])
        return result

    def test_two_bare_links_share_one_official_read_and_one_change_proposal(self):
        self._feed("one", HUG + "?utm_source=instagram")
        self._feed("two", "공식 홈페이지 www.hugrun.kr")
        self.pages[HUG] = HTML + '<a href="/guide">참가안내</a>'
        self.pages[HUG + "guide"] = f"<h1>{TITLE}</h1><span>접수 마감</span>"
        self.rows.return_value = [ROW]
        result = self._preview()
        self.assertEqual(result["instagram_links"]["posts"], 2)
        self.assertEqual(result["instagram_links"]["visited"], 1)
        self.assertEqual([call.args[1] for call in self.http.call_args_list], [HUG, HUG + "guide"])
        self.extract.assert_called_once()
        self.rows.assert_called_once()
        self.assertEqual(self.rows.call_args.args[0][0].source_url, HUG)
        self.assertTrue(self.rows.call_args.kwargs["full_years"])
        entry, = result["changes"]
        self.assertEqual(entry["sources"], [HUG, HUG + "guide", _post("one"), _post("two")])
        self.assertEqual(entry["reporters"], ["one", "two"])
        self.assertEqual(entry["changes"]["registrationStart"]["new"], "2027-01-01")
        self.assertEqual(entry["changes"]["registrationEnd"]["new"], "2027-03-31")
        self.assertEqual(entry["changes"]["status"]["new"], "registration_closed")
        self.assertFalse(result["review"])

    @patch("crawler.official_trail.discover")
    def test_reuses_existing_verified_page_and_pending_organizer_review(self, discover):
        title = "2027 장수 트레일레이스"
        discover.return_value = [
            OfficialPage("trail_running", "장수트레일레이스", TRAIL, title, DETAIL, event_date="2027-05-01"),
            OfficialPage("trail_running", "협회", "https://ktra.kr/46", "미정 대회", "추후 발표"),
        ]
        self.extract.return_value = _decision(title, "trail_running")
        self._feed("one", TRAIL, sport="trail_running")
        self._feed("two", "https://ktra.kr/46", sport="trail_running")
        result = self._preview()
        self.http.assert_not_called()
        self.extract.assert_called_once()
        self.assertEqual(result["instagram_links"]["reused"], 2)
        entry, = result["new"]
        self.assertEqual(entry["sources"], [TRAIL, _post("one")])
        held, = result["review"]
        self.assertEqual(held["sources"], ["https://ktra.kr/46", _post("two")])
        self.assertEqual(held["reporters"], ["two"])

    @patch("crawler.official_trail.discover", return_value=[])
    def test_trail_homepage_resolves_one_detail_and_reuses_it(self, discover):
        home = "https://daegwallyeongrun.com/"
        detail = home + "ko/races/go-winter"
        title = "2027 대관령 트레일런"
        self.pages[home] = ('<main><a href="/ko/races/go-winter">대회 페이지에서 자세히 보기</a>'
                            '<a href="/ko/races/go-summer">여름편</a></main>')
        self.pages[detail] = (
            f"<main><section><h2>대회 요강</h2><dt>대회명</dt><dd>{title}</dd>"
            "<dt>일정</dt><dd>2027.05.01</dd><dt>접수 기간</dt><dd>2027.01.01 ~ 2027.03.31</dd>"
            f"<p>{DETAIL}</p></section></main>"
        )
        self.extract.return_value = _decision(title, "trail_running")
        self._feed("home", home, sport="trail_running")
        self._feed("detail", detail, sport="trail_running")
        result = self._preview()
        self.assertEqual([call.args[1] for call in self.http.call_args_list], [home, detail])
        self.extract.assert_called_once()
        entry, = result["new"]
        self.assertEqual(entry["source_url"], detail)
        self.assertIn(home, entry["sources"])
        self.assertEqual(entry["reporters"], ["detail", "home"])
        self.assertEqual(entry["event"]["registration_end"], "2027-03-31")

    @patch("crawler.official_trail.discover", return_value=[])
    def test_trail_homepage_does_not_choose_between_two_races(self, discover):
        home = "https://rocknrun.kr/"
        self.pages[home] = '<nav><a href="/JTR">대회안내</a><a href="/SNTR">대회안내</a></nav>'
        self._feed("ambiguous", home, sport="trail_running")
        result = self._preview()
        self.assertFalse(result["new"])
        self.assertEqual(len(result["review"]), 1)
        self.assertIn("여러 대회", result["review"][0]["reason"])
        self.extract.assert_not_called()
        self.http.assert_called_once()

    @patch("crawler.official_trail.discover", return_value=[])
    @patch("crawler.official_preview.extract_leads", return_value=InstagramExtraction(events=[]))
    def test_multi_race_homepage_stays_linked_to_the_matching_caption(self, leads, discover):
        home = "https://rocknrun.kr/"
        signup = home + "JTR_registration"
        title = "2027 장수트레일레이스 Spring"
        self.pages[home] = '<nav><a href="/JTR">대회안내</a><a href="/2026NTR_INFO">대회안내</a></nav>'
        self.pages[TRAIL] = (
            f'<main><h1 class="jx-ttl">{title}</h1><section id="jx-ov">'
            '<small>DATE</small><strong>2027.05.01</strong>'
            '<small>VENUE</small><strong>서울 한강공원</strong>'
            '<small>REGISTRATION</small><strong>2027.01.01 ~ 2027.03.31</strong>'
            f'</section><p>{DETAIL}</p></main>'
        )
        self.pages[signup] = f"<main>{title} 참가 자격 일반부 누구나 참가 가능</main>"
        self.extract.return_value = _decision(title, "trail_running")
        self._feed("match", f"{title}\n2027.05.01\n{home}", sport="trail_running")
        self._feed("unknown", home, sport="trail_running")
        result = self._preview()
        self.assertEqual([call.args[1] for call in self.http.call_args_list], [home, TRAIL, signup])
        entry, = result["new"]
        self.assertEqual(entry["reporters"], ["match"])
        self.assertIn(_post("match"), entry["sources"])
        self.assertEqual(entry["event"]["registration_end"], "2027-03-31")
        held, = result["review"]
        self.assertEqual(held["reporters"], ["unknown"])
        self.assertIn(_post("unknown"), held["sources"])

    def test_profile_link_is_only_used_when_referenced_and_explicit_link_wins(self):
        self._feed("profile", "대회 신청은 프로필 링크에서", website="www.hugrun.kr/?utm_medium=bio")
        self._feed("direct", "프로필 링크 또는 " + HUG, website="https://heartrun.co.kr/")
        self._feed("missing", "접수는 프로필 링크에서")
        result = self._preview()
        self.assertIn("website", self.graph.call_args.args[0])
        self.http.assert_called_once()
        entry, = result["new"]
        self.assertEqual(entry["reporters"], ["direct", "profile"])
        held, = result["review"]
        self.assertEqual(held["source_url"], _post("missing"))
        self.assertIn("프로필", held["reason"])

    def test_unapproved_links_become_redacted_reviews_without_visiting(self):
        self._feed("one", "https://external.example/private?token=secret")
        self._feed("two", "공식 접수 " + HUG + "guide?token=secret")
        result = self._preview()
        self.http.assert_not_called()
        self.extract.assert_not_called()
        self.assertEqual(result["instagram_links"]["untrusted"], 2)
        self.assertEqual({item["source_url"] for item in result["review"]}, {_post("one"), _post("two")})
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("/private", json.dumps(result))

    def test_additional_application_notice_keeps_general_dates_in_review(self):
        self._feed("one", HUG)
        self._feed("two", "취소분 추가 접수 " + HUG)
        self.rows.return_value = [ROW]
        result = self._preview()
        self.assertFalse(result["changes"] or result["new"])
        entry, = result["review"]
        self.assertIn("추가 접수", entry["reason"])
        self.assertEqual(entry["event"]["registration_end"], "2027-03-31")
        self.assertEqual(entry["matches"][0]["id"], ROW["id"])
        self.assertNotIn("approval_id", entry)

    def test_redirects_cannot_change_host_or_introduce_private_parameters(self):
        self._feed("one", HUG)
        for location in ("https://heartrun.co.kr/", HUG + "guide?token=secret"):
            with self.subTest(location=location):
                self.http.reset_mock()
                self.pages[HUG] = {"Location": location}
                result = self._preview()
                self.http.assert_called_once()
                self.extract.assert_not_called()
                held, = result["review"]
                self.assertEqual(held["source_url"], HUG)
                self.assertNotIn("secret", json.dumps(result))

    def test_matching_name_and_day_without_official_db_link_is_a_duplicate(self):
        self._feed("one", HUG)
        self.rows.return_value = [{**ROW, "officialUrl": None}]
        result = self._preview()
        entry, = result["duplicates"]
        self.assertEqual(entry["matches"][0]["id"], ROW["id"])
        self.assertNotIn("approval_id", entry)

    def test_poster_only_guide_preserves_the_db_match_for_manual_review(self):
        self._feed("one", HUG)
        self.pages[HUG] = '<img src="/static/poster.jpg" alt="대회 포스터">'
        self.pages[HUG + "static/poster.jpg"] = b"fixture-poster"
        self.rows.return_value = [{**ROW, "officialUrl": None}]
        result = self._preview()
        self.assertEqual(self.extract.call_args.args[2], (b"fixture-poster",))
        entry, = result["review"]
        self.assertFalse(result["new"] or result["changes"])
        self.assertEqual(entry["sources"], [HUG, HUG + "static/poster.jpg", _post("one")])
        self.assertEqual(entry["matches"][0]["id"], ROW["id"])
        self.assertNotIn("approval_id", entry)

    def test_professional_race_title_excluded_before_assessment(self):
        self._feed("one", HUG)
        self.pages[HUG] = f"<h1>{TITLE} 전문선수 전용</h1><p>대회일시 2027.05.01</p>"
        result = self._preview()
        self.extract.assert_not_called()
        self.assertFalse(result["new"] or result["changes"])
        excluded, = result["excluded"]
        self.assertEqual(excluded["source_url"], HUG)

    @patch("crawler.official_trail.discover", return_value=[])
    def test_generic_board_on_known_host_preserves_changes_for_review_only(self, discover):
        url = "https://ktra.kr/board/view?id=42"
        title = "2027 서울 트레일런"
        self._feed("board", url, sport="trail_running")
        self.pages[url] = HTML.replace(TITLE, title)
        self.extract.return_value = _decision(title, "trail_running")
        self.rows.return_value = [{**ROW, "title": title, "sport": "trail_running", "officialUrl": url}]
        result = self._preview()
        self.assertFalse(result["new"] or result["changes"])
        entry, = result["review"]
        self.assertEqual(entry["matches"][0]["id"], ROW["id"])
        self.assertEqual(entry["changes"]["registrationEnd"]["new"], "2027-03-31")
        self.assertEqual(entry["sources"], [url, _post("board")])
        self.assertNotIn("approval_id", entry)

    @patch("crawler.official_trail.discover", return_value=[])
    def test_known_path_needs_its_dedicated_adapter_or_fixed_campaign(self, discover):
        title = "2027 장수 트레일레이스"
        self._feed("one", TRAIL, sport="trail_running")
        self.extract.return_value = _decision(title, "trail_running")
        self.pages[TRAIL] = HTML.replace(TITLE, title)
        result = self._preview()
        self.assertFalse(result["new"])
        entry, = result["review"]
        self.assertEqual(entry["event"]["title"], title)
        self.assertNotIn("approval_id", entry)

        self.pages[TRAIL] = (
            f"<main><table><tr><td>대회명</td><td>{title}</td></tr>"
            f"<tr><td>대회일정</td><td>2027.05.01</td></tr></table><p>{DETAIL}</p></main>"
        )
        self.pages[TRAIL + "_registration"] = f"<main>{title} 일반부 누구나 참가 가능</main>"
        result = self._preview()
        self.assertFalse(result["review"])
        entry, = result["new"]
        self.assertEqual(entry["source_url"], TRAIL)
        self.assertIn("approval_id", entry)

    def test_new_non_import_source_cannot_bypass_review(self):
        url = "https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2111"
        title = "2027 서울 듀애슬론"
        self._feed("one", url, sport="duathlon")
        self.pages[url] = HTML.replace(TITLE, title)
        self.extract.return_value = _decision(title, "duathlon")
        result = self._preview()
        self.assertFalse(result["new"])
        entry, = result["review"]
        self.assertEqual(entry["event"]["discipline"], "duathlon")
        self.assertEqual(entry["sources"], [url, _post("one")])
        self.assertNotIn("approval_id", entry)

    @patch("sys.argv", ["instagram_preview"])
    @patch("crawler.instagram_preview._publish", return_value=0)
    def test_standalone_preview_compares_link_only_posts_without_approval_ids(self, publish):
        self._feed("one", HUG)
        self.graph.side_effect = self.feeds
        self.assertEqual(instagram_preview.main(), 0)
        result = publish.call_args.args[0]
        self.assertFalse(result["db_write"])
        self.assertEqual(result["discipline_counts"]["marathon"]["new"], 1)
        entry, = result["new"]
        self.assertEqual(entry["sources"], [HUG, _post("one")])
        self.assertNotIn("approval_id", entry)

    @patch("crawler.official_preview.extract_leads")
    def test_filtered_posts_never_use_official_or_profile_links(self, extract):
        extract.side_effect = [InstagramExtraction(events=[], category=kind)
                               for kind in ("overseas", "unrelated", "unrelated")]
        self._feed("china", "2027 중국 웨이하이 100 대회 신청 " + HUG)
        self._feed("staff", "앰버서더 2기 모집! 대회 지원은 프로필 링크에서", website=HUG)
        self._feed("photo", "지난 대회 사진은 프로필 링크에서", website="https://litt.ly/photo")
        result = self._preview()
        self.assertEqual(extract.call_count, 3)
        self.assertFalse(result["new"] or result["review"])
        self.http.assert_not_called()

    def test_redacted_hosts_do_not_join_unrelated_posts(self):
        self._feed("one", "https://litt.ly/alpha")
        self._feed("two", "https://litt.ly/beta")
        result = self._preview()
        self.assertEqual(len(result["review"]), 2)
        self.assertTrue(all(len(item["reporters"]) == 1 for item in result["review"]))
        self.http.assert_not_called()
