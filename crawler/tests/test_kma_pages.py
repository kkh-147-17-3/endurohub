"""Replay the real application bundles, JSON and images. No organizer network."""
import hashlib
import json
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error, sync_playwright

from crawler import enrich, extraction_api
from crawler.public_assets import Asset


ROOT = Path(__file__).parent / "fixtures" / "kma"
DATA = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))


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
        requests, errors, calls = [], [], []
        with zipfile.ZipFile(ROOT / "resources.zip") as z, chromium.new_context(
                service_workers="block") as ctx:
            def asset(url, **kwargs):
                _, status, mime, digest, _ = DATA["resources"][url]
                assert status == 200
                data = z.read(digest)
                assert hashlib.sha256(data).hexdigest() == digest
                return Asset(data, {"Content-Type": mime})

            def route(req):
                url = req.request.url
                if req.request.resource_type == "document":
                    requests.append(url)
                if url == race["officialUrl"] and url.startswith("http://"):
                    return req.abort("connectionrefused")
                if url in DATA["resources"]:
                    item = asset(url)
                    return req.fulfill(body=item.content, headers={"Access-Control-Allow-Origin": "https://mara1080.com",
                                       "Access-Control-Allow-Credentials": "true", **item.headers})
                if (req.request.resource_type in ("document", "script", "image") or "/api/v1/public/" in url):
                    errors.append(url)
                req.abort()

            ctx.route("**/*", route)
            page = ctx.new_page()
            original = extraction_api._extract
            def observe(prompt, model, image=None):
                calls.append(model.__name__)
                if live:
                    try:
                        return original(prompt, model, image)
                    except Exception as exc:
                        pytest.fail(f"{model.__name__} failed: {type(exc).__name__}")
                if model is extraction_api._RaceImage:
                    course = "대회 코스 1" in prompt
                    goods = "대회 기념품 이미지" in prompt
                    return model(kind="course" if course else "giveaway" if goods else "other",
                                 has_map=course, has_route=course, edition_year=None, is_bib=False)
                return model(title=race["title"], date=race["raceDate"], venue=DATA["races"][str(number)]["location"],
                             start="10:00", gathering="09:00", entries=[
                    dict(distance=d, price=p, option="일반", general=True, gifts=["메달", "긴팔 티셔츠" if d=="5km" else "경량패딩"], cutoff=None)
                    for d,p in [("5km",35000),("10km",50000),("Half",50000)]])

            with patch.object(enrich, "read_public", side_effect=asset), patch.object(
                    extraction_api, "_extract", side_effect=observe), patch(
                    "requests.sessions.Session.request", side_effect=AssertionError("외부 요청")):
                payload, files = enrich.enrich_race(page, race, {})
            assert requests[0] == race["officialUrl"]
            assert not errors, errors[:4]
            result = payload, files, requests, calls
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
