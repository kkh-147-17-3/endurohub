import unittest

from bs4 import BeautifulSoup

from crawler.official_trail import discover


def _collect(pages, year=2027):
    def fetch(url):
        return BeautifulSoup(pages.get(url, ""), "html.parser")

    return list(discover(fetch, {year}))


class TrailSourceTests(unittest.TestCase):
    def test_jangsu_preserves_whole_event_period_and_verifies_registration_edition(self):
        race = "https://rocknrun.kr/JTR"
        registration = "https://rocknrun.kr/JTR_registration"
        pages = {
            race: """
                <main><h2 class="jx-ttl">2027 장수트레일레이스 Spring</h2>
                <section id="jx-ov"><small>DATE</small><strong>2027. 4. 2(금) – 4. 4(일)</strong>
                <small>REGISTRATION</small><strong>2026. 12. 2(수) 오픈</strong></section></main>""",
            registration: "<main>2027 장수트레일레이스 Spring 참가 자격 만 18세 이상</main>",
        }
        event, = _collect(pages)
        self.assertEqual((event.event_date, event.event_end_date), ("2027-04-02", "2027-04-04"))
        self.assertEqual(event.registration_start, "2026-12-02")
        self.assertEqual(event.evidence_urls, (registration,))
        self.assertIn("만 18세 이상", event.text)
        pages[registration] = "<main>2026 장수트레일레이스 Spring 만 15세 이상</main>"
        changed, = _collect(pages)
        self.assertNotIn("만 15세", changed.text)
        self.assertEqual(changed.evidence_urls, ())

    def test_ktra_uses_only_trail_menu_and_dates_with_explicit_year(self):
        menu = """
            <li class="depth-02"><a>SNTR</a><a href="/46">대회개요</a></li>
            <li class="depth-02"><a>성남 마라톤</a><a href="/33">대회안내</a></li>
            <li class="depth-02"><a>트레일</a><a href="//other.example">대회안내</a></li>"""
        overview = """
            <main><table><tr><td>대회명</td><td>성남 트레일 레이스</td></tr>
            <tr><td>대회일정</td><td>2026년 9월12일(토)-13일(일)</td></tr>
            <tr><td>대회 장소</td><td>동서울대학교</td></tr></table>
            <p>참가자는 대회 당일 만 18세 이상이어야 합니다.</p></main>"""
        pages = {"https://ktra.kr/": menu * 2, "https://ktra.kr/46": overview,
                 "https://ktra.kr/33": overview, "https://other.example": overview}
        self.assertEqual(_collect(pages), [])
        event, = _collect(pages, 2026)
        self.assertEqual(event.url, "https://ktra.kr/46")
        self.assertEqual(event.event_end_date, "2026-09-13")
        self.assertEqual(event.location, "동서울대학교")

    def test_winter_filters_out_past_cards_and_unrelated_disciplines(self):
        pages = {
            "https://daegwallyeongrun.com/ko": """
                <a href="/ko/races/go-winter">트레일런 · 겨울</a>
                <a href="/ko/races/go-summer">국제트레일런 · 여름</a>
                <a href="/ko/races/ski">크로스컨트리 스키</a>""",
            "https://daegwallyeongrun.com/ko/races/go-winter": """
                <main><section><h2>다음 대회</h2>
                <article><h3>대관령 트레일런</h3><span>접수 중</span></article></section>
                <section><h2>대회 요강</h2><dl><dt>대회명</dt><dd>대관령 트레일런</dd>
                <dt>일정</dt><dd>2027년 1월 30일(토) ~ 1월 30일(토)</dd>
                <dt>접수 기간</dt><dd>2026년 11월 23일(월) 16:00 ~ 2027년 1월 8일(금) 23:59</dd>
                </dl></section></main>""",
            "https://daegwallyeongrun.com/ko/races/go-summer": """
                <main><section><h2>지난 대회</h2><article>2027.08.02 제4회 국제트레일런</article></section></main>""",
        }
        event, = _collect(pages)
        self.assertEqual((event.registration_start, event.registration_end), ("2026-11-23", "2027-01-08"))
        self.assertEqual(event.status, "open")
        self.assertIsNone(event.event_end_date)
