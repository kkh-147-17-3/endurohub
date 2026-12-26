"""Deployment-specific guardrails. No HTTP, no AI, no database writes."""
import copy
from datetime import timedelta
from unittest.mock import patch

import pytest

from scripts.curation import identity_followup as action


def target(number):
    title, day, place, root = action.REVIEWED[number]
    return dict(id=number, title=title, raceDate=day, location=place, officialUrl=root,
                identity="current", lockedFields=[], missing=["giveaways", "course_images", "distances"],
                _trace=[{"url": root.replace("http:", "https:") + "/", "status": 403,
                         "reason": "PAGE_LOAD_FAILED", "length": 0}],
                _report={"giveaways": "PAGE_LOAD_FAILED", "course_images": "PAGE_LOAD_FAILED"})


@pytest.mark.parametrize("delta", [
    {"id": 1}, {"title": "다른 대회"}, {"raceDate": "2026-12-01"}, {"officialUrl": "https://other.example/"},
    {"location": "다른 장소"}, {"identity": None}, {"autoUpdateEnabled": False},
    {"lockedFields": ["giveaways"]}, {"giveaways": ["기존 모자"]}, {"missing": []},
    {"_trace": []}, {"_trace": [{"url": "https://polarbearrun.kr/", "status": 404, "reason": "PAGE_LOAD_FAILED"}]},
    {"_trace": [{"url": "https://polarbearrun.kr/", "status": 200, "reason": "DATE_CONFLICT"}]},
    {"_trace": [{"url": "https://other.example/", "status": 403, "reason": "PAGE_LOAD_FAILED"}]},
])
def test_skip_unverified_or_protected_targets(delta):
    with patch.object(action.enrich, "_patch") as submit:
        action.browser_observation({**target(716), **delta}, action.READ_AT)
        submit.assert_not_called()


def test_cancellation_can_only_make_a_proposal():
    with patch.object(action.enrich, "_patch", return_value={"changed": [], "pending": ["status"]}) as submit:
        for delta in ({"lockedFields": ["status"]}, {"raceDate": "2027-12-26"}, {"autoUpdateEnabled": False}):
            action.browser_observation({**target(624), **delta}, action.READ_AT)
        action.browser_observation(target(624), action.READ_AT + timedelta(days=1))
        action.browser_observation(target(624), action.READ_AT - timedelta(minutes=1))
        submit.assert_not_called()
        action.browser_observation(target(624), action.READ_AT)
        request, report = [c.args[1] for c in submit.call_args_list]
        assert set(request) == {"identity", "detailUrl", "noticeUrl", "cancellation"}
        assert "개최 취소" in request["cancellation"]
        assert report["report"]["status"] == "PENDING_REVIEW"
        assert report["trace"][0]["status"] == 403
        assert "status" not in report["trace"][-1] and "브라우저" in report["trace"][-1]["evidence"]


def test_souvenirs_use_the_same_filter_and_leave_images_and_locked_fees_alone():
    race = target(716)
    race.update(lockedFields=["distances"], missing=["giveaways", "course_images"])
    with patch.object(action.enrich, "_patch", return_value={"changed": ["giveaways"], "pending": []}) as submit:
        action.browser_observation(race, action.READ_AT)
        request, report = [c.args[1] for c in submit.call_args_list]
        assert set(request) == {"identity", "detailUrl", "giveaways", "sources"}
        assert request["giveaways"] == ["기념 티셔츠(색상랜덤 발송)", "완주 메달"]
        assert report["report"] == {"giveaways": "SAVED", "course_images": "PAGE_LOAD_FAILED"}
        assert report["trace"][0]["status"] == 403


def test_recheck_exact_eligible_subset_begins_at_original_url(monkeypatch):
    calendar = target(727)
    root = calendar["officialUrl"]
    race = dict(target(716), id=900)
    calls = []

    def process(batch, dry_run):
        assert not dry_run
        calls.extend(copy.deepcopy(batch))
        return {"total": len(batch), "errors": 0}

    monkeypatch.setattr(action.enrich, "run_targets", process)
    monkeypatch.setattr(action.enrich, "fetch_targets", lambda *a, **k: [race, calendar])
    action.main(now=action.READ_AT)
    assert len(calls) == 1
    assert calls[0]["id"] == 727 and calls[0]["officialUrl"] == root
    assert calls[0]["calendarDetail"] == "https://runable.me/comp/21523"
