from bs4 import BeautifulSoup

from crawler import official_cycling, official_swimming, official_trail


def test_organizer_trail_guides_distinguish_event_and_registration():
    pages = {
        "https://www.osk.run/46": "대회명 : 2027 울릉도 국제 트레일러닝 대회 ▣ 일 시 : 2027. 7. 18. (일)",
        "https://www.osk.run/158": "대회명 : 2027 코리아 정글 트레일 ▣ 일 시 : 2027. 7. 4.",
        "https://www.jejutrail.com/": "<title>2027 파타고니아 제주국제트레일러닝</title>봄날의 제주를 함께 달려요 2027. 4. 8 – 11 | 100K · 36K",
        "https://www.jejutrail.com/64": "2027 제주국제트레일러닝 대회 규정 18세 이상",
        "https://korea50k.com/racescheduleinfo": "DDC 대회 안내 KOREA 50K 대회 일정 RACE DATE 2027. 4. 24(Sat.) 접수 2026. 12. 1",
        "https://korea50k.com/ccinfo": "CC 대회 안내 KOREA 50K 접수 2027. 4. 1",
        "https://www.jejuoreumtrailrunning.com/": "대회 : 제주 오름 트레일 일정 : 2027년 6월 13일",
    }
    events = list(official_trail.discover(fetch(pages), {2027}))
    assert {p.event_date for p in events} == {"2027-04-08", "2027-04-24", "2027-06-13", "2027-07-04", "2027-07-18"}
    jeju = next(p for p in events if p.event_date == "2027-04-08")
    assert jeju.event_end_date == "2027-04-11" and "18세" in jeju.text
    assert not list(official_trail.discover(fetch(pages), {2026}))


def test_regional_swim_boards_only_use_race_dates_and_local_read_routes():
    dj = "https://www.djswimming.or.kr/default/mp2/mp2_sub3.php"
    cc = "https://ccswim.or.kr/_CONTENTS/index.php?Sm_uid=10"
    ul = "https://ulsanswimming.com/board/notice"
    gw = "https://www.gwswim.or.kr/bbs/board.php?bo_table=501"
    pages = {
        dj: '<a href="/default/mp2/mp2_sub3.php?com_board_basic=read_form&com_board_idx=118&com_board_id=17">제31회 전국마스터즈수영대회 개최요강</a>',
        dj + "?com_board_basic=read_form&com_board_idx=118&com_board_id=17": "제31회 전국마스터즈수영대회 작성일자 2026-11-04 대회일자 : 2026. 12. 5( 토 ) ~ 12. 6( 일 )",
        ul: '<a href="/board/notice/123">제8회 울산 수영대회 참가요강</a><a href="https://wrong.org/123">수영대회 참가요강</a>',
        ul + "/123": "제8회 울산 수영대회 일 시: 2026년 12월 13일",
        cc: """<tr><td><a href="javascript:document.list_action_form.B_uid.value='2';">제5회 전국 마스터즈 수영대회</a></td>
               <td>2026-05-09~2026-05-10</td></tr>""",
        gw: f'<a href="{gw}&wr_id=42">강원 생활체육수영대회</a>',
        gw + "&wr_id=42": "강원 생활체육수영대회 대회기간 2026. 7. 11",
        "https://www.2000sf.or.kr/game/game.php": "대회요강 제 20 회 이천시장배 전국마스터즈 수영대회 대회요강 대 회 기 간 : 2026년 9월 19일(토) ~ 09월 20일(일)",
    }
    found = list(official_swimming.discover(fetch(pages), {2026}))
    assert {(p.event_date, p.event_end_date) for p in found} == {
        ("2026-12-05", "2026-12-06"), ("2026-12-13", None), ("2026-05-09", "2026-05-10"),
        ("2026-09-19", "2026-09-20"), ("2026-07-11", None)}
    assert not list(official_swimming.discover(fetch(pages), {2027}))


def test_gangwon_attachment_only_guides_stay_available_for_review():
    board = "https://www.gwswim.or.kr/bbs/board.php?bo_table=501"
    url = board + "&wr_id=42"
    pages = {
        board: f'<a href="{url}">2026 강원 생활체육수영대회</a>',
        url: """<div id="bo_v_con">2026 강원 생활체육수영대회</div>
            <a class="view_file_download" href="/bbs/download.php?bo_table=501&wr_id=42&no=0">대회 참가요강.hwp</a>
            <a class="view_file_download" href="/bbs/download.php?bo_table=501&wr_id=43&no=0">다른 공지.hwp</a>""",
    }
    [page] = official_swimming.discover(fetch(pages), {2026})
    assert page.event_date is None and [a.name for a in page.attachments] == ["대회 참가요강.hwp"]
    assert not list(official_swimming.discover(fetch(pages), {2027}))


def test_reviewed_cycling_batch_requires_both_posters_and_matching_application_buttons():
    from hashlib import sha256
    from crawler.official_source import OfficialPage

    url = "https://www.speedagency.kr/more.html?game_code="
    a = OfficialPage("cycling", "스피드에이전시", url + "119", "2027 WINSPACE 공룡나라 그란폰도",
                     "개인접수마감 단체접수마감", event_date="2027-04-03", location="경상남도 고성군 종합운동장",
                     registration_start="2026-11-24", registration_end="2026-11-24", image_urls=("a",), status="closed")
    b = OfficialPage("cycling", "스피드에이전시", url + "120", "제13회 여수시장배 여자만 메디오폰도",
                     "개인참가신청 단체참가신청", event_date="2027-03-27", registration_start="2026-12-10",
                     registration_end="2026-12-29", image_urls=("b",))
    from dataclasses import replace
    hashes = {p.url: sha256(p.image_urls[0].encode()).hexdigest() for p in (a, b)}
    check = official_cycling.matches_reviewed_batch
    assert check([a, b], str.encode, hashes)
    assert not check([a, b], lambda _: b"changed", hashes)
    assert not check([a, replace(b, text="접수마감")], str.encode, hashes)
    assert not check([replace(a, event_date="2027-04-04"), b], str.encode, hashes)


def fetch(pages):
    return lambda url: BeautifulSoup(pages.get(url, ""), "html.parser")


def test_cycling_official_overviews_only():
    base = "https://www.xcworks.com"
    path = "/sub/race.html?type=view&wrNo=20"
    pages = {
        base + "/main/main.html": f'<a href="{path}"></a><a href="https://other.org{path}"></a>',
        base + path: "행사명 TITLE 2027 스캇 백두대간챌린지 2027 SCOTT 일시 / 장소 Date/ Venue 2027. 4. 10. (SAT) 자전거",
        "https://jtvplus.com/page/01.php": "대회명 : 2027 투르 드 진안고원 대회기간 : 2027년 04월 25일 그란폰도",
        "https://www.binggraegranfondo.com/sub/event.html": "행사명 2027 빙그레 그란폰도 일시 / 장소 2027. 10. 9 (금)",
    }
    found = list(official_cycling.discover(fetch(pages), {2027}))
    assert {(p.title, p.event_date) for p in found} == {
        ("2027 스캇 백두대간챌린지", "2027-04-10"), ("2027 투르 드 진안고원", "2027-04-25"), ("2027 빙그레 그란폰도", "2027-10-09")}
    assert not list(official_cycling.discover(fetch(pages), {2026}))
