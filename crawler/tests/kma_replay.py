"""Replay the real application bundles, JSON and images. No organizer network."""
import hashlib
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from crawler import enrich, extraction_api, guides
from crawler.public_assets import Asset


ROOT = Path(__file__).parent / "fixtures" / "kma"
DATA = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
READINGS = json.loads((ROOT / "readings.json").read_text(encoding="utf-8"))


def replay_kma(chromium, race, *, live, expected_poster=None):
    """Route all document, JS, API, and asset requests through the local archive."""
    registered = DATA["races"][str(race["id"])]
    assert race["officialUrl"] == registered["officialUrl"]
    downloaded = set()
    requests, errors, calls = [], [], []
    with zipfile.ZipFile(ROOT / "resources.zip") as z, chromium.new_context(
            service_workers="block") as ctx:
        def asset(url, **kwargs):
            _, status, mime, digest, _ = DATA["resources"][url]
            assert status == 200
            downloaded.add(digest)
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
            if model is guides.Guide and (matches := downloaded.intersection(READINGS)):
                digest, = matches
                return model.model_validate(READINGS[digest])
            if model is extraction_api._RaceImage:
                course = "대회 코스 1" in prompt
                goods = "대회 기념품 이미지" in prompt
                return model(kind="course" if course else "giveaway" if goods else "other",
                             has_map=course, has_route=course, edition_year=None, is_bib=False)
            return model(title=race["title"], date=race["raceDate"], venue=registered["location"],
                         start="10:00", gathering="09:00", entries=[
                dict(distance=d, price=p, option="일반", general=True, gifts=["메달", "긴팔 티셔츠" if d=="5km" else "경량패딩"], cutoff=None)
                for d,p in [("5km",35000),("10km",50000),("Half",50000)]])

        with patch.object(enrich, "read_public", side_effect=asset), patch.object(
                extraction_api, "_extract", side_effect=observe), patch(
                "requests.sessions.Session.request", side_effect=AssertionError("외부 요청")):
            payload, files = enrich.enrich_race(page, race, {})
        assert requests[0] == race["officialUrl"]
        assert not errors, errors[:4]
        if expected_poster:
            assert expected_poster in downloaded
        return payload, files, requests, calls
