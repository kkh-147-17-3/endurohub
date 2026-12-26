"""One-time verification of the five differences in the Dec 24 organizer cohort.

The browser observations below were collected from the live official URLs on Dec 26.
They are never used as HTTP responses and expire independently of the deployment.
"""
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from crawler import enrich

READ_AT = datetime(2026, 12, 26, 0, 32, tzinfo=timezone.utc)
REVIEWED = {
    624: ("2026 코리아 시즌 레이스", "2026-12-26", "상암월드컵공원 평화광장", "http://k-run.kr"),
    716: ("2027 북극곰 마라톤", "2027-01-23", "신정교 하부 영롱이 억새구장", "http://polarbearrun.kr"),
    727: ("2027 고구려마라톤", "2027-02-21", "성북구 우이천 다목적광장", "http://runable.me"),
}
TARGETS = (*REVIEWED, 752, 802)


def current(race, now):
    observed = tuple(race.get(k) for k in ("title", "raceDate", "location", "officialUrl"))
    return bool(READ_AT <= now < READ_AT + timedelta(hours=12)
                and race.get("identity") and race.get("autoUpdateEnabled") is not False
                and REVIEWED.get(race["id"]) == observed)


def browser_observation(race, now):
    """Only supplement an explicit origin denial. Preserve attempts and every admin decision."""
    key = race["id"]
    if key not in (624, 716) or not current(race, now):
        return
    root = race["officialUrl"].rstrip("/")
    url = root.replace("http:", "https:") + "/"
    trace = race.get("_trace") or []
    if not trace or not all(
        entry.get("reason") == "PAGE_LOAD_FAILED" and entry.get("status") == 403
        and entry.get("url", "").rstrip("/") in (root, url.rstrip("/")) for entry in trace
    ):
        return

    locked = race.get("lockedFields") or []
    payload = {"identity": race["identity"], "detailUrl": url}
    if key == 624:
        if "status" in locked:
            return
        # Homepage cancellation dialog, greeting and event banner were on the same page.
        evidence = "2026 코리아시즌 레이스 마라톤 사무국 · 대회 개최 취소 안내 · 2026-12-26 상암 월드컵공원 평화광장"
        payload.update(noticeUrl=url, cancellation=evidence)
        reason = "CANCELLATION_REVIEW"
    else:
        if "giveaways" in locked or race.get("giveaways") or "giveaways" not in race["missing"]:
            return
        # Participant / finisher headings only. The event prizes below this list
        # and images with another event's alt text do not belong in the payload.
        gifts = ["기념 티셔츠(색상랜덤 발송)", "완주 메달", "완주 간식", "모바일 기록증"]
        evidence = "2027 북극곰 마라톤 · 2027-01-23 신정교 하부 영롱이 억새구장 · " + " · ".join(gifts)
        payload.update(giveaways=enrich._validate_giveaways(gifts, evidence),
                       sources=[url, url + "awarding/souvenir.asp"])
        reason = "MATCHED"
    # Use the crawler's ordinary authenticated, row-locked merge and reporting APIs.
    result = enrich._patch(race, payload)
    print("REPORT browser_observation", key, result.get("changed"), result.get("pending"))
    if key == 624 and "status" not in result.get("pending", []):
        return
    if key == 716 and "giveaways" not in result.get("changed", []):
        return
    trace.append({"url": url, "length": len(evidence), "reason": reason,
                  "evidence": "인앱 브라우저 확인 2026-12-26 09:32 KST · " + evidence})
    if key == 624:
        race["_report"] = dict.fromkeys(race["missing"], reason)
    enrich.record_result(race, payload, enrich.field_results(race, payload, {}, result))


def main(now=None):
    targets = {r["id"]: r for r in enrich.fetch_targets(1000, TARGETS) if r["id"] in TARGETS and r.get("identity")}
    print("REPORT eligible", len(targets), "selected", len(targets), "sample", True)
    print("REPORT ineligible cohort", sorted(set(TARGETS).difference(targets)))
    summary = Counter()
    for key in TARGETS:
        if key not in targets:
            continue
        race = targets[key]
        if key == 727 and current(race, now or datetime.now(timezone.utc)):
            # This URL was discovered through the public calendar. The crawler still
            # starts at officialUrl, tries the search, and re-checks the live detail.
            race.setdefault("calendarDetail", "https://runable.me/comp/21523")
        print("REPORT batch", [key], int(time.time()))
        result = enrich.run_targets([race], dry_run=False)
        summary.update(result)
        if not result.get("errors") and not result.get("filled"):
            browser_observation(race, now or datetime.now(timezone.utc))
        print("REPORT processed", dict(summary))
    if summary.get("errors"):
        raise RuntimeError("Review failed targets before retrying")


if __name__ == "__main__":
    main()
