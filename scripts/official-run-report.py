"""Print a bounded, read-only summary for the manual organizer crawl."""
from collections import Counter
from datetime import datetime
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit


root = Path(os.environ["OFFICIAL_RACE_REPORT_DIR"])
start = datetime.fromisoformat(os.environ["SINCE"].replace("Z", "+00:00"))
print("CACHE", sum(p.stat().st_mtime >= start.timestamp() for p in (root / "cache").glob("*.json")))
for name in ("latest.json", "failed.json"):
    if not (root / name).exists():
        continue
    report = json.loads((root / name).read_text(encoding="utf-8"))
    if datetime.fromisoformat(report["checked_at"]) < start:
        continue
    print("REPORT", name, report["checked_at"], report["status"], report.get("db_rows_compared"))
    print("LINKS", report.get("instagram_links"))
    for sport, stats in report.get("discovery", {}).items():
        print("FOUND", sport, stats, report.get("discipline_counts", {}).get(sport))
    accounts = report.get("instagram_accounts", [])
    print("IG", len(accounts), *(f"{key}={sum(row.get(key, 0) for row in accounts)}"
                                for key in ("posts", "eligible", "error", "skipped")))
    for row in accounts:
        if row["username"] in ("xcworks", "jejutrailrunning", "osk_kr", "rocknrun.kr") or row.get("error"):
            print("ACCOUNT", row["username"], row["posts"], row["eligible"], bool(row.get("error")))
    for issue in report.get("issues", [])[:50]:
        print("ISSUE", issue.get("kind"), issue.get("discipline"), issue.get("username"),
              urlsplit(issue.get("url") or issue.get("source_url") or "").hostname,
              repr(str(issue.get("message", "")).split("http")[0][:100]))
    for bucket in ("new", "changes", "review", "duplicates", "unchanged", "excluded"):
        hosts = Counter()
        social = 0
        for item in report.get(bucket, []):
            event = item.get("event") or item
            if bucket == "new" or any(word in (event.get("title") or "") for word in (
                    "백두대간", "울릉도", "제주국제", "제주 국제", "가평", "봄바람", "50K", "생활체육수영")):
                posts = set()
                for url in [item.get("source_url"), *item.get("sources", [])]:
                    if isinstance(url, str) and (m := re.fullmatch(
                            r"https://(?:www\.)?instagram\.com/((?:reel|p|tv)/[A-Za-z0-9_-]+)/*(?:\?.*)?", url)):
                        posts.add("https://www.instagram.com/" + m[1] + "/")
                safe = {k: event.get(k) for k in ("title", "event_date", "event_end_date", "location", "region",
                        "registration_start", "registration_end", "registration_status", "distances")}
                print("EVIDENCE", bucket, repr(safe)[:720], sorted(posts)[:6])
            host = urlsplit(item.get("source_url") or "").hostname
            hosts[host] += 1
            social += bool(item.get("reporters") or host in ("instagram.com", "www.instagram.com"))
            if bucket not in ("unchanged", "excluded") or "여수" in (event.get("title") or ""):
                print("ENTRY", bucket, host, repr((event.get("title") or "")[:90]), event.get("event_date"),
                      repr(str(item.get("reason", "")).split("http")[0][:120]), item.get("reporters", []))
        print("BUCKET", bucket, len(report.get(bucket, [])), "social", social, dict(hosts))
