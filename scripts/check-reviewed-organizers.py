import hashlib
import requests
from crawler.official_calendars import JEJU, JEJU_SCHEDULE, JEJU_SCHEDULE_SHA256, cycling, trail
from crawler.official_source import OfficialFetcher
from crawler.official_cycling import HOSTS as bikes
from crawler.official_trail import HOSTS as trails

with requests.Session() as session:
    session.trust_env = False
    session.headers["User-Agent"] = "EnduroHubPreview/1.0"
    fetch = OfficialFetcher(session, bikes | trails, [])
    pages = {r.url: r for adapter in (cycling, trail) for r in adapter(fetch, {2026, 2027})}
    xc = pages["https://www.xcworks.com/sub/race.html?type=view&wrNo=20"]
    ul = pages["https://www.osk.run/46"]
    jeju = pages[JEJU]
    image = OfficialFetcher(session, {"cdn.imweb.me"}, [], allowed_urls={JEJU_SCHEDULE})
    if not (xc.title == "2027 스캇 백두대간챌린지" and xc.event_date == "2027-04-10"
            and xc.status == "closed" and xc.registration_start == "2026-11-09"
            and all(s in xc.text for s in ("동호인", "99.9km", "89.8km", "70,000원", "한천체육공원", "08:00"))
            and ul.event_date == "2027-07-18" and "울릉도 국제 트레일러닝" in ul.title
            and "https://www.osk.run/48" in ul.evidence_urls
            and all(s in ul.text for s in ("만 18세 이상", "울릉군공설운동장", "16km : 549,000", "40km : 599,000", "오전 7시"))
            and jeju.image_urls == (JEJU_SCHEDULE,) and jeju.status == "closed"
            and "만 19세 이상" in jeju.text and "36K" in jeju.text and "10K" in jeju.text
            and hashlib.sha256(image.poster(JEJU_SCHEDULE)).hexdigest() == JEJU_SCHEDULE_SHA256):
        raise SystemExit("Organizer evidence changed. Review again before publication.")
    print("Three public organizer guides matched.")
