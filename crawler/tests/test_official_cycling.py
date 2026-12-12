import unittest

from bs4 import BeautifulSoup

from crawler.official_cycling import discover


def _fetch(pages):
    def fetch(url):
        return BeautifulSoup(pages.get(url, ""), "html.parser")

    return fetch


class CyclingSourceTests(unittest.TestCase):
    def test_speedagency_omits_other_sports_and_uses_personal_and_team_status(self):
        def card(code, title):
            return f"""
                <div class="sposter_container">
                  <a href="more.html?game_code={code}"></a>
                  <ul class="sposterinfo_flip-card-front">
                    <li>대회명 : {title}</li><li>대회일시 : 2027.3.27-28</li>
                    <li>접수일정 : 2026.12.10 ~ 2026.12.15</li>
                  </ul>
                </div>"""

        def detail(title):
            return f"""
                <div class="moreinfo_qmenu">{title}
                  <div class="qmenusub"><a>개인접수마감</a><a>단체접수마감</a></div>
                </div>
                <div class="moreinfo_container">
                  <img src="./up_file/overview.png"><img src="https://invalid.test/up_file/evil.png">
                </div>"""

        titles = ["여수 메디오폰도", "여수 트레일런", "MTB 자전거 여행", "그란폰도 MCT", "프로 전용 MTB"]
        pages = {"https://www.speedagency.kr/info2.html":
                 "".join(card(code, title) for code, title in enumerate(titles))}
        for code, title in enumerate(titles):
            pages[f"https://www.speedagency.kr/more.html?game_code={code}"] = detail(title)

        race, = discover(_fetch(pages), {2027})
        self.assertEqual(race.title, "여수 메디오폰도")
        self.assertEqual((race.event_date, race.event_end_date), ("2027-03-27", "2027-03-28"))
        self.assertEqual((race.registration_start, race.registration_end), ("2026-12-10", "2026-12-15"))
        self.assertEqual(race.status, "closed")
        self.assertEqual(race.image_urls, ("https://www.speedagency.kr/up_file/overview.png",))
        self.assertFalse(list(discover(_fetch(pages), {2026})))

    def test_federation_retains_identity_and_actual_eligibility_text(self):
        base = "https://bikelife.cycling.or.kr/events/tour/"
        canonical = base + "info/?mode=info&tourcd=30128"
        pages = {
            base + "?sYear=2026": """
                <div class="eventList"><div class="list"><div class="con">
                  <h4><a href="/events/tour/info/?mode=info&amp;tourcd=30128&amp;page=1">무주메디오폰도</a></h4>
                  <p class="date">2026-11-07</p><p class="mt5"><strong>장소 |</strong>무주</p>
                  <p class="mt5"><strong>주최 |</strong>대한사이클연맹</p>
                </div></div></div>""",
            canonical: '<div class="eventView">무주메디오폰도 동호인 참가 가능</div>',
        }

        race, = discover(_fetch(pages), {2026})
        self.assertEqual(race.url, canonical)
        self.assertEqual(race.organizer, "대한사이클연맹")
        self.assertEqual(race.location, "무주")
        self.assertIn("동호인 참가 가능", race.text)

    def test_thebike_preserves_first_come_deadline(self):
        pages = {
            "https://www.thebike.co.kr/race/race": """
                <table><tr><td><h4 class="entry-titles">무주 메디오폰도<span>접수중</span></h4>
                  <p>일시: 2026-11-07 07:00:00 ~ 2026-11-07 14:00:00</p>
                  <a href="view?r_idx=347">대회정보</a></td></tr></table>""",
            "https://www.thebike.co.kr/race/view.php?r_idx=347": """
                <div><h3 class="entry-titles">무주 메디오폰도<span>접수중</span></h3>
                  <p>접수기간: 2026.9.16. ~ 선착순 마감</p></div>
                <div id="tab_default_1">일반인 누구나 참가 가능</div>""",
        }
        race, = discover(_fetch(pages), {2026})
        self.assertEqual(race.status, "open")
        self.assertIsNone(race.event_end_date)
        self.assertIsNone(race.registration_end)
        self.assertIn("선착순 마감", race.text)
        self.assertIn("일반인 누구나 참가 가능", race.text)
