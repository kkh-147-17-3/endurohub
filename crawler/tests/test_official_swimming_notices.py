import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

from bs4 import BeautifulSoup

from crawler.official_swimming_notices import discover_notices, parse_notice


_JEJU = "https://www.kjaq.kr/21"
_KSF = "https://www.korswim.co.kr/41"
_SEA = "https://akows.com/s5p1"
_TITLE = "제21회 수애기배 전국마스터즈 수영대회 참가신청 기간 연장 안내"


def _jeju(item, title=_TITLE, day="2026.11.18"):
    return f"""<tr class="jeju-list__tr">
        <td class="jeju-list__cell jeju-list__cell--sbj"><a href="{item}">{title}</a></td>
        <td class="jeju-list__cell"><span>{day}</span></td><td>401</td></tr>"""


class NoticeDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.pages = {}
        self.fetch = Mock(side_effect=lambda url: BeautifulSoup(self.pages[url], "html.parser"), issues=[])

    def jeju(self, years=None):
        return list(discover_notices(self.fetch, years or {2026}, hosts={"www.kjaq.kr"}))

    def test_jeju_57_extension_and_unrelated_child_division_heading(self):
        self.pages[_JEJU] = _jeju("/21/57") + _jeju("/21/59", "수영대회 운영세부지침")
        self.pages[_JEJU + "/57"] = """
            <div id="bo_v_con"><h3>1. 참가신청 기간 연장</h3>
              <p>변경 전: 2026년 11월 18일(수) 18:00까지</p>
              <p>변경 후: 2026년 11월 19일(목) 18:00까지</p>
              <p>2. 유아부 경기 안내</p><p>경기 방식과 시상 안내</p>
            </div><footer>변경 후: 2026년 12월 25일</footer>"""
        [notice] = self.jeju()
        self.assertEqual((notice.url, notice.title), (_JEJU + "/57", _TITLE))
        self.assertEqual(notice.posted_at, "2026-11-18")
        self.assertEqual(notice.previous_deadline, "2026-11-18T18:00:00+09:00")
        self.assertEqual(notice.deadline, "2026-11-19T18:00:00+09:00")
        self.assertEqual((notice.previous_end, notice.registration_end), ("2026-11-18", "2026-11-19"))
        self.assertFalse(notice.reason or notice.division)
        self.assertIn("유아부", notice.text)
        self.assertEqual(self.fetch.call_count, 2)

    def test_jeju_56_extension_title_and_race_date_alone_are_not_deadline(self):
        self.pages[_JEJU] = _jeju("/21/56", "제1회 오픈워터스위밍 전국 마스터즈 대회 참가요강 (기간연장)", "2026.11.13")
        self.pages[_JEJU + "/56"] = '<div id="bo_v_con">일 자 : 2026. 11. 29.( 일 ) 장 소 : 제주</div>'
        [notice] = self.jeju()
        self.assertIsNone(notice.registration_end)
        self.assertIsNone(notice.deadline)
        self.assertEqual(notice.event_date, "2026-11-29")
        self.assertTrue(notice.reason)

    def test_allowlisted_pagination_and_targets_for_next_year_event_only(self):
        title = "2027 제1회 제주 수영대회 접수 연장"
        self.pages[_JEJU] = (_jeju("/21/1", title, "2024.11.12") + _jeju("/21/2", title.replace("2027", "2026"))
                             + _jeju("https://example.org/21/3", title)
                             + _jeju("/21/4", "2027 심판 강습회 접수 연장")
                             + '<a href="/21?page=2">다음</a>')
        self.pages[_JEJU + "?page=2"] = (_jeju("/21/8?page=2", title) * 2
                                         + '<a href="https://other.test/21?page=3">다음</a>')
        self.pages[_JEJU + "/8"] = """<div id="bo_v_con">
           대회 일시: 2027-01-12 접수 기간 연장: 2026-12-28
           <a href="/41/2?page=2">대회</a><a href="/41/2">중복</a><a href="/21/1">다른 공지</a>
           <a href="https://www.korswim.co.kr/11/55">타 주최</a>
           <a href="https://example.com/41/42">타 출처</a></div>"""
        [notice] = self.jeju({2027})
        self.assertEqual(notice.event_date, "2027-01-12")
        self.assertEqual(notice.deadline, "2026-12-28")
        self.assertEqual(notice.target_urls, ("https://www.kjaq.kr/41/2",))
        self.assertEqual(self.fetch.call_count, 3)

    def test_national_search_and_sea_board_dates_and_targets(self):
        for word in ("연장", "변경", "정정", "단축"):
            self.pages[_KSF + "?sfl=wr_subject&stx=" + quote(word)] = """
              <li class="board_list_con"><div class="s11-txt1"><p>2026</p><span>12.03</span></div>
              <a href="/41/234?sfl=wr_subject"><h2>2026 전국 수영대회 참가신청 기한 연장</h2>
              <h3>2024.01.01</h3></a></li>"""
        self.pages[_KSF + "/234"] = """<div id="bo_v_con">
            변경 후: 2026.12.08 18:30 <a href="/11/94">대회</a><a href="/15/4">접수</a></div>"""
        self.pages[_SEA] = """<table class="bd_lst"><tbody><tr><td class="title">
           <a class="hx" href="/s5p1/120">바다수영대회 성인1km 접수 연장</a></td>
           <td class="time" title="20:57">2026.08.01</td></tr></tbody></table>"""
        self.pages[_SEA + "/120"] = '<article><div class="xe_content">연장 후: 8월 5일 오후6시</div></article>'
        national, sea = discover_notices(self.fetch, {2026}, hosts={"www.korswim.co.kr", "akows.com"})
        self.assertEqual(national.posted_at, "2026-12-03")
        self.assertEqual(national.target_urls, ("https://www.korswim.co.kr/11/94", "https://www.korswim.co.kr/15/4"))
        self.assertEqual(national.deadline, "2026-12-08T18:30:00+09:00")
        self.assertEqual(sea.division, "성인1km")
        self.assertEqual(sea.posted_at, "2026-08-01T20:57:00+09:00")
        self.assertEqual(sea.deadline, "2026-08-05T18:00:00+09:00")
        self.assertEqual(self.fetch.call_count, 7)

    def test_request_limits(self):
        self.pages[_JEJU] = "".join(_jeju(f"/21/{i}") for i in range(1, 22))
        for i in range(1, 13):
            self.pages[_JEJU + "/" + str(i)] = '<div id="bo_v_con">변경후 11월 30일</div>'
        self.assertEqual(len(self.jeju()), 12)
        self.assertEqual(self.fetch.call_count, 13)
        self.assertEqual(self.fetch.issues[0]["source_url"], _JEJU)

    @patch("crawler.official_swimming_notices._MAX_PAGES", 1)
    def test_more_notice_pages_at_the_limit_are_reported(self):
        self.pages[_JEJU] = _jeju("/21/57", "수영대회 운영세부지침") + '<a href="/21?page=2">다음</a>'
        self.assertEqual(self.jeju(), [])
        self.assertEqual(self.fetch.issues[0]["source_url"], _JEJU)
        self.assertIn("목록 조회 한도", self.fetch.issues[0]["message"])


class DeadlineTests(unittest.TestCase):
    def parse(self, text, posted_at="2026-11-18", title=_TITLE):
        return parse_notice(url=_JEJU + "/57", title=title, text=text, posted_at=posted_at)

    def test_conflicting_or_invalid_deadline_is_not_chosen(self):
        for text in ("변경 후: 11월 20일 변경 후: 11월 21일",
                     "변경 전: 11월 18일 변경 후: 11월 17일",
                     "변경 후: 2026.11.32", "변경 후: 2026.11.20 25:00",
                     "변경 후: 11월 20일 ~ 11월 22일", "환불 기한 변경 후: 11월 21일",
                     "접수기간: 11월 1일 ~ 11월 18일",
                     "대회기간: 2026년 11월 19일 변경 후: 2026년 11월 25일"):
            with self.subTest(text=text):
                notice = self.parse(text)
                self.assertTrue(notice.reason)
                self.assertEqual(notice.text, text)
                self.assertIsNone(notice.registration_end)

    def test_same_year_does_not_guess_january_rollover_or_a_missing_publication(self):
        notice = self.parse("변경 후: 1월 3일", "2026-12-31")
        self.assertTrue(notice.reason)
        self.assertIsNone(notice.registration_end)
        self.assertTrue(self.parse("변경 후: 2026년 12월 25일", None).reason)

    def test_correction_can_shorten_an_explicit_deadline_but_extension_may_not(self):
        text = "정정 전: 11월 23일 정정 후: 11월 21일"
        self.assertIsNone(self.parse(text).deadline)
        self.assertEqual(self.parse(text, title="수영대회 접수 마감일 정정").deadline, "2026-11-21")
        self.assertIsNone(self.parse("변경 전 11월 19일 변경 후 11월 19일 18:00").deadline)
        self.assertIsNone(self.parse("변경 전 변경 후 11월 19일 11월 20일").deadline)
        self.assertIsNone(self.parse("변경 후: 11월 18일 17:00", "2026-11-18T18:00:00+09:00").deadline)

    def test_clear_title_year_allows_december_notice_about_january(self):
        notice = self.parse("변경 전: 12월 31일 변경 후: 1월 3일", "2026-12-30", "2027 수영대회 접수연장")
        self.assertEqual((notice.previous_end, notice.registration_end), ("2026-12-31", "2027-01-03"))

    def test_changes_apply_to_registration_not_payment(self):
        notice = self.parse("참가신청 기간을 11월 19일 오후 6시까지 연장합니다. 납부 변경 후: 11월 21일")
        self.assertEqual(notice.deadline, "2026-11-19T18:00:00+09:00")
        self.assertFalse(notice.reason)
