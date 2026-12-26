"""Read-only organizer check after the normal collection window has closed."""
from unittest.mock import Mock
from urllib.parse import quote

import pytest

from scripts.curation import check_finished_notice as audit
from crawler.tests.browser_replay import CASES


@pytest.mark.parametrize("status, expected_id", [("finished", 624), ("upcoming", 624), ("finished", 625)])
def test_only_recheck_the_finished_public_edition_in_dry_run(monkeypatch, status, expected_id):
    row = {**CASES["624"], "status": status, "courseAudit": {"token": "private"}}
    response = Mock(status_code=200)
    response.json.return_value = {"race": row}
    get = Mock(return_value=response)
    monkeypatch.setattr(audit.requests, "get", get)

    def inspect(targets, *, dry_run):
        target, = targets
        assert dry_run and not target["missing"] and "courseAudit" not in target
        assert target["officialUrl"] == row["officialUrl"]
        target["_trace"] = [
            {"status": 403, "reason": "PAGE_LOAD_FAILED"},
            {"status": 403, "reason": "PAGE_LOAD_FAILED"},
            {"status": 200, "reason": "CANCELLATION_REVIEW", "evidence": "private"},
        ]
        return {"errors": 0}

    runner = Mock(side_effect=inspect)
    monkeypatch.setattr(audit.enrich, "run_targets", runner)
    result = audit.check(expected_id, row["slug"])
    if status == "finished" and expected_id == 624:
        assert result == {"id": 624, "http": [403, 403, 200], "result": "CANCELLATION_REVIEW"}
        runner.assert_called_once()
    else:
        runner.assert_not_called()
        assert result == {"id": expected_id, "result": "OUT_OF_SCOPE"}
    assert get.call_args.args[0].endswith("/api/v1/races/" + quote(row["slug"]) + "/")
    assert get.call_args.kwargs["allow_redirects"] is False and "headers" not in get.call_args.kwargs
