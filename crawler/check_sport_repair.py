"""Read-only production check for the fixed repair_sport_races batch."""
import json
import os
from pathlib import Path

import requests

from .official_cycling import HOSTS, _speedagency, matches_reviewed_batch
from .official_source import OfficialFetcher


def main():
    base = "https://www.speedagency.kr/more.html?game_code="
    hashes = {
        base + "119": "98001ff36056f8aa545abc23bd28b2d9b3aca0067f425f65cdfee7bc3b5a1d93",
        base + "120": "95e9e2d0be6f9568bdca1da9365691a5047614cddb60c4167ebd03531bc358b8",
    }
    with requests.Session() as session:
        session.trust_env = False
        session.headers["User-Agent"] = "EnduroHubPreview/1.0"
        fetch = OfficialFetcher(session, HOSTS, [])
        if not matches_reviewed_batch(_speedagency(fetch, {2027}), fetch.poster, hashes):
            raise SystemExit("Cycling evidence changed or unavailable. Stop before applying.")
    print("Two reviewed cycling guides matched. Instagram limit:", os.getenv("OFFICIAL_RACE_INSTAGRAM_POSTS"))
    root = Path(os.environ["OFFICIAL_RACE_REPORT_DIR"])
    for name in ("latest.json", "failed.json"):
        path = root / name
        if not path.exists():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        print(name, report.get("checked_at"), report.get("status"), "issues", len(report.get("issues", [])))
        for sport in ("cycling", "swimming", "trail_running"):
            print(sport, report.get("discovery", {}).get(sport, {}).get("found"),
                  report.get("discipline_counts", {}).get(sport, {}))
        for bucket in ("new", "changes", "duplicates", "review", "unchanged", "excluded", "issues"):
            for item in report.get(bucket, []):
                if item.get("source_url") in hashes:
                    print(item["source_url"], bucket, ascii(str(item.get("reason", ""))[:140]))


if __name__ == "__main__":
    main()
