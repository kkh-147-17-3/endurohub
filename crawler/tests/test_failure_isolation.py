"""One failing sport, page or provider call must be visible without stopping the rest of a batch."""
from datetime import date
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from crawler import celery_app, enrich, extraction_api, official_preview, timeline, verification
from crawler.models import DistanceFee, EnrichExtraction

SECRET = "token=secret"
REQUEST = httpx.Request("POST", "https://llm.example/v1/responses")


def status_error(kind, code):
    return kind(SECRET, response=httpx.Response(code, request=REQUEST), body=None)


PROVIDER_FAILURES = [
    status_error(openai.RateLimitError, 429), status_error(openai.AuthenticationError, 401),
    openai.APIConnectionError(request=REQUEST),
]


@pytest.fixture
def batch(monkeypatch):
    """run_targets with real text extraction and no browser, network or admin API."""
    browsers = [MagicMock(name=f"browser{i}") for i in range(3)]
    playwright = MagicMock()
    playwright.__enter__.return_value.chromium.launch.side_effect = browsers
    chat = MagicMock()
    job = MagicMock(browsers=browsers, launch=playwright.__enter__.return_value.chromium.launch,
                    invoke=chat.return_value.with_structured_output.return_value.invoke)
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setattr(extraction_api, "ChatOpenAI", chat)
    monkeypatch.setattr(enrich, "sync_playwright", lambda: playwright)
    monkeypatch.setattr(enrich, "protect_browser", job.protect)
    monkeypatch.setattr(enrich, "_patch", job.patch)
    job.patch.side_effect = lambda race, payload: {"changed": [k for k in ("distances",) if k in payload]}
    monkeypatch.setattr(enrich, "_open_root", lambda *args: True)
    monkeypatch.setattr(enrich, "_page_text", lambda page: "참가 종목: 10km 안내")
    monkeypatch.setattr(enrich, "_vision_fallback", lambda *args: None)

    def detail(page, race, remaining, state, cache):
        state["payload"].update(identity=race["identity"], detailUrl=race["officialUrl"])
        enrich._harvest(page, race, remaining, state, cache)

    monkeypatch.setattr(enrich, "_official_detail", detail)
    return job


def target(number, **fields):
    return dict(dict(id=number, slug=f"race-{number}", title="한강 마라톤", sportLabel="런닝", raceDate="2027-03-07",
                     officialUrl="https://race.example/", identity="edition", missing=["distances"]), **fields)


def reports(job):
    return {call.args[0]["slug"]: call.args[1]["report"] for call in job.patch.call_args_list
            if "report" in call.args[1]}


FOUND = EnrichExtraction(distances=[DistanceFee(name="10km")])


@pytest.mark.parametrize("step", ["new_context", "protect", "new_page"])
def test_page_setup_failure_is_one_error_and_the_next_race_still_runs(batch, step):
    browser = batch.browsers[0]
    good = MagicMock()
    bad = MagicMock()
    browser.new_context.side_effect = [bad, good]
    if step == "new_context":
        browser.new_context.side_effect = [RuntimeError("crashed"), good]
    elif step == "protect":
        batch.protect.side_effect = [RuntimeError("crashed"), None]
    else:
        bad.new_page.side_effect = RuntimeError("crashed")
    batch.invoke.return_value = FOUND
    summary = enrich.run_targets([target(1), target(2)], dry_run=False)
    assert summary == {"total": 2, "filled": 1, "unfilled": 0, "errors": 1}
    assert reports(batch) == {"race-1": {"error": "RuntimeError"}, "race-2": {"distances": "SAVED"}}
    assert bad.close.call_count == (step != "new_context")
    good.close.assert_called_once()
    batch.launch.assert_called_once()
    browser.close.assert_called_once()


def test_disconnected_browser_is_relaunched_for_the_next_race(batch):
    crashed, fresh, _ = batch.browsers
    crashed.new_context.side_effect = RuntimeError("Target closed")
    crashed.is_connected.side_effect = [True, False]
    batch.invoke.return_value = FOUND
    summary = enrich.run_targets([target(1), target(2), target(3)], dry_run=False)
    assert summary == {"total": 3, "filled": 2, "unfilled": 0, "errors": 1}
    assert batch.launch.call_count == 2
    assert fresh.new_context.call_count == 2
    fresh.close.assert_called_once()


def test_failed_relaunch_is_counted_and_retried_for_the_next_race(batch):
    crashed, fresh, _ = batch.browsers
    crashed.is_connected.return_value = False
    batch.launch.side_effect = [crashed, RuntimeError("no memory"), fresh]
    batch.invoke.return_value = FOUND
    summary = enrich.run_targets([target(1), target(2)], dry_run=False)
    assert summary == {"total": 2, "filled": 1, "unfilled": 0, "errors": 1}
    assert reports(batch)["race-1"] == {"error": "RuntimeError"}


@pytest.mark.parametrize("failure", PROVIDER_FAILURES, ids=lambda e: type(e).__name__)
def test_provider_failure_is_an_error_not_a_missing_candidate(batch, failure):
    batch.invoke.side_effect = [failure, FOUND]
    summary = enrich.run_targets([target(1, missing=["giveaways"]), target(2)], dry_run=False)
    assert summary == {"total": 2, "filled": 1, "unfilled": 0, "errors": 1}
    assert reports(batch) == {
        "race-1": {"giveaways": "ProviderError", "error": "ProviderError"}, "race-2": {"distances": "SAVED"},
    }


def test_provider_failure_keeps_other_findings_of_the_same_race(batch, monkeypatch):
    # The organizer's explicit course list is read without the model.
    batch.invoke.side_effect = PROVIDER_FAILURES[0]
    monkeypatch.setattr(enrich, "_page_text", lambda page: "참가 종목: 10km, 5km 안내")
    summary = enrich.run_targets([target(1, missing=["distances", "giveaways"])], dry_run=False)
    assert [row["name"] for row in batch.patch.call_args_list[0].args[1]["distances"]] == ["10km", "5km"]
    assert reports(batch)["race-1"] == {
        "distances": "SAVED", "giveaways": "ProviderError", "error": "ProviderError",
    }
    assert summary == {"total": 1, "filled": 1, "unfilled": 0, "errors": 1}


@pytest.mark.parametrize("answer", [
    None, openai.ContentFilterFinishReasonError(), EnrichExtraction.model_validate,
], ids=["empty", "filtered", "invalid"])
def test_unusable_model_output_is_still_no_candidate(batch, answer):
    def invoke(_messages):
        if isinstance(answer, Exception):
            raise answer
        return answer and answer({"distances": "broken"})

    batch.invoke.side_effect = invoke
    summary = enrich.run_targets([target(1, missing=["giveaways"])], dry_run=False)
    assert summary == {"total": 1, "filled": 0, "unfilled": 1, "errors": 0}
    assert reports(batch) == {"race-1": {"giveaways": "NO_CANDIDATE"}}


def test_dry_run_counts_provider_failure_without_writing(batch):
    batch.invoke.side_effect = PROVIDER_FAILURES[1]
    summary = enrich.run_targets([target(1, missing=["giveaways"])], dry_run=True)
    assert summary == {"total": 1, "filled": 0, "unfilled": 0, "errors": 1}
    batch.patch.assert_not_called()


@pytest.mark.parametrize(("missing", "filled"), [([], 0), (["distances"], 1)])
def test_failed_course_audit_is_counted_once_and_other_fields_are_collected(batch, monkeypatch, missing, filled):
    monkeypatch.setattr(enrich, "_audit_courses", MagicMock(side_effect=RuntimeError("down")))
    batch.invoke.return_value = FOUND
    audit = {"urls": ["https://race.example/map.png"], "token": "gallery"}
    summary = enrich.run_targets([target(1, missing=missing, courseAudit=audit), target(2)], dry_run=False)
    assert summary == {"total": 2, "filled": 1 + filled, "unfilled": 0, "errors": 1}


def test_one_failed_sport_keeps_the_others_and_makes_the_report_partial(monkeypatch, caplog):
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    visited = []

    def collect(sport, years, lower, limit, cache, report, now):
        visited.append(sport)
        if sport == "swimming":
            raise KeyError(SECRET)
        report["excluded"].append({"source_url": "https://race.example/", "discipline": sport})
        return []

    monkeypatch.setattr(official_preview, "_collect", collect)
    monkeypatch.setattr(official_preview, "read_race_rows", lambda *args, **kwargs: [])
    options = dict(years={2027}, event_from=date(2027, 1, 1))
    report = official_preview.run(**options)
    assert visited == ["cycling", "swimming", "trail_running"]
    assert report["status"] == "partial"
    assert report["issues"] == [{"message": "공식 대회 수집 실패 (KeyError)", "discipline": "swimming"}]
    assert "Traceback" in caplog.text and "in collect" in caplog.text
    assert SECRET not in caplog.text
    assert official_preview.run(sports={"swimming"}, **options)["status"] == "failed"


RACE = dict(id=1, title="한강 마라톤", raceDate="2027-03-07", officialUrl="https://race.example/",
            deadline="2099-01-01T00:00:00+09:00", llm=True)


@pytest.mark.parametrize("name", ["notice", "proposal", "task"])
def test_swallowed_verification_failures_log_the_traceback_without_the_message(monkeypatch, caplog, name):
    def explode(*args, **kwargs):
        raise TimeoutError("https://race.example/?" + SECRET)

    docs = [(RACE["officialUrl"], "한강 마라톤", ())]
    if name == "notice":
        monkeypatch.setattr(verification, "collect", lambda *args, **kwargs: docs)
        monkeypatch.setattr(verification, "read_notice", explode)
        issues = verification.verify(RACE)["issues"]
    elif name == "proposal":
        monkeypatch.setattr(timeline, "extract", explode)
        issues = []
        list(timeline.proposals(RACE, docs, issues, llm=True))
    else:
        monkeypatch.setattr(verification, "verify", explode)
        monkeypatch.setattr(celery_app.app, "send_task", send := MagicMock())
        celery_app.verify_race(RACE)
        issues = send.call_args.kwargs["args"][1]["issues"]
    assert issues[-1]["message"] == "TimeoutError"
    assert "Traceback" in caplog.text and "in explode" in caplog.text
    assert SECRET not in caplog.text
