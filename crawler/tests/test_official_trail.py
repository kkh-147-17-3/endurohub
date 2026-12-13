import unittest
from unittest.mock import Mock, call

from bs4 import BeautifulSoup

from crawler.official_trail import discover, landing_target, linked_race


def _collect(pages, year=2027):
    def fetch(url):
        return BeautifulSoup(pages.get(url, ""), "html.parser")

    return list(discover(fetch, {year}))


class TrailLandingTests(unittest.TestCase):
    home = "https://rocknrun.kr/"
    menu = ('<nav><a href="/JTR">대회안내</a><a href="/2026NTR_INFO">대회안내</a>'
            '<a href="/jangsunighttrail-info">대회안내</a><a href="/coolvalleytrailrace_info">대회안내</a>'
            '<a href="/YEOSUTRAILRACE_info">대회개요</a><a href="//other.example/JTR">대회안내</a></nav>')
    jangsu = """
        <main><h2 class="jx-ttl">2027 장수트레일레이스 Spring with 노스페이스</h2>
        <section id="jx-ov"><small>DATE</small><strong>2027. 4. 2(금) – 4. 4(일)</strong></section></main>"""

    def _fetch(self, pages):
        return Mock(side_effect=lambda url: BeautifulSoup(pages[url], "html.parser"))

    def test_caption_confirms_jangsu_edition_against_its_own_official_detail(self):
        target = self.home + "JTR"
        for caption in (
            "2027 장수트레일레이스 Spring 참가접수 중\nJTR 38P SOLD OUT\n"
            "2027 JANGSU TRAIL RACE Spring\n2027. 4. 2. – 4. 4. 🔗 rocknrun.kr",
            "2027 장수 트레일 레이스 Spring\n참가접수 2026. 12. 2.",
            "JANGSU TRAIL RACE\n2027년 4월 2일(금) - 4월 4일(일)",
            "2027 JTR Spring",
        ):
            with self.subTest(caption=caption):
                fetch = self._fetch({self.home: self.menu * 2, target: self.jangsu})
                self.assertEqual(landing_target(self.home, fetch, caption), target)
                self.assertEqual(fetch.call_args_list, [call(self.home), call(target)])

    def test_missing_or_conflicting_caption_evidence_never_selects_jangsu(self):
        for caption in ("", "2027.04.02", "장수트레일레이스", "2027 장수트레일레이스",
                        "2027 장수트레일레이스 가을", "2026 JANGSU TRAIL RACE Spring",
                        "2027 JTR Spring\n2027-04-03", "2027 JTR Spring\n2027.4.2. – 4.5.",
                        "2027 JTR Spring, 남해트레일레이스", "2027 JTR Spring & JANGSU NIGHT TRAIL",
                        "2026 JTR Spring 2027.4.2", "2027 JTR Spring / CANICROSS JANGSU",
                        "https://other.example/2027_JTR_Spring", "장수트레일레이스\n접수일 2027.4.2"):
            with self.subTest(caption=caption):
                fetch = self._fetch({self.home: self.menu, self.home + "JTR": self.jangsu})
                self.assertIsNone(landing_target(self.home, fetch, caption))

    def test_official_detail_must_confirm_name_and_date(self):
        for page in ("", self.jangsu.replace("장수트레일레이스", "장수나이트트레일"),
                     self.jangsu.replace("2027. 4.", "2026. 4.")):
            fetch = self._fetch({self.home: self.menu, self.home + "JTR": page})
            self.assertIsNone(landing_target(self.home, fetch, "2027 장수트레일레이스 Spring"))

    def test_different_races_use_their_own_info_and_registration_paths(self):
        for route, signup, title, alias, date in (
            ("2026NTR_INFO", "2026NTR_REGISTRATION", "남해트레일레이스", "NAMHAE TRAIL RACE", "11.21"),
            ("jangsunighttrail-info", "JANGSUNIGHTTRAIL-Registration", "장수 나이트 트레일", "장수나이트트레일", "8.15"),
            ("coolvalleytrailrace_info", "coolvalleytrailrace_registration", "쿨밸리트레일레이스",
             "Cool Valley Trail Race", "7.18"),
            ("YEOSUTRAILRACE_info", "YEOSUTRAILRACE_registration", "여수영취산진달래축제 진달래 트레일레이스",
             "여수트레일레이스", "3.28"),
        ):
            with self.subTest(route=route):
                target = self.home + route
                info = (f"<main><table><tr><th>대회명</th><td>2026 {title}</td></tr>"
                        f"<tr><th>대회일정</th><td>2026.{date}</td></tr></table></main>")
                fetch = self._fetch({self.home: self.menu, target: info,
                                     self.home + signup: f"<main>2026 {title} 만 18세 이상</main>"})
                self.assertEqual(landing_target(self.home, fetch, f"2026 {alias}"), target)
                page = linked_race(target, fetch, {2026})
                self.assertEqual(page.evidence_urls, (self.home + signup,))
                self.assertIn("만 18세 이상", page.text)

    def test_external_hidden_or_unapproved_menu_target_cannot_supply_evidence(self):
        menu = ('<a href="https://other.example/JTR">대회안내</a><a href="/JTR?token=private">대회안내</a>'
                '<a hidden href="/JTR">대회안내</a><a href="/2026NTR_INFO">대회안내</a>')
        fetch = self._fetch({self.home: menu})
        self.assertIsNone(landing_target(self.home, fetch, "2027 장수트레일레이스 Spring"))
        fetch.assert_called_once_with(self.home)

    def test_single_primary_link_remains_usable_without_caption(self):
        fetch = self._fetch({self.home: '<a href="/JTR">대회안내</a>'})
        self.assertEqual(landing_target(self.home, fetch), self.home + "JTR")
        fetch.assert_called_once_with(self.home)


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
