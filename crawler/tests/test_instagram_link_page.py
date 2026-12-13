import unittest
from unittest.mock import Mock

from bs4 import BeautifulSoup

from crawler.instagram_link_page import read_link_page

ROOT = "https://www.hugrun.kr/"


def _fixture(html, **guides):
    pages = {ROOT: html, **{ROOT + route: text for route, text in guides.items()}}
    return Mock(side_effect=lambda url: BeautifulSoup(pages[url], "html.parser"))


def _read(fetch):
    return read_link_page(ROOT + "?utm_source=instagram", "동방사회복지회", {"marathon"}, fetch)


class LinkPageTests(unittest.TestCase):
    def test_guide_eligibility_dates_deadline_and_status(self):
        fetch = _fixture("""
            <nav><a href="/guide">참가 안내</a><a href="/register">참가 신청</a></nav>
            <main><h1>대회 개요</h1><table>
              <tr><th>대회명</th><td>제4회 2027 허그런</td></tr>
              <tr><th>대회일시</th><td>2027년 5월 1일(토) ~ 2일(일)</td></tr>
              <tr><th>접수기간</th><td>2026.12.15 ~ 2027.03.31</td></tr>
            </table><span>접수 마감</span></main>
            <script>대회일시 2025.03.01</script><footer>개인정보 연락처</footer>
        """, guide="""
            <h1>제4회 2027 허그런 참가안내</h1>
            <p>동호인 누구나 신청 가능. 서울 한강공원. 10km 35,000원</p>
            <a href="/about">대회요강</a><img data-src="/static/poster.jpg">
        """)
        page = _read(fetch)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(page.url, ROOT)
        self.assertEqual((page.discipline, page.title), ("marathon", "제4회 2027 허그런"))
        self.assertEqual((page.event_date, page.event_end_date), ("2027-05-01", "2027-05-02"))
        self.assertEqual((page.registration_start, page.registration_end), ("2026-12-15", "2027-03-31"))
        self.assertEqual(page.registration_url, ROOT + "register")
        self.assertEqual(page.status, "closed")
        self.assertEqual(page.evidence_urls, (ROOT + "guide",))
        self.assertEqual(page.image_urls, (ROOT + "static/poster.jpg",))
        self.assertIn("동호인 누구나", page.text)
        self.assertNotIn("개인정보", page.text)
        self.assertNotIn("2025", page.text)

    def test_hidden_closure_links_and_unrelated_guides_are_not_evidence(self):
        fetch = _fixture("""
            <h1>허그런</h1>대회일시 2027-05-01
            <div style="display: none"><span style="color:red">접수마감</span></div>
            <p>https://untrusted.example/?token=private</p>
            <a href="/info">대회정보</a><a href="/guide">참가안내</a>
            """, info="<h1>2026 허그런 참가안내</h1>과거 요강",
                  guide="<h1>허그런 나이트 참가안내</h1>다른 행사")
        page = _read(fetch)
        self.assertEqual(page.status, "unknown")
        self.assertFalse(page.evidence_urls)
        for ignored in ("접수마감", "private", "과거 요강", "다른 행사"):
            self.assertNotIn(ignored, page.text)

    def test_generic_landing_can_point_to_a_single_event_guide(self):
        fetch = _fixture("<nav><a href='/info'>대회 요강</a></nav>",
                         info="<title>2027 허그런</title><main>행사일시 2027-05-01</main>")
        page = _read(fetch)
        self.assertEqual((page.title, page.event_date), ("2027 허그런", "2027-05-01"))
        self.assertEqual(page.evidence_urls, (ROOT + "info",))

    def test_keeps_only_same_origin_posters_even_with_no_dated_text(self):
        fetch = _fixture("""
            <main>
              <img alt="포스터" src="//127.0.0.1/secret.png">
              <img alt="포스터" src="https://ktra.kr/guide.jpg">
              <img alt="포스터" src="/poster.jpg?token=private">
              <img alt="포스터" src="/logo.png">
              <img src="/poster1.png"><img src="/poster2.webp"><img src="/poster3.jpg">
              <a href="http://localhost/">대회요강</a>
              <a href="https://ktra.kr/guide">참가안내</a>
              <a href="/register?next=untrusted">참가접수</a>
            </main>""")
        page = _read(fetch)
        self.assertEqual(page.image_urls, (ROOT + "poster1.png", ROOT + "poster2.webp"))
        self.assertEqual(page.title, "")
        self.assertIsNone(page.event_date)
        self.assertIsNone(page.registration_url)
        self.assertNotIn("private", page.text)
        fetch.assert_called_once_with(ROOT)

    def test_poster_meta_does_not_force_a_multisport_site_into_the_selected_discipline(self):
        fetch = Mock(return_value=BeautifulSoup(
            '<meta property="og:image" content="/static/poster.jpg"><body></body>', "html.parser"))
        page = read_link_page("https://triathlon.or.kr/", "대한철인3종협회", {"duathlon"}, fetch)
        self.assertEqual(page.image_urls, ("https://triathlon.or.kr/static/poster.jpg",))
        self.assertEqual(page.discipline, "")
        self.assertIsNone(page.event_date)

    def test_rejects_other_editions_and_limits_guide_fetches(self):
        fetch = _fixture("""
            <h1>제4회 2027 허그런</h1>대회기간 2027.05.01
            <a href="/guide">참가안내</a><a href="/about">대회개요</a><a href="/intro">행사개요</a>
            """, guide="<h1>제3회 2026 허그런</h1>기존 참가비 2만원",
                        about="<h1>제5회 2027 허그런</h1>다른 회차의 일정")
        page = _read(fetch)
        self.assertEqual(fetch.call_count, 3)
        self.assertFalse(page.evidence_urls)
        self.assertNotIn("기존 참가비", page.text)
        self.assertNotIn("다른 회차", page.text)

    def test_same_edition_with_conflicting_start_or_end_date_requires_review(self):
        for guide_date in ("2027.05.02", "2027.05.01 ~ 2027.05.02"):
            with self.subTest(guide_date=guide_date):
                fetch = _fixture("""
                    <h1>제4회 2027 허그런</h1>대회일시 2027.05.01
                    <a href="/guide">참가안내</a>
                    """, guide=f"<h1>제4회 2027 허그런 참가안내</h1>행사일시 {guide_date}")
                self.assertIsNone(_read(fetch))

    def test_distinct_registration_windows_require_review_across_and_within_pages(self):
        main = "<h1>2027 허그런</h1>접수기간 2027.01.01 ~ 2027.03.31"
        other = "신청 기간 2027.01.01 ~ 2027.02.28"
        for fetch in (
            _fixture(main + " 일반부 " + other),
            _fixture(main + '<a href="/guide">참가안내</a>', guide="<h1>2027 허그런</h1>" + other),
        ):
            page = _read(fetch)
            self.assertTrue(page.registration_conflict)
            self.assertIsNone(page.registration_start)
            self.assertIsNone(page.registration_end)

    def test_repeated_registration_window_and_single_deadline_are_not_conflicts(self):
        page = _read(_fixture("<p>접수기간 2027.01.01 ~ 2027.03.31</p><p>신청일정 2027-01-01 ~ 03-31</p>"))
        self.assertFalse(page.registration_conflict)
        self.assertEqual((page.registration_start, page.registration_end), ("2027-01-01", "2027-03-31"))
        page = _read(_fixture("<p>접수일정 2027.03.31</p>"))
        self.assertFalse(page.registration_conflict)
        self.assertIsNone(page.registration_start)
        self.assertIsNone(page.registration_end)

    def test_untrusted_or_unrelated_sources_not_requested(self):
        fetch = Mock()
        for url in ("https://untrusted.example/", "https://www.hugrun.kr/?token=private", "https://ktra.kr/"):
            self.assertIsNone(read_link_page(url, "테스트", {"marathon"}, fetch))
        fetch.assert_not_called()

    def test_aquathlon_and_duathlon_are_separate_even_on_federation_site(self):
        for title, discipline in (("2027 철인3종", "triathlon"), ("2027 아쿠아슬론", "aquathlon"),
                                   ("2027 듀애슬론", "duathlon"), ("대회 안내", "")):
            with self.subTest(title=title):
                fetch = Mock(return_value=BeautifulSoup(f"<h1>{title}</h1>행사일시 2027.04.02", "html.parser"))
                page = read_link_page("https://triathlon.or.kr/", "대한철인3종협회",
                                      {"triathlon", "aquathlon", "duathlon"}, fetch)
                self.assertEqual(page.discipline, discipline)

    def test_conflicting_signup_badges_and_undated_deadline_require_review(self):
        page = _read(_fixture("<h1>2027 허그런</h1>접수일정 2026.01.02 <span>접수 중</span><span>접수마감</span>"))
        self.assertTrue(page.registration_conflict)
        self.assertIsNone(page.event_date)
        self.assertIsNone(page.registration_start)
        self.assertIsNone(page.registration_end)
        self.assertEqual(page.status, "unknown")

    def test_no_cross_event_navigation_with_different_query_ids(self):
        url = "https://www.speedagency.kr/more.html?game_code=120"
        fetch = Mock(return_value=BeautifulSoup(
            '<h1>2027 장수 그란폰도</h1><a href="/info?game_code=121">참가안내</a>', "html.parser"))
        page = read_link_page(url, "스피드에이전시", {"cycling", "trail_running"}, fetch)
        self.assertEqual(page.discipline, "cycling")
        fetch.assert_called_once_with(url)

    def test_ambiguous_dates_and_multi_event_pages_are_not_sent_for_assessment(self):
        for html in ("<main><script>loader()</script></main>", "<h1>2026 허그런</h1>대회일시 2027.05.20",
                     "<h1>2027 허그런</h1>대회일시 2027.05.20 대회일시 2027.06.20",
                     "<h1>제3회 허그런</h1><h1>제4회 허그런</h1>",
                     "<dl><dt>대회명</dt><dd>서울 마라톤</dd><dt>대회명</dt><dd>부산 마라톤</dd></dl>"):
            with self.subTest(html=html):
                self.assertIsNone(_read(_fixture(html)))
