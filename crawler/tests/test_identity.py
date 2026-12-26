"""Organizer identity must be supported by one edition's own evidence."""
import pytest

from crawler import enrich


@pytest.mark.parametrize("venue", [
    "행사장소 강변 벚꽃마라톤코스 일원 집결장소 : 한빛종합운동장",
    "대회장소 한빛시 공인마라톤 코스 일원 (집결장소 : 한빛종합운동장)",
    "집결장소 풀코스: 한빛종합운동장(예정) 10km코스: 달빛공원(예정)",
])
def test_read_gathering_place_after_course_label(venue):
    race = dict(title="제3회 한빛 마라톤", raceDate="2027-02-14", location="한빛종합운동장")
    guide = "대회명 제3회 한빛 마라톤 대회일시 2027년 2월 14일 " + venue
    assert enrich._matches_event(guide, race)
    assert not enrich._matches_event(guide.replace("한빛종합운동장", "다른 곳") + " 문의 한빛종합운동장", race)


def test_urgent_cancellation_before_old_guide_without_swallowing_another_edition(monkeypatch):
    from unittest.mock import MagicMock
    race = dict(title="2026 코리아 시즌 레이스", raceDate="2026-12-26", location="평화광장", slug="season",
                identity="token", officialUrl="https://club.example/", missing=["distances"])
    page = MagicMock(url=race["officialUrl"])
    page.eval_on_selector_all.return_value = []
    old = "대회명 2026 코리아 시즌 레이스 대회일시 2026.12.26 장소 평화광장"
    harvest = MagicMock()
    monkeypatch.setattr(enrich, "_harvest", harvest)
    monkeypatch.setattr(enrich, "_goto", lambda *args: None)
    header = "[2026 코리아 시즌 레이스 대회 개최 취소 및 전액 환불 안내]"
    page.inner_text.return_value = header + "\n" + old
    result, images = enrich.enrich_race(page, race, {})
    assert result["cancellation"] == header
    assert result["noticeUrl"] == page.url
    assert not images and not harvest.called
    for other in ("2025 코리아 시즌 레이스 대회 개최 취소", "2026 한빛 마라톤 대회 개최 취소", "개인 참가 취소"):
        page.inner_text.return_value = other + "\n" + old
        result, _ = enrich.enrich_race(page, race, {})
        assert "cancellation" not in result
        assert result["identity"] == "token"


def test_cancellation_heading_binds_only_to_its_own_visible_paragraphs():
    from unittest.mock import MagicMock
    race = dict(title="2026 코리아 시즌 레이스", raceDate="2026-12-26", location="평화광장")
    page = MagicMock()
    header = "IMPORTANT NOTICE\n대회 개최 취소 안내\n안녕하세요\n2026 코리아시즌 레이스 마라톤 사무국입니다.\n"
    page.inner_text.return_value = header + "부득이하게 개최를 취소하게 되었습니다.\n전액 환불됩니다."
    assert "개최 취소" in enrich._cancellation(page, race)
    page.inner_text.return_value = header.replace("2026", "2025") + "개최를 취소합니다.\n2026 코리아 시즌 레이스"
    assert not enrich._cancellation(page, race)
    page.inner_text.return_value = "대회 개최 취소 안내\n2026 다른 대회\n2026 코리아 시즌 레이스"
    assert not enrich._cancellation(page, race)


@pytest.mark.parametrize("db,official", [
    ("2027 영암벚꽃마라톤", "왕인의봄 제2회 영암 벚꽃전국마라톤대회"),
    ("국립창원대&MBC경남 제3회 벚꽃마라톤", "국립창원대와 MBC경남이 함께하는 제3회 벚꽃마라톤대회"),
    ("성남 런 페스티벌(예정)", "성남 런 페스티벌"),
    ("희망드림 제24회 새벽강변 국제마라톤", "제24회 희망드림 새벽강변 국제마라톤대회"),
    ("제2회 입춘대길 춘천소양강마라톤", "제2회 입춘대길(入春大吉) 춘천 소양강마라톤대회"),
])
def test_title_allows_descriptors_but_preserves_edition_and_season(db, official):
    text = "대회명 " + official + " 대회일시 2027.4.3 대회장소 한빛공원"
    race = dict(title=db, raceDate="2027-04-03", location="한빛공원")
    assert enrich._matches_event(text, race)
    assert not enrich._matches_event(text.replace("대회명 ", "대회명 2026 "), race)
    assert not enrich._matches_event(text, dict(race, title=db + " Fall"))
    if "제" in db:
        assert not enrich._matches_event(text, dict(race, title=db.replace("제", "제9")))


@pytest.mark.parametrize("venue,expected", [
    ("장소 서울 수서역 6번 출구 광장", "서울 수서역 6번 출구 광장"),
    ("행사장소 시내 코스 일원\n집결장소 : 한빛공설운동장", "한빛공설운동장"),
    ("집결장소\n풀코스: 광화문광장(예정)\n10km코스: 잠실종합운동장(예정)",
     "풀코스: 광화문광장(예정) / 10km코스: 잠실종합운동장(예정)"),
])
def test_venue_is_an_observation_only_from_identified_edition(venue, expected, monkeypatch):
    from unittest.mock import MagicMock
    race = dict(title="제6회 산악울트라", raceDate="2027-04-17", location="수서역 7번 출구",
                slug="ultra", identity="token", officialUrl="https://club.example/", missing=["schedule"])
    page = MagicMock(url=race["officialUrl"])
    page.eval_on_selector_all.return_value = []
    monkeypatch.setattr(enrich, "_goto", lambda *args: None)
    source = "대회명 제6회 산악울트라\n대회일시 2027.4.17\n" + venue + "\n참가종목 10km"
    page.inner_text.return_value = source
    payload, _ = enrich.enrich_race(page, race, {})
    assert payload["location"] == expected
    for different in ("제5회 산악울트라", "제6회 바다울트라"):
        page.inner_text.return_value = source.replace(race["title"], different)
        assert enrich.enrich_race(page, race, {}) == ({}, {})
    page.inner_text.return_value = source.replace("4.17", "4.18")
    assert enrich.enrich_race(page, race, {}) == ({}, {})


def test_day_inside_a_period_needs_a_start_on_that_day_and_same_season():
    race = dict(title="장수트레일레이스 Spring 노스페이스", location="장수종합경기장", raceDate="2027-04-03")
    guide = ("2027 장수트레일레이스 Spring with 노스페이스 DATE 2027. 4. 2(금) – 4. 4(일) "
             "VENUE 장수종합경기장 REGISTRATION 2026.12.2 SCHEDULE 4.2 FRI 등록 4.3 SAT 07:00 JTR 70 출발 4.4 SUN 시상")
    assert enrich._matches_event(guide, race)
    assert not enrich._matches_event(guide.replace("출발", "등록"), race)
    assert not enrich._matches_event(guide.replace("4.3 SAT", "4.4 SUN"), race)
    assert not enrich._matches_event(guide.replace("Spring", "Fall"), race)
    assert not enrich._matches_event(guide.replace("2027. 4.", "2026. 4."), race)
    assert not enrich._matches_event(guide, dict(race, raceDate="2027-04-02"))


def test_venue_change_uses_updated_identity_for_images_and_collection_report(monkeypatch):
    from unittest.mock import MagicMock
    race = dict(title="한빛", identity="old", slug="light", id=4, officialUrl="https://club.example/", missing=["course_images"])
    monkeypatch.setattr(enrich, "sync_playwright", MagicMock())
    monkeypatch.setattr(enrich.config, "require_llm_key", lambda: "test")
    monkeypatch.setattr(enrich.config, "ADMIN_SECRET", "test")
    monkeypatch.setattr(enrich, "fetch_targets", lambda *_: [race])
    payload = {"identity": "old", "detailUrl": race["officialUrl"], "location": "공원 동문"}
    monkeypatch.setattr(enrich, "enrich_race", lambda *_: (payload.copy(), {"course": [("m", b"m", "image/png")]}))
    tokens = []
    def post(_, data):
        tokens.append(data["identity"])
        return {"identity": "new", "changed": ["location"]}
    monkeypatch.setattr(enrich, "_patch", post)
    monkeypatch.setattr(enrich, "_upload_course_images", lambda slug, files, kind, proof: tokens.append(proof["identity"]))
    assert enrich.run()["filled"] == 1
    assert tokens == ["old", "new", "new"]


@pytest.mark.parametrize("text,reason", [
    ("대회명 한빛마라톤 대회일시 2026.2.14 장소 한빛공원", "PREVIOUS_EDITION"),
    ("대회명 한빛마라톤 대회일시 2027.2.13 장소 한빛공원", "DATE_MISMATCH"),
    ("대회명 한빛마라톤 대회일시 2027.2.14", "VENUE_MISSING"),
    ("대회명 제29회 한빛마라톤 대회일시 2027.2.14 장소 한빛공원", "EDITION_MISMATCH"),
    ("대회명 강변마라톤 대회일시 2027.2.14 장소 한빛공원", "TITLE_MISMATCH"),
    ("대회명 한빛마라톤 장소 한빛공원", "DATE_MISSING"),
    ("홈 페이지", "MENU_DISCOVERY_FAILED"),
    ("", "PAGE_EMPTY"),
])
def test_collection_reports_specific_edition_evidence(monkeypatch, text, reason):
    from unittest.mock import MagicMock
    race = dict(title="한빛마라톤", raceDate="2027-02-14", location="한빛공원", slug="light",
                identity="token", officialUrl="https://club.example/", missing=["schedule"])
    if reason == "EDITION_MISMATCH":
        race["title"] = "제30회 한빛마라톤"
    page = MagicMock(url=race["officialUrl"])
    page.eval_on_selector_all.return_value = []
    page.inner_text.return_value = text
    monkeypatch.setattr(enrich, "_goto", lambda *args: None)
    assert enrich.enrich_race(page, race, {}) == ({}, {})
    assert enrich.field_results(race, {}, {}, {}) == {"schedule": reason}
    log = MagicMock()
    monkeypatch.setattr(enrich, "_patch", log)
    enrich.record_result(race, {}, {"schedule": reason})
    last = log.call_args.args[1]["trace"][-1]
    assert last["url"] == page.url and last["reason"] == reason
    assert last["length"] == len(text)


def test_fail_closed_on_http_error_instead_of_harvesting_previous_document(monkeypatch):
    from unittest.mock import MagicMock
    race = dict(title="한빛마라톤", raceDate="2027-02-14", location="한빛공원", slug="light",
                identity="token", officialUrl="https://club.example/", missing=["schedule"])
    page = MagicMock(url=race["officialUrl"])
    page.goto.return_value.status = 403
    page.eval_on_selector_all.return_value = []
    page.inner_text.return_value = "대회명 한빛마라톤 대회일시 2027.2.14 장소 한빛공원"
    assert enrich.enrich_race(page, race, {}) == ({}, {})
    assert race["_trace"][-1]["status"] == 403
    assert race["_report"]["schedule"] == "PAGE_LOAD_FAILED"


@pytest.mark.parametrize("parent,child,same", [
    ("https://경포마라톤.com", "http://www.xn--289av7rnxbd06bmrc.com/guide", True),
    ("https://경포마라톤.com", "https://example.com/경포마라톤.com", False),
    ("https://run.example/comp/123", "https://run.example/comp/123/guide", True),
    ("https://run.example/comp/123", "https://run.example/comp/1230/guide", False),
    ("https://run.example/competitions/a1", "https://run.example/competitions/b2", False),
    ("https://run.example/?csno=001", "https://run.example/?csno=002", False),
    ("https://run.example/?csno=001", "https://run.example/?csno=001&csno=002", False),
])
def test_organizer_scope_uses_canonical_host_and_same_event_identifier(parent, child, same):
    assert enrich._related_page(parent, child) is same


@pytest.mark.parametrize("body,expected", [
    ("대회장소 한강공원 물빛광장 규모 약 3,000명 참가비", "한강공원 물빛광장"),
    ("장소: 의림지박물관 대회요강 대회장소 제천시 의림지박물관 대회출발시간 오전 11시", "제천시 의림지박물관"),
    ("대회장소 부산 오시리아 일원 종목 5km 컷오프 장소 및 시간 컷오프 장소 번호", "부산 오시리아 일원"),
    ("집결장소 서대문형무소역사관 집결과 출발 06:00 집결", "서대문형무소역사관"),
    ("행사장 정읍체육트레이닝센터 접수기간 2026년 11월 17일", "정읍체육트레이닝센터"),
    ("대회장소 집결지 · 도착지부산 다대포해수욕장 일원 카카오톡 문의", "부산 다대포해수욕장 일원"),
    ("대회장소 안양천 해마루축구장 오목교 아래 해마루축구장에서 출발합니다. 대회종목 5km", "안양천 해마루축구장"),
    ("장소 국립창원대학교 일원 (대운동장) 참가종목 10km 장소 국립창원대학교 대운동장 접수", "국립창원대학교 대운동장"),
    ("집결장소 한빛공원 남문 참가자 100명 집결장소 한빛공원 북문 참가자 100명", ""),
    ("집결지 엘리트 마스터즈 2027 대회개요", ""),
    ("대회장소 안내 셔틀버스 교통안내", ""),
])
def test_meeting_point_separates_headings_from_details(body, expected):
    from crawler.identity import meeting_point
    assert meeting_point(body) == expected


@pytest.mark.parametrize("title,heading", [
    ("제19회 제천알몸마라톤", "19회 제천알몸마라톤대회 일시:"),
    ("희망드림 제24회 동계 국제마라톤대회", "대회명 ‘희망드림’ 제24회 동계 국제마라톤대회 일시"),
    ("희망드림 제24회 새벽강변 국제마라톤", "대회명 제24회 희망드림 새벽강변 국제마라톤대회"),
    ("2027성주참외전국마라톤", "2027 성주 참외 마라톤 대회 대회요강 대회개요 대 회 일 시"),
    ("제18회 성지순례222 울트라마라톤", "제18회 성지순례 222 울트라마라톤대회 모집요강 RECRUITMENT GUIDE 일시"),
    ("국립창원대&MBC경남 제3회 벚꽃마라톤", "국립창원대와 MBC경남이 함께하는 제3회 벚꽃마라톤대회 일시"),
])
def test_only_a_dated_heading_can_authorize_a_new_venue(title, heading):
    from crawler.identity import check
    race = dict(title=title, location="옛 광장", raceDate="2027-01-10")
    def observe(h, d="2027.1.10"):
        return check(f"{h} {d} (일) 장소 새 공원 참가비", race, allow_update=True)
    assert observe(heading) == ("MATCHED", "새 공원")
    assert observe(heading, "2026.1.10")[0] != "MATCHED"
    assert observe("메뉴 " + title + " 대회명 다른 대회 대회일시")[0] != "MATCHED"
    assert observe("메뉴 " + title + " 로그인 후 참가신청 접수기간")[0] != "MATCHED"
    if "2027" in heading:
        assert observe(heading.replace("2027", "2026"))[0] != "MATCHED"


def test_won_prefix_in_a_course_table_never_uses_discount_or_merchandise_prices():
    table = "참가 종목 5km(₩45,000) 10km(₩50,000) 주최 러닝협회"
    assert enrich._guide_courses(table, []) == [
        {"name": "5km", "fee": 45000}, {"name": "10km", "fee": 50000}
    ]
    assert enrich._guide_courses("티셔츠 10km(₩10,000) 환불", []) == []
    assert enrich._guide_courses("참가 종목 5km(₩25,000) 5km(₩15,000)", []) == []
    assert enrich._guide_courses("군민 할인 참가 종목 5km(₩15,000)", []) == []


@pytest.mark.parametrize("text,expected", [
    ("대회 당일 교통 혼잡 안내행사 당일 대회장 주변 혼잡이 예상되므로 가급적 대중교통을 이용해 주세요.", ""),
    ("대회장 찾아가기 시상안내 일시 2027.03.14 장 소 성주별고을체육공원 종 목 10km 대회장 집합장소에서 탈의실 이용", "성주별고을체육공원"),
    ("집결지 부천시청 대회장소 부천중앙공원 ~ 심곡천 일원 시상식은 오전 10시부터 집결지 무대에서 열릴 계획이며, 당일 참가자", "부천시청"),
    ("대회장소 춘천 주차장(행사장)강원도 신샘밭로 860 대회코스 5km 대회장소 춘천 주차장(행사장) 강원도 신샘밭로 860 (천전리 15-3) · 출발 및 도착 대중교통", "춘천 주차장(행사장) 강원도 신샘밭로 860"),
    ("대회장소 부산 해변 🏃‍♂️ 참가자", "부산 해변"),
    ("대회장소 한빛공원 남문 대회장소 한빛공원 남문 7번 입구", ""),
])
def test_do_not_turn_directions_or_award_notices_into_venues(text, expected):
    from crawler.identity import meeting_point
    assert meeting_point(text) == expected


def test_combined_datetime_and_venue_heading_beats_menu_text():
    from crawler.identity import check
    race = dict(title="2027 대구마라톤", raceDate="2027-02-28", location="국채보상운동기념공원")
    source = "대회연혁 집결지 엘리트 마스터즈 2027대구마라톤 마스터즈 일시/장소 2027. 2. 28.(일) 08:00 국채보상공원 및 시내 일원 종목 풀코스"
    assert check(source, race, allow_update=True) == ("MATCHED", "국채보상공원 및 시내 일원")
    for other in (source.replace("28.", "27."), source.replace("일시/장소", "접수기간"),
                  source.replace("국채보상공원 및 시내 일원", "미정")):
        assert check(other, race, allow_update=True)[0] != "MATCHED"


def test_shared_races_menu_is_not_part_of_the_spring_race_name():
    from crawler.navigation import series_links
    links = [
        dict(text="코스", href="/a", sections=["JANGSU TRAIL RACE", "RACES"]),
        dict(text="코스", href="/b", sections=["COOL VALLEY TRAIL RACE", "RACES"]),
    ]
    assert series_links(links, "장수트레일레이스 Spring 노스페이스") == links[:1]
    assert series_links(links, "쿨밸리트레일레이스 2027") == links[1:]


def test_only_public_guides_are_candidates_for_price_lookup(monkeypatch):
    from unittest.mock import MagicMock
    page = MagicMock(url="https://club.example/overview")
    page.eval_on_selector_all.return_value = [
        {"text": label, "href": "https://club.example/" + path}
        for label, path in [("참가접수", "apply"), ("참가신청 안내", "guide"),
                            ("신청 확인", "entrysearch"), ("환불신청", "apply/refund"),
                            ("개인신청", "apply/individual"), ("접수정보수정", "modify"),
                            ("단체신청", "group"), ("회원가입", "register/user"),
                            ("단체대항전 참가신청", "bbs/board.php?bo_table=appb_group"),
                            ("참가신청", "main.php?link=event&einc=eapp&csno=01")]
    ]
    race = {"title": "한빛마라톤", "raceDate": "2027-02-28"}
    candidates = enrich._candidate_links(page, {"fee"}, page.url, race, specific=True)
    assert candidates == ["https://club.example/guide", "https://club.example/apply"]


@pytest.mark.parametrize("text", [
    "한빛마라톤 접수마감 2027.01.10 장소 한빛공원",
    "한빛마라톤 참가연령 2027.01.10 이전 출생 장소 한빛공원",
    "한빛마라톤 Ticket Open 2027.01.10 장소 한빛공원",
    "한빛마라톤 접수 일시 2027.01.10 장소 한빛공원",
    "2026 한빛마라톤 대회일시 2027.01.10 장소 한빛공원",
    "대회명 2026 한빛마라톤 대회일시 2027.01.10 장소 한빛공원",
])
def test_date_must_be_a_race_date_of_the_same_edition(text):
    race = dict(title="2027 한빛마라톤", raceDate="2027-01-10", location="한빛공원")
    assert not enrich._matches_event(text, race)


def test_large_site_decorations_never_consume_map_or_gift_budget(monkeypatch):
    from types import SimpleNamespace
    page = SimpleNamespace(url="https://race.example/course")
    paths = ["logo.png", "logo-mark.webp?v=2", "logonoblurun.png", "sub_main1.jpg",
             "icon-course-v16.png", "icon-souvenir.png", "2027-top.png", "sub-hero-winter.webp", "app_btn_01.jpg", "cloud.svg",
             "main_bg_sub.webp", "songdo-headline.webp", "songdo-slogan-background.webp",
             "10km-course.png", "map-topographic.jpg"]
    images = [dict(src="/img/" + path, w=840, h=530, meta="코스 안내") for path in paths]
    monkeypatch.setattr(enrich, "image_candidates", lambda page: images)
    calls = []
    monkeypatch.setattr(enrich, "_download_image", lambda url, ref: calls.append(url))
    enrich._classify_images(page, {}, {"course_images"}, {"downloads": {}}, {})
    assert sorted(calls) == ["https://race.example/img/" + path for path in paths[-2:]]


def test_race_materials_are_not_gifts_in_guide_fee_options_or_text():
    from types import SimpleNamespace
    gifts = ["참가번호표", "기록칩", "배번호", "추첨 상품", "생수", "완주기념품", "완주서예작품", "완주메달"]
    row = enrich.guides.Entry(distance="10K", price=45000, general=True, option="기본", gifts=gifts, cutoff=None)
    guide = SimpleNamespace(entries=[row], start=None, gathering=None)
    rows = enrich.guides.prices(guide)
    result = {}
    enrich.guides.add_details(result, guide, rows, {"giveaways"})
    expected = ["완주서예작품", "완주메달"]
    assert rows[0]["feeOptions"][0]["giveaways"] == expected
    assert result["giveaways"] == expected
    assert enrich._guide_gifts("참가자 지급품", gifts) == expected
    assert enrich._validate_giveaways(gifts, None) == expected


@pytest.mark.parametrize("rest,provisional", [
    ("(토) 예정 오전 7시 집결 · 오전 8시 출발 대회장소 한빛공원", True),
    (" (예정) 대회장소 한빛공원", True),
    ("(토) 08:00 출발 예정 대회장소 한빛공원", False),
    ("(토) 대회장소 한빛공원(예정)", False),
])
def test_provisional_date_is_distinct_from_venue_or_wave(rest, provisional, monkeypatch):
    from unittest.mock import MagicMock
    race = dict(title="제2회 한빛마라톤", raceDate="2027-04-10", location="한빛공원", slug="light",
                identity="token", officialUrl="https://club.example/", missing=["schedule"])
    page = MagicMock(url=race["officialUrl"])
    page.eval_on_selector_all.return_value = []
    page.inner_text.return_value = "대회명 제2회 한빛마라톤 대회일시 2027년 4월 10일" + rest
    monkeypatch.setattr(enrich, "_goto", lambda *args: 200)
    payload, _ = enrich.enrich_race(page, race, {})
    assert payload.get("identity") == "token"
    assert bool(payload.get("provisionalDate")) is provisional
    if provisional:
        assert race["_report"]["schedule"] == "PROVISIONAL_DATE"
        assert "예정" in race["_trace"][-1]["evidence"]


def test_exhausted_link_budget_records_one_failure_and_keeps_verified_guide(monkeypatch):
    from unittest.mock import MagicMock
    race = dict(title="한빛마라톤", raceDate="2027-04-10", location="한빛공원", slug="light",
                identity="token", officialUrl="https://club.example/", missing=["course_images"])
    page = MagicMock(url=race["officialUrl"])
    page.inner_text.return_value = "대회명 한빛마라톤 일시 2027년 4월 10일 장소 한빛공원"
    page.eval_on_selector_all.return_value = [{"text": "코스", "href": page.url + str(i)} for i in range(3)]
    goto = MagicMock(side_effect=[200, TimeoutError("대회 탐색 한도 초과")])
    monkeypatch.setattr(enrich, "_goto", goto)
    monkeypatch.setattr(enrich, "_classify_images", MagicMock())
    payload, downloads = enrich.enrich_race(page, race, {})
    assert not downloads and payload["detailUrl"] == race["officialUrl"]
    assert goto.call_count == 2
    assert [t["reason"] for t in race["_trace"]] == ["MATCHED", "NAVIGATION_LIMIT"]
    assert enrich.field_results(race, payload, {}, {}) == {"course_images": "NAVIGATION_LIMIT"}


@pytest.mark.parametrize("title,expected", [
    ("2026 한빛마라톤 대회 개최 취소", False),
    ("2027 달빛마라톤 대회 개최 취소", False),
    ("대회 취소 신청", False),
    ("대회 개최 취소 안내", False),
    ("2027 한빛마라톤 대회 개최 취소", True),
])
def test_shared_notice_board_cannot_cancel_another_race(monkeypatch, title, expected):
    from unittest.mock import MagicMock
    root = "https://club.example/"
    race = dict(title="2027 한빛마라톤", raceDate="2027-04-10", location="한빛공원", slug="light",
                identity="token", officialUrl=root, missing=["giveaways"])
    page = MagicMock(spec=enrich.Page)
    page.url = root
    page.frames = []
    page.evaluate.return_value = []
    page.eval_on_selector_all.return_value = [{"text": title, "href": root + "notice/5"}]
    page.inner_text.side_effect = lambda *_: (
        "대회명 2027 한빛마라톤 일시 2027.4.10 장소 한빛공원" if page.url == root else title + "\n전액 환불 안내")
    monkeypatch.setattr(enrich, "_goto", lambda p, u, s: setattr(p, "url", u))
    monkeypatch.setattr(enrich, "_candidate_links", lambda *args, **kwargs: [])
    monkeypatch.setattr(enrich, "_harvest", lambda p,r,m,s,c: s["payload"].update(giveaways=["메달"]))
    result, files = enrich.enrich_race(page, race, {})
    assert ("cancellation" in result) is expected
    assert ("giveaways" in result) is not expected
    if expected:
        assert race["_trace"][-1]["reason"] == "CANCELLATION_REVIEW"
        assert result["noticeUrl"] == root + "notice/5" and not files


def test_report_keeps_price_conflict_even_if_course_name_was_saved():
    race = {"missing": ["distances"], "_report": {"distances": "FEE_CONFLICT"}}
    assert enrich.field_results(race, {"distances": [{"name": "90km"}]}, {}, {
        "changed": ["distances"], "pending": ["organizer_notices"],
    }) == {"distances": "FEE_CONFLICT", "organizer_notices": "PENDING_REVIEW"}


@pytest.mark.parametrize("text", [
    "기념품 안내 완주메달 미지급", "지급물품 배번호 완주메달은 제공하지 않습니다",
    "기념품 완주메달 별도 구매", "기념품 안내 완주메달 디자인 공모전",
    "시상 및 경품 안내 참가자 기념품 추첨 완주메달", "기념품 안내 기능성 티셔츠 유료 판매",
    "10km 한정 지급품 완주메달", "기념품(기록칩,번호표,티셔츠) 추첨 지급",
])
def test_do_not_infer_souvenirs_from_exclusions_sales_or_prizes(text):
    assert not enrich._guide_gifts(text, [])


def test_cancellation_report_keeps_title_and_notice_source_without_posting_twice(monkeypatch):
    from unittest.mock import MagicMock
    race = {"identity": "token", "officialUrl": "https://club.example/"}
    data = dict(detailUrl="https://club.example/info", noticeUrl=race["officialUrl"],
                cancellation="제12회 한빛마라톤 대회 개최 취소")
    submit = MagicMock()
    monkeypatch.setattr(enrich, "_patch", submit)
    enrich.record_result(race, data, {"status": "PENDING_REVIEW"})
    result = submit.call_args.args[1]
    assert result.get("notice") == data["cancellation"]
    assert result["sources"] == [data["noticeUrl"], data["detailUrl"]]
    assert "cancellation" not in result and "report" in result


@pytest.mark.parametrize("src,alt,width,height,field,allowed", [
    ("cover.jpg", "", 0, 0, "fee", False),
    ("logo.png", "대회 로고", 500, 240, "distances", False),
    ("small.gif", "", 240, 129, "giveaways", False),
    ("route.png", "코스 이미지", 2160, 4040, "fee", False),
    ("items.jpg", "참가 기념품", 1080, 3169, "distances", False),
    ("items.jpg", "참가 기념품", 1080, 3169, "giveaways", True),
    ("notice.jpg", "대회요강", 920, 2300, "fee", True),
])
def test_field_vision_only_uses_loaded_relevant_material(monkeypatch, src, alt, width, height, field, allowed):
    from unittest.mock import MagicMock
    poster = MagicMock()
    poster.evaluate.return_value = [src, alt, width, height]
    poster.screenshot.return_value = b"public announcement"
    read = MagicMock(return_value="official text")
    monkeypatch.setattr(enrich, "_pick_image_el", lambda *_: poster)
    monkeypatch.setattr(enrich, "extract_poster", read)
    result = enrich._vision_fallback(MagicMock(spec=enrich.Page), field, {})
    assert poster.screenshot.called == allowed
    assert read.called == allowed
    assert result == ("official text" if allowed else None)


def test_read_course_aliases_without_losing_either_the_option_or_eligibility():
    from crawler import guides
    entries = [
        guides.Entry(distance=distance, option=option, price=price, general=True, cutoff=None, gifts=[])
        for distance, option, price in [
            ("하프 21.0975km", "일반", 60000), ("하프 21.0975km", "마니아", 50000),
            ("10km 개인", "일반", 50000), ("10km 개인", "마니아", 40000),
            ("10km 커플", "일반, 2인 1팀, 1인당 참가비", 50000),
            ("풀코스(42.195km)", "일반", 80000),
        ]
    ]
    guide = guides.Guide(title=None, date=None, venue=None, start=None, gathering=None, entries=entries)
    rows = {r["name"]: r for r in guides.prices(guide)}
    assert {k: r.get("fee") for k, r in rows.items()} == {
        "21.0975km": 60000, "10km": 50000, "42.195km": 80000,
    }
    assert len(rows["10km"]["feeOptions"]) == 3
    couple = next(v for v in rows["10km"]["feeOptions"] if "커플" in v["name"])
    assert "1인당" in couple["name"] and not couple["general"]
    assert guides.distance("하프 10km") != "21.0975km"


@pytest.mark.parametrize("line,expected", [
    ("개인 참가안내 4개 종목 풀 · 30km · 10km · 5km 풀·30km 50,000원 / 10km 45,000원 / 5km 35,000원",
     {"42.195km": 50000, "30km": 50000, "10km": 45000, "5km": 35000}),
    ("참가비 50,000원 (10km, 5km 동일) 단체 시상금 100,000원", {"10km": 50000, "5km": 50000}),
    ("참가비 50,000원 10km · 5km 동일 계좌번호", {"10km": 50000, "5km": 50000}),
    ("개인 참가안내 2개 종목 10km · 5km 3만원 / 4만원", {}),
    ("시상품 10km · 5km 50,000원 / 완주상", {}),
    ("참가비 군민 할인 25,000원 (10km, 5km 동일)", {}),
])
def test_only_explicit_multi_course_amounts_are_shared(line, expected):
    rows = enrich._guide_courses(line, [])
    assert {enrich._course_key(r["name"]): r["fee"] for r in rows if "fee" in r} == expected


def test_named_distance_keeps_one_price_without_inventing_an_extra_course():
    text = "10km 운수대통 / 5km 입춘대길 참가비 50,000원 (10km, 5km 동일) 1위 150,000원"
    courses = [{"name": "10km 운수대통"}, {"name": "5km 입춘대길"}]
    assert enrich._guide_courses(text, courses) == [
        {"name": "10km 운수대통", "fee": 50000}, {"name": "5km 입춘대길", "fee": 50000},
    ]
    price = "참가비 10km: 40,000원"
    rows = enrich._guide_courses(price, [{"name": "10km"}, {"name": "10km 단체"}])
    assert rows == [{"name": "10km", "fee": 40000}, {"name": "10km 단체"}]


def test_full_and_half_in_the_event_card_remain_separate_without_claiming_a_from_price():
    text = "2027 고구려마라톤 Full / 32K / Half | 10K 50,000 원~"
    items = [{"name": name} for name in ["Full", "32K", "Half", "10K"]]
    accepted = enrich._validate_distances([*items, {"name": "Half price"}], text)
    assert enrich._guide_courses(text, accepted) == items
    assert not enrich._validate_distances([{"name": "Full"}], "다른 대회의 10km 안내")


@pytest.mark.parametrize("text", [
    "대회안내 DDC50 DDC20 · 기념품 KRW 90,000",
    "종목 참가비 출발 시간 ※ 시상 DDC50 KRW 190,000",
    "종목 단체전(1팀-10인), 개인전 참가비 팀당 30,000원",
    "종목 단체전(1팀-10인), 개인전 참가비 1인 30,000원 단체 참가비 팀당 200,000원",
    "개인전 시상금 1인 30,000원 · 단체전",
])
def test_unverified_category_and_team_prices_do_not_leak_into_public_fees(text):
    assert enrich._guide_courses(text, []) == []


@pytest.mark.parametrize("kind,edition_year,is_bib,allowed", [
    ("course", 2026, False, False),
    ("giveaway", 2024, False, False),
    ("course", 2027, True, False),
    ("course", 2027, False, True),
    ("course", None, False, True),
    ("giveaway", 2027, False, True),
])
def test_visible_image_year_and_bib_beat_route_shape_and_filename(monkeypatch, kind, edition_year, is_bib, allowed):
    from unittest.mock import MagicMock
    from crawler import extraction_api
    page = MagicMock(url="https://club.example/event")
    race = {"title": "새해마라톤", "identity": "edition", "raceDate": "2027-04-12"}
    image = {"src": "/assets/20240113211606/course.jpg", "w": 1100, "h": 600, "meta": "코스 안내"}
    monkeypatch.setattr(enrich, "image_candidates", lambda _: [image])
    monkeypatch.setattr(enrich, "_page_image", lambda *_: ("map.jpg", b"map", "image/jpeg"))
    monkeypatch.setattr(extraction_api, "_review_preview", lambda img: img)
    monkeypatch.setattr(extraction_api, "_extract", lambda prompt, schema, image: schema(
        kind=kind, has_map=kind == "course", has_route=kind == "course",
        edition_year=edition_year, is_bib=is_bib,
    ))
    state = {"downloads": {}}
    enrich._classify_images(page, race, {kind + "_images"}, state, {})
    assert bool(state["downloads"].get(kind)) == allowed


def test_official_http_403_uses_same_public_https_guide_once_before_giving_up(monkeypatch):
    from unittest.mock import MagicMock

    original = "http://race.example/event?race_id=26"
    secure = "https://race.example/event?race_id=26"
    race = dict(title="2026 코리아 시즌 레이스", raceDate="2026-12-26", slug="season",
                officialUrl=original, identity="token", missing=["distances", "location"])
    page = MagicMock(url="about:blank")
    calls = []

    def visit(page, url, slug):
        page.url = url
        calls.append(url)
        page.inner_text.return_value = "2026 코리아 시즌 레이스 대회 개최 취소 안내" if url == secure else "Forbidden"
        return 200 if url == secure else 403

    monkeypatch.setattr(enrich, "_goto", visit)
    payload, images = enrich.enrich_race(page, race, {})
    assert calls == [original, secure]
    assert payload == dict(identity="token", detailUrl=secure, noticeUrl=secure,
                           cancellation="2026 코리아 시즌 레이스 대회 개최 취소 안내")
    assert race["officialUrl"] == original and not images
    assert [(t["status"], t["reason"]) for t in race["_trace"]] == [
        (403, "PAGE_LOAD_FAILED"), (200, "CANCELLATION_REVIEW")]


@pytest.mark.parametrize("first,final,expected_calls", [
    (404, "http://race.example/", 1),
    (403, "https://race.example/", 1),
    (403, "http://race.example:8080/", 1),
    (403, "http://runner@race.example/", 1),
    (403, "http://other.example/", 1),
    (403, "http://race.example/other", 1),
    (403, "http://race.example/", 2),
])
def test_official_http_error_pages_are_never_evidence(monkeypatch, first, final, expected_calls):
    from unittest.mock import MagicMock

    race = dict(title="2026 코리아 시즌 레이스", raceDate="2026-12-26", slug="season",
                officialUrl="http://race.example", identity="token", missing=["distances"])
    page = MagicMock()
    calls = []

    def visit(page, url, slug):
        calls.append(url)
        page.url = final if len(calls) == 1 else url
        page.inner_text.return_value = "2026 코리아 시즌 레이스 대회 개최 취소 안내"
        return first if len(calls) == 1 else 403

    monkeypatch.setattr(enrich, "_goto", visit)
    payload, images = enrich.enrich_race(page, race, {})
    assert not payload and not images
    assert race["_report"] == {"distances": "PAGE_LOAD_FAILED"}
    assert len(calls) == len(race["_trace"]) == expected_calls
    assert all(item["reason"] == "PAGE_LOAD_FAILED" for item in race["_trace"])


def test_adjacent_city_menus_do_not_hide_the_exact_labeled_edition():
    from crawler.identity import check

    race = dict(title="2027 KOREA 50K DDC(동두천)", raceDate="2027-04-24", location="동두천 광장")
    guide = ("대회 일정 RACE DATE 2027. 4. 24(토) 접수 일정 REGISTRATION PERIOD 2026. 12. 17 "
             "대회장 RACE VENUE 보산역 한미우호의광장 Bosan Station "
             "KOREA 50K동두천 | DDC춘천 | CC백야드 | BackyardSTORE")
    def match(text, title="DDC 대회 안내 I DDC INFO"):
        return check(text, race, allow_update=True, heading=title)
    assert match(guide) == ("MATCHED", "보산역 한미우호의광장")
    assert match(guide, "CC 대회 안내 I CC INFO")[0] != "MATCHED"
    assert match(guide.replace("DDC춘천", "DDCX춘천"))[0] != "MATCHED"
    assert match(guide.replace("동두천", "강릉"))[0] != "MATCHED"
    assert match(guide.replace("2027. 4. 24", "2026. 4. 24"))[0] != "MATCHED"


def test_shared_competition_needs_an_existing_place_on_the_listing_or_detail():
    race = {"title": "런텐 세종 전국 10K 대회", "raceDate": "2027-02-27", "location": "세종마루공원 밑 금강변 인근"}
    guide = "JUST RUN10 세종 상반기 일시 2027년 2월 27일 장소 세종마루공원 밑 금강변 인근 참가 종목 10km"
    card = "JUST RUN10 세종 상반기 종목 10km 일정 2027. 2. 27 장소 금강 러닝성지"
    check = enrich.identity.check
    assert check(guide, race, card=card, allow_update=True) == ("MATCHED", "")
    assert check(guide, dict(race, location="순천역"), card=card, allow_update=True)[0] != "MATCHED"
    for other in [card.replace("세종", "공주"), card.replace("10km", "15km"), card.replace("27 장소", "28 장소")]:
        assert check(guide, race, card=other, allow_update=True)[0] != "MATCHED"


def test_campus_short_name_is_limited_to_the_same_named_region_and_institution():
    data = dict(title="2027 송도 이봉주마라톤", raceDate="2027-04-18", location="인천대학교 송도캠퍼스")
    guide = "대회명 2027 송도 이봉주마라톤 대회일시 2027.4.18(일) 08:00 대회장소 인천대학교 대회종목 HALF, 10KM"
    check = enrich.identity.check
    assert check(guide, data) == ("MATCHED", "")
    for name in ["인천대학교 제물포캠퍼스", "인천대학교 송도캠퍼스 정문", "인하대학교 송도캠퍼스"]:
        assert check(guide, dict(data, location=name))[0] != "MATCHED"
    for variant in [guide.replace("인천대학교", "인천대학교 제물포캠퍼스"),
                    guide.replace("송도", "강릉"), guide.replace("4.18", "4.17")]:
        assert check(variant, data)[0] != "MATCHED"


def test_nationwide_challenge_uses_start_of_the_current_period_and_linked_organizer_faq():
    root = ("모집일 2026. 12. 8(화) JANUARY 2027 3주, 한눈에 1월 4일 월요일에 시작해 24일 일요일 "
            "07시 전국 동시 출발로 끝납니다. 1주차 마감 자정까지 기록 인증")
    faq = "1500K 돌파 팀 마라톤 FAQ 트레드밀 기록도 인정되나요"
    race = {"location": "전국", "raceDate": "2027-01-04", "title": "2027 네버스탑 1500K 돌파 팀 마라톤"}
    period = enrich.identity.linked_virtual_period
    assert period(root, faq, race)
    assert not period(root, faq.replace("1500", "1000"), race)
    assert not period(root.replace("2027", "2026"), faq, race)
    assert not period(root.replace("4일 월", "5일 화"), faq, race)
    assert not period(root, faq, dict(race, location="서울역"))
    assert not period(root.replace("기록 인증", "운영 안내"), faq, race)


def test_missing_edition_corroboration_cannot_discard_a_different_season():
    from types import SimpleNamespace
    from crawler import identity

    race = dict(title="제4회 2027 한빛봄꽃레이스", raceDate="2027-04-04", location="한빛강변공원")
    guide = SimpleNamespace(title="2027 한빛봄꽃레이스 Spring Flower Race", date=race["raceDate"], venue=race["location"])
    assert identity.corroborates_edition(guide, race)
    for subtitle in ("Fall", "Autumn Trail", "SPRING & WINTER", "Summer Run"):
        guide.title = "2027 한빛봄꽃레이스 " + subtitle
        assert not identity.corroborates_edition(guide, race)
