"""Recompare only the postponed December 27 trail guides with the saved Instagram evidence."""
from datetime import datetime
import json
import os
from pathlib import Path

from .celery_app import queue_review_report
from .instagram_preview import _SEOUL
from .official_calendars import JEJU
from .official_comparison import _same_place, same_event, scheduled_proposals
from .official_extract import OfficialRace
from .official_preview import run

OSK = "https://www.osk.run/46"


def recheck(saved, current):
    # First reuse a new, already cross-checked candidate only if the independently
    # collected version (and hence the official evidence) is still identical.
    paired = scheduled_proposals({**saved, "calendar_new": current["new"]})
    eligible = [r for r in paired if r["source_url"] == JEJU and r in current["new"]]
    # The other guide previously lacked an exact quote. Reconcile both saved
    # observations only after the regular collector verifies it independently.
    held = [r for r in saved["review"] if r.get("source_url") == OSK]
    posts = [r for r in saved["review"] if "울릉도" in (r.get("title") or "") and r.get("reporters")]
    if (len(held) != 1 or len(posts) != 1
            or held[0].get("reason") != "대회 또는 참가 근거가 공식 원문과 불일치"):
        return eligible
    post = posts[0]
    if (post.get("source_url") != "https://www.instagram.com/p/DhSH0uDu0aI/"
            or post["reporters"] != ["osk_kr"] or post.get("matches") or post.get("registration_updates")
            or post.get("reason") != "인스타그램 공지와 일치하는 주최사 공식 대회 페이지 확인 필요"):
        return eligible
    for item in current["new"]:
        if item["source_url"] != OSK or "https://www.osk.run/48" not in item["sources"]:
            continue
        race = OfficialRace.model_validate(item["event"])
        if (race.event_date == held[0]["event_date"] and race.title == held[0]["title"]
                and same_event(race, OfficialRace.model_validate({**item["event"], **{
                    k: post.get(k) for k in ("title", "event_date", "event_end_date", "discipline")}}))
                and post.get("location") and _same_place(race.location, post["location"])):
            eligible.append(item)
    return eligible


def main():
    directory = Path(os.environ["OFFICIAL_RACE_REPORT_DIR"])
    saved = json.loads((directory / "latest.json").read_text(encoding="utf-8"))
    if (saved.get("checked_at") != "2026-12-27T12:20:56.432528+09:00"
            or datetime.now(_SEOUL).date().isoformat() != "2026-12-27"):
        raise SystemExit("Collection changed or expired")
    current = run(sports={"trail_running"}, cache=directory / "cache", instagram_posts=0)
    eligible = recheck(saved, current)
    print("RECHECK", [r["event"]["title"] for r in eligible], "issues", len(current["issues"]))
    if not eligible:
        raise SystemExit("No independently confirmed new events")
    report = {**current, "new": eligible, "changes": []}
    with (directory / "rechecked-20261227.json").open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False)
    if not queue_review_report(report, scheduled=True):
        raise SystemExit("No scheduled proposals")


if __name__ == "__main__":
    main()
