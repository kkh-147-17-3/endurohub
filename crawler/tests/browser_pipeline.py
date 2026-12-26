"""Optional integration replay, restricted to an in-memory Django test DB and temporary media."""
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
from crawler.tests.browser_replay import BrowserReplay, CASES, verify_capture
from crawler.tests.identity_replay import replay_browser
from races.constants import SPORT_LABELS
from races.models import Race


@pytest.mark.django_db
@pytest.mark.parametrize("number", CASES)
@override_settings(ADMIN_SECRET="local-browser-replay")
def test_registered_url_to_published_media(tmp_path, settings, pytestconfig, number):
    assert connection.vendor == "sqlite" and connection.is_in_memory_db()
    settings.MEDIA_ROOT = tmp_path
    row = CASES[number]
    seed = underscoreize(row)
    expected = seed.pop("missing")
    sport = seed.pop("sport_label")
    seed["sport"] = next(code for code, label in SPORT_LABELS.items() if label == sport)
    race = Race.objects.create(**seed, region="", source="crawl")
    race.refresh_from_db()
    before = race.distances
    client = Client(HTTP_AUTHORIZATION="Bearer local-browser-replay", HTTP_USER_AGENT="EnduroHub replay crawler")
    root = "/api/v1/admin/races/"
    url = root + race.slug + "/"

    def post(target, data):
        response = client.post(url+"enrichment/", data, content_type="application/json")
        assert response.status_code == 200, response.json()
        return response.json()

    with patch.object(timezone, "localdate", return_value=date(2026, 12, 26)), patch.object(enrich, "_patch", post):
        query = {"version": 2, "schedule": 1, "ids": number}
        target, = client.get(root+"enrich-targets/", query).json()["targets"]
        assert target["officialUrl"] == row["officialUrl"] == race.official_url
        fields = target.pop("missing")
        assert set(fields) == set(expected)
        if number == "804":
            # Stand-in for an already pending fee review, not a copy of its private contents.
            previous = race.pending_changes.create(
                field_name="distances", source="organizer", status="pending",
                old_value=json.dumps(before), new_value=json.dumps([{"name": "10km", "fee": 55000}]),
            )
        with replay_browser("resources-browser.zip") as bundle:
            session = BrowserReplay(*bundle, live=pytestconfig.getoption("--live-ai"))
            payload, files = session.crawl(number, fields=fields, **target)
            verify_capture(session, number, payload, files)

        result = post(target, payload)
        session.race["identity"] = payload["identity"] = result["identity"]
        for kind, group in files.items():
            response = client.post(url+"images/", {
                "identity": result["identity"], "detailUrl": payload["detailUrl"], "kind": kind,
                "images": [SimpleUploadedFile(name, raw, mime) for name, raw, mime in group],
            }, HTTP_X_ENDUROHUB_ENRICH="2")
            assert response.status_code == 201, response.content[:250]

        outcomes = enrich.field_results(session.race, payload, files, result)
        enrich.record_result(session.race, payload, outcomes)
        race.refresh_from_db()
        public = client.get("/api/v1/races/"+race.slug+"/").json()["race"]
        assert race.official_url == row["officialUrl"]
        assert race.collection_report["trace"][-1]["status"] == 200
        print(number, outcomes, "public", len(public["courseImageSrcs"]), len(public["giveawayImageSrcs"]))

        if number == "624":
            pending = race.pending_changes.get(status="pending")
            assert pending.new_value == "cancelled" and pending.organizer_data["urgent"]
            assert race.status == row["status"] and race.distances == before
            assert not public["courseImageSrcs"] and not public["giveawayImageSrcs"]
            post(target, payload)
            assert race.pending_changes.get(status="pending").pk == pending.pk
            return

        assert len(public["courseImageSrcs"]) == (3 if number == "716" else 4)
        assert outcomes["course_images"] == "SAVED"
        assert not list(tmp_path.rglob("*.svg"))
        for path in race.course_image_uploads:
            original = tmp_path / path
            assert original.is_file() and original.with_suffix(".webp").is_file()
            assert (original.parent / "thumbs" / original.with_suffix(".webp").name).is_file()
        if number == "716":
            assert race.distances == before and race.giveaways == row["giveaways"]
            assert len(public["giveawayImageSrcs"]) == 2 and outcomes["giveaway_images"] == "SAVED"
        else:
            assert race.distances == before
            assert race.pending_changes.get(status="pending", field_name="distances").pk == previous.pk
            assert all(path.endswith(".png") for path in race.course_image_uploads)
            assert not public["giveawayImageSrcs"] and outcomes["giveaway_images"] == "NOT_ANNOUNCED"
        again, = client.get(root+"enrich-targets/", query).json()["targets"]
        assert "course_images" not in again["missing"]
        assert ("giveaway_images" in again["missing"]) == (number == "804")
