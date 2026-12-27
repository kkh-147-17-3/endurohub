from crawler.instagram_links import normalize_link, source_info


def test_profile_link_reuses_only_matching_guide_not_unrelated_xc_race():
    from datetime import date
    from crawler.instagram_preview import Candidate, PostLink
    from crawler.official_extract import OfficialRace
    from crawler.official_link_discovery import resolve_post_links
    from unittest.mock import patch

    post = "https://www.instagram.com/p/abc/"
    for home, discipline, title, path, caption in [
        ("https://www.xcworks.com/", "cycling", "2027 스캇 백두대간챌린지", "sub/race.html?type=view&wrNo=20", "2027 스캇 백두대간챌린지 접수"),
        ("https://www.osk.run/", "trail_running", "2027 울릉도 국제 트레일러닝 대회", "46", "2027 UiiT 울릉도 국제 트레일러닝 대회"),
    ]:
        event = OfficialRace(title=title, discipline=discipline, event_date="2027-07-18",
                             event_evidence="개최", amateur_evidence="일반인")
        for phrase, expected in [(caption, 1), ("2027 가평자라섬그란폰도 접수", 0), (caption.replace("2027","2026"), 0)]:
            report = dict(review=[], excluded=[], issues=[])
            verified = [(Candidate(event, home + path, "주최사"), ())]
            links = [PostLink(home, post, "org", (discipline,), caption=phrase)]
            with patch("crawler.official_link_discovery.read_link_page", return_value=None):
                resolve_post_links(links, verified, {discipline}, {2027}, date(2026, 12, 27), report, None)
            assert report["instagram_links"]["reused"] == expected
            assert (post in verified[0][1]) == bool(expected)


def test_organizer_alias_matches_one_edition_not_another_race():
    from crawler.official_comparison import same_event
    from crawler.official_extract import OfficialRace

    def race(title, date, end=None):
        return OfficialRace(title=title, discipline="trail_running", event_date=date, event_end_date=end,
                            event_evidence="개최", amateur_evidence="일반인")

    ulleung = race("2027 울릉도 국제 트레일러닝 대회", "2027-07-18")
    assert same_event(ulleung, race("2027 UiiT 울릉도 국제 트레일러닝 대회", "2027-07-18"))
    assert not same_event(ulleung, race("2027 UiiT 울릉도 국제 트레일러닝 대회", "2027-07-19"))
    jeju = race("2027 파타고니아 제주국제트레일러닝", "2027-04-08", "2027-04-11")
    assert same_event(jeju, race("2027 파타고니아 제주 국제 트레일러닝 100K", "2027-04-09"))
    assert not same_event(jeju, race("2027 파타고니아 제주 국제 트레일러닝 50K", "2027-04-09"))
    assert not same_event(race("2027 파타고니아 제주 국제 트레일러닝 10K", "2027-04-11"),
                          race("2027 파타고니아 제주 국제 트레일러닝 36K", "2027-04-11"))


def test_eligibility_birth_cutoff_only_in_event_age_rules():
    from unittest.mock import patch
    from crawler.official_extract import Assessment, OfficialRace, assess
    from crawler.official_source import OfficialPage

    def review(quote, context):
        page = OfficialPage("trail_running", "KOREA 50K", "https://korea50k.com/racescheduleinfo",
                            "2027 KOREA 50K DDC", "대회 일정 2027. 4. 24 " + context + quote)
        race = OfficialRace(title=page.title, discipline=page.discipline, event_date="2027-04-24",
                            location="동두천", region="경기", event_evidence="대회 일정 2027. 4. 24",
                            amateur_evidence=quote)
        with patch("crawler.official_extract._extract", return_value=Assessment(decision="amateur", reason="", event=race)):
            return assess(page, ()).decision
    assert review("DDC50 2008. 12. 31 이전 출생", "종목별 참가 연령 기준안내 ") == "amateur"
    assert review("DDC10 연령 제한 없음", "종목별 참가 연령 기준안내 ") == "amateur"
    assert review("DDC50 2008. 12. 31 이전 출생", "초청 선수 ") == "review"


def test_xc_closed_badge_must_belong_to_same_race():
    from bs4 import BeautifulSoup
    from crawler.official_calendars import cycling, XC_LIST

    path = "/sub/race.html?type=view&wrNo=20"
    def race(badge):
        def fetch(url):
            data = ""
            if url == XC_LIST:
                data = f'<ul class="link"><li><a href="{path}">대회정보 보기</a></li><li>{badge}</li></ul>'
                data += '<ul class="link"><li>접수마감</li></ul>'
            elif url.endswith(path):
                data = "행사명 TITLE 2027 스캇 백두대간챌린지 일시 / 장소 Date/ Venue 2027. 4. 10."
            return BeautifulSoup(data, "html.parser")
        return next(cycling(fetch, {2027}))
    assert race("접수마감").status == "closed"
    assert race("접수중").status == "unknown"


def test_validation_retry_once_per_post_without_caption_fallback():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from crawler.instagram_preview import _extract_from_post, InstagramExtraction

    post = SimpleNamespace(image_urls=["poster"], caption="공지")
    client = Mock()
    client.fetch_image.return_value = b"image"
    from crawler.extraction_api import InvalidExtraction
    failure = InvalidExtraction("OpenAI 대회 정보 추출 실패 (ValidationError)")
    ok = InstagramExtraction(events=[])
    for results, errors in (([failure, ok], 0), ([failure, failure], 1),
                            ([RuntimeError("OpenAI 대회 정보 추출 실패 (AuthenticationError)")], 1)):
        read = Mock(side_effect=results)
        _, issues, _ = _extract_from_post(client, post, 1, read)
        assert len(issues) == errors and read.call_count == len(results)
        assert all(c.args == ("공지", b"image") for c in read.call_args_list)


def test_jeju_location_requires_current_course_schedule():
    from bs4 import BeautifulSoup
    from crawler.official_calendars import JEJU, trail

    schedule = "https://cdn.imweb.me/thumbnail/20261210/0cbd51d073234.png"
    pages = {
        JEJU: '<title>2027 파타고니아 제주국제트레일러닝</title>함께 달려요 2027. 4. 8 – 11 '
              '<a href="/67">100K</a> 접수 마감 사업장 주소 : 제주 사무실',
        JEJU + "64": "2027 제주국제트레일러닝 대회일 기준 만 19세 이상",
        JEJU + "67": f'<title>2027 파타고니아 제주국제트레일러닝</title><div data-bg="url({schedule})"></div>',
    }
    def get():
        return next(trail(lambda u: BeautifulSoup(pages.get(u, ""), "html.parser"), {2027}))
    race = get()
    assert race.image_urls == (schedule,) and JEJU + "67" in race.evidence_urls
    assert race.status == "closed" and "사무실" not in race.text
    assert (race.event_date, race.event_end_date) == ("2027-04-08", "2027-04-11")
    pages[JEJU + "67"] = pages[JEJU + "67"].replace("2027", "2026")
    assert not get().image_urls


def test_osk_uses_only_sibling_regulations():
    from bs4 import BeautifulSoup
    from crawler.official_calendars import trail

    base = "https://www.osk.run/"
    pages = {
        base + "46": '<li><a href="/46">대회개요</a><a href="/48">대회규정</a></li>'
                     '대회명 : 2027 울릉도 국제 트레일러닝 대회 ▣ 일 시 : 2027. 7. 18. ▣ 장 소 : 울릉도',
        base + "48": '대회규정 참가 자격 만 18세 이상의 건강한 성인에 한하여 대회 신청 자격이 주어집니다.',
        base + "160": "정글 대회규정 참가 자격 만 22세 이상",
    }
    def get():
        return next(trail(lambda u: BeautifulSoup(pages.get(u, ""), "html.parser"), {2027}))
    race = get()
    assert "만 18세" in race.text and "22세" not in race.text
    assert race.evidence_urls == (base + "48",)
    pages[base + "46"] = pages[base + "46"].replace("/48", "/160")
    assert not get().evidence_urls


def test_xc_primary_schedule_separated_only_for_labelled_cancellations():
    from bs4 import BeautifulSoup
    from crawler.official_calendars import cycling, XC_LIST
    from crawler.instagram_extract import _ADDITIONAL

    path = "/sub/race.html?type=view&wrNo=20"
    def page(second):
        content = ("행사명 TITLE 2027 스캇 백두대간챌린지 일시 / 장소 Date/ Venue 2027. 4. 10."
                   "<table><tr><td>1차접수 / 1st Registration</td><td>2026년 11월 9일(월), 선착순 마감</td></tr>"
                   f"<tr><td>2차접수</td><td>2026년 12월 7일 {second}</td></tr>"
                   "<tr><td>환불안내</td><td>2차 추가모집 환불 불가</td></tr></table>동호인 행사")
        def fetch(url):
            data = f'<a href="{path}">대회정보 보기</a>' if url == XC_LIST else content if url.endswith(path) else ""
            return BeautifulSoup(data, "html.parser")
        return next(cycling(fetch, {2027}))

    primary = page("1차 취소분")
    assert primary.registration_start == "2026-11-09" and not primary.registration_end
    assert "동호인" in primary.text and "12월 7일" not in primary.text
    assert not _ADDITIONAL.search(primary.text)
    assert _ADDITIONAL.search(page("다른 종목").text)


def test_calendar_links_keep_reviewed_event_routes_only():
    xc = "https://www.xcworks.com/sub/race.html?type=view&wrNo=20"
    for url, sport in [(xc, "cycling"), ("https://www.osk.run/46", "trail_running"),
                       ("https://www.jejutrail.com/", "trail_running"),
                       ("https://korea50k.com/racescheduleinfo", "trail_running")]:
        assert normalize_link(url) == url
        assert source_info(url)[1] == (sport,)
    assert normalize_link(xc.replace("www.", "") + "&utm_source=ig") == xc
    for unsafe in (xc + "&wrNo=21", xc + "&id=5", xc.replace("view", "edit"),
                   xc.replace("20", "0"), "https://www.osk.run/46?id=1",
                   "https://www.osk.run/999", "https://www.jejutrail.com/login",
                   "https://proxy.xcworks.com/", "https://example.com/46"):
        assert normalize_link(unsafe) is None
