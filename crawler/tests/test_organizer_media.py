"""An unrelated failure must never turn every requested picture into a failure."""
from unittest.mock import MagicMock

import pytest

from crawler import enrich, extraction_api, guides, organizer_media


def scan(monkeypatch, label="", kind=None, *, state=None, race=None, body=b"raw", url=None, fields=None):
    page = MagicMock(url="https://club.example/detail")
    page._race_images = {}
    src = url or "https://img.example/portrait.png?token=private"
    page.eval_on_selector_all.return_value = [
        {"src": src, "context": "부대행사", "meta": label, "w": 800, "h": 670},
    ]
    monkeypatch.setattr(enrich, "_page_image", lambda *_: ("a.jpg", body, "image/jpeg") if body else None)
    if kind:
        monkeypatch.setattr(enrich, "classify_image", MagicMock(
            side_effect=kind if isinstance(kind, Exception) else None, return_value=kind))
    if state is None:
        state = {"downloads": {}, "report": {}}
    if race is None:
        race = {"title": "한강 달리기", "identity": "token", "raceDate": "2027-05-05"}
    enrich._classify_images(page, race, fields or {"course_images", "giveaway_images"}, state, {})
    return state, race


def test_failed_decorative_asset_does_not_mark_pending_fields(monkeypatch):
    state, _ = scan(monkeypatch, "행사 배경", body=None)
    assert state["report"] == {}
    assert state["downloads"] == {}
    state, race = scan(monkeypatch, "대회 코스도", body=None)
    assert state["report"] == {"course_images": "IMAGE_DOWNLOAD_FAILED"}
    entry = race["_media"][-1]
    assert entry["field"] == "course_images"
    assert entry["url"] == "https://img.example/portrait.png"
    assert entry["stage"] == "download" and entry["result"] == "IMAGE_DOWNLOAD_FAILED"
    assert "private" not in str(entry)


@pytest.mark.parametrize("outcome,expected", [
    (None, "IMAGE_DECODE_FAILED"), (RuntimeError("temporary"), "IMAGE_MODEL_FAILED"),
    ("scenery", "IMAGE_REJECTED"), ("unknown", "PENDING_REVIEW"), ("placeholder", "NOT_ANNOUNCED"),
])
def test_image_result_is_specific_to_product_and_phase(monkeypatch, outcome, expected):
    state, race = scan(monkeypatch, "기념품 안내", outcome)
    assert state["report"] == {"giveaway_images": expected}
    assert race["_media"][-1]["result"] == expected
    assert len(race["_media"][-1]["digest"]) == 64
    assert not state["downloads"]


def test_unrelated_error_does_not_erase_an_announcement(monkeypatch):
    state = {"report": {"giveaway_images": "NOT_ANNOUNCED"}, "downloads": {}}
    scan(monkeypatch, "행사 배경", RuntimeError("down"), state=state)
    assert state["report"] == {"giveaway_images": "NOT_ANNOUNCED"}


def test_do_not_pay_again_for_identical_rejected_image_but_retry_failures(monkeypatch):
    state, race = scan(monkeypatch, "기념품", "scenery")
    calls = MagicMock(return_value="giveaway")
    monkeypatch.setattr(enrich, "classify_image", calls)
    race["previousMedia"] = race.pop("_media")
    next_state, race = scan(monkeypatch, "기념품", race=race)
    assert next_state["report"] == state["report"] and not next_state["downloads"]
    calls.assert_not_called()
    assert race["_media"][-1]["stage"] == "cache"
    state, race = scan(monkeypatch, "기념품", race=race, body=b"new photo")
    assert state["downloads"]["giveaway"][0][1] == b"new photo"
    assert calls.call_count == 1
    _, failed = scan(monkeypatch, "기념품", RuntimeError("failed"))
    failed["previousMedia"] = failed.pop("_media")
    monkeypatch.setattr(enrich, "classify_image", calls)
    state, _ = scan(monkeypatch, "기념품", race=failed)
    assert state["downloads"]["giveaway"] and calls.call_count == 2


def test_do_not_treat_generic_gift_award_or_kit_size_as_photo():
    assert not guides.participant_gift("대회 기념품")
    assert not organizer_media.kit_page("시상 및 기념품")
    assert not organizer_media.waiting_for_kit("시상 및 기념품", "1위 시상품 준비 중")
    assert not organizer_media.waiting_for_kit("기념품", "기념품 사진 공개 배송 준비 중")
    assert organizer_media.waiting_for_kit("참가자 지급품", "준 비 중")


def test_only_retry_transient_public_image_requests_once(monkeypatch):
    from crawler.public_assets import Asset

    url = "https://images.example/product.png"
    referer = "https://club.example/kit"
    ok = Asset(b"x" * (enrich.IMG_MIN_BYTES + 50), {"Content-Type": "image/png"})
    for failure in (TimeoutError("timed out"), ValueError("HTTP 503")):
        load = MagicMock(side_effect=[failure, ok])
        monkeypatch.setattr(enrich, "read_public", load)
        assert enrich._download_image(url, referer) is not None
        assert load.call_count == 2
    for failure in (ValueError("HTTP 404"), ValueError("non-public destination"), ValueError("oversized asset")):
        load = MagicMock(side_effect=failure)
        monkeypatch.setattr(enrich, "read_public", load)
        assert not enrich._download_image(url, referer)
        assert load.call_count == 1
    load = MagicMock(side_effect=TimeoutError("timed out"))
    monkeypatch.setattr(enrich, "read_public", load)
    assert not enrich._download_image(url, referer) and load.call_count == 2


@pytest.mark.parametrize("content,failure,expected", [
    (None, None, "IMAGE_DOWNLOAD_FAILED"),
    (b"bad", ValueError("bad"), "IMAGE_DECODE_FAILED"),
    (b"good", RuntimeError("rate"), "IMAGE_MODEL_FAILED"),
])
def test_poster_failure_stage_is_actionable(monkeypatch, content, failure, expected):
    page = MagicMock(spec=enrich.Page)
    page.url = "https://club.example/detail"
    race = {"identity": "1", "_trace": [{"length": 100}], "raceDate": "2027-01-01"}
    image = {"src": "https://images.example/poster.png?token=secret", "meta": "대회 요강", "w": 640, "h": 1700}
    monkeypatch.setattr(enrich, "image_candidates", lambda _: [image])
    monkeypatch.setattr(enrich, "_page_image", lambda *_: ("a.png", content, "image/png") if content else None)
    monkeypatch.setattr(guides, "read", MagicMock(side_effect=failure))
    assert not enrich._matched_guide(page, race, {"distances"}, {}, {})
    assert race["_trace"][-1]["reason"] == expected
    assert race["_media"][-1]["result"] == expected and "secret" not in str(race["_media"])


def test_shared_submain_or_an_award_is_not_a_product_even_if_model_would_accept(monkeypatch):
    for url, label in [
        ("https://assets.example/2027-submain.png", "기념품 안내"),
        ("https://assets.example/1.jpg", "경품 추첨 완주 기념품"),
        ("https://assets.example/2.jpg", "참가상과 무관한 순위 시상품"),
    ]:
        classifier = MagicMock(return_value="giveaway")
        monkeypatch.setattr(enrich, "classify_image", classifier)
        state, _ = scan(monkeypatch, label, url=url, fields={"giveaway_images"})
        classifier.assert_not_called()
        assert not state["downloads"]


def test_published_photos_do_not_depend_on_other_unfinished_sections():
    assert not organizer_media.waiting_for_kit("기념품", "기념품 사진 공개 완료. 코스 안내는 준비 중입니다")
    assert not organizer_media.waiting_for_kit("기념품", "기념품 안내 사진 공개. 주차 안내는 준비 중")
    assert not organizer_media.waiting_for_kit("기념품", "현재 구매 후 발송 준비 중입니다.")
    assert organizer_media.waiting_for_kit("기념품", "자세한 디자인 안내는 준비 중입니다.")


def test_entry_instructions_are_not_souvenirs_even_when_the_model_lists_them():
    items = ["기능성 티셔츠", "안내책자", "참가자 안내 책자", "대회 안내서", "완주메달", "기록증"]
    assert enrich._validate_giveaways(items, " ".join(items)) == ["기능성 티셔츠", "완주메달"]
