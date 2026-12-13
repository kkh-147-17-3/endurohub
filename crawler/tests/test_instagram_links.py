import unittest

from crawler.instagram_links import extract_urls, normalize_link, review_host, source_info
from crawler.instagram_official import URLS


class InstagramLinksTests(unittest.TestCase):
    def test_caption_only_and_korean_delimiters(self):
        text = (
            "공식 홈페이지 👉【https://www.hugrun.kr/?utm_source=instagram&igsh=tracking】\n"
            "대회요강: www.hugrun.kr, 신청 [rocknrun.kr/JTR]. #마라톤\n"
            "‘HTTPS://KTRA.KR:443/46#info’ <https://ktra.kr/46> @ktra.kr 연락: info@ktra.kr"
            " rocknrun.kr/guide🏃\u00a0www.hugrun.kr/대회안내\u3000공식 홈페이지"
        )
        self.assertEqual(extract_urls(text), [
            "https://www.hugrun.kr/", "https://rocknrun.kr/JTR", "https://ktra.kr/46",
            "https://rocknrun.kr/guide", "https://www.hugrun.kr/%EB%8C%80%ED%9A%8C%EC%95%88%EB%82%B4",
        ])

    def test_navigation_and_event_query_parameters_preserved(self):
        links = [
            "https://www.emarathon.or.kr/bbs/board.php?bo_table=board01_8051&wr_id=24",
            "https://www.jejuoreumtrailrunning.com/shop_view/?idx=2",
            "https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2111",
            "https://bikelife.cycling.or.kr/events/tour/info/?mode=info&tourcd=22",
            "https://www.thebike.co.kr/race/view.php?r_idx=347",
            "https://www.speedagency.kr/more.html?game_code=119",
            "https://daegwallyeongrun.com/ko/races/go-winter",
            "https://www.korswim.co.kr/15/99",
            "https://www.kjaq.kr/41/44",
            "https://akows.com/gcathp5/4",
            "https://rocknrun.kr/JTR_registration",
            "https://www.seoul-marathon.com/2027/guide",
            *sorted(URLS),
        ]
        for url in links:
            with self.subTest(url=url):
                self.assertEqual(normalize_link(url), url)
                self.assertIsNotNone(source_info(url))
        self.assertEqual(extract_urls(links[5] + "&amp;fbclid=abc " + links[5] + "&utm_medium=social"), [links[5]])

    def test_verified_new_org_routes_stay_specific_to_their_sites(self):
        event = "https://mara1080.com/event/3dfc6737-6633-40a0-bffb-0d07c69d638a"
        self.assertEqual(normalize_link(event + "/?utm_source=ig"), event)
        self.assertEqual(extract_urls("zeiss-smilerace.kr https://www.zeiss-smilerace.kr/"),
                         ["https://www.zeiss-smilerace.kr/"])
        self.assertEqual(normalize_link("https://yhitf.co.kr/about"), "https://www.yhitf.co.kr/about")
        for route in (
            "https://www.zeiss-smilerace.kr/marathon/code/8050/",
            "https://www.zeiss-smilerace.kr/marathon/code/8050/sub02-01.php",
            "https://rocknrun.kr/2026NTR_INFO",
            "https://rocknrun.kr/JANGSUNIGHTTRAIL-Registration",
        ):
            self.assertEqual(normalize_link(route), route)
        for route in (
            event + "/private", event + "?id=2", "https://www.yhitf.co.kr/about?id=2",
            "https://www.zeiss-smilerace.kr/marathon/code/8051/",
            "https://thebike.co.kr/2026NTR_INFO", "https://racevibe.kr/",
            "https://mara1080.com/event/INVALID", "https://user-api.mara1080.com/api/v1/public/event",
        ):
            self.assertIsNone(normalize_link(route), route)

    def test_known_profiles_and_public_posters(self):
        self.assertEqual(source_info("https://www.hugrun.kr/"), ("동방사회복지회", ("marathon",)))
        self.assertEqual(source_info("https://www.triathlon.or.kr/guide")[1], ("triathlon", "duathlon", "aquathlon"))
        self.assertEqual(source_info("https://speedagency.kr/more.html?game_code=21")[1], ("cycling", "trail_running"))
        self.assertEqual(source_info("https://www.utnp.kr/")[1], ("trail_running",))
        for url in ("https://www.hugrun.kr/static/poster.jpg", "https://www.speedagency.kr/up_file/대회%20요강.PNG",
                    "https://akows.com/files/2027/event.webp", "https://thebike.co.kr/data/editor/2701/2027.jpg",
                    "https://bikelife.cycling.or.kr/attach/2027/guide.jpeg"):
            with self.subTest(url=url):
                canonical = normalize_link(url)
                self.assertIsNotNone(canonical)
                self.assertEqual(normalize_link(canonical), canonical)

    def test_block_untrusted_sites_and_hide_queries_in_review(self):
        text = ("https://linktr.ee/runner?token=aa https://example.org/signup?password=bb "
                "https://www.hugrun.kr/guide?next=https://ktra.kr/46 "
                "https://unknown.kr/secret?utm_source=ig https://example.org/other")
        items = extract_urls(text)
        self.assertEqual(items, ["linktr.ee", "example.org", "www.hugrun.kr", "unknown.kr"])
        for item in items:
            self.assertEqual(review_host(item), item)
            self.assertIsNone(normalize_link(item))
            self.assertIsNone(source_info(item))

    def test_no_login_sites_addresses_credentials_or_non_web_links(self):
        for text in ("https://www.instagram.com/p/foo/", "https://l.instagram.com/?u=https://www.hugrun.kr/",
                     "https://localhost/private", "https://127.0.0.1", "https://[::1]/",
                     "https://www.hugrun.kr@evil.org/", "https://a:p@www.hugrun.kr/",
                     "ftp://www.hugrun.kr/guide", "mailto:contact@ktra.kr", "@ktra.kr"):
            with self.subTest(text=text):
                self.assertEqual(extract_urls(text), [])
                self.assertIsNone(normalize_link(text))

    def test_reject_arbitrary_routes_and_unsafe_inputs(self):
        for address in (
            "http://www.hugrun.kr/guide", "//www.hugrun.kr/", "https://www.hugrun.kr.evil.org/",
            "https://www.hugrun.kr:8080/", "https://www.hugrun.kr:/", "https://www.hugrun.kr\\@other.kr/",
            "https://www.hugrun.kr/../info", "https://www.hugrun.kr/%2e%2E/info",
            "https://www.hugrun.kr/%252finfo", "https://www.hugrun.kr/ko%2Finfo",
            "https://www.hugrun.kr/notice%5cdelete", "https://www.hugrun.kr//login",
            "https://www.hugrun.kr/delete/image.jpg", "https://www.hugrun.kr/logout/photo.png",
            "https://www.hugrun.kr/admin", "https://www.hugrun.kr/submit", "https://www.hugrun.kr/guide/delete",
            "https://www.hugrun.kr/guide?mode=delete", "https://www.hugrun.kr/guide?no=1&no=2",
            "https://www.hugrun.kr/guide?signature=private", "https://www.hugrun.kr/?token=secret",
            "https://www.hugrun.kr/guide?next=%2Fredirect", "https://www.hugrun.kr/guide?idx=12%0a",
            "https://www.hugrun.kr/\tinfo", "https://www.hugrun.kr/\ninfo", "https://www.hugrun.kr/guide%00",
            "https://fest.kakaopay.com/esg/longrun/offline?no=1", "https://fest.kakaopay.com/pay",
            "https://runnershood.com/23", "https://linktr.ee/DescenteRunning",
            "https://www.ktra.kr/" + "1" * 3000,
        ):
            with self.subTest(address=address):
                self.assertIsNone(normalize_link(address))
                self.assertIsNone(source_info(address))
