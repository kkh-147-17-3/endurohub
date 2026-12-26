"""Replay the real application bundles, JSON and images. No organizer network."""
import hashlib
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error, sync_playwright

from crawler import enrich
from crawler.tests.kma_replay import DATA, replay_kma


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error:
            browser = pw.chromium.launch(channel="chrome")
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def replay(chromium, pytestconfig):
    runs = {}
    live = pytestconfig.getoption("--live-ai")
    def run(number=714, **changes):
        if not changes and number in runs:
            return runs[number]
        fields = changes.pop("fields", ["distances", "course_images", "giveaway_images", "giveaways"])
        race = dict(DATA["races"][str(number)], missing=fields,
                    identity=str(number), **changes)
        result = replay_kma(chromium, race, live=live)
        if not changes:
            runs[number] = result
        return result
    return run


def test_11_discover_menu_pages_from_real_root(replay):
    _, _, urls, _ = replay()
    assert {"guide/overview", "guide/course", "merchandise"} <= {
        "/".join(urlsplit(u).path.split("/")[3:]) for u in urls}


def test_12_official_guide_reconciles_individual_prices(replay):
    data, _, _, calls = replay()
    assert {r["name"]:r["fee"] for r in data["distances"]} == {
        "5km":35000, "10km":50000, "21.0975km":50000}
    assert "Guide" in calls



def test_13_only_verified_venue_alias_under_same_event(replay):
    assert replay(location="다른 공원")[0] == {}
    assert replay(raceDate="2026-01-10")[0] == {}
    assert replay(title="2027 다른 마라톤")[0] == {}
    key = DATA["races"]["714"]["officialUrl"]
    assert not enrich._related_page(key, DATA["races"]["725"]["officialUrl"] + "/guide/course")
    assert replay()[0]["identity"] == "714"



def test_14_map_from_external_cdn_only_after_matching(replay):
    _, files, _, calls = replay()
    assert len(files.get("course", [])) == 1
    assert "_RaceImage" in calls



def test_15_gift_pictures_and_distance_specific_gifts(replay):
    data, files, _, _ = replay()
    assert len(files["giveaway"]) == 1
    gifts = {r["name"]:str(r["feeOptions"]) for r in data["distances"]}
    assert "긴팔" in gifts["5km"] and "패딩" not in gifts["5km"]
    assert "패딩" in gifts["10km"] and "패딩" in gifts["21.0975km"]



def test_16_map_not_side_banner(replay):
    _, files, urls, _ = replay()
    image, = files["course"]
    digest = hashlib.sha256(image[1]).hexdigest()
    assert any(v[3] == digest and "e3a76e63" in u for u,v in DATA["resources"].items())
    assert all("/event/" not in url or "/2c881231-" in url for url in urls)



def test_17_final_notice_overrides_api_date_not_shipping_or_team(replay):
    payload, _, urls, _ = replay()
    assert payload["registrationEnd"] == "2026-12-23"
    assert payload["registrationEndTime"] == "12:00"
    assert payload["noticeUrl"] in urls
    assert any("단체" in row for row in payload["reviewNotices"])



def test_18_start_and_gathering_are_distinct(replay):
    payload = replay()[0]
    assert payload["startTime"] == "10:00"
    assert payload["gatheringTime"] == "09:00"



def test_19_general_prices_and_paid_choices(replay):
    data = replay(725)[0]
    rows = {entry["name"]:entry for entry in data["distances"]}
    for name in ["10km", "21.0975km"]:
        assert rows[name]["fee"] == 50000
        assert {o["price"] for o in rows[name]["feeOptions"]} == {50000,99000}



def test_20_replay_cannot_upload_or_offer_locked_fields(replay):
    locked = ["distances","course_images","giveaway_images","giveaways","start_time","registration_end"]
    payload, files, _, _ = replay(714, lockedFields=locked)
    assert files == {}
    assert not {"distances", "giveaways", "registrationEnd", "registrationEndTime", "startTime"} & payload.keys()


def test_kma_official_guide_and_event_id_can_replace_an_old_venue(replay):
    payload, _, pages, _ = replay(location="기존 7번 출구", fields=["location"])
    assert payload.get("location") == "금산 인삼 엑스포 주차장"
    assert any(u.endswith("/guide/overview") for u in pages)
    assert replay(location="기존 7번 출구", fields=["location"], raceDate="2027-01-11")[0] == {}
