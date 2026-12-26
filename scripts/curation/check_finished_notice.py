"""Inspect a finished race using its public details only. Never submit an observation."""
import json
import sys
from urllib.parse import quote

import requests

from crawler import enrich


def check(number, slug):
    url = enrich._api("/api/v1/races/" + quote(slug, safe="") + "/")
    response = requests.get(url, timeout=20, allow_redirects=False)
    response.raise_for_status()
    row = response.json()["race"]
    if (row["id"] != number or row["slug"] != slug or row["status"] != "finished"
            or not row.get("officialUrl")):
        return {"id": number, "result": "OUT_OF_SCOPE"}
    # No admin token, requested fields, image audit or submission. The local identifier
    # selects the same edition checks as an official crawl and never leaves this process.
    race = {k: row[k] for k in ("id", "slug", "title", "raceDate", "location", "officialUrl")}
    race.update(identity="read-only", missing=[])
    summary = enrich.run_targets([race], dry_run=True)
    trace = race.get("_trace", [])
    found = not summary["errors"] and any(
        step.get("status") == 200 and step.get("reason") == "CANCELLATION_REVIEW" for step in trace
    )
    return {"id": number, "http": [step.get("status") for step in trace],
            "result": "CANCELLATION_REVIEW" if found else "UNCONFIRMED"}


if __name__ == "__main__":
    try:
        report = check(int(sys.argv[1]), sys.argv[2])
    except Exception as exc:
        # A read-only check must not prevent the normal eligible batch from running.
        report = {"id": int(sys.argv[1]), "result": "UNCONFIRMED", "error": type(exc).__name__}
    print("REPORT finished_notice", json.dumps(report))
