"""Reproduce the follow-up audit from the registered organizer URLs, never from a guide shortcut."""
import json
from urllib.parse import urlsplit

import pytest
import requests
from bs4 import BeautifulSoup

from crawler import enrich
from crawler.tests.identity_replay import FIXTURES, PAGES, RACES, Replay, replay_browser

CASES = json.loads((FIXTURES / "followup.json").read_text(encoding="utf8"))["races"]


@pytest.fixture(scope="module")
def archive():
    with replay_browser() as browser:
        yield browser


@pytest.fixture
def session(archive, pytestconfig, request):
    live = pytestconfig.getoption("--live-ai")
    if live and request.node.name.startswith("test_counterexample_"):
        pytest.skip("Counterexamples alter the archived input and run only during offline verification")
    return Replay(*archive, live=live)


def replay(session, number, **overrides):
    snapshot = {**CASES[str(number)], **overrides}
    fields = snapshot.pop("missing")
    assert snapshot["officialUrl"] == RACES[str(number)]["officialUrl"]
    result = session.crawl(number, fields=fields, **snapshot)
    assert session.pages[0] == requests.Request("GET", snapshot["officialUrl"]).prepare().url
    assert not session.missing and not session.undiscovered
    assert not session.errors
    print(f"{number}  docs={len(set(session.pages))}  assets={len(set(session.assets))}  "
          f"model={len(session.calls)}  {','.join(session.calls)}")
    return result


def verify_unpublished_photo(session, number, payload, images, path):
    assert any(path in u for u in session.pages)
    assert payload["identity"] == str(number)
    assert "giveaway" not in images
    assert session.race["_report"].get("giveaway_images") == "NOT_ANNOUNCED"
    assert enrich.field_results(session.race, payload, {}, {})["giveaway_images"] == "NOT_ANNOUNCED"
    evidence = [row for row in session.race["_media"] if row["field"] == "giveaway_images"
                and row["result"] == "NOT_ANNOUNCED"]
    assert evidence and evidence[0]["stage"] == "text" and len(evidence[0]["digest"]) == 64
    assert evidence[0]["url"] in {u.partition("?")[0] for u in session.pages if path in u}


def test_yangcheon_rechecks_product_names_on_the_dedicated_page(session):
    payload, images = replay(session, 762)
    verify_unpublished_photo(session, 762, payload, images, "/page/gift")
    assert set(payload.get("giveaways", [])) == {"기능성 티셔츠", "완주메달"}


def test_donghae_preserves_existing_items_while_the_product_design_is_pending(session):
    payload, images = replay(session, 796)
    verify_unpublished_photo(session, 796, payload, images, "/run/9003.asp")
    assert not payload.get("giveaways")


def test_daegu_reads_size_chart_only_as_product_evidence(session):
    payload, images = replay(session, 734)
    verify_unpublished_photo(session, 734, payload, images, "menu_id=00001814")
    assert any("menu_id=00001815" in u for u in session.pages)
    assert "NoticeText" in session.calls
    assert not images and not payload.get("giveaways")
    assert session.race["_report"]["giveaway_images"] == "NOT_ANNOUNCED"
    issue = next(it for it in session.race["_checks"] if it["code"] == "KIT_SCOPE")
    assert "티셔츠" in issue["summary"]
    assert "menu_id=00001815" in issue["sources"][0]


def test_yeosu_uses_only_a_successful_organizer_page_after_404(session):
    payload, _ = replay(session, 715)
    initial = CASES["715"]["officialUrl"]
    home = urlsplit(initial)._replace(path="/", query="").geturl()
    assert session.pages[:2] == [initial, home]
    assert session.race["_trace"][0]["status"] == 404
    assert payload["detailUrl"] == home and PAGES[home]["status"] == 200
    assert any(t["reason"] == "MATCHED" and t["url"] == home for t in session.race["_trace"])
    fees = {enrich._course_key(d["name"]): d["fee"] for d in payload["distances"]}
    assert fees == {"42.195km": 60000, "21.0975km": 40000, "10km": 30000, "5km": 20000}
    assert "NoticeText" in session.calls
    assert payload["registrationEnd"] == "2026-12-18"
    assert payload["registrationState"] == "closed"
    assert "환불" in payload["notice"] and "마감" in payload["notice"]
    assert not session.race["_checks"]


def test_counterexample_refund_alone_is_not_a_registration_deadline(session, monkeypatch):
    monkeypatch.setattr(enrich, "_read_announcement", lambda *_: "12월 18일 환불 접수가 마감되었습니다.")
    payload, _ = replay(session, 715)
    assert "registrationEnd" not in payload and "registrationState" not in payload
    assert session.race["_checks"][0]["code"] == "REFUND_DEADLINE"
    assert "2026-12-18" in session.race["_checks"][0]["summary"]


@pytest.mark.parametrize("number,path", [
    (143, "/run/9000.asp"), (769, "/page/vision.php"), (784, "/page/vision.php"),
    (783, "/run/9000.asp"), (779, "/coolvalleytrailrace_info"), (780, "/jangsunighttrail-info"),
])
def test_old_guide_never_becomes_next_years_data(session, number, path):
    assert replay(session, number) == ({}, {})
    assert any(path in u for u in session.pages)
    assert set(session.race["_report"].values()) == {"PREVIOUS_EDITION"}
    if number == 143:
        check, = session.race["_checks"]
        assert check["code"] == "STALE_REGISTRATION"
        assert all(v in check["summary"] for v in ("2026-10-10", "2026-02-01", "2026-09-30", "17:00", "100,000"))
        assert "/run/9000.asp" in check["sources"][0]
    else:
        assert not session.race["_checks"]


def test_counterexample_prior_year_sign_up_without_an_exact_previous_window_does_not_trigger_a_hold(session):
    assert replay(session, 143, registrationEnd="2026-12-28") == ({}, {})
    assert not session.race["_checks"]


def test_fall_does_not_use_spring_or_a_prior_fall(session):
    assert replay(session, 782) == ({}, {})
    assert any(u.endswith("/JTR") for u in session.pages)
    assert set(session.race["_report"].values()) == {"SEASON_MISMATCH"}
    assert any(u.endswith("/JTR_notice") for u in session.pages)
    assert not any("bmode=view" in u for u in session.pages)
    assert "Spring" in session.race["_trace"][-1]["evidence"]
    assert not session.race["_checks"]


def test_conflicting_year_retains_reviewer_sources_and_cross_checked_prices(session):
    assert replay(session, 732) == ({}, {})
    assert set(session.race["_report"].values()) == {"DATE_CONFLICT"}
    issue, = session.race["_checks"]
    assert issue["code"] == "DATE_CONFLICT"
    assert all(s in issue["summary"] for s in ("2027-02-28", "2026-02-28", "2026-11-08", "2026-11-10",
                                                "하프 55,000원"))
    assert len(set(issue["sources"])) == 2
    assert all(u in session.pages and "csno=BQ1899" in u for u in issue["sources"])


def test_ceremony_does_not_become_start_or_per_team_price(session):
    payload, images = replay(session, 808)
    verify_unpublished_photo(session, 808, payload, images, "/page2")
    assert not payload.get("giveaways")
    issue, = session.race["_checks"]
    assert issue["code"] == "START_CONFLICT" and len(issue["sources"]) == 2
    assert all(s in issue["summary"] for s in ("14:00", "14:30"))
    assert "startTime" not in payload and payload["gatheringTime"] == "13:00"
    team = next(r for r in payload["distances"] if "단체" in r["name"])
    assert not team.get("fee") and team["feeOptions"] == [
        {"name": "단체전 1인당", "price": 30000, "general": False}]


def test_two_independent_spring_race_notices_agree_without_certifying_an_edition(session):
    payload, images = replay(session, 812)
    assert payload.get("identity") == "812"
    assert payload["location"] == "신정교하부육상트랙구장"
    assert payload["startTime"] == "09:00"
    assert payload["registrationEnd"] == "2027-03-15" and payload["registrationEndTime"] == "12:00"
    assert payload["detailUrl"] in session.links
    assert "wno=57" in payload["corroboratingUrl"] and payload["corroboratingUrl"] in session.pages
    assert {d["name"]: d["fee"] for d in payload["distances"]} == {
        "21.0975km": 50000, "10km": 50000, "5km": 50000}
    assert any("티셔츠" in g for g in payload["giveaways"])
    assert any("메달" in g for g in payload["giveaways"])
    assert any("9002.asp" in u for u in session.pages) and any("9005.asp" in u for u in session.pages)
    assert set(images) == {"course"}
    assert session.race["_report"]["giveaway_images"] == "NOT_ANNOUNCED"
    assert session.calls.count("Guide") >= 2


def test_counterexample_poster_alone_cannot_substitute_for_an_edition(session, monkeypatch):
    from crawler.tests.identity_replay import READINGS
    for digest, reading in list(READINGS.items()):
        if "봄꽃" in str(reading) and not reading.get("entries"):
            monkeypatch.setitem(READINGS, digest, {**reading, "title": "제3회 2027 서울봄꽃레이스"})
    assert replay(session, 812) == ({}, {})
    assert "EDITION_MISSING" in session.race["_report"].values()


def test_matching_calendar_event_and_rulebook_preserve_labelled_prices(session):
    payload, images = replay(session, 771)
    assert payload.get("identity") == "771"
    assert "opp=" in payload["detailUrl"] and payload["detailUrl"] in session.links
    assert len(payload["sources"]) == 2
    assert all(u in session.pages and "csno=20150930092416" in u for u in payload["sources"])
    assert any("docview" in u and "6007" in u for u in payload["sources"])
    assert payload["location"] == "화엄사 주차장 03:00 / 성삼재 04:00 / 중산리 06:00"
    assert "startTime" not in payload and "registrationState" not in payload
    assert {r["name"] for r in payload["distances"]} == {"48km", "40km", "34km", "21km"}
    for row in payload["distances"]:
        assert "fee" not in row and "startTime" not in row and "location" not in row
        assert row["feeOptions"] == [
            {"name": "서울", "price": 180000, "general": False},
            {"name": "지방", "price": 100000, "general": False},
        ]
    assert not images and not payload.get("giveaways")


def test_conflicting_starts_and_unlabelled_prices_never_borrow_the_previous_edition(session):
    assert replay(session, 781) == ({}, {})
    assert set(session.race["_report"].values()) == {"VENUE_CONFLICT"}
    pending = {row["code"]: row for row in session.race["_checks"]}
    assert set(pending) == {"OPTION_CONFLICT", "VENUE_CONFLICT"}
    assert all(p in pending["VENUE_CONFLICT"]["summary"] for p in ("화엄사", "대원사", "03:00"))
    assert all(p in pending["OPTION_CONFLICT"]["summary"] for p in ("180,000", "100,000", "48km", "21km"))
    assert "서울" not in pending["OPTION_CONFLICT"]["summary"]
    for check in pending.values():
        assert all(u in session.pages and "csno=20191209143330" in u for u in check["sources"])


def replay_team_faq(session, monkeypatch, layout):
    # Restore the live FAQ's indexed buttons and visibility, dropped by DOM normalization.
    # Keep the archive's original text and navigation from the registered root.
    read = session.read
    restored = []

    def restore_dialog(digest):
        raw = read(digest)
        if b'id="nsfq-m" role="dialog"' not in raw:
            return raw
        page = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
        dialog = page.select_one('#nsfq-m[role="dialog"]')
        buttons, headings = page.select("#faq button"), dialog.select("b")
        assert len(buttons) == len(headings) == 14
        for i, (button, heading) in enumerate(zip(buttons, headings)):
            assert button.span.get_text(strip=True) == heading.get_text(strip=True)
            button["type"] = "button"
            button["data-i"] = heading.parent["data-i"] = str(i)
        if layout != "expanded":
            dialog["style"] = "display:none"
        if layout == "disabled":
            buttons[5]["aria-disabled"] = "true"
        elif layout == "mismatched":
            headings[5].string = "지난 대회는 언제 열렸나요"
        restored.append(digest)
        return page.encode()

    if layout != "normalized":
        monkeypatch.setattr(session, "read", restore_dialog)
    assert replay(session, 712) == ({}, {})
    assert len(restored) == int(layout != "normalized")
    assert any(u.endswith("/NEVERSTOP/about.html") for u in session.pages)


@pytest.mark.parametrize("layout", ["normalized", "closed", "expanded"])
def test_team_challenge_is_one_review_and_no_individual_start_or_price(session, monkeypatch, layout):
    replay_team_faq(session, monkeypatch, layout)
    sent = []
    monkeypatch.setattr(enrich, "_patch", lambda race, data: sent.append(data))
    enrich.record_result(session.race, {}, session.race["_report"])
    assert "periodRace" in sent[0]
    candidate = sent[0]["periodRace"]
    assert candidate["startDate"] == "2027-01-04" and candidate["endDate"] == "2027-01-24"
    assert candidate["finale"] == {"day": "2027-01-24", "time": "07:00"}
    assert candidate["teamSize"] == 15 and candidate["rosterDeadline"] == "2026-12-30"
    assert all(word in candidate["verification"] for word in ("앱", "지도", "2일", "트레드밀", "한파·대설"))
    assert all(u in session.pages for u in candidate["sources"]) and len(candidate["sources"]) == 2
    assert [(p["name"], p["start"], p["end"], p["perPerson"]) for p in candidate["phases"]] == [
        ("슈퍼 얼리버드", "2026-12-08", "2026-12-20", 50000),
        ("얼리버드", "2026-12-21", "2026-12-27", 60000),
        ("본모집", "2026-12-28", "2026-12-30", 60000),
    ]
    assert not {"distances", "startTime", "registrationState", "registrationEnd"} & sent[0].keys()
    assert not session.calls and not session.race["_checks"]


@pytest.mark.parametrize("layout", ["disabled", "mismatched"])
def test_counterexample_team_event_cannot_use_unavailable_faq_answers(session, monkeypatch, layout):
    replay_team_faq(session, monkeypatch, layout)
    assert not session.race["_period"] and not session.race["_checks"]
    assert "VIRTUAL_PERIOD" in session.race["_report"].values()


def test_counterexample_selectable_days_are_not_one_continuous_run(session):
    payload, _ = replay(session, 779, raceDate="2026-07-18", title="2026 쿨밸리트레일레이스",
                        missing=["schedule", "distances"])
    assert "raceEndDate" not in payload
    row, = payload["distances"]
    assert row["fee"] == 90000 and row["name"] == "18km"
    assert row["selectableDays"] == ["2026-07-18", "2026-07-19"] and row["repeatEntryAllowed"]
    assert row["waves"] == [{"name": name+"그룹", "time": time}
                            for name, time in zip("ABC", ["08:00", "08:10", "08:20"])]
    assert "startTime" not in payload and "startTime" not in row


def test_counterexample_overnight_course_starts_are_not_the_bus_or_the_finish(session):
    payload, _ = replay(session, 780, raceDate="2026-08-15", title="2026 장수 나이트 트레일",
                        missing=["schedule", "distances"])
    assert payload.get("raceEndDate") == "2026-08-16"
    assert "startTime" not in payload
    assert [(d["name"], d.get("fee"), d.get("startTime")) for d in payload["distances"]] == [
        ("38km", 109000, "19:00"), ("14km", 59000, "20:00")]
    assert all("selectableDays" not in d for d in payload["distances"])


def test_counterexample_yangcheon_without_existing_course_photos_discovers_all_four_maps(session):
    # The audited race has an existing course photo. A new listing must also work from the same URL.
    payload, images = replay(session, 762, missing=[*CASES["762"]["missing"], "course_images"])
    verify_unpublished_photo(session, 762, payload, images, "/page/gift")
    assert {urlsplit(url).path for url in session.pages if "/page/course_" in url} == {
        "/page/course_half", "/page/course_10km", "/page/course_5km", "/page/course_3km"}
    assert set(images) == {"course"}
    assert len({image[1] for image in images["course"]}) == 4


def test_counterexample_faq_and_calendar_have_different_finale_minutes(session, monkeypatch):
    original = enrich._page_text
    changed = []

    def conflicting_text(page):
        text = original(page)
        if "마지막 날 1월 24일 07시에는" in text:
            changed.append(page.url)
            return text.replace("마지막 날 1월 24일 07시에는", "마지막 날 1월 24일 07시 30분에는")
        return text

    monkeypatch.setattr(enrich, "_page_text", conflicting_text)
    assert replay(session, 712) == ({}, {})
    assert changed and not session.race["_period"]
    assert "VIRTUAL_PERIOD" in session.race["_report"].values()
