"""Regression tests start with the API's officialUrl, never a known guide URL."""
import json
from urllib.parse import unquote, urlsplit

import pytest
import requests

from crawler.tests.identity_replay import FIXTURES, RACES, PAGES, Replay, replay_browser


@pytest.fixture(scope="module")
def archive():
    with replay_browser() as browser:
        yield browser


@pytest.fixture
def session(archive, pytestconfig):
    return Replay(*archive, live=pytestconfig.getoption("--live-ai"))


def assert_local(session):
    first = requests.Request("GET", session.race["officialUrl"]).prepare().url
    assert session.pages[0] == first
    assert not session.missing
    assert any("sha256" in PAGES[u] for u in session.pages)


def test_315_reads_frame_menu_before_selecting_summary(session):
    payload, _ = session.crawl(754)
    assert payload["detailUrl"].endswith("/marathon34/information_synopsis_summary.php"), session.race
    assert any(u.endswith("/marathon34/main.php") for u in session.pages)
    assert payload["detailUrl"] in session.links
    assert_local(session)


def test_shared_calendar_only_cancels_the_same_confirmed_detail(session):
    payload, images = session.crawl(462)
    assert payload["detailUrl"].endswith("wma=338")
    assert payload["noticeUrl"] == session.pages[0]
    assert payload["cancellation"] == "광주 무등산트레일<대회취소>"
    assert set(payload) == {"identity", "detailUrl", "noticeUrl", "cancellation"}
    assert not images and not session.calls
    assert_local(session)

    sibling = Replay(session.browser, session.files, live=session.live)
    data, _ = sibling.crawl(559)
    assert "cancellation" not in data
    assert data["detailUrl"].endswith("wma=339")
    assert data["location"] == "대구시 남구 구민체육공원 강당골입구"
    assert_local(sibling)


def test_calendar_follows_only_same_csno_to_guide(session):
    payload, _ = session.crawl(765)
    path = [u for u in session.pages if "csno=" in u]
    assert len(path) == 2 and "link=csno" in path[0] and "link=docview" in path[1], session.pages
    assert all("csno=0317084044" in url and url in session.links for url in path)
    assert_local(session)
    assert payload["detailUrl"] == path[1]
    assert payload["location"] == "서울 수서역 6번 출구 광장"
    assert session.race["location"] == "수서역7번출구"


def test_calendar_failed_search_uses_only_a_candidate_then_revalidates_detail(session, monkeypatch):
    from crawler.tests.identity_replay import SOURCES
    monkeypatch.setitem(SOURCES, "search", {})
    detail = "https://runable.me/comp/21523"
    payload, _ = session.crawl(727, calendarDetail=detail)
    assert session.searches == ["고구려"]
    assert session.pages[-2:] == ["https://runable.me/race", detail]
    assert payload["detailUrl"] == detail
    assert payload["location"].startswith("성북구 우이천")
    assert session.race["_trace"][-1]["reason"] == "MATCHED"
    assert_local(session)


def test_calendar_candidate_never_trumps_a_new_search_result(session):
    payload, _ = session.crawl(727, calendarDetail="https://runable.me/comp/99999")
    assert payload["detailUrl"] == "https://runable.me/comp/21523"
    assert "https://runable.me/comp/99999" not in session.pages
    assert_local(session)


def test_search_public_calendar_and_select_the_right_year(session):
    payload, _ = session.crawl(727)
    assert session.searches == ["고구려"]
    assert payload["detailUrl"] == "https://runable.me/comp/21523"
    assert [urlsplit(u).path for u in session.pages if "/comp/" in u] == ["/comp/21523"]
    assert payload["detailUrl"] in session.links
    assert_local(session)


@pytest.mark.parametrize("number,guide", [
    (724, "/info/summary.php"),
    (739, "/outline.php"),
    (750, "/96"),
    (777, "/run/1001.asp?T=3&wma=1"),
])
def test_prioritize_the_guide_over_news_and_site_menus(session, number, guide):
    session.crawl(number)
    assert any(u.endswith(guide) and u in session.links for u in session.pages), session.pages
    assert_local(session)


def test_competition_card_links_a_venue_change_to_its_own_guide(session):
    payload, _ = session.crawl(729, fields=("distances", "schedule"))
    detail = "https://runten.co.kr/competitions/a6d83a00-01d5-44f2-8bca-9449612e5c90"
    assert session.pages[-2:] == ["https://runten.co.kr/competitions", detail]
    assert detail in session.links
    assert payload["detailUrl"] == detail
    assert payload["location"] == "세종마루공원 밑 금강변 인근"
    assert {row["name"]: row.get("fee") for row in payload["distances"]} == {"5km": 45000, "10km": 50000}
    assert_local(session)


@pytest.mark.parametrize("number,own_path", [
    (757, "/JTR"),
    (779, "/coolvalleytrailrace_info"),
    (780, "/jangsunighttrail-info"),
    (782, "/JTR"),
])
def test_only_navigate_the_selected_series_and_season(session, number, own_path):
    payload, images = session.crawl(number)
    assert_local(session)
    assert any(urlsplit(u).path == own_path for u in session.pages)
    if number == 757:
        assert payload["detailUrl"] == "https://rocknrun.kr/JTR"
    else:
        assert not payload and not images
    if number in (757, 782):
        allowed = {"", "/", "/JTR", "/JTR_notice"} if number == 782 else {"", "/", "/JTR"}
        assert all(urlsplit(u).path in allowed for u in session.pages)
        assert ("/JTR_notice" in {urlsplit(u).path for u in session.pages}) == (number == 782)
    if number in (779, 780):
        assert session.race["_report"]["schedule"] == "PREVIOUS_EDITION"


def test_jangsu_map_printed_in_english_is_matched_to_the_korean_spring_edition(session, monkeypatch):
    from crawler.tests.identity_replay import IMAGES, IMAGE_REVIEWS

    asset = "https://cdn.imweb.me/thumbnail/20261127/778ee29db729d.png"
    monkeypatch.setitem(IMAGE_REVIEWS, IMAGES[asset]["sha256"], dict(
        kind="course", has_map=True, has_route=True, is_bib=False,
        event_title="JANGSU TRAIL RACE", edition_year=None,
    ))
    payload, downloads = session.crawl(757, fields=("course_images",))
    assert_local(session)
    assert payload["detailUrl"] == "https://rocknrun.kr/JTR"
    assert "https://rocknrun.kr/JTR_course" in session.pages
    assert [image[1] for image in downloads.get("course", [])] == [session.read(IMAGES[asset]["sha256"])]


@pytest.mark.parametrize("number,venue", [
    (758, "여의도 한강공원 너른들판 / 여의도 한강공원 물빛무대 앞 광장"),
    (802, "보산역 한미우호의광장"),
])
def test_rendered_widget_supplies_date_and_venue_on_official_root(session, number, venue):
    payload, _ = session.crawl(number)
    assert payload["detailUrl"] == session.pages[0], session.race
    assert payload["location"] == venue
    assert not payload.get("startTime")  # No shared start inferred from the first wave.
    assert all("/ccinfo" not in u for u in session.pages)
    assert_local(session)
    if number == 802:
        from crawler.identity import check
        old = ("KOREA 50K 동두천 | DDC 2008. 12. 31 이전 출생 DAY1 4.23(금) 선수 등록 "
               "DAY2 4.24(토) 6:00 DDC50 (Wave A) 출발 보산역 한미우호의광장")
        assert check(old, session.race, allow_update=True)[0] != "MATCHED"


@pytest.mark.parametrize("number,guide,prices", [
    (710, "2026121414071.png", {50000}),
    (722, "2026112411281.png", {50000}),
    (794, "2026121418511.png", {50000}),
    (797, "TIME%20TABLE.png", {40000, 45000, 50000}),
    (812, "2026122312511.png", {50000}),
])
def test_image_only_guide_is_read_and_verified(session, number, guide, prices):
    payload, images = session.crawl(number, fields=("distances", "schedule"))
    assert_local(session)
    assert any(u.endswith(guide) for u in session.assets), session.assets
    assert "Guide" in session.calls
    assert not images
    if number == 812:
        assert any(urlsplit(u).port == 9002 for u in session.browser_only)
        assert payload["corroboratingUrl"] in session.pages
    assert payload["detailUrl"] in session.links
    assert {row["fee"] for row in payload["distances"]} == prices
    assert {row["name"] for row in payload["distances"]} >= {"10km", "5km"}
    assert payload["startTime"] == ("08:00" if number == 797 else "09:00")
    assert session.race["_trace"][-1]["posters"] >= 1


def test_numbered_race_menu_leads_to_distance_posters(session):
    session.crawl(717)
    paths = [urlsplit(u).path for u in session.pages]
    assert paths[:3] == ["/", "/15", "/30"]
    assert all(u in session.links for u in session.pages[1:3])
    assert_local(session)


@pytest.mark.parametrize("number,key,venue", [
    (743, "20220129141659", "동국대전철역6번출구(파출소 앞)"),
    (801, "20191202161310", "육십령휴게소"),
])
def test_edition_link_is_stronger_than_a_stale_general_guide(session, number, key, venue):
    payload, _ = session.crawl(number)
    detail = payload.get("detailUrl", "")
    assert "link=event" in detail and "csno=" + key in detail, session.pages
    assert detail in session.links
    assert payload.get("location", session.race["location"]) == venue
    assert all("csno=" not in u or "csno=" + key in u for u in session.pages)
    assert_local(session)


def test_official_price_disagreement_blocks_both_candidates(session):
    payload, _ = session.crawl(765, fields=("distances", "schedule"))
    assert payload["location"] == "서울 수서역 6번 출구 광장"
    assert any("link=event" in u and "csno=0317084044" in u for u in session.pages)
    assert {row["name"] for row in payload["distances"]} == {"38km", "90km"}
    assert all("fee" not in row and "feeOptions" not in row for row in payload["distances"])
    assert set(payload["feeConflicts"]) == {"38km", "90km"}
    evidence = " ".join(payload["reviewNotices"])
    assert all(value in evidence for value in ["38km", "90km", "100,000", "120,000", "140,000"])
    assert all(u in session.pages for u in payload["sources"]) and len(payload["sources"]) == 2
    assert_local(session)


def test_multi_panel_timetable_verifies_race_day_not_registration_day(session):
    payload, _ = session.crawl(717, fields=("distances", "schedule"))
    assert_local(session)
    assert payload["detailUrl"] == "http://snowtrail.kr/30"
    assert "startTime" not in payload
    assert {r["name"] for r in payload["distances"]} == {"17km", "30km"}
    evidence = session.race["_trace"][-1]["evidence"]
    assert "08:00" in evidence and "09:30" in evidence
    assert "PosterSet" in session.calls
    wrong_day = Replay(session.browser, session.files, live=session.live)
    assert wrong_day.crawl(717, raceDate="2027-01-23") == ({}, {})
    assert_local(wrong_day)


def test_trace_retains_frame_and_link_counts_and_decisive_evidence(session):
    session.crawl(754)
    first, last = session.race["_trace"][0], session.race["_trace"][-1]
    assert first["frames"] >= 1 and first["links"] >= 1
    assert last["status"] == 200 and last["reason"] == "MATCHED"
    assert "2027-03-28" in last["evidence"] and "해양누리공원" in last["evidence"]
    assert len(last["evidence"]) <= 280
    cancelled = Replay(session.browser, session.files, live=session.live)
    cancelled.crawl(624)
    attempt = cancelled.race["_trace"][-1]
    assert attempt["reason"] == "CANCELLATION_REVIEW" and "취소" in attempt["evidence"]


def test_same_edition_guide_and_landing_page_disagree_on_race_date(session):
    payload, images = session.crawl(732, fields=RACES["732"]["missing"])
    assert any("asno=20261015221303_9356" in u for u in session.pages)
    assert_local(session)
    assert not payload and not images
    assert set(session.race["_report"].values()) == {"DATE_CONFLICT"}
    conflict = session.race["_trace"][-1]
    assert conflict["reason"] == "DATE_CONFLICT"
    assert "2026" in conflict["evidence"] and "2027" in conflict["evidence"]
    assert not session.calls and not session.assets


def test_multi_week_distance_challenge_does_not_share_a_finish_day_start(session):
    result = session.crawl(712, fields=RACES["712"]["missing"])
    assert_local(session)
    assert any(u.endswith("/NEVERSTOP/about.html") for u in session.pages)
    assert result == ({}, {})
    assert set(session.race["_report"].values()) == {"VIRTUAL_PERIOD"}


# An expected path is an assertion on the visit log. No path is passed to enrich_race.
CASES = json.loads((FIXTURES / "expectations.json").read_text(encoding="utf8"))


def test_replay_cohort_covers_every_original_observation():
    assert len(RACES) == 61 and set(CASES) == set(RACES)
    assert len({row["officialUrl"] for row in RACES.values()}) == 54
    assert sum(len(row["missing"]) for row in RACES.values()) == 247
    for number, row in RACES.items():
        assert row["id"] == int(number)
        assert row["raceDate"] == CASES[number]["day"]
        assert requests.Request("GET", row["officialUrl"]).prepare().url in PAGES


@pytest.mark.parametrize("number", CASES)
def test_registered_official_url(session, number):
    expected, row = CASES[number], RACES[number]
    payload, images = session.crawl(number, fields=row["missing"])
    assert_local(session)
    assert not session.undiscovered
    assert session.race["missing"] == row["missing"]
    path = expected["visit"]

    def route(url):
        return urlsplit(url).path == "/" if path == "/" else path in unquote(url)

    assert any(map(route, session.pages)), session.pages
    attempts = session.race["_trace"]
    assert 1 <= len(attempts) <= 32
    outcome = expected["outcome"]
    assert any(t["reason"] == outcome for t in attempts), attempts
    if outcome == "CANCELLATION_REVIEW":
        assert payload["identity"] == number
        assert route(payload["detailUrl"]) and payload["noticeUrl"] in session.pages
        assert "취소" in payload["cancellation"]
        assert set(payload) == {"identity", "detailUrl", "noticeUrl", "cancellation"}
        assert not images and not session.calls
    elif outcome == "MATCHED":
        assert payload.get("identity") == number
        assert payload["detailUrl"] in session.pages and route(payload["detailUrl"])
        assert "cancellation" not in payload
        if number == "715":
            assert attempts[0]["status"] == 404 and attempts[0]["length"] > 1000
            assert attempts[1]["status"] == 200 and attempts[1]["url"] == payload["detailUrl"]
        if number in {"730", "772", "776", "813"} and not session.live:
            assert session.browser_only
        if number == "814":
            assert payload["provisionalDate"] and session.race["_report"]["schedule"] == "PROVISIONAL_DATE"
            assert "startTime" not in payload and "gatheringTime" not in payload
        assert expected["venue"] in payload.get("location", row["location"])
        assert any(t["reason"] == outcome and t["url"] == payload["detailUrl"]
                   and expected["day"] in t["evidence"] for t in attempts)
        assert not any(g in {"기록칩", "배번호", "기념품", "완주기념품"} for g in payload.get("giveaways", []))
        assert "IMAGE_READ_FAILED" not in session.race["_report"].values()
    else:
        assert not payload and not images, (payload, list(images))
        assert session.race["_report"] == dict.fromkeys(row["missing"], outcome)
        if outcome == "PAGE_LOAD_FAILED":
            # The captured server really returned a race guide with HTTP 404.
            # Its visible text is useful for diagnostics but cannot be imported.
            assert attempts[0]["status"] == 404
            assert attempts[0]["length"] > 1000
            assert not session.calls


def test_local_resident_price_is_separate_from_general_admission(session):
    data, _ = session.crawl(744, fields=("distances", "schedule"))
    assert_local(session)
    rows = {r["name"]: r for r in data.get("distances", [])}
    assert {k: v["fee"] for k, v in rows.items()} == {"5km": 25000, "10km": 40000, "21.0975km": 45000}
    options = rows["5km"]["feeOptions"]
    assert {(o["price"], o["general"]) for o in options} == {(25000, True), (15000, False)}
    assert any("군민" in o["name"] or "관내" in o["name"] for o in options if not o["general"])
    assert data["location"] == "성주별고을체육공원"


def test_repeated_distance_without_fee_conditions_goes_to_review(session):
    data, _ = session.crawl(801, fields=("distances",))
    assert_local(session)
    assert data.get("distances") == [{"name": "33km"}]
    assert data["feeConflicts"] == ["33km"]
    assert session.race["_report"]["distances"] == "FEE_CONFLICT"
    notice = " ".join(data["reviewNotices"])
    assert "120,000" in notice and "70,000" in notice and "33km" in notice
    assert data["detailUrl"] in data["sources"]


@pytest.mark.parametrize("number", [739, 796, 800, 808, 814, 815])
def test_guide_identifies_finisher_medal_even_with_empty_extraction(session, number):
    data, _ = session.crawl(number, fields=("giveaways",))
    assert_local(session)
    gifts = data.get("giveaways", [])
    assert "완주메달" in gifts
    assert not set(gifts).intersection({"모바일기록증", "기록칩", "온라인기록증", "배번호", "기념품"})
    if number == 808:
        assert "방한용품세트" in gifts
    if number == 814:
        assert "기능성 티셔츠" in gifts


@pytest.mark.parametrize("number,resource", [
    (729, "1795489034777_"),
    (810, "1797842755926-"),
    (810, "1798017097750-"),
    (731, "gift-tee-full-front-"),
    (800, "songdo-jacket.webp"),
])
def test_lazy_course_and_souvenir_assets_reach_classifier(session, number, resource):
    session.crawl(number, fields=RACES[str(number)]["missing"])
    assert_local(session)
    assert any(resource in url for url in session.assets)
    assert "_RaceImage" in session.calls


def test_student_price_stays_with_the_corresponding_distance(session):
    payload, _ = session.crawl(711, fields=RACES["711"]["missing"])
    assert_local(session)
    rows = {x["name"]: x for x in payload["distances"]}
    assert {k: v.get("fee") for k, v in rows.items()} == {"5km": 40000, "10km": 50000}
    assert {(x["name"], x["price"], x["general"]) for x in rows["5km"]["feeOptions"]} == {
        ("학생", 20000, False), ("일반", 40000, True),
    }


def test_named_finisher_item_allows_only_a_matching_shared_notice(session):
    data, _ = session.crawl(559, fields=RACES["559"]["missing"])
    assert any("서예작품" in gift for gift in data.get("giveaways", []))
    assert any("SFILENAME=9005&wno=51" in u for u in session.pages)
    assert any("/data/9005/" in u and "FB_IMG_" in u for u in session.assets)
    assert data["detailUrl"].endswith("wma=339")
    assert_local(session)


def test_each_announced_course_keeps_its_provisional_venue(session):
    data, _ = session.crawl(750, fields=RACES["750"]["missing"])
    assert_local(session)
    assert data["location"] == "풀코스: 광화문광장(예정) / 10km코스: 잠실종합운동장(예정)"
    assert {item["name"] for item in data["distances"]} == {"풀코스", "10km코스"}
    assert all("fee" not in item for item in data["distances"])


def test_archive_is_complete_and_has_no_contact_links_or_active_scripts(archive):
    import hashlib
    import re
    from html import unescape
    from crawler.tests.identity_replay import SOURCES

    _, files = archive
    documents = {meta["sha256"] for meta in PAGES.values() if "sha256" in meta}
    documents.update(SOURCES["search"].values())
    digests = documents | {obj["sha256"] for group in ("images", "errors") for obj in SOURCES[group].values()}
    assert digests == set(files)
    for digest, packed in files.items():
        body = packed.read(digest)
        assert hashlib.sha256(body).hexdigest() == digest
        if digest not in documents:
            continue
        doc = unescape(body.decode("utf8"))
        assert not re.search(r'(?i)<script\b|href="(?:tel|mailto):|[\w.+-]+@[\w.-]+\.\w+', doc), digest
        visible = re.sub(r"<[^>]*>", " ", doc)
        assert not re.search(r"(?<!\d)(?:01[016789]|0[2-6]\d?)[.) -]*\d{3,4}[. -]\d{4}(?!\d)", visible), digest
        assert not re.search(r"(?<!\d)\d{3}-\d{6}-\d{2}-\d{3}(?!\d)", visible), digest


@pytest.mark.parametrize("number,fees", [
    (810, {"21.0975km": 60000, "10km": 50000, "5km": 40000}),
    (745, {"21.0975km": 60000, "10km": 50000, "5km": 40000}),
    (752, {"42.195km": 45000, "21.0975km": 40000, "10km": 40000, "5km": 20000}),
    (739, {"10km": 50000, "3.5km": 40000}),
])
def test_each_course_uses_its_adjacent_published_price(session, number, fees):
    from crawler import enrich
    data, _ = session.crawl(number, fields=RACES[str(number)]["missing"])
    assert_local(session)
    rows = data.get("distances", [])
    assert {enrich._course_key(r["name"]): r.get("fee") for r in rows} == fees
    assert len(rows) == len(fees)


def test_labelled_krw_table_keeps_official_codes_and_u23_eligibility(session):
    payload, _ = session.crawl(802, fields=RACES["802"]["missing"])
    assert_local(session)
    rows = {r["name"]: r for r in payload.get("distances", [])}
    assert {k: v.get("fee") for k, v in rows.items()} == {
        "DDC50": 190000, "DDC20": 130000, "DDC10": 90000, "DDC20 U23": None,
    }
    assert rows["DDC20 U23"]["feeOptions"] == [{"name": "U23", "general": False, "price": 91000}]
    assert "startTime" not in payload


def test_individual_and_team_entries_do_not_turn_a_per_person_fee_into_a_team_price(session):
    data, _ = session.crawl(808, fields=RACES["808"]["missing"])
    assert_local(session)
    rows = {r["name"]: r for r in data.get("distances", [])}
    assert set(rows) == {"단체전(1팀-10인)", "개인전"}
    assert rows["개인전"]["fee"] == 30000
    team = rows["단체전(1팀-10인)"]
    assert "fee" not in team
    assert team["feeOptions"] == [{"name": "단체전 1인당", "price": 30000, "general": False}]
    assert "방한용품세트" in data["giveaways"]


@pytest.mark.parametrize("number,keep_course,keep_item", [
    (743, "a0a6f03ce", "fc1d17a11"),
    (801, "0b98cf069", "9be9332dd"),
])
def test_course_page_keeps_route_but_rejects_old_artwork_and_a_bib(session, number, keep_course, keep_item):
    import hashlib
    _, images = session.crawl(number, fields=RACES[str(number)]["missing"])
    assert_local(session)
    digests = {kind: {hashlib.sha256(item[1]).hexdigest()[:9] for item in group}
               for kind, group in images.items()}
    assert digests.get("course") == {keep_course}
    assert digests.get("giveaway") == {keep_item}


def test_second_run_still_reaches_the_same_card_after_the_detail_updated_the_location(session):
    venue = "세종마루공원 밑 금강변 인근"
    data, _ = session.crawl(729, fields=("distances",), location=venue)
    assert_local(session)
    assert data["detailUrl"] in session.links
    assert data["detailUrl"].endswith("/competitions/a6d83a00-01d5-44f2-8bca-9449612e5c90")
    assert not data.get("location")
    assert {row["name"]: row.get("fee") for row in data["distances"]} == {"5km": 45000, "10km": 50000}


def test_verified_campus_does_not_block_rechecking_only_images(session):
    import hashlib
    data, images = session.crawl(800, fields=("course_images", "giveaway_images"))
    assert_local(session)
    assert data["detailUrl"] == RACES["800"]["officialUrl"]
    assert not data.get("location")
    assert "MATCHED" in [row["reason"] for row in session.race["_trace"]]
    assert not images.get("course")
    assert {hashlib.sha256(row[1]).hexdigest()[:10] for row in images.get("giveaway", [])} == {
        "799fd63e48", "b88957f35c",  # shirt and jacket
    }
