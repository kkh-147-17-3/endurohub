import unittest
from unittest.mock import MagicMock, Mock, patch

from bs4 import BeautifulSoup

from crawler.instagram_extract import RaceAnnouncement
from crawler.instagram_official import HOSTS, URLS, verify_lead
from crawler.instagram_preview import Candidate
from crawler.official_extract import Assessment, OfficialRace, assess
from crawler.official_source import OfficialFetcher


def _lead(title="2026 카카오페이 롱런 10km", day="2026-11-28", discipline="marathon", **attrs):
    event = RaceAnnouncement(title=title, discipline=discipline, event_date=day,
                             event_evidence="인스타그램 모집", amateur_evidence="확인 필요", **attrs)
    return Candidate(event, "https://www.instagram.com/p/example/", "홍보 계정")


def _fetch(html):
    return Mock(return_value=BeautifulSoup(html, "html.parser"))


class InstagramOfficialTests(unittest.TestCase):
    def test_verified_source_has_no_instagram_values(self):
        lead = _lead(title="제21회 창녕부곡온천마라톤대회", day="2027-03-13", location="홍보 글 장소",
                     registration_start="2026-12-01")
        fetch = _fetch("<table><tr><td>제21회 창녕부곡온천마라톤대회</td></tr>"
                       "<tr><th>행사일시</th><td>2027년 3월 13일(토)</td></tr></table>"
                       "접수기간 2026년 12월 7일 일반부 참가비 25,000원")
        page = verify_lead(lead, [], fetch)
        fetch.assert_called_once_with("https://cngmarathon.co.kr/ko/sub1_2.html")
        self.assertEqual(page.organizer, "창녕군체육회")
        self.assertEqual(page.event_date, "2027-03-13")
        self.assertEqual(page.title, lead.event.title)
        self.assertIsNone(page.registration_start)
        self.assertIsNone(page.location)
        self.assertNotIn("홍보 글", page.text)
        self.assertIn("일반부", page.text)

    def test_unknown_or_non_event_links_never_fetched(self):
        fetch = _fetch("허그런 대회일정 2026년 11월 28일")
        for url in ("https://www.hugrun.kr/submit?mode=delete", "https://www.hugrun.kr.invalid/",
                    "https://www.hugrun.kr/?next=https://127.0.0.1",
                    "https://www.instagram.com/", "https://www.hugrun.kr/"):
            self.assertIsNone(verify_lead(_lead("기타 대회", registration_url=url), [], fetch))
        self.assertIsNone(verify_lead(_lead("허그런", discipline="cycling"), [], fetch))
        fetch.assert_not_called()
        page = verify_lead(_lead("허그런", registration_url="http://localhost/"), [], fetch)
        self.assertEqual(page.url, "https://www.hugrun.kr/")
        self.assertIsNone(page.registration_url)
        fetch.assert_called_once_with(page.url)
        self.assertIn(page.url, URLS)
        self.assertIn("www.hugrun.kr", HOSTS)

    def test_date_must_belong_to_this_event(self):
        for html in (
            "카카오페이 롱런 2026 접수 일정 2026.11.28",
            "카카오페이 롱런 대회 기간 2025.11.28",
            "2025 카카오페이 롱런 대회일시 2026.11.28",
            "카카오페이 롱런 2026 대회일시 11.28",
            "카카오페이 롱런 2026 <script>대회일시 2026.11.28</script>",
            "카카오페이 롱런 대회일시 2026.11.28 행사일시 2026.12.05",
            "카카오페이 롱런 행사일시 2026.13.01",
            "다른 마라톤 행사일시 2026.11.28",
        ):
            with self.subTest(html=html):
                self.assertIsNone(verify_lead(_lead(), [], _fetch(html)))
        self.assertIsNone(verify_lead(_lead("제3회 하트런"), [], _fetch("제2회 하트런 행사일시 2026.11.28")))

    def test_short_longrun_name_needs_specific_link_or_matching_database_record(self):
        url = "https://fest.kakaopay.com/esg/longrun/offline"
        fetch = _fetch("카카오페이 X 션과 함께 2026 LONG RUN 집결 시간 2026년 11월 28일")
        self.assertIsNone(verify_lead(_lead("롱런"), [], fetch))
        self.assertIsNone(verify_lead(_lead("롱런", registration_url=url + "?to=/bad"), [], fetch))
        fetch.assert_not_called()
        page = verify_lead(_lead("롱런", registration_url=url), [], fetch)
        self.assertEqual(page.url, url)
        rows = [{"title": "2026 카카오페이 롱런", "officialUrl": url, "raceDate": "2026-11-28", "sport": "running"}]
        self.assertEqual(verify_lead(_lead("롱런"), rows, fetch), page)

    def test_bilingual_label_and_explicit_start_time(self):
        fetch = _fetch("행사명 2026 하트런 (Heart Run) 행사일시 2026.10.10 10:00")
        page = verify_lead(_lead("2026 하트런 (Heart Run)", "2026-10-10"), [], fetch)
        self.assertEqual(page.title, "하트런")
        self.assertEqual(page.event_date, "2026-10-10")

    def test_holds_entire_official_race_period(self):
        fetch = _fetch("제주 오름 트레일 일정 : 2026년 6월 13일 (토) ~ 14일 (일)")
        page = verify_lead(_lead("제주오름 트레일런", "2026-06-14", "trail_running"), [], fetch)
        self.assertEqual((page.event_date, page.event_end_date), ("2026-06-13", "2026-06-14"))
        self.assertIn(page.url, URLS)

    def test_fetcher_checks_each_path_including_redirects(self):
        url = "https://www.hugrun.kr/"
        session = MagicMock()
        response = session.get.return_value.__enter__.return_value
        response.is_redirect = True
        response.headers = {"Location": "/account?cancel=yes"}
        issues = []
        fetch = OfficialFetcher(session, HOSTS, issues, allowed_urls=URLS)
        self.assertFalse(fetch(url + "account").get_text())
        session.get.assert_not_called()
        self.assertFalse(fetch(url).get_text())
        session.get.assert_called_once_with(url, stream=True, timeout=(5, 15), allow_redirects=False)
        self.assertEqual(len(issues), 2)
        self.assertNotIn("cancel=", str(issues))

    @patch("crawler.official_extract._extract")
    def test_marathon_requires_official_amateur_quotes_and_general_registration(self, extract):
        html = "허그런 대회일정 2026년 11월 28일 서울 여의도 일반부 누구나 참가 가능 접수 10월 1일"
        page = verify_lead(_lead("허그런 추가 접수 안내", registration_phase="additional"), [], _fetch(html))
        race = OfficialRace(
            title="허그런", discipline="marathon", event_date="2026-11-28", region="서울", location="여의도",
            event_evidence="대회일정 2026년 11월 28일", amateur_evidence="일반부 누구나 참가 가능",
            registration_phase="general", registration_start="2026-10-01",
        )
        extract.return_value = Assessment(decision="amateur", event=race, reason="일반부")
        self.assertEqual(assess(page).event, race)
        for changes in (
            {"registration_phase": "additional"}, {"amateur_evidence": "동호인부 참가"},
            {"amateur_evidence": "참가 자격 미확인"}, {"discipline": "cycling"},
        ):
            extract.return_value.event = race.model_copy(update=changes)
            self.assertEqual(assess(page).decision, "review")

    @patch("crawler.official_extract._extract")
    def test_exclusive_races_and_extra_rounds_require_review_before_extraction(self, extract):
        for text in ("엘리트 선수만 참가", "프로 전용", "취소분 재접수", "2차 모집", "추가 접수"):
            page = verify_lead(_lead("허그런"), [], _fetch(f"허그런 대회일시 2026년 11월 28일 {text}"))
            self.assertEqual(assess(page).decision, "review")
        extract.assert_not_called()
