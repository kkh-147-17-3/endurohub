import unittest
from unittest.mock import Mock

from bs4 import BeautifulSoup

from crawler.official_swimming import discover


_KSF = "https://www.korswim.co.kr"
_JEJU = "https://www.kjaq.kr/41"
_RACE = "제1회 오픈워터스위밍 전국 마스터즈 대회"


def _application(post_id, title, status="접수마감"):
    return f"""
        <li class="board_list_con"><div class="s15-txt2">
          <a href="/15/{post_id}?page=2"><h2>{title}</h2>
          <h3>신청기간 : 2026-10-31 ~ 2026-11-19</h3>
          <h3>대회기간 : 2026-11-29 ~ 2026-11-29</h3></a></div>
          <div class="s15-txt3">{status}</div>
        </li>"""


class SwimmingSourceTests(unittest.TestCase):
    def setUp(self):
        self.pages = {
            f"{_KSF}/11": f"""
                <li class="board_list_con"><div class="s11-txt2">
                  <a href="{_KSF}/11/355"><h2>{_RACE}(원영1km/오리발수영1km)</h2>
                  <span>- 제주 서귀포시 동방파제</span>
                  <h3>대회기간 : 2026-11-29 ~ 2026-11-29</h3></a>
                </div></li>""",
            f"{_KSF}/11/355": '<div id="bo_v_con">동호인 성인부, 마감 11월 19일로 연장</div>',
            f"{_KSF}/15": _application(144, _RACE + "(오리발수영 1km)") + '<a href="/15?page=2">2</a>',
            f"{_KSF}/15?page=2": _application(142, _RACE + "(원영1km)"),
            f"{_KSF}/15/144": '<div id="bo_v_con"><a href="/11/355">대회 안내</a>오리발수영</div>',
            f"{_KSF}/15/142": '<div id="bo_v_con">원영 1km</div>',
            _JEJU: "",
            "https://akows.com/gcathp5": "",
        }

    def fetch(self, url):
        return BeautifulSoup(self.pages[url], "html.parser")

    def test_one_event_for_two_applications_across_pages(self):
        [page] = discover(self.fetch, {2026})
        self.assertEqual(page.discipline, "swimming")
        self.assertEqual(page.url, f"{_KSF}/11/355")
        self.assertEqual(page.title, _RACE)
        self.assertEqual(page.event_date, "2026-11-29")
        self.assertIsNone(page.event_end_date)
        self.assertEqual(page.location, "제주 서귀포시 동방파제")
        self.assertEqual(page.status, "closed")
        self.assertFalse(page.registration_conflict)
        self.assertEqual((page.registration_start, page.registration_end), ("2026-10-31", "2026-11-19"))
        self.assertEqual(page.evidence_urls, (f"{_KSF}/15/144", f"{_KSF}/15/142"))
        self.assertIn("동호인 성인부", page.text)
        self.assertIn("원영 1km", page.text)

    def test_unconfirmed_closure_if_one_race_division_open(self):
        self.pages[f"{_KSF}/15?page=2"] = _application(142, _RACE + "(원영1km)", "접수중")
        [page] = discover(self.fetch, {2026})
        self.assertEqual(page.status, "unknown")
        self.assertTrue(page.registration_conflict)

    def test_registration_deadline_conflict_is_flagged_even_if_both_are_closed(self):
        listing = _application(142, _RACE + "(원영1km)")
        self.pages[f"{_KSF}/15?page=2"] = listing.replace("2026-11-19", "2026-11-13")
        [page] = discover(self.fetch, {2026})
        self.assertTrue(page.registration_conflict)
        self.assertIsNone(page.registration_start)
        self.assertIsNone(page.registration_end)
        self.assertEqual(page.status, "closed")

    def test_filters_ineligible_programs_invalid_urls_and_missing_race_days_before_fetching(self):
        self.pages[f"{_KSF}/11"] = ""
        self.pages[f"{_KSF}/15"] = "".join(_application(i, title) for i, title in enumerate((
            "국가대표 오픈워터 선발전", "마스터즈 수영 강습회", "마스터즈 수영대회(다이빙)",
            "마스터즈 수영대회(수구)", "마스터즈 수영대회(아티스틱스위밍)",
        ), 10))
        self.pages[f"{_KSF}/15"] += _application(2, _RACE).replace("/15/2", "https://example.org/15/2")
        self.pages[f"{_KSF}/15"] += _application(3, _RACE).replace("대회기간", "마감기간")
        self.assertEqual(list(discover(self.fetch, {2026})), [])

    def test_regional_dates_include_times_and_use_race_year(self):
        self.pages[_JEJU] = """
            <table><tbody><tr class="jeju-list__tr"><td class="jeju-list__sort">모집중</td><td>
            <span class="jeju-list__tit"><a href="/41/16">제주 마스터즈 수영대회</a></span>
            <span class="jeju-list__cate--loca">제주실내수영장</span>
            접수기간 2026-12-10 17:00 ~ 2026-12-19 18:00 대회일 2027. 1. 3 ~ 2027. 1. 4
            </td></tr></tbody></table>"""
        self.pages[f"{_JEJU}/16"] = '<div id="bo_v_con">성인부 일반 참가</div>'
        [page] = discover(self.fetch, {2027})
        self.assertEqual((page.event_date, page.event_end_date), ("2027-01-03", "2027-01-04"))
        self.assertEqual(page.registration_end, "2026-12-19")
        self.assertEqual(page.status, "open")
        self.assertEqual(page.location, "제주실내수영장")


class SeaSwimmingTests(unittest.TestCase):
    def setUp(self):
        self.fetcher = Mock(side_effect=self.fetch, issues=[])
        self.notice = "경주문무대왕 바다수영대회 9월6일 일정이 13일 연기"

    def fetch(self, url):
        fixtures = {
            f"{_KSF}/11": "",
            f"{_KSF}/15": "",
            _JEJU: "",
            "https://akows.com/gcathp5": """
                <ol class="bd_lst">
                  <li><h3>접수테스트대회</h3><div class="info"><span class="itm">일자<b>2026-10-11</b></span></div>
                  <a class="hx" href="/gcathp5/1">read</a></li>
                  <li><h3>제1회 경주 문무대왕릉 바다수영대회</h3>
                  <div class="info"><span class="itm">일자<b>2026-09-06</b></span>
                  <span class="itm">장소<b>봉길해수욕장</b></span>
                  <span class="itm">접수<b>2026-07-28 ~ 2026-08-06 (선착순 마감)</b></span></div>
                  <a class="hx" href="/gcathp5/2">read</a></li>
                </ol>""",
            "https://akows.com/gcathp5/2": '<article><div class="xe_content">누구나 참가 가능</div></article>',
            "https://akows.com/s5p1": f"""
                <table class="bd_lst"><tbody><tr>
                <td class="title"><a class="hx" href="/s5p1/7">{self.notice}</a></td>
                <td class="time">2026.09.07</td></tr></tbody></table>""",
        }
        return BeautifulSoup(fixtures[url], "html.parser")

    def test_rescheduled_race_uses_updated_date_and_ignores_test_post(self):
        [page] = discover(self.fetcher, {2026})
        self.assertEqual(page.event_date, "2026-09-13")
        self.assertEqual(page.registration_end, "2026-08-06")
        self.assertEqual(page.evidence_urls, ("https://akows.com/s5p1/7",))
        self.assertEqual(page.status, "unknown")
        self.assertFalse(self.fetcher.issues)

    def test_unresolved_postponement_is_held_for_review(self):
        self.notice = "경주문무대왕 바다수영대회 9월6일 개최 불가"
        self.assertEqual(list(discover(self.fetcher, {2026})), [])
        self.assertEqual(self.fetcher.issues[0]["source_url"], "https://akows.com/s5p1/7")
