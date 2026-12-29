import hashlib
from unittest.mock import MagicMock

import pytest

from crawler import enrich


@pytest.fixture
def job(monkeypatch):
    race = dict(slug="jtr", title="장수트레일레이스 Spring 노스페이스", raceDate="2027-04-03",
                officialUrl="https://rocknrun.kr/JTR", identity="edition", missing=[],
                courseAudit={"urls": ["https://example.org/old.png"], "token": "gallery"},
                courseRefresh="gallery")
    payload = {"identity": race["identity"], "detailUrl": race["officialUrl"]}
    maps = [("70.png", b"latest", "image/png"), ("20.png", b"short", "image/png")]
    harvest = MagicMock(return_value=(payload, {"course": maps}))
    post = MagicMock()
    post.return_value.json.return_value = {"review": True}
    report = MagicMock()
    monkeypatch.setattr(enrich.config, "require_llm_key", lambda: "test")
    monkeypatch.setattr(enrich.config, "ADMIN_SECRET", "test")
    monkeypatch.setattr(enrich, "sync_playwright", MagicMock())
    monkeypatch.setattr(enrich, "enrich_race", harvest)
    monkeypatch.setattr(enrich, "_patch", MagicMock(return_value={}))
    monkeypatch.setattr(enrich, "record_result", report)
    monkeypatch.setattr(enrich, "_download_image", MagicMock(return_value=("old.png", b"old", "image/png")))
    monkeypatch.setattr(enrich, "classify_image", MagicMock(return_value="other"))
    monkeypatch.setattr(enrich.requests, "post", post)
    return race, harvest, post, report


def test_official_maps_are_one_review_even_if_old_map_would_have_been_excluded(job):
    race, harvest, post, report = job
    summary = enrich.run_targets([race], dry_run=False)
    harvest.assert_called_once()
    assert "course_images" in harvest.call_args.args[1]["missing"]
    post.assert_called_once()
    assert post.call_args.args[0].endswith("/jtr/course-refresh/")
    assert post.call_args.kwargs["data"] == {
        "token": "gallery", "identity": "edition", "detailUrl": "https://rocknrun.kr/JTR",
    }
    assert [file[1] for name, file in post.call_args.kwargs["files"] if name == "images"] == [b"latest", b"short"]
    assert report.call_args.args[2]["course_images"] == "PENDING_REVIEW"
    assert summary == {"total": 1, "filled": 0, "unfilled": 1, "errors": 0}


def test_previously_linked_images_are_compared_by_downloaded_bytes(job):
    race, _, post, report = job
    race["courseLinks"] = ["https://example.org/old.png"]
    post.return_value.json.return_value = {"review": False}
    enrich.run_targets([race], dry_run=False)
    enrich._download_image.assert_called_once_with(race["courseLinks"][0], race["officialUrl"])
    assert post.call_args.kwargs["data"]["linkDigests"] == [hashlib.sha256(b"old").hexdigest()]
    assert report.call_args.args[2]["course_images"] == "UNCHANGED"


def test_location_update_forwards_the_new_gallery_token_and_identity(job):
    race, harvest, post, _ = job
    race["missing"] = ["location"]
    harvest.return_value[0]["location"] = "장수종합경기장 동문"
    enrich._patch.return_value = {"changed": ["location"], "identity": "updated", "courseRefresh": "renewed"}
    enrich.run_targets([race], dry_run=False)
    assert enrich._patch.call_args.args[1]["courseRefresh"] == "gallery"
    assert post.call_args.kwargs["data"]["token"] == "renewed"
    assert post.call_args.kwargs["data"]["identity"] == "updated"


def test_gallery_only_run_does_not_overwrite_verified_schedule_or_fee_evidence(job):
    race, _, post, report = job
    race.pop("courseAudit")
    enrich.run_targets([race], dry_run=False)
    enrich._patch.assert_not_called()
    assert post.call_args.args[0].endswith("/jtr/course-refresh/")
    report.assert_called_once()


def test_dry_run_or_unmatched_edition_never_posts_either_kind_of_review(job):
    race, harvest, post, report = job
    enrich.run_targets([race], dry_run=True)
    harvest.assert_called_once()
    post.assert_not_called()
    report.assert_not_called()
    harvest.return_value = ({}, {})
    enrich.run_targets([race], dry_run=False)
    post.assert_not_called()
    assert report.call_args.args[2]["course_images"] == "IDENTITY_INSUFFICIENT"


@pytest.mark.parametrize("reason", [
    "IMAGE_DOWNLOAD_FAILED", "IMAGE_DECODE_FAILED", "IMAGE_MODEL_FAILED", "PENDING_REVIEW",
    "NOT_ANNOUNCED", "NAVIGATION_LIMIT", "PAGE_LOAD_FAILED",
])
def test_partial_official_gallery_never_replaces_or_removes_maps(job, reason):
    race, harvest, post, report = job

    def partial(_page, target, _cache):
        target["_report"] = {"course_images": reason}
        target["_media"] = [{"field": "course_images", "result": reason},
                            {"field": "course_images", "result": "COLLECTED"}]
        return harvest.return_value

    harvest.side_effect = partial
    summary = enrich.run_targets([race], dry_run=False)
    post.assert_not_called()
    assert report.call_args.args[2]["course_images"] == reason
    assert summary["errors"] == summary["filled"] == 0


def test_a_confirmed_road_photo_can_still_be_reviewed_when_there_is_no_new_map(job):
    race, harvest, post, report = job
    harvest.return_value = (harvest.return_value[0], {})
    enrich.classify_image.return_value = "scenery"
    enrich.run_targets([race], dry_run=False)
    post.assert_called_once()
    assert post.call_args.args[0].endswith("/jtr/course-audit/")
    assert post.call_args.kwargs["json"] == {"token": "gallery", "exclude": [0]}
    assert report.call_args.args[2]["course_images"] == "PENDING_REVIEW"


@pytest.mark.parametrize("kind", ["unknown", "other"])
def test_an_ambiguous_old_map_is_not_an_exclusion(job, kind):
    race, harvest, post, _ = job
    harvest.return_value = (harvest.return_value[0], {})
    enrich.classify_image.return_value = kind
    enrich.run_targets([race], dry_run=False)
    post.assert_not_called()


@pytest.mark.parametrize("child_status", [200, 503])
def test_refresh_visits_all_course_tabs_even_when_guide_has_a_first_map(monkeypatch, child_status):
    root = "https://club.example/run"
    child = root + "/course"
    race = dict(title="한빛 마라톤", location="아시아드 주경기장", slug="run", raceDate="2027-04-11",
                officialUrl=root, identity="edition", missing=["course_images"], courseRefresh="gallery")
    page = MagicMock()
    pages = []

    def visit(page, url, slug):
        pages.append(url)
        page.url = url
        return child_status if url == child else 200

    page.inner_text.side_effect = lambda _: ("한빛 마라톤 2027.4.11 아시아드 주경기장 풀코스 10km"
                                             if page.url == root else "10km 코스도")
    page.eval_on_selector_all.side_effect = lambda s, js: (
        [{"text": "10km 코스 안내", "href": child}] if "a[href]" in s else []
    )
    monkeypatch.setattr(enrich, "_goto", visit)
    monkeypatch.setattr(enrich, "image_candidates", lambda p: [
        {"src": p.url + "/map.png", "w": 1024, "h": 900, "meta": "코스도"},
    ])
    monkeypatch.setattr(enrich, "_page_image", lambda p, url: ("map.png", url.encode(), "image/png"))
    monkeypatch.setattr(enrich, "classify_image", lambda *_: "course")
    payload, downloads = enrich.enrich_race(page, race, {})
    assert payload["detailUrl"] == root
    assert pages == [root, child]
    if child_status == 200:
        assert [i[1] for i in downloads["course"]] == [(p + "/map.png").encode() for p in pages]
    else:
        assert race["_report"]["course_images"] == "PAGE_LOAD_FAILED"


@pytest.mark.parametrize("count", [7, 20, 21])
def test_full_refresh_does_not_silently_truncate_a_course_gallery(monkeypatch, count):
    race = dict(title="한빛 마라톤", raceDate="2027-04-11", identity="edition", courseRefresh="gallery")
    page = MagicMock(url="https://club.example/course")
    state = {"downloads": {}, "report": {}, "section": "course_images"}
    monkeypatch.setattr(enrich, "image_candidates", lambda p: [
        {"src": f"/map{i}.png", "w": 1024, "h": 900, "meta": f"코스도 {i}"} for i in range(count)
    ])
    monkeypatch.setattr(enrich, "_page_image", lambda p, url: ("map.png", url.encode(), "image/png"))
    monkeypatch.setattr(enrich, "classify_image", lambda *_: "course")
    enrich._classify_images(page, race, {"course_images"}, state, {})
    if count <= 20:
        assert len(state["downloads"]["course"]) == count
    else:
        assert state["report"]["course_images"] == "NAVIGATION_LIMIT"
