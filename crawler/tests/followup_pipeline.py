"""Optional integration check. Run explicitly under config.settings_test with both sets of dependencies."""
from datetime import date
import json
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, override_settings
from django.utils import timezone
from djangorestframework_camel_case.util import underscoreize

from crawler import enrich
from crawler.tests.identity_replay import FIXTURES, RACES, Replay, replay_browser
from races.constants import SPORT_LABELS
from races.models import Race

SNAPSHOT = json.loads((FIXTURES / "followup.json").read_text(encoding="utf8"))
CASES = SNAPSHOT["races"]


@pytest.mark.django_db
@pytest.mark.parametrize("number", CASES)
@override_settings(ADMIN_SECRET="local-fixture")
def test_collection_to_public_response(tmp_path, settings, number, pytestconfig):
    assert connection.vendor == "sqlite" and connection.is_in_memory_db()
    settings.MEDIA_ROOT = tmp_path
    seed = underscoreize(CASES[number])
    missing = seed.pop("missing")
    public_state = SNAPSHOT["publicState"][number]
    if public_state["isVerified"]:
        seed["verified_at"] = timezone.now()
    for field in ("course", "giveaway"):
        seed[field + "_images"] = [f"https://example.invalid/{field}/{index}.png"
                                    for index in range(public_state[field + "ImageCount"])]
    registered = RACES[number]
    sport = next(code for code, label in SPORT_LABELS.items() if label == registered["sportLabel"])
    race = Race.objects.create(pk=int(number), slug=registered["slug"], sport=sport, region="",
                               source="crawl", **seed)
    race.refresh_from_db()
    client = Client(HTTP_AUTHORIZATION="Bearer local-fixture", HTTP_USER_AGENT="EnduroHub replay crawler")
    origin = "/api/v1/admin/races/"
    base = origin + race.slug + "/"

    def post(row, data):
        response = client.post(base+"enrichment/", data, content_type="application/json")
        assert response.status_code == 200, response.json()
        return response.json()

    with patch.object(timezone, "localdate", return_value=date(2026, 12, 26)), patch.object(enrich, "_patch", post):
        response = client.get(origin+"enrich-targets/", {"version": 2, "schedule": 1, "ids": number})
        target, = response.json()["targets"]
        assert target["officialUrl"] == CASES[number]["officialUrl"] == registered["officialUrl"]
        assert target["sportLabel"] == registered["sportLabel"]
        fields = target.pop("missing")
        assert set(fields) == set(missing)
        # Django's synchronous ORM must run outside Playwright's event loop.
        with replay_browser() as archive:
            session = Replay(*archive, live=pytestconfig.getoption("--live-ai"))
            assert session.live == pytestconfig.getoption("--live-ai")
            payload, files = session.crawl(number, fields=fields, **target)
        assert not session.missing and not session.errors and not session.undiscovered
        assert session.pages and session.race["officialUrl"] == target["officialUrl"]
        result = post(target, payload) if payload else {}
        if result:
            session.race["identity"] = payload["identity"] = result["identity"]
        for kind, items in files.items():
            response = client.post(base+"images/", {
                "identity": payload["identity"], "detailUrl": payload["detailUrl"], "kind": kind,
                "images": [SimpleUploadedFile(name, data, mime) for name, data, mime in items],
            }, HTTP_X_ENDUROHUB_ENRICH="2")
            assert response.status_code in (200, 201), response.json()
        outcomes = enrich.field_results(session.race, payload, files, result)
        enrich.record_result(session.race, payload, outcomes)
        race.refresh_from_db()
        pending = set(race.pending_changes.filter(status="pending").values_list("field_name", flat=True))
        public = client.get("/api/v1/races/" + race.slug + "/").json()["race"]
        assert race.collection_report["fields"]
        print(number, len(set(session.pages)), len(set(session.assets)), len(session.calls),
              sorted(result.get("changed", [])), sorted(pending), sorted(files), sorted(set(outcomes.values())))
        if number == "143":
            assert pending == {"registration_end"}
            assert public["registrationReview"] and public["startTime"] == "17:00:00"
            assert not public["registrationEnd"] and race.registration_end == date(2026, 9, 30)
        elif number == "712":
            assert pending == {"period_race"} and not public.get("periodRace")
            assert not public["startTime"] and not public["distances"]
            assert race.pending_changes.get(status="pending").approve("reviewer")
            after = client.get("/api/v1/races/" + race.slug + "/").json()["race"]
            assert after["raceEndDate"] == "2027-01-24" and not after["isRegistrationOpen"]
            assert [x["perPerson"] for x in after["periodRace"]["phases"]] == [50000, 60000, 60000]
        elif number == "715":
            assert pending == {"distances"}
            assert public["status"] == "registration_closed" and not public.get("registrationReview")
            old = {item["name"]: item.get("fee") for item in race.distances}
            assert old == {"42.195km": 20000, "21.0975km": 20000, "10km": 30000, "5km": 20000}
            proposal = race.pending_changes.get(status="pending")
            proposed = {item["name"]: item.get("fee") for item in json.loads(proposal.new_value)}
            assert proposed == {**old, "42.195km": 60000, "21.0975km": 40000}
        elif number == "732":
            assert pending == {"race_date"} and public["scheduleUnderReview"]
        elif number == "771":
            courses = public["officialConfirmation"]["courses"]
            assert len(courses) == 4 and all(len(r["feeOptions"]) == 2 and not r.get("fee") for r in courses)
            assert not public["entryFee"] and "화엄사" in public["location"]
        elif number == "781":
            assert pending == {"location", "distances"} and not public.get("officialConfirmation")
        elif number == "812":
            assert len(public["courseImageSrcs"]) == 1 and len(public["giveaways"]) == 2
            assert public["officialConfirmation"]["registrationEndTime"] == "12:00"
        elif number in {"734", "762", "796", "808"}:
            assert not public["giveawayImageSrcs"] and outcomes["giveaway_images"] == "NOT_ANNOUNCED"
            if number == "762":
                assert set(public["giveaways"]) == {"기능성 티셔츠", "완주메달"}
            elif number == "734":
                from django.contrib.admin import site
                from races.admin import RaceAdmin
                assert not pending and not public["giveaways"] and public["isVerified"]
                assert race.collection_report["fields"]["giveaways"] == "KIT_SCOPE"
                assert public["location"] == CASES[number]["location"]
                details = str(RaceAdmin(Race, site).collection_details(race))
                assert "티셔츠" in details and "menu_id=00001815" in details
            else:
                assert public["giveaways"] == CASES[number]["giveaways"]
            if number == "808":
                assert public["startTimeReview"] and pending == {"distances", "start_time"}
                assert public["gatheringTime"] == "13:00:00" and not public["startTime"]
                proposal = race.pending_changes.get(status="pending", field_name="distances")
                team = next(r for r in json.loads(proposal.new_value) if "단체" in r["name"])
                assert not team.get("fee") and team["fee_options"] == [
                    {"name": "단체전 1인당", "price": 30000, "general": False}
                ]
        else:
            assert not result and not pending and not files
            assert set(outcomes.values()) == {"SEASON_MISMATCH" if number == "782" else "PREVIOUS_EDITION"}
